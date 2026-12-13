#!/usr/bin/env python3
"""Zero-CAIN-import verifier for RSI-HO-60 (disjoint-battery coverage test).

Recomputes from the prereg + raw rows:
  * prereg hash, status, code hashes, hypothesis/decision rule;
  * stream order and every row's (seed, idx);
  * battery sizes and truth sizes;
  * the disjointness invariant, by re-deriving the battery and truth input sets with
    the same pure generators (copied below, no CAIN import);
  * wrong/true counts, every b/c pair, exact sign-test p-values, flags and verdict.

Exit 0 = VERIFIED, exit 1 = FAILED.
"""
import hashlib
import json
import math
import pathlib
import statistics as st
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
ALPHA = [-3, 0, 1, 2, 3]
REGIMES = ("SHORT_TRUTH", "LONG_TRUTH", "MIXED_TRUTH")
PRIMARY = ("SHORT_TRUTH", "MIXED_TRUTH")
ARMS = ("EMPTY", "SHORT86", "LONG86", "MIXED86", "DEPLOY86")
FIXED = ("SHORT86", "LONG86", "MIXED86")
N_TRUTH, N_BATT, TOL = 155, 86, 5
FLAG_KEYS = {"GATE", "H1", "H2", "H3", "H4"}


def fail(m):
    print("FAIL:", m)
    print("HO60 VERIFY FAILED")
    return 1


def sp(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


# --- exact copies of the experiment's pure generators -----------------------
def gen_short(rng, n, exclude=frozenset()):
    out, seen = [], set(exclude)
    while len(out) < n:
        x = tuple(rng.choice(ALPHA) for _ in range(rng.randint(1, 4)))
        if x in seen:
            continue
        seen.add(x)
        out.append(list(x))
    return out


def gen_long(rng, n, exclude=frozenset()):
    out, seen = [], set(exclude)
    while len(out) < n:
        x = tuple(rng.choice(ALPHA) for _ in range(rng.randint(40, 80)))
        if x in seen:
            continue
        seen.add(x)
        out.append(list(x))
    return out


def gen_mixed(rng, n, exclude=frozenset()):
    sh = gen_short(rng, n // 2, exclude)
    lo = gen_long(rng, n - len(sh), exclude | {tuple(x) for x in sh})
    return sh + lo


def battery_sets(tag):
    out = {}
    for regime in REGIMES:
        r = random.Random(f"ho60|bat|{tag}|{regime}")
        sh = gen_short(r, N_BATT)
        lo = gen_long(r, N_BATT, {tuple(x) for x in sh})
        mx = gen_mixed(r, N_BATT, {tuple(x) for x in sh + lo})
        ex = {tuple(x) for x in sh + lo + mx}
        dp = (gen_short(r, N_BATT, ex) if regime == "SHORT_TRUTH" else
              gen_long(r, N_BATT, ex) if regime == "LONG_TRUTH" else
              gen_mixed(r, N_BATT, ex))
        out[regime] = {"EMPTY": [], "SHORT86": sh, "LONG86": lo, "MIXED86": mx,
                       "DEPLOY86": dp}
    return out


def truth_inputs(regime, task_key, exclude, tag):
    rng = random.Random(f"ho60|truth|{tag}|{regime}|{task_key}")
    return (gen_short(rng, N_TRUTH, exclude) if regime == "SHORT_TRUTH" else
            gen_long(rng, N_TRUTH, exclude) if regime == "LONG_TRUTH" else
            gen_mixed(rng, N_TRUTH, exclude))


import random  # noqa: E402


def main():
    res = json.loads((HERE / "RSI_HO60_RESULTS.json").read_text())
    pb = (HERE / "RSI_HO60_PREREGISTRATION.json").read_bytes()
    pre = json.loads(pb)
    if hashlib.sha256(pb).hexdigest() != res["prereg_sha256"]:
        return fail("prereg sha")
    if res["status_line"] != STATUS or pre["status_line"] != STATUS:
        return fail("status")
    if set(pre["hypotheses"]) != FLAG_KEYS:
        return fail("hypothesis set")
    if tuple(pre["design"]["arms"]) != ARMS:
        return fail("arms")
    if res["external_replications"] != 0:
        return fail("external replication claim")
    for f, h in pre["code_hashes"].items():
        cur = hashlib.sha256((REPO / f).read_bytes()).hexdigest()
        if cur != h:
            return fail(f"code hash {f}")

    tag = res["battery_tag"]
    if tag != pre["battery_tag"]:
        return fail("tag")
    bats = battery_sets(tag)
    for reg in REGIMES:
        for a in ARMS:
            if bats[reg][a] != pre["batteries"][reg][a]:
                return fail(f"battery mismatch {reg}/{a}")

    seeds = pre["seeds"]["A"]
    S, L = pre["design"]["streams"], pre["design"]["stream_length"]
    if len(seeds) != 2 * S:
        return fail("seed count")
    streams = {sid: [(seeds[2 * sid + j // 6], j % 6) for j in range(L)]
               for sid in range(S)}
    tv = {(r["regime"], r["stream"], r["pos"], r["arm"]): r for r in res["raw_rows"]}
    if len(tv) != len(REGIMES) * S * L * len(ARMS):
        return fail(f"row count {len(tv)}")

    overlap_max = 0
    for reg in REGIMES:
        ex = {tuple(x) for b in bats[reg].values() for x in b}
        for sid in range(S):
            for pos in range(L):
                seed, idx = streams[sid][pos]
                tin = {tuple(x) for x in truth_inputs(reg, f"{seed}|{idx}", ex, tag)}
                overlap_max = max(overlap_max, len(tin & ex))
                for a in ARMS:
                    r = tv[(reg, sid, pos, a)]
                    if (r["seed"], r["idx"]) != (seed, idx):
                        return fail("stream order")
                    if r["battery_size"] != len(bats[reg][a]):
                        return fail("battery size")
                    if r["truth_size"] != len(tin):
                        return fail("truth size")
                    if r["true_ok"] and not r["accepted"]:
                        return fail("true_ok without accept")
    if overlap_max != 0 or res["battery_overlap_max"] != 0:
        return fail(f"battery/truth overlap {overlap_max}")

    keys = sorted({k[:3] for k in tv})

    def block(ks):
        W = lambda k, a: int(tv[k + (a,)]["accepted"] and not tv[k + (a,)]["true_ok"])
        T = lambda k, a: int(tv[k + (a,)]["true_ok"])
        def pair(a1, a2):
            b = sum(1 for k in ks if W(k, a2) and not W(k, a1))
            c = sum(1 for k in ks if W(k, a1) and not W(k, a2))
            return {"b": b, "c": c, "p_one_sided": sp(b, c)}
        mo = lambda a: st.fmean(tv[k + (a,)]["ops"] for k in ks)
        return {
            "n_tasks": len(ks),
            "wrong": {a: sum(W(k, a) for k in ks) for a in ARMS},
            "true": {a: sum(T(k, a) for k in ks) for a in ARMS},
            "short_vs_empty": pair("SHORT86", "EMPTY"),
            "short_vs_long": pair("SHORT86", "LONG86"),
            "mixed_vs_empty": pair("MIXED86", "EMPTY"),
            "mixed_vs_long": pair("MIXED86", "LONG86"),
            "mixed_vs_short": pair("MIXED86", "SHORT86"),
            "deploy_vs_empty": pair("DEPLOY86", "EMPTY"),
            "ops_vs_empty": {a: mo(a) / mo("EMPTY") for a in ARMS},
            "mean_truth_size": st.fmean(tv[k + ("EMPTY",)]["truth_size"] for k in ks),
        }

    out = {reg: block([k for k in keys if k[0] == reg]) for reg in REGIMES}
    S_, M_, L_ = out["SHORT_TRUTH"], out["MIXED_TRUTH"], out["LONG_TRUTH"]
    flags = {
        "GATE": S_["wrong"]["EMPTY"] >= 20 and M_["wrong"]["EMPTY"] >= 20,
        "H1": (S_["short_vs_long"]["p_one_sided"] < 0.05
               and S_["short_vs_empty"]["p_one_sided"] < 0.05),
        "H2": (M_["mixed_vs_long"]["p_one_sided"] < 0.05
               and M_["mixed_vs_empty"]["p_one_sided"] < 0.05
               and M_["wrong"]["MIXED86"] <= M_["wrong"]["SHORT86"] + TOL),
        "H3": all(out[r]["wrong"]["DEPLOY86"] <= min(out[r]["wrong"][a] for a in FIXED) + TOL
                  for r in PRIMARY),
        "H4": overlap_max == 0,
    }
    if not flags["GATE"]:
        v = "HEADROOM_FAILED"
    elif not flags["H1"]:
        v = "SHORT_NOT_REPLICATED"
    elif flags["H1"] and flags["H2"] and flags["H3"] and flags["H4"]:
        v = "COVERAGE_SUPPORTED"
    else:
        v = "PARTIAL"

    if res["flags"] != flags or res["verdict"] != v:
        return fail("flags/verdict")
    for reg in REGIMES:
        s, o = res["stats"][reg], out[reg]
        for fld in ("n_tasks", "wrong", "true", "mean_truth_size"):
            if s[fld] != o[fld]:
                return fail(f"{reg}.{fld}")
        for pk in ("short_vs_empty", "short_vs_long", "mixed_vs_empty",
                   "mixed_vs_long", "mixed_vs_short", "deploy_vs_empty"):
            if [s[pk][x] for x in ("b", "c")] != [o[pk][x] for x in ("b", "c")]:
                return fail(f"{reg}.{pk}")
            if abs(s[pk]["p_one_sided"] - o[pk]["p_one_sided"]) > 1e-12:
                return fail(f"{reg}.{pk}.p")

    for reg in REGIMES:
        o = out[reg]
        print(f"{reg}: wrong {o['wrong']}  true {o['true']}")
        print(f"  SHORT<LONG b={o['short_vs_long']['b']} c={o['short_vs_long']['c']} "
              f"p={o['short_vs_long']['p_one_sided']:.3g}  "
              f"MIXED<LONG b={o['mixed_vs_long']['b']} c={o['mixed_vs_long']['c']} "
              f"p={o['mixed_vs_long']['p_one_sided']:.3g}  "
              f"MIXED<SHORT b={o['mixed_vs_short']['b']} c={o['mixed_vs_short']['c']} "
              f"p={o['mixed_vs_short']['p_one_sided']:.3g}")
    print("overlap_max", overlap_max, "flags", flags, "verdict", v)
    print("HO60 VERIFIED")
    return 0


sys.exit(main())

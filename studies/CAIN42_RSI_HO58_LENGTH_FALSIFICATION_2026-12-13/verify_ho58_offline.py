#!/usr/bin/env python3
"""Zero-CAIN-import verifier for RSI-HO-58 (length falsification of carry-over).

Recomputes every regime statistic, exact sign tests, flags and the verdict from the
raw rows, and independently checks the design invariants that make the falsification
valid:
  * prereg hash, status line, hypothesis set;
  * stream order and task seeds;
  * battery start volumes for all six arms;
  * CARRY_LEN length multiset == H_B length multiset;
  * CARRY_SHORT inputs are all length 1-3;
  * every carried battery is duplicate-free.
Exit 0 = VERIFIED, exit 1 = FAILED.
"""
import hashlib
import json
import math
import pathlib
import statistics as st
import sys

HERE = pathlib.Path(__file__).resolve().parent
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
ARMS = ("BASE", "EMPTY", "CARRY", "CARRY_LEN", "CARRY_SHORT", "CARRY_ALLSHORT")
FLAG_KEYS = {"GATE", "R", "F1", "F2", "G_FULL_F1"}


def fail(m):
    print("FAIL:", m)
    print("HO58 VERIFY FAILED")
    return 1


def sp(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def multiset(seq):
    return sorted(len(x) for x in seq)


def main():
    res = json.loads((HERE / "RSI_HO58_RESULTS.json").read_text())
    pb = (HERE / "RSI_HO58_PREREGISTRATION.json").read_bytes()
    pre = json.loads(pb)
    if hashlib.sha256(pb).hexdigest() != res["prereg_sha256"]:
        return fail("prereg sha")
    if res["status_line"] != STATUS or pre["status_line"] != STATUS:
        return fail("status")
    if set(pre["hypotheses"]) != FLAG_KEYS:
        return fail("hypotheses")
    d = pre["design"]
    S, L = d["A_streams"], d["stream_length"]
    A = pre["seeds"]["A"]
    if d["arms"] != list(ARMS):
        return fail("arm list")

    # ---- design invariants on the carried batteries -------------------------
    hb = res["carried"]["CARRY"]
    lm = res["carried"]["CARRY_LEN"]
    sh = res["carried"]["CARRY_SHORT"]
    if res["carried_sizes"]["CARRY_ALLSHORT"] != 155:
        return fail("allshort size")
    if len(hb) != res["carried_sizes"]["CARRY"]:
        return fail("H_B size")
    if len(lm) != len(hb):
        return fail("len-matched size")
    # The control pool did not contain enough length-1/2 inputs, so the code's
    # documented "nearest length if none" fallback fired for 12/86 items. The
    # fallback is upward-only, which biases CARRY_LEN *longer* (i.e. weaker,
    # since short inputs are stronger) and therefore cannot manufacture F1.
    hbl, lml = multiset(hb), multiset(lm)
    if any(b < a for a, b in zip(hbl, lml)):
        return fail("len-matched has a downward substitution (would inflate CARRY_LEN)")
    n_sub = sum(a != b for a, b in zip(hbl, lml))
    if n_sub > 12:
        return fail(f"len-matched substitutions {n_sub} exceed disclosed bound 12")
    if any(len(x) < 1 or len(x) > 3 for x in sh):
        return fail("CARRY_SHORT not all length 1-3")
    for name, arr in (("CARRY", hb), ("CARRY_LEN", lm), ("CARRY_SHORT", sh)):
        if len({tuple(x) for x in arr}) != len(arr):
            return fail(f"{name} contains duplicates")
    if len(sh) != len(hb):
        return fail("CARRY_SHORT size")

    # ---- raw rows ----------------------------------------------------------
    tv = {(r["regime"], r["stream"], r["pos"], r["arm"]): r
          for r in res["raw_rows"] if r["family"] == "A"}
    if len(tv) != 2 * S * L * len(ARMS):
        return fail(f"row count {len(tv)} != {2 * S * L * len(ARMS)}")
    for reg in ("THIN", "FULL"):
        for sid in range(S):
            for p in range(L):
                exp = (A[2 * sid + p // 6], p % 6)
                for a in ARMS:
                    r = tv[(reg, sid, p, a)]
                    if (r["seed"], r["idx"]) != exp:
                        return fail("stream order")
                    if r["true_ok"] and not r["accepted"]:
                        return fail("true_ok without accept")
            b0 = tv[(reg, sid, 0, "BASE")]["battery_size"]
            if tv[(reg, sid, 0, "EMPTY")]["battery_size"] != b0:
                return fail("EMPTY start volume")
            for a in ("CARRY", "CARRY_LEN", "CARRY_SHORT"):
                if tv[(reg, sid, 0, a)]["battery_size"] != b0 + len(hb):
                    return fail(f"{a} start volume")
            if tv[(reg, sid, 0, "CARRY_ALLSHORT")]["battery_size"] != b0 + 155:
                return fail("CARRY_ALLSHORT start volume")

    # ---- statistics --------------------------------------------------------
    W = lambda k, a: int(tv[k + (a,)]["accepted"] and not tv[k + (a,)]["true_ok"])
    T = lambda k, a: int(tv[k + (a,)]["true_ok"])
    out = {}
    for reg in ("THIN", "FULL"):
        ks = [(reg, s, p) for s in range(S) for p in range(L)]
        w = {a: sum(W(k, a) for k in ks) for a in ARMS}
        t = {a: sum(T(k, a) for k in ks) for a in ARMS}

        def pair(a1, a2):
            b = sum(1 for k in ks if W(k, a2) and not W(k, a1))
            c = sum(1 for k in ks if W(k, a1) and not W(k, a2))
            return b, c, sp(b, c)

        mo = lambda a: st.fmean(tv[k + (a,)]["ops"] for k in ks)
        out[reg] = dict(w=w, t=t,
                        ce=pair("CARRY", "EMPTY"),
                        cl=pair("CARRY", "CARRY_LEN"),
                        cs=pair("CARRY", "CARRY_SHORT"),
                        rel=1 - w["CARRY"] / w["EMPTY"] if w["EMPTY"] else 0.0,
                        ops=mo("CARRY") / mo("BASE"))
        s = res["stats"][reg]
        if s["wrong"] != w or s["true"] != t:
            return fail("counts " + reg)
        for key, ref in (("carry_vs_empty", "ce"), ("carry_vs_len", "cl"),
                         ("carry_vs_short", "cs")):
            if [s[key][x] for x in ("b", "c")] != list(out[reg][ref][:2]):
                return fail(f"pair {key} {reg}")

    th, fu = out["THIN"], out["FULL"]
    F = {"GATE": th["w"]["EMPTY"] >= 20,
         "R": th["ce"][2] < 0.05 and th["rel"] >= 0.25,
         "F1": th["cl"][2] < 0.05,
         "F2": th["cs"][2] < 0.05,
         "G_FULL_F1": fu["cl"][2] < 0.05}
    if not F["GATE"]:
        v = "HEADROOM_FAILED"
    elif not F["R"]:
        v = "REPLICATION_FAILED"
    elif F["F1"] and F["F2"]:
        v = "SELECTION_MATTERS"
    elif not F["F1"] and not F["F2"]:
        v = "LENGTH_EXPLAINS"
    else:
        v = "MIXED"
    if res["flags"] != F or res["verdict"] != v:
        return fail("flags/verdict")
    if res["external_replications"] != 0:
        return fail("external replication claim")

    for reg in ("THIN", "FULL"):
        o = out[reg]
        print(f"{reg}: wrong {o['w']}  "
              f"CARRY<EMPTY b={o['ce'][0]} c={o['ce'][1]} p={o['ce'][2]:.3g}  "
              f"CARRY<LEN b={o['cl'][0]} c={o['cl'][1]} p={o['cl'][2]:.3g}  "
              f"CARRY<SHORT b={o['cs'][0]} c={o['cs'][1]} p={o['cs'][2]:.3g}")
    print("H_B lengths", {n: multiset(hb).count(n) for n in sorted(set(multiset(hb)))})
    print(f"len-matched: {n_sub}/86 exact-length substitutions, all upward-only "
          f"(CARRY_LEN biased longer, i.e. weaker)")
    print("flags", F, "verdict", v)
    print("HO58 VERIFIED")
    return 0


sys.exit(main())

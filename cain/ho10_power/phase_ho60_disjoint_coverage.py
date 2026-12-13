"""RSI-HO-60 — disjoint-battery re-test: does the short-input advantage survive
when the acceptance battery and the evaluation truth set are independent samples?

Motivation (adversarial audit, 2026-12-13):
  HO-58 and HO-59 drew their "short" batteries from `FAM[f]["short"]()`, and
  `_ctx` puts *the same* full short list into the truth set used to score wrong
  accepts.  The batteries were therefore subsets of the evaluation set
  (HO-58 CARRY_SHORT 86/86 in truth; HO-59A STATIC_SHORT 155/155; HO-59B 86/86).
  That overlap can manufacture the reported short-battery advantage.

This study removes the overlap by construction: the battery and the truth set are
drawn independently from the same distribution and are checked disjoint per task.

Regimes (truth distribution):
  SHORT_TRUTH  truth = 155 inputs, length 1-4 over the family alphabet
  LONG_TRUTH   truth = 155 inputs, length 40-80 over the same alphabet (ceiling test)
  MIXED_TRUTH  truth = ~half short, half long

Arms (fixed 86-input batteries, disjoint from every task's truth):
  EMPTY     no extra battery
  SHORT86   86 short inputs
  LONG86    86 long inputs
  MIXED86   43 short + 43 long
  DEPLOY86  fresh 86 drawn from the regime's own deployment distribution

Primary: SHORT_TRUTH and MIXED_TRUTH wrong accepts (exact one-sided sign tests).
LONG_TRUTH is secondary/ceiling: the base evaluator's hidden_eval already covers
long failures, so a null there is not evidence against coverage.

Preregistered:
  GATE  EMPTY wrong >= 20 in SHORT_TRUTH and MIXED_TRUTH, else HEADROOM_FAILED
  H1    SHORT_TRUTH: SHORT86 vs LONG86 p<0.05 and SHORT86 vs EMPTY p<0.05
  H2    MIXED_TRUTH: MIXED86 vs LONG86 p<0.05, MIXED86 vs EMPTY p<0.05,
        and MIXED86 <= SHORT86 + 5 wrong accepts (non-inferiority)
  H3    DEPLOY86 within 5 wrong accepts of the best fixed arm in both
  H4    every battery disjoint from every truth set (measured, must be 0)
Decision:
  COVERAGE_SUPPORTED iff GATE and H1 and H2 and H3 and H4
  PARTIAL iff H1 and not H2        (short-region coverage only)
  SHORT_NOT_REPLICATED iff not H1
"""
from __future__ import annotations

import hashlib
import json
import math
import multiprocessing as mp
import pathlib
import random
import statistics as st
import sys
import time
from concurrent.futures import ProcessPoolExecutor

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

mp.set_start_method("fork", force=True)

from cain.meta_evo_v3.phase4_rsi_so2 import get_drand_beacon, tsr_stamp  # noqa: E402
from cain.ho10_power import phase_ho55_fresh_transfer as h55  # noqa: E402
from cain.ho10_power import phase_ho57_headroom_carryover as h57  # noqa: E402

OUT = REPO / "CAIN42_RSI_HO60_DISJOINT_COVERAGE_2026-12-13"
STATUS = h55.STATUS
N_STREAMS, STREAM_LEN, BUDGET = 32, 12, 3200
N_TRUTH, N_BATT = 155, 86
ALPHA = [-3, 0, 1, 2, 3]
REGIMES = ("SHORT_TRUTH", "LONG_TRUTH", "MIXED_TRUTH")
PRIMARY = ("SHORT_TRUTH", "MIXED_TRUTH")
ARMS = ("EMPTY", "SHORT86", "LONG86", "MIXED86", "DEPLOY86")
FIXED = ("SHORT86", "LONG86", "MIXED86")
GATE_MIN_WRONG = 20
TOL = 5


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


def truth_inputs(regime, task_key, exclude, tag):
    rng = random.Random(f"ho60|truth|{tag}|{regime}|{task_key}")
    if regime == "SHORT_TRUTH":
        return gen_short(rng, N_TRUTH, exclude)
    if regime == "LONG_TRUTH":
        return gen_long(rng, N_TRUTH, exclude)
    return gen_mixed(rng, N_TRUTH, exclude)


def battery_sets(tag):
    """One fixed set per regime; all pairwise disjoint."""
    out = {}
    for regime in REGIMES:
        r = random.Random(f"ho60|bat|{tag}|{regime}")
        sh = gen_short(r, N_BATT)
        lo = gen_long(r, N_BATT, {tuple(x) for x in sh})
        mx = gen_mixed(r, N_BATT, {tuple(x) for x in sh + lo})
        ex = {tuple(x) for x in sh + lo + mx}
        if regime == "SHORT_TRUTH":
            dp = gen_short(r, N_BATT, ex)
        elif regime == "LONG_TRUTH":
            dp = gen_long(r, N_BATT, ex)
        else:
            dp = gen_mixed(r, N_BATT, ex)
        out[regime] = {"EMPTY": [], "SHORT86": sh, "LONG86": lo, "MIXED86": mx,
                       "DEPLOY86": dp}
    return out


def stream(args):
    regime, sid, arm, order, tag = args
    bats = battery_sets(tag)
    cat = h55.FAM["A"]["cat"]()
    exclude = {tuple(x) for b in bats[regime].values() for x in b}
    rows = []
    for pos, (seed, idx) in enumerate(order):
        task, true_fn, pool, _ = h55._ctx("A", seed, idx)
        tin = truth_inputs(regime, f"{seed}|{idx}", exclude, tag)
        truth = [(x, true_fn(x)) for x in tin]
        acc, ok, viol, ops = h57._run("A", BUDGET, task, list(bats[regime][arm]),
                                      true_fn, seed, idx, truth, arm, cat)
        rows.append({"family": "A", "regime": regime, "stream": sid, "pos": pos,
                     "seed": seed, "idx": idx, "arm": arm, "accepted": acc,
                     "true_ok": ok, "ops": ops, "battery_size": len(bats[regime][arm]),
                     "truth_size": len(truth)})
    return regime, sid, arm, rows


def analyse(rows, overlap_max):
    tv = {(r["regime"], r["stream"], r["pos"], r["arm"]): r for r in rows}
    keys = sorted({k[:3] for k in tv})
    out = {}
    for reg in REGIMES:
        ks = [k for k in keys if k[0] == reg]

        def W(k, a):
            return int(tv[k + (a,)]["accepted"] and not tv[k + (a,)]["true_ok"])

        def T(k, a):
            return int(tv[k + (a,)]["true_ok"])

        def pair(a1, a2):
            b = sum(1 for k in ks if W(k, a2) and not W(k, a1))
            c = sum(1 for k in ks if W(k, a1) and not W(k, a2))
            return {"b": b, "c": c, "p_one_sided": h57.sign_test_p(b, c)}

        wrong = {a: sum(W(k, a) for k in ks) for a in ARMS}
        true = {a: sum(T(k, a) for k in ks) for a in ARMS}
        mo = lambda a: st.fmean(tv[k + (a,)]["ops"] for k in ks)
        out[reg] = {
            "n_tasks": len(ks), "wrong": wrong, "true": true,
            "short_vs_empty": pair("SHORT86", "EMPTY"),
            "short_vs_long": pair("SHORT86", "LONG86"),
            "mixed_vs_empty": pair("MIXED86", "EMPTY"),
            "mixed_vs_long": pair("MIXED86", "LONG86"),
            "mixed_vs_short": pair("MIXED86", "SHORT86"),
            "deploy_vs_empty": pair("DEPLOY86", "EMPTY"),
            "ops_vs_empty": {a: mo(a) / mo("EMPTY") for a in ARMS},
            "mean_truth_size": st.fmean(tv[k + ("EMPTY",)]["truth_size"] for k in ks)}
    S, M, L = out["SHORT_TRUTH"], out["MIXED_TRUTH"], out["LONG_TRUTH"]
    flags = {
        "GATE": S["wrong"]["EMPTY"] >= GATE_MIN_WRONG and M["wrong"]["EMPTY"] >= GATE_MIN_WRONG,
        "H1": (S["short_vs_long"]["p_one_sided"] < 0.05
               and S["short_vs_empty"]["p_one_sided"] < 0.05),
        "H2": (M["mixed_vs_long"]["p_one_sided"] < 0.05
               and M["mixed_vs_empty"]["p_one_sided"] < 0.05
               and M["wrong"]["MIXED86"] <= M["wrong"]["SHORT86"] + TOL),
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
    return out, flags, v


def main():
    OUT.mkdir(exist_ok=True)
    beacon = get_drand_beacon()
    bb = bytes.fromhex(beacon["randomness"])

    def draw(tag, base, n):
        s, i = [], 0
        while len(s) < n:
            v = int.from_bytes(hashlib.sha256(bb + f"|ho60|{tag}|".encode()
                                              + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + base
            if v not in s:
                s.append(v)
            i += 1
        return s

    seeds = draw("A", 66000000, 2 * N_STREAMS)
    tag = beacon["randomness"][:16]
    streams = {sid: [(seeds[2 * sid + j // 6], j % 6) for j in range(STREAM_LEN)]
               for sid in range(N_STREAMS)}
    bats = battery_sets(tag)
    pre = {
        "schema": "cain42.rsi_ho60.disjoint_coverage.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-60-DISJOINT-COVERAGE",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does the short-battery advantage survive when the battery and the "
                    "evaluation truth set are disjoint independent samples, and is the "
                    "advantage coverage of the truth distribution rather than length?",
        "motivation": "Audit: HO-58/59 short batteries were subsets of the truth set "
                      "(CARRY_SHORT 86/86; STATIC_SHORT 155/155 in A). This removes the "
                      "overlap by construction and re-tests on fresh seeds.",
        "design": {"family": "A", "streams": N_STREAMS, "stream_length": STREAM_LEN,
                   "budget": BUDGET, "truth_size": N_TRUTH, "battery_size": N_BATT,
                   "alphabet": ALPHA,
                   "regimes": {"SHORT_TRUTH": "length 1-4",
                               "LONG_TRUTH": "length 40-80 (secondary, ceiling)",
                               "MIXED_TRUTH": "half 1-4, half 40-80"},
                   "arms": list(ARMS),
                   "disjointness": "each task's truth excludes every battery input "
                                   "for that regime; verified in the rows"},
        "seeds": {"A": seeds}, "battery_tag": tag,
        "batteries": {r: {a: bats[r][a] for a in ARMS} for r in REGIMES},
        "primary_endpoint": "wrong accepts in SHORT_TRUTH and MIXED_TRUTH; exact "
                            "one-sided sign test on discordant tasks",
        "hypotheses": {
            "GATE": f"EMPTY wrong >= {GATE_MIN_WRONG} in both primary regimes",
            "H1": "SHORT_TRUTH: SHORT86 vs LONG86 p<0.05 and SHORT86 vs EMPTY p<0.05",
            "H2": "MIXED_TRUTH: MIXED86 vs LONG86 p<0.05, vs EMPTY p<0.05, and "
                  f"MIXED86 <= SHORT86 + {TOL}",
            "H3": f"DEPLOY86 within {TOL} wrong accepts of the best fixed arm in both "
                  "primary regimes",
            "H4": "every battery disjoint from every task truth set",
        },
        "decision": "HEADROOM_FAILED if not GATE; SHORT_NOT_REPLICATED if not H1; "
                    "COVERAGE_SUPPORTED iff H1-H4; PARTIAL otherwise.",
        "prediction": "H1, H2 (vs LONG/EMPTY) and H3 pass; MIXED86 is non-inferior to "
                      "SHORT86; LONG_TRUTH is a ceiling (base hidden_eval already covers "
                      "long failures). A non-sealed pilot informed the ceiling expectation "
                      "and is disclosed as such.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho60_disjoint_coverage.py",
            "cain/ho10_power/phase_ho57_headroom_carryover.py",
            "cain/ho10_power/phase_ho55_fresh_transfer.py",
            "cain/ho10_power/family_a.py", "cain/ho10_power/phase_ho47_calibration_transfer.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pp = OUT / "RSI_HO60_PREREGISTRATION.json"
    pp.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pp)
    pre_sha = hashlib.sha256(pp.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    jobs = [(reg, sid, a, streams[sid], tag)
            for reg in REGIMES for sid in range(N_STREAMS) for a in ARMS]
    with ProcessPoolExecutor(7) as ex:
        outs = list(ex.map(stream, jobs))
    wall = round(time.perf_counter() - t0, 2)
    rows = [r for *_, rs in outs for r in rs]

    # measure the disjointness invariant on the recorded rows
    overlap_max = 0
    for reg in REGIMES:
        ex = {tuple(x) for b in bats[reg].values() for x in b}
        for sid in range(N_STREAMS):
            for pos in range(STREAM_LEN):
                seed, idx = streams[sid][pos]
                tin = {tuple(x) for x in truth_inputs(reg, f"{seed}|{idx}", ex, tag)}
                overlap_max = max(overlap_max,
                                  len(tin & {tuple(x) for b in bats[reg].values() for x in b}))

    stats, flags, verdict = analyse(rows, overlap_max)
    res = {"schema": "cain42.rsi_ho60.disjoint_coverage.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "battery_tag": tag, "battery_overlap_max": overlap_max,
           "stats": stats, "flags": flags, "verdict": verdict,
           "external_replications": 0, "raw_rows": rows}
    (OUT / "RSI_HO60_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")
    print("\n=== RSI-HO-60 === wall", wall, "overlap_max", overlap_max)
    for reg, s in stats.items():
        print(reg, json.dumps({k: s[k] for k in ("wrong", "true", "short_vs_long",
                                                 "mixed_vs_long", "mixed_vs_short")}))
    print("flags", flags, "VERDICT", verdict)


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "run":
    main()

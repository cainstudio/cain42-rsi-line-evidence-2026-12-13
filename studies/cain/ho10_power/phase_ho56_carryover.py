"""RSI-HO-56 — does self-repair compound across families?

HO-53..55: an evaluator that adds its own detected counterexamples to its acceptance
battery improves later tasks in the SAME family. HO-56 asks whether what it learned
on family B gives a head start on family A — the first carry-over (second-order)
test of the mechanism.

Protocol (fresh beacon seeds for both families):
  1. Run a 96-task family-B ONLINE stream; keep the harvested battery H_B.
  2. Run a 96-task family-A stream with four arms, same tasks/order/search RNG:
       BASE        pool(task)
       EMPTY       pool(task) + A-harvest, starting EMPTY      (HO-55 design)
       CARRY       pool(task) + H_B + A-harvest
       CARRY_RAND  pool(task) + |H_B| random B-distribution inputs + A-harvest
     (CARRY_RAND's own A-harvest is real; only the carried part is random, so the
      control isolates the CONTENT of what was carried.)

Preregistered (all on the FIRST HALF of the A stream, where EMPTY has not learned much)
  C1 CARRY-OVER : mean(CARRY - EMPTY) >= 0.05, task-bootstrap CI excluding 0
  C2 CONTENT    : mean(CARRY - CARRY_RAND) > 0, task-bootstrap CI excluding 0
  C3 NO HARM    : full-stream mean(CARRY - EMPTY) >= -0.02
  C4 COST       : mean ops(CARRY) <= 3.0 * mean ops(BASE)

  CARRYOVER_SUPPORTED iff C1 and C3 and C4; CONTENT_SPECIFIC iff C2.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import random
import statistics as st
import sys
import time
from concurrent.futures import ProcessPoolExecutor

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.meta_evo_v3.phase4_rsi_so2 import get_drand_beacon, tsr_stamp  # noqa: E402
from cain.ho10_power import phase_ho55_fresh_transfer as h55  # noqa: E402

OUT = REPO / "CAIN42_RSI_HO56_CARRYOVER_2026-12-13"
STATUS = h55.STATUS
N_SEEDS, N_TASKS = 16, 6


def _harvest_b(order):
    cat = h55.FAM["B"]["cat"]()
    acc, seen, rows = [], set(), []
    for pos, (seed, idx) in enumerate(order):
        task, true_fn, pool, truth = h55._ctx("B", seed, idx)
        a, ok, viol, ops = h55._run("B", task, list(pool) + acc, true_fn, seed, idx, truth, "ONLINE", cat)
        rows.append({"family": "B", "pos": pos, "seed": seed, "idx": idx, "arm": "ONLINE",
                     "accepted": a, "true_ok": ok, "ops": ops, "battery_size": len(pool) + len(acc)})
        for x in viol[:h55.CAP_PER_TASK]:
            t = tuple(x)
            if t not in seen and len(acc) < h55.CAP_TOTAL:
                seen.add(t)
                acc.append(list(x))
    return acc, rows


def _rand_b(n):
    out, j = [], 0
    while len(out) < n:
        out += h55.FAM["B"]["pool"](random.Random(f"ho56|carryrand|{j}"))[:36]
        j += 1
    return out[:n]


def _arm_stream(args):
    arm, order, carried = args
    cat = h55.FAM["A"]["cat"]()
    own, seen, rows = [], set(), []
    for pos, (seed, idx) in enumerate(order):
        task, true_fn, pool, truth = h55._ctx("A", seed, idx)
        inp = list(pool) + ([] if arm == "BASE" else list(carried) + own)
        a, ok, viol, ops = h55._run("A", task, inp, true_fn, seed, idx, truth, arm, cat)
        rows.append({"family": "A", "pos": pos, "seed": seed, "idx": idx, "arm": arm,
                     "accepted": a, "true_ok": ok, "ops": ops, "battery_size": len(inp)})
        if arm != "BASE":
            for x in viol[:h55.CAP_PER_TASK]:
                t = tuple(x)
                if t not in seen and len(own) < h55.CAP_TOTAL:
                    seen.add(t)
                    own.append(list(x))
    return arm, rows, len(own)


def _boot(vals, seed, n=4000):
    rng = random.Random(seed)
    bs = sorted(st.fmean(rng.choice(vals) for _ in range(len(vals))) for _ in range(n))
    return [round(bs[int(0.025 * n)], 6), round(bs[int(0.975 * n) - 1], 6)]


def main():
    OUT.mkdir(exist_ok=True)
    beacon = get_drand_beacon()
    b = bytes.fromhex(beacon["randomness"])
    seeds = {}
    for fam, base in (("B", 57000000), ("A", 58000000)):
        s, i = [], 0
        while len(s) < N_SEEDS:
            v = int.from_bytes(hashlib.sha256(b + f"|ho56|{fam}|".encode() + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + base
            if v not in s:
                s.append(v)
            i += 1
        seeds[fam] = s
    orders = {f: [(s, k) for s in seeds[f] for k in range(N_TASKS)] for f in seeds}
    pre = {
        "schema": "cain42.rsi_ho56.carryover.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-56-CARRYOVER",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does a counterexample battery self-harvested on family B give the "
                    "evaluator a head start on family A?",
        "seeds": seeds, "budgets": h55.BUDGETS,
        "arms_on_A": {"BASE": "pool", "EMPTY": "pool + A-harvest (starts empty)",
                      "CARRY": "pool + H_B + A-harvest",
                      "CARRY_RAND": "pool + |H_B| random B-distribution inputs + A-harvest"},
        "hypotheses": {
            "C1": "first-half A: mean(CARRY-EMPTY) >= 0.05, task-bootstrap CI excl 0",
            "C2": "first-half A: mean(CARRY-CARRY_RAND) > 0, task-bootstrap CI excl 0",
            "C3": "full A stream: mean(CARRY-EMPTY) >= -0.02",
            "C4": "mean ops(CARRY) <= 3.0 * mean ops(BASE)",
        },
        "decision": "CARRYOVER_SUPPORTED iff C1,C3,C4; CONTENT_SPECIFIC iff C2; else "
                    "CARRYOVER_NOT_SUPPORTED (self-repair is family-local).",
        "prediction": "Skeptical: B counterexamples are inputs that broke B-shaped wrong "
                      "programs; A's wrong programs differ. I predict C1 FAILS (gain < 0.05) "
                      "and the mechanism is family-local.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho56_carryover.py", "cain/ho10_power/phase_ho55_fresh_transfer.py",
            "cain/ho10_power/family_a.py", "cain/ho10_power/phase_ho47_calibration_transfer.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pp = OUT / "RSI_HO56_PREREGISTRATION.json"
    pp.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pp)
    pre_sha = hashlib.sha256(pp.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    h_b, b_rows = _harvest_b(orders["B"])
    rand_carry = _rand_b(len(h_b))
    print("H_B size", len(h_b), flush=True)
    jobs = [("BASE", orders["A"], []), ("EMPTY", orders["A"], []),
            ("CARRY", orders["A"], h_b), ("CARRY_RAND", orders["A"], rand_carry)]
    with ProcessPoolExecutor(4) as ex:
        outs = list(ex.map(_arm_stream, jobs))
    wall = round(time.perf_counter() - t0, 2)

    rows = list(b_rows)
    tv, own = {}, {}
    for arm, r, n in outs:
        rows += r
        own[arm] = n
        for x in r:
            tv[(x["pos"], arm)] = x
    t = lambda p, a: float(tv[(p, a)]["true_ok"])
    first, full = range(48), range(96)
    d1 = [t(p, "CARRY") - t(p, "EMPTY") for p in first]
    d2 = [t(p, "CARRY") - t(p, "CARRY_RAND") for p in first]
    d3 = [t(p, "CARRY") - t(p, "EMPTY") for p in full]
    ci1, ci2 = _boot(d1, 20261561), _boot(d2, 20261562)
    mo = lambda a: st.fmean([tv[(p, a)]["ops"] for p in full])
    C1 = st.fmean(d1) >= 0.05 and ci1[0] > 0
    C2 = st.fmean(d2) > 0 and ci2[0] > 0
    C3 = st.fmean(d3) >= -0.02
    C4 = mo("CARRY") <= 3.0 * mo("BASE")
    verdict = "CARRYOVER_SUPPORTED" if (C1 and C3 and C4) else "CARRYOVER_NOT_SUPPORTED"
    attribution = "CONTENT_SPECIFIC" if C2 else "CONTENT_NOT_ESTABLISHED"
    truth = {a: {"first": round(st.fmean([t(p, a) for p in first]), 6),
                 "second": round(st.fmean([t(p, a) for p in range(48, 96)]), 6),
                 "all": round(st.fmean([t(p, a) for p in full]), 6)}
             for a in ("BASE", "EMPTY", "CARRY", "CARRY_RAND")}
    res = {"schema": "cain42.rsi_ho56.carryover.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "seeds": seeds, "H_B_size": len(h_b), "own_harvest": own, "true": truth,
           "C1_mean": round(st.fmean(d1), 6), "C1_ci": ci1,
           "C2_mean": round(st.fmean(d2), 6), "C2_ci": ci2,
           "C3_mean": round(st.fmean(d3), 6),
           "ops_ratio_carry_over_base": round(mo("CARRY") / mo("BASE"), 4),
           "flags": {"C1": C1, "C2": C2, "C3": C3, "C4": C4},
           "verdict": verdict, "attribution": attribution,
           "external_replications": 0, "raw_rows": rows}
    (OUT / "RSI_HO56_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")
    print("\n=== RSI-HO-56 === wall", wall, "H_B", len(h_b), "own", own)
    for a, v in truth.items():
        print(f"  {a:10s} first {v['first']:.3f} second {v['second']:.3f} all {v['all']:.3f}")
    print(f"  C1 {st.fmean(d1):+.4f} CI {ci1} -> {C1}")
    print(f"  C2 {st.fmean(d2):+.4f} CI {ci2} -> {C2}")
    print(f"  C3 {st.fmean(d3):+.4f} -> {C3}   C4 {res['ops_ratio_carry_over_base']} -> {C4}")
    print("  VERDICT", verdict, "|", attribution)


if __name__ == "__main__":
    main()

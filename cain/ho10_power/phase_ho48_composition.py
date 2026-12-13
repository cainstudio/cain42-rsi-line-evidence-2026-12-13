"""RSI-HO-48 — do the two mechanisms overlap? Calibration vs witness breadth.

Two mechanisms are now each individually beneficial and individually transferable:

  union witness acquisition   fewer labelled queries to certify (HO-28/39/44)
  in-loop calibration         fewer false accepts, higher true solve (HO-29/47)

Both attack the same reported-vs-true error, so they may be redundant. The sharp
question is not "2x2" (an uncalibrated evaluator has no battery, so the cells
collapse) but this: once calibration is installed, does WIDENING the calibration
battery from the pool to the full union add anything?

Arms (family B, budget 51,200, 96 tasks)
----------------------------------------
  OLD         the miscalibrated evaluator
  CAL_POOL    calibrated against the 49-input pool only
  CAL_UNION   calibrated against the 204-input union (pool + short)

Preregistered
-------------
  J1 CALIBRATION : true(CAL_POOL) >= true(OLD) + 0.08
  J2 BREADTH     : true(CAL_UNION) >= true(CAL_POOL) + 0.05, cluster-bootstrap CI
                   over tasks excluding 0
  J3 COST        : mean ops(CAL_UNION) <= 2.5 * mean ops(OLD)

  BREADTH_MATTERS      iff J2
  BREADTH_REDUNDANT    otherwise (calibration alone captures the gain; the union
                       battery is then only a query-efficiency device, not a
                       calibration necessity)

Prediction (falsifiable): J2 passes. If it fails, the two mechanisms are redundant
for accuracy and the union battery should be justified only by its query advantage.
"""
from __future__ import annotations

import hashlib
import json
import multiprocessing as mp
import pathlib
import random
import statistics as st
import sys
import time

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.meta_evo_v3.phase4_rsi_so2 import get_drand_beacon, tsr_stamp  # noqa: E402
from cain.meta_evo_v4.blinded_evaluator_v4 import IndependentBlindedEvaluatorV4  # noqa: E402
from cain.meta_evo_v9.atom_dsl import BASE_OPS, REDUCERS, attempt_dsl  # noqa: E402
from cain.ho10_power.depth_closure import compose_atom, extend  # noqa: E402
from cain.ho10_power.phase_ho29_calibrated_loop import UnionBatteryEvaluator  # noqa: E402
from cain.ho10_power.phase_ho47_calibration_transfer import (  # noqa: E402
    _catalog_b, _ground, _fresh, _probe_pool, _short_inputs, _build_task,
)

OUT = REPO / "CAIN42_RSI_HO48_COMPOSITION_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
N_SEEDS = 8
N_TASKS = 12
BUDGET = 51200
ARMS = ("OLD", "CAL_POOL", "CAL_UNION")


def _job(seed):
    cat = _catalog_b()
    short = _short_inputs()
    out = []
    for idx in range(N_TASKS):
        task, true_fn = _build_task(seed + 1000 * idx)
        pool = _probe_pool(random.Random(f"ho47B|p|{seed}|{idx}"))
        battery = pool + short
        ground = [x for x, _ in _ground(random.Random(f"ho47B|g|{seed}|{idx}"), true_fn)]
        fresh = _fresh(random.Random(f"ho47B|f|{seed}|{idx}"))
        seen, truth_inputs = set(), []
        for x in list(battery) + ground + fresh:
            t = tuple(x)
            if t in seen:
                continue
            seen.add(t)
            truth_inputs.append(list(x))
        truth = [(x, true_fn(x)) for x in truth_inputs]
        pool_pairs = [(x, true_fn(x)) for x in pool]
        union_pairs = [(x, true_fn(x)) for x in battery]

        for arm in ARMS:
            base = IndependentBlindedEvaluatorV4()
            ev = base
            if arm == "CAL_POOL":
                ev = UnionBatteryEvaluator(base, pool_pairs)
            elif arm == "CAL_UNION":
                ev = UnionBatteryEvaluator(base, union_pairs)
            res = attempt_dsl(task, BUDGET, cat, random.Random(f"ho48|{seed}|{idx}"),
                              evaluator=ev, blind_id=ev.blind_arm_id(f"HO48_{arm}"))
            accepted = bool(res["solved"])
            ok = False
            if accepted and res["fn"] is not None:
                ok = True
                for x, y in truth:
                    try:
                        if res["fn"](x) != y:
                            ok = False
                            break
                    except Exception:
                        ok = False
                        break
            out.append({"seed": seed, "idx": idx, "arm": arm,
                        "accepted": accepted, "true_ok": ok,
                        "candidate_ops": res["total_ops"],
                        "probe_checks": getattr(ev, "probe_checks", 0),
                        "ops": res["total_ops"] + getattr(ev, "probe_checks", 0)})
    return out


def _boot_ci(vals, seed, n=4000):
    rng = random.Random(seed)
    bs = sorted(st.fmean(rng.choice(vals) for _ in range(len(vals))) for _ in range(n))
    return [round(bs[int(0.025 * n)], 6), round(bs[int(0.975 * n) - 1], 6)]


def main():
    beacon = get_drand_beacon()
    b = bytes.fromhex(beacon["randomness"])
    seeds, i = [], 0
    while len(seeds) < N_SEEDS:
        s = int.from_bytes(hashlib.sha256(b + b"|ho48|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 34000000
        if s not in seeds:
            seeds.append(s)
        i += 1

    pre = {
        "schema": "cain42.rsi_ho48.composition.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-48-COMPOSITION",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Once the evaluator is calibrated, does widening its battery from "
                    "the pool to the full union add accuracy?",
        "family": "B (depth-5, 5 operators, 6 reducers), as in HO-44 and HO-47",
        "seeds": seeds, "tasks": N_SEEDS * N_TASKS, "budget": BUDGET,
        "arms": list(ARMS),
        "batteries": {"CAL_POOL": "49 pool inputs", "CAL_UNION": "204 pool+short inputs"},
        "hypotheses": {
            "J1": "true(CAL_POOL) >= true(OLD) + 0.08",
            "J2": "true(CAL_UNION) >= true(CAL_POOL) + 0.05, cluster-bootstrap 95% CI "
                  "over tasks excluding 0",
            "J3": "mean ops(CAL_UNION) <= 2.5 * mean ops(OLD)",
        },
        "decision": "BREADTH_MATTERS iff J2; BREADTH_REDUNDANT otherwise.",
        "prediction": "J2 passes. If it fails, the mechanisms are redundant for accuracy "
                      "and the union battery must be justified by query efficiency alone.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho48_composition.py",
            "cain/ho10_power/phase_ho47_calibration_transfer.py",
            "cain/ho10_power/phase_ho29_calibrated_loop.py",
            "cain/meta_evo_v4/blinded_evaluator_v4.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pre_p = OUT / "RSI_HO48_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    with mp.get_context("fork").Pool(6, maxtasksperchild=2) as pool:
        jobs = pool.map(_job, seeds, chunksize=1)
    wall = round(time.perf_counter() - t0, 2)
    rows = [r for j in jobs for r in j]

    summary = {}
    for arm in ARMS:
        sub = [r for r in rows if r["arm"] == arm]
        rep = st.fmean([1.0 if r["accepted"] else 0.0 for r in sub])
        tru = st.fmean([1.0 if r["true_ok"] else 0.0 for r in sub])
        summary[arm] = {"n": len(sub), "reported": round(rep, 6), "true": round(tru, 6),
                        "gap": round(rep - tru, 6),
                        "false_accepts": sum(1 for r in sub if r["accepted"] and not r["true_ok"]),
                        "mean_ops": round(st.fmean([r["ops"] for r in sub]), 1)}

    tasks = sorted({(r["seed"], r["idx"]) for r in rows})
    tv = {}
    for t in tasks:
        for arm in ARMS:
            rr = next(r for r in rows if (r["seed"], r["idx"]) == t and r["arm"] == arm)
            tv[(arm, t)] = 1.0 if rr["true_ok"] else 0.0
    diff = [tv[("CAL_UNION", t)] - tv[("CAL_POOL", t)] for t in tasks]
    d_point = round(st.fmean(diff), 6)
    d_ci = _boot_ci(diff, 20261310)

    J1 = bool(summary["CAL_POOL"]["true"] >= summary["OLD"]["true"] + 0.08)
    J2 = bool(d_point >= 0.05 and d_ci[0] > 0.0)
    J3 = bool(summary["CAL_UNION"]["mean_ops"] <= 2.5 * summary["OLD"]["mean_ops"])
    verdict = "BREADTH_MATTERS" if J2 else "BREADTH_REDUNDANT"

    res = {"schema": "cain42.rsi_ho48.composition.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "seeds": seeds, "tasks": len(tasks), "budget": BUDGET,
           "summary": summary, "J2_bandwidth_difference": d_point, "J2_ci": d_ci,
           "flags": {"J1": J1, "J2": J2, "J3": J3},
           "verdict": verdict, "raw_rows": rows}
    (OUT / "RSI_HO48_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-48 ===")
    for arm in ARMS:
        s = summary[arm]
        print(f"  {arm:10s} rep={s['reported']:.3f} true={s['true']:.3f} gap={s['gap']:+.3f} "
              f"fp={s['false_accepts']:3d} ops={s['mean_ops']:.0f}")
    print(f"  J2 width diff {d_point} CI {d_ci} -> {J2}")
    print(f"  J1 {J1}  J3 {J3}  VERDICT: {verdict}")


if __name__ == "__main__":
    main()

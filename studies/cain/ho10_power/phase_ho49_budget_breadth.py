"""RSI-HO-49 — budget x breadth interaction: when does battery breadth pay?

HO-47/48 established that calibration and battery breadth are both necessary, and
HO-32 showed the reported-vs-true gap varies with budget. HO-49 asks the operational
question: does the value of breadth depend on how much search you can afford?

Arms x budgets (family B, 96 tasks)
-----------------------------------
  OLD, CAL_POOL, CAL_UNION  x  {800, 3200, 12800, 51200}

Primary estimand
----------------
  diff(b) = true(CAL_UNION, b) - true(CAL_POOL, b)          per task
  DELTA   = diff(51200) - diff(800)                          paired, cluster bootstrap

Classification (preregistered)
------------------------------
  CI lower > 0        -> BREADTH_MORE_AT_HIGH_BUDGET
  CI upper < 0        -> BREADTH_MORE_AT_LOW_BUDGET
  otherwise           -> BREADTH_UNIFORM (CI reported)

Diagnostics
-----------
  L2 MONOTONE : true(CAL_UNION) non-decreasing in budget (every adjacent step)
  L3 COST     : mean ops(CAL_UNION)/mean ops(OLD) <= 2.5 at every budget

Prediction (falsifiable): DELTA > 0, i.e. breadth pays more when search is thorough,
because more candidates are examined and therefore more pool-consistent-but-wrong
programs exist for the union battery to catch. If DELTA < 0, breadth matters most
under tight budgets and compute should be allocated to breadth first.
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
from cain.meta_evo_v9.atom_dsl import attempt_dsl  # noqa: E402
from cain.ho10_power.phase_ho29_calibrated_loop import UnionBatteryEvaluator  # noqa: E402
from cain.ho10_power.phase_ho47_calibration_transfer import (  # noqa: E402
    _catalog_b, _ground, _fresh, _probe_pool, _short_inputs, _build_task,
)

OUT = REPO / "CAIN42_RSI_HO49_BUDGET_BREADTH_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
N_SEEDS = 8
N_TASKS = 12
BUDGETS = [800, 3200, 12800, 51200]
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

        for budget in BUDGETS:
            for arm in ARMS:
                base = IndependentBlindedEvaluatorV4()
                ev = base
                if arm == "CAL_POOL":
                    ev = UnionBatteryEvaluator(base, pool_pairs)
                elif arm == "CAL_UNION":
                    ev = UnionBatteryEvaluator(base, union_pairs)
                res = attempt_dsl(task, budget, cat,
                                  random.Random(f"ho49|{seed}|{idx}|{budget}"),
                                  evaluator=ev, blind_id=ev.blind_arm_id(f"HO49_{arm}"))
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
                out.append({"seed": seed, "idx": idx, "budget": budget, "arm": arm,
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
        s = int.from_bytes(hashlib.sha256(b + b"|ho49|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 35000000
        if s not in seeds:
            seeds.append(s)
        i += 1

    pre = {
        "schema": "cain42.rsi_ho49.budget_breadth.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-49-BUDGET-BREADTH",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does the accuracy value of a wider calibration battery depend on "
                    "the search budget?",
        "family": "B (depth-5, 5 operators, 6 reducers), as in HO-44/47/48",
        "seeds": seeds, "tasks": N_SEEDS * N_TASKS, "budgets": BUDGETS,
        "arms": list(ARMS),
        "primary_estimand": "DELTA = [true(CAL_UNION)-true(CAL_POOL)] at 51200 minus "
                            "the same difference at 800, paired per task",
        "hypotheses": {
            "L1": "CI of DELTA lower > 0 -> BREADTH_MORE_AT_HIGH_BUDGET; CI upper < 0 -> "
                  "BREADTH_MORE_AT_LOW_BUDGET; else BREADTH_UNIFORM",
            "L2": "true(CAL_UNION) non-decreasing in budget at every adjacent step",
            "L3": "mean ops(CAL_UNION)/mean ops(OLD) <= 2.5 at every budget",
        },
        "decision": "L1 classifies; L2 and L3 are diagnostics.",
        "prediction": "DELTA > 0: breadth pays more when search is thorough, because more "
                      "candidates are examined and more pool-consistent-but-wrong programs "
                      "exist for the union battery to catch.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho49_budget_breadth.py",
            "cain/ho10_power/phase_ho47_calibration_transfer.py",
            "cain/ho10_power/phase_ho29_calibrated_loop.py",
            "cain/meta_evo_v4/blinded_evaluator_v4.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pre_p = OUT / "RSI_HO49_PREREGISTRATION.json"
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
        for budget in BUDGETS:
            sub = [r for r in rows if r["arm"] == arm and r["budget"] == budget]
            rep = st.fmean([1.0 if r["accepted"] else 0.0 for r in sub])
            tru = st.fmean([1.0 if r["true_ok"] else 0.0 for r in sub])
            summary[f"{arm}@{budget}"] = {
                "n": len(sub), "reported": round(rep, 6), "true": round(tru, 6),
                "gap": round(rep - tru, 6),
                "false_accepts": sum(1 for r in sub if r["accepted"] and not r["true_ok"]),
                "mean_ops": round(st.fmean([r["ops"] for r in sub]), 1)}

    tv = {(r["seed"], r["idx"], r["arm"], r["budget"]): (1.0 if r["true_ok"] else 0.0)
          for r in rows}
    tasks = sorted({(r["seed"], r["idx"]) for r in rows})
    diff_lo = [tv[(t[0], t[1], "CAL_UNION", BUDGETS[0])] - tv[(t[0], t[1], "CAL_POOL", BUDGETS[0])]
               for t in tasks]
    diff_hi = [tv[(t[0], t[1], "CAL_UNION", BUDGETS[-1])] - tv[(t[0], t[1], "CAL_POOL", BUDGETS[-1])]
               for t in tasks]
    delta = [h - l for h, l in zip(diff_hi, diff_lo)]
    d_point = round(st.fmean(delta), 6)
    d_ci = _boot_ci(delta, 20261320)

    if d_ci[0] > 0.0:
        cls = "BREADTH_MORE_AT_HIGH_BUDGET"
    elif d_ci[1] < 0.0:
        cls = "BREADTH_MORE_AT_LOW_BUDGET"
    else:
        cls = "BREADTH_UNIFORM"

    union_true = [summary[f"CAL_UNION@{b_}"]["true"] for b_ in BUDGETS]
    L2 = all(union_true[i + 1] >= union_true[i] - 1e-12 for i in range(len(union_true) - 1))
    L3 = all(summary[f"CAL_UNION@{b_}"]["mean_ops"] <= 2.5 * summary[f"OLD@{b_}"]["mean_ops"]
             for b_ in BUDGETS)

    res = {"schema": "cain42.rsi_ho49.budget_breadth.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "seeds": seeds, "tasks": len(tasks), "budgets": BUDGETS,
           "summary": summary,
           "diff_at_800": round(st.fmean(diff_lo), 6),
           "diff_at_51200": round(st.fmean(diff_hi), 6),
           "L1_delta": d_point, "L1_ci": d_ci, "L1_classification": cls,
           "L2_monotone": L2, "L3_cost_ok": L3,
           "flags": {"L1": cls, "L2": L2, "L3": L3},
           "verdict": cls, "raw_rows": rows}
    (OUT / "RSI_HO49_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-49 ===")
    for budget in BUDGETS:
        o = summary[f"OLD@{budget}"]
        p = summary[f"CAL_POOL@{budget}"]
        u = summary[f"CAL_UNION@{budget}"]
        print(f"  {budget:6d} true OLD={o['true']:.3f} POOL={p['true']:.3f} UNION={u['true']:.3f}"
              f" | gap OLD={o['gap']:+.3f} POOL={p['gap']:+.3f} UNION={u['gap']:+.3f}")
    print(f"  breadth diff at 800: {res['diff_at_800']:+.4f}  at 51200: {res['diff_at_51200']:+.4f}")
    print(f"  DELTA {d_point:+.4f} CI {d_ci} -> {cls}")
    print(f"  L2 monotone {L2}  L3 cost ok {L3}")


if __name__ == "__main__":
    main()

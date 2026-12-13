"""RSI-HO-32 — truth-set repair and a clean calibration measurement.

HO-31 disclosed an asymmetry: its 140-probe "ground truth" was not a superset of
the 204-probe union battery, so a program correctly rejected by the battery could
be scored as a true solve. That biases the OLD arm's true rate upward.

This study repairs the instrument: TRUTH = ground ∪ battery ∪ fresh (a strict
superset of every input any evaluator checks), then re-measures the four-budget
calibration curve with cluster-bootstrap CIs over tasks.

Design: same 8 seeds x 6 depth-4 calibrated tasks as HO-31, budgets
{800, 3200, 12800, 51200}, arms OLD and UNION_BATTERY.

Preregistered
-------------
  T1 STRUCTURE : |truth| > |battery| and battery ⊆ truth for every task
  T2 REPAIR    : with superset truth, no UNION-accepted program is scored wrong
                 (gap_UNION == 0 at every budget)
  T3 ESTIMATE  : OLD gap at every budget reported with a cluster-bootstrap 95% CI;
                 the shape is classified non-monotone iff the CI of
                 gap(800) - gap(51200) straddles zero or is negative
  TRUTH_REPAIR_SUPPORTED iff T1 and T2.
"""
from __future__ import annotations

import hashlib
import itertools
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
from cain.meta_evo_v9.atom_dsl import BASE_OPS, REDUCERS, attempt_dsl, build_atom_catalog  # noqa: E402
from cain.ho10_power.depth_closure import (  # noqa: E402
    build_tasks_from_specs, calibrated_depth4_specs, compose_atom, extend,
)
from cain.ho10_power.phase_ho22_witness_repair import (  # noqa: E402
    _ground, _matches, _probe_pool,
)
from cain.ho10_power.phase_ho29_calibrated_loop import UnionBatteryEvaluator  # noqa: E402

OUT = REPO / "CAIN42_RSI_HO32_TRUTH_REPAIR_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
N_SEEDS = 8
N_TASKS = 6
BUDGETS = [800, 3200, 12800, 51200]
ALPHABET = [-3, 0, 1, 2, 3]
POOL = [2, 3, 5, 7, 11, 13, -3, -5, -7, 0, 1, 4, 6, 9, 15, -2, 8, -4]


def _short_inputs():
    return [list(t) for n in (1, 2, 3) for t in itertools.product(ALPHABET, repeat=n)]


def _fresh_inputs(rng, n=100):
    xs = []
    xs += [[rng.choice(POOL) for _ in range(rng.randint(5, 80))] for _ in range(n - 20)]
    xs += [[rng.randint(-10**6, 10**6) for _ in range(rng.randint(5, 40))] for _ in range(10)]
    xs += [[7] * 12, [0] * 12, [-3] * 12, [1, -1] * 8, [0] * 15,
           [-5, 5] * 10, [3] * 20, list(range(20))]
    return xs


def _seed_int(*parts):
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


def _boot_ci(vals, seed):
    rng = random.Random(seed)
    n = len(vals)
    bs = sorted(st.fmean(rng.choice(vals) for _ in range(n)) for _ in range(2000))
    return [round(bs[50], 6), round(bs[1949], 6)]


def _job(seed):
    l1 = build_atom_catalog(depth=2)
    l2, _ = extend(l1, BASE_OPS)
    l3, _ = extend(l2, BASE_OPS)
    specs = calibrated_depth4_specs(seed, N_TASKS, l2, "ho19")
    tasks = build_tasks_from_specs(seed + 777, specs, "ho19held")
    short = _short_inputs()
    out = []
    for idx, t in enumerate(tasks):
        names, red = specs[idx]
        atom = compose_atom(names)
        true_fn = lambda xs, _a=atom, _r=REDUCERS[red]: _r(_a(xs))
        battery = _probe_pool(random.Random(f"ho32|b|{seed}|{idx}")) + short
        ground = [x for x, _ in _ground(random.Random(f"ho32|g|{seed}|{idx}"), true_fn)]
        fresh = _fresh_inputs(random.Random(f"ho32|f|{seed}|{idx}"))
        truth_inputs = list(dict.fromkeys([tuple(x) for x in battery + ground + fresh]))
        truth = [(list(x), true_fn(list(x))) for x in truth_inputs]
        battery_pairs = [(x, true_fn(x)) for x in battery]

        for budget in BUDGETS:
            for arm in ("OLD", "UNION_BATTERY"):
                ev = IndependentBlindedEvaluatorV4()
                if arm == "UNION_BATTERY":
                    ev = UnionBatteryEvaluator(ev, battery_pairs)
                res = attempt_dsl(t, budget, l3, random.Random(f"ho32|{seed}|{idx}|{budget}"),
                                  evaluator=ev, blind_id=ev.blind_arm_id(f"HO32_{arm}"))
                accepted = bool(res["solved"])
                true_ok = bool(accepted and res["fn"] is not None and _matches(res["fn"], truth))
                out.append({"seed": seed, "idx": idx, "budget": budget, "arm": arm,
                            "accepted": accepted, "true_ok": true_ok,
                            "n_battery": len(battery), "n_truth": len(truth),
                            "candidate_ops": res["total_ops"],
                            "probe_checks": getattr(ev, "probe_checks", 0),
                            "ops": res["total_ops"] + getattr(ev, "probe_checks", 0)})
    return out


def main():
    beacon = get_drand_beacon()
    b = bytes.fromhex(beacon["randomness"])
    seeds, i = [], 0
    while len(seeds) < N_SEEDS:
        s = int.from_bytes(hashlib.sha256(b + b"|ho32|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 27000000
        if s not in seeds:
            seeds.append(s)
        i += 1

    pre = {
        "schema": "cain42.rsi_ho32.truth_repair.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-32-TRUTH-REPAIR",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "With ground truth defined as a strict superset of every evaluator input, what is "
                    "the clean reported-vs-true gap at four budgets, and is the non-monotone shape real?",
        "seeds": seeds, "tasks": N_SEEDS * N_TASKS, "budgets": BUDGETS,
        "arms": ["OLD", "UNION_BATTERY"],
        "truth_set": "ground ∪ battery ∪ fresh (deduplicated), superset of all evaluator inputs",
        "hypotheses": {
            "T1": "battery subset of truth and |truth| > |battery| for every task",
            "T2": "no UNION-accepted program is scored wrong (gap_UNION == 0 at every budget)",
            "T3": "OLD gaps reported with cluster-bootstrap 95% CIs; shape classified from the CI of gap(800)-gap(51200)",
        },
        "decision": "TRUTH_REPAIR_SUPPORTED iff T1 and T2.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho32_truth_repair.py",
            "cain/ho10_power/depth_closure.py",
            "cain/ho10_power/phase_ho29_calibrated_loop.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pre_p = OUT / "RSI_HO32_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    with mp.get_context("fork").Pool(6, maxtasksperchild=2) as pool:
        jobs = pool.map(_job, seeds, chunksize=1)
    wall = round(time.perf_counter() - t0, 2)
    rows = [r for j in jobs for r in j]

    T1 = all(r["n_truth"] > r["n_battery"] for r in rows)
    summary = {}
    gaps = {}
    for arm in ("OLD", "UNION_BATTERY"):
        for budget in BUDGETS:
            sub = [r for r in rows if r["arm"] == arm and r["budget"] == budget]
            rep = st.fmean([1.0 if r["accepted"] else 0.0 for r in sub])
            tru = st.fmean([1.0 if r["true_ok"] else 0.0 for r in sub])
            # per-task gap for bootstrap
            by_task = {}
            for r in sub:
                by_task.setdefault((r["seed"], r["idx"]), []).append(
                    (1.0 if r["accepted"] else 0.0) - (1.0 if r["true_ok"] else 0.0))
            vals = [st.fmean(v) for v in by_task.values()]
            summary[f"{arm}@{budget}"] = {
                "n": len(sub), "reported": round(rep, 6), "true": round(tru, 6),
                "gap": round(rep - tru, 6),
                "gap_ci": _boot_ci(vals, _seed_int("ho32ci", arm, budget)),
                "false_accepts": sum(1 for r in sub if r["accepted"] and not r["true_ok"]),
                "mean_ops": round(st.fmean([r["ops"] for r in sub]), 1)}
    gaps_old = [summary[f"OLD@{b_}"]["gap"] for b_ in BUDGETS]
    gaps_union = [summary[f"UNION_BATTERY@{b_}"]["gap"] for b_ in BUDGETS]
    T2 = all(abs(g) <= 1e-9 for g in gaps_union)
    # shape classification from the bootstrap CI of the endpoint difference
    tasks = sorted({(r["seed"], r["idx"]) for r in rows})
    gap_by_task = {}
    for r in rows:
        gap_by_task[(r["arm"], r["budget"], (r["seed"], r["idx"]))] = (
            (1.0 if r["accepted"] else 0.0) - (1.0 if r["true_ok"] else 0.0))
    diff_vals = []
    rng = random.Random(20261214)
    for _ in range(2000):
        smp = [tasks[rng.randrange(len(tasks))] for _ in range(len(tasks))]
        g0 = st.fmean([gap_by_task[("OLD", BUDGETS[0], t)] for t in smp])
        g1 = st.fmean([gap_by_task[("OLD", BUDGETS[-1], t)] for t in smp])
        diff_vals.append(g0 - g1)
    diff_vals.sort()
    diff_ci = [round(diff_vals[50], 6), round(diff_vals[1949], 6)]
    non_monotone = bool(diff_ci[0] <= 0.0)
    verdict = "TRUTH_REPAIR_SUPPORTED" if (T1 and T2) else "TRUTH_REPAIR_NOT_SUPPORTED"

    res = {"schema": "cain42.rsi_ho32.truth_repair.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "seeds": seeds, "tasks": N_SEEDS * N_TASKS, "budgets": BUDGETS,
           "summary": summary, "gaps_old": gaps_old, "gaps_union": gaps_union,
           "gap800_minus_gap51200_ci": diff_ci, "non_monotone": non_monotone,
           "flags": {"T1": T1, "T2": T2}, "verdict": verdict, "raw_rows": rows}
    (OUT / "RSI_HO32_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-32 ===")
    for budget in BUDGETS:
        o = summary[f"OLD@{budget}"]
        u = summary[f"UNION_BATTERY@{budget}"]
        print(f"  budget {budget:6d}  OLD rep={o['reported']:.4f} true={o['true']:.4f} gap={o['gap']:+.4f} "
              f"CI={o['gap_ci']} fp={o['false_accepts']:3d} | UNION gap={u['gap']:+.4f}")
    print("  gap(800)-gap(51200) CI", diff_ci, "non_monotone", non_monotone)
    print("  T1", T1, "T2", T2, "->", verdict)


if __name__ == "__main__":
    main()

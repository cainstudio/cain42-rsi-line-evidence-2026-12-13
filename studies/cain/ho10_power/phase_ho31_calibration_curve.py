"""RSI-HO-31 — calibration curve: how the in-loop inflation depends on budget.

HO-29 measured a 22.0 pp reported-vs-true gap at 3,200 checks; HO-30 measured
6.25 pp at 51,200 on the depth-4 calibrated family. If that dependence is
systematic, any historical reported number on this family can be converted to a
calibrated estimate — a reusable correction instrument.

Design: 8 fresh seeds x 6 depth-4 calibrated tasks (the HO-19/30 family), each
task run at budgets {800, 3,200, 12,800, 51,200} with both evaluators.

  OLD            hidden-split evaluator
  UNION_BATTERY  hidden + 204 labelled union probes; rejection continues search

Preregistered
-------------
  V1 MONOTONE : Spearman(budget, gap_OLD) <= -0.8 over the four budgets
  V2 REPAIR   : |gap_UNION| <= 1pp at every budget
  V3 SPAN     : gap_OLD(800) - gap_OLD(51200) >= 0.10 (the curve is not a constant)
  CALIBRATION_CURVE_SUPPORTED iff V1 and V2 and V3.
Descriptively: compare gap_OLD(3200) with HO-29's 22pp (different task recipe,
so this is a report, not a gate).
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

OUT = REPO / "CAIN42_RSI_HO31_CALIBRATION_CURVE_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
N_SEEDS = 8
N_TASKS = 6
BUDGETS = [800, 3200, 12800, 51200]
ALPHABET = [-3, 0, 1, 2, 3]


def _short_inputs():
    return [list(t) for n in (1, 2, 3) for t in itertools.product(ALPHABET, repeat=n)]


def _spearman(xs, ys):
    def ranks(v):
        o = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(o):
            j = i
            while j + 1 < len(o) and v[o[j + 1]] == v[o[i]]:
                j += 1
            for k in range(i, j + 1):
                r[o[k]] = (i + j) / 2.0 + 1.0
            i = j + 1
        return r
    a, b = ranks(xs), ranks(ys)
    ma, mb = st.fmean(a), st.fmean(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    da = sum((x - ma) ** 2 for x in a) ** 0.5
    db = sum((y - mb) ** 2 for y in b) ** 0.5
    return num / (da * db) if da and db else 0.0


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
        union = _probe_pool(random.Random(f"ho31|p|{seed}|{idx}")) + short
        union_pairs = [(x, true_fn(x)) for x in union]
        probe = _ground(random.Random(f"ho31|g|{seed}|{idx}"), true_fn)
        for budget in BUDGETS:
            for arm in ("OLD", "UNION_BATTERY"):
                ev = IndependentBlindedEvaluatorV4()
                if arm == "UNION_BATTERY":
                    ev = UnionBatteryEvaluator(ev, union_pairs)
                res = attempt_dsl(t, budget, l3, random.Random(f"ho31|{seed}|{idx}|{budget}"),
                                  evaluator=ev, blind_id=ev.blind_arm_id(f"HO31_{arm}"))
                accepted = bool(res["solved"])
                true_ok = bool(accepted and res["fn"] is not None and _matches(res["fn"], probe))
                out.append({"seed": seed, "idx": idx, "budget": budget, "arm": arm,
                            "accepted": accepted, "true_ok": true_ok,
                            "candidate_ops": res["total_ops"],
                            "probe_checks": getattr(ev, "probe_checks", 0),
                            "ops": res["total_ops"] + getattr(ev, "probe_checks", 0)})
    return out


def main():
    beacon = get_drand_beacon()
    b = bytes.fromhex(beacon["randomness"])
    seeds, i = [], 0
    while len(seeds) < N_SEEDS:
        s = int.from_bytes(hashlib.sha256(b + b"|ho31|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 26000000
        if s not in seeds:
            seeds.append(s)
        i += 1

    pre = {
        "schema": "cain42.rsi_ho31.calibration_curve.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-31-CALIBRATION-CURVE",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "How does the in-loop reported-vs-true gap depend on search budget, and is the "
                    "calibrated evaluator gap-free at every budget?",
        "seeds": seeds, "tasks": N_SEEDS * N_TASKS, "budgets": BUDGETS,
        "arms": ["OLD", "UNION_BATTERY"],
        "ground_truth": "agreement with the generator's function on 140 fresh labelled probes",
        "hypotheses": {
            "V1": "Spearman(budget, gap_OLD) <= -0.8",
            "V2": "|gap_UNION| <= 1pp at every budget",
            "V3": "gap_OLD(800) - gap_OLD(51200) >= 0.10",
        },
        "decision": "CALIBRATION_CURVE_SUPPORTED iff V1 and V2 and V3.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho31_calibration_curve.py",
            "cain/ho10_power/depth_closure.py",
            "cain/ho10_power/phase_ho29_calibrated_loop.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pre_p = OUT / "RSI_HO31_PREREGISTRATION.json"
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
    for arm in ("OLD", "UNION_BATTERY"):
        for budget in BUDGETS:
            sub = [r for r in rows if r["arm"] == arm and r["budget"] == budget]
            rep = st.fmean([1.0 if r["accepted"] else 0.0 for r in sub])
            tru = st.fmean([1.0 if r["true_ok"] else 0.0 for r in sub])
            summary[f"{arm}@{budget}"] = {
                "n": len(sub), "reported": round(rep, 6), "true": round(tru, 6),
                "gap": round(rep - tru, 6),
                "false_accepts": sum(1 for r in sub if r["accepted"] and not r["true_ok"]),
                "mean_ops": round(st.fmean([r["ops"] for r in sub]), 1)}
    gaps_old = [summary[f"OLD@{b_}"]["gap"] for b_ in BUDGETS]
    gaps_union = [summary[f"UNION_BATTERY@{b_}"]["gap"] for b_ in BUDGETS]
    rho = _spearman(BUDGETS, gaps_old)
    V1 = bool(rho <= -0.8)
    V2 = bool(all(abs(g) <= 0.01 for g in gaps_union))
    V3 = bool(gaps_old[0] - gaps_old[-1] >= 0.10)
    verdict = "CALIBRATION_CURVE_SUPPORTED" if (V1 and V2 and V3) else "CALIBRATION_CURVE_NOT_SUPPORTED"

    res = {"schema": "cain42.rsi_ho31.calibration_curve.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "seeds": seeds, "tasks": N_SEEDS * N_TASKS, "budgets": BUDGETS,
           "summary": summary, "spearman_budget_gap_old": round(rho, 4),
           "gaps_old": gaps_old, "gaps_union": gaps_union,
           "flags": {"V1": V1, "V2": V2, "V3": V3},
           "cross_family_note": "HO-29 measured 22pp at 3,200 on a different task recipe",
           "verdict": verdict, "raw_rows": rows}
    (OUT / "RSI_HO31_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-31 ===")
    for budget in BUDGETS:
        o = summary[f"OLD@{budget}"]
        u = summary[f"UNION_BATTERY@{budget}"]
        print(f"  budget {budget:6d}  OLD rep={o['reported']:.4f} true={o['true']:.4f} gap={o['gap']:+.4f} "
              f"fp={o['false_accepts']:3d} | UNION rep={u['reported']:.4f} true={u['true']:.4f} gap={u['gap']:+.4f}")
    print("  spearman(budget,gap_old)", round(rho, 3), "flags", V1, V2, V3, "->", verdict)


if __name__ == "__main__":
    main()

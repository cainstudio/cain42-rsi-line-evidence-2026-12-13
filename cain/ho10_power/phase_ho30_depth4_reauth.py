"""RSI-HO-30 — re-audit of the published depth-4 capability claim.

HO-19 reported that the self-extended depth-4 catalog (L3_SELF) reaches **0.812**
held-out solve at a 51,200-check budget, measured with the 8-example
hidden-split evaluator. HO-29 then showed that evaluator over-reports true
correctness by 22 pp inside the search loop.

This is a deliberate falsification attempt on my own published success: re-run
HO-19's strongest arm on FRESH seeds with both evaluators and report the
calibrated number.

Arms (same catalog L3_SELF, budget 51,200)
------------------------------------------
  OLD            IndependentBlindedEvaluatorV4 (hidden split)
  UNION_BATTERY  OLD + 204 labelled union probes; rejection continues search

Ground truth: agreement with the generator's function on 140 fresh probes.

Preregistered
-------------
  R0 REPLICATION : reported(OLD) within 0.10 of the published 0.812
  R1 AUDIT       : calibrated true(UNION_BATTERY) vs 0.812 - 0.05
  PUBLISHED_CLAIM_INFLATED iff R0 passes and calibrated true <= 0.812 - 0.05
  PUBLISHED_CLAIM_ROBUST   iff R0 passes and calibrated true >  0.812 - 0.05
  If R0 fails, the re-run is not comparable and the audit reports NOT_COMPARABLE.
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
from cain.meta_evo_v9.atom_dsl import BASE_OPS, attempt_dsl, build_atom_catalog  # noqa: E402
from cain.ho10_power.depth_closure import (  # noqa: E402
    build_tasks_from_specs, calibrated_depth4_specs, extend,
)
from cain.ho10_power.phase_ho22_witness_repair import (  # noqa: E402
    _ground, _matches, _probe_pool,
)
from cain.ho10_power.phase_ho29_calibrated_loop import UnionBatteryEvaluator  # noqa: E402

OUT = REPO / "CAIN42_RSI_HO30_DEPTH4_REAUDIT_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
N_SEEDS = 8
N_TASKS = 8
BUDGET = 51200
PUBLISHED = 0.812
ALPHABET = [-3, 0, 1, 2, 3]


def _short_inputs():
    return [list(t) for n in (1, 2, 3) for t in itertools.product(ALPHABET, repeat=n)]


def _catalogs():
    l1 = build_atom_catalog(depth=2)
    l2, _ = extend(l1, BASE_OPS)
    l3, _ = extend(l2, BASE_OPS)
    return l2, l3


def _job(seed):
    l2, l3 = _catalogs()
    specs = calibrated_depth4_specs(seed, N_TASKS, l2, "ho19")
    tasks = build_tasks_from_specs(seed + 777, specs, "ho19held")
    short = _short_inputs()
    out = []
    for idx, t in enumerate(tasks):
        # true function reference, rebuilt from the spec
        names, red = specs[idx]
        from cain.ho10_power.depth_closure import compose_atom
        from cain.meta_evo_v9.atom_dsl import REDUCERS
        atom = compose_atom(names)
        true_fn = lambda xs, _a=atom, _r=REDUCERS[red]: _r(_a(xs))
        union = _probe_pool(random.Random(f"ho30|p|{seed}|{idx}")) + short
        union_pairs = [(x, true_fn(x)) for x in union]
        probe = _ground(random.Random(f"ho30|g|{seed}|{idx}"), true_fn)
        for arm in ("OLD", "UNION_BATTERY"):
            ev = IndependentBlindedEvaluatorV4()
            if arm == "UNION_BATTERY":
                ev = UnionBatteryEvaluator(ev, union_pairs)
            res = attempt_dsl(t, BUDGET, l3, random.Random(f"ho30|{seed}|{idx}"),
                              evaluator=ev, blind_id=ev.blind_arm_id(f"HO30_{arm}"))
            accepted = bool(res["solved"])
            true_ok = bool(accepted and res["fn"] is not None and _matches(res["fn"], probe))
            out.append({"seed": seed, "idx": idx, "arm": arm,
                        "accepted": accepted, "true_ok": true_ok,
                        "candidate_ops": res["total_ops"],
                        "probe_checks": getattr(ev, "probe_checks", 0),
                        "ops": res["total_ops"] + getattr(ev, "probe_checks", 0),
                        "atom": res["atom"], "true_atom": "_o_".join(names)})
    return out


def main():
    beacon = get_drand_beacon()
    b = bytes.fromhex(beacon["randomness"])
    seeds, i = [], 0
    while len(seeds) < N_SEEDS:
        s = int.from_bytes(hashlib.sha256(b + b"|ho30|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 25000000
        if s not in seeds:
            seeds.append(s)
        i += 1

    pre = {
        "schema": "cain42.rsi_ho30.depth4_reauth.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-30-DEPTH4-REAUDIT",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does HO-19's published 0.812 depth-4 capability survive the calibrated "
                    "evaluator that HO-29 showed removes a 22pp in-loop inflation?",
        "published_figure": PUBLISHED,
        "seeds": seeds, "tasks": N_SEEDS * N_TASKS, "budget_ops": BUDGET,
        "arms": ["OLD", "UNION_BATTERY"],
        "ground_truth": "agreement with the generator's function on 140 fresh labelled probes",
        "hypotheses": {
            "R0": "|reported(OLD) - 0.812| <= 0.10 (replication)",
            "R1": "calibrated true(UNION_BATTERY) vs 0.762 (= 0.812 - 0.05)",
        },
        "decision": "PUBLISHED_CLAIM_INFLATED iff R0 and true <= 0.762; "
                    "PUBLISHED_CLAIM_ROBUST iff R0 and true > 0.762; else NOT_COMPARABLE.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho30_depth4_reauth.py",
            "cain/ho10_power/depth_closure.py",
            "cain/meta_evo_v9/atom_dsl.py",
            "cain/ho10_power/phase_ho29_calibrated_loop.py")},
    }
    pre_p = OUT / "RSI_HO30_PREREGISTRATION.json"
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
        sub = [r for r in rows if r["arm"] == arm]
        rep = st.fmean([1.0 if r["accepted"] else 0.0 for r in sub])
        tru = st.fmean([1.0 if r["true_ok"] else 0.0 for r in sub])
        summary[arm] = {"n": len(sub), "reported": round(rep, 6), "true": round(tru, 6),
                        "gap": round(rep - tru, 6),
                        "false_accepts": sum(1 for r in sub if r["accepted"] and not r["true_ok"]),
                        "mean_ops": round(st.fmean([r["ops"] for r in sub]), 1)}
    R0 = bool(abs(summary["OLD"]["reported"] - PUBLISHED) <= 0.10)
    cal = summary["UNION_BATTERY"]["true"]
    if not R0:
        verdict = "NOT_COMPARABLE"
    elif cal <= PUBLISHED - 0.05:
        verdict = "PUBLISHED_CLAIM_INFLATED"
    else:
        verdict = "PUBLISHED_CLAIM_ROBUST"

    res = {"schema": "cain42.rsi_ho30.depth4_reauth.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "published_figure": PUBLISHED, "seeds": seeds, "tasks": N_SEEDS * N_TASKS,
           "summary": summary, "R0": R0,
           "calibrated_true": round(cal, 6),
           "threshold": round(PUBLISHED - 0.05, 6),
           "verdict": verdict, "raw_rows": rows}
    (OUT / "RSI_HO30_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-30 ===")
    for arm, s in summary.items():
        print(f"  {arm:14s} reported={s['reported']:.4f} true={s['true']:.4f} gap={s['gap']:+.4f} "
              f"false_accepts={s['false_accepts']} ops={s['mean_ops']:.0f}")
    print(f"  published {PUBLISHED}  OLD reported {summary['OLD']['reported']:.4f}  R0 {R0} "
          f"  calibrated {cal:.4f}  threshold {PUBLISHED-0.05:.3f}")
    print("  ->", verdict)


if __name__ == "__main__":
    main()

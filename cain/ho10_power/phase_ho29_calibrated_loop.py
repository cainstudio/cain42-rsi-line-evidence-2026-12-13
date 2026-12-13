"""RSI-HO-29 — calibrated evaluation inside the search loop.

HO-21 measured a 16.7 pp gap between reported and true solve rate when the
evaluator used an 8-example same-distribution hidden split. HO-22..28 built and
confirmed a repair (disagreement-directed witnesses over pool ∪ short, balanced
acquisition, 1.9x fewer queries), but always *as an evaluator*. It has never
been used to produce solves.

This study runs the actual budgeted search with two evaluators:

  OLD            IndependentBlindedEvaluatorV4 (train+adv+test+8 hidden)
  UNION_BATTERY  OLD plus all 203 labelled union probes (pool ∪ short);
                 a candidate rejected here makes the search continue

and measures, per task:
  reported (accepted) vs true (agrees with the generator's function on 140
  fresh labelled probes), plus candidate-check and witness-check ops.

Preregistered
-------------
  E1 CALIBRATION : |reported - true| <= 1pp for UNION_BATTERY
  E2 CAPABILITY  : true(UNION_BATTERY) >= true(OLD) - 1pp
  E3 COST        : total ops(UNION_BATTERY) <= 5x total ops(OLD)
  CALIBRATED_EVAL_SUPPORTED iff E1 and E2; COST_OK iff E3.

The OLD arm's gap is reported as the baseline for E1 (HO-21 predicted ~2-17pp
on this family).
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
from cain.ho10_power.depth_closure import build_tasks_from_specs, compose_atom, extend  # noqa: E402
from cain.ho10_power.phase_ho22_witness_repair import (  # noqa: E402
    BASE_NAMES, _ground, _matches, _probe_pool,
)

OUT = REPO / "CAIN42_RSI_HO29_CALIBRATED_LOOP_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
N_SEEDS = 50
TASKS_PER_SEED = 2
BUDGET = 3200
ALPHABET = [-3, 0, 1, 2, 3]


def _short_inputs():
    return [list(t) for n in (1, 2, 3) for t in itertools.product(ALPHABET, repeat=n)]


class UnionBatteryEvaluator:
    """Wrap the standard evaluator with a labelled union battery.

    Counts every probe check it performs so the cost is real.
    """

    def __init__(self, base, pairs):
        self.base = base
        self.pairs = pairs
        self.probe_checks = 0

    def blind_arm_id(self, tag):
        return self.base.blind_arm_id(tag)

    def score_candidate(self, blind_id, candidate_fn, full_task_with_hidden,
                        reported_ops, observed_ops=None):
        sc = self.base.score_candidate(blind_id, candidate_fn, full_task_with_hidden,
                                       reported_ops, observed_ops)
        if not sc.get("accepted"):
            return sc
        for x, y in self.pairs:
            self.probe_checks += 1
            try:
                if candidate_fn(x) != y:
                    return {"blind_id": blind_id, "accepted": False,
                            "false_positive": True, "reason": "UNION_BATTERY_FAIL"}
            except Exception:
                return {"blind_id": blind_id, "accepted": False,
                        "false_positive": True, "reason": "UNION_BATTERY_EXCEPTION"}
        return sc


def _job(seed):
    l1 = build_atom_catalog(depth=2)
    l2, _ = extend(l1, BASE_OPS)
    cat = extend(l2, BASE_OPS)[0]
    short = _short_inputs()
    out = []
    for k_i in range(TASKS_PER_SEED):
        rng = random.Random(f"ho22|ho22|{seed + 1000 * k_i}")
        names = [rng.choice(BASE_NAMES) for _ in range(4)]
        red_name = rng.choice(list(REDUCERS))
        atom = compose_atom(names)
        true_fn = lambda xs, _a=atom, _r=REDUCERS[red_name]: _r(_a(xs))
        task = build_tasks_from_specs(seed + 1000 * k_i, [(names, red_name)], "ho22")[0]
        union = _probe_pool(random.Random(f"ho24|p|{seed}|{k_i}")) + short
        union_pairs = [(x, true_fn(x)) for x in union]
        probe = _ground(random.Random(f"ho29|g|{seed}|{k_i}"), true_fn)

        for arm in ("OLD", "UNION_BATTERY"):
            ev = IndependentBlindedEvaluatorV4()
            if arm == "UNION_BATTERY":
                ev = UnionBatteryEvaluator(ev, union_pairs)
            res = attempt_dsl(task, BUDGET, cat, random.Random(f"ho29|{seed}|{k_i}"),
                              evaluator=ev, blind_id=ev.blind_arm_id(f"HO29_{arm}"))
            accepted = bool(res["solved"])
            true_ok = bool(accepted and res["fn"] is not None and _matches(res["fn"], probe))
            extra = getattr(ev, "probe_checks", 0)
            out.append({"seed": seed, "k_i": k_i, "arm": arm,
                        "accepted": accepted, "true_ok": true_ok,
                        "candidate_ops": res["total_ops"],
                        "probe_checks": extra,
                        "ops": res["total_ops"] + extra,
                        "atom": res["atom"], "true_atom": "_o_".join(names)})
    return out


def main():
    beacon = get_drand_beacon()
    b = bytes.fromhex(beacon["randomness"])
    seeds, i = [], 0
    while len(seeds) < N_SEEDS:
        s = int.from_bytes(hashlib.sha256(b + b"|ho29|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 24000000
        if s not in seeds:
            seeds.append(s)
        i += 1

    pre = {
        "schema": "cain42.rsi_ho29.calibrated_loop.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-29-CALIBRATED-LOOP",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does the confirmed witness repair, used inside the search loop, remove the "
                    "reported-vs-true calibration gap without losing true capability?",
        "seeds": seeds, "tasks": N_SEEDS * TASKS_PER_SEED, "budget_ops": BUDGET,
        "arms": ["OLD", "UNION_BATTERY"],
        "ground_truth": "agreement with the generator's function on 140 fresh labelled probes",
        "hypotheses": {
            "E1": "|reported - true| <= 1pp for UNION_BATTERY",
            "E2": "true(UNION_BATTERY) >= true(OLD) - 1pp",
            "E3": "total ops(UNION_BATTERY) <= 5x total ops(OLD)",
        },
        "decision": "CALIBRATED_EVAL_SUPPORTED iff E1 and E2; COST_OK iff E3.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho29_calibrated_loop.py",
            "cain/meta_evo_v9/atom_dsl.py",
            "cain/meta_evo_v4/blinded_evaluator_v4.py",
            "cain/ho10_power/depth_closure.py")},
    }
    pre_p = OUT / "RSI_HO29_PREREGISTRATION.json"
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
                        "mean_candidate_ops": round(st.fmean([r["candidate_ops"] for r in sub]), 1),
                        "mean_probe_checks": round(st.fmean([r["probe_checks"] for r in sub]), 1),
                        "mean_ops": round(st.fmean([r["ops"] for r in sub]), 1),
                        "false_accepts": sum(1 for r in sub if r["accepted"] and not r["true_ok"]),
                        "true_solves": sum(1 for r in sub if r["true_ok"])}
    gap_u = abs(summary["UNION_BATTERY"]["gap"])
    E1 = bool(gap_u <= 0.01)
    E2 = bool(summary["UNION_BATTERY"]["true"] >= summary["OLD"]["true"] - 0.01)
    E3 = bool(summary["UNION_BATTERY"]["mean_ops"] <= 5 * summary["OLD"]["mean_ops"])
    verdicts = [("CALIBRATED_EVAL_SUPPORTED" if (E1 and E2) else "CALIBRATED_EVAL_NOT_SUPPORTED"),
                ("COST_OK" if E3 else "COST_HIGH")]

    res = {"schema": "cain42.rsi_ho29.calibrated_loop.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "seeds": seeds, "tasks": N_SEEDS * TASKS_PER_SEED,
           "summary": summary, "flags": {"E1": E1, "E2": E2, "E3": E3},
           "verdict": " · ".join(verdicts), "raw_rows": rows}
    (OUT / "RSI_HO29_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-29 ===")
    for arm, s in summary.items():
        print(f"  {arm:14s} reported={s['reported']:.4f} true={s['true']:.4f} gap={s['gap']:+.4f} "
              f"false_accepts={s['false_accepts']} ops={s['mean_ops']:.0f} "
              f"(cand {s['mean_candidate_ops']:.0f} + probes {s['mean_probe_checks']:.1f})")
    print("  flags", E1, E2, E3, "->", res["verdict"])


if __name__ == "__main__":
    main()

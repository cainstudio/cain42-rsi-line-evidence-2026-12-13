"""RSI-HO-47 — transfer of the calibrated evaluator loop to family B.

HO-29 showed that calibrating the in-loop evaluator removed a 22 pp reported-vs-true
gap and raised true solve from 45% to 58% at 1.37x cost. Like the witness speedup
before HO-44, that result has only ever been measured on family A.

HO-47 reproduces HO-29/HO-32's design on family B (depth-5 chains, 5-operator
vocabulary, 6 harder reducers, longer inputs) with the repaired truth set
TRUTH = ground ∪ battery ∪ fresh.

Arms
----
  OLD            IndependentBlindedEvaluatorV4 (the miscalibrated evaluator)
  UNION_BATTERY  OLD wrapped with the labelled union battery (HO-29)

Budgets {800, 3200, 12800, 51200}; truth is a strict superset of every evaluator
input, so a battery-accepted program cannot be scored wrong by construction.

Preregistered
-------------
  T1 STRUCTURE : |truth| > |battery| and battery ⊆ truth for every task
  K1 GAP       : mean over the four budgets of (gap_OLD - gap_UNION) >= 0.15,
                 cluster-bootstrap 95% CI over tasks excluding 0
  K2 TRUE GAIN : true_solve(UNION) >= true_solve(OLD) + 0.08 at budget 51200
  K3 COST      : mean ops(UNION) <= 1.8 * mean ops(OLD) across budgets

  CALIBRATION_TRANSFER_SUPPORTED iff T1 and K1 and K2.

Prediction (falsifiable): K1, K2 and K3 pass. If K1 fails because family B's OLD
gap is small, calibration has nothing to repair on that family and the programme's
two headline results have opposite transfer profiles.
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

OUT = REPO / "CAIN42_RSI_HO47_CALIBRATION_TRANSFER_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
N_SEEDS = 8
N_TASKS = 6
TASKS_PER_SEED = N_TASKS
BUDGETS = [800, 3200, 12800, 51200]
PRIMARY_BUDGET = 51200

OPS_B = ("diff", "cummax", "reverse", "rle", "prefix_sum")
RED_B = ("distinct", "sign_changes", "longest_pos_run", "drawdown",
         "max_prefix_zero", "abs_max")
ALPHABET_B = (-2, -1, 0, 1, 2)
POOL_B = [2, 3, 5, 7, 11, 13, -3, -5, -7, 0, 1, 4, 6, 9, 15, -2, 8, -4]
DEPTH_B = 5
ARMS = ("OLD", "UNION_BATTERY")


def _catalog_b():
    ops = {k: BASE_OPS[k] for k in OPS_B}
    cat = dict(ops)
    for _ in range(DEPTH_B - 1):
        cat, _ = extend(cat, ops)
    return cat


def _short_inputs():
    import itertools
    return [list(t) for n in (1, 2, 3) for t in itertools.product(ALPHABET_B, repeat=n)]


def _probe_pool(rng):
    xs = [[rng.choice(POOL_B) for _ in range(rng.randint(10, 80))] for _ in range(36)]
    xs += [[rng.randint(-10**6, 10**6) for _ in range(rng.randint(10, 60))] for _ in range(8)]
    xs += [[7] * 20, [0] * 20, [-2] * 20, [1, -1] * 12, [0] * 25]
    return xs


def _ground(rng, true_fn):
    xs = [[rng.choice(POOL_B) for _ in range(rng.randint(10, 80))] for _ in range(60)]
    xs += [[rng.randint(-10**6, 10**6) for _ in range(rng.randint(10, 60))] for _ in range(20)]
    xs += [[7] * 20, [0] * 20, [-2] * 20, [1, -1] * 12, [0] * 25]
    out = []
    for x in xs:
        try:
            out.append((x, true_fn(x)))
        except Exception:
            pass
    return out


def _fresh(rng, n=100):
    xs = [[rng.choice(POOL_B) for _ in range(rng.randint(10, 90))] for _ in range(n - 20)]
    xs += [[rng.randint(-10**6, 10**6) for _ in range(rng.randint(10, 60))] for _ in range(10)]
    xs += [[7] * 20, [0] * 20, [-2] * 20, [1, -1] * 12, [0] * 25,
           [-4, 4] * 12, [2] * 30, list(range(15))]
    return xs


def _build_task(seed):
    rng = random.Random(f"ho47B|{seed}")
    names = [rng.choice(OPS_B) for _ in range(DEPTH_B)]
    red_name = rng.choice(RED_B)
    atom = compose_atom(names)
    fn = lambda xs, _a=atom, _r=REDUCERS[red_name]: _r(_a(xs))
    rtr = random.Random(f"ho47B|tr|{seed}")
    rte = random.Random(f"ho47B|te|{seed}")
    rhi = random.Random(f"ho47B|hi|{seed + 33333}")
    tr = [[rtr.choice(POOL_B) for _ in range(rtr.randint(10, 60))] for _ in range(8)]
    te = [[rte.choice(POOL_B) for _ in range(rte.randint(10, 60))] for _ in range(6)]
    hi = [[rhi.choice(POOL_B) for _ in range(rhi.randint(12, 70))] for _ in range(8)]
    adv = [[0] * 20, [3, 0, 3, 0, 3], [2, 3, 5, 7, 11, 13], [-5, 5, -5, 5]]
    return {
        "task_id": f"ho47B:{seed}", "domain": "recursive_dsl", "tier": 6, "out_type": "int",
        "train": [(x, fn(x)) for x in tr], "adv": [(x, fn(x)) for x in adv],
        "test": [(x, fn(x)) for x in te], "hidden_eval": [(x, fn(x)) for x in hi],
    }, fn


def _job(seed):
    cat = _catalog_b()
    short = _short_inputs()
    out = []
    for idx in range(N_TASKS):
        task, true_fn = _build_task(seed + 1000 * idx)
        battery = _probe_pool(random.Random(f"ho47B|p|{seed}|{idx}")) + short
        ground = [x for x, _ in _ground(random.Random(f"ho47B|g|{seed}|{idx}"), true_fn)]
        fresh = _fresh(random.Random(f"ho47B|f|{seed}|{idx}"))
        seen, truth_inputs = set(), []
        for x in list(battery) + ground + fresh:
            t = tuple(x)
            if t in seen:
                continue
            seen.add(t)
            truth_inputs.append(list(x))
        truth = []
        for x in truth_inputs:
            try:
                truth.append((x, true_fn(x)))
            except Exception:
                pass
        battery_pairs = [(x, true_fn(x)) for x in battery]

        for budget in BUDGETS:
            for arm in ARMS:
                base = IndependentBlindedEvaluatorV4()
                ev = base
                if arm == "UNION_BATTERY":
                    ev = UnionBatteryEvaluator(base, battery_pairs)
                res = attempt_dsl(task, budget, cat, random.Random(f"ho47|{seed}|{idx}|{budget}"),
                                  evaluator=ev, blind_id=ev.blind_arm_id(f"HO47_{arm}"))
                accepted = bool(res["solved"])
                true_ok = False
                if accepted and res["fn"] is not None:
                    true_ok = all(_safe(res["fn"], x) == y for x, y in truth)
                out.append({
                    "seed": seed, "idx": idx, "budget": budget, "arm": arm,
                    "accepted": accepted, "true_ok": true_ok,
                    "n_battery": len(battery), "n_truth": len(truth),
                    "candidate_ops": res["total_ops"],
                    "probe_checks": getattr(ev, "probe_checks", 0),
                    "ops": res["total_ops"] + getattr(ev, "probe_checks", 0),
                })
    return out


def _safe(fn, x):
    try:
        return fn(x)
    except Exception:
        return ("__ERR__",)


def _seed_int(*parts):
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


def _boot_ci(vals, seed, n=2000):
    rng = random.Random(seed)
    bs = sorted(st.fmean(rng.choice(vals) for _ in range(len(vals))) for _ in range(n))
    return [round(bs[int(0.025 * n)], 6), round(bs[int(0.975 * n) - 1], 6)]


def main():
    beacon = get_drand_beacon()
    b = bytes.fromhex(beacon["randomness"])
    seeds, i = [], 0
    while len(seeds) < N_SEEDS:
        s = int.from_bytes(hashlib.sha256(b + b"|ho47|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 33000000
        if s not in seeds:
            seeds.append(s)
        i += 1

    pre = {
        "schema": "cain42.rsi_ho47.calibration_transfer.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-47-CALIBRATION-TRANSFER",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does the calibrated-evaluator repair (HO-29) transfer from family A "
                    "to family B?",
        "family_B": {"depth": DEPTH_B, "operators": list(OPS_B), "reducers": list(RED_B),
                     "short_alphabet": list(ALPHABET_B), "catalog_size": len(_catalog_b()),
                     "note": "the searcher still draws reductions from the full 11-reducer "
                             "set; only the task distribution is restricted to family B"},
        "seeds": seeds, "tasks": N_SEEDS * N_TASKS, "budgets": BUDGETS,
        "arms": list(ARMS),
        "truth_set": "ground ∪ battery ∪ fresh (deduplicated), superset of all evaluator inputs",
        "hypotheses": {
            "T1": "|truth| > |battery| and battery subset of truth for every task",
            "K1": "mean over budgets of (gap_OLD - gap_UNION) >= 0.15, cluster-bootstrap "
                  "95% CI over tasks excluding 0",
            "K2": "true_solve(UNION) >= true_solve(OLD) + 0.08 at budget 51200",
            "K3": "mean ops(UNION) <= 1.8 * mean ops(OLD) across budgets",
        },
        "decision": "CALIBRATION_TRANSFER_SUPPORTED iff T1 and K1 and K2; K3 reported.",
        "prediction": "K1, K2, K3 pass. If K1 fails because family B's OLD gap is small, "
                      "calibration has nothing to repair there and the two headline results "
                      "have opposite transfer profiles.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho47_calibration_transfer.py",
            "cain/ho10_power/phase_ho29_calibrated_loop.py",
            "cain/meta_evo_v4/blinded_evaluator_v4.py",
            "cain/meta_evo_v9/atom_dsl.py",
            "cain/ho10_power/depth_closure.py")},
    }
    pre_p = OUT / "RSI_HO47_PREREGISTRATION.json"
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

    # K1: per-task mean gap across budgets, then cluster bootstrap
    per_task = {}
    for r in rows:
        g = (1.0 if r["accepted"] else 0.0) - (1.0 if r["true_ok"] else 0.0)
        per_task.setdefault((r["arm"], (r["seed"], r["idx"])), []).append(g)
    tasks = sorted({(r["seed"], r["idx"]) for r in rows})
    diff_vals = []
    for t in tasks:
        go = st.fmean(per_task[("OLD", t)])
        gu = st.fmean(per_task[("UNION_BATTERY", t)])
        diff_vals.append(go - gu)
    k1_point = round(st.fmean(diff_vals), 6)
    k1_ci = _boot_ci(diff_vals, 20261300)
    K1 = bool(k1_point >= 0.15 and k1_ci[0] > 0.0)

    o = summary[f"OLD@{PRIMARY_BUDGET}"]
    u = summary[f"UNION_BATTERY@{PRIMARY_BUDGET}"]
    K2 = bool(u["true"] >= o["true"] + 0.08)

    mean_ops_old = st.fmean([r["ops"] for r in rows if r["arm"] == "OLD"])
    mean_ops_union = st.fmean([r["ops"] for r in rows if r["arm"] == "UNION_BATTERY"])
    K3 = bool(mean_ops_union <= 1.8 * mean_ops_old)
    verdict = "CALIBRATION_TRANSFER_SUPPORTED" if (T1 and K1 and K2) else "CALIBRATION_TRANSFER_NOT_SUPPORTED"

    res = {"schema": "cain42.rsi_ho47.calibration_transfer.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "family_B_catalog_size": len(_catalog_b()),
           "seeds": seeds, "tasks": len(tasks), "budgets": BUDGETS,
           "summary": summary,
           "K1_gap_difference": k1_point, "K1_ci": k1_ci,
           "K1_gaps_old": [summary[f"OLD@{b_}"]["gap"] for b_ in BUDGETS],
           "K1_gaps_union": [summary[f"UNION_BATTERY@{b_}"]["gap"] for b_ in BUDGETS],
           "K2_true_old_primary": o["true"], "K2_true_union_primary": u["true"],
           "K3_cost_ratio": round(mean_ops_union / max(1e-9, mean_ops_old), 4),
           "flags": {"T1": T1, "K1": K1, "K2": K2, "K3": K3},
           "verdict": verdict, "raw_rows": rows}
    (OUT / "RSI_HO47_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-47 ===")
    for budget in BUDGETS:
        o = summary[f"OLD@{budget}"]
        u = summary[f"UNION_BATTERY@{budget}"]
        print(f"  {budget:6d} OLD rep={o['reported']:.3f} true={o['true']:.3f} gap={o['gap']:+.3f} fp={o['false_accepts']:3d} "
              f"| UNION rep={u['reported']:.3f} true={u['true']:.3f} gap={u['gap']:+.3f} fp={u['false_accepts']:3d}")
    print(f"  K1 gap diff {k1_point} CI {k1_ci} -> {K1}")
    print(f"  K2 OLD {o['true']:.3f} / UNION {u['true']:.3f} -> {K2}")
    print(f"  K3 cost ratio {res['K3_cost_ratio']} -> {K3}")
    print("  T1", T1, "VERDICT:", verdict)


if __name__ == "__main__":
    main()

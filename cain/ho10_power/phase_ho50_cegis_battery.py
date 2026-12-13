"""RSI-HO-50 — CEGIS battery growth: can the evaluator learn from its own failures?

HO-49 found a residual: even the union-calibrated evaluator accepts ~2% of programs
that are wrong on truth elements outside the battery. No budget or breadth removes
it. The question this study asks is whether that residual is *learnable*.

Mechanism under test (counterexample-guided inductive synthesis applied to the
evaluator):
  1. Run the calibrated evaluator on a TRAIN half of the tasks.
  2. Collect the truth inputs on which its accepted programs are wrong.
  3. Add those inputs to the battery.
  4. Evaluate on a HELD-OUT half with the base battery versus the expanded battery.

The train/held-out split is what makes this a learning test rather than leakage:
violating inputs are derived only from train tasks, and the benefit is measured only
on tasks the growth never saw.

Arms (held-out, budget 51,200)
------------------------------
  BASE       union battery (204 inputs)
  EXPANDED   union battery + counterexamples harvested from train tasks

Preregistered
-------------
  M0 HARVEST : at least 1 violating input is harvested (otherwise NOT_EVALUABLE)
  M1 TRANSFER: true(EXPANDED) - true(BASE) >= 0.05 on held-out, cluster-bootstrap
               95% CI over held-out tasks excluding 0
  M2 COST    : mean ops(EXPANDED) <= 3.0 * mean ops(BASE)

  CEGIS_BATTERY_SUPPORTED iff M0 and M1.

Prediction (falsifiable): M1 passes with a modest effect. The violating inputs are
POOL-valued random sequences, so cross-task transfer is plausible but not guaranteed;
if it fails, the residual is task-specific and not closable by battery growth.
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

OUT = REPO / "CAIN42_RSI_HO50_CEGIS_BATTERY_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
N_SEEDS = 8
N_TASKS = 6
BUDGET = 51200
CAP_PER_TASK = 40
CAP_TOTAL = 600


def _task_ctx(seed, idx):
    task, true_fn = _build_task(seed + 1000 * idx)
    pool = _probe_pool(random.Random(f"ho47B|p|{seed}|{idx}"))
    short = _short_inputs()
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
    return task, true_fn, battery, truth, pool


def _run(task, battery_pairs, seed, idx, tag):
    cat = _catalog_b()
    base = IndependentBlindedEvaluatorV4()
    ev = UnionBatteryEvaluator(base, battery_pairs)
    res = attempt_dsl(task, BUDGET, cat, random.Random(f"ho50|{seed}|{idx}|{tag}"),
                      evaluator=ev, blind_id=ev.blind_arm_id(f"HO50_{tag}"))
    return res, ev


def _train_job(seed):
    out = []
    for idx in range(N_TASKS):
        task, true_fn, battery, truth, pool = _task_ctx(seed, idx)
        pairs = [(x, true_fn(x)) for x in battery]
        res, ev = _run(task, pairs, seed, idx, "TRAIN")
        viol = []
        if res["solved"] and res["fn"] is not None:
            for x, y in truth:
                try:
                    if res["fn"](x) != y:
                        viol.append(list(x))
                except Exception:
                    viol.append(list(x))
        out.append({"seed": seed, "idx": idx, "accepted": bool(res["solved"]),
                    "n_violations": len(viol),
                    "violations": viol[:CAP_PER_TASK]})
    return out


def _eval_job(seed):
    expanded_path = OUT / "STEP1_EXPANDED_BATTERY.json"
    expanded = [list(map(int, x)) for x in json.loads(expanded_path.read_text())["inputs"]]
    out = []
    for idx in range(N_TASKS):
        task, true_fn, battery, truth, pool = _task_ctx(seed, idx)
        base_pairs = [(x, true_fn(x)) for x in battery + expanded]
        plain_pairs = [(x, true_fn(x)) for x in battery]
        for tag, pairs in (("BASE", plain_pairs), ("EXPANDED", base_pairs)):
            res, ev = _run(task, pairs, seed, idx, tag)
            ok = False
            if res["solved"] and res["fn"] is not None:
                ok = True
                for x, y in truth:
                    try:
                        if res["fn"](x) != y:
                            ok = False
                            break
                    except Exception:
                        ok = False
                        break
            out.append({"seed": seed, "idx": idx, "arm": tag,
                        "accepted": bool(res["solved"]), "true_ok": ok,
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
    while len(seeds) < 2 * N_SEEDS:
        s = int.from_bytes(hashlib.sha256(b + b"|ho50|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 36000000
        if s not in seeds:
            seeds.append(s)
        i += 1
    train_seeds, eval_seeds = seeds[:N_SEEDS], seeds[N_SEEDS:]

    pre = {
        "schema": "cain42.rsi_ho50.cegis_battery.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-50-CEGIS-BATTERY",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Can the calibrated evaluator's battery be grown from its own "
                    "counterexamples, and does the growth transfer to held-out tasks?",
        "family": "B (depth-5, 5 operators, 6 reducers)",
        "train_seeds": train_seeds, "eval_seeds": eval_seeds,
        "tasks_per_half": N_SEEDS * N_TASKS, "budget": BUDGET,
        "harvest_cap_per_task": CAP_PER_TASK, "harvest_cap_total": CAP_TOTAL,
        "hypotheses": {
            "M0": "at least one violating input is harvested from the train half",
            "M1": "true(EXPANDED) - true(BASE) >= 0.05 on held-out tasks, 95% CI excluding 0",
            "M2": "mean ops(EXPANDED) <= 3.0 * mean ops(BASE)",
        },
        "decision": "CEGIS_BATTERY_SUPPORTED iff M0 and M1; M2 reported.",
        "prediction": "M1 passes modestly: violating inputs are POOL-valued random "
                      "sequences, so cross-task transfer is plausible but not guaranteed.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho50_cegis_battery.py",
            "cain/ho10_power/phase_ho47_calibration_transfer.py",
            "cain/ho10_power/phase_ho29_calibrated_loop.py",
            "cain/meta_evo_v4/blinded_evaluator_v4.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pre_p = OUT / "RSI_HO50_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    # ---- step 1: harvest counterexamples from the train half ----
    with mp.get_context("fork").Pool(6, maxtasksperchild=2) as pool:
        train_res = pool.map(_train_job, train_seeds, chunksize=1)
    train_rows = [r for j in train_res for r in j]

    seen, harvested = set(), []
    for r in train_rows:
        for x in r["violations"]:
            t = tuple(x)
            if t in seen:
                continue
            seen.add(t)
            harvested.append(list(x))
            if len(harvested) >= CAP_TOTAL:
                break
        if len(harvested) >= CAP_TOTAL:
            break
    M0 = len(harvested) > 0
    (OUT / "STEP1_EXPANDED_BATTERY.json").write_text(json.dumps(
        {"n_harvested": len(harvested), "inputs": harvested}, indent=1) + "\n")
    print(f"harvested {len(harvested)} counterexamples from {len(train_rows)} train tasks",
          flush=True)

    # ---- step 2: evaluate base vs expanded on held-out tasks ----
    with mp.get_context("fork").Pool(6, maxtasksperchild=2) as pool:
        eval_res = pool.map(_eval_job, eval_seeds, chunksize=1)
    wall = round(time.perf_counter() - t0, 2)
    rows = [r for j in eval_res for r in j]

    summary = {}
    for arm in ("BASE", "EXPANDED"):
        sub = [r for r in rows if r["arm"] == arm]
        rep = st.fmean([1.0 if r["accepted"] else 0.0 for r in sub])
        tru = st.fmean([1.0 if r["true_ok"] else 0.0 for r in sub])
        summary[arm] = {"n": len(sub), "reported": round(rep, 6), "true": round(tru, 6),
                        "gap": round(rep - tru, 6),
                        "false_accepts": sum(1 for r in sub if r["accepted"] and not r["true_ok"]),
                        "mean_ops": round(st.fmean([r["ops"] for r in sub]), 1)}

    tv = {(r["seed"], r["idx"], r["arm"]): (1.0 if r["true_ok"] else 0.0) for r in rows}
    tasks = sorted({(r["seed"], r["idx"]) for r in rows})
    diff = [tv[(t[0], t[1], "EXPANDED")] - tv[(t[0], t[1], "BASE")] for t in tasks]
    d_point = round(st.fmean(diff), 6)
    d_ci = _boot_ci(diff, 20261340)

    M1 = bool(d_point >= 0.05 and d_ci[0] > 0.0)
    M2 = bool(summary["EXPANDED"]["mean_ops"] <= 3.0 * summary["BASE"]["mean_ops"])
    verdict = "CEGIS_BATTERY_SUPPORTED" if (M0 and M1) else "CEGIS_BATTERY_NOT_SUPPORTED"

    res = {"schema": "cain42.rsi_ho50.cegis_battery.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "train_seeds": train_seeds, "eval_seeds": eval_seeds,
           "train_tasks": len(train_rows), "eval_tasks": len(tasks),
           "budget": BUDGET, "n_harvested": len(harvested),
           "train_violations_total": sum(r["n_violations"] for r in train_rows),
           "summary": summary, "M1_difference": d_point, "M1_ci": d_ci,
           "flags": {"M0": M0, "M1": M1, "M2": M2},
           "verdict": verdict, "raw_rows": rows, "train_rows": train_rows}
    (OUT / "RSI_HO50_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-50 ===")
    for arm in ("BASE", "EXPANDED"):
        s = summary[arm]
        print(f"  {arm:9s} rep={s['reported']:.3f} true={s['true']:.3f} gap={s['gap']:+.3f} "
              f"fp={s['false_accepts']:3d} ops={s['mean_ops']:.0f}")
    print(f"  harvested {len(harvested)} inputs (total train violations "
          f"{res['train_violations_total']})")
    print(f"  M1 diff {d_point:+.4f} CI {d_ci} -> {M1}")
    print(f"  M2 cost ratio {summary['EXPANDED']['mean_ops']/max(1e-9,summary['BASE']['mean_ops']):.3f} -> {M2}")
    print("  VERDICT:", verdict)


if __name__ == "__main__":
    main()

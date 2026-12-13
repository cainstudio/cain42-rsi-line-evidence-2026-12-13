"""RSI-HO-51 — CEGIS from a genuinely broken base: does repair rediscover short inputs?

HO-50 could not test counterexample-guided battery growth because the union battery
produced zero counterexamples in 48 train tasks. HO-51 uses the base HO-48/49 already
showed to be weak: calibration against the 49-input POOL battery (gap 0.083-0.156).

Two questions:
  1. Does harvesting pool-battery counterexamples and adding them to the battery
     improve true solve on HELD-OUT tasks? (transfer)
  2. Are those counterexamples concentrated in short inputs (length <= 3), i.e. does
     the repair independently REDISCOVER the short-input space that the union battery
     was designed with? (mechanism)

Arms (held-out, budget 51,200)
------------------------------
  BASE       pool battery (49 inputs)
  EXPANDED   pool battery + counterexamples harvested from a disjoint train half

Preregistered
-------------
  N0 HARVEST : >= 10 distinct counterexamples harvested
  N1 TRANSFER: true(EXPANDED) - true(BASE) >= 0.05 on held-out, 95% CI excluding 0
  N2 REDISCOVERY : >= 60% of harvested inputs have length <= 3
  N3 COST    : mean ops(EXPANDED) <= 3.0 * mean ops(BASE)

  CEGIS_BATTERY_SUPPORTED iff N0 and N1 and N3. N2 is the mechanistic claim.

Prediction (falsifiable): N1 passes and N2 passes. A pool-only battery cannot
discriminate behaviour on short inputs, so its failures should be short-input
failures, and adding them should approximate the union battery.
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

OUT = REPO / "CAIN42_RSI_HO51_CEGIS_POOL_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
N_SEEDS = 8
N_TASKS = 6
BUDGET = 51200
CAP_PER_TASK = 60
CAP_TOTAL = 600


def _ctx(seed, idx):
    task, true_fn = _build_task(seed + 1000 * idx)
    pool = _probe_pool(random.Random(f"ho47B|p|{seed}|{idx}"))
    battery = pool + _short_inputs()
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
    return task, true_fn, pool, truth


def _run(task, pairs, seed, idx, tag):
    cat = _catalog_b()
    ev = UnionBatteryEvaluator(IndependentBlindedEvaluatorV4(), pairs)
    res = attempt_dsl(task, BUDGET, cat, random.Random(f"ho51|{seed}|{idx}|{tag}"),
                      evaluator=ev, blind_id=ev.blind_arm_id(f"HO51_{tag}"))
    return res, ev


def _train_job(seed):
    out = []
    for idx in range(N_TASKS):
        task, true_fn, pool, truth = _ctx(seed, idx)
        pairs = [(x, true_fn(x)) for x in pool]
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
                    "n_violations": len(viol), "violations": viol[:CAP_PER_TASK]})
    return out


def _eval_job(seed):
    exp = json.loads((OUT / "STEP1_HARVEST.json").read_text())["inputs"]
    exp = [list(map(int, x)) for x in exp]
    out = []
    for idx in range(N_TASKS):
        task, true_fn, pool, truth = _ctx(seed, idx)
        arms = {"BASE": pool, "EXPANDED": pool + exp}
        for tag, inputs in arms.items():
            pairs = [(x, true_fn(x)) for x in inputs]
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
        s = int.from_bytes(hashlib.sha256(b + b"|ho51|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 37000000
        if s not in seeds:
            seeds.append(s)
        i += 1
    train_seeds, eval_seeds = seeds[:N_SEEDS], seeds[N_SEEDS:]

    pre = {
        "schema": "cain42.rsi_ho51.cegis_pool.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-51-CEGIS-POOL",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does counterexample-guided battery growth work from a genuinely "
                    "broken base, and does it rediscover the short-input space?",
        "family": "B (depth-5, 5 operators, 6 reducers)",
        "base_battery": "49-input pool only (measured gap 0.083-0.156 in HO-49)",
        "train_seeds": train_seeds, "eval_seeds": eval_seeds,
        "tasks_per_half": N_SEEDS * N_TASKS, "budget": BUDGET,
        "harvest_cap_per_task": CAP_PER_TASK, "harvest_cap_total": CAP_TOTAL,
        "hypotheses": {
            "N0": ">= 10 distinct counterexamples harvested",
            "N1": "true(EXPANDED) - true(BASE) >= 0.05 on held-out, 95% CI excluding 0",
            "N2": ">= 60% of harvested inputs have length <= 3",
            "N3": "mean ops(EXPANDED) <= 3.0 * mean ops(BASE)",
        },
        "decision": "CEGIS_BATTERY_SUPPORTED iff N0 and N1 and N3; N2 reported.",
        "prediction": "N1 passes and N2 passes: a pool-only battery cannot discriminate "
                      "short-input behaviour, so its failures should be short-input "
                      "failures and the repair should approximate the union battery.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho51_cegis_pool.py",
            "cain/ho10_power/phase_ho47_calibration_transfer.py",
            "cain/ho10_power/phase_ho29_calibrated_loop.py",
            "cain/meta_evo_v4/blinded_evaluator_v4.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pre_p = OUT / "RSI_HO51_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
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
    (OUT / "STEP1_HARVEST.json").write_text(json.dumps(
        {"n_harvested": len(harvested), "inputs": harvested}, indent=1) + "\n")
    short_frac = (sum(1 for x in harvested if len(x) <= 3) / len(harvested)) if harvested else 0.0
    bands = {}
    for x in harvested:
        L = len(x)
        k = "1-3" if L <= 3 else "4-10" if L <= 10 else "11-20" if L <= 20 else "21-40" if L <= 40 else ">40"
        bands[k] = bands.get(k, 0) + 1
    print(f"harvested {len(harvested)} counterexamples; short fraction {short_frac:.3f}", flush=True)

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
    d_ci = _boot_ci(diff, 20261350)

    N0 = len(harvested) >= 10
    N1 = bool(d_point >= 0.05 and d_ci[0] > 0.0)
    N2 = bool(short_frac >= 0.60)
    N3 = bool(summary["EXPANDED"]["mean_ops"] <= 3.0 * summary["BASE"]["mean_ops"])
    verdict = "CEGIS_BATTERY_SUPPORTED" if (N0 and N1 and N3) else "CEGIS_BATTERY_NOT_SUPPORTED"

    res = {"schema": "cain42.rsi_ho51.cegis_pool.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "train_seeds": train_seeds, "eval_seeds": eval_seeds,
           "train_tasks": len(train_rows), "eval_tasks": len(tasks), "budget": BUDGET,
           "n_harvested": len(harvested),
           "harvest_short_fraction": round(short_frac, 6),
           "harvest_length_bands": bands,
           "train_violations_total": sum(r["n_violations"] for r in train_rows),
           "summary": summary, "N1_difference": d_point, "N1_ci": d_ci,
           "flags": {"N0": N0, "N1": N1, "N2": N2, "N3": N3},
           "verdict": verdict, "raw_rows": rows, "train_rows": train_rows}
    (OUT / "RSI_HO51_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-51 ===")
    for arm in ("BASE", "EXPANDED"):
        s = summary[arm]
        print(f"  {arm:9s} rep={s['reported']:.3f} true={s['true']:.3f} gap={s['gap']:+.3f} "
              f"fp={s['false_accepts']:3d} ops={s['mean_ops']:.0f}")
    print(f"  harvested {len(harvested)} | short fraction {short_frac:.3f} | bands {bands}")
    print(f"  N1 diff {d_point:+.4f} CI {d_ci} -> {N1}")
    print(f"  N0 {N0}  N2 {N2}  N3 {N3}")
    print("  VERDICT:", verdict)


if __name__ == "__main__":
    main()

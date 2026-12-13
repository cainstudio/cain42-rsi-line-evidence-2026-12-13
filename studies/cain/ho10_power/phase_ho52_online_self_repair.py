"""RSI-HO-52 — online self-repair: does the evaluator improve its own process?

HO-51 learned a battery BETWEEN tasks with an offline train/held-out split. HO-52
asks the stronger, self-improvement-relevant question: does it learn ONLINE, in a
single pass over a task stream, using only PAST tasks and no lookahead?

Arms, evaluated on the SAME 96 tasks in a fixed order
-----------------------------------------------------
  BASE    fixed 49-input pool battery
  ONLINE  starts at the pool battery; after each task, adds up to 40 violating
          inputs from that task's accepted-but-wrong candidates; battery used for
          every subsequent task
  ORACLE  204-input union battery (upper bound, no learning)

All three arms share the same attempt_dsl RNG per task, so the search order is
identical and only the acceptance criterion differs.

Preregistered
-------------
  P1 LEARNING TRANSFER : true(ONLINE) - true(BASE) on the SECOND HALF of the
                         stream >= 0.05, 95% CI over tasks excluding 0
  P2 CURVE             : the ONLINE-BASE gap on the second half exceeds the gap on
                         the first half (point estimate; CI reported)
  P3 COST              : mean ops(ONLINE) <= 3.0 * mean ops(BASE)

  ONLINE_SELF_REPAIR_SUPPORTED iff P1 and P3. P2 is the learning-curve evidence.

Prediction (falsifiable): P1 passes. Within-run the battery only grows, so later
tasks benefit from earlier failures; if P1 fails, counterexamples do not accumulate
usefully online and learning requires the offline split HO-51 used.
"""
from __future__ import annotations

import hashlib
import json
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

OUT = REPO / "CAIN42_RSI_HO52_ONLINE_SELF_REPAIR_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
N_SEEDS = 16
N_TASKS = 6
BUDGET = 51200
CAP_PER_TASK = 40
CAP_TOTAL = 800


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


def _run(task, inputs, true_fn, seed, idx, truth):
    cat = _catalog_b()
    pairs = [(x, true_fn(x)) for x in inputs]
    ev = UnionBatteryEvaluator(IndependentBlindedEvaluatorV4(), pairs)
    res = attempt_dsl(task, BUDGET, cat, random.Random(f"ho52|{seed}|{idx}"),
                      evaluator=ev, blind_id=ev.blind_arm_id("HO52"))
    accepted = bool(res["solved"])
    ok, viol = False, []
    if accepted and res["fn"] is not None:
        ok = True
        for x, y in truth:
            try:
                if res["fn"](x) != y:
                    ok = False
                    viol.append(list(x))
            except Exception:
                ok = False
                viol.append(list(x))
    return accepted, ok, viol, res["total_ops"] + getattr(ev, "probe_checks", 0)


def _boot_ci(vals, seed, n=4000):
    rng = random.Random(seed)
    bs = sorted(st.fmean(rng.choice(vals) for _ in range(len(vals))) for _ in range(n))
    return [round(bs[int(0.025 * n)], 6), round(bs[int(0.975 * n) - 1], 6)]


def main():
    beacon = get_drand_beacon()
    b = bytes.fromhex(beacon["randomness"])
    seeds, i = [], 0
    while len(seeds) < N_SEEDS:
        s = int.from_bytes(hashlib.sha256(b + b"|ho52|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 38000000
        if s not in seeds:
            seeds.append(s)
        i += 1
    order = [(s, k) for s in seeds for k in range(N_TASKS)]

    pre = {
        "schema": "cain42.rsi_ho52.online_self_repair.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-52-ONLINE-SELF-REPAIR",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does the evaluator improve its own acceptance process online, in a "
                    "single pass, using only past tasks?",
        "family": "B (depth-5, 5 operators, 6 reducers)",
        "seeds": seeds, "stream_length": len(order), "budget": BUDGET,
        "order": "fixed: seeds in the preregistered order, idx 0..5 for each",
        "arms": ["BASE", "ONLINE", "ORACLE"],
        "harvest_cap_per_task": CAP_PER_TASK, "harvest_cap_total": CAP_TOTAL,
        "sharing": "all three arms use the same attempt_dsl RNG per task, so search "
                   "order is identical and only the acceptance criterion differs",
        "hypotheses": {
            "P1": "true(ONLINE)-true(BASE) on the second half >= 0.05, 95% CI "
                  "over tasks excluding 0",
            "P2": "ONLINE-BASE gap on the second half exceeds the first-half gap "
                  "(point estimate; CI reported)",
            "P3": "mean ops(ONLINE) <= 3.0 * mean ops(BASE)",
        },
        "decision": "ONLINE_SELF_REPAIR_SUPPORTED iff P1 and P3; P2 is the curve.",
        "prediction": "P1 passes: the battery only grows, so later tasks benefit from "
                      "earlier failures. If P1 fails, counterexamples do not accumulate "
                      "usefully online and learning needs the offline split of HO-51.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho52_online_self_repair.py",
            "cain/ho10_power/phase_ho47_calibration_transfer.py",
            "cain/ho10_power/phase_ho29_calibrated_loop.py",
            "cain/meta_evo_v4/blinded_evaluator_v4.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pre_p = OUT / "RSI_HO52_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, "stream", len(order), flush=True)

    t0 = time.perf_counter()
    online_battery = list(_probe_pool(random.Random("ho52|base")))  # fixed pool start
    online_seen = {tuple(x) for x in online_battery}
    rows = []
    for pos, (seed, idx) in enumerate(order):
        task, true_fn, pool, truth = _ctx(seed, idx)
        union = pool + _short_inputs()
        arms = {"BASE": pool, "ONLINE": list(online_battery), "ORACLE": union}
        per_task = {}
        for arm, inputs in arms.items():
            acc, ok, viol, ops = _run(task, inputs, true_fn, seed, idx, truth)
            per_task[arm] = ok
            rows.append({"pos": pos, "seed": seed, "idx": idx, "arm": arm,
                         "accepted": acc, "true_ok": ok, "ops": ops,
                         "battery_size": len(inputs)})
        # ONLINE learns from this task's failures, for FUTURE tasks only
        for x in viol[:CAP_PER_TASK]:
            t = tuple(x)
            if t not in online_seen and len(online_battery) < CAP_TOTAL:
                online_seen.add(t)
                online_battery.append(list(x))
    wall = round(time.perf_counter() - t0, 2)

    summary = {}
    for arm in ("BASE", "ONLINE", "ORACLE"):
        sub = [r for r in rows if r["arm"] == arm]
        summary[arm] = {"n": len(sub),
                        "true": round(st.fmean([1.0 if r["true_ok"] else 0.0 for r in sub]), 6),
                        "mean_ops": round(st.fmean([r["ops"] for r in sub]), 1),
                        "final_battery": sub[-1]["battery_size"]}

    half = len(order) // 2
    tv = {(r["pos"], r["arm"]): (1.0 if r["true_ok"] else 0.0) for r in rows}
    h1 = range(0, half)
    h2 = range(half, len(order))
    d2 = [tv[(p, "ONLINE")] - tv[(p, "BASE")] for p in h2]
    d1 = [tv[(p, "ONLINE")] - tv[(p, "BASE")] for p in h1]
    p1_point = round(st.fmean(d2), 6)
    p1_ci = _boot_ci(d2, 20261360)
    p2_point = round(st.fmean(d2) - st.fmean(d1), 6)
    p2_ci = _boot_ci([a - b for a, b in zip(d2, d1[: len(d2)])], 20261361)

    P1 = bool(p1_point >= 0.05 and p1_ci[0] > 0.0)
    P2 = bool(p2_point > 0.0)
    P3 = bool(summary["ONLINE"]["mean_ops"] <= 3.0 * summary["BASE"]["mean_ops"])
    verdict = "ONLINE_SELF_REPAIR_SUPPORTED" if (P1 and P3) else "ONLINE_SELF_REPAIR_NOT_SUPPORTED"

    res = {"schema": "cain42.rsi_ho52.online_self_repair.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "seeds": seeds, "stream_length": len(order), "budget": BUDGET,
           "summary": summary,
           "true_by_half": {arm: {"first": round(st.fmean([tv[(p, arm)] for p in h1]), 6),
                                  "second": round(st.fmean([tv[(p, arm)] for p in h2]), 6)}
                            for arm in ("BASE", "ONLINE", "ORACLE")},
           "P1_second_half_difference": p1_point, "P1_ci": p1_ci,
           "P2_curve_delta": p2_point, "P2_ci": p2_ci,
           "final_online_battery_size": len(online_battery),
           "flags": {"P1": P1, "P2": P2, "P3": P3},
           "verdict": verdict, "raw_rows": rows}
    (OUT / "RSI_HO52_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-52 ===")
    for arm in ("BASE", "ONLINE", "ORACLE"):
        s = summary[arm]
        print(f"  {arm:7s} true={s['true']:.3f} ops={s['mean_ops']:.0f} "
              f"final_battery={s['final_battery']}")
    for arm in ("BASE", "ONLINE", "ORACLE"):
        h = res["true_by_half"][arm]
        print(f"  {arm:7s} first={h['first']:.3f} second={h['second']:.3f}")
    print(f"  P1 second-half diff {p1_point:+.4f} CI {p1_ci} -> {P1}")
    print(f"  P2 curve delta {p2_point:+.4f} CI {p2_ci} -> {P2}")
    print(f"  P3 cost ratio {summary['ONLINE']['mean_ops']/max(1e-9,summary['BASE']['mean_ops']):.3f} -> {P3}")
    print(f"  final online battery {len(online_battery)}")
    print("  VERDICT:", verdict)


if __name__ == "__main__":
    main()

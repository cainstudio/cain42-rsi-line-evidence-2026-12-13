"""RSI-HO-53 — corrected online self-repair.

HO-52 was invalid: its ONLINE arm started from a global pool while BASE used each
task's own pool, so the arms never shared a starting battery. This study fixes that
with one design change:

    ONLINE(task) = pool(task) ∪ accumulated_harvest     accumulator starts EMPTY
    BASE(task)   = pool(task)
    ORACLE(task) = pool(task) ∪ short

ONLINE is therefore IDENTICAL to BASE on the first task and diverges only through
learning. All arms use the same attempt_dsl RNG per task, so search order is fixed
and only the acceptance criterion differs.

IMPORTANT ASSUMPTION, stated up front: detecting an accepted-but-wrong program
requires ground truth. In this experiment that is available; in a deployment it
would require a delayed verification signal. The mechanism tested here is therefore
"self-repair given delayed error feedback", not "self-repair with no feedback".

Preregistered
-------------
  P1 LEARNING TRANSFER : true(ONLINE) - true(BASE) on the SECOND HALF >= 0.05,
                         95% CI over tasks excluding 0
  P2 CURVE             : second-half gap exceeds first-half gap (point; CI reported)
  P3 COST              : mean ops(ONLINE) <= 3.0 * mean ops(BASE)

  ONLINE_SELF_REPAIR_SUPPORTED iff P1 and P3.

Prediction (falsifiable): P1 passes. The pool battery's ~12.5% false-accept rate
(HO-51) should supply counterexamples on roughly a dozen of 96 tasks, so the
accumulator should reach a few hundred inputs and later tasks should benefit.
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

OUT = REPO / "CAIN42_RSI_HO53_ONLINE_REPAIR_FIXED_2026-12-12"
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


def _run(task, inputs, true_fn, seed, idx, truth, arm_tag):
    cat = _catalog_b()
    pairs = [(x, true_fn(x)) for x in inputs]
    ev = UnionBatteryEvaluator(IndependentBlindedEvaluatorV4(), pairs)
    res = attempt_dsl(task, BUDGET, cat, random.Random(f"ho53|{seed}|{idx}"),
                      evaluator=ev, blind_id=ev.blind_arm_id(f"HO53_{arm_tag}"))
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
        s = int.from_bytes(hashlib.sha256(b + b"|ho53|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 39000000
        if s not in seeds:
            seeds.append(s)
        i += 1
    order = [(s, k) for s in seeds for k in range(N_TASKS)]

    pre = {
        "schema": "cain42.rsi_ho53.online_repair_fixed.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-53-ONLINE-REPAIR-FIXED",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Corrected HO-52: does the evaluator improve its own acceptance "
                    "process online, given delayed error feedback?",
        "repairs": {"study": "RSI-HO-52-ONLINE-SELF-REPAIR",
                    "defect": "ONLINE started from a global pool while BASE used each "
                              "task's own pool, so the arms never shared a start"},
        "family": "B (depth-5, 5 operators, 6 reducers)",
        "seeds": seeds, "stream_length": len(order), "budget": BUDGET,
        "design": {
            "BASE": "pool(task)",
            "ONLINE": "pool(task) + accumulated_harvest (starts EMPTY)",
            "ORACLE": "pool(task) + short",
        },
        "assumption": "Error detection uses ground truth. This is 'self-repair given "
                      "delayed error feedback', not repair with no feedback.",
        "harvest_cap_per_task": CAP_PER_TASK, "harvest_cap_total": CAP_TOTAL,
        "hypotheses": {
            "P1": "true(ONLINE)-true(BASE) on the second half >= 0.05, 95% CI "
                  "over tasks excluding 0",
            "P2": "second-half gap exceeds first-half gap (point; CI reported)",
            "P3": "mean ops(ONLINE) <= 3.0 * mean ops(BASE)",
        },
        "decision": "ONLINE_SELF_REPAIR_SUPPORTED iff P1 and P3.",
        "prediction": "P1 passes: the pool battery's ~12.5% false-accept rate should "
                      "supply counterexamples on roughly a dozen of 96 tasks.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho53_online_repair_fixed.py",
            "cain/ho10_power/phase_ho47_calibration_transfer.py",
            "cain/ho10_power/phase_ho29_calibrated_loop.py",
            "cain/meta_evo_v4/blinded_evaluator_v4.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pre_p = OUT / "RSI_HO53_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, "stream", len(order), flush=True)

    t0 = time.perf_counter()
    accumulated = []
    acc_seen = set()
    rows = []
    for pos, (seed, idx) in enumerate(order):
        task, true_fn, pool, truth = _ctx(seed, idx)
        union = pool + _short_inputs()
        arms = {"BASE": list(pool), "ONLINE": list(pool) + list(accumulated), "ORACLE": union}
        online_viol = []
        for arm in ("BASE", "ONLINE", "ORACLE"):
            acc, ok, viol, ops = _run(task, arms[arm], true_fn, seed, idx, truth, arm)
            rows.append({"pos": pos, "seed": seed, "idx": idx, "arm": arm,
                         "accepted": acc, "true_ok": ok, "ops": ops,
                         "battery_size": len(arms[arm])})
            if arm == "ONLINE":
                online_viol = viol
        for x in online_viol[:CAP_PER_TASK]:
            t = tuple(x)
            if t not in acc_seen and len(accumulated) < CAP_TOTAL:
                acc_seen.add(t)
                accumulated.append(list(x))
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
    h1, h2 = range(0, half), range(half, len(order))
    d1 = [tv[(p, "ONLINE")] - tv[(p, "BASE")] for p in h1]
    d2 = [tv[(p, "ONLINE")] - tv[(p, "BASE")] for p in h2]
    p1_point = round(st.fmean(d2), 6)
    p1_ci = _boot_ci(d2, 20261370)
    p2_point = round(st.fmean(d2) - st.fmean(d1), 6)
    p2_ci = _boot_ci([a - b for a, b in zip(d2, d1)], 20261371)

    P1 = bool(p1_point >= 0.05 and p1_ci[0] > 0.0)
    P2 = bool(p2_point > 0.0)
    P3 = bool(summary["ONLINE"]["mean_ops"] <= 3.0 * summary["BASE"]["mean_ops"])
    verdict = "ONLINE_SELF_REPAIR_SUPPORTED" if (P1 and P3) else "ONLINE_SELF_REPAIR_NOT_SUPPORTED"

    res = {"schema": "cain42.rsi_ho53.online_repair_fixed.results.v1",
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
           "final_accumulated_size": len(accumulated),
           "flags": {"P1": P1, "P2": P2, "P3": P3},
           "verdict": verdict, "raw_rows": rows}
    (OUT / "RSI_HO53_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-53 ===")
    for arm in ("BASE", "ONLINE", "ORACLE"):
        s = summary[arm]
        print(f"  {arm:7s} true={s['true']:.3f} ops={s['mean_ops']:.0f} final_battery={s['final_battery']}")
    for arm in ("BASE", "ONLINE", "ORACLE"):
        h = res["true_by_half"][arm]
        print(f"  {arm:7s} first={h['first']:.3f} second={h['second']:.3f}")
    print(f"  accumulated {len(accumulated)} inputs")
    print(f"  P1 {p1_point:+.4f} CI {p1_ci} -> {P1}")
    print(f"  P2 {p2_point:+.4f} CI {p2_ci} -> {P2}")
    print(f"  P3 ratio {summary['ONLINE']['mean_ops']/max(1e-9,summary['BASE']['mean_ops']):.3f} -> {P3}")
    print("  VERDICT:", verdict)


if __name__ == "__main__":
    main()

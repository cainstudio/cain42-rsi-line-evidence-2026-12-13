"""RSI-LFS-2 — does online self-repair survive a PROTECTED scoring set?

WHY THIS STUDY
--------------
HO-53/54/55 established that an evaluator which appends its own detected
counterexamples to its acceptance battery solves more family-B tasks. But the
scoring set in all of them (`truth`) is built from the *same* pool that feeds the
battery plus the 155 short inputs (length 1-3) that the harvest preferentially
draws from. A battery item that is also a scoring item makes an accepted program
correct on that item by construction. The metric is therefore partly self-graded,
and the size of that bias was never measured.

LFS-2 removes the overlap by construction: every accepted program is scored on a
PROTECTED set P of inputs that (a) no arm's battery contains, (b) is absent from
the truth set, and (c) lies in a length band (4-9, plus fresh long) that no truth
set or battery enumerates.

Design (family B, HO-53 generator, budget 51,200, 192 fresh tasks, one fixed stream):
  BASE     pool(task)
  ONLINE   pool(task) + self-harvested counterexamples (starts EMPTY)   [HO-53]
  RANDACC  pool(task) + volume-matched random probe inputs              [HO-54 control]

Primary endpoint: P_wrong = accepted and fails a P input.
Secondary, reported only: T_wrong = accepted and fails a truth input (the old metric).

Preregistered hypotheses
  GATE  BASE P_wrong >= 20 over 192 tasks, else HEADROOM_FAILED (uninformative)
  L1    ONLINE vs BASE on P_wrong: exact one-sided sign test p < 0.05 AND
        relative reduction >= 25 %            (does the effect survive fair scoring?)
  L2    ONLINE vs RANDACC on P_wrong: same test p < 0.05   (content, not volume)
  L3    P_true(ONLINE) - P_true(BASE) >= -0.02 per task      (not bought by refusing)
  L4    mean ops(ONLINE) <= 3.0 * mean ops(BASE)
  S1    T_wrong comparison, reported only (quantifies the size of the old bias)

Decision: HEADROOM_FAILED if not GATE; PROTECTED_SELF_REPAIR_SUPPORTED iff
L1,L3,L4; PROTECTED_SELF_REPAIR_NOT_SUPPORTED otherwise. L2 decides
CONTENT_SPECIFIC vs VOLUME_NOT_EXCLUDED. Assumption unchanged: delayed ground
truth is available for repair (that is the mechanism under test, not a hidden
oracle for acceptance).

Pilot disclosure (non-sealed seeds 1..8 x 2 tasks = 16, BASE only, before freezing):
budget 3,200 P_wrong 3/16; 12,800 P_wrong 4/16; 51,200 P_wrong 4/16 and T_wrong 6/16.
51,200 was chosen (HO-53's canonical budget; headroom ~25 % of tasks).
"""
from __future__ import annotations

import hashlib
import json
import math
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
from cain.ho10_power import phase_ho55_fresh_transfer as h55  # noqa: E402
from cain.ho10_power.phase_ho47_calibration_transfer import POOL_B  # noqa: E402

OUT = REPO / "CAIN42_RSI_LFS2_WITHIN_FAMILY_2026-12-13"
STATUS = h55.STATUS
BUDGET = 51200
N_TASKS = 192
CAP_PER_TASK, CAP_TOTAL = 40, 800
GATE_MIN = 20
ARMS = ("BASE", "ONLINE", "RANDACC")


def protected(seed, idx, true_fn, pool, truth):
    """P: 40 inputs of length 4-9 + 20 long, disjoint from pool and truth."""
    rng = random.Random(f"lfs2|P|{seed}|{idx}")
    seen = {tuple(x) for x in pool} | {tuple(x) for x, _ in truth}
    out, short_band = [], 0
    while short_band < 40:
        n = rng.randint(4, 9)
        x = [rng.choice(POOL_B) for _ in range(n)]
        if tuple(x) not in seen:
            seen.add(tuple(x))
            out.append(x)
            short_band += 1
    long_band = 0
    while long_band < 20:
        n = rng.randint(10, 90)
        x = [rng.choice(POOL_B) for _ in range(n)]
        if tuple(x) not in seen:
            seen.add(tuple(x))
            out.append(x)
            long_band += 1
    return [(x, true_fn(x)) for x in out]


def run_arm(pool, battery, task, true_fn, seed, idx, cat, arm):
    ev = UnionBatteryEvaluator(IndependentBlindedEvaluatorV4(),
                              [(x, true_fn(x)) for x in battery])
    res = attempt_dsl(task, BUDGET, cat, random.Random(f"lfs2|{seed}|{idx}"),
                      evaluator=ev, blind_id=ev.blind_arm_id(f"LFS2_{arm}"))
    return res, ev


def fails(fn, pairs):
    """Return every input in `pairs` on which fn is wrong or raises."""
    out = []
    for x, y in pairs:
        try:
            if fn(x) != y:
                out.append(list(x))
        except Exception:
            out.append(list(x))
    return out


def stream(order):
    cat = h55.FAM["B"]["cat"]()
    on, on_seen, rd, rows = [], set(), [], []
    for pos, (seed, idx) in enumerate(order):
        task, true_fn, pool, truth = h55._ctx("B", seed, idx)
        P = protected(seed, idx, true_fn, pool, truth)
        batteries = {"BASE": list(pool), "ONLINE": list(pool) + on, "RANDACC": list(pool) + rd}
        viol_on = []
        for arm in ARMS:
            res, ev = run_arm(pool, batteries[arm], task, true_fn, seed, idx, cat, arm)
            acc = bool(res["solved"])
            tviol, pviol = [], []
            if acc and res["fn"] is not None:
                tviol = fails(res["fn"], truth)
                pviol = fails(res["fn"], P)
            tw, pw = bool(tviol), bool(pviol)
            rows.append({"pos": pos, "seed": seed, "idx": idx, "arm": arm,
                         "accepted": acc, "T_wrong": bool(acc and tw),
                         "P_wrong": bool(acc and pw), "P_true": bool(acc and not pw),
                         "T_true": bool(acc and not tw),
                         "ops": res["total_ops"] + getattr(ev, "probe_checks", 0),
                         "battery_size": len(batteries[arm]),
                         "P_size": len(P)})
            if arm == "ONLINE":
                viol_on = tviol
        added = 0
        for x in viol_on[:CAP_PER_TASK]:
            t = tuple(x)
            if t not in on_seen and len(on) < CAP_TOTAL:
                on_seen.add(t)
                on.append(list(x))
                added += 1
        if added:
            rd += h55._rand_inputs("B", pos, added)
    return rows, len(on)


def sign_p(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def analyse(rows):
    tv = {(r["pos"], r["arm"]): r for r in rows}
    ks = sorted({r["pos"] for r in rows})
    def pair(a1, a2, col):
        b = sum(1 for k in ks if tv[(k, a2)][col] and not tv[(k, a1)][col])
        c = sum(1 for k in ks if tv[(k, a1)][col] and not tv[(k, a2)][col])
        return {"b": b, "c": c, "p_one_sided": sign_p(b, c)}
    wrong = {a: sum(tv[(k, a)]["P_wrong"] for k in ks) for a in ARMS}
    twrong = {a: sum(tv[(k, a)]["T_wrong"] for k in ks) for a in ARMS}
    ptrue = {a: sum(tv[(k, a)]["P_true"] for k in ks) / len(ks) for a in ARMS}
    ops = {a: st.fmean(tv[(k, a)]["ops"] for k in ks) for a in ARMS}
    out = {"n_tasks": len(ks), "P_wrong": wrong, "P_true": ptrue, "T_wrong": twrong,
           "online_vs_base": pair("ONLINE", "BASE", "P_wrong"),
           "online_vs_rand": pair("ONLINE", "RANDACC", "P_wrong"),
           "T_online_vs_base": pair("ONLINE", "BASE", "T_wrong"),
           "rel_reduction": (1 - wrong["ONLINE"] / wrong["BASE"]) if wrong["BASE"] else 0.0,
           "T_rel_reduction": (1 - twrong["ONLINE"] / twrong["BASE"]) if twrong["BASE"] else 0.0,
           "P_true_diff": ptrue["ONLINE"] - ptrue["BASE"],
           "ops_ratio": ops["ONLINE"] / ops["BASE"],
           "ops": ops}
    F = {"GATE": wrong["BASE"] >= GATE_MIN,
         "L1": out["online_vs_base"]["p_one_sided"] < 0.05 and out["rel_reduction"] >= 0.25,
         "L2": out["online_vs_rand"]["p_one_sided"] < 0.05,
         "L3": out["P_true_diff"] >= -0.02,
         "L4": out["ops_ratio"] <= 3.0}
    if not F["GATE"]:
        v = "HEADROOM_FAILED"
    elif F["L1"] and F["L3"] and F["L4"]:
        v = "PROTECTED_SELF_REPAIR_SUPPORTED"
    else:
        v = "PROTECTED_SELF_REPAIR_NOT_SUPPORTED"
    return out, F, v


def main():
    OUT.mkdir(exist_ok=True)
    beacon = get_drand_beacon()
    bb = bytes.fromhex(beacon["randomness"])
    seeds, i = [], 0
    while len(seeds) < 32:
        v = int.from_bytes(hashlib.sha256(bb + b"|lfs2|B|" + i.to_bytes(4, "big")).digest()[:4],
                           "big") % 90000 + 64000000
        if v not in seeds:
            seeds.append(v)
        i += 1
    order = [(s, k) for s in seeds for k in range(6)][:N_TASKS]
    pre = {
        "schema": "cain42.rsi_lfs2.within_family.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-LFS-2-WITHIN-FAMILY",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does HO-53's online self-repair effect survive scoring on a protected "
                    "set that no battery contains and that is absent from the truth set?",
        "motivation": "HO-53/54/55 score accepted programs on `truth`, which contains the probe "
                      "pool and all 155 short inputs that the harvest draws from. A battery item "
                      "that is also a scoring item is passed by construction. LFS-2 removes that "
                      "overlap.",
        "design": {"family": "B (HO-53 generator, depth 5, ops diff/cummax/reverse/rle/prefix_sum)",
                   "budget": BUDGET, "n_tasks": N_TASKS, "stream": "one fixed beacon order",
                   "arms": {"BASE": "pool(task)",
                            "ONLINE": "pool(task) + self-harvested counterexamples (starts EMPTY)",
                            "RANDACC": "pool(task) + volume-matched random probe inputs"},
                   "protected_P": "per task: 40 inputs of length 4-9 + 20 of length 10-90, "
                                  "disjoint from pool and truth by tuple; shared by all arms",
                   "cap_per_task": CAP_PER_TASK, "cap_total": CAP_TOTAL},
        "seeds": seeds,
        "endpoints": {"primary": "P_wrong count (accepted and fails a P input)",
                      "secondary": "T_wrong (old metric, reported only)", "P_size_per_task": 60},
        "hypotheses": {
            "GATE": f"BASE P_wrong >= {GATE_MIN} over {N_TASKS} tasks",
            "L1": "ONLINE vs BASE P_wrong: one-sided exact sign test p<0.05 and relative "
                  "reduction >= 25%",
            "L2": "ONLINE vs RANDACC P_wrong: p<0.05",
            "L3": "P_true(ONLINE)-P_true(BASE) >= -0.02",
            "L4": "mean ops(ONLINE) <= 3.0 * mean ops(BASE)",
            "S1": "T_wrong comparison, reported only"},
        "decision": "HEADROOM_FAILED if not GATE; PROTECTED_SELF_REPAIR_SUPPORTED iff L1,L3,L4; "
                    "else PROTECTED_SELF_REPAIR_NOT_SUPPORTED. L2 -> CONTENT_SPECIFIC else "
                    "VOLUME_NOT_EXCLUDED.",
        "prediction": "L1 passes but the effect shrinks materially versus HO-53's T-based +10.4pp, "
                      "because part of HO-53's gain was self-grading. L2 is the open question: "
                      "counterexample content should still beat volume.",
        "pilot_disclosure": "Non-sealed seeds 1..8 x 2 tasks, BASE only: P_wrong 3/16 at budget "
                            "3,200, 4/16 at 12,800, 4/16 at 51,200 (T_wrong 6/16 at 51,200). "
                            "51,200 chosen as HO-53's canonical budget.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_lfs2_protected_selfrepair.py",
            "cain/ho10_power/phase_ho55_fresh_transfer.py",
            "cain/ho10_power/phase_ho47_calibration_transfer.py",
            "cain/ho10_power/phase_ho29_calibrated_loop.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pp = OUT / "RSI_LFS2_PREREGISTRATION.json"
    pp.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pp)
    pre_sha = hashlib.sha256(pp.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    rows, harvested = stream(order)
    wall = round(time.perf_counter() - t0, 2)
    stats, flags, verdict = analyse(rows)
    res = {"schema": "cain42.rsi_lfs2.within_family.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "harvested": harvested, "stats": stats, "flags": flags, "verdict": verdict,
           "attribution": "CONTENT_SPECIFIC" if flags["L2"] else "VOLUME_NOT_EXCLUDED",
           "external_replications": 0, "raw_rows": rows}
    (OUT / "RSI_LFS2_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")
    print("\n=== RSI-LFS-2 === wall", wall, "harvested", harvested)
    print(json.dumps({k: v for k, v in stats.items()}, indent=1))
    print("flags", flags, "VERDICT", verdict)


if __name__ == "__main__":
    main()

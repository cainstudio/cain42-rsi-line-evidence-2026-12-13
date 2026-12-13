"""RSI-HO-21 — evaluator blind spot and repair under distribution shift.

A pilot found that 37 wrong programs passed train + adv + test AND the 8-example
hidden split, but failed on distribution-shifted inputs.  Every solve-rate claim
in this programme rests on that hidden split, so this is a verification-critical
question, not a capability question.

Part A (mechanism)
------------------
For 24 depth-4 tasks, enumerate the full 2,411-atom catalog and classify atoms:

    visible_pass   matches train + adv + test
    hidden_accept  visible_pass AND matches hidden_eval (8 examples)
    shift_fail     hidden_accept AND fails the shifted battery

    false_accept_rate = shift_fail / hidden_accept

Part B (impact and repair)
--------------------------
Run the real budgeted search (3,200 ops) on 72 tasks with two evaluators:

    STANDARD  the existing IndependentBlindedEvaluatorV4
    SHIFT     STANDARD plus a labelled distribution-shift battery
              (long sequences, large magnitudes, constants, alternating, zeros;
               labels supplied by the generator, never visible to the candidate)

Every accepted program is then verified against 120 fresh labelled probes
(original + shifted).  We measure reported solve vs TRUE solve and the
over-report for each evaluator.

Preregistered
-------------
  A1 BLIND_SPOT : false_accept_rate >= 2%
  B1 OVER_REPORT: STANDARD (reported - true) >= +2 percentage points
  B2 REPAIR     : SHIFT over-report <= 1pp AND SHIFT true_solve >= STANDARD
                  true_solve - 1pp
  EVALUATOR_BLIND_SPOT_CONFIRMED iff A1 and B1; REPAIR_CONFIRMED iff B2.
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
from typing import Any

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.meta_evo_v3.phase4_rsi_so2 import get_drand_beacon, tsr_stamp  # noqa: E402
from cain.meta_evo_v4.blinded_evaluator_v4 import IndependentBlindedEvaluatorV4  # noqa: E402
from cain.meta_evo_v9.atom_dsl import BASE_OPS, REDUCERS, build_atom_catalog, attempt_dsl  # noqa: E402
from cain.ho10_power.depth_closure import build_tasks_from_specs, compose_atom, extend  # noqa: E402

OUT = REPO / "CAIN42_RSI_HO21_EVALUATOR_AUDIT_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
BUDGET = 3200
N_SEEDS = 12
TASKS_PER_SEED_A = 2
TASKS_PER_SEED_B = 6
BASE_NAMES = list(BASE_OPS)
POOL = [2, 3, 5, 7, 11, 13, -3, -5, -7, 0, 1, 4, 6, 9, 15, -2, 8, -4]


def _l1l2l3():
    l1 = build_atom_catalog(depth=2)
    l2, _ = extend(l1, BASE_OPS)
    l3, _ = extend(l2, BASE_OPS)
    return l3


def _shift_pairs(true_fn, rng: random.Random) -> list[tuple[list[int], int]]:
    xs = []
    xs += [[rng.choice(POOL) for _ in range(rng.randint(40, 120))] for _ in range(3)]
    xs += [[rng.randint(-10**6, 10**6) for _ in range(rng.randint(10, 20))] for _ in range(3)]
    xs += [[7] * 12, [0] * 12, [-3] * 12]
    xs += [[1, -1] * 8, [5, 0] * 8]
    xs += [[0] * 15]
    out = []
    for x in xs:
        try:
            out.append((x, true_fn(x)))
        except Exception:
            pass
    return out


def _probe_pairs(true_fn, rng: random.Random) -> list[tuple[list[int], int]]:
    xs = []
    xs += [[rng.choice(POOL) for _ in range(rng.randint(5, 60))] for _ in range(60)]
    xs += [[rng.randint(-10**6, 10**6) for _ in range(rng.randint(5, 40))] for _ in range(20)]
    xs += [[7] * 12, [0] * 12, [-3] * 12, [1, -1] * 8, [0] * 15]
    out = []
    for x in xs:
        try:
            out.append((x, true_fn(x)))
        except Exception:
            pass
    return out


class ShiftEvaluator:
    def __init__(self, base, pairs):
        self.base = base
        self.pairs = pairs

    def score_candidate(self, blind_id, candidate_fn, full_task_with_hidden,
                        reported_ops, observed_ops=None):
        sc = self.base.score_candidate(blind_id, candidate_fn, full_task_with_hidden,
                                       reported_ops, observed_ops)
        if not sc.get("accepted"):
            return sc
        for x, y in self.pairs:
            try:
                if candidate_fn(x) != y:
                    return {"blind_id": blind_id, "accepted": False,
                            "false_positive": True, "reason": "SHIFT_SPLIT_FAIL"}
            except Exception:
                return {"blind_id": blind_id, "accepted": False,
                        "false_positive": True, "reason": "SHIFT_SPLIT_EXCEPTION"}
        return sc


def _make_task(seed, tag):
    rng = random.Random(f"ho21|{tag}|{seed}")
    names = [rng.choice(BASE_NAMES) for _ in range(4)]
    red = rng.choice(list(REDUCERS))
    atom = compose_atom(names)
    true_fn = lambda xs, _a=atom, _r=REDUCERS[red]: _r(_a(xs))
    task = build_tasks_from_specs(seed, [(names, red)], tag)[0]
    return task, true_fn, names, red


def _matches(fn, pairs):
    for x, y in pairs:
        try:
            if fn(x) != y:
                return False
        except Exception:
            return False
    return True


def _job(seed):
    cat = _l1l2l3()
    atoms = list(cat.items())
    rows_a, rows_b = [], []
    # ---------- Part A ----------
    for k in range(TASKS_PER_SEED_A):
        task, true_fn, names, red = _make_task(seed + 1000 * k, "ho21a")
        vis = task["train"] + task["adv"] + task["test"]
        s_rng = random.Random(f"ho21|shift|{seed}|{k}")
        shift = _shift_pairs(true_fn, s_rng)
        visible = hidden = shiftfail = 0
        for an, af in atoms:
            f = lambda xs, _a=af, _r=REDUCERS[red]: _r(_a(xs))
            if not _matches(f, vis):
                continue
            visible += 1
            if not _matches(f, task["hidden_eval"]):
                continue
            hidden += 1
            if not _matches(f, shift):
                shiftfail += 1
        rows_a.append({"seed": seed, "k": k, "visible_pass": visible,
                       "hidden_accept": hidden, "shift_fail": shiftfail})
    # ---------- Part B ----------
    for k in range(TASKS_PER_SEED_B):
        task, true_fn, names, red = _make_task(seed + 7000 * k + 3, "ho21b")
        s_rng = random.Random(f"ho21|shiftb|{seed}|{k}")
        shift = _shift_pairs(true_fn, s_rng)
        p_rng = random.Random(f"ho21|probe|{seed}|{k}")
        # ground-truth probes are a SUPERSET of the shift battery, so a candidate
        # rejected for failing the shift split is genuinely wrong, not a false rejection
        probes = _probe_pairs(true_fn, p_rng) + shift
        for arm in ("STANDARD", "SHIFT"):
            ev = IndependentBlindedEvaluatorV4()
            if arm == "SHIFT":
                ev = ShiftEvaluator(ev, shift)
            res = attempt_dsl(task, BUDGET, cat, random.Random(f"ho21|search|{seed}|{k}"),
                              evaluator=ev, blind_id=ev.base.blind_arm_id(f"HO21_{arm}")
                              if arm == "SHIFT" else ev.blind_arm_id(f"HO21_{arm}"))
            accepted = bool(res["solved"])
            true_ok = bool(accepted and res["fn"] is not None and _matches(res["fn"], probes))
            rows_b.append({"seed": seed, "k": k, "arm": arm, "accepted": accepted,
                           "true_ok": true_ok, "ops": res["total_ops"],
                           "fp": res["false_positives"], "atom": res["atom"],
                           "true_atom": "_o_".join(names)})
    return {"rows_a": rows_a, "rows_b": rows_b}


def main():
    beacon = get_drand_beacon()
    b = bytes.fromhex(beacon["randomness"])
    seeds, i = [], 0
    while len(seeds) < N_SEEDS:
        s = int.from_bytes(hashlib.sha256(b + b"|ho21|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 16000000
        if s not in seeds:
            seeds.append(s)
        i += 1

    pre = {
        "schema": "cain42.rsi_ho21.evaluator_audit.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-21-EVALUATOR-SHIFT-AUDIT",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does the same-distribution hidden split accept look-alike programs, and does a "
                    "labelled distribution-shift battery repair it without losing true solves?",
        "seeds": seeds, "budget_ops": BUDGET,
        "part_a": {"tasks": N_SEEDS * TASKS_PER_SEED_A, "catalog": "depth-4 (2,411 atoms)"},
        "part_b": {"tasks": N_SEEDS * TASKS_PER_SEED_B, "probes_per_task": 120,
                   "arms": ["STANDARD", "SHIFT"]},
        "shift_battery": ["long 40-120", "large +-1e6", "constant", "alternating", "zeros"],
        "hypotheses": {
            "A1": "false_accept_rate = shift_fail/hidden_accept >= 2%",
            "B1": "STANDARD over-report (reported - true) >= +2pp",
            "B2": "SHIFT over-report <= 1pp AND SHIFT true_solve >= STANDARD true_solve - 1pp",
        },
        "decision": "EVALUATOR_BLIND_SPOT_CONFIRMED iff A1 and B1; REPAIR_CONFIRMED iff B2.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho21_evaluator_audit.py",
            "cain/ho10_power/depth_closure.py",
            "cain/meta_evo_v9/atom_dsl.py",
            "cain/meta_evo_v4/blinded_evaluator_v4.py")},
    }
    pre_p = OUT / "RSI_HO21_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    with mp.get_context("fork").Pool(6, maxtasksperchild=2) as pool:
        jobs = pool.map(_job, seeds, chunksize=1)
    wall = round(time.perf_counter() - t0, 2)
    A = [r for j in jobs for r in j["rows_a"]]
    B = [r for j in jobs for r in j["rows_b"]]

    vis = sum(r["visible_pass"] for r in A)
    acc = sum(r["hidden_accept"] for r in A)
    sf = sum(r["shift_fail"] for r in A)
    fa_rate = (sf / acc) if acc else 0.0

    partb = {}
    for arm in ("STANDARD", "SHIFT"):
        sub = [r for r in B if r["arm"] == arm]
        reported = st.fmean([1.0 if r["accepted"] else 0.0 for r in sub])
        true = st.fmean([1.0 if r["true_ok"] else 0.0 for r in sub])
        partb[arm] = {"reported": round(reported, 6), "true": round(true, 6),
                      "over_report": round(reported - true, 6),
                      "mean_ops": round(st.fmean([r["ops"] for r in sub]), 1),
                      "fp": sum(r["fp"] for r in sub), "n": len(sub)}
    A1 = bool(fa_rate >= 0.02)
    B1 = bool(partb["STANDARD"]["over_report"] >= 0.02)
    B2 = bool(partb["SHIFT"]["over_report"] <= 0.01
              and partb["SHIFT"]["true"] >= partb["STANDARD"]["true"] - 0.01)
    verdicts = []
    verdicts.append("EVALUATOR_BLIND_SPOT_CONFIRMED" if (A1 and B1) else "EVALUATOR_SOUND_ON_THIS_FAMILY")
    verdicts.append("REPAIR_CONFIRMED" if B2 else "REPAIR_NOT_CONFIRMED")

    res = {"schema": "cain42.rsi_ho21.evaluator_audit.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "seeds": seeds,
           "part_a": {"visible_pass": vis, "hidden_accept": acc, "shift_fail": sf,
                      "false_accept_rate": round(fa_rate, 6), "rows": A},
           "part_b": partb, "raw_rows_b": B,
           "flags": {"A1": A1, "B1": B1, "B2": B2},
           "verdict": " · ".join(verdicts)}
    (OUT / "RSI_HO21_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-21 ===")
    print(f"  A: visible_pass={vis} hidden_accept={acc} shift_fail={sf} false_accept_rate={fa_rate:.4f}")
    for arm, s in partb.items():
        print(f"  B {arm:8s} reported={s['reported']:.4f} true={s['true']:.4f} "
              f"over={s['over_report']:+.4f} ops={s['mean_ops']:.0f} fp={s['fp']}")
    print("  flags", A1, B1, B2, "->", res["verdict"])


if __name__ == "__main__":
    main()

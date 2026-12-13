"""RSI-HO-15: can the meta-evolution AUTONOMOUSLY DISCOVER the representational
lever that unlocks composition?

The concurrent HO-13 showed that the pair {el_stage1_beam_abstraction,
el_two_stage_compositional_synth} lifts two-stage composition solve from 0.000 to
~0.615 with 24/24 paired wins.  But HO-13 *hand-set* those levers.  The
recursive-self-improvement question is different:

    can the cold-start meta-loop, with every lever OFF, discover that lever
    pair itself, from task evidence alone?

This is a genuine test of autonomous mechanism discovery: the system is not told
which representation to use, and one arm is ablated so that the lever cannot be
proposed at all.

Arms (all evaluated on held-out composition pairs, never used for adaptation)
-----------------------------------------------------------------------------
  A_DISCOVER        M0_EL_WEAK (all levers OFF) + 3 generations of the L4
                    meta-loop on 12 dev composition probes.
  B_PAIR            both levers pre-enabled, 0 generations (upper bound).
  B_BEAM            beam only, 0 generations.
  B_TWOSTAGE        two-stage only, 0 generations.
  C_ABLATED         exactly A, but the two-stage lever is removed from the
                    lever catalogue in-process, so the loop cannot propose or
                    adopt it.
  CM                compute-matched nonrecursive control (budget 760 ops/task).

Preregistered
-------------
  H1 DISCOVERY_EFFICIENCY : solve_H(A) >= 0.70 * solve_H(B_PAIR)
  H2 CAUSALITY            : solve_H(A) - solve_H(C_ABLATED) >= +0.15
  H3 MECHANISM            : both levers active in >= 70% of A seeds
  H4 BASELINE             : solve_H(A) - solve_H(CM) >= +0.05
  META_DISCOVERS_REPRESENTATION iff H1 and H2 and H3.

If H1 passes but H2 fails, the gain is not attributable to the lever (the
meta-loop found something else).  If H1 fails, autonomous discovery of the
representation is NOT achieved by this loop, which is the exact next gap.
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

from cain.hda2_rsi.phase1_2_forensics import paired_stats  # noqa: E402
from cain.meta_evo_v3.meta_discovery_v3 import GovernanceGate  # noqa: E402
from cain.meta_evo_v3.phase4_rsi_so2 import get_drand_beacon, tsr_stamp  # noqa: E402
from cain.meta_evo_v4.blinded_evaluator_v4 import IndependentBlindedEvaluatorV4  # noqa: E402
from cain.meta_evo_v4.empty_lib_engine_v4 import (  # noqa: E402
    EL_LEVER_CATALOG, M0_EL_WEAK,
)
from cain.meta_evo_v5.lodo_meta_evolver_v5 import (  # noqa: E402
    V5_BASE_ARCHITECTURES, eval_mech_v5_crn, run_v5_meta_step,
)
from cain.meta_evo_v5.universal_nonrec_control_v5 import run_universal_nonrecursive_search  # noqa: E402
from cain.meta_evo_v9.compositional_family import (  # noqa: E402
    build_heldout_tasks, build_tasks,
)

OUT = REPO / "CAIN42_RSI_HO15C_FP_PARITY_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
L_BEAM = "el_stage1_beam_abstraction"
L_TWO = "el_two_stage_compositional_synth"
GENS = 3
N_PROBES = 12
TASK_BUDGET = 850
META_BUDGET = 5200
N_SEEDS = 24


def _mech(**on) -> dict:
    m = dict(M0_EL_WEAK)
    m.update(on)
    return m


def _eval(cur, tasks, seed, ev, bid, tag):
    er = eval_mech_v5_crn(cur, tasks, TASK_BUDGET, seed, tag, ev, bid)
    return er


def _run(arm, seed):
    if arm == "C_ABLATED":
        # in-process ablation: the two-stage lever cannot be proposed or adopted
        EL_LEVER_CATALOG.pop(L_TWO, None)
        import cain.meta_evo_v5.lodo_meta_evolver_v5 as L
        L.AGNOSTIC_SYNERGY_BUNDLES[:] = [b for b in L.AGNOSTIC_SYNERGY_BUNDLES if L_TWO not in b]

    ev = IndependentBlindedEvaluatorV4()
    bid = ev.blind_arm_id(f"HO15_{arm}")
    held = build_heldout_tasks(seed)
    dev = build_tasks(seed)[:N_PROBES]

    if arm == "B_PAIR":
        cur = _mech(**{L_BEAM: True, L_TWO: True})
        meta_ops = 0
    elif arm == "B_BEAM":
        cur = _mech(**{L_BEAM: True})
        meta_ops = 0
    elif arm == "B_TWOSTAGE":
        cur = _mech(**{L_TWO: True})
        meta_ops = 0
    elif arm == "CM":
        solved, ops, fps = 0, 0, 0
        for t in held:
            r = run_universal_nonrecursive_search(
                t, budget_ops=760,
                rng=random.Random(f"ho15|cm|{seed}|{t['task_id']}"),
                evaluator=ev, blind_id=bid)
            ops += r["total_ops"]
            fps += r["false_positives"]
            solved += 1 if r["solved"] else 0
        return {"arm": arm, "seed": seed,
                "held_solve": round(solved / max(1, len(held)), 6),
                "held_ops": ops, "meta_ops": 0, "fp": fps,
                "levers": [], "n_levers": 0,
                "has_beam": False, "has_two_stage": False}
    else:
        gate = GovernanceGate()
        cur = dict(M0_EL_WEAK)
        bstate: dict[str, list[float]] = {}
        meta_ops = 0
        fps_meta = 0
        for g in range(1, GENS + 1):
            rec = run_v5_meta_step(
                V5_BASE_ARCHITECTURES["L4_M1_EIG_STRATIFIED_SYNERGY"], cur, dev,
                TASK_BUDGET, META_BUDGET, seed, g,
                random.Random(f"ho15|{arm}|{seed}|g{g}"),
                gate=gate, evaluator=ev, blind_id=bid, bayes_state=bstate)
            meta_ops += rec["meta_ops"]
            fps_meta += rec["false_positives"]
            if rec["adopted"] is not None:
                cur = rec["adopted"]

    er = _eval(cur, held, seed + 424242, ev, bid, f"ho15_{arm}_held")
    active = sorted(k for k, v in cur.items() if v)
    return {"arm": arm, "seed": seed,
            "held_solve": round(er["solve_rate"], 6),
            "held_ops": er["total_ops"], "meta_ops": meta_ops,
            "fp": er["false_positives"] + (fps_meta if arm not in ("B_PAIR", "B_BEAM", "B_TWOSTAGE") else 0),
            "levers": active, "n_levers": len(active),
            "has_beam": bool(cur.get(L_BEAM, False)),
            "has_two_stage": bool(cur.get(L_TWO, False))}


def _job(a):
    try:
        return _run(*a)
    except Exception as e:  # noqa: BLE001
        return {"arm": a[0], "seed": a[1], "error": f"{type(e).__name__}: {e}"}


def main():
    beacon = get_drand_beacon()
    b = bytes.fromhex(beacon["randomness"])
    seeds, i = [], 0
    while len(seeds) < N_SEEDS:
        s = int.from_bytes(hashlib.sha256(b + b"|ho15c|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 9200000
        if s not in seeds:
            seeds.append(s)
        i += 1
    arms = ["A_DISCOVER", "B_PAIR", "B_BEAM", "B_TWOSTAGE", "C_ABLATED", "CM"]

    pre = {
        "schema": "cain42.rsi_ho15c.fp_parity.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-15-META-DISCOVERS-REPRESENTATION",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Can the cold-start meta-loop discover the composition lever pair from task evidence alone?",
        "family": {"dev": "compositional_2stage build_tasks (24 pairs, first 12 as probes)",
                   "held": "compositional_2stage build_heldout_tasks (12 disjoint pairs)"},
        "seeds": seeds, "arms": arms, "generations": GENS,
        "probe_budget_ops": TASK_BUDGET, "meta_budget_ops": META_BUDGET,
        "c_ablation": "el_two_stage_compositional_synth removed from EL_LEVER_CATALOG and from "
                      "AGNOSTIC_SYNERGY_BUNDLES inside the worker process before the run",
        "hypotheses": {
            "H1": "held(A) >= 0.70 * held(B_PAIR)",
            "H2": "held(A) - held(C_ABLATED) >= +0.15",
            "H3": "both levers active in >= 70% of A seeds",
            "H4": "held(A) - held(CM) >= +0.05",
        },
        "decision": "META_DISCOVERY_BEATS_PAIR_WITH_FP_PARITY iff H1 and H2 and H3 and (held(A)-held(B_PAIR)>=+0.03) and A_FP<=min(B_PAIR_FP,CM_FP).",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho15c_fp_parity.py",
            "cain/meta_evo_v9/compositional_family.py",
            "cain/meta_evo_v4/empty_lib_engine_v4.py",
            "cain/meta_evo_v5/lodo_meta_evolver_v5.py",
            "cain/meta_evo_v5/universal_nonrec_control_v5.py")},
    }
    pre_p = OUT / "RSI_HO15C_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    # One pool per arm: the C_ABLATED arm mutates the lever catalogue in-process,
    # so arm isolation must be structural, not order-dependent.
    rows = []
    for a in arms:
        with mp.get_context("fork").Pool(6, maxtasksperchild=6) as pool:
            rows.extend(pool.map(_job, [(a, sd) for sd in seeds], chunksize=1))
    wall = round(time.perf_counter() - t0, 2)
    errs = [r for r in rows if "error" in r]
    by = {}
    for r in rows:
        if "error" not in r:
            by.setdefault(r["arm"], {})[r["seed"]] = r
    summary = {}
    for a in arms:
        if a not in by:
            continue
        sv = [by[a][s]["held_solve"] for s in seeds]
        summary[a] = {
            "n": len(sv), "held_solve": round(st.fmean(sv), 6),
            "sd": round(st.stdev(sv), 6) if len(sv) > 1 else 0.0,
            "held_ops": round(st.fmean([by[a][s]["held_ops"] for s in seeds]), 1),
            "meta_ops": round(st.fmean([by[a][s]["meta_ops"] for s in seeds]), 1),
            "fp": sum(by[a][s]["fp"] for s in seeds),
            "n_levers_mean": round(st.fmean([by[a][s]["n_levers"] for s in seeds]), 2),
            "has_beam_rate": round(st.fmean([1.0 if by[a][s].get("has_beam") else 0.0 for s in seeds]), 4),
            "has_two_stage_rate": round(st.fmean([1.0 if by[a][s].get("has_two_stage") else 0.0 for s in seeds]), 4),
        }
    val = lambda a: [by[a][s]["held_solve"] for s in seeds]
    h1_stat = summary["A_DISCOVER"]["held_solve"] / max(1e-9, summary["B_PAIR"]["held_solve"])
    h2_stat = paired_stats(val("A_DISCOVER"), val("C_ABLATED"))
    h4_stat = paired_stats(val("A_DISCOVER"), val("CM")) if "CM" in by else None
    H1 = bool(h1_stat >= 0.70)
    H2 = bool(h2_stat["mean"] >= 0.15 and h2_stat["ci95_t"][0] > 0)
    H3 = bool(summary["A_DISCOVER"]["has_beam_rate"] >= 0.70 and summary["A_DISCOVER"]["has_two_stage_rate"] >= 0.70)
    H4 = bool(h4_stat and h4_stat["mean"] >= 0.05 and h4_stat["ci95_t"][0] > 0)
    h5_stat = paired_stats(val("A_DISCOVER"), val("B_PAIR"))
    H5 = bool(h5_stat["mean"] >= 0.03 and h5_stat["ci95_t"][0] > 0)
    fp_parity = bool(summary["A_DISCOVER"]["fp"] <= min(summary["B_PAIR"]["fp"], summary["CM"]["fp"]))
    verdict = "META_DISCOVERY_BEATS_PAIR_WITH_FP_PARITY" if (H1 and H2 and H3 and H5 and fp_parity) else "META_DISCOVERY_BEATS_PAIR_NOT_SUPPORTED"

    res = {
        "schema": "cain42.rsi_ho15c.fp_parity.results.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": pre["study_id"], "prereg_sha256": pre_sha,
        "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
        "seeds": seeds, "arms": summary,
        "H1_ratio_A_over_Bpair": round(h1_stat, 4),
        "H2_A_minus_C": h2_stat, "H4_A_minus_CM": h4_stat,
        "flags": {"H1": H1, "H2": H2, "H3": H3, "H4": H4, "H5": H5, "FP_PARITY": fp_parity},
        "H5_A_minus_B_PAIR": h5_stat, "fp_parity": fp_parity,
        "verdict": verdict, "raw_rows": rows, "errors": len(errs),
    }
    (OUT / "RSI_HO15C_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-15 ===")
    for a, s in summary.items():
        print(f"  {a:12s} held={s['held_solve']:.4f} ops={s['held_ops']:7.0f} meta={s['meta_ops']:7.0f} "
              f"lev={s['n_levers_mean']:.1f} beam={s['has_beam_rate']:.2f} two={s['has_two_stage_rate']:.2f}")
    print("  H1 ratio", round(h1_stat, 3), "H2", h2_stat["mean"], h2_stat["ci95_t"],
          "H4", h4_stat and (h4_stat["mean"], h4_stat["ci95_t"]))
    print("  flags", H1, H2, H3, H4, "->", verdict)


if __name__ == "__main__":
    main()

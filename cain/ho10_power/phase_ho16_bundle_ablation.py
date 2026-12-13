"""RSI-HO-16: is HO-15's "discovery" real search, or selection from a hand-authored menu?

HO-15 found that the cold-start meta-loop adopts {beam, two_stage} and reaches
0.875 on held-out composition tasks, with a causal ablation to 0.000.  But
`AGNOSTIC_SYNERGY_BUNDLES` is *hand-authored* and contains exactly the pair
["el_stage1_beam_abstraction", "el_two_stage_compositional_synth"] as one
proposal.  A hostile reading is therefore available:

    the loop did not discover the representation; it selected a pre-packaged
    two-lever bundle that a human had already written down.

This study removes the bundle and asks whether the loop can still assemble the
mechanism from its primitive single-lever and pair proposals.

Arms
----
  A_CONTROL     bundles enabled (replicates HO-15)
  D_NO_BUNDLES  AGNOSTIC_SYNERGY_BUNDLES cleared in-process; only the generic
                arity-2/3 and singleton proposals remain
  C_ABLATED     two-stage lever removed from the catalogue (negative control)

Preregistered
-------------
  R1 ROBUST   : held(D) >= 0.70 * held(A)
  R2 CAUSAL   : held(D) - held(C) >= +0.15
  DISCOVERY_ROBUST_TO_BUNDLE_ABLATION iff R1 and R2.
  Else DISCOVERY_DEPENDS_ON_HAND_BUNDLE — which downgrades HO-15 to
  "menu selection", a materially weaker claim.

Fresh seeds and the same held-out composition pairs (never used for adaptation).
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
from cain.meta_evo_v4.empty_lib_engine_v4 import EL_LEVER_CATALOG, M0_EL_WEAK  # noqa: E402
import cain.meta_evo_v5.lodo_meta_evolver_v5 as L  # noqa: E402
from cain.meta_evo_v5.lodo_meta_evolver_v5 import (  # noqa: E402
    V5_BASE_ARCHITECTURES, eval_mech_v5_crn, run_v5_meta_step,
)
from cain.meta_evo_v9.compositional_family import build_heldout_tasks, build_tasks  # noqa: E402

OUT = REPO / "CAIN42_RSI_HO16_BUNDLE_ABLATION_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
L_BEAM = "el_stage1_beam_abstraction"
L_TWO = "el_two_stage_compositional_synth"
GENS = 3
N_PROBES = 12
TASK_BUDGET = 850
META_BUDGET = 5200
N_SEEDS = 24
ARMS = ["A_CONTROL", "D_NO_BUNDLES", "C_ABLATED"]


def _run(arm, seed):
    if arm == "D_NO_BUNDLES":
        L.AGNOSTIC_SYNERGY_BUNDLES[:] = []
    if arm == "C_ABLATED":
        EL_LEVER_CATALOG.pop(L_TWO, None)
        L.AGNOSTIC_SYNERGY_BUNDLES[:] = [b for b in L.AGNOSTIC_SYNERGY_BUNDLES if L_TWO not in b]

    ev = IndependentBlindedEvaluatorV4()
    bid = ev.blind_arm_id(f"HO16_{arm}")
    gate = GovernanceGate()
    cur = dict(M0_EL_WEAK)
    bstate: dict[str, list[float]] = {}
    dev = build_tasks(seed)[:N_PROBES]
    held = build_heldout_tasks(seed)
    meta_ops = fps = 0
    for g in range(1, GENS + 1):
        rec = run_v5_meta_step(
            V5_BASE_ARCHITECTURES["L4_M1_EIG_STRATIFIED_SYNERGY"], cur, dev,
            TASK_BUDGET, META_BUDGET, seed, g,
            random.Random(f"ho16|{arm}|{seed}|g{g}"),
            gate=gate, evaluator=ev, blind_id=bid, bayes_state=bstate)
        meta_ops += rec["meta_ops"]
        fps += rec["false_positives"]
        if rec["adopted"] is not None:
            cur = rec["adopted"]
    er = eval_mech_v5_crn(cur, held, TASK_BUDGET, seed + 424242, f"ho16_{arm}_held", ev, bid)
    return {"arm": arm, "seed": seed, "held_solve": round(er["solve_rate"], 6),
            "held_ops": er["total_ops"], "meta_ops": meta_ops,
            "fp": er["false_positives"] + fps,
            "levers": sorted(k for k, v in cur.items() if v),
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
        s = int.from_bytes(hashlib.sha256(b + b"|ho16|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 10000000
        if s not in seeds:
            seeds.append(s)
        i += 1
    pre = {
        "schema": "cain42.rsi_ho16.bundle_ablation.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-16-BUNDLE-ABLATION",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does HO-15's representation discovery survive removal of the hand-authored lever bundle?",
        "seeds": seeds, "arms": ARMS, "generations": GENS,
        "ablation": "D clears AGNOSTIC_SYNERGY_BUNDLES in-process; C removes the two-stage lever from EL_LEVER_CATALOG and from bundles",
        "hypotheses": {"R1": "held(D) >= 0.70 * held(A)", "R2": "held(D) - held(C) >= +0.15"},
        "decision": "DISCOVERY_ROBUST_TO_BUNDLE_ABLATION iff R1 and R2; else DISCOVERY_DEPENDS_ON_HAND_BUNDLE.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho16_bundle_ablation.py",
            "cain/meta_evo_v9/compositional_family.py",
            "cain/meta_evo_v4/empty_lib_engine_v4.py",
            "cain/meta_evo_v5/lodo_meta_evolver_v5.py")},
    }
    pre_p = OUT / "RSI_HO16_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    rows = []
    for a in ARMS:  # one pool per arm: in-process catalogue mutation must not leak
        with mp.get_context("fork").Pool(6, maxtasksperchild=6) as pool:
            rows.extend(pool.map(_job, [(a, sd) for sd in seeds], chunksize=1))
    wall = round(time.perf_counter() - t0, 2)
    errs = [r for r in rows if "error" in r]
    by = {}
    for r in rows:
        if "error" not in r:
            by.setdefault(r["arm"], {})[r["seed"]] = r
    summary = {}
    for a in ARMS:
        sv = [by[a][s]["held_solve"] for s in seeds]
        summary[a] = {"held_solve": round(st.fmean(sv), 6),
                      "sd": round(st.stdev(sv), 6),
                      "meta_ops": round(st.fmean([by[a][s]["meta_ops"] for s in seeds]), 1),
                      "held_ops": round(st.fmean([by[a][s]["held_ops"] for s in seeds]), 1),
                      "fp": sum(by[a][s]["fp"] for s in seeds),
                      "has_beam_rate": round(st.fmean([1.0 if by[a][s]["has_beam"] else 0.0 for s in seeds]), 4),
                      "has_two_stage_rate": round(st.fmean([1.0 if by[a][s]["has_two_stage"] else 0.0 for s in seeds]), 4),
                      "lever_counts": {k: sum(1 for s in seeds if k in by[a][s]["levers"])
                                       for k in sorted({lv for s in seeds for lv in by[a][s]["levers"]})}}
    val = lambda a: [by[a][s]["held_solve"] for s in seeds]
    ratio = summary["D_NO_BUNDLES"]["held_solve"] / max(1e-9, summary["A_CONTROL"]["held_solve"])
    r2 = paired_stats(val("D_NO_BUNDLES"), val("C_ABLATED"))
    R1 = bool(ratio >= 0.70)
    R2 = bool(r2["mean"] >= 0.15 and r2["ci95_t"][0] > 0)
    verdict = "DISCOVERY_ROBUST_TO_BUNDLE_ABLATION" if (R1 and R2) else "DISCOVERY_DEPENDS_ON_HAND_BUNDLE"

    res = {"schema": "cain42.rsi_ho16.bundle_ablation.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "seeds": seeds, "arms": summary,
           "R1_ratio_D_over_A": round(ratio, 4), "R2_D_minus_C": r2,
           "flags": {"R1": R1, "R2": R2}, "verdict": verdict,
           "raw_rows": rows, "errors": len(errs)}
    (OUT / "RSI_HO16_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-16 ===")
    for a, s in summary.items():
        print(f"  {a:12s} held={s['held_solve']:.4f} meta={s['meta_ops']:7.0f} "
              f"beam={s['has_beam_rate']:.2f} two={s['has_two_stage_rate']:.2f}")
        print(f"     levers: {s['lever_counts']}")
    print("  R1 ratio", round(ratio, 3), "R2", r2["mean"], r2["ci95_t"], "->", verdict)


if __name__ == "__main__":
    main()

"""RSI-HO-17: can generic combinatorial search replace the hand-authored bundle?

HO-16 showed discovery collapses when the hand-authored bundle list is removed
(0.806 -> 0.337).  The reason is visible in the single-lever evidence:
``beam`` alone solves 0.00 and ``two_stage`` alone 0.24, while the *pair* solves
0.6+.  A greedy marginal-gain policy therefore cannot see the pair.

This study asks whether the hand prior can be replaced by a generic, prior-free
search over the same primitive space:

  L_PAIRSEARCH   screen all C(13,2) lever pairs on a small dev probe set,
                 propose the top pairs as bundles, then run the cold-start loop.
  L_RANDOMPAIR   propose random pairs (same count) as a control.
  A_HAND         the original hand-authored bundle list.
  D_NONE         no bundles.

Preregistered
-------------
  P1 RECOVERY   : held(L_PAIRSEARCH) >= 0.70 * held(A_HAND)
  P2 INFORMATIVE: held(L_PAIRSEARCH) - held(L_RANDOMPAIR) >= +0.15
  LEARNED_BUNDLES_REPLACE_PRIOR iff P1 and P2.

If both hold, the hand-authored component can be removed without capability
loss — a real architectural simplification.  If P1 fails, the human prior is
essential and the next work is to let the system *invent* levers.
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

OUT = REPO / "CAIN42_RSI_HO17_LEARNED_BUNDLES_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
L_BEAM = "el_stage1_beam_abstraction"
L_TWO = "el_two_stage_compositional_synth"
LEVERS = list(EL_LEVER_CATALOG)
PAIRS = list(itertools.combinations(LEVERS, 2))
GENS = 3
N_SCREEN_PROBES = 12
SCREEN_BUDGET = 850
TASK_BUDGET = 850
META_BUDGET = 5200
N_SEEDS = 16
N_BUNDLES = 3
ARMS = ["A_HAND", "L_PAIRSEARCH", "L_RANDOMPAIR", "D_NONE"]


def _score(mech, probes, seed, ev, bid, tag):
    er = eval_mech_v5_crn(mech, probes, SCREEN_BUDGET, seed, tag, ev, bid)
    return er["solve_rate"]


def _screen(seed, ev, bid):
    probes = build_tasks(seed)[:N_SCREEN_PROBES]
    base = _score(dict(M0_EL_WEAK), probes, seed + 1, ev, bid, "ho17_base")
    scored = []
    for l1, l2 in PAIRS:
        m = dict(M0_EL_WEAK)
        m[l1] = True
        m[l2] = True
        scored.append((_score(m, probes, seed + 2, ev, bid, f"ho17|{l1}|{l2}"), l1, l2))
    scored.sort(key=lambda t: (-t[0], t[1], t[2]))
    rng = random.Random(f"ho17|rand|{seed}")
    rand = rng.sample(PAIRS, N_BUNDLES)
    return {"base": base, "top": scored[:N_BUNDLES], "random": rand,
            "all_pairs_scored": len(scored)}


def _run(arm, seed):
    ev = IndependentBlindedEvaluatorV4()
    bid = ev.blind_arm_id(f"HO17_{arm}")
    dev = build_tasks(seed)[:12]
    held = build_heldout_tasks(seed)
    screen_info = None

    if arm == "A_HAND":
        pass  # keep the module's hand-authored bundles
    elif arm == "D_NONE":
        L.AGNOSTIC_SYNERGY_BUNDLES[:] = []
    elif arm in ("L_PAIRSEARCH", "L_RANDOMPAIR"):
        screen_info = _screen(seed, ev, bid)
        if arm == "L_PAIRSEARCH":
            L.AGNOSTIC_SYNERGY_BUNDLES[:] = [[l1, l2] for _, l1, l2 in screen_info["top"]]
        else:
            L.AGNOSTIC_SYNERGY_BUNDLES[:] = [[l1, l2] for l1, l2 in screen_info["random"]]

    gate = GovernanceGate()
    cur = dict(M0_EL_WEAK)
    bstate: dict[str, list[float]] = {}
    meta_ops = fps = 0
    for g in range(1, GENS + 1):
        rec = run_v5_meta_step(
            V5_BASE_ARCHITECTURES["L4_M1_EIG_STRATIFIED_SYNERGY"], cur, dev,
            TASK_BUDGET, META_BUDGET, seed, g,
            random.Random(f"ho17|{arm}|{seed}|g{g}"),
            gate=gate, evaluator=ev, blind_id=bid, bayes_state=bstate)
        meta_ops += rec["meta_ops"]
        fps += rec["false_positives"]
        if rec["adopted"] is not None:
            cur = rec["adopted"]
    er = eval_mech_v5_crn(cur, held, TASK_BUDGET, seed + 424242, f"ho17_{arm}_held", ev, bid)
    return {"arm": arm, "seed": seed, "held_solve": round(er["solve_rate"], 6),
            "held_ops": er["total_ops"], "meta_ops": meta_ops,
            "fp": er["false_positives"] + fps,
            "levers": sorted(k for k, v in cur.items() if v),
            "has_beam": bool(cur.get(L_BEAM, False)),
            "has_two_stage": bool(cur.get(L_TWO, False)),
            "screen": screen_info}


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
        s = int.from_bytes(hashlib.sha256(b + b"|ho17|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 11000000
        if s not in seeds:
            seeds.append(s)
        i += 1
    pre = {
        "schema": "cain42.rsi_ho17.learned_bundles.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-17-LEARNED-BUNDLES",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Can a prior-free combinatorial pair search replace the hand-authored lever bundle?",
        "seeds": seeds, "arms": ARMS,
        "screening": {"n_probes": N_SCREEN_PROBES, "budget_ops": SCREEN_BUDGET,
                      "pairs_screened": len(PAIRS), "bundles_proposed": N_BUNDLES},
        "hypotheses": {"P1": "held(L_PAIRSEARCH) >= 0.70*held(A_HAND)",
                       "P2": "held(L_PAIRSEARCH)-held(L_RANDOMPAIR) >= +0.15"},
        "decision": "LEARNED_BUNDLES_REPLACE_PRIOR iff P1 and P2.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho17_learned_bundles.py",
            "cain/meta_evo_v9/compositional_family.py",
            "cain/meta_evo_v4/empty_lib_engine_v4.py",
            "cain/meta_evo_v5/lodo_meta_evolver_v5.py")},
    }
    pre_p = OUT / "RSI_HO17_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, "pairs", len(PAIRS), flush=True)

    t0 = time.perf_counter()
    rows = []
    for a in ARMS:  # one pool per arm: in-process bundle mutation must not leak
        with mp.get_context("fork").Pool(6, maxtasksperchild=4) as pool:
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
                      "has_two_stage_rate": round(st.fmean([1.0 if by[a][s]["has_two_stage"] else 0.0 for s in seeds]), 4)}
    # what did the screen rank first?
    found_pair_rate = None
    if "L_PAIRSEARCH" in by:
        def top_pair(r):
            return tuple(sorted((r["screen"]["top"][0][1], r["screen"]["top"][0][2])))
        target = tuple(sorted((L_BEAM, L_TWO)))
        found_pair_rate = round(st.fmean([1.0 if top_pair(by["L_PAIRSEARCH"][s]) == target else 0.0 for s in seeds]), 4)

    val = lambda a: [by[a][s]["held_solve"] for s in seeds]
    p1_ratio = summary["L_PAIRSEARCH"]["held_solve"] / max(1e-9, summary["A_HAND"]["held_solve"])
    p2 = paired_stats(val("L_PAIRSEARCH"), val("L_RANDOMPAIR"))
    P1 = bool(p1_ratio >= 0.70)
    P2 = bool(p2["mean"] >= 0.15 and p2["ci95_t"][0] > 0)
    verdict = "LEARNED_BUNDLES_REPLACE_PRIOR" if (P1 and P2) else "LEARNED_BUNDLES_INSUFFICIENT"

    res = {"schema": "cain42.rsi_ho17.learned_bundles.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "seeds": seeds, "arms": summary,
           "screen_top_pair_is_beam_plus_twostage_rate": found_pair_rate,
           "P1_ratio_pair_over_hand": round(p1_ratio, 4),
           "P2_pair_minus_random": p2,
           "flags": {"P1": P1, "P2": P2}, "verdict": verdict,
           "raw_rows": rows, "errors": len(errs)}
    (OUT / "RSI_HO17_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-17 ===")
    for a, s in summary.items():
        print(f"  {a:14s} held={s['held_solve']:.4f} meta={s['meta_ops']:7.0f} "
              f"beam={s['has_beam_rate']:.2f} two={s['has_two_stage_rate']:.2f}")
    print("  screen top pair == beam+two:", found_pair_rate)
    print("  P1 ratio", round(p1_ratio, 3), "P2", p2["mean"], p2["ci95_t"], "->", verdict)


if __name__ == "__main__":
    main()

"""RSI-HO-18: the cost-accuracy frontier of the synergy screen.

HO-17 showed a 45-pair screen replaces the hand-authored bundle at 0.973
capability, but at 21,493 measured ops/seed.  A first attempt at a cheap
successive-halving screen (2 probes, 300 ops) failed to identify the pair on all
smoke seeds, so the question is not "cheap or not" but **where the accuracy
frontier lies**.

Design: exhaustive pair screening at four resolutions, then the unchanged
cold-start loop using each resolution's best pair.

  S1   2 probes, 300 ops
  S2   4 probes, 850 ops
  S3   6 probes, 850 ops
  S4  12 probes, 850 ops   (HO-17 reference)

Arms: A_HAND (no screen), S1..S4, D_NONE.

Preregistered
-------------
  C1 ACCURACY : at least one config with top-pair accuracy >= 14/16
  C2 COST     : that config's screen ops <= 0.50 * S4 screen ops
  C3 CAPABILITY: that config's held-out solve >= 0.70 * held(A_HAND)
  CHEAP_SCREEN_SUPPORTED iff some single config satisfies all three.

The full frontier (accuracy and ops for every config) is reported regardless.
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

from cain.meta_evo_v3.meta_discovery_v3 import GovernanceGate  # noqa: E402
from cain.meta_evo_v3.phase4_rsi_so2 import get_drand_beacon, tsr_stamp  # noqa: E402
from cain.meta_evo_v4.blinded_evaluator_v4 import IndependentBlindedEvaluatorV4  # noqa: E402
from cain.meta_evo_v4.empty_lib_engine_v4 import EL_LEVER_CATALOG, M0_EL_WEAK  # noqa: E402
import cain.meta_evo_v5.lodo_meta_evolver_v5 as L  # noqa: E402
from cain.meta_evo_v5.lodo_meta_evolver_v5 import (  # noqa: E402
    V5_BASE_ARCHITECTURES, eval_mech_v5_crn, run_v5_meta_step,
)
from cain.meta_evo_v9.compositional_family import build_heldout_tasks, build_tasks  # noqa: E402

OUT = REPO / "CAIN42_RSI_HO18_SCREEN_FRONTIER_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
L_BEAM = "el_stage1_beam_abstraction"
L_TWO = "el_two_stage_compositional_synth"
LEVERS = list(EL_LEVER_CATALOG)
PAIRS = list(itertools.combinations(LEVERS, 2))
GENS = 3
TASK_BUDGET = 850
META_BUDGET = 5200
N_SEEDS = 16
N_BUNDLES = 3
CONFIGS = {"S1": (2, 300), "S2": (4, 850), "S3": (6, 850), "S4": (12, 850)}
ARMS = ["A_HAND"] + list(CONFIGS) + ["D_NONE"]


def screen(seed, n_probes, budget, ev, bid):
    probes = build_tasks(seed)[:n_probes]
    ops = 0
    scored = []
    er = eval_mech_v5_crn(dict(M0_EL_WEAK), probes, budget, seed + 1, "ho18_base", ev, bid)
    ops += er["total_ops"]
    for l1, l2 in PAIRS:
        m = dict(M0_EL_WEAK)
        m[l1] = True
        m[l2] = True
        er = eval_mech_v5_crn(m, probes, budget, seed + 2, f"ho18|{l1}|{l2}", ev, bid)
        ops += er["total_ops"]
        scored.append((er["solve_rate"], l1, l2))
    scored.sort(key=lambda t: (-t[0], t[1], t[2]))
    return {"top": scored[:N_BUNDLES], "ops": ops,
            "probe_evals": (1 + len(PAIRS)) * n_probes}


def _run(arm, seed):
    ev = IndependentBlindedEvaluatorV4()
    bid = ev.blind_arm_id(f"HO18_{arm}")
    dev = build_tasks(seed)[:12]
    held = build_heldout_tasks(seed)
    scr = None
    if arm == "D_NONE":
        L.AGNOSTIC_SYNERGY_BUNDLES[:] = []
    elif arm in CONFIGS:
        n_probes, budget = CONFIGS[arm]
        scr = screen(seed, n_probes, budget, ev, bid)
        L.AGNOSTIC_SYNERGY_BUNDLES[:] = [[l1, l2] for _, l1, l2 in scr["top"]]

    gate = GovernanceGate()
    cur = dict(M0_EL_WEAK)
    bstate: dict[str, list[float]] = {}
    meta_ops = fps = 0
    for g in range(1, GENS + 1):
        rec = run_v5_meta_step(
            V5_BASE_ARCHITECTURES["L4_M1_EIG_STRATIFIED_SYNERGY"], cur, dev,
            TASK_BUDGET, META_BUDGET, seed, g,
            random.Random(f"ho18|{arm}|{seed}|g{g}"),
            gate=gate, evaluator=ev, blind_id=bid, bayes_state=bstate)
        meta_ops += rec["meta_ops"]
        fps += rec["false_positives"]
        if rec["adopted"] is not None:
            cur = rec["adopted"]
    er = eval_mech_v5_crn(cur, held, TASK_BUDGET, seed + 424242, f"ho18_{arm}_held", ev, bid)
    return {"arm": arm, "seed": seed, "held_solve": round(er["solve_rate"], 6),
            "held_ops": er["total_ops"], "meta_ops": meta_ops,
            "screen_ops": scr["ops"] if scr else 0,
            "screen_probe_evals": scr["probe_evals"] if scr else 0,
            "screen_top_pair": ([scr["top"][0][1], scr["top"][0][2]] if scr else None),
            "screen_top_score": (round(scr["top"][0][0], 6) if scr else None),
            "fp": er["false_positives"] + fps,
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
        s = int.from_bytes(hashlib.sha256(b + b"|ho18f|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 13000000
        if s not in seeds:
            seeds.append(s)
        i += 1
    pre = {
        "schema": "cain42.rsi_ho18.screen_frontier.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-18-SCREEN-FRONTIER",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Where is the accuracy/cost frontier of the lever-pair synergy screen?",
        "seeds": seeds, "arms": ARMS, "configs": {k: {"probes": v[0], "budget": v[1]} for k, v in CONFIGS.items()},
        "hypotheses": {
            "C1": "some config has top-pair accuracy >= 14/16",
            "C2": "that same config costs <= 0.50x S4 screen ops",
            "C3": "that same config yields held-out >= 0.70x A_HAND",
        },
        "decision": "CHEAP_SCREEN_SUPPORTED iff one single config satisfies C1 and C2 and C3.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho18_screen_frontier.py",
            "cain/meta_evo_v9/compositional_family.py",
            "cain/meta_evo_v4/empty_lib_engine_v4.py",
            "cain/meta_evo_v5/lodo_meta_evolver_v5.py")},
    }
    pre_p = OUT / "RSI_HO18_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    rows = []
    for a in ARMS:
        with mp.get_context("fork").Pool(6, maxtasksperchild=4) as pool:
            rows.extend(pool.map(_job, [(a, sd) for sd in seeds], chunksize=1))
    wall = round(time.perf_counter() - t0, 2)
    errs = [r for r in rows if "error" in r]
    by = {}
    for r in rows:
        if "error" not in r:
            by.setdefault(r["arm"], {})[r["seed"]] = r
    summary = {}
    target = tuple(sorted((L_BEAM, L_TWO)))
    for a in ARMS:
        sv = [by[a][s]["held_solve"] for s in seeds]
        acc = st.fmean([1.0 if (by[a][s]["screen_top_pair"] and
                                tuple(sorted(by[a][s]["screen_top_pair"])) == target) else 0.0
                        for s in seeds]) if a in CONFIGS else None
        summary[a] = {"held_solve": round(st.fmean(sv), 6),
                      "sd": round(st.stdev(sv), 6),
                      "meta_ops": round(st.fmean([by[a][s]["meta_ops"] for s in seeds]), 1),
                      "screen_ops": round(st.fmean([by[a][s]["screen_ops"] for s in seeds]), 1),
                      "screen_probe_evals": round(st.fmean([by[a][s]["screen_probe_evals"] for s in seeds]), 1),
                      "pair_accuracy": (round(acc, 4) if acc is not None else None),
                      "fp": sum(by[a][s]["fp"] for s in seeds)}

    s4_ops = summary["S4"]["screen_ops"]
    frontier = []
    for c in CONFIGS:
        frontier.append({"config": c, "probes": CONFIGS[c][0], "budget": CONFIGS[c][1],
                         "pair_accuracy": summary[c]["pair_accuracy"],
                         "screen_ops": summary[c]["screen_ops"],
                         "cost_ratio_vs_S4": round(summary[c]["screen_ops"] / max(1e-9, s4_ops), 4),
                         "held_solve": summary[c]["held_solve"],
                         "capability_ratio_vs_hand": round(summary[c]["held_solve"] / max(1e-9, summary["A_HAND"]["held_solve"]), 4)})
    ok = [f for f in frontier if f["pair_accuracy"] >= 14 / 16 - 1e-9
          and f["cost_ratio_vs_S4"] <= 0.50
          and f["capability_ratio_vs_hand"] >= 0.70]
    best = None
    if ok:
        best = min(ok, key=lambda f: f["screen_ops"])
    verdict = "CHEAP_SCREEN_SUPPORTED" if best else "CHEAP_SCREEN_NOT_SUPPORTED"

    res = {"schema": "cain42.rsi_ho18.screen_frontier.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "seeds": seeds, "arms": summary, "frontier": frontier,
           "cheapest_accepting_config": best, "verdict": verdict,
           "raw_rows": rows, "errors": len(errs)}
    (OUT / "RSI_HO18_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-18 frontier ===")
    for f in frontier:
        print(f"  {f['config']} probes={f['probes']:2d} budget={f['budget']:3d} "
              f"acc={f['pair_accuracy']:.3f} ops={f['screen_ops']:7.0f} "
              f"cost/S4={f['cost_ratio_vs_S4']:.3f} held={f['held_solve']:.4f} "
              f"cap/hand={f['capability_ratio_vs_hand']:.3f}")
    print("  A_HAND held", summary["A_HAND"]["held_solve"], "D_NONE held", summary["D_NONE"]["held_solve"])
    print("  ->", verdict, best)


if __name__ == "__main__":
    main()

"""SUPERSEDED FIRST ATTEMPT (preserved negative).

This was the initial HO-18 design: successive halving over 45 lever pairs at
2 probes / 300 ops per stage.  Smoke testing on three seeds showed the top pair
was wrong in 3/3 cases, because 2 probes give solve rates in {0, 0.5, 1} and the
tie-break is alphabetical.  The design was replaced by the exhaustive
cost/accuracy frontier in `phase_ho18_screen_frontier.py`, which located the
knee at 6 probes (accuracy 14/16, cost 0.488x).

Kept for the record: it documents that the cheapest screening point is not just
noisy but actively harmful (HO-18 S1 held-out 0.266 < D_NONE 0.365).
"""
"""RSI-HO-18: a cheaper synergistic pair screen (sequential halving).

HO-17 replaced the hand-authored lever bundle with an exhaustive 45-pair screen
and preserved 97.3% of capability — but the screen cost 21,493 measured ops per
seed (~2.1x the hand arm).  The pair effect is enormous (0.833 dev solve vs
0.333 runner-up), so exhaustive screening should be unnecessary.

This study replaces the exhaustive screen with successive halving over pairs
(eta=3, 2 fresh dev probes per stage, 300-op screening budget) and asks whether
the same pair is identified at a fraction of the cost.

Arms (fresh seeds, same held-out family)
----------------------------------------
  A_HAND       hand-authored bundle list, no screen
  EXHAUSTIVE   45 pairs x 12 probes x 850 ops (HO-17 protocol)
  SH_PAIRS     successive halving: 45 -> 15 -> 5 -> 3, 2 probes/stage, 300 ops
  D_NONE       no bundles

Preregistered
-------------
  C1 ACCURACY  : SH top pair == {beam, two_stage} in >= 14/16 seeds
  C2 CAPABILITY: held(SH) >= 0.70 * held(A_HAND)
  C3 COST      : total SH screen ops <= 0.50 * exhaustive screen ops
  CHEAP_SCREEN_SUPPORTED iff C1 and C2 and C3.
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

OUT = REPO / "CAIN42_RSI_HO18_CHEAP_SCREEN_2026-12-12"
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
ARMS = ["A_HAND", "EXHAUSTIVE", "SH_PAIRS", "D_NONE"]
EX_PROBES, EX_BUDGET = 12, 850
SH_STAGE_PROBES, SH_BUDGET, SH_ETA = 2, 300, 3


def _eval_ops(mech, probes, seed, ev, bid, tag, budget):
    er = eval_mech_v5_crn(mech, probes, budget, seed, tag, ev, bid)
    return er["solve_rate"], er["total_ops"]


def screen_exhaustive(seed, ev, bid):
    probes = build_tasks(seed)[:EX_PROBES]
    ops = 0
    scored = []
    s, o = _eval_ops(dict(M0_EL_WEAK), probes, seed + 1, ev, bid, "ho18_base", EX_BUDGET)
    ops += o
    for l1, l2 in PAIRS:
        m = dict(M0_EL_WEAK)
        m[l1] = True
        m[l2] = True
        s, o = _eval_ops(m, probes, seed + 2, ev, bid, f"ho18x|{l1}|{l2}", EX_BUDGET)
        ops += o
        scored.append((s, l1, l2))
    scored.sort(key=lambda t: (-t[0], t[1], t[2]))
    return {"top": scored[:N_BUNDLES], "ops": ops, "probe_evals": (1 + len(PAIRS)) * EX_PROBES}


def screen_sh(seed, ev, bid):
    probes = build_tasks(seed)  # 24 dev tasks available
    alive = list(PAIRS)
    ptr = 0
    ops = 0
    evals = 0
    stage = 0
    while len(alive) > N_BUNDLES:
        stage += 1
        batch = probes[ptr:ptr + SH_STAGE_PROBES]
        ptr += SH_STAGE_PROBES
        scored = []
        for l1, l2 in alive:
            m = dict(M0_EL_WEAK)
            m[l1] = True
            m[l2] = True
            s, o = _eval_ops(m, batch, seed + 100 * stage, ev, bid,
                             f"ho18sh|{stage}|{l1}|{l2}", SH_BUDGET)
            ops += o
            evals += len(batch)
            scored.append((s, l1, l2))
        scored.sort(key=lambda t: (-t[0], t[1], t[2]))
        keep = max(N_BUNDLES, len(alive) // SH_ETA)
        alive = [(l1, l2) for _, l1, l2 in scored[:keep]]
    # final ranking of the surviving set on one more batch
    batch = probes[ptr:ptr + SH_STAGE_PROBES]
    final = []
    for l1, l2 in alive:
        m = dict(M0_EL_WEAK)
        m[l1] = True
        m[l2] = True
        s, o = _eval_ops(m, batch, seed + 9999, ev, bid, f"ho18shf|{l1}|{l2}", SH_BUDGET)
        ops += o
        evals += len(batch)
        final.append((s, l1, l2))
    final.sort(key=lambda t: (-t[0], t[1], t[2]))
    return {"top": final[:N_BUNDLES], "ops": ops, "probe_evals": evals}


def _run(arm, seed):
    ev = IndependentBlindedEvaluatorV4()
    bid = ev.blind_arm_id(f"HO18_{arm}")
    dev = build_tasks(seed)[:12]
    held = build_heldout_tasks(seed)
    screen = None

    if arm == "D_NONE":
        L.AGNOSTIC_SYNERGY_BUNDLES[:] = []
    elif arm == "EXHAUSTIVE":
        screen = screen_exhaustive(seed, ev, bid)
        L.AGNOSTIC_SYNERGY_BUNDLES[:] = [[l1, l2] for _, l1, l2 in screen["top"]]
    elif arm == "SH_PAIRS":
        screen = screen_sh(seed, ev, bid)
        L.AGNOSTIC_SYNERGY_BUNDLES[:] = [[l1, l2] for _, l1, l2 in screen["top"]]
    # A_HAND keeps the module's hand-authored list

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
    top = None
    if screen:
        top = [screen["top"][0][1], screen["top"][0][2]]
    return {"arm": arm, "seed": seed, "held_solve": round(er["solve_rate"], 6),
            "held_ops": er["total_ops"], "meta_ops": meta_ops,
            "screen_ops": screen["ops"] if screen else 0,
            "screen_probe_evals": screen["probe_evals"] if screen else 0,
            "screen_top_pair": top,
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
        s = int.from_bytes(hashlib.sha256(b + b"|ho18|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 12000000
        if s not in seeds:
            seeds.append(s)
        i += 1
    pre = {
        "schema": "cain42.rsi_ho18.cheap_screen.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-18-CHEAP-SYNERGY-SCREEN",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Can successive halving identify the synergistic lever pair at <=50% of the exhaustive screen cost?",
        "seeds": seeds, "arms": ARMS,
        "exhaustive": {"probes": EX_PROBES, "budget": EX_BUDGET, "pairs": len(PAIRS)},
        "sh": {"eta": SH_ETA, "stage_probes": SH_STAGE_PROBES, "budget": SH_BUDGET},
        "hypotheses": {"C1": "SH top pair == {beam,two_stage} in >= 14/16 seeds",
                       "C2": "held(SH) >= 0.70*held(A_HAND)",
                       "C3": "SH screen ops <= 0.50*EXHAUSTIVE screen ops"},
        "decision": "CHEAP_SCREEN_SUPPORTED iff C1 and C2 and C3.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho18_cheap_screen.py",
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
    for a in ARMS:
        sv = [by[a][s]["held_solve"] for s in seeds]
        summary[a] = {"held_solve": round(st.fmean(sv), 6),
                      "sd": round(st.stdev(sv), 6),
                      "meta_ops": round(st.fmean([by[a][s]["meta_ops"] for s in seeds]), 1),
                      "screen_ops": round(st.fmean([by[a][s]["screen_ops"] for s in seeds]), 1),
                      "screen_probe_evals": round(st.fmean([by[a][s]["screen_probe_evals"] for s in seeds]), 1),
                      "fp": sum(by[a][s]["fp"] for s in seeds),
                      "has_two_stage_rate": round(st.fmean([1.0 if by[a][s]["has_two_stage"] else 0.0 for s in seeds]), 4)}

    target = tuple(sorted((L_BEAM, L_TWO)))
    def acc(arm):
        vals = []
        for s in seeds:
            tp = by[arm][s]["screen_top_pair"]
            vals.append(1.0 if tp and tuple(sorted(tp)) == target else 0.0)
        return round(st.fmean(vals), 4)
    acc_sh = acc("SH_PAIRS")
    acc_ex = acc("EXHAUSTIVE")
    ratio_cap = summary["SH_PAIRS"]["held_solve"] / max(1e-9, summary["A_HAND"]["held_solve"])
    cost_ratio = summary["SH_PAIRS"]["screen_ops"] / max(1e-9, summary["EXHAUSTIVE"]["screen_ops"])
    C1 = bool(acc_sh * N_SEEDS >= 14 - 1e-9)
    C2 = bool(ratio_cap >= 0.70)
    C3 = bool(cost_ratio <= 0.50)
    verdict = "CHEAP_SCREEN_SUPPORTED" if (C1 and C2 and C3) else "CHEAP_SCREEN_NOT_SUPPORTED"

    res = {"schema": "cain42.rsi_ho18.cheap_screen.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "seeds": seeds, "arms": summary,
           "pair_accuracy_sh": acc_sh, "pair_accuracy_exhaustive": acc_ex,
           "capability_ratio_sh_over_hand": round(ratio_cap, 4),
           "screen_cost_ratio_sh_over_exhaustive": round(cost_ratio, 4),
           "flags": {"C1": C1, "C2": C2, "C3": C3}, "verdict": verdict,
           "raw_rows": rows, "errors": len(errs)}
    (OUT / "RSI_HO18_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-18 ===")
    for a, s in summary.items():
        print(f"  {a:11s} held={s['held_solve']:.4f} meta={s['meta_ops']:7.0f} "
              f"screen={s['screen_ops']:7.0f} probes={s['screen_probe_evals']:5.0f} two={s['has_two_stage_rate']:.2f}")
    print("  pair acc SH", acc_sh, "EX", acc_ex, "cost ratio", round(cost_ratio, 3),
          "cap ratio", round(ratio_cap, 3))
    print("  flags", C1, C2, C3, "->", verdict)


if __name__ == "__main__":
    main()

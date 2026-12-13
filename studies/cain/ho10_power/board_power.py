"""Board-power instrument for successor selection (RSI-HO-10).

The V5/HO5-HO8 lineage repeatedly failed to build a cheap *blind* selector that
recovers the best architecture out of sample.  Two causal explanations had never
been separated:

  H_MEAS   the selection target itself is unreliable -- architecture rankings on
           a finite task-draw sample are noise-dominated, so "exact Top-1" is a
           random variable and no selector can be validated against it.
  H_MODEL  the target is reliable; the structural proxy simply does not capture
           the causal determinants of capability.
  H_FAMILY the board family (graded composition) is reliable internally but is
           a poor proxy for the deployment family (5 untouched domains).

This module measures the instrument rather than the selector.  A "board run" for
one architecture on one task draw is exactly the HO8 `oracle_one` computation:
3 generations of V5 meta-discovery on a graded task draw, then one CRN evaluation
on a fresh graded draw.  `board_run` mirrors `oracle_one` bit-for-bit on the
deterministic fields and additionally reports measured (not nominal) ops.

All numbers reported by this module are measured: `meta_ops` and `eval_ops` come
from the engine's own operation counters, and `board_ops = meta_ops + eval_ops`.
"""
from __future__ import annotations

import copy
import math
import random
import statistics as st
from typing import Any

from cain.meta_evo_v3.meta_discovery_v3 import GovernanceGate
from cain.meta_evo_v4.blinded_evaluator_v4 import IndependentBlindedEvaluatorV4
from cain.meta_evo_v4.empty_lib_engine_v4 import M0_EL_WEAK
from cain.meta_evo_v5.lodo_meta_evolver_v5 import run_v5_meta_step
from cain.meta_evo_v5.phase_rsi_ho6_confirmatory import (
    build_cnt_validation_tasks,
    eval_mech_v5_crn,
)
from cain.meta_evo_v5.phase_rsi_ho7_cm_confirm import _run as deployment_arm_run
from cain.meta_evo_v7.hard_family import build_hard_tasks

STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
GENERATIONS = 3
TASK_BUDGET = 850
META_BUDGET = 5200


# ---------------------------------------------------------------------------
# Architecture pools
# ---------------------------------------------------------------------------

# P_A: the exact HO-8 pool (already published); reused so HO9 is directly
# comparable to the cycle that motivated it.
HO8_POOL: dict[str, dict[str, Any]] = {
    "R1_RS_C8_A2_S3": dict(level=4, screen_mode="entropy_strata", screen_k=3,
                           sequential_racing=True, max_arity=2, agnostic_synergy=True,
                           cumulative_refine=True, thompson_bandit=False,
                           plateau_early_stop=True, cand_cap=8),
    "R2_RS_C10_A2_S4": dict(level=4, screen_mode="entropy_strata", screen_k=4,
                            sequential_racing=True, max_arity=2, agnostic_synergy=True,
                            cumulative_refine=True, thompson_bandit=False,
                            plateau_early_stop=True, cand_cap=10),
    "R3_RS_C8_A3_S3": dict(level=4, screen_mode="entropy_strata", screen_k=3,
                           sequential_racing=True, max_arity=3, agnostic_synergy=True,
                           cumulative_refine=True, thompson_bandit=False,
                           plateau_early_stop=True, cand_cap=8),
    "R4_RS_C12_A3_S5": dict(level=4, screen_mode="entropy_strata", screen_k=5,
                            sequential_racing=True, max_arity=3, agnostic_synergy=True,
                            cumulative_refine=True, thompson_bandit=False,
                            plateau_early_stop=True, cand_cap=12),
    "R5_RS_C6_A1_S2": dict(level=4, screen_mode="entropy_strata", screen_k=2,
                           sequential_racing=True, max_arity=1, agnostic_synergy=True,
                           cumulative_refine=True, thompson_bandit=False,
                           plateau_early_stop=True, cand_cap=6),
    "R6_S_C14_A3_S2": dict(level=4, screen_mode="interleaved_fixed", screen_k=2,
                           sequential_racing=False, max_arity=3, agnostic_synergy=True,
                           cumulative_refine=True, thompson_bandit=False,
                           plateau_early_stop=True, cand_cap=14),
    "R7_R_C10_A2_S4": dict(level=4, screen_mode="entropy_strata", screen_k=4,
                           sequential_racing=True, max_arity=2, agnostic_synergy=False,
                           cumulative_refine=True, thompson_bandit=False,
                           plateau_early_stop=True, cand_cap=10),
    "R8_N_C8_A2_S3": dict(level=4, screen_mode="interleaved_fixed", screen_k=3,
                          sequential_racing=False, max_arity=2, agnostic_synergy=False,
                          cumulative_refine=True, thompson_bandit=False,
                          plateau_early_stop=True, cand_cap=8),
    "R9_RS_TS_C12_A3_S5": dict(level=4, screen_mode="entropy_strata", screen_k=5,
                               sequential_racing=True, max_arity=3, agnostic_synergy=True,
                               cumulative_refine=True, thompson_bandit=True,
                               plateau_early_stop=True, cand_cap=12),
    "R10_RS_C10_A2_S6": dict(level=4, screen_mode="interleaved_fixed", screen_k=6,
                             sequential_racing=True, max_arity=2, agnostic_synergy=True,
                             cumulative_refine=True, thompson_bandit=False,
                             plateau_early_stop=True, cand_cap=10),
}

# P_B: a fresh architecture distribution, never evaluated before HO-10.
FRESH_POOL: dict[str, dict[str, Any]] = {
    "F1_RS_C9_A2_S3": dict(level=4, screen_mode="entropy_strata", screen_k=3,
                           sequential_racing=True, max_arity=2, agnostic_synergy=True,
                           cumulative_refine=True, thompson_bandit=False,
                           plateau_early_stop=True, cand_cap=9),
    "F2_RS_C11_A2_S4": dict(level=4, screen_mode="entropy_strata", screen_k=4,
                            sequential_racing=True, max_arity=2, agnostic_synergy=True,
                            cumulative_refine=True, thompson_bandit=False,
                            plateau_early_stop=True, cand_cap=11),
    "F3_S_C7_A2_S2": dict(level=4, screen_mode="interleaved_fixed", screen_k=2,
                          sequential_racing=False, max_arity=2, agnostic_synergy=False,
                          cumulative_refine=True, thompson_bandit=False,
                          plateau_early_stop=True, cand_cap=7),
    "F4_RS_C12_A3_S5N": dict(level=4, screen_mode="entropy_strata", screen_k=5,
                             sequential_racing=True, max_arity=3, agnostic_synergy=False,
                             cumulative_refine=True, thompson_bandit=False,
                             plateau_early_stop=True, cand_cap=12),
    "F5_RS_C5_A1_S2": dict(level=4, screen_mode="entropy_strata", screen_k=2,
                           sequential_racing=True, max_arity=1, agnostic_synergy=True,
                           cumulative_refine=True, thompson_bandit=False,
                           plateau_early_stop=True, cand_cap=5),
    "F6_S_C10_A2_S6": dict(level=4, screen_mode="interleaved_fixed", screen_k=6,
                           sequential_racing=True, max_arity=2, agnostic_synergy=True,
                           cumulative_refine=True, thompson_bandit=False,
                           plateau_early_stop=True, cand_cap=10),
    "F7_RS_TS_C13_A3_S3": dict(level=4, screen_mode="entropy_strata", screen_k=3,
                               sequential_racing=True, max_arity=3, agnostic_synergy=True,
                               cumulative_refine=True, thompson_bandit=True,
                               plateau_early_stop=True, cand_cap=13),
    "F8_S_C9_A3_S4N": dict(level=4, screen_mode="interleaved_fixed", screen_k=4,
                           sequential_racing=False, max_arity=3, agnostic_synergy=False,
                           cumulative_refine=True, thompson_bandit=False,
                           plateau_early_stop=True, cand_cap=9),
    "F9_RS_C8_A2_S5": dict(level=4, screen_mode="entropy_strata", screen_k=5,
                           sequential_racing=True, max_arity=2, agnostic_synergy=True,
                           cumulative_refine=True, thompson_bandit=False,
                           plateau_early_stop=True, cand_cap=8),
    "F10_RS_C4_A1_S1N": dict(level=4, screen_mode="entropy_strata", screen_k=1,
                             sequential_racing=True, max_arity=1, agnostic_synergy=False,
                             cumulative_refine=True, thompson_bandit=False,
                             plateau_early_stop=True, cand_cap=4),
}

POOLS = {"P_A_HO8": HO8_POOL, "P_B_FRESH": FRESH_POOL}


def normalised_arch(name: str, kw: dict[str, Any]) -> dict[str, Any]:
    a = dict(kw)
    a["name"] = name
    a["mechanism"] = name.lower()
    return a


# ---------------------------------------------------------------------------
# One board run == one HO8 `oracle_one` computation
# ---------------------------------------------------------------------------

def graded_draw(seed: int) -> list[dict[str, Any]]:
    ts = build_cnt_validation_tasks(seed) + build_hard_tasks(seed)
    for i, t in enumerate(ts):
        if i >= 8:
            t["task_id"] = str(t["task_id"]) + "_h"
    return ts


def board_run(pool: str, name: str, draw_seed: int) -> dict[str, Any]:
    arch = normalised_arch(name, POOLS[pool][name])
    ev = IndependentBlindedEvaluatorV4()
    gate = GovernanceGate()
    bid = ev.blind_arm_id(f"GT_{name}")
    cur = copy.deepcopy(M0_EL_WEAK)
    bs: dict[str, list[float]] = {}
    meta = fp = 0
    for g in range(1, GENERATIONS + 1):
        rec = run_v5_meta_step(arch, cur, graded_draw(draw_seed + g * 1000),
                               TASK_BUDGET, META_BUDGET, draw_seed, g,
                               random.Random(f"gt|{name}|{draw_seed}|g{g}"),
                               gate=gate, evaluator=ev, blind_id=bid, bayes_state=bs)
        meta += rec["meta_ops"]
        fp += rec["false_positives"]
        if rec["adopted"] is not None:
            cur = rec["adopted"]
    er = eval_mech_v5_crn(cur, graded_draw(draw_seed + 424242), TASK_BUDGET,
                          draw_seed + 424242, "gt_eval", ev, bid)
    eval_ops = er["total_ops"]
    return {
        "pool": pool, "arch": name, "draw": draw_seed,
        "solve": round(er["solve_rate"], 6),
        "meta_ops": meta, "eval_ops": eval_ops, "board_ops": meta + eval_ops,
        "levers": sum(1 for v in cur.values() if v),
        "fp": fp + er["false_positives"],
    }


def deployment_run(pool: str, name: str, draw_seed: int) -> dict[str, Any]:
    """Downstream target: 2 generations of meta-discovery, then the 5 untouched
    domains from the HO-7 CM protocol.  This is the family the selector is
    actually supposed to serve."""
    arch = normalised_arch(name, POOLS[pool][name])
    r = deployment_arm_run(f"HO9_DEPLOY_{name}", draw_seed, arch, 3)
    if "error" in r:
        return {"pool": pool, "arch": name, "draw": draw_seed, "error": r["error"]}
    return {"pool": pool, "arch": name, "draw": draw_seed,
            "solve": r["unseen_5dom_solve"], "full_ops": r["full_ops"],
            "fp": r["false_positives"]}


# ---------------------------------------------------------------------------
# Rank statistics (no scipy dependency)
# ---------------------------------------------------------------------------

def ranks(xs: list[float]) -> list[float]:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            r[order[k]] = avg
        i = j + 1
    return r


def pearson(a: list[float], b: list[float]) -> float:
    n = len(a)
    ma, mb = st.fmean(a), st.fmean(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    da = math.sqrt(sum((x - ma) ** 2 for x in a))
    db = math.sqrt(sum((y - mb) ** 2 for y in b))
    return num / (da * db) if da > 1e-12 and db > 1e-12 else 0.0


def spearman(a: list[float], b: list[float]) -> float:
    return pearson(ranks(a), ranks(b))


def spearman_perm_p(a: list[float], b: list[float], n_perm: int = 20000,
                    seed: int = 20261212) -> float:
    """Two-sided permutation p-value for Spearman rho (exact-ish for small n)."""
    obs = abs(spearman(a, b))
    rng = random.Random(seed)
    bb = list(b)
    hits = 0
    for _ in range(n_perm):
        rng.shuffle(bb)
        if abs(spearman(a, bb)) >= obs - 1e-12:
            hits += 1
    return (hits + 1) / (n_perm + 1)


def top_tier(means: dict[str, float], delta: float = 0.03) -> list[str]:
    """Practical-equivalence top tier at the lineage SESOI (delta = 0.03):
    every architecture within delta of the best is considered equally good."""
    best = max(means.values())
    return sorted([k for k, v in means.items() if v >= best - delta - 1e-12])


# ---------------------------------------------------------------------------
# Selector simulations on a fixed (arch x draw) score matrix
# ---------------------------------------------------------------------------

def _means(score: dict[str, list[float]], idx: list[int]) -> dict[str, float]:
    return {a: st.fmean(score[a][i] for i in idx) for a in score}


def sim_uniform(score: dict[str, list[float]], allowed: list[int], m: int,
                rng: random.Random) -> dict[str, Any]:
    """Uniform board: every architecture is evaluated on m task draws sampled
    without replacement from the allowed pool; pick = argmax of the mean.

    Architectures are evaluated on independent draws, which is exactly how the
    real HO5-HO8 boards were run (one board run per architecture per draw)."""
    if m > len(allowed):
        return {"ok": False}
    means = {}
    for a in score:
        idx = rng.sample(allowed, m)
        means[a] = st.fmean(score[a][i] for i in idx)
    best = max(means, key=lambda a: (means[a], a))
    return {"ok": True, "pick": best, "runs": m * len(score), "means": means}


def sim_successive_halving(score: dict[str, list[float]], allowed: list[int],
                           stage_m: int, rng: random.Random,
                           eta: int = 2) -> dict[str, Any]:
    """Successive halving: eta-ary elimination; each surviving architecture gets
    stage_m fresh draws per round, sampled without replacement from `allowed`.
    Total evaluation runs are reported exactly (10 -> 5 -> 3 -> 2 -> 1)."""
    if stage_m > len(allowed):
        return {"ok": False}
    alive = list(score)
    runs = 0
    while len(alive) > 1:
        means = {}
        for a in alive:
            idx = rng.sample(allowed, stage_m)
            runs += stage_m
            means[a] = st.fmean(score[a][i] for i in idx)
        alive.sort(key=lambda a: (-means[a], a))
        keep = max(1, len(alive) // eta)
        alive = alive[:keep]
    return {"ok": True, "pick": alive[0], "runs": runs}

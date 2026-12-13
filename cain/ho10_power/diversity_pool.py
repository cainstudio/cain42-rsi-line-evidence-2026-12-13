"""RSI-HO-13B pool: a deliberately *spread* architecture bank.

HO-10P/11 showed the previous pools were one broad equivalence class.  The
divergence-gate hypothesis says identifiability should return when the candidate
set contains genuinely separated capability levels.

This pool deliberately mixes:
  * three mechanisms the V5 campaign already measured as strong
    (L4_M1 / L4_M2 / L4_M3),
  * the V5 level-3 and level-2 reference mechanisms,
  * the HO-6 specialist,
  * six knob-variants spanning the same operator space.

The pool is injected into the frozen board registry at import time.
"""
from __future__ import annotations

import copy
from typing import Any

from cain.ho10_power.board_power import POOLS
from cain.meta_evo_v5.lodo_meta_evolver_v5 import V5_BASE_ARCHITECTURES

POOL_NAME = "P_G_SPREAD"


def _v5(name: str) -> dict[str, Any]:
    a = copy.deepcopy(V5_BASE_ARCHITECTURES[name])
    a["name"] = name
    return a


def _var(name: str, **kw: Any) -> dict[str, Any]:
    base = dict(level=4, screen_mode="entropy_strata", screen_k=4,
                sequential_racing=True, max_arity=2, agnostic_synergy=True,
                cumulative_refine=True, thompson_bandit=False,
                plateau_early_stop=True, cand_cap=10)
    base.update(kw)
    base["name"] = name
    base["mechanism"] = name.lower()
    return base


SPREAD_POOL: dict[str, dict[str, Any]] = {
    # --- measured strong mechanisms (V5 campaign) ---
    "L4_M1_EIG_STRATIFIED_SYNERGY": _v5("L4_M1_EIG_STRATIFIED_SYNERGY"),
    "L4_M2_CURRICULUM_RACING": _v5("L4_M2_CURRICULUM_RACING"),
    "L4_M3_THOMPSON_DISTILL": _v5("L4_M3_THOMPSON_DISTILL"),
    # --- measured mid / weak / specialist ---
    "L3_Q1_COUPLED": _v5("L3_Q1_COUPLED"),
    "L2_Q0_GREEDY": _v5("L2_Q0_GREEDY"),
    "L4_V4_SPECIALIST_QSTAR": _v5("L4_V4_SPECIALIST_QSTAR"),
    # --- knob variants spanning the operator space ---
    "V1_RS_C6_A1_S2": _var("V1_RS_C6_A1_S2", screen_k=2, max_arity=1, cand_cap=6),
    "V2_RS_C12_A3_S6": _var("V2_RS_C12_A3_S6", screen_k=6, max_arity=3, cand_cap=12),
    "V3_S_C8_A2_S3N": _var("V3_S_C8_A2_S3N", screen_mode="interleaved_fixed", screen_k=3,
                           sequential_racing=False, agnostic_synergy=False, cand_cap=8),
    "V4_RS_TS_C10_A2_S4": _var("V4_RS_TS_C10_A2_S4", thompson_bandit=True, screen_k=4, cand_cap=10),
    "V5_RS_C14_A3_S3": _var("V5_RS_C14_A3_S3", screen_k=3, max_arity=3, cand_cap=14),
    "V6_N_C9_A2_S4N": _var("V6_N_C9_A2_S4N", screen_mode="interleaved_fixed", screen_k=4,
                           sequential_racing=False, agnostic_synergy=False,
                           plateau_early_stop=False, cand_cap=9),
}

POOLS[POOL_NAME] = SPREAD_POOL

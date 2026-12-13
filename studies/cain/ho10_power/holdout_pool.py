"""RSI-HO-11 holdout pool: a third architecture distribution, never evaluated
in HO-8 (graded tiebreak), HO-9 (fine oracle) or HO-10P (instrument power).

The pool is injected into the board_power registry at import time so that
`board_run` can evaluate it without modifying the frozen HO-10P module.
"""
from __future__ import annotations

from typing import Any

from cain.ho10_power.board_power import POOLS

POOL_NAME = "P_C_HOLDOUT"

FRESH2_POOL: dict[str, dict[str, Any]] = {
    "G1_RS_C9_A3_S4": dict(level=4, screen_mode="entropy_strata", screen_k=4,
                          sequential_racing=True, max_arity=3, agnostic_synergy=True,
                          cumulative_refine=True, thompson_bandit=False,
                          plateau_early_stop=True, cand_cap=9),
    "G2_RS_TS_C12_A3_S6": dict(level=4, screen_mode="entropy_strata", screen_k=6,
                               sequential_racing=True, max_arity=3, agnostic_synergy=True,
                               cumulative_refine=True, thompson_bandit=True,
                               plateau_early_stop=True, cand_cap=12),
    "G3_S_C6_A1_S2": dict(level=4, screen_mode="interleaved_fixed", screen_k=2,
                          sequential_racing=False, max_arity=1, agnostic_synergy=True,
                          cumulative_refine=True, thompson_bandit=False,
                          plateau_early_stop=True, cand_cap=6),
    "G4_RS_C8_A2_S3N": dict(level=4, screen_mode="entropy_strata", screen_k=3,
                            sequential_racing=True, max_arity=2, agnostic_synergy=False,
                            cumulative_refine=True, thompson_bandit=False,
                            plateau_early_stop=True, cand_cap=8),
    "G5_S_C11_A2_S5": dict(level=4, screen_mode="interleaved_fixed", screen_k=5,
                           sequential_racing=True, max_arity=2, agnostic_synergy=True,
                           cumulative_refine=True, thompson_bandit=False,
                           plateau_early_stop=True, cand_cap=11),
    "G6_RS_C4_A1_S1": dict(level=4, screen_mode="entropy_strata", screen_k=1,
                           sequential_racing=True, max_arity=1, agnostic_synergy=True,
                           cumulative_refine=True, thompson_bandit=False,
                           plateau_early_stop=True, cand_cap=4),
    "G7_RS_C14_A3_S7": dict(level=4, screen_mode="entropy_strata", screen_k=7,
                            sequential_racing=True, max_arity=3, agnostic_synergy=True,
                            cumulative_refine=True, thompson_bandit=False,
                            plateau_early_stop=True, cand_cap=14),
    "G8_RS_TS_C7_A2_S4": dict(level=4, screen_mode="entropy_strata", screen_k=4,
                              sequential_racing=True, max_arity=2, agnostic_synergy=True,
                              cumulative_refine=True, thompson_bandit=True,
                              plateau_early_stop=True, cand_cap=7),
    "G9_S_C10_A2_S2N": dict(level=4, screen_mode="interleaved_fixed", screen_k=2,
                            sequential_racing=False, max_arity=2, agnostic_synergy=False,
                            cumulative_refine=True, thompson_bandit=False,
                            plateau_early_stop=True, cand_cap=10),
    "G10_RS_C13_A3_S5N": dict(level=4, screen_mode="entropy_strata", screen_k=5,
                              sequential_racing=True, max_arity=3, agnostic_synergy=False,
                              cumulative_refine=True, thompson_bandit=False,
                              plateau_early_stop=True, cand_cap=13),
}

POOLS[POOL_NAME] = FRESH2_POOL

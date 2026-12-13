"""RSI-HO-20 — parameter invention: behaviour outside the fixed primitive set.

HO-19 established two things: (a) self-extension is behaviourally closed, and
(b) composition does not compound capability. A separate check shows the base
DSL is primitive-irreducible: no base op (except `id`) is expressible as a
composition of the others at depth <=3, so composition can never create a new
*atomic* behaviour.

This module adds a **parameterised primitive family** outside the base set:

    mod_m(x) = [v % m for v in x],  m in 2..16

The system is not told which m a task uses; it must fit m from candidate-visible
data while searching. The resulting atom exists in no catalog it was given.

This is parameter *selection* within a declared family — not open-ended
invention — and is framed as such.
"""
from __future__ import annotations

import random
from typing import Any, Callable

from cain.meta_evo_v9.atom_dsl import REDUCERS

POOL = [2, 3, 5, 7, 11, 13, -3, -5, -7, 0, 1, 4, 6, 9, 15, -2, 8, -4]
M_GRID = list(range(2, 17))


def mod_m(m: int) -> Callable[[list[int]], list[int]]:
    return lambda xs, _m=m: [v % _m for v in xs]


PARAM_ATOMS: dict[str, Callable[[list[int]], list[int]]] = {f"mod{m}": mod_m(m) for m in M_GRID}


def build_task(seed: int, atom: Callable, reducer: str, tag: str, task_id: str) -> dict[str, Any]:
    red = REDUCERS[reducer]
    f = lambda xs, _a=atom, _r=red: _r(_a(xs))
    rtr = random.Random(f"{tag}|tr|{task_id}|{seed}")
    rte = random.Random(f"{tag}|te|{task_id}|{seed}")
    rhi = random.Random(f"{tag}|hi|{task_id}|{seed + 44444}")
    tr = [[rtr.choice(POOL) for _ in range(rtr.randint(9, 13))] for _ in range(6)]
    te = [[rte.choice(POOL) for _ in range(rte.randint(9, 14))] for _ in range(5)]
    hi = [[rhi.choice(POOL) for _ in range(rhi.randint(10, 16))] for _ in range(8)]
    adv = [[0] * 10, [3, 0, 3, 0, 3], [2, 3, 5, 7, 11, 13], [-5, 5, -5, 5]]
    return {
        "task_id": f"{tag}:{task_id}:", "domain": "param_dsl", "tier": 5, "out_type": "int",
        "train": [(x, f(x)) for x in tr], "adv": [(x, f(x)) for x in adv],
        "test": [(x, f(x)) for x in te], "hidden_eval": [(x, f(x)) for x in hi],
    }

"""Family C: a structurally different operator/reducer vocabulary for transfer tests.

Same DSL engine as families A/B, but 4 of 5 operators and all 5 reducers are new
relative to family B (only `diff` is shared), depth 4, a different alphabet and pool.
Generators mirror family B's (_probe_pool/_ground/_fresh/_short_inputs/_build_task).
"""
from __future__ import annotations

import itertools
import random

from cain.meta_evo_v9.atom_dsl import BASE_OPS, REDUCERS
from cain.ho10_power.depth_closure import compose_atom, extend

OPS_C = ("abs", "cummin", "sort", "rle", "diff")
RED_C = ("longest_const_run", "val_changes", "last", "max_prefix_zero", "drawdown")
ALPHABET_C = (-3, -1, 0, 1, 3)
POOL_C = [1, 2, 4, 6, 8, 10, 12, -1, -2, -6, -9, 0, 3, 5, 14, -11, 7, -4]
DEPTH_C = 5


def catalog_c():
    ops = {k: BASE_OPS[k] for k in OPS_C}
    cat = dict(ops)
    for _ in range(DEPTH_C - 1):
        cat, _ = extend(cat, ops)
    return cat


def short_inputs_c():
    return [list(t) for n in (1, 2, 3) for t in itertools.product(ALPHABET_C, repeat=n)]


def probe_pool_c(rng):
    xs = [[rng.choice(POOL_C) for _ in range(rng.randint(10, 80))] for _ in range(36)]
    xs += [[rng.randint(-10**6, 10**6) for _ in range(rng.randint(10, 60))] for _ in range(8)]
    xs += [[5] * 20, [0] * 20, [-3] * 20, [2, -2] * 12, [1] * 25]
    return xs


def ground_c(rng, true_fn):
    xs = [[rng.choice(POOL_C) for _ in range(rng.randint(10, 80))] for _ in range(60)]
    xs += [[rng.randint(-10**6, 10**6) for _ in range(rng.randint(10, 60))] for _ in range(20)]
    xs += [[5] * 20, [0] * 20, [-3] * 20, [2, -2] * 12, [1] * 25]
    return [(x, true_fn(x)) for x in xs]


def fresh_c(rng, n=100):
    xs = [[rng.choice(POOL_C) for _ in range(rng.randint(10, 90))] for _ in range(n - 20)]
    xs += [[rng.randint(-10**6, 10**6) for _ in range(rng.randint(10, 60))] for _ in range(10)]
    xs += [[5] * 20, [0] * 20, [-3] * 20, [2, -2] * 12, [1] * 25,
           [-6, 6] * 12, [4] * 30, list(range(-7, 8))]
    return xs


def build_task_c(seed):
    rng = random.Random(f"famC|{seed}")
    names = [rng.choice(OPS_C) for _ in range(DEPTH_C)]
    red_name = rng.choice(RED_C)
    atom = compose_atom(names)
    fn = lambda xs, _a=atom, _r=REDUCERS[red_name]: _r(_a(xs))
    rtr = random.Random(f"famC|tr|{seed}")
    rte = random.Random(f"famC|te|{seed}")
    rhi = random.Random(f"famC|hi|{seed + 33333}")
    tr = [[rtr.choice(POOL_C) for _ in range(rtr.randint(10, 60))] for _ in range(8)]
    te = [[rte.choice(POOL_C) for _ in range(rte.randint(10, 60))] for _ in range(6)]
    hi = [[rhi.choice(POOL_C) for _ in range(rhi.randint(12, 70))] for _ in range(8)]
    adv = [[0] * 20, [4, 0, 4, 0, 4], [1, 2, 4, 6, 8, 10], [-6, 6, -6, 6]]
    return {
        "task_id": f"famC:{seed}", "domain": "recursive_dsl", "tier": 6, "out_type": "int",
        "train": [(x, fn(x)) for x in tr], "adv": [(x, fn(x)) for x in adv],
        "test": [(x, fn(x)) for x in te], "hidden_eval": [(x, fn(x)) for x in hi],
    }, fn

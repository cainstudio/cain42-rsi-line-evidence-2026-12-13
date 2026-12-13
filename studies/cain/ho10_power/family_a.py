"""Family A adapter (HO-22/HO-29 generator) for the HO-55 transfer test.

Depth-4 chains over ALL base ops, ALL reducers, short training inputs (9-16),
HO-29 catalog. Fresh inputs reuse the HO-22 ground generator under a different RNG.
"""
from __future__ import annotations

import itertools
import random

from cain.meta_evo_v9.atom_dsl import BASE_OPS, REDUCERS, build_atom_catalog
from cain.ho10_power.depth_closure import build_tasks_from_specs, compose_atom, extend
from cain.ho10_power.phase_ho22_witness_repair import BASE_NAMES, _ground, _probe_pool

ALPHABET_A = [-3, 0, 1, 2, 3]


def catalog_a():
    l1 = build_atom_catalog(depth=2)
    l2, _ = extend(l1, BASE_OPS)
    return extend(l2, BASE_OPS)[0]


def short_inputs_a():
    return [list(t) for n in (1, 2, 3) for t in itertools.product(ALPHABET_A, repeat=n)]


def probe_pool_a(rng):
    return _probe_pool(rng)


def ground_a(rng, true_fn):
    return _ground(rng, true_fn)


def fresh_a(rng):
    return [x for x, _ in _ground(rng, lambda xs: 0)]


def build_task_a(seed):
    rng = random.Random(f"famA|{seed}")
    names = [rng.choice(BASE_NAMES) for _ in range(4)]
    red_name = rng.choice(list(REDUCERS))
    atom = compose_atom(names)
    fn = lambda xs, _a=atom, _r=REDUCERS[red_name]: _r(_a(xs))
    task = build_tasks_from_specs(seed, [(names, red_name)], "famA")[0]
    return task, fn

"""RSI-HO-19 — recursive representation construction (catalog closure).

HO-15 (concurrent) showed the engine can *construct* depth-2 atoms from a 10-op
base DSL and solve calibrated tasks (0.000 -> 0.892 dev, 0.948 held).  But depth
2 was enumerated directly from the base.  The recursive question is:

    can the system extend its own abstraction hierarchy — build depth 3 from its
    constructed depth-2 atoms, and depth 4 from those — instead of re-enumerating
    every depth from the base?

This module provides:
  * `extend(catalog, ops)`    one self-extension step (compose existing atoms
                              with base ops, both orders, behaviour-deduped);
  * `scratch(depth)`          brute-force enumeration from the base;
  * `build_depth_tasks`       targets ``reducer(atom(x))`` where the atom is a
                              depth-d composition of base ops.

Build cost is measured as the number of candidate compositions actually
evaluated, so the self-extension and from-scratch routes are comparable.
"""
from __future__ import annotations

import itertools
import random
from typing import Any, Callable

from cain.meta_evo_v9.atom_dsl import BASE_OPS, REDUCERS, _PROBES, build_atom_catalog

POOL = [2, 3, 5, 7, 11, 13, -3, -5, -7, 0, 1, 4, 6, 9, 15, -2, 8, -4]
BASE = dict(BASE_OPS)


def _dedupe(atoms: dict[str, Callable], probes=_PROBES):
    seen = set()
    out = {}
    for name, fn in atoms.items():
        try:
            sig = tuple(tuple(fn(p)) for p in probes)
        except Exception:
            continue
        if sig in seen:
            continue
        seen.add(sig)
        out[name] = fn
    return out


def extend(catalog: dict[str, Callable], ops: dict[str, Callable]):
    """One self-extension step. Returns (catalog, candidates_evaluated)."""
    cand = dict(catalog)
    n = 0
    for an, af in catalog.items():
        for on, of in ops.items():
            cand[f"{an}_o_{on}"] = (lambda xs, _a=af, _o=of: _a(_o(xs)))
            cand[f"{on}_o_{an}"] = (lambda xs, _a=af, _o=of: _o(_a(xs)))
            n += 2
    return _dedupe(cand), n


def scratch(depth: int):
    """All depth-d compositions of base ops, behaviour-deduped."""
    names = list(BASE)
    cand = {}
    n = 0
    for combo in itertools.product(names, repeat=depth):
        if set(combo) == {"id"}:
            continue
        # compose right-to-left: c1(c2(...(ck(x))))
        fns = [BASE[c] for c in combo]
        def fn(xs, _fns=fns):
            v = xs
            for f in reversed(_fns):
                v = f(v)
            return v
        cand["_o_".join(combo)] = fn
        n += 1
    return _dedupe(cand), n


def compose_atom(names: list[str]) -> Callable:
    fns = [BASE[c] for c in names]
    def fn(xs):
        v = xs
        for f in reversed(fns):
            v = f(v)
        return v
    return fn


def build_tasks_from_specs(seed: int, specs: list[tuple[list[str], str]], tag: str):
    tasks = []
    for k, (op_names, r) in enumerate(specs):
        atom = compose_atom(op_names)
        red = REDUCERS[r]
        f = lambda xs, _a=atom, _r=red: _r(_a(xs))
        rtr = random.Random(f"{tag}|tr|{'|'.join(op_names)}|{r}|{seed}")
        rte = random.Random(f"{tag}|te|{'|'.join(op_names)}|{r}|{seed}")
        rhi = random.Random(f"{tag}|hi|{'|'.join(op_names)}|{r}|{seed + 33333}")
        tr = [[rtr.choice(POOL) for _ in range(rtr.randint(9, 13))] for _ in range(6)]
        te = [[rte.choice(POOL) for _ in range(rte.randint(9, 14))] for _ in range(5)]
        hi = [[rhi.choice(POOL) for _ in range(rhi.randint(10, 16))] for _ in range(8)]
        adv = [[0] * 10, [3, 0, 3, 0, 3], [2, 3, 5, 7, 11, 13], [-5, 5, -5, 5]]
        tasks.append({
            "task_id": f"{tag}:{'_'.join(op_names)}__{r}:{k}", "domain": "recursive_dsl",
            "tier": 6, "out_type": "int",
            "train": [(x, f(x)) for x in tr], "adv": [(x, f(x)) for x in adv],
            "test": [(x, f(x)) for x in te], "hidden_eval": [(x, f(x)) for x in hi],
        })
    return tasks


def visible_fit(task: dict, catalog: dict) -> bool:
    vis = task["train"] + task.get("adv", []) + task.get("test", [])
    for a, af in catalog.items():
        for r, rf in REDUCERS.items():
            ok = True
            for x, y in vis:
                try:
                    if rf(af(x)) != y:
                        ok = False
                        break
                except Exception:
                    ok = False
                    break
            if ok:
                return True
    return False


def calibrated_depth4_specs(seed: int, n: int, forbid_catalog: dict, tag: str):
    """Depth-4 targets that NO program in `forbid_catalog` fits on visible data."""
    rng = random.Random(f"calib4|{seed}|{tag}")
    ops = list(BASE)
    out = []
    tried = 0
    while len(out) < n and tried < 400:
        tried += 1
        names = [rng.choice(ops) for _ in range(4)]
        r = rng.choice(list(REDUCERS))
        t = build_tasks_from_specs(seed, [(names, r)], tag)[0]
        if not visible_fit(t, forbid_catalog):
            out.append((names, r))
    return out

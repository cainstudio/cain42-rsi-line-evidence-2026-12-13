"""RSI-HO-15 — primitive invention from a base DSL.

Instead of handing the engine five new atoms (HO-14), this module gives it a
tiny base DSL and lets it *construct* new list->list atoms as depth-2
compositions of base operations.  A target is `reducer(atom(x))` where the atom
is a depth-2 construct absent from the base catalog.

Base ops: id, diff, sign, cummax, cummin, reverse, rle, abs, prefix_sum, sort.
The atom catalog is deduplicated by behavior on fixed probes.
"""
from __future__ import annotations

import random
from typing import Any, Callable

from cain.meta_evo_v4.empty_lib_engine_v4 import STAGE2_REDUCERS, strip_hidden_for_candidate

POOL = [2, 3, 5, 7, 11, 13, -3, -5, -7, 0, 1, 4, 6, 9, 15, -2, 8, -4]


def _id(xs): return list(xs)
def _diff(xs): return [xs[i + 1] - xs[i] for i in range(len(xs) - 1)]
def _sign(xs): return [1 if x > 0 else (-1 if x < 0 else 0) for x in xs]
def _cummax(xs):
    out, m = [], None
    for x in xs:
        m = x if m is None or x > m else m
        out.append(m)
    return out
def _cummin(xs):
    out, m = [], None
    for x in xs:
        m = x if m is None or x < m else m
        out.append(m)
    return out
def _reverse(xs): return list(reversed(xs))
def _rle(xs):
    out = []
    for x in xs:
        if not out or out[-1] != x:
            out.append(x)
    return out
def _abs(xs): return [abs(x) for x in xs]
def _prefix_sum(xs):
    out, s = [], 0
    for x in xs:
        s += x
        out.append(s)
    return out
def _sort(xs): return sorted(xs)


BASE_OPS: dict[str, Callable[[list[int]], list[int]]] = {
    "id": _id, "diff": _diff, "sign": _sign, "cummax": _cummax,
    "cummin": _cummin, "reverse": _reverse, "rle": _rle, "abs": _abs,
    "prefix_sum": _prefix_sum, "sort": _sort,
}
REDUCERS: dict[str, Callable[[list[int]], int]] = {n: f for n, f, _ in STAGE2_REDUCERS}

_PROBES = [
    [3, -1, 4, -1, 5, 9, -2, 6],
    [0, 1, 0, 1, 0, 1],
    [-4, -2, 0, 2, 4],
    [5, 5, 5, 3, 3, 7],
]


def build_atom_catalog(depth: int = 2, base_only: bool = False) -> dict[str, Callable[[list[int]], list[int]]]:
    atoms = dict(BASE_OPS)
    if not base_only and depth >= 2:
        for f in BASE_OPS:
            for g in BASE_OPS:
                if f == "id" and g == "id":
                    continue
                ff, gg = BASE_OPS[f], BASE_OPS[g]
                atoms[f"{f}_o_{g}"] = lambda xs, _f=ff, _g=gg: _f(_g(xs))
    # dedupe by behavior on the probes
    seen: dict[tuple, str] = {}
    out: dict[str, Callable[[list[int]], list[int]]] = {}
    for name, fn in atoms.items():
        try:
            sig = tuple(tuple(fn(p)) for p in _PROBES)
        except Exception:
            continue
        if sig in seen:
            continue
        seen[sig] = name
        out[name] = fn
    return out


DSL_ATOMS = build_atom_catalog(depth=2)
BASE_ATOMS = build_atom_catalog(base_only=True)

# 12 targets whose atom is a depth-2 construct, with distinct reducers
DSL_PAIRS: list[tuple[str, str]] = [
    ("sign_o_diff", "sign_changes"),
    ("abs_o_diff", "max"),
    ("cummax_o_rle", "drawdown"),
    ("reverse_o_cummax", "longest_pos_run"),
    ("rle_o_reverse", "distinct"),
    ("sign_o_cummax", "longest_const_run"),
    ("abs_o_prefix_sum", "max_prefix_zero"),
    ("diff_o_cummax", "sum"),
    ("cummin_o_sign", "val_changes"),
    ("rle_o_abs", "max"),
    ("sort_o_diff", "drawdown"),
    ("cummax_o_diff", "abs_max"),
]
HELDOUT_PAIRS: list[tuple[str, str]] = [
    ("abs_o_cummin", "drawdown"),
    ("sign_o_rle", "sign_changes"),
    ("reverse_o_rle", "val_changes"),
    ("cummin_o_diff", "max_prefix_zero"),
    ("diff_o_abs", "distinct"),
    ("rle_o_sign", "longest_pos_run"),
    ("prefix_sum_o_sign", "max"),
    ("sort_o_rle", "abs_max"),
]


def atom_fn(name: str) -> Callable[[list[int]], list[int]]:
    if name in BASE_OPS:
        return BASE_OPS[name]
    f, g = name.split("_o_")
    return lambda xs, _f=BASE_OPS[f], _g=BASE_OPS[g]: _f(_g(xs))


def _fn(atom: str, reducer: str, catalog=None) -> Callable[[list[int]], int]:
    a = atom_fn(atom) if catalog is None else catalog[atom]
    r = REDUCERS[reducer]
    return lambda xs: r(a(xs))


def build_dsl_tasks(seed: int, pairs, tag: str = "dsl") -> list[dict[str, Any]]:
    tasks = []
    for k, (atom, r) in enumerate(pairs):
        f = _fn(atom, r, None)
        rtr = random.Random(f"{tag}|tr|{atom}|{r}|{seed}")
        rte = random.Random(f"{tag}|te|{atom}|{r}|{seed}")
        rhi = random.Random(f"{tag}|hi|{atom}|{r}|{seed + 22222}")
        tr = [[rtr.choice(POOL) for _ in range(rtr.randint(9, 13))] for _ in range(6)]
        te = [[rte.choice(POOL) for _ in range(rte.randint(9, 14))] for _ in range(5)]
        hi = [[rhi.choice(POOL) for _ in range(rhi.randint(10, 16))] for _ in range(8)]
        adv = [[0] * 10, [3, 0, 3, 0, 3], [2, 3, 5, 7, 11, 13], [-5, 5, -5, 5]]
        tasks.append({
            "task_id": f"{tag}:{atom}__{r}:{k}", "domain": "dsl_composition",
            "tier": 5, "out_type": "int",
            "train": [(x, f(x)) for x in tr], "adv": [(x, f(x)) for x in adv],
            "test": [(x, f(x)) for x in te], "hidden_eval": [(x, f(x)) for x in hi],
        })
    return tasks


def attempt_dsl(full_task, budget_ops, catalog, rng, evaluator=None,
                blind_id="UNBLINDED", random_mode=False):
    task = strip_hidden_for_candidate(full_task)
    tr = task["train"]
    checks = tr + task.get("adv", []) + task.get("test", [])
    atoms = list(catalog)
    reducers = list(REDUCERS)
    pairs = [(a, r) for a in atoms for r in reducers]
    if random_mode:
        rng.shuffle(pairs)
    else:
        rng.shuffle(atoms)
        rng.shuffle(reducers)
        pairs = [(a, r) for a in atoms for r in reducers]
    ops = fps = 0

    for a, r in pairs:
        if ops >= budget_ops:
            break
        fn = _fn(a, r, catalog)
        ok = True
        for x, y in tr:
            if ops >= budget_ops:
                ok = False
                break
            ops += 1
            try:
                if fn(x) != y:
                    ok = False
                    break
            except Exception:
                ok = False
                break
        if not ok:
            continue
        for x, y in checks[len(tr):]:
            if ops >= budget_ops:
                ok = False
                break
            ops += 1
            try:
                if fn(x) != y:
                    ok = False
                    break
            except Exception:
                ok = False
                break
        if not ok:
            continue
        if evaluator is not None:
            sc = evaluator.score_candidate(blind_id, fn, full_task,
                                           reported_ops=ops, observed_ops=ops)
            if sc["false_positive"]:
                fps += 1
            if not sc["accepted"]:
                continue
        else:
            for x, y in full_task.get("hidden_eval", []):
                try:
                    if fn(x) != y:
                        fps += 1
                        ok = False
                        break
                except Exception:
                    fps += 1
                    ok = False
                    break
        if ok:
            return {"solved": True, "program_name": f"{r}({a})", "fn": fn,
                    "total_ops": ops, "false_positives": fps, "atom": a}
    return {"solved": False, "program_name": None, "fn": None,
            "total_ops": ops, "false_positives": fps, "atom": None}


def _visible_fit(task: dict[str, Any], catalog) -> bool:
    """True if any catalog atom x reducer matches all candidate-visible splits."""
    vis = task["train"] + task.get("adv", []) + task.get("test", [])
    for a in catalog:
        for r in REDUCERS:
            fn = _fn(a, r, catalog)
            ok = True
            for x, y in vis:
                try:
                    if fn(x) != y:
                        ok = False
                        break
                except Exception:
                    ok = False
                    break
            if ok:
                return True
    return False


def calibrated_pairs(seed: int, n: int = 12, tag: str = "dsl") -> list[tuple[str, str]]:
    """Pick depth-2 atom/reducer tasks that NO base-catalog program fits on the
    visible splits.  Hidden evaluation is never consulted.  Deterministic."""
    rng = random.Random(f"calib|{seed}")
    cand = [(a, r) for a in DSL_ATOMS if a not in BASE_ATOMS for r in REDUCERS]
    rng.shuffle(cand)
    out = []
    for a, r in cand:
        t = build_dsl_tasks(seed, [(a, r)], tag)[0]
        if not _visible_fit(t, BASE_ATOMS):
            out.append((a, r))
            if len(out) >= n:
                break
    return out

"""Diagnostic micro-experiment: is the HO-25 recall-defect task solvable at all?

Frozen fact (audit): for seed 20004423 k_i 0 the true function
`val_changes(sign(prefix_sum(abs(reverse(x)))))` is absent from the depth-4
catalog; 0 of 2,411 atoms match it on the ground set.

This asks the causal follow-up: if we GUARANTEE the truth is in the candidate
set, can any input family separate it from the catalog proxies? Three outcomes:

  O1 RECALL-ONLY     the union (pool ∪ short) already separates truth from every
                     catalog candidate  -> repair = recall only.
  O2 RECALL+FAMILY   only an EXPANDED family (longer / larger-magnitude inputs)
                     separates them     -> repair = recall + input-family.
  O3 ALIASED         no tested family separates them -> structural aliasing /
                     information-theoretic for this input representation.

Exploratory diagnostic on one frozen task. Prediction stated before running:
O2 is most likely, because the proxies coincide with truth on random probes and
diverge only on extreme/structured inputs (the audit showed this), and the union
is drawn from moderate random/edge inputs.

Compute: one catalog build (2,411 atoms) x (union 203 + expanded ~hundreds).
"""
from __future__ import annotations

import json
import pathlib
import random
import sys

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.meta_evo_v9.atom_dsl import BASE_OPS, REDUCERS, build_atom_catalog
from cain.ho10_power.depth_closure import build_tasks_from_specs, compose_atom, extend
from cain.ho10_power.phase_ho22_witness_repair import BASE_NAMES, _probe_pool

SEED, KI = 20004423, 0
OUT = REPO / "CAIN42_RSI_HO25_AUDIT_2026-12-12"


def short_inputs():
    import itertools
    return [list(t) for n in (1, 2, 3) for t in itertools.product([-3, 0, 1, 2, 3], repeat=n)]


def expanded_inputs(rng):
    xs = []
    # longer sequences over a wider alphabet
    import itertools
    alpha = [-5, -3, -1, 0, 1, 2, 3, 5]
    for n in (4, 5, 6):
        for _ in range(120):
            xs.append([rng.choice(alpha) for _ in range(n)])
    # large magnitudes
    for _ in range(120):
        xs.append([rng.randint(-10**9, 10**9) for _ in range(rng.randint(4, 12))])
    # structured / constant / alternating
    xs += [[7] * 8, [0] * 8, [-3] * 8, [1, -1] * 6, [0] * 12, [10**9, -10**9] * 5,
           [2, 3, 5, 7, 11, 13, 17], [-1, -2, -3, -4, -5]]
    return xs


ERR = object()


def sig(f, xs):
    out = []
    for x in xs:
        try:
            out.append(f(x))
        except Exception:
            out.append(ERR)
    return tuple(out)


def main():
    s = SEED + 1000 * KI
    rng = random.Random(f"ho22|ho22|{s}")
    names = [rng.choice(BASE_NAMES) for _ in range(4)]
    red_name = rng.choice(list(REDUCERS))
    atom = compose_atom(names)
    true_fn = lambda xs, _a=atom, _r=REDUCERS[red_name]: _r(_a(xs))

    l1 = build_atom_catalog(depth=2)
    l2, _ = extend(l1, BASE_OPS)
    cat = extend(l2, BASE_OPS)[0]
    red = REDUCERS[red_name]

    union = _probe_pool(random.Random(f"ho24|p|{s}|{KI}")) + short_inputs()
    expanded = expanded_inputs(random.Random(f"audit|exp|{s}"))

    t_union = sig(true_fn, union)
    t_exp = sig(true_fn, expanded)

    cat_union = [an for an, af in cat.items() if sig(lambda xs, _a=af: red(_a(xs)), union) == t_union]
    cat_exp = [an for an, af in cat.items() if sig(lambda xs, _a=af: red(_a(xs)), expanded) == t_exp]

    result = {
        "schema": "cain42.rsi_ho25.recall_repair_probe.v1",
        "class": "EXPLORATORY DIAGNOSTIC (one frozen task)",
        "task": {"seed": s, "k_i": KI, "true_atom": names, "reducer": red_name},
        "union": {"n_inputs": len(union), "catalog_candidates_indistinguishable_from_truth": len(cat_union),
                  "examples": cat_union[:5]},
        "expanded": {"n_inputs": len(expanded), "catalog_candidates_indistinguishable_from_truth": len(cat_exp),
                     "examples": cat_exp[:5]},
        "outcome": None,
        "interpretation": None,
    }
    if len(cat_union) == 0:
        result["outcome"] = "O1_RECALL_ONLY"
        result["interpretation"] = "Union separates truth from all catalog atoms; recall repair alone solves the task."
    elif len(cat_exp) == 0:
        result["outcome"] = "O2_RECALL_PLUS_FAMILY"
        result["interpretation"] = "Union does not separate, expanded family does; needs recall repair AND family expansion."
    else:
        result["outcome"] = "O3_ALIASED"
        result["interpretation"] = "No tested family separates; structural aliasing / information-theoretic."

    (OUT / "RECALL_REPAIR_PROBE.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()

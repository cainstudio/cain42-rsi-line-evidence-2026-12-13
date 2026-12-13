"""Exploratory pilot: is the HO-25 plateau caused by the acquisition function?

HO-25 used max-distinctness over pool ∪ short and still plateaued at 2.1%.
Mechanistic hypothesis: a separating input for a RARE wrong candidate yields only
two distinct predictions (truth vs wrong), so max-distinctness ranks it low and
prefers inputs that split the majority — which keep the wrong candidate safe in
the majority group.

If that is the cause, a *balanced* acquisition (minimise the largest partition)
should dominate: after a query the truth survives with probability
|group(truth)| / |alive|, so smaller worst-case groups mean fewer wrong survivors.

This is an exploratory pilot, not a preregistered study. 24 tasks, k <= 8.
"""
from __future__ import annotations

import itertools
import json
import pathlib
import random
import statistics as st
import sys
from collections import Counter

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.meta_evo_v9.atom_dsl import BASE_OPS, REDUCERS, build_atom_catalog  # noqa: E402
from cain.ho10_power.depth_closure import build_tasks_from_specs, compose_atom, extend  # noqa: E402
from cain.ho10_power.phase_ho22_witness_repair import (  # noqa: E402
    BASE_NAMES, _ground, _matches, _probe_pool,
)

K_MAX = 8
ALPHABET = [-3, 0, 1, 2, 3]


def main():
    l1 = build_atom_catalog(depth=2)
    l2, _ = extend(l1, BASE_OPS)
    cat = extend(l2, BASE_OPS)[0]
    atoms = list(cat.items())
    short = [list(t) for n in (1, 2, 3) for t in itertools.product(ALPHABET, repeat=n)]
    res = {}
    for seed in range(20000001, 20000013):
        for k_i in range(2):
            rng = random.Random(f"ho22|ho22|{seed + 1000 * k_i}")
            names = [rng.choice(BASE_NAMES) for _ in range(4)]
            red = rng.choice(list(REDUCERS))
            atom = compose_atom(names)
            true_fn = lambda xs, _a=atom, _r=REDUCERS[red]: _r(_a(xs))
            task = build_tasks_from_specs(seed + 1000 * k_i, [(names, red)], "ho22")[0]
            vis = task["train"] + task["adv"] + task["test"]
            hid = task["hidden_eval"]
            C = []
            for an, af in atoms:
                f = lambda xs, _a=af, _r=REDUCERS[red]: _r(_a(xs))
                if _matches(f, vis) and _matches(f, hid):
                    C.append((an, f))
            ground = _ground(random.Random(f"ho24|g|{seed}|{k_i}"), true_fn)
            truth = {an: _matches(f, ground) for an, f in C}
            inputs = _probe_pool(random.Random(f"ho24|p|{seed}|{k_i}")) + short
            P = {}
            for an, f in C:
                row = []
                for x in inputs:
                    try:
                        row.append(f(x))
                    except Exception:
                        row.append(("__ERR__",))
                P[an] = row
            for strat in ("MAXDIST", "BALANCED"):
                alive = [an for an, _ in C]
                used = set()
                rec = []
                for step in range(K_MAX):
                    if alive:
                        best, best_key = None, None
                        for j in range(len(inputs)):
                            if j in used:
                                continue
                            c = Counter(P[an][j] for an in alive)
                            if strat == "MAXDIST":
                                key = (-len(c), j)
                            else:
                                key = (max(c.values()), j)  # minimise largest group
                            if best_key is None or key < best_key:
                                best_key, best = key, j
                        used.add(best)
                        label = true_fn(inputs[best])
                        alive = [an for an in alive if P[an][best] == label]
                    wrong = sum(1 for an in alive if not truth[an])
                    rec.append((wrong / len(alive)) if alive else 0.0)
                res.setdefault(strat, []).append(rec)
    out = {}
    for strat, rows in res.items():
        curve = [round(st.fmean(r[k] for r in rows), 6) for k in range(K_MAX)]
        out[strat] = {"curve": curve, "auc": round(st.fmean(curve), 6)}
    print(json.dumps(out, indent=1))
    (REPO / "CAIN42_RSI_HO25_UNION_WITNESS_2026-12-12" / "PILOT_BALANCED_ACQUISITION.json").write_text(
        json.dumps({"class": "EXPLORATORY PILOT", "tasks": 24, "k_max": K_MAX,
                    "result": out}, indent=1) + "\n")


if __name__ == "__main__":
    main()

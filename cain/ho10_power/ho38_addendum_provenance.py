"""RSI-HO-38 addendum (EXPLORATORY, post-hoc) — witness provenance.

HO-38's main run recorded only crossing curves. It therefore cannot say WHY the
balanced union arm needs fewer queries. Two competing explanations:

  H_probe  : the arm picks inputs from the SHORT distribution (length 1-3,
             alphabet [-3..3]) that the fixed pool never contains, so it gains
             information from a genuinely different input family.
  H_order  : the arm picks mostly from the ORIGINAL pool distribution and the
             gain comes purely from better ordering within it.

This addendum logs, for every task and arm, the provenance of each selected
witness (pool vs short) and tests the two explanations.

Classification: EXPLORATORY / POST-HOC. The main frozen verdict is unchanged.

Outputs RSI_HO38_ADDENDUM_PROVENANCE.json.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import random
import statistics as st
import sys
import time
from collections import Counter

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.meta_evo_v9.atom_dsl import BASE_OPS, REDUCERS, build_atom_catalog  # noqa: E402
from cain.ho10_power.depth_closure import build_tasks_from_specs, compose_atom, extend  # noqa: E402
from cain.ho10_power.phase_ho22_witness_repair import (  # noqa: E402
    BASE_NAMES, _ground, _matches, _probe_pool,
)
from cain.ho10_power.phase_ho32_truth_repair import _fresh_inputs  # noqa: E402
from cain.ho10_power.phase_ho38_repaired_truth_speedup import (  # noqa: E402
    K_MAX, THRESH, _paired_seeds, _short_inputs,
)

OUT = REPO / "CAIN42_RSI_HO38_REPAIRED_TRUTH_SPEEDUP_2026-12-12"
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"


def _task(seed, k_i):
    l1 = build_atom_catalog(depth=2)
    l2, _ = extend(l1, BASE_OPS)
    cat = extend(l2, BASE_OPS)[0]
    atoms = list(cat.items())
    rng = random.Random(f"ho22|ho22|{seed + 1000 * k_i}")
    names = [rng.choice(BASE_NAMES) for _ in range(4)]
    red_name = rng.choice(list(REDUCERS))
    atom = compose_atom(names)
    true_fn = lambda xs, _a=atom, _r=REDUCERS[red_name]: _r(_a(xs))
    task = build_tasks_from_specs(seed + 1000 * k_i, [(names, red_name)], "ho22")[0]
    vis = task["train"] + task["adv"] + task["test"]
    hid = task["hidden_eval"]
    C = []
    for an, af in atoms:
        f = lambda xs, _a=af, _r=REDUCERS[red_name]: _r(_a(xs))
        if _matches(f, vis) and _matches(f, hid):
            C.append((an, f))
    return C, true_fn, seed, k_i


def _trace(C, true_fn, pool, union, kind, seed, k_i):
    def preds_for(inputs):
        P = {}
        for an, f in C:
            row = []
            for x in inputs:
                try:
                    row.append(f(x))
                except Exception:
                    row.append(("__ERR__",))
            P[an] = row
        return P

    if kind == "FIXED":
        P, inputs = preds_for(pool), pool
    else:
        P, inputs = preds_for(union), union
    alive = [an for an, _ in C]
    used, provenance = set(), []
    for _ in range(K_MAX):
        if not alive:
            break
        best, best_key = None, None
        for j in range(len(inputs)):
            if j in used:
                continue
            c = Counter(P[an][j] for an in alive)
            if kind == "UNION_BALANCED":
                key = (max(c.values()), -len(c), j)
            elif kind == "UNION_RANDOM":
                key = (random.Random(f"ho28|r|{seed}|{k_i}|{j}").random(),)
            else:
                key = (-len(c), j)
            if best_key is None or key < best_key:
                best_key, best = key, j
        used.add(best)
        provenance.append("pool" if best < len(pool) else "short")
        label = true_fn(inputs[best])
        alive = [an for an in alive if P[an][best] == label]
    return provenance


def main():
    t0 = time.perf_counter()
    short = _short_inputs()
    rows = []
    for seed in _paired_seeds():
        for k_i in range(2):
            C, true_fn, s, ki = _task(seed, k_i)
            if not C:
                continue
            pool = _probe_pool(random.Random(f"ho24|p|{seed}|{k_i}"))
            union = pool + short
            ground = [x for x, _ in _ground(random.Random(f"ho24|g|{seed}|{k_i}"), true_fn)]
            fresh = _fresh_inputs(random.Random(f"ho38|f|{seed}|{k_i}"))
            seen, fresh_pairs = set(), []
            for x in fresh:
                t = tuple(x)
                if t in seen:
                    continue
                seen.add(t)
                try:
                    fresh_pairs.append((x, true_fn(x)))
                except Exception:
                    pass
            truth_fresh = {an: _matches(f, fresh_pairs) for an, f in C}
            base_over = sum(1 for an, _ in C if not truth_fresh[an]) / len(C)
            if base_over <= THRESH:
                continue  # informative under the held-out metric
            for kind in ("FIXED", "UNION_BALANCED", "UNION_MAXDIST", "UNION_RANDOM"):
                prov = _trace(C, true_fn, pool, union, kind, seed, k_i)
                rows.append({"seed": seed, "k_i": k_i, "kind": kind,
                             "provenance": prov,
                             "short_count_first3": sum(1 for p in prov[:3] if p == "short"),
                             "short_frac": (sum(1 for p in prov if p == "short") / len(prov)) if prov else 0.0})
    wall = round(time.perf_counter() - t0, 2)

    bal = [r for r in rows if r["kind"] == "UNION_BALANCED"]
    fix = [r for r in rows if r["kind"] == "FIXED"]
    md = [r for r in rows if r["kind"] == "UNION_MAXDIST"]
    first_short = sum(1 for r in bal if r["provenance"] and r["provenance"][0] == "short") / max(1, len(bal))
    mean_short_frac = st.fmean([r["short_frac"] for r in bal]) if bal else None
    # split held-out difficulty by early short usage
    heavy = [r for r in bal if r["short_count_first3"] >= 2]
    light = [r for r in bal if r["short_count_first3"] < 2]
    add = {
        "schema": "cain42.rsi_ho38.addendum.provenance.v1",
        "class": "EXPLORATORY / POST-HOC",
        "status_line": STATUS,
        "study_id": "RSI-HO-38-ADDENDUM-PROVENANCE",
        "wall_seconds": wall,
        "n_tasks_scored": len(bal),
        "balanced_first_witness_is_short_rate": round(first_short, 6),
        "balanced_mean_short_fraction": round(mean_short_frac, 6) if mean_short_frac is not None else None,
        "maxdist_mean_short_fraction": round(st.fmean([r["short_frac"] for r in md]), 6) if md else None,
        "random_mean_short_fraction": round(st.fmean([r["short_frac"] for r in rows if r["kind"] == "UNION_RANDOM"]), 6),
        "fixed_mean_short_fraction": 0.0,
        "heavy_vs_light_note": "n per group is reported; groups are not a preregistered contrast",
        "heavy_n": len(heavy), "light_n": len(light),
        "heavy_mean_short_frac": round(st.fmean([r["short_frac"] for r in heavy]), 6) if heavy else None,
        "light_mean_short_frac": round(st.fmean([r["short_frac"] for r in light]), 6) if light else None,
        "interpretation": (
            "If balanced_first_witness_is_short_rate is high and mean_short_fraction exceeds the "
            "share of short inputs in the union space (155/203 = 0.764), the acquisition is "
            "PREFERENTIALLY choosing the short distribution, supporting H_probe over H_order."
        ),
        "union_short_share": round(len(short) / (len(short) + 48), 6),
        "rows": rows,
    }
    (OUT / "RSI_HO38_ADDENDUM_PROVENANCE.json").write_text(json.dumps(add, indent=1) + "\n")
    print(json.dumps({k: v for k, v in add.items() if k != "rows"}, indent=1))


if __name__ == "__main__":
    main()

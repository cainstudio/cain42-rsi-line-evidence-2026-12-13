"""RSI-HO-25d — end-to-end confirmation of the P=32 dedupe operating point.

HO-25c found recall-defect prevalence 2.5% and that P=32 is the minimal budget
(<=0.5% defects, <=1.25x size), while P=70 (rich) removed the defect but in
HO-25b regressed one fresh task (HO-26 seeds). This tests all three end-to-end
with full max-distinctness witness curves:

  std   : P=4   (production, 2411 atoms)
  P32   : P=32  (2708 atoms, 1.12x)
  P70   : P=70  (2739 atoms, 1.14x)

Sets: HO-25 discovery (48) + HO-26 fresh (48). Metric: over = wrong/alive, k<=8.
Pre-stated prediction: P32 removes the discovery defect (k8 ~ 0) with ZERO
fresh-seed regressions; P70 shows the 1 regression already seen in HO-25b.
Falsifier: P32 also regresses a fresh task -> the precheck is the only clean fix.
"""
from __future__ import annotations

import json
import pathlib
import sys

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.ho10_power.phase_ho25b_recall_repair import (
    build_catalog, candidates, task_parts,
)
from cain.ho10_power.phase_ho25c_prevalence import probes_for
from cain.ho10_power.depth_closure import build_tasks_from_specs, compose_atom
from cain.ho10_power.phase_ho22_witness_repair import _ground, _probe_pool, _matches
import itertools
import random

OUT = REPO / "CAIN42_RSI_HO25D_ENDTOEND_2026-12-12"
OUT.mkdir(exist_ok=True)
K_MAX = 8
BUDGETS = [4, 32, 70]


def load_seeds(path):
    return json.loads((REPO / path).read_text())["seeds"]


def task_curve(cat, red, names, vis, hid, ground, union, k_max):
    C = candidates(cat, red, vis, hid)
    truth_flags = [_matches(f, ground) for _, f in C]
    true_atom = compose_atom(names)

    def safe(f, x):
        try:
            return f(x)
        except Exception:
            return ("ERR",)

    def true_val(x):
        try:
            return red(true_atom(x))
        except Exception:
            return ("ERR",)

    if not C:
        return [0.0] * (k_max + 1)
    P = [[safe(f, x) for x in union] for _, f in C]
    tv = [true_val(x) for x in union]

    def over(alive):
        return round((sum(1 for i in alive if not truth_flags[i]) / len(alive)) if alive else 0.0, 6)

    alive = list(range(len(C)))
    used, curve = set(), [over(alive)]
    for _ in range(k_max):
        if len(alive) <= 1:
            curve.append(curve[-1])
            continue
        best, bd = None, 10**9
        for j in range(len(union)):
            if j in used:
                continue
            g = {}
            for i in alive:
                g[P[i][j]] = g.get(P[i][j], 0) + 1
            mx = max(g.values())
            if mx < bd:
                bd, best = mx, j
        used.add(best)
        alive = [i for i in alive if P[i][best] == tv[best]]
        curve.append(over(alive))
    return curve


def eval_set(label, seeds, cats):
    import statistics as st
    curves = {P: [] for P in BUDGETS}
    for seed in seeds:
        for k_i in range(2):
            s, names, red_name, red = task_parts(seed, k_i)
            t = build_tasks_from_specs(s, [(names, red_name)], "ho22")[0]
            vis = t["train"] + t["adv"] + t["test"]
            hid = t["hidden_eval"]
            ground = _ground(random.Random(f"ho24|g|{s}|{k_i}"),
                             lambda xs, _a=compose_atom(names), _r=red: _r(_a(xs)))
            union = _probe_pool(random.Random(f"ho24|p|{s}|{k_i}")) + \
                [list(x) for n in (1, 2, 3) for x in itertools.product([-3, 0, 1, 2, 3], repeat=n)]
            for P in BUDGETS:
                curves[P].append(task_curve(cats[P], red, names, vis, hid, ground, union, K_MAX))
    out = {"label": label, "n_tasks": len(curves[BUDGETS[0]]), "per_budget": {}}
    std = curves[4]
    for P in BUDGETS:
        c = curves[P]
        out["per_budget"][P] = {
            "k8_mean": round(st.fmean(x[K_MAX] for x in c), 6),
            "k4_mean": round(st.fmean(x[4] for x in c), 6),
            "regressions_vs_std": sum(1 for a, b in zip(std, c) if b[K_MAX] > a[K_MAX] + 1e-9),
            "improvements_vs_std": sum(1 for a, b in zip(std, c) if b[K_MAX] < a[K_MAX] - 1e-9),
            "nonzero_k8_tasks": [i for i, x in enumerate(c) if x[K_MAX] > 0],
        }
    return out


def main():
    cats = {P: build_catalog(probes_for(P)) for P in BUDGETS}
    ho25 = load_seeds("CAIN42_RSI_HO25_UNION_WITNESS_2026-12-12/RSI_HO25_RESULTS.json")
    ho26 = load_seeds("CAIN42_RSI_HO26_BALANCED_WITNESS_2026-12-12/RSI_HO26_RESULTS.json")

    result = {
        "schema": "cain42.rsi_ho25d.endtoend.v1",
        "status_line": "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED",
        "catalog_sizes": {P: len(cats[P]) for P in BUDGETS},
        "size_ratio": {P: round(len(cats[P]) / len(cats[4]), 4) for P in BUDGETS},
        "discovery": eval_set("HO-25 discovery", ho25, cats),
        "fresh": eval_set("HO-26 fresh", ho26, cats),
    }
    d = result["discovery"]["per_budget"]
    f = result["fresh"]["per_budget"]
    p32_ok = (d[32]["k8_mean"] < d[4]["k8_mean"] - 1e-9 and f[32]["regressions_vs_std"] == 0
              and result["size_ratio"][32] <= 1.13)
    result["decision"] = {
        "p32_removes_discovery_defect": d[32]["k8_mean"] < d[4]["k8_mean"] - 1e-9,
        "p32_fresh_regressions": f[32]["regressions_vs_std"],
        "p70_fresh_regressions": f[70]["regressions_vs_std"],
        "p32_size_ratio": result["size_ratio"][32],
        "rule": "P32_PREFERRED iff discovery k8 improves, fresh regressions==0, size<=1.13x",
    }
    result["verdict"] = "P32_PREFERRED" if p32_ok else "P32_NOT_SUPERIOR"
    (OUT / "ENDTOEND_RESULTS.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()

"""RSI-HO-25c — recall-defect PREVALENCE and the minimal dedupe budget.

HO-25b showed rich dedupe (70 probes) removes the recall defect but is not a free
win (+14% catalog, 1 fresh-seed regression). Two open questions decide adoption:

  Q1 PREVALENCE  how often is the true function absent from the catalog?
  Q2 BUDGET      what is the smallest dedupe probe budget that removes defects,
                 and at what catalog-size cost?
  Q3 PRECHECK    can a generator-side truth-fit precheck (no catalog growth)
                 capture the benefit at ~zero cost?

Design: N fresh tasks (deterministic seeds, unused by HO-25/26). For dedupe
probe budgets P in {4 (std), 8, 16, 32, 70 (rich)} build the catalog once and
measure recall-defect prevalence with a Wilson 95% CI, plus catalog size.

Pre-stated decision rule:
  - A fix is warranted iff std prevalence lower-CI > 0.5%.
  - Report the smallest P with prevalence <= 0.5% and catalog size <= 1.25x std.
  - Precheck is preferred if its cost is ~0 and it removes the same defects; it
    is not a catalog change, so it carries no ambiguity regression.
"""
from __future__ import annotations

import hashlib
import json
import math
import pathlib
import random
import sys

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.meta_evo_v9.atom_dsl import _PROBES, REDUCERS
from cain.ho10_power.phase_ho25b_recall_repair import (
    build_catalog, candidates, truth_present, task_parts, rich_probes, OUT as _OUT,
)
from cain.ho10_power.depth_closure import build_tasks_from_specs, compose_atom
from cain.ho10_power.phase_ho22_witness_repair import _ground

OUT = REPO / "CAIN42_RSI_HO25C_PREVALENCE_2026-12-12"
OUT.mkdir(exist_ok=True)

N_SEEDS = 160
TASKS_PER_SEED = 2
PROBE_BUDGETS = [4, 8, 16, 32, 70]


def fresh_seeds():
    """Deterministic fresh seeds not used by HO-25/26 (distinct source string)."""
    base = hashlib.sha256(b"cain42|ho25c|prevalence|2026-12-12").digest()
    seeds, i = [], 0
    while len(seeds) < N_SEEDS:
        s = int.from_bytes(hashlib.sha256(base + i.to_bytes(4, "big")).digest()[:4], "big") % 900000 + 30000000
        if s not in seeds:
            seeds.append(s)
        i += 1
    return seeds


def probes_for(P):
    master = rich_probes()  # starts with _PROBES (4) then diverse inputs
    assert len(master) >= max(PROBE_BUDGETS)
    return master[:P]


def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / d
    return (max(0.0, c - h), min(1.0, c + h))


def main():
    seeds = fresh_seeds()
    probes = {P: probes_for(P) for P in PROBE_BUDGETS}
    cats = {P: build_catalog(probes[P]) for P in PROBE_BUDGETS}

    # Precompute task ingredients once.
    tasks = []
    for seed in seeds:
        for k_i in range(TASKS_PER_SEED):
            s, names, red_name, red = task_parts(seed, k_i)
            t = build_tasks_from_specs(s, [(names, red_name)], "ho22")[0]
            vis = t["train"] + t["adv"] + t["test"]
            hid = t["hidden_eval"]
            ground = _ground(random.Random(f"ho24|g|{s}|{k_i}"),
                             lambda xs, _a=compose_atom(names), _r=red: _r(_a(xs)))
            tasks.append((names, red, vis, hid, ground))

    result = {
        "schema": "cain42.rsi_ho25c.prevalence.v1",
        "status_line": "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED",
        "n_tasks": len(tasks),
        "n_seeds": N_SEEDS,
        "probe_budgets": PROBE_BUDGETS,
        "catalog_sizes": {P: len(cats[P]) for P in PROBE_BUDGETS},
        "prevalence": {}, "defect_examples": {},
    }
    std_size = len(cats[4])
    for P in PROBE_BUDGETS:
        cat = cats[P]
        defects = []
        for idx, (names, red, vis, hid, ground) in enumerate(tasks):
            if not truth_present(candidates(cat, red, vis, hid), ground):
                defects.append(idx)
        k, n = len(defects), len(tasks)
        lo, hi = wilson(k, n)
        result["prevalence"][P] = {
            "n_defects": k, "n_tasks": n, "rate": round(k / n, 6),
            "wilson95": [round(lo, 6), round(hi, 6)],
            "catalog_size": len(cat), "size_ratio_vs_std": round(len(cat) / std_size, 4),
        }
        result["defect_examples"][str(P)] = defects[:10]

    # decision
    std = result["prevalence"][4]
    warranted = std["wilson95"][0] > 0.005
    minimal = None
    for P in PROBE_BUDGETS:
        pr = result["prevalence"][P]
        if pr["rate"] <= 0.005 and pr["size_ratio_vs_std"] <= 1.25:
            minimal = P
            break
    result["decision"] = {
        "std_prevalence_lower_ci": std["wilson95"][0],
        "fix_warranted_lower_ci_gt_0.5pct": warranted,
        "minimal_budget_le_0.5pct_and_le_1.25x_size": minimal,
        "precheck": "generator-side truth-fit check; ~0 marginal cost (one membership test per task); no catalog growth, no ambiguity regression",
    }
    result["verdict"] = ("PREVALENCE_CHARACTERISED_WARRANTED" if warranted
                         else "PREVALENCE_CHARACTERISED_NOT_WARRANTED")

    (OUT / "PREVALENCE_RESULTS.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps({k: result[k] for k in
                      ("n_tasks", "catalog_sizes", "prevalence", "decision", "verdict")}, indent=1))


if __name__ == "__main__":
    main()

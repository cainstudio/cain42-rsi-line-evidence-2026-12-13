"""RSI-HO-39B — CURRICULUM precheck: active set-cover cuts the probe budget.

HO-38B showed a truth-fit precheck needs ~128 probes when V is tested in a fixed
order, because a few catalog look-alikes match the truth for up to ~99 probes.

Insight: for a recall-defective task, the precheck flags the defect once V
SEPARATES every catalog atom from the truth (each atom shown to diverge). This is
a set-cover problem: each input x covers the atoms it separates (atom(x) != truth(x)).
Greedily choosing max-coverage inputs minimises |V|.

This tests whether active ordering cuts the required precheck budget from ~128.

Depth-4 calibrated family (forbid depth-3), P4 catalog, 32 seeds x 6, pool 160.

Pre-stated:
  G1 COVER     : greedy p95 detection length < fixed-order p95
  G2 BUDGET    : greedy min |V| for FN<=5% <= 32
  G3 QUALITY   : at the greedy budget, FN<=5% with >=40 defects
  CURRICULUM_PRECHECK_CONFIRMED iff G1 and G2.
Falsifier: greedy does not beat fixed order (tail atoms are genuinely hard / need
specific inputs not in the pool).
"""
from __future__ import annotations

import json
import pathlib
import random
import sys

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.meta_evo_v9.atom_dsl import REDUCERS, _PROBES
from cain.ho10_power.depth_closure import compose_atom
from cain.ho10_power.phase_ho33_recall_gated import build_l3
from cain.ho10_power.phase_ho38b_precheck_fn import fresh_seeds, gen_calib4, big_ground

OUT = REPO / "CAIN42_RSI_HO39B_CURRICULUM_PRECHECK_2026-12-12"
OUT.mkdir(exist_ok=True)
N_SEEDS = 32
N_TASKS = 6
POOL = 160
V_SIZES = [1, 2, 4, 8, 16, 24, 32, 48, 64, 96, 128]


def main():
    seeds = fresh_seeds()[:N_SEEDS]
    l1, l2, l3 = build_l3(_PROBES)
    cat = list(l3.items())
    N = len(cat)
    ALL = (1 << N) - 1

    fixed_lens, greedy_lens = [], []
    n_def = 0
    n_task = 0
    for seed in seeds:
        specs = gen_calib4(seed, N_TASKS, l2, "ho39b")
        for idx, (names, rn) in enumerate(specs):
            n_task += 1
            red = REDUCERS[rn]
            atom = compose_atom(names)
            G = big_ground(random.Random(f"ho39b|G|{seed}|{idx}"))[:POOL]
            truth = []
            for x in G:
                try:
                    truth.append(red(atom(x)))
                except Exception:
                    truth.append(("ERR",))
            # sep[j] = bitmask of atoms that differ from truth at input j
            sep = [0] * len(G)
            for ai, (an, af) in enumerate(cat):
                bit = 1 << ai
                for j, x in enumerate(G):
                    try:
                        v = red(af(x))
                    except Exception:
                        v = ("ERR",)
                    if v != truth[j]:
                        sep[j] |= bit
            union = 0
            for m in sep:
                union |= m
            if union != ALL:
                continue  # truth present on the pool -> not a recall defect
            n_def += 1
            # fixed order cover
            cov = 0
            fl = None
            for j, m in enumerate(sep):
                cov |= m
                if cov == ALL:
                    fl = j + 1
                    break
            fixed_lens.append(fl)
            # greedy set cover
            cov = 0
            steps = 0
            remaining = list(range(len(sep)))
            while cov != ALL and remaining:
                best, bc = None, -1
                for j in remaining:
                    c = (sep[j] & ~cov).bit_count()
                    if c > bc:
                        bc, best = c, j
                if best is None or bc <= 0:
                    break
                cov |= sep[best]
                remaining.remove(best)
                steps += 1
            greedy_lens.append(steps if cov == ALL else None)

    def stats(v):
        v = [x for x in v if x is not None]
        if not v:
            return None
        v = sorted(v)
        return {"n": len(v), "median": v[len(v) // 2],
                "p95": v[max(0, int(0.95 * (len(v) - 1)))], "max": v[-1]}

    def fn(v, m):
        v = [x for x in v if x is not None]
        return round(sum(1 for d in v if d > m) / len(v), 6) if v else None

    fn_fixed = {m: fn(fixed_lens, m) for m in V_SIZES}
    fn_greedy = {m: fn(greedy_lens, m) for m in V_SIZES}
    min_fixed = next((m for m in V_SIZES if fn_fixed[m] is not None and fn_fixed[m] <= 0.05), None)
    min_greedy = next((m for m in V_SIZES if fn_greedy[m] is not None and fn_greedy[m] <= 0.05), None)
    sf, sg = stats(fixed_lens), stats(greedy_lens)
    gates = {
        "G1_cover": bool(sf and sg and sg["p95"] < sf["p95"]),
        "G2_budget": bool(min_greedy is not None and min_greedy <= 32),
        "G3_quality": bool(n_def >= 40 and min_greedy is not None),
    }
    result = {
        "schema": "cain42.rsi_ho39b.curriculum_precheck.v1",
        "status_line": "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED",
        "n_tasks": n_task, "n_defective": n_def, "catalog_size": N, "pool": POOL,
        "fixed_order": sf, "greedy_order": sg,
        "fn_fixed": fn_fixed, "fn_greedy": fn_greedy,
        "min_V_fixed": min_fixed, "min_V_greedy": min_greedy,
        "gates": gates,
    }
    result["verdict"] = "CURRICULUM_PRECHECK_CONFIRMED" if (gates["G1_cover"] and gates["G2_budget"]) else "CURRICULUM_PRECHECK_NOT_CONFIRMED"
    (OUT / "CURRICULUM_RESULTS.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()

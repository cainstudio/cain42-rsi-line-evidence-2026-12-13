"""RSI-HO-40B — POWERED active precheck: >=80 defects, tight FN bound, cost vs P32.

HO-39B showed greedy set-cover detects defects in <=4 probes on 24 defects
(underpowered). This repeats with ~432 tasks (>=80 defects expected) so that a
zero-miss at |V|=4 gives a rule-of-three 95% upper bound 3/ndef <= 5%. Also reports
the selector compute (~pool x catalog per task) versus P32's catalog cost.

Depth-4 calibrated family (forbid depth-3), P4 catalog, 72 seeds x 6, pool 128.

Pre-stated:
  H1 POWER : ndef >= 80
  H2 TAIL  : greedy max detection length <= 8
  H3 BOUND : FN@greedy min-V == 0 and 3/ndef <= 0.05
  ACTIVE_PRECHECK_POWERED iff H1 and H2 and H3.
Falsifier: greedy max detection length > 8 (the tail is real).
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import random
import sys

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.meta_evo_v9.atom_dsl import REDUCERS, _PROBES
from cain.ho10_power.depth_closure import compose_atom
from cain.ho10_power.phase_ho33_recall_gated import build_l3
from cain.ho10_power.phase_ho38b_precheck_fn import gen_calib4, big_ground

OUT = REPO / "CAIN42_RSI_HO40B_POWERED_PRECHECK_2026-12-12"
OUT.mkdir(exist_ok=True)
N_SEEDS = 72
N_TASKS = 6
POOL = 128
V_SIZES = [1, 2, 3, 4, 6, 8, 12, 16, 32, 64]


def fresh_seeds():
    base = hashlib.sha256(b"cain42|ho40b|powered|2026-12-12").digest()
    seeds, i = [], 0
    while len(seeds) < N_SEEDS:
        s = int.from_bytes(hashlib.sha256(base + i.to_bytes(4, "big")).digest()[:4], "big") % 900000 + 90000000
        if s not in seeds:
            seeds.append(s)
        i += 1
    return seeds


def main():
    seeds = fresh_seeds()
    l1, l2, l3 = build_l3(_PROBES)
    cat = list(l3.items())
    N = len(cat)
    ALL = (1 << N) - 1

    fixed_lens, greedy_lens = [], []
    n_def = n_task = 0
    for seed in seeds:
        specs = gen_calib4(seed, N_TASKS, l2, "ho40b")
        for idx, (names, rn) in enumerate(specs):
            n_task += 1
            red = REDUCERS[rn]
            atom = compose_atom(names)
            G = big_ground(random.Random(f"ho40b|G|{seed}|{idx}"))[:POOL]
            truth = []
            for x in G:
                try:
                    truth.append(red(atom(x)))
                except Exception:
                    truth.append(("ERR",))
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
                continue
            n_def += 1
            cov = 0
            fl = None
            for j, m in enumerate(sep):
                cov |= m
                if cov == ALL:
                    fl = j + 1
                    break
            fixed_lens.append(fl)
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
        return {"n": len(v), "median": v[len(v) // 2], "p95": v[max(0, int(0.95 * (len(v) - 1)))], "max": v[-1]}

    def fn(v, m):
        v = [x for x in v if x is not None]
        return round(sum(1 for d in v if d > m) / len(v), 6) if v else None

    fn_g = {m: fn(greedy_lens, m) for m in V_SIZES}
    fn_f = {m: fn(fixed_lens, m) for m in V_SIZES}
    min_g = next((m for m in V_SIZES if fn_g[m] is not None and fn_g[m] == 0.0), None)
    min_f = next((m for m in V_SIZES if fn_f[m] is not None and fn_f[m] <= 0.05), None)
    upper3 = round(3 / n_def, 6) if n_def else None
    sg, sf = stats(greedy_lens), stats(fixed_lens)
    gates = {
        "H1_power": n_def >= 80,
        "H2_tail": bool(sg and sg["max"] <= 8),
        "H3_bound": bool(min_g is not None and upper3 is not None and upper3 <= 0.05),
    }
    selector_evals = n_task * POOL * N
    result = {
        "schema": "cain42.rsi_ho40b.powered_precheck.v1",
        "status_line": "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED",
        "n_tasks": n_task, "n_defective": n_def, "defect_rate": round(n_def / n_task, 6),
        "catalog_size_P4": N, "pool": POOL,
        "fixed_order": sf, "greedy_order": sg,
        "fn_greedy": fn_g, "fn_fixed": fn_f,
        "min_V_greedy_zero_miss": min_g, "min_V_fixed_le5pct": min_f,
        "rule_of_three_upper_bound": upper3,
        "cost": {
            "selector_evals_total": selector_evals,
            "selector_evals_per_task": POOL * N,
            "labelled_probes_per_task": min_g,
            "P32_catalog_size": None,  # filled below if available
        },
        "gates": gates,
    }
    # P32 catalog size for cost comparison
    try:
        from cain.ho10_power.phase_ho25b_recall_repair import build_catalog
        from cain.ho10_power.phase_ho25c_prevalence import probes_for
        result["cost"]["P32_catalog_size"] = len(build_catalog(probes_for(32)))
    except Exception:
        pass
    result["verdict"] = "ACTIVE_PRECHECK_POWERED" if all(gates.values()) else "ACTIVE_PRECHECK_NOT_POWERED"
    (OUT / "POWERED_PRECHECK_RESULTS.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()

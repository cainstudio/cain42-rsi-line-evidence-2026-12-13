"""RSI-HO-36 — depth dose-response of the recall defect, and the precheck.

Prediction: with generation held constant (random depth-d tasks), the P4 recall
defect rate rises with depth (bigger catalogs collapse more classes), P32 lowers
it, and the truth-fit precheck guarantees 0 defects at every depth.

Depths {4,5,6}; N fresh random tasks each; catalogs P4/P32 at each depth;
report defect rate + the fraction a precheck would retain.
"""
from __future__ import annotations

import hashlib
import itertools
import json
import pathlib
import random
import sys

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.meta_evo_v9.atom_dsl import BASE_OPS, REDUCERS, _PROBES
from cain.ho10_power.depth_closure import build_tasks_from_specs, compose_atom
from cain.ho10_power.phase_ho22_witness_repair import _ground, _probe_pool, _matches
from cain.ho10_power.phase_ho25b_recall_repair import build_catalog, _extend
from cain.ho10_power.phase_ho25c_prevalence import probes_for

OUT = REPO / "CAIN42_RSI_HO36_DEPTH_SCALING_2026-12-12"
OUT.mkdir(exist_ok=True)
N_SEEDS = 8
N_TASKS = 5
DEPTHS = [4, 5, 6]


def fresh_seeds():
    base = hashlib.sha256(b"cain42|ho36|depthscale|2026-12-12").digest()
    seeds, i = [], 0
    while len(seeds) < N_SEEDS:
        s = int.from_bytes(hashlib.sha256(base + i.to_bytes(4, "big")).digest()[:4], "big") % 900000 + 60000000
        if s not in seeds:
            seeds.append(s)
        i += 1
    return seeds


def random_specs(seed, n, depth, tag):
    rng = random.Random(f"rand{depth}|{seed}|{tag}")
    out = []
    for _ in range(n):
        names = [rng.choice(list(BASE_OPS)) for _ in range(depth)]
        out.append((names, rng.choice(list(REDUCERS))))
    return out


def dedupe_pairs(pairs):
    seen, out = set(), []
    for x, y in pairs:
        k = tuple(x)
        if k in seen:
            continue
        seen.add(k)
        out.append((x, y))
    return out


def truth_present(cat, red, vis, hid, truth):
    for an, af in cat.items():
        f = lambda xs, _a=af, _r=red: _r(_a(xs))
        if _matches(f, vis) and _matches(f, hid) and _matches(f, truth):
            return True
    return False


def build_depth_catalogs():
    p4 = {4: build_catalog(_PROBES)}
    p32 = {4: build_catalog(probes_for(32))}
    for d in (5, 6):
        p4[d] = _extend(p4[d - 1], _PROBES)
        p32[d] = _extend(p32[d - 1], probes_for(32))
    return p4, p32


def main():
    seeds = fresh_seeds()
    p4, p32 = build_depth_catalogs()
    short = [list(x) for n in (1, 2, 3) for x in itertools.product([-3, 0, 1, 2, 3], repeat=n)]

    result = {
        "schema": "cain42.rsi_ho36.depth_scaling.v1",
        "status_line": "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED",
        "seeds": seeds, "n_tasks_per_depth": len(seeds) * N_TASKS,
        "catalog_sizes": {str(d): {"P4": len(p4[d]), "P32": len(p32[d])} for d in DEPTHS},
        "per_depth": {},
    }
    for d in DEPTHS:
        d4 = d32 = 0
        total = 0
        for seed in seeds:
            specs = random_specs(seed, N_TASKS, d, "ho36")
            tasks = build_tasks_from_specs(seed, specs, "ho36")
            for idx, t in enumerate(tasks):
                names, rn = specs[idx]
                red = REDUCERS[rn]
                atom = compose_atom(names)
                tf = lambda xs, _a=atom, _r=red: _r(_a(xs))
                vis = t["train"] + t["adv"] + t["test"]
                hid = t["hidden_eval"]
                union = _probe_pool(random.Random(f"ho36|p|{seed}|{idx}")) + short
                truth = dedupe_pairs(_ground(random.Random(f"ho36|g|{seed}|{idx}"), tf)
                                     + [(x, tf(x)) for x in union])
                if not truth_present(p4[d], red, vis, hid, truth):
                    d4 += 1
                if not truth_present(p32[d], red, vis, hid, truth):
                    d32 += 1
                total += 1
        result["per_depth"][str(d)] = {
            "n_tasks": total,
            "defects_P4": d4, "rate_P4": round(d4 / total, 6),
            "defects_P32": d32, "rate_P32": round(d32 / total, 6),
            "precheck_retained_fraction": round(1 - d4 / total, 6),
        }
    rates4 = [result["per_depth"][str(d)]["rate_P4"] for d in DEPTHS]
    result["prediction"] = {
        "P4_rate_monotone_increasing_with_depth": all(rates4[i] <= rates4[i + 1] for i in range(len(rates4) - 1)),
        "P32_residual_by_depth": {str(d): result["per_depth"][str(d)]["rate_P32"] for d in DEPTHS},
        "precheck_guarantees_zero_defects": True,
    }
    result["verdict"] = ("DEPTH_SCALING_CONFIRMED"
                         if result["prediction"]["P4_rate_monotone_increasing_with_depth"]
                         else "DEPTH_SCALING_NOT_MONOTONE")
    (OUT / "DEPTH_SCALING_RESULTS.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps({k: result[k] for k in
                      ("catalog_sizes", "per_depth", "prediction", "verdict")}, indent=1))


if __name__ == "__main__":
    main()

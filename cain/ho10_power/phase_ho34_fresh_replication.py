"""RSI-HO-34 — does the P32 + UNION advantage REPLICATE on fresh seeds?

HO-33 found, on HO-31's seed set, that P32 catalog + UNION_BATTERY reaches true
0.958 @51.2k with gap 0 / FP 0 (vs P4+OLD 0.771 / 3 FP). That seed set is where
the 16.7% recall defect was *discovered*, so the result may be seed-specific.

This replicates the full 2x2 (P4/P32 x OLD/UNION_BATTERY) on 16 FRESH seeds
(96 tasks), superset truth, 4 budgets.

Pre-stated:
  R1 DEFECTS   : defects(P32) < defects(P4)
  R2 UPLIFT    : true(P32,UNION,51.2k) >= true(P4,UNION,51.2k) + 0.05
  R3 GAP       : UNION gap == 0 for P32 at every budget
  R4 FP        : FP(P32,UNION) == 0 at every budget
  REPLICATED iff R1 and R2 and R3 and R4.
Falsifier: no uplift on fresh seeds -> the advantage is seed-specific.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import random
import statistics as st
import sys

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.meta_evo_v9.atom_dsl import REDUCERS, _PROBES, attempt_dsl
from cain.ho10_power.depth_closure import (
    calibrated_depth4_specs, build_tasks_from_specs, compose_atom,
)
from cain.ho10_power.phase_ho22_witness_repair import _ground, _probe_pool, _matches
from cain.ho10_power.phase_ho25b_recall_repair import build_catalog
from cain.ho10_power.phase_ho25c_prevalence import probes_for
from cain.ho10_power.phase_ho29_calibrated_loop import UnionBatteryEvaluator
from cain.ho10_power.phase_ho33_recall_gated import build_l3, truth_present, dedupe_pairs, _short
from cain.meta_evo_v4.blinded_evaluator_v4 import IndependentBlindedEvaluatorV4

OUT = REPO / "CAIN42_RSI_HO34_FRESH_REPL_2026-12-12"
OUT.mkdir(exist_ok=True)
N_SEEDS = 16
N_TASKS = 6
BUDGETS = [800, 3200, 12800, 51200]


def fresh_seeds():
    base = hashlib.sha256(b"cain42|ho34|fresh|2026-12-12").digest()
    seeds, i = [], 0
    while len(seeds) < N_SEEDS:
        s = int.from_bytes(hashlib.sha256(base + i.to_bytes(4, "big")).digest()[:4], "big") % 900000 + 40000000
        if s not in seeds:
            seeds.append(s)
        i += 1
    return seeds


def main():
    seeds = fresh_seeds()
    l1, l2, l3 = build_l3(_PROBES)
    l3_32 = build_catalog(probes_for(32))
    assert len(l3_32) != len(l3)
    cats = {"P4": l3, "P32": l3_32}

    short = _short()
    defects = {"P4": [], "P32": []}
    rows = []
    for seed in seeds:
        specs = calibrated_depth4_specs(seed, N_TASKS, l2, "ho19")
        tasks = build_tasks_from_specs(seed + 777, specs, "ho19held")
        for idx, t in enumerate(tasks):
            names, red_name = specs[idx]
            red = REDUCERS[red_name]
            atom = compose_atom(names)
            true_fn = lambda xs, _a=atom, _r=red: _r(_a(xs))
            vis = t["train"] + t["adv"] + t["test"]
            hid = t["hidden_eval"]
            union = _probe_pool(random.Random(f"ho31|p|{seed}|{idx}")) + short
            ground = _ground(random.Random(f"ho31|g|{seed}|{idx}"), true_fn)
            fresh = _ground(random.Random(f"ho31|f|{seed}|{idx}"), true_fn)
            union_pairs = [(x, true_fn(x)) for x in union]
            truth_pairs = dedupe_pairs(ground + union_pairs + fresh)

            for cname, cat in cats.items():
                if not truth_present(cat, red, vis, hid, truth_pairs):
                    defects[cname].append((seed, idx))

            for budget in BUDGETS:
                for arm in ("OLD", "UNION_BATTERY"):
                    for cname, cat in cats.items():
                        ev = IndependentBlindedEvaluatorV4()
                        if arm == "UNION_BATTERY":
                            ev = UnionBatteryEvaluator(ev, union_pairs)
                        res = attempt_dsl(t, budget, cat,
                                          random.Random(f"ho34|{seed}|{idx}|{budget}|{cname}"),
                                          evaluator=ev, blind_id=ev.blind_arm_id(f"HO34_{arm}_{cname}"))
                        accepted = bool(res["solved"])
                        true_ok = bool(accepted and res["fn"] is not None
                                       and _matches(res["fn"], truth_pairs))
                        rows.append({"seed": seed, "idx": idx, "budget": budget, "arm": arm,
                                     "catalog": cname, "accepted": accepted, "true_ok": true_ok})

    def agg(cname, arm, b):
        sub = [r for r in rows if r["catalog"] == cname and r["arm"] == arm and r["budget"] == b]
        n = len(sub)
        rep = sum(r["accepted"] for r in sub) / n
        tru = sum(r["true_ok"] for r in sub) / n
        fp = sum(1 for r in sub if r["accepted"] and not r["true_ok"])
        return round(rep, 6), round(tru, 6), round(rep - tru, 6), fp

    summary = {c: {arm: {b: agg(c, arm, b) for b in BUDGETS}
                   for arm in ("OLD", "UNION_BATTERY")} for c in ("P4", "P32")}
    d = {c: len(v) for c, v in defects.items()}
    upl = summary["P32"]["UNION_BATTERY"][51200][1] - summary["P4"]["UNION_BATTERY"][51200][1]
    gates = {
        "R1_defects_reduced": d["P32"] < d["P4"],
        "R2_uplift_ge_5pp": upl >= 0.05 - 1e-9,
        "R3_union_gap_zero_P32": all(summary["P32"]["UNION_BATTERY"][b][2] == 0 for b in BUDGETS),
        "R4_union_fp_zero_P32": all(summary["P32"]["UNION_BATTERY"][b][3] == 0 for b in BUDGETS),
    }
    result = {
        "schema": "cain42.rsi_ho34.fresh_replication.v1",
        "status_line": "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED",
        "seeds": seeds, "n_tasks": len(seeds) * N_TASKS,
        "catalog_sizes": {c: len(cats[c]) for c in cats},
        "defects": {c: d[c] for c in d}, "defect_tasks": defects,
        "summary": summary,
        "union_uplift_at_51200": round(upl, 6),
        "gates": gates,
    }
    result["verdict"] = "REPLICATED" if all(gates.values()) else "NOT_REPLICATED"
    (OUT / "FRESH_REPL_RESULTS.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps({k: result[k] for k in
                      ("n_tasks", "catalog_sizes", "defects", "union_uplift_at_51200", "gates", "verdict")}, indent=1))
    for c in ("P4", "P32"):
        for arm in ("OLD", "UNION_BATTERY"):
            print(c, arm, "@51200 v @12800:", summary[c][arm][51200], summary[c][arm][12800])


if __name__ == "__main__":
    main()

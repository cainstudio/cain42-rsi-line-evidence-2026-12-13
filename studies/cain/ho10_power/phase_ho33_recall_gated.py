"""RSI-HO-33 — recall-gating the hardest family: does P=32 dedupe fix the
16.7% recall-defect rate on the calibrated depth-4 family?

HO-31's audit found 8/48 truths absent from the P=4 depth-4 catalog; HO-32
repaired the truth PROBES but used the same P=4 catalog and the same 48 tasks,
so those 8 unsolvable tasks still cap capability. This applies the HO-25d
operating point (P=32 dedupe) to that family and measures, under HO-32's
superset truth (ground ∪ battery ∪ fresh):

  - recall defects under P=4 vs P=32
  - reported / true / gap per budget, both arms, both catalogs
  - false accepts (accepted but not true)

Pre-stated:
  D1 DEFECTS   : defects(P=32) < defects(P=4)  (expect 8 -> 0)
  D2 CAPABILITY : true(P=32) @51200 > true(P=4) @51200
  D3 GAP       : UNION gap == 0 at every budget under P=32
  D4 FP        : false accepts(P=32) <= false accepts(P=4) at every budget
  P32_GATES_HARD_FAMILY iff D1 and D2 and D3 and D4.
Falsifier: P=32 fails to remove the hard-family defects or adds false accepts.
"""
from __future__ import annotations

import json
import pathlib
import random
import sys

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

import cain.meta_evo_v9.atom_dsl as A
from cain.meta_evo_v9.atom_dsl import BASE_OPS, REDUCERS, _PROBES, attempt_dsl
from cain.ho10_power.depth_closure import (
    calibrated_depth4_specs, build_tasks_from_specs, compose_atom, extend,
)
from cain.ho10_power.phase_ho22_witness_repair import _ground, _probe_pool, _matches
from cain.ho10_power.phase_ho25b_recall_repair import build_catalog
from cain.ho10_power.phase_ho29_calibrated_loop import UnionBatteryEvaluator
from cain.ho10_power.phase_ho25c_prevalence import probes_for
from cain.meta_evo_v4.blinded_evaluator_v4 import IndependentBlindedEvaluatorV4

OUT = REPO / "CAIN42_RSI_HO33_RECALL_GATED_2026-12-12"
OUT.mkdir(exist_ok=True)
N_TASKS = 6
BUDGETS = [800, 3200, 12800, 51200]


def build_l3(probes):
    old = A._PROBES
    A._PROBES = probes
    try:
        l1 = A.build_atom_catalog(depth=2)
    finally:
        A._PROBES = old
    l2, _ = extend(l1, BASE_OPS)
    l3, _ = extend(l2, BASE_OPS)
    return l1, l2, l3


def _short():
    import itertools
    return [list(t) for n in (1, 2, 3) for t in itertools.product([-3, 0, 1, 2, 3], repeat=n)]


def dedupe_pairs(pairs):
    seen, out = set(), []
    for x, y in pairs:
        k = tuple(x)
        if k in seen:
            continue
        seen.add(k)
        out.append((x, y))
    return out


def truth_present(cat, red, vis, hid, truth_pairs):
    for an, af in cat.items():
        f = lambda xs, _a=af, _r=red: _r(_a(xs))
        if _matches(f, vis) and _matches(f, hid) and _matches(f, truth_pairs):
            return True
    return False


def main():
    prereg = json.loads((REPO / "CAIN42_RSI_HO31_CALIBRATION_CURVE_2026-12-12"
                         / "RSI_HO31_PREREGISTRATION.json").read_text())
    seeds = prereg["seeds"]

    l1, l2, l3 = build_l3(_PROBES)
    l3_32 = build_catalog(probes_for(32))  # explicit-probe dedupe at every level
    assert len(l3_32) != len(l3), "P32 catalog collapsed to P4 size"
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
                                          random.Random(f"ho33|{seed}|{idx}|{budget}|{cname}"),
                                          evaluator=ev, blind_id=ev.blind_arm_id(f"HO33_{arm}_{cname}"))
                        accepted = bool(res["solved"])
                        true_ok = bool(accepted and res["fn"] is not None
                                       and _matches(res["fn"], truth_pairs))
                        rows.append({"seed": seed, "idx": idx, "budget": budget, "arm": arm,
                                     "catalog": cname, "accepted": accepted, "true_ok": true_ok})

    import statistics as st

    def agg(cname, arm, b):
        sub = [r for r in rows if r["catalog"] == cname and r["arm"] == arm and r["budget"] == b]
        n = len(sub)
        rep = sum(r["accepted"] for r in sub) / n
        tru = sum(r["true_ok"] for r in sub) / n
        fp = sum(1 for r in sub if r["accepted"] and not r["true_ok"])
        return round(rep, 6), round(tru, 6), round(rep - tru, 6), fp

    summary = {}
    for cname in ("P4", "P32"):
        summary[cname] = {}
        for arm in ("OLD", "UNION_BATTERY"):
            summary[cname][arm] = {b: agg(cname, arm, b) for b in BUDGETS}

    d = {c: len(v) for c, v in defects.items()}
    old_true = {c: summary[c]["OLD"][51200][1] for c in ("P4", "P32")}
    union_gap_zero = all(summary["P32"]["UNION_BATTERY"][b][2] == 0 for b in BUDGETS)
    fp_ok = all(summary["P32"]["OLD"][b][3] <= summary["P4"]["OLD"][b][3] for b in BUDGETS) and \
        all(summary["P32"]["UNION_BATTERY"][b][3] <= summary["P4"]["UNION_BATTERY"][b][3] for b in BUDGETS)

    result = {
        "schema": "cain42.rsi_ho33.recall_gated.v1",
        "status_line": "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED",
        "catalog_sizes": {c: len(cats[c]) for c in cats},
        "defects": {c: d[c] for c in d},
        "defect_tasks": defects,
        "summary": summary,
        "gates": {
            "D1_defects_reduced": d["P32"] < d["P4"],
            "D2_capability_up_at_51200": old_true["P32"] > old_true["P4"],
            "D3_union_gap_zero_P32": union_gap_zero,
            "D4_no_extra_fp": fp_ok,
        },
        "capability_51200_OLD": old_true,
    }
    result["verdict"] = ("P32_GATES_HARD_FAMILY"
                         if all(result["gates"].values()) else "P32_NOT_CONFIRMED")
    (OUT / "RECALL_GATED_RESULTS.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps({k: result[k] for k in
                      ("catalog_sizes", "defects", "gates", "capability_51200_OLD", "verdict")}, indent=1))
    print("GAP/FP @51200:",
          "P4 OLD", summary["P4"]["OLD"][51200], "P32 OLD", summary["P32"]["OLD"][51200])
    print("UNION P32 gaps:", {b: summary["P32"]["UNION_BATTERY"][b][2] for b in BUDGETS})


if __name__ == "__main__":
    main()

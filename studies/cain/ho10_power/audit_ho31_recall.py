"""Audit: are HO-31's reported-vs-true GAP false accepts caused by catalog
recall defects (task truth absent from the solver catalog)?

HO-29/30/31 measure reported (accepted) vs true (matches the generator oracle on
140 probes). A task whose truth is absent from the depth-4 catalog is
unidentifiable: attempt_dsl may accept a look-alike -> accepted=True, true=False
-> a FALSE ACCEPT that inflates the gap. This is the same recall-defect class
found in the HO-25 audit, applied to the evaluator-calibration thread.

This is NOT HO-32 (which repairs the truth-probe coverage). It asks whether the
gap itself is partly a catalog-construction artifact.

Steps:
  1. Reproduce HO-31's 48 tasks exactly (calibrated_depth4_specs; seed+777 data).
  2. Flag each task recall-defective under the P=4 solver catalog (truth absent).
  3. Load HO-31 raw rows; find tasks with a false accept (accepted & !true_ok).
  4. Report overlap and the gap re-estimated excluding recall-defect tasks.
"""
from __future__ import annotations

import json
import pathlib
import random
import sys

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

import cain.meta_evo_v9.atom_dsl as A
from cain.meta_evo_v9.atom_dsl import BASE_OPS, REDUCERS, _PROBES
from cain.ho10_power.depth_closure import (
    calibrated_depth4_specs, build_tasks_from_specs, compose_atom, extend,
)
from cain.ho10_power.phase_ho22_witness_repair import _ground, _matches

OUT = REPO / "CAIN42_RSI_HO31_RECALL_AUDIT_2026-12-12"
OUT.mkdir(exist_ok=True)
N_TASKS = 6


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


def truth_present(l3, red, vis, hid, ground):
    for an, af in l3.items():
        f = lambda xs, _a=af, _r=red: _r(_a(xs))
        if _matches(f, vis) and _matches(f, hid) and _matches(f, ground):
            return True
    return False


def main():
    prereg = json.loads((REPO / "CAIN42_RSI_HO31_CALIBRATION_CURVE_2026-12-12"
                         / "RSI_HO31_PREREGISTRATION.json").read_text())
    seeds = prereg["seeds"]
    res = json.loads((REPO / "CAIN42_RSI_HO31_CALIBRATION_CURVE_2026-12-12"
                      / "RSI_HO31_RESULTS.json").read_text())
    rows = res.get("raw_rows") or res.get("rows")

    l1, l2, l3 = build_l3(_PROBES)

    # false accepts per (seed, idx) in OLD arm
    fa = {}
    for r in rows:
        key = (r["seed"], r["idx"])
        if r["arm"] == "OLD" and r.get("accepted") and not r.get("true_ok"):
            fa[key] = True

    flags = {}
    defects = []
    for seed in seeds:
        specs = calibrated_depth4_specs(seed, N_TASKS, l2, "ho19")
        tasks = build_tasks_from_specs(seed + 777, specs, "ho19held")
        for idx, t in enumerate(tasks):
            names, red_name = specs[idx]
            red = REDUCERS[red_name]
            atom = compose_atom(names)
            vis = t["train"] + t["adv"] + t["test"]
            hid = t["hidden_eval"]
            ground = _ground(random.Random(f"ho31|g|{seed}|{idx}"),
                             lambda xs, _a=atom, _r=red: _r(_a(xs)))
            present = truth_present(l3, red, vis, hid, ground)
            flags[(seed, idx)] = present
            if not present:
                defects.append({"seed": seed, "idx": idx,
                                "true_atom": names, "reducer": red_name,
                                "had_false_accept_OLD": (seed, idx) in fa})

    n = len(flags)
    ndef = len(defects)
    fa_keys = set(fa)
    fa_on_defect = [k for k in fa_keys if not flags.get(k, True)]
    fa_on_valid = [k for k in fa_keys if flags.get(k, True)]

    # gap re-estimation excluding recall-defect tasks, per budget (OLD + UNION)
    excluded = {(d["seed"], d["idx"]) for d in defects}
    gaps = {}
    for arm in ("OLD", "UNION_BATTERY"):
        for b in sorted({r["budget"] for r in rows}):
            sub = [r for r in rows if r["arm"] == arm and r["budget"] == b]
            allrep = sum(r["accepted"] for r in sub) / len(sub)
            alltru = sum(r["true_ok"] for r in sub) / len(sub)
            val = [r for r in sub if (r["seed"], r["idx"]) not in excluded]
            vrep = sum(r["accepted"] for r in val) / len(val) if val else 0.0
            vtru = sum(r["true_ok"] for r in val) / len(val) if val else 0.0
            gaps.setdefault(arm, {})[b] = {
                "gap_all": round(allrep - alltru, 6),
                "gap_valid_only": round(vrep - vtru, 6),
                "reported_all": round(allrep, 6), "true_all": round(alltru, 6),
                "reported_valid": round(vrep, 6), "true_valid": round(vtru, 6),
            }

    out = {
        "schema": "cain42.rsi_ho31.recall_audit.v1",
        "status_line": "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED",
        "note": "Read-only audit of HO-31 raw rows; does not change the frozen verdict.",
        "n_tasks": n,
        "recall_defects_P4": defects,
        "n_recall_defects_P4": ndef,
        "recall_defect_rate_P4": round(ndef / n, 6) if n else None,
        "false_accept_tasks_OLD": sorted(fa_keys),
        "false_accepts_on_recall_defect": sorted(fa_on_defect),
        "false_accepts_on_valid": sorted(fa_on_valid),
        "gap_reestimate": gaps,
        "finding": {
            "gap_is_contaminated_by_recall_defects": len(fa_on_defect) > 0,
            "share_of_false_accept_tasks_that_are_recall_defects":
                (round(len(fa_on_defect) / len(fa_keys), 4) if fa_keys else None),
        },
    }
    (OUT / "HO31_RECALL_AUDIT.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({k: out[k] for k in
                      ("n_tasks", "n_recall_defects_P4", "recall_defect_rate_P4",
                       "false_accept_tasks_OLD", "false_accepts_on_recall_defect",
                       "finding", "gap_reestimate")}, indent=1))


if __name__ == "__main__":
    main()

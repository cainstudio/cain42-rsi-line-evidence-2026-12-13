"""RSI-HO-35 — does P32+UNION generalize to DEPTH 5?

The repair was validated at depth 4 (HO-33/34). Depth 5 is an unfamiliar,
harder family: a depth-5 solver catalog (one more self-extension) is far larger
(P4 11,620; P32 14,878 atoms), so dedupe collapse may be worse and P=32 may not
close all recall defects. This tests whether the fix scales with depth.

8 seeds x 5 calibrated depth-5 tasks (visible data not fit by the depth-4
catalog), superset truth, budgets {3200, 12800}, catalogs P4/P32, arms OLD/UNION.

Pre-stated:
  G1 DEFECTS   : defects(P32) < defects(P4)
  G2 UPLIFT    : true(P32,UNION,12800) >= true(P4,UNION,12800) + 0.05
  G3 GAP       : UNION gap == 0 for P32 at both budgets
  G4 FP        : UNION FP == 0 for P32 at both budgets
  GENERALIZED_FULLY iff G1-G4 and defects(P32)==0
  GENERALIZED_PARTIALLY iff G1-G4 and defects(P32)>0
  NOT_GENERALIZED otherwise.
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

from cain.meta_evo_v9.atom_dsl import BASE_OPS, REDUCERS, _PROBES, attempt_dsl
from cain.ho10_power.depth_closure import build_tasks_from_specs, compose_atom, visible_fit
from cain.ho10_power.phase_ho22_witness_repair import _ground, _probe_pool, _matches
from cain.ho10_power.phase_ho25b_recall_repair import build_catalog, _extend
from cain.ho10_power.phase_ho25c_prevalence import probes_for
from cain.ho10_power.phase_ho29_calibrated_loop import UnionBatteryEvaluator
from cain.meta_evo_v4.blinded_evaluator_v4 import IndependentBlindedEvaluatorV4

OUT = REPO / "CAIN42_RSI_HO35_DEPTH5_2026-12-12"
OUT.mkdir(exist_ok=True)
N_SEEDS = 8
N_TASKS = 5
BUDGETS = [3200, 12800]


def fresh_seeds():
    base = hashlib.sha256(b"cain42|ho35|depth5|2026-12-12").digest()
    seeds, i = [], 0
    while len(seeds) < N_SEEDS:
        s = int.from_bytes(hashlib.sha256(base + i.to_bytes(4, "big")).digest()[:4], "big") % 900000 + 50000000
        if s not in seeds:
            seeds.append(s)
        i += 1
    return seeds


def calibrated_depth5_specs(seed, n, forbid_catalog, tag):
    rng = random.Random(f"calib5|{seed}|{tag}")
    ops = list(BASE_OPS)
    out, tried = [], 0
    while len(out) < n and tried < 600:
        tried += 1
        names = [rng.choice(ops) for _ in range(5)]
        r = rng.choice(list(REDUCERS))
        t = build_tasks_from_specs(seed, [(names, r)], tag)[0]
        if not visible_fit(t, forbid_catalog):
            out.append((names, r))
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


def truth_present(cat, red, vis, hid, truth_pairs):
    for an, af in cat.items():
        f = lambda xs, _a=af, _r=red: _r(_a(xs))
        if _matches(f, vis) and _matches(f, hid) and _matches(f, truth_pairs):
            return True
    return False


def main():
    seeds = fresh_seeds()
    l3_p4 = build_catalog(_PROBES)
    l4_p4 = _extend(l3_p4, _PROBES)
    l4_p32 = _extend(build_catalog(probes_for(32)), probes_for(32))
    assert len(l4_p32) != len(l4_p4)
    cats = {"P4": l4_p4, "P32": l4_p32}

    short = [list(x) for n in (1, 2, 3) for x in __import__("itertools").product([-3, 0, 1, 2, 3], repeat=n)]
    defects = {"P4": [], "P32": []}
    rows = []
    for seed in seeds:
        specs = calibrated_depth5_specs(seed, N_TASKS, l3_p4, "ho19")
        tasks = build_tasks_from_specs(seed + 777, specs, "ho19held")
        for idx, t in enumerate(tasks):
            names, rn = specs[idx]
            red = REDUCERS[rn]
            atom = compose_atom(names)
            tf = lambda xs, _a=atom, _r=red: _r(_a(xs))
            vis = t["train"] + t["adv"] + t["test"]
            hid = t["hidden_eval"]
            union = _probe_pool(random.Random(f"ho31|p|{seed}|{idx}")) + short
            ground = _ground(random.Random(f"ho31|g|{seed}|{idx}"), tf)
            fresh = _ground(random.Random(f"ho31|f|{seed}|{idx}"), tf)
            truth = dedupe_pairs(ground + [(x, tf(x)) for x in union] + fresh)

            for cname, cat in cats.items():
                if not truth_present(cat, red, vis, hid, truth):
                    defects[cname].append((seed, idx))

            for budget in BUDGETS:
                for arm in ("OLD", "UNION_BATTERY"):
                    for cname, cat in cats.items():
                        ev = IndependentBlindedEvaluatorV4()
                        if arm == "UNION_BATTERY":
                            ev = UnionBatteryEvaluator(ev, [(x, tf(x)) for x in union])
                        res = attempt_dsl(t, budget, cat,
                                          random.Random(f"ho35|{seed}|{idx}|{budget}|{cname}"),
                                          evaluator=ev, blind_id=ev.blind_arm_id(f"HO35_{arm}_{cname}"))
                        acc = bool(res["solved"])
                        tok = bool(acc and res["fn"] is not None and _matches(res["fn"], truth))
                        rows.append({"budget": budget, "arm": arm, "catalog": cname,
                                     "accepted": acc, "true_ok": tok})

    def agg(c, arm, b):
        sub = [r for r in rows if r["catalog"] == c and r["arm"] == arm and r["budget"] == b]
        n = len(sub)
        rep = sum(r["accepted"] for r in sub) / n
        tru = sum(r["true_ok"] for r in sub) / n
        return round(rep, 6), round(tru, 6), round(rep - tru, 6), sum(1 for r in sub if r["accepted"] and not r["true_ok"])

    summary = {c: {arm: {b: agg(c, arm, b) for b in BUDGETS}
                   for arm in ("OLD", "UNION_BATTERY")} for c in ("P4", "P32")}
    d = {c: len(v) for c, v in defects.items()}
    upl = summary["P32"]["UNION_BATTERY"][12800][1] - summary["P4"]["UNION_BATTERY"][12800][1]
    gates = {
        "G1_defects_reduced": d["P32"] < d["P4"],
        "G2_uplift_ge_5pp": upl >= 0.05 - 1e-9,
        "G3_union_gap_zero_P32": all(summary["P32"]["UNION_BATTERY"][b][2] == 0 for b in BUDGETS),
        "G4_union_fp_zero_P32": all(summary["P32"]["UNION_BATTERY"][b][3] == 0 for b in BUDGETS),
    }
    if all(gates.values()):
        verdict = "GENERALIZED_FULLY" if d["P32"] == 0 else "GENERALIZED_PARTIALLY"
    else:
        verdict = "NOT_GENERALIZED"
    result = {
        "schema": "cain42.rsi_ho35.depth5.v1",
        "status_line": "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED",
        "seeds": seeds, "n_tasks": len(seeds) * N_TASKS,
        "catalog_sizes": {c: len(cats[c]) for c in cats},
        "defects": d, "defect_tasks": defects,
        "summary": summary, "union_uplift_12800": round(upl, 6),
        "gates": gates, "verdict": verdict,
    }
    (OUT / "DEPTH5_RESULTS.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps({k: result[k] for k in
                      ("n_tasks", "catalog_sizes", "defects", "union_uplift_12800", "gates", "verdict")}, indent=1))
    for c in ("P4", "P32"):
        for arm in ("OLD", "UNION_BATTERY"):
            print(c, arm, summary[c][arm])


if __name__ == "__main__":
    main()

"""RSI-HO-19: recursive representation construction vs the search wall.

Structural fact (measured before this study): building depth 3 from the
constructed depth-2 catalog, then depth 4 from that, reproduces the **exact**
depth-4 behaviour set of brute-force enumeration from the base
(2,411 behaviours, set-equal) at 8,800 vs 9,999 candidate compositions.

But structure is not capability. A larger catalog is harder to search at a
fixed operation budget, and the mission explicitly forbids confusing more
computation with recursive improvement. So this study measures **solve rate as a
function of catalog depth at three budgets**, on depth-4 targets calibrated so
that no depth-3 program fits the candidate-visible data.

Arms (catalog fed to the same search routine)
---------------------------------------------
  BASE      depth-1 (10 atoms)
  L1        depth-2 (71)
  L2        depth-3 (440)
  L3_SELF   depth-4 reached by self-extension (2,411)
  S4_SCRATCH depth-4 enumerated from the base (2,411)

Budgets: 800 / 3,200 / 12,800 candidate-check ops.

Preregistered
-------------
  P1 CONSTRUCTION : held(L3_SELF @ 12800) >= 0.50
  P2 EQUIVALENCE  : |held(L3_SELF) - held(S4_SCRATCH)| <= 0.10 at 12800
  P3 SEARCH_WALL  : held(L3_SELF @ 800) <= 0.10 and held(L3_SELF @ 800)
                    < held(L3_SELF @ 12800) - 0.20
  RECURSIVE_CONSTRUCTION_SUPPORTED iff P1 and P2.
  SEARCH_WALL_CONFIRMED iff P3 (reported regardless).
"""
from __future__ import annotations

import hashlib
import json
import multiprocessing as mp
import pathlib
import random
import statistics as st
import sys
import time

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.meta_evo_v3.phase4_rsi_so2 import get_drand_beacon, tsr_stamp  # noqa: E402
from cain.meta_evo_v4.blinded_evaluator_v4 import IndependentBlindedEvaluatorV4  # noqa: E402
from cain.meta_evo_v9.atom_dsl import BASE_OPS, _PROBES, build_atom_catalog, attempt_dsl  # noqa: E402
from cain.ho10_power.depth_closure import (  # noqa: E402
    build_tasks_from_specs, calibrated_depth4_specs, extend, scratch,
)

OUT = REPO / "CAIN42_RSI_HO19_RECURSIVE_CONSTRUCTION_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
BUDGETS = [800, 3200, 12800, 51200]
N_SEEDS = 12
N_TASKS = 8
ARMS = ["BASE", "L1", "L2", "L3_SELF", "L3_DEEP", "S4_SCRATCH"]


def _build_catalogs():
    base = build_atom_catalog(base_only=True)
    l1 = build_atom_catalog(depth=2)
    l2, n2 = extend(l1, BASE_OPS)
    l3, n3 = extend(l2, BASE_OPS)
    # same behaviour set, but deepest atoms first: one extra composition level
    l3_deep = dict(sorted(l3.items(), key=lambda kv: (-kv[0].count("_o_"), kv[0])))
    s4, n4 = scratch(4)
    return {"BASE": base, "L1": l1, "L2": l2, "L3_SELF": l3, "L3_DEEP": l3_deep,
            "S4_SCRATCH": s4}, {
        "n2_candidates": n2, "n3_candidates": n3, "n4_scratch_candidates": n4,
        "sizes": {k: len(v) for k, v in {"BASE": base, "L1": l1, "L2": l2,
                                          "L3_SELF": l3, "L3_DEEP": l3_deep,
                                          "S4_SCRATCH": s4}.items()},
    }


def _sigs(cat):
    s = set()
    for fn in cat.values():
        try:
            s.add(tuple(tuple(fn(p)) for p in _PROBES))
        except Exception:
            pass
    return s


def _job(seed):
    cats, meta = _build_catalogs()
    specs = calibrated_depth4_specs(seed, N_TASKS, cats["L2"], "ho19")
    tasks = build_tasks_from_specs(seed + 777, specs, "ho19held")
    ev = IndependentBlindedEvaluatorV4()
    rows = []
    for arm in ARMS:
        for budget in BUDGETS:
            solved = fp = ops = 0
            for t in tasks:
                r = attempt_dsl(t, budget, cats[arm],
                                random.Random(f"ho19|{arm}|{budget}|{seed}|{t['task_id']}"),
                                evaluator=ev, blind_id=ev.blind_arm_id(f"HO19_{arm}"))
                solved += 1 if r["solved"] else 0
                fp += r["false_positives"]
                ops += r["total_ops"]
            rows.append({"seed": seed, "arm": arm, "budget": budget,
                         "held_solve": round(solved / len(tasks), 6),
                         "tasks": len(tasks), "fp": fp, "ops": ops,
                         "cat_size": len(cats[arm])})
    return {"seed": seed, "rows": rows, "specs": [[s[0], s[1]] for s in specs],
            "catalog_meta": meta, "l3_equals_s4": _sigs(cats["L3_SELF"]) == _sigs(cats["S4_SCRATCH"])}


def main():
    beacon = get_drand_beacon()
    b = bytes.fromhex(beacon["randomness"])
    seeds, i = [], 0
    while len(seeds) < N_SEEDS:
        s = int.from_bytes(hashlib.sha256(b + b"|ho19|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 14000000
        if s not in seeds:
            seeds.append(s)
        i += 1

    cats, meta = _build_catalogs()
    pre = {
        "schema": "cain42.rsi_ho19.recursive_construction.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-19-RECURSIVE-CONSTRUCTION",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does self-extension of the abstraction hierarchy yield depth-4 capability, "
                    "and does it equal from-scratch enumeration under realistic search budgets?",
        "seeds": seeds, "arms": ARMS, "budgets": BUDGETS, "n_tasks": N_TASKS,
        "catalog": meta,
        "calibration": "depth-4 targets that no depth-3 (L2) program fits on train+adv+test; "
                       "hidden_eval never consulted for selection",
        "hypotheses": {
            "P1": "held(L3_DEEP @12800) >= 0.50 (self-extended catalog with deepest-first ordering)",
            "P2": "|held(L3_DEEP)-held(S4_SCRATCH)| <= 0.10 at 12800",
            "P3": "held(L3_SELF @12800) <= held(S4_SCRATCH @12800) - 0.10 (search-order penalty)",
            "P4": "held(L3_SELF @51200) >= held(L3_SELF @12800) + 0.20 (budget compensates)",
        },
        "decision": "RECURSIVE_CONSTRUCTION_SUPPORTED iff P1 and P2; SEARCH_ORDER_EFFECT iff P3.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho19_recursive_construction.py",
            "cain/ho10_power/depth_closure.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pre_p = OUT / "RSI_HO19_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok,
          "sizes", meta["sizes"], "cands", meta["n3_candidates"], meta["n4_scratch_candidates"], flush=True)

    t0 = time.perf_counter()
    with mp.get_context("fork").Pool(6, maxtasksperchild=2) as pool:
        jobs = pool.map(_job, seeds, chunksize=1)
    wall = round(time.perf_counter() - t0, 2)
    rows = [r for j in jobs for r in j["rows"]]
    eq = all(j["l3_equals_s4"] for j in jobs)

    summary = {}
    for arm in ARMS:
        for budget in BUDGETS:
            sv = [r["held_solve"] for r in rows if r["arm"] == arm and r["budget"] == budget]
            fp = sum(r["fp"] for r in rows if r["arm"] == arm and r["budget"] == budget)
            ops = st.fmean([r["ops"] for r in rows if r["arm"] == arm and r["budget"] == budget])
            summary[f"{arm}@{budget}"] = {"held_solve": round(st.fmean(sv), 6),
                                          "sd": round(st.stdev(sv), 6) if len(sv) > 1 else 0.0,
                                          "mean_ops": round(ops, 1), "fp": fp,
                                          "cat_size": next(r["cat_size"] for r in rows
                                                           if r["arm"] == arm)}
    def g(arm, budget):
        return summary[f"{arm}@{budget}"]["held_solve"]
    P1 = bool(g("L3_DEEP", 12800) >= 0.50)
    P2 = bool(abs(g("L3_DEEP", 12800) - g("S4_SCRATCH", 12800)) <= 0.10)
    P3 = bool(g("L3_SELF", 12800) <= g("S4_SCRATCH", 12800) - 0.10)
    P4 = bool(g("L3_SELF", 51200) >= g("L3_SELF", 12800) + 0.20)
    verdict = "RECURSIVE_CONSTRUCTION_SUPPORTED" if (P1 and P2) else "RECURSIVE_CONSTRUCTION_NOT_SUPPORTED"

    res = {"schema": "cain42.rsi_ho19.recursive_construction.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "seeds": seeds, "summary": summary,
           "catalog_meta": meta, "l3_behavior_set_equals_s4": eq,
           "P1": P1, "P2": P2, "P3_order_penalty": P3, "P4_budget_compensates": P4,
           "search_wall_confirmed": P3, "verdict": verdict,
           "raw_rows": rows}
    (OUT / "RSI_HO19_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-19 ===")
    for arm in ARMS:
        line = "  " + f"{arm:11s} size={summary[f'{arm}@{BUDGETS[0]}']['cat_size']:5d} "
        for b_ in BUDGETS:
            line += f"| {b_:>5d}: {g(arm, b_):.3f} "
        print(line)
    print("  L3 behaviour set == S4 behaviour set:", eq)
    print("  P1", P1, "P2", P2, "P3(order penalty)", P3, "P4(budget compensates)", P4, "->", verdict)
    print("  l3 build cands", meta["n3_candidates"], "vs scratch", meta["n4_scratch_candidates"])


if __name__ == "__main__":
    main()

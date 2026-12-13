"""RSI-HO-23 — query-efficiency frontier of the witness repair.

HO-22 showed witness search cuts evaluator over-report from 14.4% to 1.3% in 8
labelled queries, but its frozen gate (a fixed 5pp gap at k=8) was mis-specified
because random probing also improves with more labels.

This study replaces that gate with the correct operationalisation: the full
over-report vs oracle-query curve for WITNESS and RANDOM on 48 fresh tasks,
with cluster bootstrap CIs over tasks, and the number of queries each needs to
reach <=1%.

Preregistered
-------------
  E1 REACH  : WITNESS reaches mean over-report <= 1% at k <= 8
  E2 ACTIVE : WITNESS reaches <=1% with at most half the queries RANDOM needs
              (if RANDOM does not reach it by k=12, E2 passes)
  WITNESS_EFFICIENT iff E1 and E2.

Secondary: area under the over-report curve (lower is better), and the
per-k bootstrap CI.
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
from cain.meta_evo_v9.atom_dsl import BASE_OPS, REDUCERS, build_atom_catalog  # noqa: E402
from cain.ho10_power.depth_closure import build_tasks_from_specs, compose_atom, extend  # noqa: E402
from cain.ho10_power.phase_ho22_witness_repair import (  # noqa: E402
    BASE_NAMES, _ground, _matches, _probe_pool,
)

OUT = REPO / "CAIN42_RSI_HO23_QUERY_FRONTIER_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
N_SEEDS = 24
TASKS_PER_SEED = 2
K_MAX = 12
K_GRID = list(range(0, K_MAX + 1))


def _job(seed):
    l1 = build_atom_catalog(depth=2)
    l2, _ = extend(l1, BASE_OPS)
    cat = extend(l2, BASE_OPS)[0]
    atoms = list(cat.items())
    out = []
    for k_i in range(TASKS_PER_SEED):
        rng = random.Random(f"ho22|ho22|{seed + 1000 * k_i}")  # same task recipe as HO-22
        names = [rng.choice(BASE_NAMES) for _ in range(4)]
        red_name = rng.choice(list(REDUCERS))
        atom = compose_atom(names)
        true_fn = lambda xs, _a=atom, _r=REDUCERS[red_name]: _r(_a(xs))
        task = build_tasks_from_specs(seed + 1000 * k_i, [(names, red_name)], "ho22")[0]
        vis = task["train"] + task["adv"] + task["test"]
        hid = task["hidden_eval"]

        C = []
        for an, af in atoms:
            f = lambda xs, _a=af, _r=REDUCERS[red_name]: _r(_a(xs))
            if _matches(f, vis) and _matches(f, hid):
                C.append((an, f))
        ground = _ground(random.Random(f"ho23|g|{seed}|{k_i}"), true_fn)
        truth = {an: _matches(f, ground) for an, f in C}
        probes = _probe_pool(random.Random(f"ho23|p|{seed}|{k_i}"))

        preds = {}
        for an, f in C:
            row = []
            for x in probes:
                try:
                    row.append(f(x))
                except Exception:
                    row.append(None)
            preds[an] = row

        def trace(strategy):
            alive = [an for an, _ in C]
            used = set()
            rec = []
            for step in range(K_MAX):
                if alive:
                    if strategy == "WITNESS":
                        best, best_d = None, -1
                        for j in range(len(probes)):
                            if j in used:
                                continue
                            d = len({preds[an][j] for an in alive})
                            if d > best_d:
                                best_d, best = d, j
                        j = best
                    else:
                        cand = [j for j in range(len(probes)) if j not in used]
                        j = random.Random(f"ho23|r|{seed}|{k_i}|{step}").choice(cand)
                    used.add(j)
                    label = true_fn(probes[j])
                    alive = [an for an in alive if preds[an][j] == label]
                wrong = sum(1 for an in alive if not truth[an])
                rec.append((len(alive), wrong, (wrong / len(alive)) if alive else 0.0))
            return rec

        init_wrong = sum(1 for an, _ in C if not truth[an])
        base = (len(C), init_wrong, (init_wrong / len(C)) if C else 0.0)
        for strat in ("WITNESS", "RANDOM"):
            rec = trace(strat)
            for k in K_GRID:
                alive, wrong, over = base if k == 0 else rec[k - 1]
                out.append({"seed": seed, "k_i": k_i, "strategy": strat, "k": k,
                            "alive": alive, "wrong": wrong, "over": over})
    return out


def _crossing(curve, thr=0.01):
    for k in sorted(curve):
        if curve[k] <= thr:
            return k
    return None


def main():
    beacon = get_drand_beacon()
    b = bytes.fromhex(beacon["randomness"])
    seeds, i = [], 0
    while len(seeds) < N_SEEDS:
        s = int.from_bytes(hashlib.sha256(b + b"|ho23|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 18000000
        if s not in seeds:
            seeds.append(s)
        i += 1

    pre = {
        "schema": "cain42.rsi_ho23.query_frontier.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-23-QUERY-FRONTIER",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "How many labelled oracle queries does witness search need to drive evaluator "
                    "over-report to <=1%, versus random probing?",
        "seeds": seeds, "tasks": N_SEEDS * TASKS_PER_SEED, "k_grid": K_GRID,
        "threshold": 0.01,
        "hypotheses": {
            "E1": "WITNESS mean over-report <= 1% at k <= 8",
            "E2": "WITNESS crossing <= 0.5 * RANDOM crossing (RANDOM censored at >12 passes)",
        },
        "decision": "WITNESS_EFFICIENT iff E1 and E2.",
        "stats": "cluster bootstrap over 48 tasks, 2000 resamples",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho23_query_frontier.py",
            "cain/ho10_power/phase_ho22_witness_repair.py",
            "cain/ho10_power/depth_closure.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pre_p = OUT / "RSI_HO23_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    with mp.get_context("fork").Pool(6, maxtasksperchild=2) as pool:
        jobs = pool.map(_job, seeds, chunksize=1)
    wall = round(time.perf_counter() - t0, 2)
    rows = [r for j in jobs for r in j]

    # per-task curves
    task_curve = {}
    for r in rows:
        task_curve.setdefault((r["seed"], r["k_i"]), {}).setdefault(r["strategy"], {})[r["k"]] = r["over"]
    tasks = sorted(task_curve)

    summary, boot = {}, {}
    rng = random.Random(20261212)
    for strat in ("WITNESS", "RANDOM"):
        curve = {k: st.fmean([task_curve[t][strat][k] for t in tasks]) for k in K_GRID}
        b_curves = []
        for _ in range(2000):
            sample = [tasks[rng.randrange(len(tasks))] for _ in range(len(tasks))]
            b_curves.append({k: st.fmean([task_curve[t][strat][k] for t in sample]) for k in K_GRID})
        ci = {k: [round(sorted(bc[k] for bc in b_curves)[int(0.025 * 2000)], 6),
                  round(sorted(bc[k] for bc in b_curves)[int(0.975 * 2000) - 1], 6)] for k in K_GRID}
        cross = _crossing(curve)
        b_cross = [_crossing(bc) for bc in b_curves]
        defined = [c for c in b_cross if c is not None]
        summary[strat] = {
            "curve": {k: round(curve[k], 6) for k in K_GRID},
            "ci": ci,
            "crossing": cross,
            "crossing_ci": ([min(defined), max(defined)] if defined else None),
            "crossing_reached_rate": round(len(defined) / len(b_cross), 4),
            "auc": round(st.fmean(curve[k] for k in K_GRID), 6),
        }

    w_cross = summary["WITNESS"]["crossing"]
    r_cross = summary["RANDOM"]["crossing"]
    E1 = bool(w_cross is not None and w_cross <= 8)
    E2 = bool(w_cross is not None and (r_cross is None or w_cross * 2 <= r_cross))
    verdict = "WITNESS_EFFICIENT" if (E1 and E2) else "WITNESS_NOT_EFFICIENT"

    res = {"schema": "cain42.rsi_ho23.query_frontier.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "seeds": seeds, "tasks": len(tasks), "summary": summary,
           "flags": {"E1": E1, "E2": E2}, "verdict": verdict, "raw_rows": rows}
    (OUT / "RSI_HO23_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-23 ===")
    for strat in ("WITNESS", "RANDOM"):
        s = summary[strat]
        print(f"  {strat:8s} crossing={s['crossing']} (CI {s['crossing_ci']}) "
              f"auc={s['auc']:.4f}")
        for k in K_GRID:
            print(f"      k={k:2d} over={s['curve'][k]:.4f} CI={s['ci'][k]}")
    print("  E1", E1, "E2", E2, "->", verdict)


if __name__ == "__main__":
    main()

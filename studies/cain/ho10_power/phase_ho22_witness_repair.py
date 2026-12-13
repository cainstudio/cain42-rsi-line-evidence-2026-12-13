"""RSI-HO-22 — equivalence-class witness search: repairing the evaluator blind spot.

HO-21 showed same-distribution hidden splits over-report true correctness by
16.7 pp. A labelled shift battery halved that but did not close it.

This study tests a different repair: after the standard evaluator accepts a
candidate set C (all atoms matching train+adv+test+hidden), actively choose the
next labelled probe to **maximise disagreement inside C**, query the generator,
and filter. This is witness-based equivalence-class shrinkage; it uses only the
candidate pool to choose probes, never the oracle.

Comparison (same oracle-query budget k)
---------------------------------------
  NONE      accept C unchanged (baseline = HO-21 standard)
  RANDOM    k random labelled probes, filter C
  WITNESS   k adaptively chosen max-disagreement probes, filter C

Metrics at k in {1, 2, 4, 8}
----------------------------
  survivors |C|
  over-report = (surviving candidates that disagree with the true function on a
                 132-probe ground set) / survivors
  ops = candidate evaluations spent choosing and filtering

Preregistered
-------------
  D1 REPAIR : at k=8, WITNESS over-report <= 2%
  D2 ACTIVE : at k=8, WITNESS over-report <= RANDOM over-report - 5pp
  D3 COST   : WITNESS ops <= 2x RANDOM ops
  ADE_SUPPORTED iff D1 and D2; COST_OK iff D3.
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

OUT = REPO / "CAIN42_RSI_HO22_WITNESS_REPAIR_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
N_SEEDS = 12
TASKS_PER_SEED = 2
K_GRID = [1, 2, 4, 8]
BASE_NAMES = list(BASE_OPS)
POOL = [2, 3, 5, 7, 11, 13, -3, -5, -7, 0, 1, 4, 6, 9, 15, -2, 8, -4]


def _matches(f, pairs):
    for x, y in pairs:
        try:
            if f(x) != y:
                return False
        except Exception:
            return False
    return True


def _probe_pool(rng):
    xs = []
    xs += [[rng.choice(POOL) for _ in range(rng.randint(5, 60))] for _ in range(36)]
    xs += [[rng.randint(-10**6, 10**6) for _ in range(rng.randint(5, 40))] for _ in range(8)]
    xs += [[7] * 12, [0] * 12, [-3] * 12, [1, -1] * 8, [0] * 15]
    return xs


def _ground(rng, true_fn):
    xs = []
    xs += [[rng.choice(POOL) for _ in range(rng.randint(5, 60))] for _ in range(60)]
    xs += [[rng.randint(-10**6, 10**6) for _ in range(rng.randint(5, 40))] for _ in range(20)]
    xs += [[7] * 12, [0] * 12, [-3] * 12, [1, -1] * 8, [0] * 15]
    out = []
    for x in xs:
        try:
            out.append((x, true_fn(x)))
        except Exception:
            pass
    return out


def _make_task(seed, tag):
    rng = random.Random(f"ho22|{tag}|{seed}")
    names = [rng.choice(BASE_NAMES) for _ in range(4)]
    red = rng.choice(list(REDUCERS))
    atom = compose_atom(names)
    true_fn = lambda xs, _a=atom, _r=REDUCERS[red]: _r(_a(xs))
    task = build_tasks_from_specs(seed, [(names, red)], tag)[0]
    return task, true_fn


def _job(seed):
    l1 = build_atom_catalog(depth=2)
    l2, _ = extend(l1, BASE_OPS)
    cat = extend(l2, BASE_OPS)[0]
    atoms = list(cat.items())
    out = []
    for k_i in range(TASKS_PER_SEED):
        task, true_fn = _make_task(seed + 1000 * k_i, "ho22")
        vis = task["train"] + task["adv"] + task["test"]
        hid = task["hidden_eval"]
        # derive the reducer from the task by trying catalog functions
        # (simpler: recompute names/reducer deterministically as _make_task did)
        rng = random.Random(f"ho22|ho22|{seed + 1000 * k_i}")
        names = [rng.choice(BASE_NAMES) for _ in range(4)]
        red_name = rng.choice(list(REDUCERS))
        atom = compose_atom(names)
        true_fn = lambda xs, _a=atom, _r=REDUCERS[red_name]: _r(_a(xs))

        C = []
        for an, af in atoms:
            f = lambda xs, _a=af, _r=REDUCERS[red_name]: _r(_a(xs))
            if _matches(f, vis) and _matches(f, hid):
                C.append((an, f))
        ground = _ground(random.Random(f"ho22|g|{seed}|{k_i}"), true_fn)
        truth = {an: _matches(f, ground) for an, f in C}
        probes = _probe_pool(random.Random(f"ho22|p|{seed}|{k_i}"))

        # precompute predictions of every candidate on every probe (shared cost)
        preds = {}
        evals = 0
        for an, f in C:
            row = []
            for x in probes:
                try:
                    row.append(f(x))
                except Exception:
                    row.append(None)
                evals += 1
            preds[an] = row

        def run(strategy, k):
            alive = [an for an, _ in C]
            used = []
            ops = 0 if strategy == "NONE" else evals  # precompute charged to active arms
            for step in range(k):
                if strategy == "WITNESS":
                    best, best_d = None, -1
                    for j, x in enumerate(probes):
                        if j in used:
                            continue
                        d = len({preds[an][j] for an in alive})
                        if d > best_d:
                            best_d, best = d, j
                    j = best
                elif strategy == "RANDOM":
                    cand = [j for j in range(len(probes)) if j not in used]
                    j = random.Random(f"ho22|r|{seed}|{k_i}|{step}").choice(cand)
                else:
                    break
                used.append(j)
                label = true_fn(probes[j])
                alive = [an for an in alive if preds[an][j] == label]
                ops += len(alive)
                if not alive:
                    break
            wrong = sum(1 for an in alive if not truth[an])
            return {"alive": len(alive), "wrong": wrong,
                    "over": (wrong / len(alive)) if alive else 0.0, "ops": ops}

        for strat in ("NONE", "RANDOM", "WITNESS"):
            for k in K_GRID:
                if strat == "NONE" and k != K_GRID[-1]:
                    continue
                r = run(strat, k)
                out.append({"seed": seed, "k_i": k_i, "strategy": strat, "k": k,
                            "initial_class": len(C), **r})
        out.append({"seed": seed, "k_i": k_i, "strategy": "INIT", "k": 0,
                    "initial_class": len(C), "alive": len(C),
                    "wrong": sum(1 for an, _ in C if not truth[an]),
                    "over": (sum(1 for an, _ in C if not truth[an]) / len(C)) if C else 0.0,
                    "ops": 0})
    return out


def main():
    beacon = get_drand_beacon()
    b = bytes.fromhex(beacon["randomness"])
    seeds, i = [], 0
    while len(seeds) < N_SEEDS:
        s = int.from_bytes(hashlib.sha256(b + b"|ho22|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 17000000
        if s not in seeds:
            seeds.append(s)
        i += 1

    pre = {
        "schema": "cain42.rsi_ho22.witness_repair.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-22-WITNESS-REPAIR",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does equivalence-class witness search close the evaluator over-report that a "
                    "fixed shift battery only halves?",
        "seeds": seeds, "tasks": N_SEEDS * TASKS_PER_SEED, "k_grid": K_GRID,
        "arms": ["INIT", "NONE", "RANDOM", "WITNESS"],
        "metrics": "survivors, over-report vs a 132-probe ground set, candidate evaluations",
        "hypotheses": {
            "D1": "at k=8, WITNESS over-report <= 2%",
            "D2": "at k=8, WITNESS over-report <= RANDOM over-report - 5pp",
            "D3": "WITNESS ops <= 2x RANDOM ops",
        },
        "decision": "ADE_SUPPORTED iff D1 and D2; COST_OK iff D3.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho22_witness_repair.py",
            "cain/ho10_power/depth_closure.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pre_p = OUT / "RSI_HO22_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    with mp.get_context("fork").Pool(6, maxtasksperchild=2) as pool:
        jobs = pool.map(_job, seeds, chunksize=1)
    wall = round(time.perf_counter() - t0, 2)
    rows = [r for j in jobs for r in j]

    summary = {}
    for strat in ("INIT", "NONE", "RANDOM", "WITNESS"):
        for k in ([0] if strat == "INIT" else K_GRID):
            if strat == "NONE" and k != K_GRID[-1]:
                continue
            sub = [r for r in rows if r["strategy"] == strat and r["k"] == k]
            if not sub:
                continue
            summary[f"{strat}@{k}"] = {
                "over": round(st.fmean([r["over"] for r in sub]), 6),
                "alive": round(st.fmean([r["alive"] for r in sub]), 1),
                "ops": round(st.fmean([r["ops"] for r in sub]), 1),
                "n": len(sub),
            }
    g = lambda key: summary[key]
    w8 = g("WITNESS@8")["over"]; r8 = g("RANDOM@8")["over"]
    D1 = bool(w8 <= 0.02)
    D2 = bool(w8 <= r8 - 0.05)
    D3 = bool(g("WITNESS@8")["ops"] <= 2 * max(1.0, g("RANDOM@8")["ops"]))
    verdicts = [("ADE_SUPPORTED" if (D1 and D2) else "ADE_NOT_SUPPORTED"),
                ("COST_OK" if D3 else "COST_HIGH")]

    res = {"schema": "cain42.rsi_ho22.witness_repair.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "seeds": seeds, "summary": summary,
           "flags": {"D1": D1, "D2": D2, "D3": D3},
           "verdict": " · ".join(verdicts), "raw_rows": rows}
    (OUT / "RSI_HO22_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-22 ===")
    for key, s in summary.items():
        print(f"  {key:12s} over={s['over']:.4f} alive={s['alive']:6.1f} ops={s['ops']:8.0f} n={s['n']}")
    print("  flags", D1, D2, D3, "->", res["verdict"])


if __name__ == "__main__":
    main()

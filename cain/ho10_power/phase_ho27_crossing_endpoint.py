"""RSI-HO-27 — crossing-time endpoint for the witness/evaluator repair.

HO-22 and HO-26 both used a fixed-k difference against a control that also
improves with more labelled queries; that endpoint is structurally biased
against the treatment. This study retires it.

Endpoint: per task, the number of labelled queries needed to drive evaluator
over-report to <= 1% (censored at k=12+1=13 if never reached). Arms compared
with a paired cluster bootstrap over tasks.

Arms (union space of 203 inputs unless stated)
----------------------------------------------
  FIXED           select from the 48-input pool
  UNION_RANDOM    random inputs from pool ∪ short
  UNION_MAXDIST   max-distinctness (HO-25)
  UNION_BALANCED  min-largest-group (HO-26)

Preregistered
-------------
  C1 ABSOLUTE : median crossing(UNION_BALANCED) <= 5
  C2 RELATIVE : mean censored crossing ratio BALANCED/MAXDIST <= 0.667 with
                bootstrap 95% CI upper < 1.0
  C3 COST     : UNION_BALANCED evals <= 4.5x FIXED
  CROSSING_SUPPORTED iff C1 and C2; COST_OK iff C3.
"""
from __future__ import annotations

import hashlib
import itertools
import json
import multiprocessing as mp
import pathlib
import random
import statistics as st
import sys
import time
from collections import Counter

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.meta_evo_v3.phase4_rsi_so2 import get_drand_beacon, tsr_stamp  # noqa: E402
from cain.meta_evo_v9.atom_dsl import BASE_OPS, REDUCERS, build_atom_catalog  # noqa: E402
from cain.ho10_power.depth_closure import build_tasks_from_specs, compose_atom, extend  # noqa: E402
from cain.ho10_power.phase_ho22_witness_repair import (  # noqa: E402
    BASE_NAMES, _ground, _matches, _probe_pool,
)

OUT = REPO / "CAIN42_RSI_HO27_CROSSING_ENDPOINT_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
N_SEEDS = 24
TASKS_PER_SEED = 2
K_MAX = 12
CENSOR = K_MAX + 1
THRESH = 0.01
ALPHABET = [-3, 0, 1, 2, 3]
ARMS = ["FIXED", "UNION_RANDOM", "UNION_MAXDIST", "UNION_BALANCED"]


def _short_inputs():
    return [list(t) for n in (1, 2, 3) for t in itertools.product(ALPHABET, repeat=n)]


def _job(seed):
    l1 = build_atom_catalog(depth=2)
    l2, _ = extend(l1, BASE_OPS)
    cat = extend(l2, BASE_OPS)[0]
    atoms = list(cat.items())
    short = _short_inputs()
    out = []
    for k_i in range(TASKS_PER_SEED):
        rng = random.Random(f"ho22|ho22|{seed + 1000 * k_i}")  # frozen task recipe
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
        ground = _ground(random.Random(f"ho24|g|{seed}|{k_i}"), true_fn)
        truth = {an: _matches(f, ground) for an, f in C}
        pool = _probe_pool(random.Random(f"ho24|p|{seed}|{k_i}"))
        union = pool + short

        def preds_for(inputs):
            P = {}
            for an, f in C:
                row = []
                for x in inputs:
                    try:
                        row.append(f(x))
                    except Exception:
                        row.append(("__ERR__",))
                P[an] = row
            return P

        pf = preds_for(pool)
        pu = preds_for(union)
        init_wrong = sum(1 for an, _ in C if not truth[an])
        base_over = (init_wrong / len(C)) if C else 0.0

        def trace(kind):
            P, inputs = (pf, pool) if kind == "FIXED" else (pu, union)
            alive = [an for an, _ in C]
            used = set()
            curve = [base_over]
            for _ in range(K_MAX):
                if alive:
                    best, best_key = None, None
                    for j in range(len(inputs)):
                        if j in used:
                            continue
                        c = Counter(P[an][j] for an in alive)
                        if kind == "UNION_BALANCED":
                            key = (max(c.values()), -len(c), j)
                        elif kind == "UNION_RANDOM":
                            key = (random.Random(f"ho27|r|{seed}|{k_i}|{j}").random(),)
                        else:
                            key = (-len(c), j)
                        if best_key is None or key < best_key:
                            best_key, best = key, j
                    used.add(best)
                    label = true_fn(inputs[best])
                    alive = [an for an in alive if P[an][best] == label]
                wrong = sum(1 for an in alive if not truth[an])
                curve.append((wrong / len(alive)) if alive else 0.0)
            return curve, len(C) * len(inputs)

        for kind in ARMS:
            curve, precompute = trace(kind)
            # crossing on this task's own curve
            cross = next((k for k, v in enumerate(curve) if v <= THRESH), CENSOR)
            out.append({"seed": seed, "k_i": k_i, "kind": kind,
                        "curve": [round(v, 6) for v in curve],
                        "crossing": cross, "precompute_evals": precompute})
    return out


def _ratio_stats(rows_by_task):
    rng = random.Random(20261212)
    tasks = list(rows_by_task)
    def stats(sample):
        b = st.fmean([rows_by_task[t]["UNION_BALANCED"] for t in sample])
        m = st.fmean([rows_by_task[t]["UNION_MAXDIST"] for t in sample])
        return b, m, (b / m if m else float("inf"))
    b, m, r = stats(tasks)
    boot = []
    for _ in range(2000):
        s = [tasks[rng.randrange(len(tasks))] for _ in range(len(tasks))]
        boot.append(stats(s)[2])
    boot.sort()
    return b, m, r, [round(boot[50], 4), round(boot[1949], 4)]


def main():
    beacon = get_drand_beacon()
    b = bytes.fromhex(beacon["randomness"])
    seeds, i = [], 0
    while len(seeds) < N_SEEDS:
        s = int.from_bytes(hashlib.sha256(b + b"|ho27|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 22000000
        if s not in seeds:
            seeds.append(s)
        i += 1

    pre = {
        "schema": "cain42.rsi_ho27.crossing.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-27-CROSSING-ENDPOINT",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Using queries-to-1%-over-report as the endpoint, how much better is balanced "
                    "acquisition than max-distinctness over the union space?",
        "seeds": seeds, "tasks": N_SEEDS * TASKS_PER_SEED, "k_max": K_MAX,
        "threshold": THRESH, "censoring": CENSOR,
        "arms": ARMS,
        "hypotheses": {
            "C1": "median crossing(UNION_BALANCED) <= 5",
            "C2": "mean censored crossing ratio BALANCED/MAXDIST <= 0.667 with bootstrap CI upper < 1.0",
            "C3": "UNION_BALANCED precompute evals <= 4.5x FIXED",
        },
        "decision": "CROSSING_SUPPORTED iff C1 and C2; COST_OK iff C3.",
        "stats": "paired cluster bootstrap over 48 tasks, 2000 resamples",
        "endpoint_note": "retires the fixed-k difference gate used in HO-22 and HO-26",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho27_crossing_endpoint.py",
            "cain/ho10_power/phase_ho22_witness_repair.py",
            "cain/ho10_power/depth_closure.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pre_p = OUT / "RSI_HO27_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    with mp.get_context("fork").Pool(6, maxtasksperchild=2) as pool:
        jobs = pool.map(_job, seeds, chunksize=1)
    wall = round(time.perf_counter() - t0, 2)
    rows = [r for j in jobs for r in j]

    by_task = {}
    for r in rows:
        by_task.setdefault((r["seed"], r["k_i"]), {})[r["kind"]] = r["crossing"]
    summary = {}
    for kind in ARMS:
        xs = [by_task[t][kind] for t in by_task]
        reached = [x for x in xs if x <= K_MAX]
        summary[kind] = {
            "median_crossing": st.median(xs),
            "mean_censored_crossing": round(st.fmean(xs), 4),
            "reached_rate": round(len(reached) / len(xs), 4),
            "median_reached": (st.median(reached) if reached else None),
            "precompute_evals": round(st.fmean([r["precompute_evals"] for r in rows if r["kind"] == kind]), 1),
        }
    b_mean, m_mean, ratio, ratio_ci = _ratio_stats(by_task)
    C1 = bool(summary["UNION_BALANCED"]["median_crossing"] <= 5)
    C2 = bool(ratio <= 0.667 and ratio_ci[1] < 1.0)
    C3 = bool(summary["UNION_BALANCED"]["precompute_evals"] <= 4.5 * summary["FIXED"]["precompute_evals"])
    verdicts = [("CROSSING_SUPPORTED" if (C1 and C2) else "CROSSING_NOT_SUPPORTED"),
                ("COST_OK" if C3 else "COST_HIGH")]

    res = {"schema": "cain42.rsi_ho27.crossing.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "seeds": seeds, "tasks": len(by_task), "summary": summary,
           "ratio_balanced_over_maxdist": round(ratio, 4), "ratio_ci": ratio_ci,
           "flags": {"C1": C1, "C2": C2, "C3": C3},
           "verdict": " · ".join(verdicts), "raw_rows": rows}
    (OUT / "RSI_HO27_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-27 ===")
    for kind, s in summary.items():
        print(f"  {kind:15s} median_cross={s['median_crossing']} mean_cens={s['mean_censored_crossing']} "
              f"reached={s['reached_rate']:.3f} med_reached={s['median_reached']} evals={s['precompute_evals']:.0f}")
    print("  ratio BAL/MAXDIST", round(ratio, 3), "CI", ratio_ci)
    print("  flags", C1, C2, C3, "->", res["verdict"])


if __name__ == "__main__":
    main()

"""RSI-HO-28 — informative-subset crossing test (the surviving ~2x effect).

HO-27 showed the per-task crossing endpoint is dominated by tasks already below
the 1% threshold (28/48 at k=0). Its post-hoc analysis suggested union witness
selection needs ~2x fewer queries than fixed-pool selection on the tasks that
actually need repair, while balanced vs max-distinctness differs by only 8%.

This study preregisters that informative-subset comparison.

Informative-subset rule (frozen, evaluated before any contrast)
---------------------------------------------------------------
A task is informative iff the FIXED arm's over-report at k=0 exceeds 1%.
This conditions on a pre-treatment covariate (baseline error), which is standard
for a "treatable subset" analysis and is disclosed. Target: >=40 informative
tasks; if fewer, the study reports NOT_EVALUABLE rather than a weak estimate.

Arms
----
  FIXED           fixed-pool disagreement selection
  UNION_RANDOM    random union inputs
  UNION_MAXDIST   max-distinctness over pool ∪ short
  UNION_BALANCED  min-largest-group over pool ∪ short

Preregistered (on the informative subset, paired bootstrap over tasks)
----------------------------------------------------------------------
  D1 SPEED    : mean crossing ratio BALANCED/FIXED <= 0.667 with CI upper < 1.0
  D2 REACH    : BALANCED reached-rate >= FIXED reached-rate + 0.15
  D3 COST     : BALANCED precompute evals <= 4.5x FIXED
  D4 SPECIFIC : BALANCED/FIXED <= MAXDIST/FIXED (balanced not worse)
  UNION_SPEED_SUPPORTED iff D1 and D2; COST_OK iff D3; SPECIFICITY_OK iff D4.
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

OUT = REPO / "CAIN42_RSI_HO28_INFORMATIVE_CROSSING_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
N_SEEDS = 50
TASKS_PER_SEED = 2
K_MAX = 12
CENSOR = K_MAX + 1
THRESH = 0.01
MIN_INFORMATIVE = 40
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
        rng = random.Random(f"ho22|ho22|{seed + 1000 * k_i}")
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
                            key = (random.Random(f"ho28|r|{seed}|{k_i}|{j}").random(),)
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
            cross = next((k for k, v in enumerate(curve) if v <= THRESH), CENSOR)
            out.append({"seed": seed, "k_i": k_i, "kind": kind,
                        "curve": [round(v, 6) for v in curve],
                        "crossing": cross, "precompute_evals": precompute})
    return out


def main():
    beacon = get_drand_beacon()
    b = bytes.fromhex(beacon["randomness"])
    seeds, i = [], 0
    while len(seeds) < N_SEEDS:
        s = int.from_bytes(hashlib.sha256(b + b"|ho28|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 23000000
        if s not in seeds:
            seeds.append(s)
        i += 1

    pre = {
        "schema": "cain42.rsi_ho28.informative_crossing.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-28-INFORMATIVE-CROSSING",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "On tasks that actually need repair, does union witness selection need >=1.5x "
                    "fewer labelled queries than fixed-pool selection to reach <=1% over-report?",
        "seeds": seeds, "tasks": N_SEEDS * TASKS_PER_SEED, "k_max": K_MAX,
        "threshold": THRESH, "censoring": CENSOR,
        "informative_rule": "FIXED over-report at k=0 > 1% (pre-treatment covariate; disclosed)",
        "min_informative": MIN_INFORMATIVE,
        "arms": ARMS,
        "hypotheses": {
            "D1": "mean crossing ratio BALANCED/FIXED <= 0.667 with bootstrap CI upper < 1.0",
            "D2": "BALANCED reached-rate >= FIXED reached-rate + 0.15",
            "D3": "BALANCED precompute evals <= 4.5x FIXED",
            "D4": "BALANCED/FIXED <= MAXDIST/FIXED",
        },
        "decision": "UNION_SPEED_SUPPORTED iff D1 and D2; COST_OK iff D3; SPECIFICITY_OK iff D4; "
                    "if informative tasks < 40 the study reports NOT_EVALUABLE.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho28_informative_crossing.py",
            "cain/ho10_power/phase_ho22_witness_repair.py",
            "cain/ho10_power/depth_closure.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pre_p = OUT / "RSI_HO28_PREREGISTRATION.json"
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
        by_task.setdefault((r["seed"], r["k_i"]), {})[r["kind"]] = r
    info = [t for t in by_task if by_task[t]["FIXED"]["curve"][0] > THRESH]
    evaluable = len(info) >= MIN_INFORMATIVE

    def arm_stats(kind, subset):
        xs = [by_task[t][kind]["crossing"] for t in subset]
        reached = [x for x in xs if x <= K_MAX]
        return {"mean_crossing": round(st.fmean(xs), 4), "median_crossing": st.median(xs),
                "reached": len(reached), "n": len(xs),
                "reached_rate": round(len(reached) / len(xs), 4)}

    summary = {kind: arm_stats(kind, info) for kind in ARMS}
    full = {kind: arm_stats(kind, list(by_task)) for kind in ARMS}
    cost = {kind: round(st.fmean([r["precompute_evals"] for r in rows if r["kind"] == kind]), 1)
            for kind in ARMS}

    rng = random.Random(20261213)
    boot = []
    for _ in range(2000):
        s = [info[rng.randrange(len(info))] for _ in range(len(info))]
        b_ = st.fmean([by_task[t]["UNION_BALANCED"]["crossing"] for t in s])
        f_ = st.fmean([by_task[t]["FIXED"]["crossing"] for t in s])
        boot.append(b_ / f_ if f_ else float("inf"))
    boot.sort()
    ratio = summary["UNION_BALANCED"]["mean_crossing"] / max(1e-9, summary["FIXED"]["mean_crossing"])
    ratio_ci = [round(boot[50], 4), round(boot[1949], 4)]

    D1 = bool(evaluable and ratio <= 0.667 and ratio_ci[1] < 1.0)
    D2 = bool(evaluable and summary["UNION_BALANCED"]["reached_rate"]
              >= summary["FIXED"]["reached_rate"] + 0.15)
    D3 = bool(cost["UNION_BALANCED"] <= 4.5 * cost["FIXED"])
    r_max = summary["UNION_MAXDIST"]["mean_crossing"] / max(1e-9, summary["FIXED"]["mean_crossing"])
    D4 = bool(ratio <= r_max + 1e-9)
    if not evaluable:
        verdicts = ["NOT_EVALUABLE"]
    else:
        verdicts = [("UNION_SPEED_SUPPORTED" if (D1 and D2) else "UNION_SPEED_NOT_SUPPORTED")]
    verdicts += [("COST_OK" if D3 else "COST_HIGH"), ("SPECIFICITY_OK" if D4 else "SPECIFICITY_FAIL")]

    res = {"schema": "cain42.rsi_ho28.informative_crossing.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "seeds": seeds, "tasks": len(by_task), "informative_tasks": len(info),
           "evaluable": evaluable,
           "informative": summary, "full_sample": full, "cost": cost,
           "ratio_balanced_over_fixed": round(ratio, 4), "ratio_ci": ratio_ci,
           "ratio_maxdist_over_fixed": round(r_max, 4),
           "flags": {"D1": D1, "D2": D2, "D3": D3, "D4": D4},
           "verdict": " · ".join(verdicts), "raw_rows": rows}
    (OUT / "RSI_HO28_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-28 ===")
    print(f"tasks {len(by_task)} informative {len(info)} evaluable {evaluable}")
    for kind in ARMS:
        s = summary[kind]
        print(f"  {kind:15s} mean={s['mean_crossing']:6.3f} median={s['median_crossing']:5.1f} "
              f"reached={s['reached']}/{s['n']} cost={cost[kind]:.0f}")
    print("  BAL/FIX", round(ratio, 3), "CI", ratio_ci, "MAXDIST/FIX", round(r_max, 3))
    print("  flags", D1, D2, D3, D4, "->", res["verdict"])


if __name__ == "__main__":
    main()

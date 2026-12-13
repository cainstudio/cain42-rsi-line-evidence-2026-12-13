"""RSI-HO-39 — causal ablation of the union speedup.

HO-38 showed the HO-28 speedup is real (2.2-2.6x on held-out truth) but that its
STATED mechanism may be wrong: the balanced acquisition picks short inputs only
14.2% of the time even though they are 76.4% of the union space. That suggests
the gain comes from the acquisition criterion (min-largest-group), not from the
broader input space.

This study isolates the two factors by adding a same-criterion/pool-only arm.

Arms
----
  POOL_MAXDIST     max-distinct over the 48-input pool      (HO-28 FIXED)
  POOL_RANDOM      random order over the pool               (negative control)
  POOL_BALANCED    min-largest-group over the pool alone    (NEW: criterion only)
  UNION_BALANCED   min-largest-group over pool + short      (HO-28 winner)

Preregistered
-------------
Population: informative iff POOL_MAXDIST over-report at k=0 under T_rep > 1%.
Primary endpoint: mean crossing under T_fresh (held out from every arm), ratio

  A1  ratio = crossing(POOL_BALANCED) / crossing(UNION_BALANCED)
      CI upper < 1.0        -> UNION_NECESSARY  (broader space causally required)
      CI contains 1.0       -> UNION_NOT_NECESSARY (criterion alone suffices)
      CI lower > 1.0        -> UNION_HARMFUL
  A2  ratio = crossing(POOL_BALANCED) / crossing(POOL_RANDOM) CI upper < 0.667
      -> CRITERION_MATTERS
  A3  reached-rate(POOL_BALANCED) reported with the same CI machinery.

Prediction (falsifiable): the union space is a MINOR contributor, i.e. A1 returns
UNION_NOT_NECESSARY or an advantage smaller than 10%. If A1 returns
UNION_NECESSARY with ratio CI upper < 0.9, this prediction is falsified and
HO-28's stated mechanism stands.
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
from cain.ho10_power.phase_ho32_truth_repair import _fresh_inputs  # noqa: E402

OUT = REPO / "CAIN42_RSI_HO39_UNION_ABLATION_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
N_SEEDS = 50
TASKS_PER_SEED = 2
K_MAX = 12
CENSOR = K_MAX + 1
THRESH = 0.01
MIN_INFORMATIVE = 40
ALPHABET = [-3, 0, 1, 2, 3]
ARMS = ["POOL_MAXDIST", "POOL_RANDOM", "POOL_BALANCED", "UNION_BALANCED"]
TRUTHS = ["T_old", "T_rep", "T_fresh"]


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
        pool = _probe_pool(random.Random(f"ho24|p|{seed}|{k_i}"))
        union = pool + short
        fresh = _fresh_inputs(random.Random(f"ho39|f|{seed}|{k_i}"))

        def pairs_for(xs):
            seen, acc = set(), []
            for x in xs:
                t = tuple(x)
                if t in seen:
                    continue
                seen.add(t)
                try:
                    acc.append((x, true_fn(x)))
                except Exception:
                    pass
            return acc

        truth = {
            "T_old": {an: _matches(f, [p for p in ground]) for an, f in C},
            "T_rep": {an: _matches(f, pairs_for([x for x, _ in ground] + union + fresh)) for an, f in C},
            "T_fresh": {an: _matches(f, pairs_for(fresh)) for an, f in C},
        }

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

        def trace(kind):
            if kind.startswith("POOL"):
                P, inputs = pf, pool
            else:
                P, inputs = pu, union
            alive = [an for an, _ in C]
            used, alive_sets = set(), [list(alive)]
            for _ in range(K_MAX):
                if alive:
                    best, best_key = None, None
                    for j in range(len(inputs)):
                        if j in used:
                            continue
                        c = Counter(P[an][j] for an in alive)
                        if kind in ("POOL_BALANCED", "UNION_BALANCED"):
                            key = (max(c.values()), -len(c), j)
                        elif kind == "POOL_RANDOM":
                            key = (random.Random(f"ho28|r|{seed}|{k_i}|{j}").random(),)
                        else:
                            key = (-len(c), j)
                        if best_key is None or key < best_key:
                            best_key, best = key, j
                    used.add(best)
                    label = true_fn(inputs[best])
                    alive = [an for an in alive if P[an][best] == label]
                alive_sets.append(list(alive))

            curves = {}
            for t in TRUTHS:
                tr = truth[t]
                curves[t] = [round(sum(1 for an in s if not tr[an]) / len(s), 6) if s else 0.0
                             for s in alive_sets]
            return curves, len(C) * len(inputs)

        for kind in ARMS:
            curves, precompute = trace(kind)
            row = {"seed": seed, "k_i": k_i, "kind": kind, "precompute_evals": precompute}
            for t in TRUTHS:
                row[f"curve_{t}"] = curves[t]
                row[f"crossing_{t}"] = next(
                    (k for k, v in enumerate(curves[t]) if v <= THRESH), CENSOR)
            out.append(row)
    return out


def _boot_ratio(by_task, info, num, den, truth_key, seed, n=4000):
    rng = random.Random(seed)
    bs = []
    for _ in range(n):
        s = [info[rng.randrange(len(info))] for _ in range(len(info))]
        a_ = st.fmean([by_task[x][num][f"crossing_{truth_key}"] for x in s])
        b_ = st.fmean([by_task[x][den][f"crossing_{truth_key}"] for x in s])
        bs.append(a_ / b_ if b_ else float("inf"))
    bs.sort()
    return [round(bs[int(0.025 * n)], 4), round(bs[int(0.975 * n) - 1], 4)]


def main():
    beacon = get_drand_beacon()
    b = bytes.fromhex(beacon["randomness"])
    seeds, i = [], 0
    while len(seeds) < N_SEEDS:
        s = int.from_bytes(hashlib.sha256(b + b"|ho39|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 25000000
        if s not in seeds:
            seeds.append(s)
        i += 1

    pre = {
        "schema": "cain42.rsi_ho39.union_ablation.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-39-UNION-ABLATION",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Is HO-28's broader union input space causally necessary for the "
                    "query speedup, or does the min-largest-group criterion alone suffice?",
        "target": {"study": "RSI-HO-28-INFORMATIVE-CROSSING",
                   "stated_mechanism": "disagreement-directed witness selection over a "
                                       "broader input space",
                   "ho38_provenance": "UNION_BALANCED picks short inputs 14.2% of the time "
                                      "while they are 76.4% of the union space"},
        "seeds": seeds, "tasks": N_SEEDS * TASKS_PER_SEED,
        "k_max": K_MAX, "threshold": THRESH, "censoring": CENSOR,
        "truth_definitions": {
            "T_old": "ground only",
            "T_rep": "ground union battery union fresh",
            "T_fresh": "fresh only (held out from every arm; PRIMARY)",
        },
        "informative_rule": "POOL_MAXDIST over-report at k=0 under T_rep > 1%",
        "min_informative": MIN_INFORMATIVE,
        "arms": ARMS,
        "hypotheses": {
            "A1": "ratio crossing(POOL_BALANCED)/crossing(UNION_BALANCED) under T_fresh; "
                  "CI upper <1.0 -> UNION_NECESSARY, CI contains 1 -> UNION_NOT_NECESSARY, "
                  "CI lower >1.0 -> UNION_HARMFUL",
            "A2": "ratio crossing(POOL_BALANCED)/crossing(POOL_RANDOM) under T_fresh; "
                  "CI upper <0.667 -> CRITERION_MATTERS",
        },
        "prediction": "union space is a MINOR contributor: A1 returns UNION_NOT_NECESSARY "
                      "or an advantage <10%. A1 with CI upper <0.9 falsifies this.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho39_union_ablation.py",
            "cain/ho10_power/phase_ho22_witness_repair.py",
            "cain/ho10_power/phase_ho32_truth_repair.py",
            "cain/ho10_power/depth_closure.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pre_p = OUT / "RSI_HO39_PREREGISTRATION.json"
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
    info = [t for t in by_task if by_task[t]["POOL_MAXDIST"]["curve_T_rep"][0] > THRESH]
    evaluable = len(info) >= MIN_INFORMATIVE

    def stats(kind, truth_key):
        xs = [by_task[x][kind][f"crossing_{truth_key}"] for x in info]
        reached = [x for x in xs if x <= K_MAX]
        return {"mean": round(st.fmean(xs), 4) if xs else None,
                "median": st.median(xs) if xs else None,
                "reached": len(reached), "n": len(xs),
                "reached_rate": round(len(reached) / len(xs), 4) if xs else None}

    summary = {t: {k: stats(k, t) for k in ARMS} for t in TRUTHS}
    cost = {k: round(st.fmean([r["precompute_evals"] for r in rows if r["kind"] == k]), 1)
            for k in ARMS}

    r1 = round(summary["T_fresh"]["POOL_BALANCED"]["mean"] /
               max(1e-9, summary["T_fresh"]["UNION_BALANCED"]["mean"]), 4)
    r2 = round(summary["T_fresh"]["POOL_BALANCED"]["mean"] /
               max(1e-9, summary["T_fresh"]["POOL_RANDOM"]["mean"]), 4)
    ci1 = _boot_ratio(by_task, info, "POOL_BALANCED", "UNION_BALANCED", "T_fresh", 20261230)
    ci2 = _boot_ratio(by_task, info, "POOL_BALANCED", "POOL_RANDOM", "T_fresh", 20261231)

    if not evaluable:
        A1 = "NOT_EVALUABLE"
    elif ci1[1] < 1.0:
        A1 = "UNION_NECESSARY"
    elif ci1[0] > 1.0:
        A1 = "UNION_HARMFUL"
    else:
        A1 = "UNION_NOT_NECESSARY"
    A2 = bool(ci2[1] < 0.667) if evaluable else False
    prediction_upheld = bool(A1 == "UNION_NOT_NECESSARY" or r1 >= 0.9)

    res = {"schema": "cain42.rsi_ho39.union_ablation.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa,
           "wall_seconds": wall, "processes": 6,
           "seeds": seeds, "tasks": len(by_task),
           "informative_tasks": len(info), "evaluable": evaluable,
           "informative": summary, "cost": cost,
           "A1_ratio_pool_vs_union": r1, "A1_ci": ci1, "A1_verdict": A1,
           "A2_ratio_pool_vs_random": r2, "A2_ci": ci2, "A2_criterion_matters": A2,
           "prediction_upheld": prediction_upheld,
           "verdict": f"{A1} · {'CRITERION_MATTERS' if A2 else 'CRITERION_UNCLEAR'}",
           "raw_rows": rows}
    (OUT / "RSI_HO39_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-39 ===")
    print(f"tasks {len(by_task)} informative {len(info)} evaluable {evaluable}")
    for t in TRUTHS:
        s = summary[t]
        print(f"  {t:8s} " + "  ".join(f"{k}={s[k]['mean']:.3f}({s[k]['reached_rate']:.2f})"
                                       for k in ARMS))
    print(f"  cost {cost}")
    print(f"  A1 pool_bal/union_bal {r1} CI {ci1} -> {A1}")
    print(f"  A2 pool_bal/pool_rand {r2} CI {ci2} -> criterion_matters={A2}")
    print("  prediction_upheld:", prediction_upheld)
    print("  VERDICT:", res["verdict"])


if __name__ == "__main__":
    main()

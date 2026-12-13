"""RSI-HO-38 — instrument-sensitivity attack on the union-speedup result.

HO-28 is the programme's only clean positive: union witness selection needs
1.9x fewer labelled queries than fixed-pool selection to certify a program to
<=1% residual error (4.238 -> 2.214, ratio 0.522, CI [0.398, 0.700]).

That result was scored against `ground`, a ~85-input probe set drawn from the
SAME distribution family as the 48-input `pool` the FIXED arm selects witnesses
from. HO-32 later showed that such a "ground" is not a superset of the arm's
selection battery, and that repairing it changes measured gaps materially.

This study attacks HO-28 with its own instrument. Candidate sets, arms, witness
selection and query traces are IDENTICAL; only the scoring truth changes. Because
truth affects only the scoring of a fixed `alive` set, one run yields three
crossing curves per arm:

  T_old    ground only                     (reproduces HO-28's instrument)
  T_rep    ground union battery union fresh (strict superset of every arm's
                                             selection inputs; the HO-32 repair)
  T_fresh  fresh only                      (held out from every arm; pure gen.)

Preregistered cohorts
---------------------
  PAIRED  : HO-28's own 50 seeds x 2 tasks, re-scored (isolates the instrument)
  FRESH   : 50 new beacon-derived seeds x 2 tasks (independent draws)

Preregistered endpoints (per cohort, on the informative subset)
---------------------------------------------------------------
  informative iff FIXED over-report at k=0 under T_rep > 1%
  D1  ratio BALANCED/FIXED crossing under T_rep <= 0.667, bootstrap CI upper < 1.0
  D2  BALANCED reached-rate >= FIXED reached-rate + 0.15 under T_rep
  D3  BALANCED precompute evals <= 4.5x FIXED
  D4  BALANCED/FIXED <= MAXDIST/FIXED under T_rep

Decision
--------
  REPLICATES_REPAIRED_TRUTH   iff D1 and D2 on the FRESH cohort
  PARTIAL_REPAIRED_TRUTH      iff D1 or D2 on the FRESH cohort but both on PAIRED
  FALSIFIED_REPAIRED_TRUTH    otherwise
  NOT_EVALUABLE               if either cohort has < 40 informative tasks

Directional prediction (falsifiable): the ratio tested under T_rep is LARGER
(effect weaker) than under T_old, because fresh held-out probes add residual
error that is independent of acquisition choice and therefore dilutes the
difference. If T_rep ratio <= T_old ratio, the published effect is stronger
than claimed, not weaker.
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

OUT = REPO / "CAIN42_RSI_HO38_REPAIRED_TRUTH_SPEEDUP_2026-12-12"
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
TRUTHS = ["T_old", "T_rep", "T_fresh"]


def _short_inputs():
    return [list(t) for n in (1, 2, 3) for t in itertools.product(ALPHABET, repeat=n)]


def _job(arg):
    cohort, seed = arg
    l1 = build_atom_catalog(depth=2)
    l2, _ = extend(l1, BASE_OPS)
    cat = extend(l2, BASE_OPS)[0]
    atoms = list(cat.items())
    short = _short_inputs()
    out = []
    for k_i in range(TASKS_PER_SEED):
        # identical task construction and probe tags to HO-28 (T_old reproduction)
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

        ground_rng = random.Random(f"ho24|g|{seed}|{k_i}")
        ground = _ground(ground_rng, true_fn)
        pool = _probe_pool(random.Random(f"ho24|p|{seed}|{k_i}"))
        union = pool + short
        fresh = _fresh_inputs(random.Random(f"ho38|f|{seed}|{k_i}"))

        # three frozen truth definitions; T_rep is a strict superset of every
        # arm's selection inputs (FIXED subset of pool; UNION subset of union).
        def pairs_for(xs):
            seen, out_pairs = set(), []
            for x in xs:
                t = tuple(x)
                if t in seen:
                    continue
                seen.add(t)
                try:
                    out_pairs.append((x, true_fn(x)))
                except Exception:
                    pass
            return out_pairs

        ground_pairs = [(x, y) for x, y in ground]
        battery_pairs = pairs_for(union)
        fresh_pairs = pairs_for(fresh)
        rep_pairs = pairs_for([x for x, _ in ground_pairs] + union + fresh)
        truth_sets = {"T_old": ground_pairs, "T_rep": rep_pairs, "T_fresh": fresh_pairs}
        truth = {t: {an: _matches(f, truth_sets[t]) for an, f in C} for t in TRUTHS}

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
            P, inputs = (pf, pool) if kind == "FIXED" else (pu, union)
            alive = [an for an, _ in C]
            used = set()
            alive_sets = [list(alive)]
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
                alive_sets.append(list(alive))

            curves = {}
            for t in TRUTHS:
                tr = truth[t]
                curve = []
                for s in alive_sets:
                    if not s:
                        curve.append(0.0)
                    else:
                        curve.append(sum(1 for an in s if not tr[an]) / len(s))
                curves[t] = [round(v, 6) for v in curve]
            return curves, len(C) * len(inputs)

        for kind in ARMS:
            curves, precompute = trace(kind)
            row = {"cohort": cohort, "seed": seed, "k_i": k_i, "kind": kind,
                   "precompute_evals": precompute}
            for t in TRUTHS:
                curve = curves[t]
                row[f"curve_{t}"] = curve
                row[f"crossing_{t}"] = next(
                    (k for k, v in enumerate(curve) if v <= THRESH), CENSOR)
            out.append(row)
    return out


def _boot_ratio(by_task, info, kind, truth_key, seed, n=4000):
    rng = random.Random(seed)
    bs = []
    for _ in range(n):
        s = [info[rng.randrange(len(info))] for _ in range(len(info))]
        b_ = st.fmean([by_task[t][kind][f"crossing_{truth_key}"] for t in s])
        f_ = st.fmean([by_task[t]["FIXED"][f"crossing_{truth_key}"] for t in s])
        bs.append(b_ / f_ if f_ else float("inf"))
    bs.sort()
    return [round(bs[int(0.025 * n)], 4), round(bs[int(0.975 * n) - 1], 4)]


def _cohort_report(rows, cohort, tag):
    by_task = {}
    for r in rows:
        by_task.setdefault((r["seed"], r["k_i"]), {})[r["kind"]] = r
    info = [t for t in by_task if by_task[t]["FIXED"]["curve_T_rep"][0] > THRESH]

    def stats(kind, truth_key, subset):
        xs = [by_task[t][kind][f"crossing_{truth_key}"] for t in subset]
        reached = [x for x in xs if x <= K_MAX]
        return {"mean": round(st.fmean(xs), 4) if xs else None,
                "median": st.median(xs) if xs else None,
                "reached": len(reached), "n": len(xs),
                "reached_rate": round(len(reached) / len(xs), 4) if xs else None}

    summary = {t: {k: stats(k, t, info) for k in ARMS} for t in TRUTHS}
    full = {t: {k: stats(k, t, list(by_task)) for k in ARMS} for t in TRUTHS}
    cost = {k: round(st.fmean([r["precompute_evals"] for r in rows if r["kind"] == k]), 1)
            for k in ARMS}
    ratio = {t: round(summary[t]["UNION_BALANCED"]["mean"] /
                      max(1e-9, summary[t]["FIXED"]["mean"]), 4) for t in TRUTHS}
    ci = {t: _boot_ratio(by_task, info, "UNION_BALANCED", t, 20261220 + i)
          for i, t in enumerate(TRUTHS)}
    r_max = {t: round(summary[t]["UNION_MAXDIST"]["mean"] /
                      max(1e-9, summary[t]["FIXED"]["mean"]), 4) for t in TRUTHS}
    D1 = bool(len(info) >= MIN_INFORMATIVE and ratio["T_rep"] <= 0.667 and ci["T_rep"][1] < 1.0)
    D2 = bool(len(info) >= MIN_INFORMATIVE and summary["T_rep"]["UNION_BALANCED"]["reached_rate"]
              >= summary["T_rep"]["FIXED"]["reached_rate"] + 0.15)
    D3 = bool(cost["UNION_BALANCED"] <= 4.5 * cost["FIXED"])
    D4 = bool(ratio["T_rep"] <= r_max["T_rep"] + 1e-9)
    return {"cohort": cohort, "tag": tag, "tasks": len(by_task),
            "informative_tasks": len(info),
            "evaluable": bool(len(info) >= MIN_INFORMATIVE),
            "informative": summary, "full_sample": full, "cost": cost,
            "ratio_balanced_over_fixed": ratio, "ratio_ci": ci,
            "ratio_maxdist_over_fixed": r_max,
            "flags": {"D1": D1, "D2": D2, "D3": D3, "D4": D4},
            "prediction_direction_upheld": bool(ratio["T_rep"] > ratio["T_old"])}


def _paired_seeds():
    p = REPO / "CAIN42_RSI_HO28_INFORMATIVE_CROSSING_2026-12-12" / "RSI_HO28_PREREGISTRATION.json"
    return [int(s) for s in json.loads(p.read_text())["seeds"]]


def _fresh_seeds():
    beacon = get_drand_beacon()
    b = bytes.fromhex(beacon["randomness"])
    seeds, i = [], 0
    while len(seeds) < N_SEEDS:
        s = int.from_bytes(hashlib.sha256(b + b"|ho38|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 24000000
        if s not in seeds:
            seeds.append(s)
        i += 1
    return seeds, beacon


def main():
    paired = _paired_seeds()
    fresh, beacon = _fresh_seeds()

    pre = {
        "schema": "cain42.rsi_ho38.repaired_truth_speedup.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-38-REPAIRED-TRUTH-SPEEDUP",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does HO-28's 1.9x union-vs-fixed query speedup survive when residual "
                    "error is scored on a truth set that is a strict superset of every arm's "
                    "witness-selection battery?",
        "target_claim": {"study": "RSI-HO-28-INFORMATIVE-CROSSING",
                         "ratio": 0.5225, "ci": [0.398, 0.7],
                         "verdict": "UNION_SPEED_SUPPORTED · COST_OK · SPECIFICITY_OK"},
        "cohorts": {"PAIRED": paired, "FRESH": fresh},
        "tasks_per_cohort": N_SEEDS * TASKS_PER_SEED,
        "k_max": K_MAX, "threshold": THRESH, "censoring": CENSOR,
        "truth_definitions": {
            "T_old": "ground only (HO-28 instrument)",
            "T_rep": "ground union (pool union short) union fresh (HO-32 repair)",
            "T_fresh": "fresh only (held out from every arm)",
        },
        "informative_rule": "FIXED over-report at k=0 under T_rep > 1%",
        "min_informative": MIN_INFORMATIVE,
        "arms": ARMS,
        "hypotheses": {
            "D1": "ratio BALANCED/FIXED crossing under T_rep <= 0.667, bootstrap CI upper < 1.0",
            "D2": "BALANCED reached-rate >= FIXED reached-rate + 0.15 under T_rep",
            "D3": "BALANCED precompute evals <= 4.5x FIXED",
            "D4": "BALANCED/FIXED <= MAXDIST/FIXED under T_rep",
        },
        "decision": "REPLICATES_REPAIRED_TRUTH iff D1 and D2 on FRESH; "
                    "PARTIAL_REPAIRED_TRUTH iff (D1 or D2) on FRESH and both on PAIRED; "
                    "FALSIFIED_REPAIRED_TRUTH otherwise; NOT_EVALUABLE if either cohort "
                    "has <40 informative tasks.",
        "prediction": "ratio(T_rep) > ratio(T_old): held-out probes dilute the gap. "
                      "If ratio(T_rep) <= ratio(T_old) the published effect is stronger than claimed.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho38_repaired_truth_speedup.py",
            "cain/ho10_power/phase_ho22_witness_repair.py",
            "cain/ho10_power/phase_ho32_truth_repair.py",
            "cain/ho10_power/depth_closure.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pre_p = OUT / "RSI_HO38_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    jobs = [("PAIRED", s) for s in paired] + [("FRESH", s) for s in fresh]
    with mp.get_context("fork").Pool(6, maxtasksperchild=2) as pool:
        results = pool.map(_job, jobs, chunksize=1)
    wall = round(time.perf_counter() - t0, 2)
    rows = [r for j in results for r in j]

    paired_rows = [r for r in rows if r["cohort"] == "PAIRED"]
    fresh_rows = [r for r in rows if r["cohort"] == "FRESH"]
    rep_paired = _cohort_report(paired_rows, "PAIRED", "HO-28 seeds, re-scored")
    rep_fresh = _cohort_report(fresh_rows, "FRESH", "independent draws")
    reports = {"PAIRED": rep_paired, "FRESH": rep_fresh}

    def both(rep):
        return rep["flags"]["D1"] and rep["flags"]["D2"]

    if not (rep_paired["evaluable"] and rep_fresh["evaluable"]):
        verdict = "NOT_EVALUABLE"
    elif both(rep_fresh):
        verdict = "REPLICATES_REPAIRED_TRUTH"
    elif (rep_fresh["flags"]["D1"] or rep_fresh["flags"]["D2"]) and both(rep_paired):
        verdict = "PARTIAL_REPAIRED_TRUTH"
    else:
        verdict = "FALSIFIED_REPAIRED_TRUTH"

    res = {"schema": "cain42.rsi_ho38.repaired_truth_speedup.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa,
           "wall_seconds": wall, "processes": 6,
           "truth_sizes": {
               "note": "per-task sizes vary; see raw rows for precompute counts",
               "T_old": "ground (~85)",
               "T_rep": "ground + battery(203) + fresh(~120), deduplicated",
               "T_fresh": "fresh (~120)",
           },
           "cohorts": reports, "verdict": verdict,
           "raw_rows": rows}
    (OUT / "RSI_HO38_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-38 ===")
    for name, rep in reports.items():
        print(f"[{name}] tasks {rep['tasks']} informative {rep['informative_tasks']} "
              f"evaluable {rep['evaluable']}")
        for t in TRUTHS:
            s = rep["informative"][t]
            print(f"  {t:8s} FIXED={s['FIXED']['mean']:6.3f} BAL={s['UNION_BALANCED']['mean']:6.3f} "
                  f"ratio={rep['ratio_balanced_over_fixed'][t]:5.3f} "
                  f"CI={rep['ratio_ci'][t]} "
                  f"reached FIXED={s['FIXED']['reached_rate']:.3f} BAL={s['UNION_BALANCED']['reached_rate']:.3f}")
        print(f"  flags {rep['flags']} prediction_upheld={rep['prediction_direction_upheld']}")
    print("  VERDICT:", verdict)


if __name__ == "__main__":
    main()

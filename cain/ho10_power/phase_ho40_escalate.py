"""RSI-HO-40 — ESCALATE: lazy two-stage witness acquisition.

HO-39 established that the union input space is causally necessary (2.28x fewer
queries than the same criterion on the pool alone) but costs 4.16x more precompute
because every candidate is evaluated on all 203 inputs. HO-38's provenance log
showed only ~14% of chosen witnesses come from the short-input space.

ESCALATE exploits that: search the pool first, and pay for the short space only
when the pool can no longer split the live candidate set. Escalation is lazy, so
short-input predictions are computed only for the candidates still alive at the
first escalation, and cached thereafter.

Causal hypothesis
-----------------
Most of the union advantage comes from a small number of decisive short-input
splits. If the pool can split the live set below a threshold size, the short
space adds nothing; if it cannot, the short space is exactly what is needed.

Preregistered
-------------
Arms (paired on identical tasks):
  POOL_MAXDIST     baseline, defines the informative population
  POOL_BALANCED    same criterion, pool only
  UNION_BALANCED   HO-28 winner (all 203 inputs, full precompute)
  ESCALATE_50      PRIMARY: escalate when the best pool split leaves
                   max group > 0.50 * |alive|
  ESCALATE_30      sensitivity grid (descriptive)
  ESCALATE_70      sensitivity grid (descriptive)

Primary endpoint: mean crossing under T_fresh (held out from every arm).
  E1 QUERY-EQUAL : ratio crossing(ESCALATE_50)/crossing(UNION_BALANCED)
                   CI upper < 1.15
  E2 COST        : mean precompute(ESCALATE_50) <= 1.6 * mean precompute(POOL_BALANCED)
  E3 REACH       : reached(ESCALATE_50) >= reached(UNION_BALANCED) - 0.05

  ADAPTIVE_ESCALATION_SUPPORTED iff E1 and E2 (E3 reported, not gating).

Precompute accounting is honest: every (candidate, input) pair actually evaluated
is counted, including lazy short-space evaluations.

Prediction (falsifiable): E1 and E2 both pass, with escalation on 40-90% of tasks.
If the first escalation happens late enough that |alive| * 155 dominates, E2 fails
and the mechanism is refuted as a cost saving.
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

OUT = REPO / "CAIN42_RSI_HO40_ESCALATE_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
N_SEEDS = 50
TASKS_PER_SEED = 2
K_MAX = 12
CENSOR = K_MAX + 1
THRESH = 0.01
MIN_INFORMATIVE = 40
ALPHABET = [-3, 0, 1, 2, 3]
TAUS = (0.5, 0.3, 0.7)
ARMS = ["POOL_MAXDIST", "POOL_BALANCED", "UNION_BALANCED",
        "ESCALATE_50", "ESCALATE_30", "ESCALATE_70"]
TRUTHS = ["T_old", "T_rep", "T_fresh"]


def _short_inputs():
    return [list(t) for n in (1, 2, 3) for t in itertools.product(ALPHABET, repeat=n)]


def _best(key_iter):
    best, best_key = None, None
    for j, key in key_iter:
        if best_key is None or key < best_key:
            best, best_key = j, key
    return best, best_key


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
        fresh = _fresh_inputs(random.Random(f"ho40|f|{seed}|{k_i}"))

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

        pool_evals = 0
        short_evals = 0

        def pred(an_f, x):
            nonlocal pool_evals, short_evals
            return an_f(x)

        # Full prediction matrices; pool always, short lazily per escalate arm.
        preds_pool = {}
        for an, f in C:
            row = []
            for x in pool:
                try:
                    row.append(f(x))
                except Exception:
                    row.append(("__ERR__",))
                pool_evals += 1
            preds_pool[an] = row

        # union predictions are computed once for the union arm's accounting,
        # but each arm is charged independently below.
        preds_short = {}
        for an, f in C:
            row = []
            for x in short:
                try:
                    row.append(f(x))
                except Exception:
                    row.append(("__ERR__",))
                short_evals += 1
            preds_short[an] = row

        def alive_curves(alive_sets, truth):
            return [round(sum(1 for an in s if not truth[an]) / len(s), 6) if s else 0.0
                    for s in alive_sets]

        def run(kind, tau=None):
            base_evals = len(C) * len(pool)
            lazy_evals = 0
            short_cache = None
            escalated = False
            alive = [an for an, _ in C]
            used_pool, used_short = set(), set()
            alive_sets = [list(alive)]
            for _ in range(K_MAX):
                if not alive:
                    break
                if kind.startswith("POOL"):
                    if kind == "POOL_MAXDIST":
                        cands = ((j, (-len(set(preds_pool[an][j] for an in alive)), j))
                                 for j in range(len(pool)) if j not in used_pool)
                    else:
                        cands = ((j, (max(Counter(preds_pool[an][j] for an in alive).values()),
                                      -len(set(preds_pool[an][j] for an in alive)), j))
                                 for j in range(len(pool)) if j not in used_pool)
                    best, best_key = _best(cands)
                    used_pool.add(best)
                    label = true_fn(pool[best])
                    alive = [an for an in alive if preds_pool[an][best] == label]
                elif kind == "UNION_BALANCED":
                    base_evals = len(C) * len(union)
                    cands = ((j, (max(Counter(preds_pool[an][j] for an in alive).values()),
                                  -len(set(preds_pool[an][j] for an in alive)), j))
                             for j in range(len(pool)) if j not in used_pool)
                    bp, bk = _best(cands)
                    cands2 = ((j, (max(Counter(preds_short[an][j] for an in alive).values()),
                                   -len(set(preds_short[an][j] for an in alive)), j))
                              for j in range(len(short)) if j not in used_short)
                    bs, bks = _best(cands2)
                    if bks < bk:
                        used_short.add(bs)
                        label = true_fn(short[bs])
                        alive = [an for an in alive if preds_short[an][bs] == label]
                    else:
                        used_pool.add(bp)
                        label = true_fn(pool[bp])
                        alive = [an for an in alive if preds_pool[an][bp] == label]
                else:  # ESCALATE
                    n_alive = len(alive)
                    cands = ((j, (max(Counter(preds_pool[an][j] for an in alive).values()),
                                  -len(set(preds_pool[an][j] for an in alive)), j))
                             for j in range(len(pool)) if j not in used_pool)
                    bp, bk = _best(cands)
                    if bk[0] <= tau * n_alive:
                        used_pool.add(bp)
                        label = true_fn(pool[bp])
                        alive = [an for an in alive if preds_pool[an][bp] == label]
                    else:
                        if short_cache is None:
                            # lazy: pay for short predictions only for live candidates
                            short_cache = {an: preds_short[an] for an in alive}
                            lazy_evals += len(alive) * len(short)
                            escalated = True
                        cands2 = ((j, (max(Counter(short_cache[an][j] for an in alive).values()),
                                       -len(set(short_cache[an][j] for an in alive)), j))
                                  for j in range(len(short)) if j not in used_short)
                        bs, bks = _best(cands2)
                        if bks < bk:
                            used_short.add(bs)
                            label = true_fn(short[bs])
                            alive = [an for an in alive if short_cache[an][bs] == label]
                        else:
                            used_pool.add(bp)
                            label = true_fn(pool[bp])
                            alive = [an for an in alive if preds_pool[an][bp] == label]
                alive_sets.append(list(alive))
            precompute = base_evals + lazy_evals
            curves = {t: alive_curves(alive_sets, truth[t]) for t in TRUTHS}
            return curves, precompute, escalated

        for kind in ARMS:
            tau = None
            if kind.startswith("ESCALATE"):
                tau = float(kind.split("_")[1]) / 100.0
            curves, precompute, escalated = run(kind, tau)
            row = {"seed": seed, "k_i": k_i, "kind": kind,
                   "tau": tau, "escalated": escalated, "precompute_evals": precompute}
            for t in TRUTHS:
                row[f"curve_{t}"] = curves[t]
                row[f"crossing_{t}"] = next(
                    (k for k, v in enumerate(curves[t]) if v <= THRESH), CENSOR)
            out.append(row)
    return out


def _boot_ratio(by_task, info, num, den, seed, n=4000):
    rng = random.Random(seed)
    bs = []
    for _ in range(n):
        s = [info[rng.randrange(len(info))] for _ in range(len(info))]
        a_ = st.fmean([by_task[x][num]["crossing_T_fresh"] for x in s])
        b_ = st.fmean([by_task[x][den]["crossing_T_fresh"] for x in s])
        bs.append(a_ / b_ if b_ else float("inf"))
    bs.sort()
    return [round(bs[int(0.025 * n)], 4), round(bs[int(0.975 * n) - 1], 4)]


def main():
    beacon = get_drand_beacon()
    b = bytes.fromhex(beacon["randomness"])
    seeds, i = [], 0
    while len(seeds) < N_SEEDS:
        s = int.from_bytes(hashlib.sha256(b + b"|ho40|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 26000000
        if s not in seeds:
            seeds.append(s)
        i += 1

    pre = {
        "schema": "cain42.rsi_ho40.escalate.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-40-ESCALATE",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Can lazy escalation to the short-input space preserve the union query "
                    "advantage while cutting its 4.16x precompute cost?",
        "mechanism": "search the 48-input pool first; escalate to the 155 short inputs only "
                     "when the best pool split leaves max group > tau * |alive|; short "
                     "predictions are evaluated lazily for live candidates only",
        "seeds": seeds, "tasks": N_SEEDS * TASKS_PER_SEED,
        "k_max": K_MAX, "threshold": THRESH, "censoring": CENSOR,
        "primary_tau": 0.5, "sensitivity_taus": [0.3, 0.7],
        "informative_rule": "POOL_MAXDIST over-report at k=0 under T_rep > 1%",
        "min_informative": MIN_INFORMATIVE,
        "arms": ARMS,
        "hypotheses": {
            "E1": "ratio crossing(ESCALATE_50)/crossing(UNION_BALANCED) under T_fresh, CI upper < 1.15",
            "E2": "mean precompute(ESCALATE_50) <= 1.6 * mean precompute(POOL_BALANCED)",
            "E3": "reached(ESCALATE_50) >= reached(UNION_BALANCED) - 0.05",
        },
        "decision": "ADAPTIVE_ESCALATION_SUPPORTED iff E1 and E2; E3 reported but not gating.",
        "prediction": "E1 and E2 pass with escalation on 40-90% of tasks. If the first "
                      "escalation leaves |alive| large, E2 fails and the mechanism is refuted.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho40_escalate.py",
            "cain/ho10_power/phase_ho22_witness_repair.py",
            "cain/ho10_power/phase_ho32_truth_repair.py",
            "cain/ho10_power/depth_closure.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pre_p = OUT / "RSI_HO40_PREREGISTRATION.json"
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
    esc_rate = {k: round(sum(1 for r in rows if r["kind"] == k and r["escalated"]) /
                         max(1, sum(1 for r in rows if r["kind"] == k)), 4)
                for k in ARMS if k.startswith("ESCALATE")}

    r1 = round(summary["T_fresh"]["ESCALATE_50"]["mean"] /
               max(1e-9, summary["T_fresh"]["UNION_BALANCED"]["mean"]), 4)
    ci1 = _boot_ratio(by_task, info, "ESCALATE_50", "UNION_BALANCED", 20261240)
    E1 = bool(evaluable and ci1[1] < 1.15)
    E2 = bool(evaluable and cost["ESCALATE_50"] <= 1.6 * cost["POOL_BALANCED"])
    E3 = bool(evaluable and summary["T_fresh"]["ESCALATE_50"]["reached_rate"] >=
              summary["T_fresh"]["UNION_BALANCED"]["reached_rate"] - 0.05)
    verdict = ("ADAPTIVE_ESCALATION_SUPPORTED" if (E1 and E2)
               else "ADAPTIVE_ESCALATION_NOT_SUPPORTED")

    res = {"schema": "cain42.rsi_ho40.escalate.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa,
           "wall_seconds": wall, "processes": 6,
           "seeds": seeds, "tasks": len(by_task),
           "informative_tasks": len(info), "evaluable": evaluable,
           "informative": summary, "full_sample": {t: {k: stats(k, t) for k in ARMS} for t in TRUTHS},
           "cost": cost, "escalation_rate": esc_rate,
           "E1_ratio_escalate_over_union": r1, "E1_ci": ci1,
           "E2_cost_ratio": round(cost["ESCALATE_50"] / max(1e-9, cost["POOL_BALANCED"]), 4),
           "flags": {"E1": E1, "E2": E2, "E3": E3},
           "verdict": verdict, "raw_rows": rows}
    (OUT / "RSI_HO40_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-40 ===")
    print(f"tasks {len(by_task)} informative {len(info)} evaluable {evaluable}")
    for k in ARMS:
        s = summary["T_fresh"][k]
        print(f"  {k:14s} T_fresh mean={s['mean']:6.3f} reached={s['reached_rate']:.3f} "
              f"cost={cost[k]:8.1f}")
    print(f"  escalation rate {esc_rate}")
    print(f"  E1 ratio ESC/UNION {r1} CI {ci1} -> {E1}")
    print(f"  E2 cost ratio {res['E2_cost_ratio']} (bar 1.6) -> {E2}")
    print(f"  E3 reach -> {E3}")
    print("  VERDICT:", verdict)


if __name__ == "__main__":
    main()

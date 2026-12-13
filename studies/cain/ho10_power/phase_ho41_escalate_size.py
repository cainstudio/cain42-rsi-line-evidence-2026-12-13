"""RSI-HO-41 — ESCALATE_SIZE: gate laziness on absolute uncertainty.

HO-40's ESCALATE failed E2 (cost 4.04x, bar 1.6x) because its trigger used a
RELATIVE criterion (max group > tau * |alive|) evaluated at step 0, when the live
set is largest (mean |C| ~ 99). No single pool input splits 99 candidates in half,
so the trigger fired immediately on 99% of tasks and lazy evaluation degenerated
to full union precompute.

Diagnosis: gate on ABSOLUTE remaining uncertainty instead. Use the short-input
space as a TERMINAL TIE-BREAKER: escalate only when the live set has shrunk to
|alive| <= m.

Arms
----
  POOL_MAXDIST       baseline, defines the informative population
  POOL_BALANCED      same criterion, pool only
  UNION_BALANCED     HO-28 winner (full 203-input precompute)
  ESCALATE_SIZE_2/4/6  escalate when |alive| <= m (primary m=4)

Preregistered
-------------
  F1 QUERY-EQUAL : ratio crossing(ESC_4)/crossing(UNION_BALANCED) under T_fresh,
                   CI upper < 1.15
  F2 COST        : mean precompute(ESC_4) <= 1.6 * mean precompute(POOL_BALANCED)
  F3 DEFERRED    : among escalating tasks, fraction whose first escalation step
                   is >= 2 is >= 0.90 (the trigger is genuinely late)

  TERMINAL_TIEBREAK_SUPPORTED iff F1 and F2. F3 is diagnostic.

Competing explanations
----------------------
  H-timing     : HO-40 failed only because the trigger fired too early. Then
                 ESC_4 preserves queries at near-pool cost -> F1 and F2 pass.
  H-early-value: short inputs carry discriminative value early, so deferring them
                 loses queries -> F1 fails even if F2 passes.

Prediction (falsifiable): F1 and F2 both pass, escalation on 30-95% of tasks, and
F3 passes. If F2 passes and F1 fails, the union speedup is irreducibly bought with
precompute - a clean limit rather than a failed engineering attempt.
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

OUT = REPO / "CAIN42_RSI_HO41_ESCALATE_SIZE_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
N_SEEDS = 50
TASKS_PER_SEED = 2
K_MAX = 12
CENSOR = K_MAX + 1
THRESH = 0.01
MIN_INFORMATIVE = 40
ALPHABET = [-3, 0, 1, 2, 3]
MS = (2, 4, 6)
PRIMARY_M = 4
ARMS = ["POOL_MAXDIST", "POOL_BALANCED", "UNION_BALANCED",
        "ESCALATE_SIZE_2", "ESCALATE_SIZE_4", "ESCALATE_SIZE_6"]
TRUTHS = ["T_old", "T_rep", "T_fresh"]


def _short_inputs():
    return [list(t) for n in (1, 2, 3) for t in itertools.product(ALPHABET, repeat=n)]


def _best(pairs):
    best, best_key = None, None
    for j, key in pairs:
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
        fresh = _fresh_inputs(random.Random(f"ho41|f|{seed}|{k_i}"))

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
            "T_old": {an: _matches(f, ground) for an, f in C},
            "T_rep": {an: _matches(f, pairs_for([x for x, _ in ground] + union + fresh)) for an, f in C},
            "T_fresh": {an: _matches(f, pairs_for(fresh)) for an, f in C},
        }

        preds_pool, preds_short = {}, {}
        for an, f in C:
            row = []
            for x in pool:
                try:
                    row.append(f(x))
                except Exception:
                    row.append(("__ERR__",))
            preds_pool[an] = row
            row = []
            for x in short:
                try:
                    row.append(f(x))
                except Exception:
                    row.append(("__ERR__",))
            preds_short[an] = row

        def curves_of(alive_sets, t):
            tr = truth[t]
            return [round(sum(1 for an in s if not tr[an]) / len(s), 6) if s else 0.0
                    for s in alive_sets]

        def run(kind):
            m = int(kind.split("_")[-1]) if kind.startswith("ESCALATE_SIZE") else None
            alive = [an for an, _ in C]
            used_pool, used_short = set(), set()
            short_cache = None
            escalated, first_esc_step, alive_at_esc = False, None, None
            cost = len(C) * (len(union) if kind == "UNION_BALANCED" else len(pool))
            alive_sets = [list(alive)]
            for step in range(K_MAX):
                # always pad, so every curve has K_MAX+1 entries
                if not alive:
                    alive_sets.append([])
                    continue
                pool_pairs = ((j, (max(Counter(preds_pool[an][j] for an in alive).values()),
                                   -len(set(preds_pool[an][j] for an in alive)), j))
                              for j in range(len(pool)) if j not in used_pool)
                if kind == "POOL_MAXDIST":
                    pool_pairs = ((j, (-len(set(preds_pool[an][j] for an in alive)), j))
                                  for j in range(len(pool)) if j not in used_pool)
                bp, bk = _best(pool_pairs)

                if kind == "UNION_BALANCED":
                    short_pairs = ((j, (max(Counter(preds_short[an][j] for an in alive).values()),
                                        -len(set(preds_short[an][j] for an in alive)), j))
                                   for j in range(len(short)) if j not in used_short)
                    bs, bks = _best(short_pairs)
                    if bks < bk:
                        used_short.add(bs)
                        label = true_fn(short[bs])
                        alive = [an for an in alive if preds_short[an][bs] == label]
                    else:
                        used_pool.add(bp)
                        label = true_fn(pool[bp])
                        alive = [an for an in alive if preds_pool[an][bp] == label]
                elif kind.startswith("ESCALATE_SIZE") and (escalated or len(alive) <= m):
                    if not escalated:
                        escalated, first_esc_step, alive_at_esc = True, step, len(alive)
                        short_cache = {an: preds_short[an] for an in alive}
                        cost += len(alive) * len(short)
                    short_pairs = ((j, (max(Counter(short_cache[an][j] for an in alive).values()),
                                        -len(set(short_cache[an][j] for an in alive)), j))
                                   for j in range(len(short)) if j not in used_short)
                    bs, bks = _best(short_pairs)
                    if bks < bk:
                        used_short.add(bs)
                        label = true_fn(short[bs])
                        alive = [an for an in alive if short_cache[an][bs] == label]
                    else:
                        used_pool.add(bp)
                        label = true_fn(pool[bp])
                        alive = [an for an in alive if preds_pool[an][bp] == label]
                else:
                    used_pool.add(bp)
                    label = true_fn(pool[bp])
                    alive = [an for an in alive if preds_pool[an][bp] == label]
                alive_sets.append(list(alive))

            curves = {t: curves_of(alive_sets, t) for t in TRUTHS}
            return curves, cost, escalated, first_esc_step, alive_at_esc

        for kind in ARMS:
            curves, cost, escalated, step_esc, alive_esc = run(kind)
            row = {"seed": seed, "k_i": k_i, "kind": kind, "precompute_evals": cost,
                   "escalated": escalated, "first_escalation_step": step_esc,
                   "alive_at_escalation": alive_esc}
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
        s = int.from_bytes(hashlib.sha256(b + b"|ho41|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 27000000
        if s not in seeds:
            seeds.append(s)
        i += 1

    pre = {
        "schema": "cain42.rsi_ho41.escalate_size.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-41-ESCALATE-SIZE",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does gating laziness on ABSOLUTE remaining uncertainty (|alive| <= m) "
                    "preserve the union query advantage at near-pool precompute cost?",
        "repairs": {"study": "RSI-HO-40-ESCALATE",
                    "defect": "relative trigger max_group > tau*|alive| fired at step 0 on "
                              "99% of tasks because mean |C| ~ 99, degenerating to union cost"},
        "seeds": seeds, "tasks": N_SEEDS * TASKS_PER_SEED,
        "k_max": K_MAX, "threshold": THRESH, "censoring": CENSOR,
        "ms": list(MS), "primary_m": PRIMARY_M,
        "informative_rule": "POOL_MAXDIST over-report at k=0 under T_rep > 1%",
        "min_informative": MIN_INFORMATIVE,
        "arms": ARMS,
        "hypotheses": {
            "F1": "ratio crossing(ESCALATE_SIZE_4)/crossing(UNION_BALANCED) under T_fresh, CI upper < 1.15",
            "F2": "mean precompute(ESCALATE_SIZE_4) <= 1.6 * mean precompute(POOL_BALANCED)",
            "F3": "among escalating tasks, fraction with first escalation step >= 2 is >= 0.90",
        },
        "decision": "TERMINAL_TIEBREAK_SUPPORTED iff F1 and F2; F3 is diagnostic.",
        "prediction": "F1 and F2 pass, escalation on 30-95% of tasks, F3 passes. If F2 passes "
                      "and F1 fails, the union speedup is irreducibly bought with precompute.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho41_escalate_size.py",
            "cain/ho10_power/phase_ho22_witness_repair.py",
            "cain/ho10_power/phase_ho32_truth_repair.py",
            "cain/ho10_power/depth_closure.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pre_p = OUT / "RSI_HO41_PREREGISTRATION.json"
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
    deferred = {}
    for k in ARMS:
        if not k.startswith("ESCALATE"):
            continue
        esc = [r for r in rows if r["kind"] == k and r["escalated"]]
        deferred[k] = round(sum(1 for r in esc if r["first_escalation_step"] is not None
                               and r["first_escalation_step"] >= 2) / len(esc), 4) if esc else None

    prim = "ESCALATE_SIZE_4"
    r1 = round(summary["T_fresh"][prim]["mean"] /
               max(1e-9, summary["T_fresh"]["UNION_BALANCED"]["mean"]), 4)
    ci1 = _boot_ratio(by_task, info, prim, "UNION_BALANCED", 20261250)
    F1 = bool(evaluable and ci1[1] < 1.15)
    F2 = bool(evaluable and cost[prim] <= 1.6 * cost["POOL_BALANCED"])
    F3 = bool(deferred[prim] is not None and deferred[prim] >= 0.90)
    verdict = "TERMINAL_TIEBREAK_SUPPORTED" if (F1 and F2) else "TERMINAL_TIEBREAK_NOT_SUPPORTED"

    res = {"schema": "cain42.rsi_ho41.escalate_size.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa,
           "wall_seconds": wall, "processes": 6,
           "seeds": seeds, "tasks": len(by_task),
           "informative_tasks": len(info), "evaluable": evaluable,
           "informative": summary, "cost": cost,
           "escalation_rate": esc_rate, "deferred_fraction": deferred,
           "F1_ratio_escalate_over_union": r1, "F1_ci": ci1,
           "F2_cost_ratio": round(cost[prim] / max(1e-9, cost["POOL_BALANCED"]), 4),
           "flags": {"F1": F1, "F2": F2, "F3": F3},
           "verdict": verdict, "raw_rows": rows}
    (OUT / "RSI_HO41_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-41 ===")
    print(f"tasks {len(by_task)} informative {len(info)} evaluable {evaluable}")
    for k in ARMS:
        s = summary["T_fresh"][k]
        print(f"  {k:18s} T_fresh mean={s['mean']:6.3f} reached={s['reached_rate']:.3f} "
              f"cost={cost[k]:8.1f}")
    print("  escalation", esc_rate, "deferred", deferred)
    print(f"  F1 ratio {r1} CI {ci1} -> {F1}")
    print(f"  F2 cost ratio {res['F2_cost_ratio']} (bar 1.6) -> {F2}")
    print(f"  F3 deferred -> {F3}")
    print("  VERDICT:", verdict)


if __name__ == "__main__":
    main()

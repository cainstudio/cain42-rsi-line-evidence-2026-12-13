"""RSI-HO-43 — L2_THEN_L3: keep the high-value core early, defer only the tail.

HO-41 failed because it withheld the ENTIRE short space until |alive| <= m, so the
early discriminators were missing (all escalation arms behaved exactly like the
pool-only arm). HO-42 showed the short space decomposes cleanly by length:

    length 1: 5 inputs   -> alone, useless (4.64 vs pool 5.18)
    length 2: 25 inputs  -> carries most of the gain (1.97 vs union 1.57)
    length 3: 125 inputs -> the remaining 3.3pp of certification and 0.39 queries

HO-43 tests the combination neither study covered: present the length-2 core from
the first query, and expand to length-3 only when |alive| <= 4.

Arms (paired on identical tasks)
--------------------------------
  POOL_MAXDIST    baseline, defines the informative population
  SHORT_L2        pool + short(<=2) from step 0, never expands
  L2_THEN_L3      pool + short(<=2) from step 0; add short(3) at |alive| <= 4
  UNION_BALANCED  pool + short(<=3) from step 0 (full precompute)

Preregistered
-------------
  H1 PARITY : ratio crossing(L2_THEN_L3)/crossing(UNION) under T_fresh,
              CI upper < 1.15
  H2 COST   : mean precompute(L2_THEN_L3) <= 0.65 * mean precompute(UNION)

  ADAPTIVE_LENGTH_SUPPORTED iff H1 and H2.

Diagnostics (reported, not gating): escalation rate, mean |alive| at expansion,
and the number of length-3 picks made by each arm.

Prediction (falsifiable): H1 and H2 both pass, because HO-42 showed the length-2
core carries 95% of certification and the length-3 tail is the terminal refinement
HO-41 was already able to reach. If H1 fails, length-3 inputs carry early value as
well, and the union precompute is IRREDUCIBLE on this family - the final cost
limit of the thread.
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

OUT = REPO / "CAIN42_RSI_HO43_L2_THEN_L3_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
N_SEEDS = 50
TASKS_PER_SEED = 2
K_MAX = 12
CENSOR = K_MAX + 1
THRESH = 0.01
MIN_INFORMATIVE = 40
ALPHABET = [-3, 0, 1, 2, 3]
N_L1, N_L2 = 5, 30
M_EXPAND = 4
ARMS = ["POOL_MAXDIST", "SHORT_L2", "L2_THEN_L3", "UNION_BALANCED"]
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
        fresh = _fresh_inputs(random.Random(f"ho43|f|{seed}|{k_i}"))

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

        # unified index space: 0..47 pool, 48..202 short (ordered by length)
        preds = {}
        for an, f in C:
            row = []
            for x in union:
                try:
                    row.append(f(x))
                except Exception:
                    row.append(("__ERR__",))
            preds[an] = row

        def run(kind):
            if kind == "POOL_MAXDIST":
                allowed = len(pool)
            elif kind == "SHORT_L2":
                allowed = len(pool) + N_L2
            elif kind == "L2_THEN_L3":
                allowed = len(pool) + N_L2
            else:
                allowed = len(union)
            cost = len(C) * allowed
            expanded, exp_step, alive_at_exp = False, None, None
            alive = [an for an, _ in C]
            used = set()
            l3_picks = 0
            alive_sets = [list(alive)]
            for step in range(K_MAX):
                if not alive:
                    alive_sets.append([])
                    continue
                if kind == "L2_THEN_L3" and not expanded and len(alive) <= M_EXPAND:
                    expanded, exp_step, alive_at_exp = True, step, len(alive)
                    cost += len(alive) * (len(short) - N_L2)
                    allowed = len(union)
                if kind == "POOL_MAXDIST":
                    pairs = ((j, (-len(set(preds[an][j] for an in alive)), j))
                             for j in range(allowed) if j not in used)
                else:
                    pairs = ((j, (max(Counter(preds[an][j] for an in alive).values()),
                                  -len(set(preds[an][j] for an in alive)), j))
                             for j in range(allowed) if j not in used)
                best, _ = _best(pairs)
                used.add(best)
                if best >= len(pool) + N_L2:
                    l3_picks += 1
                label = true_fn(union[best])
                alive = [an for an in alive if preds[an][best] == label]
                alive_sets.append(list(alive))
            curves = {t: [round(sum(1 for an in s if not truth[t][an]) / len(s), 6) if s else 0.0
                          for s in alive_sets] for t in TRUTHS}
            return curves, cost, expanded, exp_step, alive_at_exp, l3_picks

        for kind in ARMS:
            curves, cost, expanded, exp_step, alive_at_exp, l3 = run(kind)
            row = {"seed": seed, "k_i": k_i, "kind": kind, "precompute_evals": cost,
                   "expanded": expanded, "expansion_step": exp_step,
                   "alive_at_expansion": alive_at_exp, "l3_picks": l3}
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
        s = int.from_bytes(hashlib.sha256(b + b"|ho43|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 29000000
        if s not in seeds:
            seeds.append(s)
        i += 1

    pre = {
        "schema": "cain42.rsi_ho43.l2_then_l3.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-43-L2-THEN-L3",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does presenting the length-2 short core from step 0 and expanding "
                    "to length-3 only at |alive| <= 4 preserve the union query advantage "
                    "at <=0.65x its precompute?",
        "rationale": "HO-41 withheld the WHOLE short space and lost everything; HO-42 "
                     "showed length-2 carries ~95% of certification and length-3 is the "
                     "tail. HO-43 keeps the core early and defers only the tail.",
        "seeds": seeds, "tasks": N_SEEDS * TASKS_PER_SEED,
        "k_max": K_MAX, "threshold": THRESH, "censoring": CENSOR,
        "n_length1": N_L1, "n_length2": N_L2, "expansion_threshold": M_EXPAND,
        "informative_rule": "POOL_MAXDIST over-report at k=0 under T_rep > 1%",
        "min_informative": MIN_INFORMATIVE,
        "arms": ARMS,
        "hypotheses": {
            "H1": "ratio crossing(L2_THEN_L3)/crossing(UNION) under T_fresh, CI upper < 1.15",
            "H2": "mean precompute(L2_THEN_L3) <= 0.65 * mean precompute(UNION)",
        },
        "decision": "ADAPTIVE_LENGTH_SUPPORTED iff H1 and H2.",
        "prediction": "H1 and H2 pass. If H1 fails, length-3 inputs carry early value and "
                      "the union precompute is IRREDUCIBLE on this family.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho43_l2_then_l3.py",
            "cain/ho10_power/phase_ho22_witness_repair.py",
            "cain/ho10_power/phase_ho32_truth_repair.py",
            "cain/ho10_power/depth_closure.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pre_p = OUT / "RSI_HO43_PREREGISTRATION.json"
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
    exp_rate = round(sum(1 for r in rows if r["kind"] == "L2_THEN_L3" and r["expanded"]) /
                     max(1, sum(1 for r in rows if r["kind"] == "L2_THEN_L3")), 4)
    exp_alive = [r["alive_at_expansion"] for r in rows
                 if r["kind"] == "L2_THEN_L3" and r["expanded"]]
    l3 = {k: round(st.fmean([r["l3_picks"] for r in rows if r["kind"] == k]), 3) for k in ARMS}

    r1 = round(summary["T_fresh"]["L2_THEN_L3"]["mean"] /
               max(1e-9, summary["T_fresh"]["UNION_BALANCED"]["mean"]), 4)
    ci1 = _boot_ratio(by_task, info, "L2_THEN_L3", "UNION_BALANCED", 20261270)
    H1 = bool(evaluable and ci1[1] < 1.15)
    H2 = bool(evaluable and cost["L2_THEN_L3"] <= 0.65 * cost["UNION_BALANCED"])
    verdict = "ADAPTIVE_LENGTH_SUPPORTED" if (H1 and H2) else "ADAPTIVE_LENGTH_NOT_SUPPORTED"

    res = {"schema": "cain42.rsi_ho43.l2_then_l3.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa,
           "wall_seconds": wall, "processes": 6,
           "seeds": seeds, "tasks": len(by_task),
           "informative_tasks": len(info), "evaluable": evaluable,
           "informative": summary, "cost": cost,
           "expansion_rate": exp_rate,
           "mean_alive_at_expansion": round(st.fmean(exp_alive), 4) if exp_alive else None,
           "max_alive_at_expansion": max(exp_alive) if exp_alive else None,
           "mean_l3_picks": l3,
           "H1_ratio_over_union": r1, "H1_ci": ci1,
           "H2_cost_fraction_of_union": round(cost["L2_THEN_L3"] /
                                              max(1e-9, cost["UNION_BALANCED"]), 4),
           "flags": {"H1": H1, "H2": H2}, "verdict": verdict,
           "raw_rows": rows}
    (OUT / "RSI_HO43_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-43 ===")
    print(f"tasks {len(by_task)} informative {len(info)} evaluable {evaluable}")
    for k in ARMS:
        s = summary["T_fresh"][k]
        print(f"  {k:15s} T_fresh mean={s['mean']:6.3f} reached={s['reached_rate']:.3f} "
              f"cost={cost[k]:8.1f} l3_picks={l3[k]}")
    print(f"  expansion rate {exp_rate}  mean alive at expansion {res['mean_alive_at_expansion']} "
          f"max {res['max_alive_at_expansion']}")
    print(f"  H1 ratio {r1} CI {ci1} -> {H1}")
    print(f"  H2 cost fraction {res['H2_cost_fraction_of_union']} (bar 0.65) -> {H2}")
    print("  VERDICT:", verdict)


if __name__ == "__main__":
    main()

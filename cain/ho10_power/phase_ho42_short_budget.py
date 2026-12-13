"""RSI-HO-42 — SHORT_BUDGET: shrink the short space by length, keep early access.

HO-40 and HO-41 showed that temporal gating cannot reduce the union precompute
cost: withholding the short space (either by a relative trigger or by an absolute
|alive| threshold) loses the entire query advantage. HO-38/39 showed the short
space is causally necessary and front-loaded (first witness short in 52% of tasks).

The only lever left is to REMOVE short inputs rather than delay them. The short
family is 155 inputs over a 5-symbol alphabet:
    length 1:   5
    length 2:  25
    length 3: 125

Arms (paired on identical tasks)
--------------------------------
  POOL_MAXDIST    baseline, defines the informative population
  POOL_BALANCED   cost reference
  SHORT_L1        pool + short(<=1)   53 inputs   cost 0.261x union
  SHORT_L2        pool + short(<=2)   78 inputs   cost 0.384x union
  UNION_BALANCED  pool + short(<=3)  203 inputs   cost 1.000x union

Preregistered
-------------
  G1 QUERY-EQUAL : ratio crossing(SHORT_L2)/crossing(UNION) under T_fresh,
                   CI upper < 1.15
  G2 COST        : mean precompute(SHORT_L2) <= 0.45 * mean precompute(UNION)
                   (a >=55% reduction; structurally 0.384x)
  G3 diagnostic  : cost(SHORT_L2) / cost(POOL_BALANCED), reported only

  SHORT_BUDGET_SUPPORTED iff G1 and G2.

Prediction (falsifiable): G1 passes - two symbols suffice for the decisive short
discriminators - so SHORT_L2 keeps the query advantage at 38% of the precompute.
If G1 fails and SHORT_L1 also fails while UNION passes, then length-3 structure is
essential and the union cost is IRREDUCIBLE on this family. That is the honest
published limit.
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

OUT = REPO / "CAIN42_RSI_HO42_SHORT_BUDGET_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
N_SEEDS = 50
TASKS_PER_SEED = 2
K_MAX = 12
CENSOR = K_MAX + 1
THRESH = 0.01
MIN_INFORMATIVE = 40
ALPHABET = [-3, 0, 1, 2, 3]
SHORT_CUTOFF = {"SHORT_L1": 5, "SHORT_L2": 30, "UNION_BALANCED": None}
ARMS = ["POOL_MAXDIST", "POOL_BALANCED", "SHORT_L1", "SHORT_L2", "UNION_BALANCED"]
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
        fresh = _fresh_inputs(random.Random(f"ho42|f|{seed}|{k_i}"))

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

        def run(kind):
            if kind == "POOL_MAXDIST" or kind == "POOL_BALANCED":
                cut = 0
            elif kind == "UNION_BALANCED":
                cut = len(short)
            else:
                cut = SHORT_CUTOFF[kind]
            inputs = pool + short[:cut]
            P = {an: preds_pool[an] + preds_short[an][:cut] for an, _ in C}
            cost = len(C) * len(inputs)
            alive = [an for an, _ in C]
            used = set()
            alive_sets = [list(alive)]
            for _ in range(K_MAX):
                if not alive:
                    alive_sets.append([])
                    continue
                if kind == "POOL_MAXDIST":
                    pairs = ((j, (-len(set(P[an][j] for an in alive)), j))
                             for j in range(len(inputs)) if j not in used)
                else:
                    pairs = ((j, (max(Counter(P[an][j] for an in alive).values()),
                                  -len(set(P[an][j] for an in alive)), j))
                             for j in range(len(inputs)) if j not in used)
                best, _ = _best(pairs)
                used.add(best)
                label = true_fn(inputs[best])
                alive = [an for an in alive if P[an][best] == label]
                alive_sets.append(list(alive))
            curves = {t: [round(sum(1 for an in s if not truth[t][an]) / len(s), 6) if s else 0.0
                          for s in alive_sets] for t in TRUTHS}
            return curves, cost

        for kind in ARMS:
            curves, cost = run(kind)
            row = {"seed": seed, "k_i": k_i, "kind": kind, "precompute_evals": cost,
                   "n_inputs": (len(pool) if kind.startswith("POOL") else
                                len(pool) + (len(short) if kind == "UNION_BALANCED"
                                             else SHORT_CUTOFF[kind]))}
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
        s = int.from_bytes(hashlib.sha256(b + b"|ho42|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 28000000
        if s not in seeds:
            seeds.append(s)
        i += 1

    pre = {
        "schema": "cain42.rsi_ho42.short_budget.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-42-SHORT-BUDGET",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Can restricting the short-input family to lengths 1-2 preserve the "
                    "union query advantage at 38% of its precompute cost?",
        "rationale": "HO-40/41 showed temporal gating cannot reduce cost; the short space "
                     "is necessary and front-loaded, so inputs must be REMOVED, not delayed",
        "seeds": seeds, "tasks": N_SEEDS * TASKS_PER_SEED,
        "k_max": K_MAX, "threshold": THRESH, "censoring": CENSOR,
        "short_cutoffs": {"length_1": 5, "length_2": 30, "length_3": 155},
        "informative_rule": "POOL_MAXDIST over-report at k=0 under T_rep > 1%",
        "min_informative": MIN_INFORMATIVE,
        "arms": ARMS,
        "hypotheses": {
            "G1": "ratio crossing(SHORT_L2)/crossing(UNION) under T_fresh, CI upper < 1.15",
            "G2": "mean precompute(SHORT_L2) <= 0.45 * mean precompute(UNION)",
            "G3": "diagnostic only: cost(SHORT_L2)/cost(POOL_BALANCED)",
        },
        "decision": "SHORT_BUDGET_SUPPORTED iff G1 and G2.",
        "prediction": "G1 passes: two symbols suffice, so SHORT_L2 keeps the query advantage "
                      "at 38% of the precompute. If G1 fails and UNION passes, length-3 "
                      "structure is essential and the union cost is IRREDUCIBLE.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho42_short_budget.py",
            "cain/ho10_power/phase_ho22_witness_repair.py",
            "cain/ho10_power/phase_ho32_truth_repair.py",
            "cain/ho10_power/depth_closure.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pre_p = OUT / "RSI_HO42_PREREGISTRATION.json"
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
    n_inputs = {k: sorted({r["n_inputs"] for r in rows if r["kind"] == k}) for k in ARMS}

    r1 = round(summary["T_fresh"]["SHORT_L2"]["mean"] /
               max(1e-9, summary["T_fresh"]["UNION_BALANCED"]["mean"]), 4)
    r1b = round(summary["T_fresh"]["SHORT_L1"]["mean"] /
                max(1e-9, summary["T_fresh"]["UNION_BALANCED"]["mean"]), 4)
    ci1 = _boot_ratio(by_task, info, "SHORT_L2", "UNION_BALANCED", 20261260)
    ci1b = _boot_ratio(by_task, info, "SHORT_L1", "UNION_BALANCED", 20261261)
    G1 = bool(evaluable and ci1[1] < 1.15)
    G2 = bool(evaluable and cost["SHORT_L2"] <= 0.45 * cost["UNION_BALANCED"])
    G3 = round(cost["SHORT_L2"] / max(1e-9, cost["POOL_BALANCED"]), 4)
    verdict = "SHORT_BUDGET_SUPPORTED" if (G1 and G2) else "SHORT_BUDGET_NOT_SUPPORTED"

    res = {"schema": "cain42.rsi_ho42.short_budget.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa,
           "wall_seconds": wall, "processes": 6,
           "seeds": seeds, "tasks": len(by_task),
           "informative_tasks": len(info), "evaluable": evaluable,
           "informative": summary, "cost": cost, "n_inputs": n_inputs,
           "G1_ratio_L2_over_union": r1, "G1_ci": ci1,
           "G1b_ratio_L1_over_union": r1b, "G1b_ci": ci1b,
           "G2_cost_fraction_of_union": round(cost["SHORT_L2"] / max(1e-9, cost["UNION_BALANCED"]), 4),
           "G3_cost_ratio_vs_pool": G3,
           "flags": {"G1": G1, "G2": G2}, "verdict": verdict,
           "raw_rows": rows}
    (OUT / "RSI_HO42_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-42 ===")
    print(f"tasks {len(by_task)} informative {len(info)} evaluable {evaluable}")
    print("  n_inputs", n_inputs)
    for k in ARMS:
        s = summary["T_fresh"][k]
        print(f"  {k:15s} T_fresh mean={s['mean']:6.3f} reached={s['reached_rate']:.3f} "
              f"cost={cost[k]:8.1f}")
    print(f"  G1 L2/UNION {r1} CI {ci1} -> {G1}")
    print(f"  G1b L1/UNION {r1b} CI {ci1b}")
    print(f"  G2 cost frac of union {res['G2_cost_fraction_of_union']} (bar 0.45) -> {G2}")
    print(f"  G3 cost ratio vs pool {G3}")
    print("  VERDICT:", verdict)


if __name__ == "__main__":
    main()

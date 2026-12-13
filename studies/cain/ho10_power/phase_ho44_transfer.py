"""RSI-HO-44 — cross-family transfer of the union witness advantage.

Every result from HO-21 to HO-43 was measured on ONE family: depth-4 chains of
4 atoms drawn from the full 10-operator vocabulary, 11 reducers, a 5-symbol short
alphabet, visible examples of length 9-14. The programme has never tested whether
the union witness advantage transfers to a structurally different task family.

Family B (preregistered, frozen before execution)
------------------------------------------------
  operators : 5 of 10, excluding id, sign, cummin, abs, sort
              -> diff, cummax, reverse, rle, prefix_sum
  depth     : 5-atom chains (family A used 4)
  catalog   : all depth-5 compositions of those 5 operators, behaviour-deduped
              (~1,539 atoms vs A's 2,411)
  reducers  : 6 of 11, excluding the simple sum/max/last,
              -> distinct, sign_changes, longest_pos_run, drawdown,
                 max_prefix_zero, abs_max
  inputs    : visible/probe lengths 10-80 (A used 9-14 for visible, 5-60 for probes)
  short     : 5 symbols {-2,-1,0,1,2} (A used {-3,0,1,2,3})

Arms: POOL_MAXDIST (population), POOL_BALANCED, UNION_BALANCED.
Primary endpoint: ratio POOL_BALANCED / UNION_BALANCED under T_fresh_B.

Preregistered
-------------
  T1 TRANSFER : ratio CI lower > 1.0 (union is faster in family B)
  T2 SIZE     : point ratio >= 1.5 (materially large, not merely significant)
  T3 REACH    : reached(union) - reached(pool) >= 0.10

  TRANSFER_SUPPORTED iff T1 and T2. T3 reported.

Prediction (falsifiable): T1 and T2 pass with a ratio in 1.5-2.5, i.e. the effect
attenuates relative to family A (2.28x) but survives the structural shift. If T1
fails, the union advantage is family-specific and every claim must be scoped.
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
from cain.meta_evo_v9.atom_dsl import BASE_OPS, REDUCERS  # noqa: E402
from cain.ho10_power.depth_closure import compose_atom, extend  # noqa: E402

OUT = REPO / "CAIN42_RSI_HO44_TRANSFER_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
N_SEEDS = 50
TASKS_PER_SEED = 2
K_MAX = 12
CENSOR = K_MAX + 1
THRESH = 0.01
MIN_INFORMATIVE = 40
ARMS = ["POOL_MAXDIST", "POOL_BALANCED", "UNION_BALANCED"]
TRUTHS = ["T_old", "T_rep", "T_fresh"]

OPS_B = ("diff", "cummax", "reverse", "rle", "prefix_sum")
RED_B = ("distinct", "sign_changes", "longest_pos_run", "drawdown",
         "max_prefix_zero", "abs_max")
ALPHABET_B = (-2, -1, 0, 1, 2)
POOL_B = [2, 3, 5, 7, 11, 13, -3, -5, -7, 0, 1, 4, 6, 9, 15, -2, 8, -4]
DEPTH_B = 5


def _catalog_b():
    cat = {k: BASE_OPS[k] for k in OPS_B}
    for _ in range(DEPTH_B - 1):
        cat, _ = extend(cat, {k: BASE_OPS[k] for k in OPS_B})
    return cat


def _short_inputs():
    return [list(t) for n in (1, 2, 3) for t in itertools.product(ALPHABET_B, repeat=n)]


def _probe_pool(rng):
    xs = [[rng.choice(POOL_B) for _ in range(rng.randint(10, 80))] for _ in range(36)]
    xs += [[rng.randint(-10**6, 10**6) for _ in range(rng.randint(10, 60))] for _ in range(8)]
    xs += [[7] * 20, [0] * 20, [-2] * 20, [1, -1] * 12, [0] * 25]
    return xs


def _ground(rng, true_fn):
    xs = [[rng.choice(POOL_B) for _ in range(rng.randint(10, 80))] for _ in range(60)]
    xs += [[rng.randint(-10**6, 10**6) for _ in range(rng.randint(10, 60))] for _ in range(20)]
    xs += [[7] * 20, [0] * 20, [-2] * 20, [1, -1] * 12, [0] * 25]
    out = []
    for x in xs:
        try:
            out.append((x, true_fn(x)))
        except Exception:
            pass
    return out


def _fresh(rng, n=100):
    xs = [[rng.choice(POOL_B) for _ in range(rng.randint(10, 90))] for _ in range(n - 20)]
    xs += [[rng.randint(-10**6, 10**6) for _ in range(rng.randint(10, 60))] for _ in range(10)]
    xs += [[7] * 20, [0] * 20, [-2] * 20, [1, -1] * 12, [0] * 25,
           [-4, 4] * 12, [2] * 30, list(range(15))]
    return xs


def _build_task(seed):
    rng = random.Random(f"ho44B|{seed}")
    names = [rng.choice(OPS_B) for _ in range(DEPTH_B)]
    red_name = rng.choice(RED_B)
    atom = compose_atom(names)
    fn = lambda xs: REDUCERS[red_name](atom(xs))
    rtr = random.Random(f"ho44B|tr|{seed}")
    rte = random.Random(f"ho44B|te|{seed}")
    rhi = random.Random(f"ho44B|hi|{seed + 33333}")
    tr = [[rtr.choice(POOL_B) for _ in range(rtr.randint(10, 60))] for _ in range(8)]
    te = [[rte.choice(POOL_B) for _ in range(rte.randint(10, 60))] for _ in range(6)]
    hi = [[rhi.choice(POOL_B) for _ in range(rhi.randint(12, 70))] for _ in range(8)]
    adv = [[0] * 20, [3, 0, 3, 0, 3], [2, 3, 5, 7, 11, 13], [-5, 5, -5, 5]]
    vis = [(x, fn(x)) for x in tr + adv + te]
    hid = [(x, fn(x)) for x in hi]
    return names, red_name, fn, vis, hid


def _best(pairs):
    best, best_key = None, None
    for j, key in pairs:
        if best_key is None or key < best_key:
            best, best_key = j, key
    return best, best_key


def _job(seed):
    cat = _catalog_b()
    atoms = list(cat.items())
    short = _short_inputs()
    out = []
    for k_i in range(TASKS_PER_SEED):
        names, red_name, true_fn, vis, hid = _build_task(seed + 1000 * k_i)
        # candidates are atom-then-reducer, exactly as the task is defined
        C = []
        for an, af in atoms:
            f = lambda xs, _a=af, _r=REDUCERS[red_name]: _r(_a(xs))
            try:
                if all(f(x) == y for x, y in vis) and all(f(x) == y for x, y in hid):
                    C.append((an, f))
            except Exception:
                pass

        ground = _ground(random.Random(f"ho44B|g|{seed}|{k_i}"), true_fn)
        pool = _probe_pool(random.Random(f"ho44B|p|{seed}|{k_i}"))
        union = pool + short
        fresh = _fresh(random.Random(f"ho44B|f|{seed}|{k_i}"))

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

        def matches(f, prs):
            for x, y in prs:
                try:
                    if f(x) != y:
                        return False
                except Exception:
                    return False
            return True

        truth = {
            "T_old": {an: matches(f, ground) for an, f in C},
            "T_rep": {an: matches(f, pairs_for([x for x, _ in ground] + union + fresh)) for an, f in C},
            "T_fresh": {an: matches(f, pairs_for(fresh)) for an, f in C},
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

        def run(kind):
            P, inputs = (pf, pool) if kind.startswith("POOL") else (pu, union)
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
            return curves, len(C) * len(inputs)

        for kind in ARMS:
            curves, cost = run(kind)
            row = {"seed": seed, "k_i": k_i, "kind": kind, "precompute_evals": cost,
                   "n_candidates": len(C), "depth": DEPTH_B, "red": red_name}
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
    catalog_size = len(_catalog_b())
    beacon = get_drand_beacon()
    b = bytes.fromhex(beacon["randomness"])
    seeds, i = [], 0
    while len(seeds) < N_SEEDS:
        s = int.from_bytes(hashlib.sha256(b + b"|ho44|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 30000000
        if s not in seeds:
            seeds.append(s)
        i += 1

    pre = {
        "schema": "cain42.rsi_ho44.transfer.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-44-TRANSFER",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does the union witness advantage transfer from family A "
                    "(depth-4, 10 operators, 11 reducers) to a structurally different "
                    "family B (depth-5, 5 operators, 6 harder reducers, longer inputs)?",
        "family_A": {"depth": 4, "operators": "all 10", "reducers": "all 11",
                     "short_alphabet": [-3, 0, 1, 2, 3], "ref_ratio": 2.2846},
        "family_B": {"depth": DEPTH_B, "operators": list(OPS_B), "reducers": list(RED_B),
                     "short_alphabet": list(ALPHABET_B), "visible_len": [10, 60],
                     "probe_len": [10, 80], "catalog_size": catalog_size},
        "seeds": seeds, "tasks": N_SEEDS * TASKS_PER_SEED,
        "k_max": K_MAX, "threshold": THRESH, "censoring": CENSOR,
        "informative_rule": "POOL_MAXDIST over-report at k=0 under T_rep > 1%",
        "min_informative": MIN_INFORMATIVE,
        "arms": ARMS,
        "hypotheses": {
            "T1": "ratio POOL_BALANCED/UNION_BALANCED under T_fresh, CI lower > 1.0",
            "T2": "point ratio >= 1.5",
            "T3": "reached(union) - reached(pool) >= 0.10",
        },
        "decision": "TRANSFER_SUPPORTED iff T1 and T2; T3 reported.",
        "prediction": "T1 and T2 pass with ratio 1.5-2.5: attenuated vs family A's 2.28x "
                      "but surviving the structural shift. If T1 fails, the effect is "
                      "family-specific and all claims must be scoped.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho44_transfer.py",
            "cain/ho10_power/depth_closure.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pre_p = OUT / "RSI_HO44_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, "catalog_B", catalog_size, flush=True)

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
    cand = round(st.fmean([r["n_candidates"] for r in rows if r["kind"] == "POOL_BALANCED"]), 2)

    r1 = round(summary["T_fresh"]["POOL_BALANCED"]["mean"] /
               max(1e-9, summary["T_fresh"]["UNION_BALANCED"]["mean"]), 4)
    ci1 = _boot_ratio(by_task, info, "POOL_BALANCED", "UNION_BALANCED", 20261280)
    T1 = bool(evaluable and ci1[0] > 1.0)
    T2 = bool(evaluable and r1 >= 1.5)
    T3 = bool(evaluable and (summary["T_fresh"]["UNION_BALANCED"]["reached_rate"] -
                             summary["T_fresh"]["POOL_BALANCED"]["reached_rate"]) >= 0.10)
    verdict = "TRANSFER_SUPPORTED" if (T1 and T2) else "TRANSFER_NOT_SUPPORTED"

    res = {"schema": "cain42.rsi_ho44.transfer.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa,
           "wall_seconds": wall, "processes": 6,
           "family_B_catalog_size": catalog_size,
           "seeds": seeds, "tasks": len(by_task),
           "informative_tasks": len(info), "evaluable": evaluable,
           "mean_candidates": cand,
           "informative": summary, "cost": cost,
           "T1_ratio_pool_over_union": r1, "T1_ci": ci1,
           "flags": {"T1": T1, "T2": T2, "T3": T3},
           "verdict": verdict, "raw_rows": rows}
    (OUT / "RSI_HO44_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-44 ===")
    print(f"tasks {len(by_task)} informative {len(info)} evaluable {evaluable} "
          f"mean|candidates| {cand}")
    for k in ARMS:
        s = summary["T_fresh"][k]
        print(f"  {k:15s} T_fresh mean={s['mean']:6.3f} reached={s['reached_rate']:.3f} "
              f"cost={cost[k]:8.1f}")
    print(f"  T1 ratio pool/union {r1} CI {ci1} -> {T1}")
    print(f"  T2 size -> {T2}")
    print(f"  T3 reach gain -> {T3}")
    print("  VERDICT:", verdict)


if __name__ == "__main__":
    main()

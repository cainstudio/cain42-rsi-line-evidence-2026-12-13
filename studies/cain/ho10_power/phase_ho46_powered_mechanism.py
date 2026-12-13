"""RSI-HO-46 — POWERED mechanism falsification: is the gain SHORT inputs or ANY extra inputs?

The standing explanation (HO-28/38/39) is that the union wins because the SHORT
inputs (length 1-3 over a small alphabet) probe a discrimination regime the long
random pool does not contain. The competing explanation is simply that the union
provides MORE inputs of any kind, so any 155 extra probes would do.

HO-46 repeats HO-45 at 4x the task count. Both added sets have exactly 155
inputs, so space size is held constant and only the distribution differs:

  POOL_BALANCED   48 long random inputs
  POOL_PLUS_ALT   48 pool + 155 MEDIUM inputs (length 20-35, same value range)
  UNION_BALANCED  48 pool + 155 SHORT inputs (length 1-3, 5-symbol alphabet)

Preregistered (under T_fresh, on the informative subset)
--------------------------------------------------------
  M1 : ratio crossing(ALT)/crossing(UNION) CI lower > 1.15 -> SHORT_SPECIFIC
       (the medium-length probes are materially worse, so short-ness matters)
  M2 : ratio crossing(ALT)/crossing(UNION) CI upper < 1.15 -> ANY_DIVERSITY
       (the extra inputs matter, not their shortness; the stated mechanism is wrong)
  else INCONCLUSIVE

Prediction: SHORT_SPECIFIC. If ANY_DIVERSITY comes back, the mechanism narrative in
HO-28/38/39 is materially wrong and must be corrected in the record.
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

OUT = REPO / "CAIN42_RSI_HO46_POWERED_MECHANISM_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
N_SEEDS = 200
TASKS_PER_SEED = 2
K_MAX = 12
CENSOR = K_MAX + 1
THRESH = 0.01
MIN_INFORMATIVE = 40
ALPHABET = [-3, 0, 1, 2, 3]
POOL = [2, 3, 5, 7, 11, 13, -3, -5, -7, 0, 1, 4, 6, 9, 15, -2, 8, -4]
ARMS = ["POOL_MAXDIST", "POOL_BALANCED", "POOL_PLUS_ALT", "UNION_BALANCED"]
TRUTHS = ["T_old", "T_rep", "T_fresh"]


def _short_inputs():
    return [list(t) for n in (1, 2, 3) for t in itertools.product(ALPHABET, repeat=n)]


def _alt_inputs(rng, n=155):
    """Same count, different distribution: medium-length sequences, same values."""
    return [[rng.choice(POOL) for _ in range(rng.randint(20, 35))] for _ in range(n)]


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
        alt = _alt_inputs(random.Random(f"ho46|a|{seed}|{k_i}"))
        union = pool + short
        fresh = _fresh_inputs(random.Random(f"ho46|f|{seed}|{k_i}"))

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

        spaces = {
            "POOL_MAXDIST": pool,
            "POOL_BALANCED": pool,
            "POOL_PLUS_ALT": pool + alt,
            "UNION_BALANCED": union,
        }
        P = {k: preds_for(v) for k, v in spaces.items()}

        def run(kind):
            inputs, Pp = spaces[kind], P[kind]
            alive = [an for an, _ in C]
            used = set()
            alive_sets = [list(alive)]
            for _ in range(K_MAX):
                if not alive:
                    alive_sets.append([])
                    continue
                if kind == "POOL_MAXDIST":
                    pairs = ((j, (-len(set(Pp[an][j] for an in alive)), j))
                             for j in range(len(inputs)) if j not in used)
                else:
                    pairs = ((j, (max(Counter(Pp[an][j] for an in alive).values()),
                                  -len(set(Pp[an][j] for an in alive)), j))
                             for j in range(len(inputs)) if j not in used)
                best, _ = _best(pairs)
                used.add(best)
                label = true_fn(inputs[best])
                alive = [an for an in alive if Pp[an][best] == label]
                alive_sets.append(list(alive))
            curves = {t: [round(sum(1 for an in s if not truth[t][an]) / len(s), 6) if s else 0.0
                          for s in alive_sets] for t in TRUTHS}
            return curves, len(C) * len(inputs)

        for kind in ARMS:
            curves, cost = run(kind)
            row = {"seed": seed, "k_i": k_i, "kind": kind, "precompute_evals": cost,
                   "n_inputs": len(spaces[kind])}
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
        s = int.from_bytes(hashlib.sha256(b + b"|ho46|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 32000000
        if s not in seeds:
            seeds.append(s)
        i += 1

    pre = {
        "schema": "cain42.rsi_ho46.powered_mechanism.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-46-POWERED-MECHANISM",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "POWERED resolution of HO-45: is the union advantage due to SHORT "
                    "inputs specifically, or to 155 extra inputs of any distribution?",
        "control": "POOL_PLUS_ALT adds 155 medium-length inputs (length 20-35, same "
                   "value range) so the space size matches the union exactly",
        "seeds": seeds, "tasks": N_SEEDS * TASKS_PER_SEED,
        "k_max": K_MAX, "threshold": THRESH, "censoring": CENSOR,
        "alt_length": [20, 35], "alt_count": 155, "short_count": 155,
        "informative_rule": "POOL_MAXDIST over-report at k=0 under T_rep > 1%",
        "min_informative": MIN_INFORMATIVE,
        "arms": ARMS,
        "hypotheses": {
            "M1": "ratio ALT/UNION under T_fresh, CI lower > 1.15 -> SHORT_SPECIFIC",
            "M2": "ratio ALT/UNION under T_fresh, CI upper < 1.15 -> ANY_DIVERSITY",
        },
        "decision": "SHORT_SPECIFIC iff M1; ANY_DIVERSITY iff M2; else INCONCLUSIVE.",
        "prediction": "Short inputs remain better in point estimate (HO-45 gave 1.2475). "
                      "At 4x power the CI should exclude 1.0; if it still spans the "
                      "preregistered band the mechanism is underdetermined on this family.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho46_powered_mechanism.py",
            "cain/ho10_power/phase_ho22_witness_repair.py",
            "cain/ho10_power/phase_ho32_truth_repair.py",
            "cain/ho10_power/depth_closure.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pre_p = OUT / "RSI_HO46_PREREGISTRATION.json"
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

    r1 = round(summary["T_fresh"]["POOL_PLUS_ALT"]["mean"] /
               max(1e-9, summary["T_fresh"]["UNION_BALANCED"]["mean"]), 4)
    ci1 = _boot_ratio(by_task, info, "POOL_PLUS_ALT", "UNION_BALANCED", 20261290)
    if not evaluable:
        verdict = "NOT_EVALUABLE"
    elif ci1[0] > 1.15:
        verdict = "SHORT_SPECIFIC"
    elif ci1[1] < 1.15:
        verdict = "ANY_DIVERSITY"
    else:
        verdict = "INCONCLUSIVE"

    res = {"schema": "cain42.rsi_ho46.powered_mechanism.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa,
           "wall_seconds": wall, "processes": 6,
           "seeds": seeds, "tasks": len(by_task),
           "informative_tasks": len(info), "evaluable": evaluable,
           "informative": summary, "cost": cost,
           "M1_ratio_alt_over_union": r1, "M1_ci": ci1,
           "flags": {"M1_short_specific": bool(evaluable and ci1[0] > 1.15),
                     "M2_any_diversity": bool(evaluable and ci1[1] < 1.15)},
           "verdict": verdict, "raw_rows": rows}
    (OUT / "RSI_HO46_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-46 ===")
    print(f"tasks {len(by_task)} informative {len(info)} evaluable {evaluable}")
    for k in ARMS:
        s = summary["T_fresh"][k]
        print(f"  {k:15s} T_fresh mean={s['mean']:6.3f} reached={s['reached_rate']:.3f} "
              f"cost={cost[k]:8.1f}")
    print(f"  M1 ratio ALT/UNION {r1} CI {ci1}")
    print("  VERDICT:", verdict)


if __name__ == "__main__":
    main()

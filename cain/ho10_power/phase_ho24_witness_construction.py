"""RSI-HO-24 — witness CONSTRUCTION: does a synthesised short-input space break the 3% floor?

HO-23 showed witness *selection* from a fixed 48-input pool plateaus at 3.0%
over-report: on 8/48 tasks a wrong candidate agrees with the truth on every pool
input, so no selection can separate it.

This study asks whether witness *construction* fixes that. Instead of a fixed
pool, it enumerates a **constructed short-input space** (all sequences of length
1-3 over a 5-symbol alphabet, 155 inputs) where simple compositional functions
are very likely to differ, and selects max-disagreement witnesses from it.

Three arms, same tasks, same query budget k <= 8
------------------------------------------------
  FIXED          select from the 48-input random/edge pool (HO-23 protocol)
  SHORT_RANDOM   random inputs from the constructed short space
  SHORT_WITNESS  max-disagreement inputs from the constructed short space

This separates the two possible causes of any gain: the *space* (SHORT_RANDOM
vs FIXED) and the *adaptivity* (SHORT_WITNESS vs SHORT_RANDOM).

Preregistered
-------------
  W1 REACH  : SHORT_WITNESS over-report <= 1% at k <= 8
  W2 SPACE  : SHORT_WITNESS <= FIXED - 2pp at k=8
  W3 COST   : SHORT_WITNESS candidate evaluations <= 4x FIXED
  CONSTRUCTION_SUPPORTED iff W1 and W2.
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

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.meta_evo_v3.phase4_rsi_so2 import get_drand_beacon, tsr_stamp  # noqa: E402
from cain.meta_evo_v9.atom_dsl import BASE_OPS, REDUCERS, build_atom_catalog  # noqa: E402
from cain.ho10_power.depth_closure import build_tasks_from_specs, compose_atom, extend  # noqa: E402
from cain.ho10_power.phase_ho22_witness_repair import (  # noqa: E402
    BASE_NAMES, _ground, _matches, _probe_pool,
)

OUT = REPO / "CAIN42_RSI_HO24_WITNESS_CONSTRUCTION_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
N_SEEDS = 24
TASKS_PER_SEED = 2
K_MAX = 8
ALPHABET = [-3, 0, 1, 2, 3]


def _short_inputs():
    xs = []
    for n in (1, 2, 3):
        for t in itertools.product(ALPHABET, repeat=n):
            xs.append(list(t))
    return xs


def _job(seed):
    l1 = build_atom_catalog(depth=2)
    l2, _ = extend(l1, BASE_OPS)
    cat = extend(l2, BASE_OPS)[0]
    atoms = list(cat.items())
    short = _short_inputs()
    out = []
    for k_i in range(TASKS_PER_SEED):
        rng = random.Random(f"ho22|ho22|{seed + 1000 * k_i}")  # same recipe as HO-22/23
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
        ps = preds_for(short)
        init_wrong = sum(1 for an, _ in C if not truth[an])
        base = (len(C), init_wrong, (init_wrong / len(C)) if C else 0.0)

        def trace(kind):
            P = pf if kind == "FIXED" else ps
            inputs = pool if kind == "FIXED" else short
            alive = [an for an, _ in C]
            used = set()
            rec = []
            for step in range(K_MAX):
                if alive:
                    if kind == "SHORT_RANDOM":
                        cand = [j for j in range(len(inputs)) if j not in used]
                        j = random.Random(f"ho24|r|{seed}|{k_i}|{step}").choice(cand)
                    else:
                        best, best_d = None, -1
                        for j in range(len(inputs)):
                            if j in used:
                                continue
                            d = len({P[an][j] for an in alive})
                            if d > best_d:
                                best_d, best = d, j
                        j = best
                    used.add(j)
                    label = true_fn(inputs[j])
                    alive = [an for an in alive if P[an][j] == label]
                wrong = sum(1 for an in alive if not truth[an])
                rec.append((len(alive), wrong, (wrong / len(alive)) if alive else 0.0))
            return rec, len(C) * len(inputs)

        for kind in ("FIXED", "SHORT_RANDOM", "SHORT_WITNESS"):
            rec, precompute = trace(kind)
            for k in range(K_MAX + 1):
                alive, wrong, over = base if k == 0 else rec[k - 1]
                out.append({"seed": seed, "k_i": k_i, "kind": kind, "k": k,
                            "alive": alive, "wrong": wrong, "over": over,
                            "precompute_evals": precompute})
    return out


def main():
    beacon = get_drand_beacon()
    b = bytes.fromhex(beacon["randomness"])
    seeds, i = [], 0
    while len(seeds) < N_SEEDS:
        s = int.from_bytes(hashlib.sha256(b + b"|ho24|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 19000000
        if s not in seeds:
            seeds.append(s)
        i += 1

    pre = {
        "schema": "cain42.rsi_ho24.witness_construction.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-24-WITNESS-CONSTRUCTION",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does a constructed short-input witness space break the 3% over-report floor, "
                    "and is the gain due to the space or to adaptivity?",
        "seeds": seeds, "tasks": N_SEEDS * TASKS_PER_SEED, "k_max": K_MAX,
        "short_space": {"alphabet": ALPHABET, "lengths": [1, 2, 3], "size": 155},
        "arms": ["FIXED", "SHORT_RANDOM", "SHORT_WITNESS"],
        "hypotheses": {
            "W1": "SHORT_WITNESS over-report <= 1% at k <= 8",
            "W2": "SHORT_WITNESS <= FIXED - 2pp at k=8",
            "W3": "SHORT_WITNESS candidate evals <= 4x FIXED",
        },
        "decision": "CONSTRUCTION_SUPPORTED iff W1 and W2; COST_OK iff W3.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho24_witness_construction.py",
            "cain/ho10_power/phase_ho22_witness_repair.py",
            "cain/ho10_power/depth_closure.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pre_p = OUT / "RSI_HO24_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    with mp.get_context("fork").Pool(6, maxtasksperchild=2) as pool:
        jobs = pool.map(_job, seeds, chunksize=1)
    wall = round(time.perf_counter() - t0, 2)
    rows = [r for j in jobs for r in j]

    summary = {}
    for kind in ("FIXED", "SHORT_RANDOM", "SHORT_WITNESS"):
        curve = {k: st.fmean([r["over"] for r in rows if r["kind"] == kind and r["k"] == k])
                 for k in range(K_MAX + 1)}
        cross = next((k for k in range(K_MAX + 1) if curve[k] <= 0.01), None)
        evals = st.fmean([r["precompute_evals"] for r in rows if r["kind"] == kind])
        summary[kind] = {"curve": {k: round(v, 6) for k, v in curve.items()},
                         "crossing": cross, "auc": round(st.fmean(curve.values()), 6),
                         "precompute_evals": round(evals, 1),
                         "residual_wrong_tasks": sum(
                             1 for r in rows if r["kind"] == kind and r["k"] == K_MAX and r["wrong"] > 0)}
    w8 = summary["SHORT_WITNESS"]["curve"][K_MAX]
    f8 = summary["FIXED"]["curve"][K_MAX]
    W1 = bool(w8 <= 0.01)
    W2 = bool(w8 <= f8 - 0.02)
    W3 = bool(summary["SHORT_WITNESS"]["precompute_evals"] <= 4 * summary["FIXED"]["precompute_evals"])
    verdicts = [("CONSTRUCTION_SUPPORTED" if (W1 and W2) else "CONSTRUCTION_NOT_SUPPORTED"),
                ("COST_OK" if W3 else "COST_HIGH")]

    res = {"schema": "cain42.rsi_ho24.witness_construction.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "seeds": seeds, "tasks": N_SEEDS * TASKS_PER_SEED,
           "summary": summary, "flags": {"W1": W1, "W2": W2, "W3": W3},
           "verdict": " · ".join(verdicts), "raw_rows": rows}
    (OUT / "RSI_HO24_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-24 ===")
    for kind, s in summary.items():
        print(f"  {kind:14s} " + " ".join(f"k{k}={s['curve'][k]:.4f}" for k in range(K_MAX + 1)))
        print(f"                 crossing={s['crossing']} auc={s['auc']:.4f} "
              f"evals={s['precompute_evals']:.0f} residual_wrong_tasks={s['residual_wrong_tasks']}")
    print("  flags", W1, W2, W3, "->", res["verdict"])


if __name__ == "__main__":
    main()

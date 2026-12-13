"""RSI-HO-26 — balanced-acquisition union witness (the HO-25 diagnosis, preregistered).

HO-25's union policy plateaued at 2.08% over-report. Diagnosis: a separating
input for a RARE wrong candidate yields only two distinct predictions, so
max-distinctness ranks it low; the correct criterion is to minimise the LARGEST
group, because after a query the truth survives with probability
|group(truth)| / |alive|.

An exploratory pilot showed BALANCED reaching 0.0000 by k=5 (AUC 0.0045) while
MAXDIST floored at 0.0021 (AUC 0.0081). This study confirms or refutes that on
48 fresh tasks.

Arms (same tasks, k <= 8, union space of 203 inputs)
----------------------------------------------------
  FIXED           select from the 48-input pool               (control)
  UNION_MAXDIST   max-distinctness over pool ∪ short          (HO-25 treatment)
  UNION_BALANCED  min-largest-group over pool ∪ short         (treatment)

Preregistered
-------------
  B1 REACH    : UNION_BALANCED over-report <= 1% at k <= 5
  B2 CAUSAL   : UNION_BALANCED <= UNION_MAXDIST - 1pp at k=5
  B3 COST     : UNION_BALANCED evals <= 4x FIXED
  B4 RESIDUAL : UNION_BALANCED has <= 2 tasks with a residual wrong candidate at k=8
  BALANCED_WITNESS_SUPPORTED iff B1 and B2; COST_OK iff B3; RESIDUAL_OK iff B4.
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

OUT = REPO / "CAIN42_RSI_HO26_BALANCED_WITNESS_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
N_SEEDS = 24
TASKS_PER_SEED = 2
K_MAX = 8
ALPHABET = [-3, 0, 1, 2, 3]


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
        rng = random.Random(f"ho22|ho22|{seed + 1000 * k_i}")  # frozen task recipe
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
        base = (len(C), init_wrong, (init_wrong / len(C)) if C else 0.0)

        def trace(kind):
            P, inputs = (pf, pool) if kind == "FIXED" else (pu, union)
            alive = [an for an, _ in C]
            used = set()
            rec = []
            for _ in range(K_MAX):
                if alive:
                    best, best_key = None, None
                    for j in range(len(inputs)):
                        if j in used:
                            continue
                        c = Counter(P[an][j] for an in alive)
                        if kind == "UNION_BALANCED":
                            key = (max(c.values()), -len(c), j)
                        else:  # FIXED and UNION_MAXDIST
                            key = (-len(c), j)
                        if best_key is None or key < best_key:
                            best_key, best = key, j
                    used.add(best)
                    label = true_fn(inputs[best])
                    alive = [an for an in alive if P[an][best] == label]
                wrong = sum(1 for an in alive if not truth[an])
                rec.append((len(alive), wrong, (wrong / len(alive)) if alive else 0.0))
            return rec, len(C) * len(inputs)

        for kind in ("FIXED", "UNION_MAXDIST", "UNION_BALANCED"):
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
        s = int.from_bytes(hashlib.sha256(b + b"|ho26|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 21000000
        if s not in seeds:
            seeds.append(s)
        i += 1

    pre = {
        "schema": "cain42.rsi_ho26.balanced_witness.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-26-BALANCED-WITNESS",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does min-largest-group (balanced) acquisition over pool UNION short close the "
                    "evaluator over-report floor that max-distinctness could not?",
        "seeds": seeds, "tasks": N_SEEDS * TASKS_PER_SEED, "k_max": K_MAX,
        "union_space": {"pool": 48, "short": 155, "size": 203},
        "arms": ["FIXED", "UNION_MAXDIST", "UNION_BALANCED"],
        "acquisition": {"UNION_BALANCED": "minimise largest prediction group, tie-break more groups then index",
                        "UNION_MAXDIST": "maximise number of distinct predictions (HO-25)"},
        "hypotheses": {
            "B1": "UNION_BALANCED over-report <= 1% at k <= 5",
            "B2": "UNION_BALANCED <= UNION_MAXDIST - 1pp at k=5",
            "B3": "UNION_BALANCED precompute evals <= 4x FIXED",
            "B4": "UNION_BALANCED residual wrong tasks at k=8 <= 2",
        },
        "decision": "BALANCED_WITNESS_SUPPORTED iff B1 and B2; COST_OK iff B3; RESIDUAL_OK iff B4.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho26_balanced_witness.py",
            "cain/ho10_power/phase_ho22_witness_repair.py",
            "cain/ho10_power/depth_closure.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pre_p = OUT / "RSI_HO26_PREREGISTRATION.json"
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
    for kind in ("FIXED", "UNION_MAXDIST", "UNION_BALANCED"):
        curve = {k: st.fmean([r["over"] for r in rows if r["kind"] == kind and r["k"] == k])
                 for k in range(K_MAX + 1)}
        cross = next((k for k in range(K_MAX + 1) if curve[k] <= 0.01), None)
        summary[kind] = {
            "curve": {k: round(v, 6) for k, v in curve.items()},
            "crossing": cross,
            "auc": round(st.fmean(curve.values()), 6),
            "precompute_evals": round(st.fmean([r["precompute_evals"] for r in rows if r["kind"] == kind]), 1),
            "residual_wrong_tasks": sum(1 for r in rows if r["kind"] == kind and r["k"] == K_MAX and r["wrong"] > 0),
        }
    b5 = summary["UNION_BALANCED"]["curve"][5]
    m5 = summary["UNION_MAXDIST"]["curve"][5]
    B1 = bool(b5 <= 0.01)
    B2 = bool(b5 <= m5 - 0.01)
    B3 = bool(summary["UNION_BALANCED"]["precompute_evals"] <= 4 * summary["FIXED"]["precompute_evals"])
    B4 = bool(summary["UNION_BALANCED"]["residual_wrong_tasks"] <= 2)
    verdicts = [("BALANCED_WITNESS_SUPPORTED" if (B1 and B2) else "BALANCED_WITNESS_NOT_SUPPORTED"),
                ("COST_OK" if B3 else "COST_HIGH"),
                ("RESIDUAL_OK" if B4 else "RESIDUAL_HIGH")]

    res = {"schema": "cain42.rsi_ho26.balanced_witness.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "seeds": seeds, "tasks": N_SEEDS * TASKS_PER_SEED,
           "summary": summary, "flags": {"B1": B1, "B2": B2, "B3": B3, "B4": B4},
           "verdict": " · ".join(verdicts), "raw_rows": rows}
    (OUT / "RSI_HO26_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-26 ===")
    for kind, s in summary.items():
        print(f"  {kind:15s} " + " ".join(f"k{k}={s['curve'][k]:.4f}" for k in range(K_MAX + 1)))
        print(f"                  crossing={s['crossing']} auc={s['auc']:.4f} "
              f"evals={s['precompute_evals']:.0f} residual_wrong={s['residual_wrong_tasks']}")
    print("  flags", B1, B2, B3, B4, "->", res["verdict"])


if __name__ == "__main__":
    main()

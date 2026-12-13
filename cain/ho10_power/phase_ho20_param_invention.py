"""RSI-HO-20: can the system invent behaviour outside its fixed primitive set?

Composition cannot create new atomic behaviour on this DSL (no base op is
expressible from the others at depth <=3). The remaining route to *new*
behaviour is parameter synthesis: a parameterised primitive family whose member
must be fitted from data.

Family: ``mod_m(x) = [v % m for v in x]``, m in 2..16. Targets are
``reducer(mod_m(x))`` for m in {5, 7, 11, 13} — values absent from every catalog
the system was given.

Arms
----
  BASE      the frozen base DSL (10 atoms)                    -> predicted 0
  DEPTH3    depth-3 compositions of the base DSL (2,411)      -> predicted 0
  PARAM     base depth-2 catalog + all 15 mod_m candidates    -> predicted high
  ORACLE    base depth-2 catalog + only the true mod_m        -> upper bound
  RANDOM_M  base depth-2 catalog + one wrong m (control)

Preregistered (held-out, budget 3,200 candidate ops)
---------------------------------------------------
  Q1 INVENTION : held(PARAM) >= 0.70
  Q2 EQUIVALENCE: held(PARAM) - held(ORACLE) >= -0.10
  Q3 NECESSITY : held(PARAM) - held(DEPTH3) >= +0.50
  PARAM_INVENTION_SUPPORTED iff Q1 and Q2 and Q3.

If Q1 passes but Q2 fails, parameter search costs real capability. If Q3 fails,
the base DSL already covers the tasks and the family is not calibrated.
"""
from __future__ import annotations

import hashlib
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
from cain.meta_evo_v4.blinded_evaluator_v4 import IndependentBlindedEvaluatorV4  # noqa: E402
from cain.meta_evo_v9.atom_dsl import BASE_OPS, attempt_dsl, build_atom_catalog  # noqa: E402
from cain.ho10_power.depth_closure import extend  # noqa: E402
from cain.ho10_power.param_dsl import M_GRID, PARAM_ATOMS, build_task, mod_m  # noqa: E402

OUT = REPO / "CAIN42_RSI_HO20_PARAM_INVENTION_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
N_SEEDS = 12
BUDGET = 3200
TRUE_M = [5, 7, 11, 13]
REDUCERS_FOR_TASKS = ["max", "drawdown", "sign_changes", "distinct"]
ARMS = ["BASE", "DEPTH3", "PARAM", "ORACLE", "RANDOM_M"]


def _catalogs(m_true: int, m_wrong: int):
    base = build_atom_catalog(base_only=True)
    l1 = build_atom_catalog(depth=2)
    l2, _ = extend(l1, BASE_OPS)
    l3, _ = extend(l2, BASE_OPS)
    param = dict(l1)
    param.update(PARAM_ATOMS)
    oracle = dict(l1)
    oracle[f"mod{m_true}"] = PARAM_ATOMS[f"mod{m_true}"]
    randm = dict(l1)
    randm[f"mod{m_wrong}"] = PARAM_ATOMS[f"mod{m_wrong}"]
    return {"BASE": base, "DEPTH3": l3, "PARAM": param, "ORACLE": oracle, "RANDOM_M": randm}


def _job(seed):
    ev = IndependentBlindedEvaluatorV4()
    rows = []
    for i, m in enumerate(TRUE_M):
        r = REDUCERS_FOR_TASKS[i % len(REDUCERS_FOR_TASKS)]
        task = build_task(seed + i * 17, mod_m(m), r, "ho20", f"mod{m}_{r}")
        m_wrong = 3 if m != 3 else 9
        cats = _catalogs(m, m_wrong)
        for arm in ARMS:
            res = attempt_dsl(task, BUDGET, cats[arm],
                              random.Random(f"ho20|{arm}|{seed}|{m}|{r}"),
                              evaluator=ev, blind_id=ev.blind_arm_id(f"HO20_{arm}"))
            rows.append({"seed": seed, "m": m, "reducer": r, "arm": arm,
                         "solved": bool(res["solved"]), "ops": res["total_ops"],
                         "fp": res["false_positives"],
                         "atom": res["atom"]})
    return rows


def main():
    beacon = get_drand_beacon()
    b = bytes.fromhex(beacon["randomness"])
    seeds, i = [], 0
    while len(seeds) < N_SEEDS:
        s = int.from_bytes(hashlib.sha256(b + b"|ho20|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 15000000
        if s not in seeds:
            seeds.append(s)
        i += 1

    pre = {
        "schema": "cain42.rsi_ho20.param_invention.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-20-PARAMETER-INVENTION",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Can the system fit a parameterised primitive outside every catalog it was given, "
                    "and does that beat composition-only search?",
        "seeds": seeds, "arms": ARMS, "budget_ops": BUDGET,
        "true_params": TRUE_M, "param_grid": M_GRID,
        "tasks": "4 per seed: reducer(mod_m(x)) for m in {5,7,11,13}, reducers max/drawdown/sign_changes/distinct",
        "hypotheses": {
            "Q1": "held(PARAM) >= 0.70",
            "Q2": "held(PARAM) - held(ORACLE) >= -0.10",
            "Q3": "held(PARAM) - held(DEPTH3) >= +0.50",
        },
        "decision": "PARAM_INVENTION_SUPPORTED iff Q1 and Q2 and Q3.",
        "framing": "parameter selection within a declared family, NOT open-ended primitive invention",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho20_param_invention.py",
            "cain/ho10_power/param_dsl.py",
            "cain/ho10_power/depth_closure.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pre_p = OUT / "RSI_HO20_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    with mp.get_context("fork").Pool(6, maxtasksperchild=4) as pool:
        jobs = pool.map(_job, seeds, chunksize=1)
    wall = round(time.perf_counter() - t0, 2)
    rows = [r for j in jobs for r in j]

    summary = {}
    for arm in ARMS:
        sub = [r for r in rows if r["arm"] == arm]
        sv = [1.0 if r["solved"] else 0.0 for r in sub]
        summary[arm] = {"solve": round(st.fmean(sv), 6), "n": len(sv),
                        "mean_ops": round(st.fmean([r["ops"] for r in sub]), 1),
                        "fp": sum(r["fp"] for r in sub),
                        "solved_atoms": sorted({r["atom"] for r in sub if r["solved"]})}
    g = lambda a: summary[a]["solve"]
    Q1 = bool(g("PARAM") >= 0.70)
    Q2 = bool(g("PARAM") - g("ORACLE") >= -0.10)
    Q3 = bool(g("PARAM") - g("DEPTH3") >= 0.50)
    verdict = "PARAM_INVENTION_SUPPORTED" if (Q1 and Q2 and Q3) else "PARAM_INVENTION_NOT_SUPPORTED"

    res = {"schema": "cain42.rsi_ho20.param_invention.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "seeds": seeds, "summary": summary,
           "Q1": Q1, "Q2": Q2, "Q3": Q3, "verdict": verdict, "raw_rows": rows}
    (OUT / "RSI_HO20_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-20 ===")
    for a, s in summary.items():
        print(f"  {a:9s} solve={s['solve']:.3f} ops={s['mean_ops']:7.0f} fp={s['fp']} atoms={s['solved_atoms']}")
    print("  Q1", Q1, "Q2", Q2, "Q3", Q3, "->", verdict)


if __name__ == "__main__":
    main()

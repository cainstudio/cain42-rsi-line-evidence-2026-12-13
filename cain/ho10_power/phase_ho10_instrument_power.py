"""RSI-HO-10: selection-instrument power, architecture-space degeneracy, and
successive-halving board allocation.

Motivation.  HO5-HO8 repeatedly failed the same way: a cheap *blind* selector
recovered the wrong architecture, and HO8 additionally required an exact Top-1
match that the board itself could not support (R9 0.3542 vs a five-architecture
tie at 0.3281).  Before spending another cycle on selector models, this study
measures the instrument the selector is scored against.

Preregistered primary endpoints (all fixed before any board is collected):

  E1  board test-retest reliability: Spearman between architecture means on two
      disjoint 48-draw halves, per pool, both cross-fit directions.
  E2  exact Top-1 agreement between the two halves.
  E3  practical-equivalence top-tier size at delta = 0.03 (the lineage SESOI).
  E4  power curve: P(pick in reference top tier) and P(exact Top-1) for uniform
      boards of M in {4,6,8,12,16,24,32,48} draws/architecture.
  E5  cross-family validity: Spearman between graded-board ranking and the
      deployment ranking on the 5 untouched domains, across 20 architectures.
  E6  successive-halving board vs uniform board at matched total evaluation
      runs (the amortization-boundary intervention).
  E7  architecture-space degeneracy: effective number of behaviourally distinct
      architectures (identical per-draw score vectors).

Decision rules (frozen):
  INSTRUMENT_UNRELIABLE  iff median E1 rho < 0.60 OR E2 agreement < 0.60.
  FAMILY_INVALID         iff E5 rho < 0.60.
  TARGET_DEGENERATE      iff median E3 top-tier size >= 5 of 10.
  RACING_SUPPORTED       iff at matched total runs (<=10% apart) successive
                         halving beats the uniform board by >= +0.10 in
                         P(top-tier) with disjoint 95% bootstrap CIs.

The study is *diagnostic-first*: it may confirm that the previous selector
failures were measurement failures.  That is a publishable result and it does
not upgrade any AGI/RSI/Level-E claim.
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

from cain.meta_evo_v3.phase4_rsi_so2 import get_drand_beacon, tsr_stamp
from cain.ho10_power.board_power import (
    POOLS, STATUS, board_run, deployment_run, pearson, ranks, sim_successive_halving,
    sim_uniform, spearman, spearman_perm_p, top_tier,
)

OUT = REPO / "CAIN42_RSI_HO10P_2026-12-12"
OUT.mkdir(exist_ok=True)
N_DRAWS = 96
HALF = N_DRAWS // 2
M_GRID = [4, 6, 8, 12, 16, 24, 32, 48]
R_REPLICATES = 400
DELTA = 0.03


def _job_board(a):
    pool, name, sd = a
    try:
        return board_run(pool, name, sd)
    except Exception as e:  # noqa: BLE001
        return {"pool": pool, "arch": name, "draw": sd, "error": f"{type(e).__name__}: {e}"}


def _job_deploy(a):
    pool, name, sd = a
    try:
        return deployment_run(pool, name, sd)
    except Exception as e:  # noqa: BLE001
        return {"pool": pool, "arch": name, "draw": sd, "error": f"{type(e).__name__}: {e}"}


def derive_draws(beacon: dict, n: int) -> list[int]:
    b = bytes.fromhex(beacon["randomness"])
    seeds, i = [], 0
    while len(seeds) < n:
        s = int.from_bytes(hashlib.sha256(b + b"|ho10draw|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 2000000
        if s not in seeds:
            seeds.append(s)
        i += 1
    return seeds


def boot_ci(vals: list[float], seed: int, n: int = 4000) -> list[float]:
    rng = random.Random(seed)
    bs = sorted(st.fmean(rng.choice(vals) for _ in range(len(vals))) for _ in range(n))
    return [round(bs[int(0.025 * n)], 6), round(bs[int(0.975 * n) - 1], 6)]


def _seed_int(*parts) -> int:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


def main():
    beacon = get_drand_beacon()
    draws = derive_draws(beacon, N_DRAWS)
    rng_split = random.Random(f"ho10|split|{beacon['randomness']}")
    order = list(range(N_DRAWS))
    rng_split.shuffle(order)
    half_a, half_b = order[:HALF], order[HALF:]
    deploy_draws = draws[:24]

    jobs_board = [(p, n, sd) for p, pool in POOLS.items() for n in pool for sd in draws]
    jobs_deploy = [(p, n, sd) for p, pool in POOLS.items() for n in pool for sd in deploy_draws]

    code_hashes = {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
        "cain/ho10_power/board_power.py",
        "cain/ho10_power/phase_ho10_instrument_power.py",
        "cain/meta_evo_v7/hard_family.py",
        "cain/meta_evo_v5/lodo_meta_evolver_v5.py",
        "cain/meta_evo_v5/phase_rsi_ho6_confirmatory.py",
        "cain/meta_evo_v5/phase_rsi_ho7_cm_confirm.py",
    )}
    pre = {
        "schema": "cain42.rsi_ho10p.board_power.preregistration.v1",
        "organization": "FIRME AI CORPORATION",
        "status_line": STATUS,
        "study_id": "RSI-HO-10P-SELECTION-INSTRUMENT-POWER",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Are HO5-HO8 selector failures caused by an unreliable selection target "
                    "(measurement), by a proxy that misses the causal drivers (model), or by "
                    "the board family being a poor proxy for deployment (family)?",
        "pools": {p: {n: a for n, a in po.items()} for p, po in POOLS.items()},
        "draws": draws, "deploy_draws": deploy_draws,
        "crossfit": {"half_a_idx": half_a, "half_b_idx": half_b},
        "randomness_beacon": beacon,
        "n_draws": N_DRAWS, "delta_practical_equivalence": DELTA,
        "m_grid": M_GRID, "r_replicates": R_REPLICATES,
        "racing": {"eta": 2, "stage_m": [3, 4], "uniform_m": [5, 7],
                   "matched_pairs": [[5, 3], [7, 4]],
                   "matching": "total evaluation runs within 10%"},
        "endpoints": {
            "E1": "Spearman(arch means half A, half B) per pool per fold; median reported",
            "E2": "fraction of folds with identical argmax",
            "E3": "top-tier size at delta=0.03 on each reference half",
            "E4": "P(pick in reference top tier) vs M, exact-Top1 vs M, measured board ops",
            "E5": "Spearman(board rank, deployment rank) across 20 architectures",
            "E6": "successive halving vs uniform at matched runs",
            "E7": "effective architecture diversity (identical per-draw score vectors)",
        },
        "decision_rules": {
            "INSTRUMENT_UNRELIABLE": "median E1 rho < 0.60 OR E2 agreement < 0.60",
            "FAMILY_INVALID": "E5 rho < 0.60",
            "TARGET_DEGENERATE": "median E3 top-tier size >= 5 of 10",
            "RACING_SUPPORTED": "SH - uniform P(top-tier) >= +0.10 at matched runs, CIs disjoint",
        },
        "claim_policy": "Diagnostic study. No AGI/RSI/Level-E upgrade. Negative results preserved.",
        "code_hashes": code_hashes,
    }
    pre_p = OUT / "RSI_HO10P_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, "draws", len(draws), flush=True)

    t0 = time.perf_counter()
    with mp.get_context("fork").Pool(6, maxtasksperchild=24) as pool:
        brows = pool.map(_job_board, jobs_board, chunksize=1)
        drows = pool.map(_job_deploy, jobs_deploy, chunksize=1)
    wall = round(time.perf_counter() - t0, 2)
    print("collected", len(brows), len(drows), "in", wall, "s", flush=True)

    berr = [r for r in brows if "error" in r]
    derr = [r for r in drows if "error" in r]

    # ---- arrange into matrices aligned to `draws` -------------------------
    board: dict[str, dict[str, dict]] = {}
    for r in brows:
        if "error" in r:
            continue
        board.setdefault(r["pool"], {}).setdefault(r["arch"], {})[r["draw"]] = r
    deploy: dict[str, dict[str, dict]] = {}
    for r in drows:
        if "error" in r:
            continue
        deploy.setdefault(r["pool"], {}).setdefault(r["arch"], {})[r["draw"]] = r

    def matrix(pool: str, field: str, seeds: list[int]) -> dict[str, list[float]]:
        return {a: [board[pool][a][s][field] for s in seeds] for a in board[pool]}

    analysis: dict = {"errors": {"board": len(berr), "deploy": len(derr)}, "pools": {}}
    med_rho, e2_vals, tt_sizes = [], [], []

    for pool in POOLS:
        S = matrix(pool, "solve", draws)
        O = matrix(pool, "board_ops", draws)
        archs = list(S)

        # E7 -- degeneracy: identical score trajectories
        sig = {}
        for a in archs:
            sig.setdefault(tuple(S[a]), []).append(a)
        classes = list(sig.values())
        ead = len(classes)
        pair_rhos = [spearman(S[a], S[b]) for i, a in enumerate(archs) for b in archs[i + 1:]]

        folds = []
        for name, eval_idx, ref_idx in (("A_eval__B_ref", half_a, half_b),
                                        ("B_eval__A_ref", half_b, half_a)):
            em = {a: st.fmean(S[a][i] for i in eval_idx) for a in archs}
            rm = {a: st.fmean(S[a][i] for i in ref_idx) for a in archs}
            rho = spearman([em[a] for a in archs], [rm[a] for a in archs])
            pval = spearman_perm_p([em[a] for a in archs], [rm[a] for a in archs])
            tier = top_tier(rm, DELTA)
            folds.append({
                "fold": name, "eval_means": {a: round(em[a], 6) for a in archs},
                "ref_means": {a: round(rm[a], 6) for a in archs},
                "spearman": round(rho, 6), "spearman_perm_p": round(pval, 6),
                "eval_top1": max(em, key=lambda a: (em[a], a)),
                "ref_top1": max(rm, key=lambda a: (rm[a], a)),
                "ref_top_tier": tier, "ref_top_tier_size": len(tier),
                "exact_top1_agreement": max(em, key=lambda a: (em[a], a)) == max(rm, key=lambda a: (rm[a], a)),
            })
            med_rho.append(rho)
            e2_vals.append(1.0 if folds[-1]["exact_top1_agreement"] else 0.0)
            tt_sizes.append(len(tier))

        # E4 -- power curve for the uniform board
        powr = {}
        per_run_ops = st.fmean(st.fmean(O[a]) for a in archs)
        for M in M_GRID:
            reps = []
            rng = random.Random(_seed_int("ho10|pow", pool, M))
            for _ in range(R_REPLICATES):
                for eval_idx, ref_idx in ((half_a, half_b), (half_b, half_a)):
                    rm = {a: st.fmean(S[a][i] for i in ref_idx) for a in archs}
                    tier = set(top_tier(rm, DELTA))
                    pick = sim_uniform(S, eval_idx, M, rng)
                    if not pick["ok"]:
                        continue
                    reps.append({"top": pick["pick"] in tier,
                                 "exact": pick["pick"] == max(rm, key=lambda a: (rm[a], a))})
            v = [1.0 if r["top"] else 0.0 for r in reps]
            if not reps:
                powr[M] = {"p_top_tier": None, "p_exact_top1": None, "p_top_tier_ci": None,
                           "runs": M * len(archs), "board_ops_mean": round(M * per_run_ops, 1),
                           "skipped": True}
                continue
            p_top = st.fmean(v)
            p_exact = st.fmean(1.0 if r["exact"] else 0.0 for r in reps)
            powr[M] = {"p_top_tier": round(p_top, 4), "p_exact_top1": round(p_exact, 4),
                       "p_top_tier_ci": boot_ci(v, _seed_int("ho10|powci", pool, M)),
                       "runs": M * len(archs),
                       "board_ops_mean": round(M * per_run_ops, 1)}

        analysis["pools"][pool] = {
            "n_arch": len(archs),
            "effective_architecture_diversity": ead,
            "identical_classes": [[a for a in c] for c in classes if len(c) > 1],
            "median_pairwise_spearman": round(st.median(pair_rhos), 4),
            "per_run_ops_mean": round(per_run_ops, 1),
            "folds": folds,
            "power_curve": powr,
        }

    # ---- E5 cross-family validity ----------------------------------------
    all_archs = [(p, a) for p in POOLS for a in POOLS[p]]
    bvec, dvec, cross_rows = [], [], []
    for p, a in all_archs:
        bm = st.fmean(board[p][a][s]["solve"] for s in deploy_draws)
        dm = st.fmean(deploy[p][a][s]["solve"] for s in deploy_draws)
        bvec.append(bm)
        dvec.append(dm)
        cross_rows.append({"pool": p, "arch": a, "board_mean24": round(bm, 6),
                           "deploy_mean24": round(dm, 6)})
    e5_rho = spearman(bvec, dvec)
    e5_p = spearman_perm_p(bvec, dvec)
    # within-pool too (n=10 each)
    e5_by_pool = {}
    for p in POOLS:
        bv = [st.fmean(board[p][a][s]["solve"] for s in deploy_draws) for a in POOLS[p]]
        dv = [st.fmean(deploy[p][a][s]["solve"] for s in deploy_draws) for a in POOLS[p]]
        e5_by_pool[p] = {"spearman": round(spearman(bv, dv), 6),
                         "perm_p": round(spearman_perm_p(bv, dv), 6)}
    analysis["cross_family"] = {"spearman_all20": round(e5_rho, 6),
                                "perm_p_all20": round(e5_p, 6),
                                "by_pool": e5_by_pool, "rows": cross_rows}

    # ---- E6 racing vs uniform at matched runs ----------------------------
    racing = {}
    for pool in POOLS:
        S = matrix(pool, "solve", draws)
        archs = list(S)
        per_run_ops = analysis["pools"][pool]["per_run_ops_mean"]
        arms = {}
        for uM in (5, 7, 8):
            arms[f"uniform_m{uM}"] = ("uniform", uM)
        for sm in (3, 4):
            arms[f"sh_stage{sm}"] = ("sh", sm)
        out = {}
        for label, (kind, val) in arms.items():
            reps = []
            rng = random.Random(_seed_int("ho10|race", pool, label))
            for _ in range(R_REPLICATES):
                for eval_idx, ref_idx in ((half_a, half_b), (half_b, half_a)):
                    rm = {a: st.fmean(S[a][i] for i in ref_idx) for a in archs}
                    tier = set(top_tier(rm, DELTA))
                    r = (sim_uniform(S, eval_idx, val, rng) if kind == "uniform"
                         else sim_successive_halving(S, eval_idx, val, rng, eta=2))
                    if not r["ok"]:
                        continue
                    reps.append({"top": r["pick"] in tier, "runs": r["runs"],
                                 "exact": r["pick"] == max(rm, key=lambda a: (rm[a], a))})
            v = [1.0 if r["top"] else 0.0 for r in reps]
            if not reps:
                out[label] = {"p_top_tier": None, "ci": None, "p_exact_top1": None,
                              "runs_mean": None, "board_ops_mean": None, "skipped": True}
                continue
            out[label] = {"p_top_tier": round(st.fmean(v), 4),
                          "ci": boot_ci(v, _seed_int("ho10|raceci", pool, label)),
                          "p_exact_top1": round(st.fmean(1.0 if r["exact"] else 0.0 for r in reps), 4),
                          "runs_mean": round(st.fmean(r["runs"] for r in reps), 1),
                          "board_ops_mean": round(st.fmean(r["runs"] for r in reps) * per_run_ops, 1)}
        racing[pool] = out
    analysis["racing"] = racing

    # ---- decision rules ---------------------------------------------------
    med_rho_v = st.median(med_rho)
    e2_agree = st.fmean(e2_vals)
    tt_med = st.median(tt_sizes)
    instrument_unreliable = bool(med_rho_v < 0.60 or e2_agree < 0.60)
    family_invalid = bool(e5_rho < 0.60)
    target_degenerate = bool(tt_med >= 5)
    racing_verdict = {}
    for pool, out in racing.items():
        det = {}
        labels = [k for k, v in out.items() if not v.get("skipped")]
        for u in ("uniform_m5", "uniform_m7", "uniform_m8"):
            for s in ("sh_stage3", "sh_stage4"):
                if u not in labels or s not in labels:
                    continue
                ur, sr = out[u]["runs_mean"], out[s]["runs_mean"]
                if abs(sr - ur) / max(ur, 1e-9) <= 0.10:
                    gain = out[s]["p_top_tier"] - out[u]["p_top_tier"]
                    det[f"{s}_vs_{u}"] = {
                        "runs_uniform": ur, "runs_sh": sr, "delta_p_top_tier": round(gain, 4),
                        "ci_disjoint": bool(out[s]["ci"][0] > out[u]["ci"][1]),
                        "supported": bool(gain >= 0.10 and out[s]["ci"][0] > out[u]["ci"][1]),
                    }
        racing_verdict[pool] = det

    verdicts = {
        "instrument_unreliable": instrument_unreliable,
        "family_invalid": family_invalid,
        "target_degenerate": target_degenerate,
        "median_spearman": round(med_rho_v, 6),
        "exact_top1_agreement": round(e2_agree, 4),
        "median_top_tier_size": tt_med,
        "cross_family_spearman": round(e5_rho, 6),
        "racing": racing_verdict,
    }
    primary = ("SELECTION_TARGET_UNRELIABLE" if instrument_unreliable else "SELECTION_TARGET_RELIABLE")
    if family_invalid:
        primary += " · BOARD_FAMILY_INVALID"
    if target_degenerate:
        primary += " · TARGET_DEGENERATE_AT_SESOI"

    res = {
        "schema": "cain42.rsi_ho10p.board_power.results.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": pre["study_id"], "prereg_sha256": pre_sha,
        "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
        "draws": draws, "deploy_draws": deploy_draws,
        "crossfit": {"half_a_idx": half_a, "half_b_idx": half_b},
        "board": {p: {a: {"solve": [board[p][a][s]["solve"] for s in draws],
                          "board_ops": [board[p][a][s]["board_ops"] for s in draws],
                          "meta_ops": [board[p][a][s]["meta_ops"] for s in draws],
                          "eval_ops": [board[p][a][s]["eval_ops"] for s in draws]}
                      for a in POOLS[p]} for p in POOLS},
        "deploy": {p: {a: {"solve": [deploy[p][a][s]["solve"] for s in deploy_draws],
                           "full_ops": [deploy[p][a][s]["full_ops"] for s in deploy_draws]}
                       for a in POOLS[p]} for p in POOLS},
        "analysis": analysis, "verdicts": verdicts, "primary_verdict": primary,
        "errors": analysis["errors"],
    }
    (OUT / "RSI_HO10P_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-10 ===")
    print("median Spearman", round(med_rho_v, 4), "| exact Top-1 agreement", round(e2_agree, 3))
    print("median top-tier size", tt_med, "| cross-family rho", round(e5_rho, 4))
    for p in POOLS:
        pa = analysis["pools"][p]
        print(f"  {p}: EAD {pa['effective_architecture_diversity']}/{pa['n_arch']}"
              f" median-pair-rho {pa['median_pairwise_spearman']}")
        for M in M_GRID:
            pc = pa["power_curve"][M]
            pt = "n/a" if pc["p_top_tier"] is None else f"{pc['p_top_tier']:.3f}"
            pe = "n/a" if pc["p_exact_top1"] is None else f"{pc['p_exact_top1']:.3f}"
            print(f"     M={M:3d} p_top={pt} p_exact={pe} ops={pc['board_ops_mean']:.0f}")
        for k, v in analysis["racing"][p].items():
            val = "skipped" if v.get("skipped") else f"p_top={v['p_top_tier']:.3f} CI={v['ci']} runs={v['runs_mean']}"
            print(f"     racing {k:12s} {val}")
    print("PRIMARY:", primary)
    print("DECISIONS:", json.dumps({k: v for k, v in verdicts.items() if k != "racing"}, indent=1))
    print("RACING:", json.dumps(racing_verdict, indent=1))
    print("errors", analysis["errors"])


if __name__ == "__main__":
    main()

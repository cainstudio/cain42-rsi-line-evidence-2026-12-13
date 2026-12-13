"""RSI-HO-11: out-of-sample confirmation of two alternatives to offline
select-then-commit.

HO-5..HO-10P all assume the same pipeline: run a board of candidate
architectures, pick one, commit.  HO-10P measures that pipeline's instrument.
This study asks whether the pipeline itself is the mistake, on a *third*
architecture distribution (P_C, never used before) and *fresh* task draws.

Preregistered arms
------------------
Racing (E1): successive halving (eta=2, 3 draws/round = 51 runs; 4 draws/round
= 68 runs) vs uniform boards at matched total runs (uniform m=5 = 50 runs,
uniform m=7 = 70 runs).  Endpoint: probability the selected architecture is in
the reference top tier (delta = 0.03).  Paired resampling: every policy sees
the same shuffled draw pool per replicate.

Portfolio (E2): online bandit allocation over architectures during the
deployment stream (UCB1, fractional Thompson, epsilon-greedy) vs
  - random allocation (no learning),
  - offline board select-then-commit at m=5 and m=20 (the incumbent pipeline),
  - fixed-best-in-hindsight (non-deployable upper bound).
Endpoint: mean solve rate over a 96-task stream, total *measured* ops, and
regret against the hindsight best.

Decision rules (frozen)
-----------------------
RACING_CONFIRMED iff (sh3 - uniform5 >= +0.10 and CIs disjoint) OR
                       (sh4 - uniform7 >= +0.10 and CIs disjoint), Holm over 2.
PORTFOLIO_SUPPORTED iff
   A1: UCB1 - random >= +0.10 with 95% CI low > 0
   A2: UCB1 - offline_m5 >= +0.03 with 95% CI low > 0
   A3: UCB1 >= oracle_hindsight - 0.03
   (A1 and A2 Holm-corrected.)

If both fail, the honest conclusion is that selection/allocation is
information-limited, which would close the selector line rather than extend it.
"""
from __future__ import annotations

import hashlib
import json
import math
import multiprocessing as mp
import pathlib
import random
import statistics as st
import sys
import time

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.ho10_power.board_power import (  # noqa: E402
    STATUS, board_run, sim_successive_halving, sim_uniform, top_tier,
)
from cain.ho10_power.holdout_pool import POOL_NAME, FRESH2_POOL  # noqa: E402
from cain.meta_evo_v3.phase4_rsi_so2 import get_drand_beacon, tsr_stamp  # noqa: E402

OUT = REPO / "CAIN42_RSI_HO11_2026-12-12"
OUT.mkdir(exist_ok=True)
N_DRAWS = 192
N_REF = 96
DELTA = 0.03
R_REPS = 2000
STREAM_N = 64


def _job(a):
    pool, name, sd = a
    try:
        return board_run(pool, name, sd)
    except Exception as e:  # noqa: BLE001
        return {"pool": pool, "arch": name, "draw": sd, "error": f"{type(e).__name__}: {e}"}


def derive(beacon: dict, n: int) -> list[int]:
    b = bytes.fromhex(beacon["randomness"])
    out, i = [], 0
    while len(out) < n:
        s = int.from_bytes(hashlib.sha256(b + b"|ho11draw|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 3000000
        if s not in out:
            out.append(s)
        i += 1
    return out


def _seed_int(*parts) -> int:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


def boot_ci(vals: list[float], seed: int, n: int = 1200) -> list[float]:
    rng = random.Random(seed)
    bs = sorted(st.fmean(rng.choice(vals) for _ in range(len(vals))) for _ in range(n))
    return [round(bs[int(0.025 * n)], 6), round(bs[int(0.975 * n) - 1], 6)]


def holm(pvals: dict[str, float]) -> dict[str, float]:
    order = sorted(pvals, key=lambda k: pvals[k])
    m = len(order)
    out, prev = {}, 0.0
    for i, k in enumerate(order):
        adj = min(1.0, (m - i) * pvals[k])
        prev = max(prev, adj)
        out[k] = prev
    return out


# ---------------------------------------------------------------------------
# Online portfolio policies.  Each observes only past steps.
# ---------------------------------------------------------------------------

def run_stream(score, ops, archs, order, policy, rng, board_runs=0):
    n_state = {a: 0 for a in archs}
    sum_state = {a: 0.0 for a in archs}
    total = 0.0
    total_ops = 0.0
    t = 0
    for d in range(len(order)):
        if policy == "ucb1":
            if t < len(archs):
                a = archs[t]           # forced initialisation sweep
            else:
                a = max(archs, key=lambda x: sum_state[x] / n_state[x]
                        + math.sqrt(2.0 * math.log(t) / n_state[x]))
        elif policy == "thompson":
            a = max(archs, key=lambda x: rng.betavariate(1.0 + sum_state[x],
                                                         1.0 + (n_state[x] - sum_state[x])))
        elif policy == "epsgreedy":
            if rng.random() < 0.10:
                a = rng.choice(archs)
            else:
                a = max(archs, key=lambda x: (sum_state[x] / n_state[x]) if n_state[x] else 1.0)
        elif policy == "random":
            a = rng.choice(archs)
        elif policy.startswith("offline"):
            a = policy.split(":")[1]
        else:
            raise ValueError(policy)
        idx = order[d]
        r = score[a][idx]
        total += r
        total_ops += ops[a][idx]
        n_state[a] += 1
        sum_state[a] += r
        t += 1
    return {"mean": total / len(order), "ops": total_ops + board_runs * 0.0,
            "stream_ops": total_ops}


def main():
    beacon = get_drand_beacon()
    draws = derive(beacon, N_DRAWS)
    rng_split = random.Random(f"ho11|split|{beacon['randomness']}")
    order = list(range(N_DRAWS))
    rng_split.shuffle(order)
    ref_idx, eval_idx = order[:N_REF], order[N_REF:]

    code_hashes = {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
        "cain/ho10_power/board_power.py",
        "cain/ho10_power/holdout_pool.py",
        "cain/ho10_power/phase_ho11_holdout.py",
        "cain/meta_evo_v7/hard_family.py",
        "cain/meta_evo_v5/lodo_meta_evolver_v5.py",
        "cain/meta_evo_v5/phase_rsi_ho6_confirmatory.py",
        "cain/meta_evo_v5/phase_rsi_ho7_cm_confirm.py",
    )}
    pre = {
        "schema": "cain42.rsi_ho11.holdout.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-11-ALLOCATION-HOLDOUT",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "On a third, never-evaluated architecture distribution, does "
                    "(a) racing allocation or (b) online portfolio adaptation beat the "
                    "offline select-then-commit pipeline at matched or lower measured compute?",
        "pool": FRESH2_POOL, "pool_name": POOL_NAME,
        "draws": draws, "ref_idx": ref_idx, "eval_idx": eval_idx,
        "n_draws": N_DRAWS, "n_ref": N_REF, "delta": DELTA,
        "r_reps": R_REPS, "stream_n": STREAM_N,
        "racing": {"uniform_m": [5, 7, 8], "sh_stage_m": [3, 4], "eta": 2,
                   "matched": {"sh_stage3": "uniform_m5", "sh_stage4": "uniform_m7"}},
        "portfolio": {"policies": ["ucb1", "thompson", "epsgreedy", "random",
                                   "offline_m5", "offline_m20"],
                      "offline_board_runs": {"offline_m5": 50, "offline_m20": 200}},
        "endpoints": {
            "E1": "P(selected in reference top tier) per racing/uniform arm",
            "E2": "stream mean solve, measured ops, regret vs hindsight best",
            "E3": "efficiency-aware tie-break: within the board's delta-tier, pick the "
                  "measured-cheapest architecture; test capability non-inferiority "
                  "(>= -0.03 vs argmax) and per-run ops ratio (< 1.0)",
        },
        "decision_rules": {
            "RACING_CONFIRMED": "(sh3-uniform5 >= +0.10 & CIs disjoint) OR (sh4-uniform7 >= +0.10 & CIs disjoint), Holm over 2",
            "PORTFOLIO_SUPPORTED": "A1 UCB1-random >= +0.10 (CI low>0) AND A2 UCB1-offline_m5 >= +0.03 (CI low>0) Holm over 2 AND A3 UCB1 >= oracle_hindsight - 0.03",
            "EFT_SUPPORTED": "for some m in {5,8,20}: eval capability(EFT) - capability(ARGMAX) >= -0.03 with CI low > -0.03 AND ops(EFT)/ops(ARGMAX) < 0.90",
        },
        "claim_policy": "Confirmatory on a fresh pool and fresh draws. No AGI/RSI/Level-E upgrade.",
        "randomness_beacon": beacon,
        "code_hashes": code_hashes,
    }
    pre_p = OUT / "RSI_HO11_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    jobs = [(POOL_NAME, n, sd) for n in FRESH2_POOL for sd in draws]
    with mp.get_context("fork").Pool(6, maxtasksperchild=24) as pool:
        rows = pool.map(_job, jobs, chunksize=1)
    wall = round(time.perf_counter() - t0, 2)
    errs = [r for r in rows if "error" in r]
    print("collected", len(rows), "errors", len(errs), "in", wall, "s", flush=True)

    cell = {}
    for r in rows:
        if "error" not in r:
            cell.setdefault(r["arch"], {})[r["draw"]] = r
    archs = [a for a in FRESH2_POOL if a in cell]
    score = {a: [cell[a][s]["solve"] for s in draws] for a in archs}
    ops = {a: [cell[a][s]["board_ops"] for s in draws] for a in archs}
    per_run = st.fmean(st.fmean(ops[a]) for a in archs)

    ref_means = {a: st.fmean(score[a][i] for i in ref_idx) for a in archs}
    tier = set(top_tier(ref_means, DELTA))
    ref_rank = sorted(archs, key=lambda a: -ref_means[a])
    ref_best = ref_rank[0]
    n_arch = len(archs)
    chance_top_tier = len(tier) / n_arch
    pair_diffs = [abs(ref_means[a] - ref_means[b]) for i, a in enumerate(archs)
                  for b in archs[i + 1:]]
    median_pair_diff = st.median(pair_diffs)
    frac_pairs_within_delta = st.fmean(1.0 if d < DELTA else 0.0 for d in pair_diffs)
    target_degenerate = bool(len(tier) > 4)
    no_signal = bool(len(tier) >= 6 or frac_pairs_within_delta >= 0.60)

    # ---- E3 efficiency-aware tie-break (EFT) ----------------------------
    def board_pick(allowed, m, rng):
        means, oo = {}, {}
        for a in archs:
            idx = rng.sample(allowed, m)
            means[a] = st.fmean([score[a][i] for i in idx])
            oo[a] = st.fmean([ops[a][i] for i in idx])
        amax = max(means, key=lambda a: (means[a], a))
        best = max(means.values())
        loc = [a for a in archs if means[a] >= best - DELTA - 1e-12]
        eft = min(loc, key=lambda a: (oo[a], a))
        return amax, eft, oo

    eval_means = {a: st.fmean(score[a][i] for i in eval_idx) for a in archs}
    eft_out = {}
    for m in (5, 8, 20):
        caps_a, caps_e, ops_a, ops_e = [], [], [], []
        for rep in range(R_REPS):
            rng = random.Random(_seed_int("ho11|eft", rep, m))
            amax, eft, oo = board_pick(ref_idx, m, rng)
            caps_a.append(eval_means[amax]); caps_e.append(eval_means[eft])
            ops_a.append(oo[amax]); ops_e.append(oo[eft])
        d = [x - y for x, y in zip(caps_e, caps_a)]
        ratio = st.fmean(ops_e) / st.fmean(ops_a)
        ci = boot_ci(d, _seed_int("ho11|eftci", m))
        eft_out[f"m{m}"] = {
            "capability_argmax": round(st.fmean(caps_a), 6),
            "capability_eft": round(st.fmean(caps_e), 6),
            "capability_delta_eft_minus_argmax": round(st.fmean(d), 6),
            "capability_delta_ci": ci,
            "ops_argmax": round(st.fmean(ops_a), 1),
            "ops_eft": round(st.fmean(ops_e), 1),
            "ops_ratio": round(ratio, 4),
            "frac_eft_equals_argmax": round(st.fmean(1.0 if x == 0.0 else 0.0 for x in d), 4),
        }
    eft_supported = any(v["capability_delta_eft_minus_argmax"] >= -0.03
                        and v["capability_delta_ci"][0] > -0.03
                        and v["ops_ratio"] < 0.90 for v in eft_out.values())

    # ---- E1 racing (paired resampling) ----------------------------------
    racing = {}
    draws_paired = {}
    for label, kind, val in (("uniform_m5", "u", 5), ("uniform_m7", "u", 7),
                             ("uniform_m8", "u", 8), ("sh_stage3", "s", 3),
                             ("sh_stage4", "s", 4)):
        hits, runs, exact = [], [], []
        for rep in range(R_REPS):
            rng = random.Random(_seed_int("ho11|race", rep))
            pool_idx = list(eval_idx)
            rng.shuffle(pool_idx)
            r = (sim_uniform(score, pool_idx, val, rng) if kind == "u"
                 else sim_successive_halving(score, pool_idx, val, rng, eta=2))
            if not r.get("ok"):
                continue
            hits.append(1.0 if r["pick"] in tier else 0.0)
            runs.append(r["runs"])
            exact.append(1.0 if r["pick"] == ref_best else 0.0)
        if not hits:
            racing[label] = {"skipped": True}
            draws_paired[label] = [0.0] * R_REPS
            continue
        racing[label] = {"p_top_tier": round(st.fmean(hits), 4),
                         "skill_vs_chance": round((st.fmean(hits) - chance_top_tier)
                                                  / max(1e-9, 1.0 - chance_top_tier), 4),
                         "ci": boot_ci(hits, _seed_int("ho11|raceci", label)),
                         "p_exact_ref_best": round(st.fmean(exact), 4),
                         "runs_mean": round(st.fmean(runs), 1),
                         "board_ops_mean": round(st.fmean(runs) * per_run, 1)}
        draws_paired[label] = hits

    def paired(a, b):
        d = [x - y for x, y in zip(draws_paired[a], draws_paired[b])]
        m = st.fmean(d)
        se = st.stdev(d) / math.sqrt(len(d)) if len(d) > 1 else 0.0
        p = 0.5 * math.erfc((m / se) / math.sqrt(2)) if se > 1e-12 else 0.0
        return {"mean": round(m, 6), "ci": boot_ci(d, _seed_int("ho11|pair", a, b)),
                "p_one": p}

    race_contrasts = {"sh_stage3_minus_uniform_m5": paired("sh_stage3", "uniform_m5"),
                      "sh_stage4_minus_uniform_m7": paired("sh_stage4", "uniform_m7")}
    hp = holm({k: v["p_one"] for k, v in race_contrasts.items()})
    for k in race_contrasts:
        race_contrasts[k]["holm_p"] = hp[k]
        race_contrasts[k]["supported"] = bool(race_contrasts[k]["mean"] >= 0.10
                                              and race_contrasts[k]["ci"][0] > 0
                                              and hp[k] < 0.05)
    racing_confirmed = bool((not target_degenerate)
                            and any(v["supported"] for v in race_contrasts.values()))

    # ---- E2 portfolio ----------------------------------------------------
    portfolios = {}
    per_rep = {}
    for rep in range(R_REPS):
        rng = random.Random(_seed_int("ho11|stream", rep))
        so = list(eval_idx)
        rng.shuffle(so)
        so = so[:STREAM_N]
        res = {}
        for pol in ("ucb1", "thompson", "epsgreedy", "random"):
            res[pol] = run_stream(score, ops, archs, so, pol, rng)
        # offline select-then-commit: board on the reference pool
        for m, name in ((5, "offline_m5"), (20, "offline_m20")):
            if m > len(ref_idx):
                continue
            brng = random.Random(_seed_int("ho11|board", rep, m))
            pick = sim_uniform(score, ref_idx, m, brng)["pick"]
            r = run_stream(score, ops, archs, so, f"offline:{pick}", rng)
            r["ops"] = r["stream_ops"] + m * len(archs) * per_run
            r["pick"] = pick
            res[name] = r
        # hindsight best fixed on the realised stream
        so_means = {a: st.fmean(score[a][i] for i in so) for a in archs}
        best = max(so_means, key=lambda a: (so_means[a], a))
        res["oracle_hindsight"] = {"mean": so_means[best], "ops": 0.0,
                                   "stream_ops": 0.0, "pick": best}
        res["ref_best_fixed"] = {"mean": st.fmean(score[ref_best][i] for i in so),
                                 "ops": N_REF * len(archs) * per_run, "stream_ops": 0.0,
                                 "pick": ref_best}
        per_rep[rep] = res

    all_pols = [k for k in per_rep[0]]
    for pol in [k for k in ("ucb1","thompson","epsgreedy","random","offline_m5",
                            "offline_m20","oracle_hindsight","ref_best_fixed") if k in all_pols]:
        vals = [per_rep[r][pol]["mean"] for r in per_rep]
        opsv = [per_rep[r][pol]["ops"] for r in per_rep]
        portfolios[pol] = {"mean": round(st.fmean(vals), 6),
                           "ci": boot_ci(vals, _seed_int("ho11|pol", pol)),
                           "ops_mean": round(st.fmean(opsv), 1),
                           "cap_per_10k_ops": round(st.fmean(vals) / max(0.1, st.fmean(opsv) / 10000), 6)}

    def stream_paired(a, b):
        d = [per_rep[r][a]["mean"] - per_rep[r][b]["mean"] for r in per_rep]
        m = st.fmean(d)
        se = st.stdev(d) / math.sqrt(len(d))
        p = 0.5 * math.erfc((m / se) / math.sqrt(2)) if se > 1e-12 else 0.0
        return {"mean": round(m, 6), "ci": boot_ci(d, _seed_int("ho11|sp", a, b)), "p_one": p}

    pf = {"A1_ucb1_minus_random": stream_paired("ucb1", "random"),
          "A2_ucb1_minus_offline_m5": stream_paired("ucb1", "offline_m5"),
          "A3_ucb1_minus_oracle": stream_paired("ucb1", "oracle_hindsight")}
    hp2 = holm({k: pf[k]["p_one"] for k in ("A1_ucb1_minus_random", "A2_ucb1_minus_offline_m5")})
    for k in hp2:
        pf[k]["holm_p"] = hp2[k]
    a1 = bool(pf["A1_ucb1_minus_random"]["mean"] >= 0.10 and pf["A1_ucb1_minus_random"]["ci"][0] > 0 and hp2["A1_ucb1_minus_random"] < 0.05)
    a2 = bool(pf["A2_ucb1_minus_offline_m5"]["mean"] >= 0.03 and pf["A2_ucb1_minus_offline_m5"]["ci"][0] > 0 and hp2["A2_ucb1_minus_offline_m5"] < 0.05)
    a3 = bool(pf["A3_ucb1_minus_oracle"]["mean"] >= -0.03)
    portfolio_supported = bool(a1 and a2 and a3)

    verdict = []
    if target_degenerate:
        verdict.append("RACING_INCONCLUSIVE_TARGET_DEGENERATE")
    elif racing_confirmed:
        verdict.append("RACING_CONFIRMED")
    else:
        verdict.append("RACING_NOT_CONFIRMED")
    if no_signal:
        verdict.append("SUBSTRATE_HAS_NO_SELECTION_SIGNAL")
    verdict.append("EFT_SUPPORTED" if eft_supported else "EFT_NOT_SUPPORTED")
    if portfolio_supported:
        verdict.append("PORTFOLIO_SUPPORTED")
    else:
        verdict.append("PORTFOLIO_NOT_SUPPORTED")

    res = {
        "schema": "cain42.rsi_ho11.holdout.results.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": pre["study_id"], "prereg_sha256": pre_sha,
        "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
        "pool_name": POOL_NAME, "draws": draws, "ref_idx": ref_idx, "eval_idx": eval_idx,
        "reference_means": {a: round(ref_means[a], 6) for a in archs},
        "reference_rank": ref_rank, "reference_top_tier": sorted(tier),
        "top_tier_size": len(tier), "chance_top_tier": round(chance_top_tier, 4),
        "median_pairwise_ref_diff": round(median_pair_diff, 6),
        "frac_pairs_within_delta": round(frac_pairs_within_delta, 4),
        "target_degenerate": target_degenerate, "no_signal": no_signal,
        "per_run_ops_mean": round(per_run, 1),
        "board": {a: {"solve": score[a], "board_ops": ops[a]} for a in archs},
        "racing": racing, "race_contrasts": race_contrasts,
        "racing_confirmed": racing_confirmed,
        "portfolio": portfolios, "portfolio_contrasts": pf,
        "eft": eft_out, "eft_supported": eft_supported,
        "portfolio_flags": {"A1": a1, "A2": a2, "A3": a3},
        "portfolio_supported": portfolio_supported,
        "verdict": " · ".join(verdict), "errors": len(errs),
    }
    (OUT / "RSI_HO11_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-11 ===")
    print("ref best", ref_best, "tier", len(tier), sorted(tier))
    print("chance_top_tier", round(chance_top_tier, 3),
          "median_pair_diff", round(median_pair_diff, 4),
          "frac_pairs_within_delta", round(frac_pairs_within_delta, 3),
          "degenerate", target_degenerate, "no_signal", no_signal)
    for k, v in racing.items():
        print(f"  racing {k:12s} p_top={v['p_top_tier']:.3f} CI={v['ci']} runs={v['runs_mean']} ops={v['board_ops_mean']:.0f}")
    for k, v in race_contrasts.items():
        print(f"  {k}: {v['mean']:+.4f} CI={v['ci']} holm={v['holm_p']:.4g} sup={v['supported']}")
    print("  --- portfolio ---")
    for k, v in portfolios.items():
        print(f"  {k:18s} mean={v['mean']:.4f} CI={v['ci']} ops={v['ops_mean']:.0f} cap/10k={v['cap_per_10k_ops']:.4f}")
    for k, v in pf.items():
        print(f"  {k}: {v['mean']:+.4f} CI={v['ci']} p={v['p_one']:.3g}")
    print("  flags", a1, a2, a3)
    print("  --- EFT ---")
    for k, v in eft_out.items():
        print(f"  {k:4s} cap argmax={v['capability_argmax']:.4f} eft={v['capability_eft']:.4f} "
              f"delta={v['capability_delta_eft_minus_argmax']:+.4f} CI={v['capability_delta_ci']} "
              f"ops ratio={v['ops_ratio']:.3f}")
    print("  EFT_SUPPORTED", eft_supported)
    print("VERDICT", res["verdict"])


if __name__ == "__main__":
    main()

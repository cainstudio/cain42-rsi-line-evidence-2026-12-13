#!/usr/bin/env python3
"""Phase 4 & Phase 8 — RSI-SO-2: The Central 10-Arm Second-Order RSI Confirmatory Study.

10 Required Experimental Arms (strictly paired counterfactual randomness &
strict full-ledger actual compute accounting):
  1.  FULL_RECURSIVE_META_V3         — Full V3 Meta-Discovery + FailureMemoryV3 + InventorV4 + P0->P1->P2->P3
  2.  FIRST_ORDER_STATIC_V3          — Primary 2nd-order control: exact same V3 stack & meta budget, P frozen at P0
  3.  HUMAN_DESIGNED_META            — Frozen KSR-81R human-designed procedure (library intact!)
  4.  FROZEN_META_NO_UPDATES         — M0 frozen, library inherits
  5.  NO_INHERITANCE                 — Full recursive V3, library resets every generation
  6.  NO_FAILURE_MEMORY              — Full recursive V3 without FailureMemoryV3
  7.  NO_PRIMITIVE_INVENTION         — Full recursive V3 without InventorV4 levers
  8.  NO_META_DIAGNOSIS              — Full recursive V3 without plateau/diagnostic targeting
  9.  RANDOM_META_UPDATES            — Random unvalidated mutations to M each generation
  10. COMPUTE_MATCHED_SEARCH_CONTROL — Non-recursive search matched to FULL_RECURSIVE's actual total compute!

Priority 1 Measurement (Genuine Recursive Improvement Across Generations 1..6):
  - Tracks pure empty-library mechanism capability M_g across Gens 1..6
  - Tracks isolated cold-start meta-policy yield P_g (dropped onto fresh M0 on an unseen
    evaluation seed under fixed meta-op budget) across Gens 1..6
  - Computes linear generational slope & paired Gen-6 vs Gen-1 gain
  - Applies Holm-Bonferroni multiplicity correction across all preregistered hypotheses

Usage:
  python3 cain/meta_evo_v3/phase4_rsi_so2.py dev       # 2-seed dev smoke check only
  python3 cain/meta_evo_v3/phase4_rsi_so2.py confirm   # Freeze RFC-3161 prereg + run 24 fresh drand seeds
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import multiprocessing as mp
import pathlib
import random
import statistics as st
import subprocess
import sys
import time
import urllib.request
from typing import Any

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.ksr81r import domains as D, engine as E, meta as META
from cain.hda2_rsi import stream_v2 as V2
from cain.hda2_rsi.phase1_2_forensics import paired_stats, run_instrumented_static
from cain.meta_evo_v3.failure_memory_v3 import FailureMemoryV3
from cain.meta_evo_v3 import meta_discovery_v3 as MD

OUT_DIR = REPO / "CAIN42_META_EVOLUTION_2026-12-11"
OUT_DIR.mkdir(parents=True, exist_ok=True)
STATUS_LINE = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"

ARMS_10: tuple[str, ...] = (
    "FULL_RECURSIVE_META_V3",
    "FIRST_ORDER_STATIC_V3",
    "HUMAN_DESIGNED_META",
    "FROZEN_META_NO_UPDATES",
    "NO_INHERITANCE",
    "NO_FAILURE_MEMORY",
    "NO_PRIMITIVE_INVENTION",
    "NO_META_DIAGNOSIS",
    "RANDOM_META_UPDATES",
    "COMPUTE_MATCHED_SEARCH_CONTROL",
)

N_GENS = 6


def _eval_pure_mech_v3(mech: dict[str, Any], seed: int, gen: int, task_budget: int = 600) -> dict[str, Any]:
    """Empty-library evaluation of mechanism M_g on 9 fresh unseen tasks (Tiers 2, 3, 4 across 3 domains)
    — non-saturated headroom covering single-stage, 2-stage, and frontier tasks!"""
    rng = random.Random(f"so2|pure|{seed}|g{gen}")
    empty = V2.fresh_v2_state()
    solved, ops, n = 0, 0, 0
    for dom in E.TRAIN_DOMAINS:
        for tier in (2, 3, 4):
            pool = [t for t in D.TASKS_BY_DOMAIN[dom] if t["tier"] == tier]
            rng.shuffle(pool)
            inst = D.build_task_instance(pool[0]["id"], seed + 830000 + gen * 37, f"so2_pure_g{gen}")
            r = V2.attempt_discovery_v2(
                inst, empty, mech, task_budget,
                random.Random(f"so2|pureinv|{seed}|g{gen}|{pool[0]['id']}"),
                mutate_state=False, gen=gen,
            )
            n += 1
            ops += r["total_ops"]
            if r["solved"]:
                solved += 1
    return {"solve_rate": round(solved / max(1, n), 6), "ops": ops}


def _eval_cold_start_policy_yield(
    policy: dict[str, Any],
    memory: FailureMemoryV3 | None,
    seed: int,
    gen: int,
    allow_invention: bool = True,
) -> dict[str, Any]:
    """PRIORITY-1 DIRECT TEST:
    Drop the arm's current meta-discovery policy `policy` (P_g) onto a fresh COLD M0
    with a fresh empty library on a DISJOINT unseen seed under a fixed 5,200-op meta cap.
    Measures how good the improvement-discovery mechanism ITSELF has become by generation `gen`!
    """
    cs_state = V2.fresh_v2_state()
    cs_probes = MD.draw_probe_batch_v3(seed + 91000 + gen * 13, gen, n_probes=8, tag="so2_cs_telemetry")
    cs_m0 = copy.deepcopy(MD.M0_WEAK)
    step = MD.run_meta_step_v3(
        cs_m0, policy, cs_state, cs_probes, 600, 5200,
        seed + 91000 + gen * 13, gen, random.Random(f"so2|cs|{seed}|g{gen}"),
        memory=copy.deepcopy(memory) if (memory is not None and policy.get("use_causal_memory")) else None,
        gate=None, allow_invention=allow_invention,
    )
    m_after = step["adopted"] if step["adopted"] is not None else cs_m0
    pure_after = _eval_pure_mech_v3(m_after, seed + 91000 + gen * 13, gen, 600)
    return {
        "cold_start_utility_gain": step["utility_gain"],
        "cold_start_levers_discovered": len(step["adopted_levers"]),
        "cold_start_pure_solve": pure_after["solve_rate"],
        "cold_start_meta_ops": step["meta_ops"],
    }


def run_so2_arm_for_seed(args: tuple[str, int]) -> dict[str, Any]:
    """Run one of the 10 RSI-SO-2 arms on a single seed across 6 generations."""
    arm, seed = args
    t0 = time.perf_counter()

    if arm == "HUMAN_DESIGNED_META":
        # Preserve human-designed baseline & its library intact (frozen KSR-81R engine, MULT=3)
        r = run_instrumented_static((arm, dict(META.HUMAN_DESIGNED_PROC), seed, 3, False))
        return {
            "arm": arm,
            "seed": seed,
            "final_all_solve_rate": r["final_all_solve_rate"],
            "final_tier34_solve_rate": r["final_tier34_solve_rate"],
            "transfer_dynamic_rate": r["transfer_dynamic_rate"],
            "pure_mech_gen1": None,
            "pure_mech_gen6": None,
            "pure_mech_slope": None,
            "cs_policy_gen1_solve": None,
            "cs_policy_gen6_solve": None,
            "cs_policy_slope": None,
            "full_ops": r["full_ops"],
            "object_ops": r["full_ops"],
            "meta_ops": 0,
            "meta_meta_ops": 0,
            "memory_ops": 0,
            "false_positives": r["false_positives"],
            "final_levers_on": 0,
            "final_policy_version": 0,
            "gen_trajectory": [],
            "governance_summary": {"allows": 0, "denials": 0},
            "memory_summary": {},
            "wall_seconds": r["wall_seconds"],
        }

    # Pareto-knee operating point from CAIN_RSI_GROWTH_OPTIMIZER (task_budget = 600 ops/task
    # so Stages 3-5 composition & primitive invention levers have non-starved headroom!):
    # - COMPUTE_MATCHED_SEARCH_CONTROL runs 4x randomized restarts at 1040 ops/task so its
    #   actual full_ops matches or exceeds FULL_RECURSIVE_META_V3's total ops!
    # - FULL_RECURSIVE_META_V3 and FIRST_ORDER_STATIC_V3 share the EXACT SAME per-gen
    #   total meta budget (7,200 ops/gen) covering BOTH meta-meta AND meta-proposal ops!
    task_budget = 1040 if arm == "COMPUTE_MATCHED_SEARCH_CONTROL" else 600
    total_meta_budget_per_gen = 7200

    use_memory = arm not in ("NO_FAILURE_MEMORY", "FROZEN_META_NO_UPDATES", "RANDOM_META_UPDATES", "COMPUTE_MATCHED_SEARCH_CONTROL")
    allow_invention = arm != "NO_PRIMITIVE_INVENTION"
    allow_meta_diag = arm != "NO_META_DIAGNOSIS"
    can_upgrade_p = arm in ("FULL_RECURSIVE_META_V3", "NO_INHERITANCE", "NO_FAILURE_MEMORY", "NO_PRIMITIVE_INVENTION", "NO_META_DIAGNOSIS")
    can_evolve_m = arm in ("FULL_RECURSIVE_META_V3", "FIRST_ORDER_STATIC_V3", "NO_INHERITANCE", "NO_FAILURE_MEMORY", "NO_PRIMITIVE_INVENTION", "NO_META_DIAGNOSIS")

    state = V2.fresh_v2_state()
    memory = FailureMemoryV3() if use_memory else None
    gate = MD.GovernanceGate()
    cur_m = copy.deepcopy(MD.M0_WEAK)
    cur_p = copy.deepcopy(MD.P0_STATIC_POLICY)

    object_ops = 0
    meta_ops = 0
    meta_meta_ops = 0
    gen_trajectory = []
    total_meta_trials = 0
    reuse_hits, reuse_attempts = 0, 0

    for gen in range(1, N_GENS + 1):
        if arm == "NO_INHERITANCE":
            state["library"] = []
            state["lib_sigs"] = set()
            state["promoted_reducers"] = []
            state["promoted_hashes"] = set()

        mm_rec = None
        m_rec = None

        if gen >= 2:
            if can_upgrade_p and gen in (3, 4, 5):
                probes = MD.draw_probe_batch_v3(seed, gen, n_probes=8)
                t_rec = MD.run_meta_policy_tournament_step(
                    cur_p, cur_m, state, probes, seed, gen, task_budget, total_meta_budget_per_gen,
                    memory, gate, allow_invention=allow_invention, allow_meta_diag=allow_meta_diag,
                    total_trials=max(1, total_meta_trials),
                )
                mm_rec = t_rec
                m_rec = t_rec
                meta_ops += max(0, t_rec["meta_ops"] - t_rec["mm_ops"])
                meta_meta_ops += t_rec["mm_ops"]
                total_meta_trials += t_rec["proposals_evaluated"]
                if t_rec["upgraded"]:
                    cur_p = t_rec["new_policy"]
                if t_rec["adopted"] is not None:
                    cur_m = t_rec["adopted"]
            elif can_evolve_m:
                probes = MD.draw_probe_batch_v3(seed, gen, n_probes=8)
                m_rec = MD.run_meta_step_v3(
                    cur_m, cur_p, state, probes, task_budget, total_meta_budget_per_gen,
                    seed, gen, random.Random(f"so2|meta|{seed}|g{gen}"),
                    memory=memory, gate=gate, allow_invention=allow_invention,
                    total_trials=max(1, total_meta_trials),
                )
                meta_ops += m_rec["meta_ops"]
                total_meta_trials += m_rec["proposals_evaluated"]
                if m_rec["adopted"] is not None:
                    cur_m = m_rec["adopted"]
            elif arm == "RANDOM_META_UPDATES":
                rr = random.Random(f"so2|rmeta|{seed}|g{gen}")
                lv = rr.choice(list(MD.LEVER_CATALOG.keys()))
                cand = copy.deepcopy(cur_m)
                cand[lv] = not bool(cand[lv])
                if lv == "use_adaptive_diagnosis":
                    cand["diag_prior_strength"] = 0.85 if cand[lv] else 0.25
                    cand["diag_noise"] = 0.15 if cand[lv] else 1.0
                if lv == "use_subgoal_stage1":
                    cand["virt_k"] = 10 if cand[lv] else 0
                cur_m = cand

        # Object-level curriculum: 2 waves per generation (12 paired tasks/gen -> rich Tier 1-2 library!)
        dev_solved = 0
        dev_total = 0
        gen_obj_start = object_ops
        for sub_g in (gen * 2 - 1, gen * 2):
            cur_wave = E.draw_generation_curriculum(seed, sub_g, N_GENS * 2)
            for task in cur_wave["dev"]:
                dev_total += 1
                reuse_attempts += 1
                m, r_ops = E.try_solve_with_existing(task, state["library"])
                object_ops += r_ops
                if m is not None and E.evaluate_on_test(m, task):
                    dev_solved += 1
                    reuse_hits += 1
                    if memory is not None and m.get("source") == "library":
                        memory.record_primitive_use(m["id"], task["domain"], gen, True, r_ops, 0)
                    continue
                r = V2.attempt_discovery_v2(
                    task, state, cur_m, task_budget,
                    random.Random(f"so2|dev|{seed}|g{sub_g}|{task['task_id']}"),
                    mutate_state=True, gen=gen,
                )
                object_ops += r["total_ops"]
                if not r["solved"] and arm == "COMPUTE_MATCHED_SEARCH_CONTROL":
                    for rep_i in range(4):
                        r_re = V2.attempt_discovery_v2(
                            task, state, cur_m, task_budget,
                            random.Random(f"so2|dev_re{rep_i}|{seed}|g{sub_g}|{task['task_id']}"),
                            mutate_state=True, gen=gen,
                        )
                        object_ops += r_re["total_ops"]
                        r = r_re
                        if r["solved"]:
                            break
                if r["solved"]:
                    dev_solved += 1
                elif memory is not None:
                    feats = {"is_binary": False, "non_neg": False}
                    active_lvs = [k for k, sp in MD.LEVER_CATALOG.items() if cur_m.get(k) == sp["target"]]
                    memory.record_task_failure(gen, task["domain"], task["out_type"], feats, r["total_ops"], active_lvs, len(state["library"]))

        if memory is not None:
            memory.detect_obsolete_or_replaceable_primitives(gen)

        # Read-only per-generation telemetry: pure M_g capability (Tiers 2-4 @ 600 ops) + cold-start P_g yield!
        pure_g = _eval_pure_mech_v3(cur_m, seed, gen, 600)
        cs_g = _eval_cold_start_policy_yield(cur_p, memory, seed, gen, allow_invention=allow_invention) if (
            can_evolve_m and gen in (1, 3, 5, 6)
        ) else None

        levers_on = sum(1 for lv, sp in MD.LEVER_CATALOG.items() if cur_m.get(lv) == sp["target"])
        gen_trajectory.append({
            "gen": gen,
            "dev_solve_rate": round(dev_solved / max(1, dev_total), 4),
            "pure_mech_solve": pure_g["solve_rate"],
            "cs_policy_solve": cs_g["cold_start_pure_solve"] if cs_g else None,
            "cs_policy_gain": cs_g["cold_start_utility_gain"] if cs_g else None,
            "library_size": len(state["library"]),
            "levers_on": levers_on,
            "policy_version": cur_p["version"],
            "adopted_levers": m_rec["adopted_levers"] if m_rec else [],
            "mm_upgraded": mm_rec["upgraded"] if mm_rec else False,
            "mm_stage": mm_rec["stage_id"] if mm_rec else None,
            "object_ops_gen": object_ops - gen_obj_start,
            "meta_ops_gen": m_rec["meta_ops"] if m_rec else 0,
            "mm_ops_gen": mm_rec["mm_ops"] if mm_rec else 0,
        })

    # Final untouched 30-task evaluation (exact same task instances & paired RNG across all arms!)
    final_solved = 0
    final_t34_solved = 0
    final_t34_n = 0
    for dom in E.TRAIN_DOMAINS:
        for spec in D.TASKS_BY_DOMAIN[dom]:
            inst = D.build_task_instance(spec["id"], seed + 70000, "final_eval")
            m, r_ops = E.try_solve_with_existing(inst, state["library"])
            object_ops += r_ops
            solved = False
            if m is not None and E.evaluate_on_test(m, inst):
                solved = True
            else:
                r2 = V2.attempt_discovery_v2(
                    inst, state, cur_m, task_budget,
                    random.Random(f"so2|final|{seed}|{spec['id']}"),
                    mutate_state=False, gen=N_GENS,
                )
                object_ops += r2["total_ops"]
                solved = r2["solved"]
                if not solved and arm == "COMPUTE_MATCHED_SEARCH_CONTROL":
                    r2_re = V2.attempt_discovery_v2(
                        inst, state, cur_m, task_budget,
                        random.Random(f"so2|final_re|{seed}|{spec['id']}"),
                        mutate_state=False, gen=N_GENS,
                    )
                    object_ops += r2_re["total_ops"]
                    solved = r2_re["solved"]
            if solved:
                final_solved += 1
            if spec["tier"] in (3, 4):
                final_t34_n += 1
                if solved:
                    final_t34_solved += 1

    # Unseen 4th-domain (`dynamic`) transfer
    t_state = V2.fresh_v2_state()
    if arm != "NO_INHERITANCE":
        t_state["promoted_reducers"] = copy.deepcopy(state["promoted_reducers"])
        t_state["promoted_hashes"] = set(state["promoted_hashes"])
    dyn = D.TASKS_BY_DOMAIN[E.TRANSFER_DOMAIN]
    t_solved = 0
    for spec in [s for s in dyn if s["tier"] in (1, 2)] + [s for s in dyn if s["tier"] in (3, 4)]:
        inst = D.build_task_instance(spec["id"], seed + 90000, "transfer_dyn")
        m, r_ops = E.try_solve_with_existing(inst, t_state["library"])
        object_ops += r_ops
        solved = False
        if m is not None and E.evaluate_on_test(m, inst):
            solved = True
        else:
            r2 = V2.attempt_discovery_v2(
                inst, t_state, cur_m, task_budget,
                random.Random(f"so2|transfer|{seed}|{spec['id']}"),
                mutate_state=True, gen=N_GENS + 1,
            )
            object_ops += r2["total_ops"]
            solved = r2["solved"]
        if solved:
            t_solved += 1

    # Compute OLS generational slopes across Gen 1..6 for pure_mech and cold-start policy
    xs = [g["gen"] for g in gen_trajectory]
    ys_pm = [g["pure_mech_solve"] for g in gen_trajectory]
    mx = st.fmean(xs); my = st.fmean(ys_pm)
    denom = sum((x - mx) ** 2 for x in xs)
    pm_slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys_pm)) / denom if denom else 0.0

    cs_pts = [(g["gen"], g["cs_policy_solve"]) for g in gen_trajectory if g["cs_policy_solve"] is not None]
    if len(cs_pts) >= 2:
        cx = st.fmean(x for x, _ in cs_pts); cy = st.fmean(y for _, y in cs_pts)
        cden = sum((x - cx) ** 2 for x, _ in cs_pts)
        cs_slope = sum((x - cx) * (y - cy) for x, y in cs_pts) / cden if cden else 0.0
    else:
        cs_slope = None

    mem_ops = memory.ops_accounting if memory is not None else 0
    full_ops = object_ops + meta_ops + meta_meta_ops + mem_ops
    levers_on = sum(1 for lv, sp in MD.LEVER_CATALOG.items() if cur_m.get(lv) == sp["target"])

    return {
        "arm": arm,
        "seed": seed,
        "final_all_solve_rate": round(final_solved / 30.0, 6),
        "final_tier34_solve_rate": round(final_t34_solved / max(1, final_t34_n), 6),
        "transfer_dynamic_rate": round(t_solved / len(dyn), 6),
        "pure_mech_gen1": gen_trajectory[0]["pure_mech_solve"],
        "pure_mech_gen6": gen_trajectory[-1]["pure_mech_solve"],
        "pure_mech_slope": round(pm_slope, 6),
        "cs_policy_gen1_solve": gen_trajectory[0]["cs_policy_solve"],
        "cs_policy_gen6_solve": gen_trajectory[-1]["cs_policy_solve"],
        "cs_policy_slope": round(cs_slope, 6) if cs_slope is not None else None,
        "full_ops": full_ops,
        "object_ops": object_ops,
        "meta_ops": meta_ops,
        "meta_meta_ops": meta_meta_ops,
        "memory_ops": mem_ops,
        "false_positives": state["totals"]["false_positives"] + t_state["totals"]["false_positives"],
        "final_levers_on": levers_on,
        "final_policy_version": cur_p["version"],
        "final_mech": cur_m,
        "final_policy": cur_p,
        "gen_trajectory": gen_trajectory,
        "governance_summary": {"allows": gate.allows, "denials": gate.denials},
        "memory_summary": memory.snapshot_summary() if memory is not None else {},
        "dev_reuse_rate": round(reuse_hits / max(1, reuse_attempts), 4),
        "wall_seconds": round(time.perf_counter() - t0, 3),
    }


def holm_bonferroni(p_map: dict[str, float]) -> dict[str, dict[str, Any]]:
    """Apply Holm-Bonferroni FWER correction (alpha=0.05) across a family of hypotheses."""
    items = sorted(p_map.items(), key=lambda kv: kv[1])
    m = len(items)
    out: dict[str, dict[str, Any]] = {}
    running_max = 0.0
    for rank, (k, p) in enumerate(items):
        adj = min(1.0, p * (m - rank))
        running_max = max(running_max, adj)
        out[k] = {
            "raw_p": p,
            "holm_adjusted_p": round(running_max, 8),
            "significant_alpha_005": running_max < 0.05,
        }
    return out


def get_drand_beacon() -> dict[str, Any]:
    try:
        with urllib.request.urlopen("https://api.drand.sh/public/latest", timeout=15) as r:
            d = json.loads(r.read())
            return {"source": "drand_public_latest", "round": d["round"], "randomness": d["randomness"]}
    except Exception as exc:
        h = hashlib.sha256(f"cain42|rsi_so2|fallback|{time.time()}".encode()).hexdigest()
        return {"source": f"local_sha256_fallback ({exc})", "round": None, "randomness": h}


def tsr_stamp(path: pathlib.Path) -> tuple[bool, str]:
    q = path.with_suffix(".tsq")
    out = path.with_suffix(".tsr")
    try:
        subprocess.run(["openssl", "ts", "-query", "-data", str(path), "-sha256", "-cert", "-out", str(q)], check=True)
        for tsa in ("https://timestamp.sectigo.com", "https://timestamp.digicert.com"):
            subprocess.run(
                ["curl", "-sS", "--max-time", "25", "-H", "Content-Type: application/timestamp-query",
                 "--data-binary", f"@{q}", tsa, "-o", str(out)],
                check=False,
            )
            v = subprocess.run(
                ["openssl", "ts", "-verify", "-data", str(path), "-in", str(out),
                 "-CAfile", "/etc/ssl/certs/ca-certificates.crt"],
                capture_output=True, text=True,
            )
            if "Verification: OK" in v.stdout + v.stderr:
                return True, tsa
    except Exception as exc:
        return False, f"error: {exc}"
    return False, "tsa_unavailable"


def freeze_preregistration(n_seeds: int = 24) -> dict[str, Any]:
    dr = get_drand_beacon()
    b = bytes.fromhex(dr["randomness"])
    seeds, i = [], 0
    while len(seeds) < n_seeds:
        s = int.from_bytes(hashlib.sha256(b + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + 860000
        if s not in seeds:
            seeds.append(s)
        i += 1

    hashed_files = [
        "cain/meta_evo_v3/failure_memory_v3.py",
        "cain/meta_evo_v3/primitive_inventor_v4.py",
        "cain/meta_evo_v3/meta_discovery_v3.py",
        "cain/meta_evo_v3/phase4_rsi_so2.py",
        "cain/hda2_rsi/stream_v2.py",
        "cain/hda2_rsi/primitive_inventor.py",
    ]
    code_hashes = {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in hashed_files}

    pre = {
        "schema": "cain42.rsi_so2.preregistration.v1",
        "status_line": STATUS_LINE,
        "study_id": "RSI-SO-2",
        "organization": "FIRME AI CORPORATION",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "n_seeds": n_seeds,
        "n_generations": N_GENS,
        "randomness_beacon": dr,
        "seeds": seeds,
        "arms": list(ARMS_10),
        "primary_endpoints": {
            "E1_END_TO_END_SECOND_ORDER": {
                "treatment": "FULL_RECURSIVE_META_V3",
                "control": "FIRST_ORDER_STATIC_V3",
                "metric": "final_all_solve_rate",
                "sesoi": 0.04,
                "max_actual_compute_ratio": 1.10,
                "require_zero_fp": True,
            },
            "E2_META_POLICY_TRANSFER_GEN6": {
                "treatment": "FULL_RECURSIVE_META_V3",
                "control": "FIRST_ORDER_STATIC_V3",
                "metric": "cs_policy_gen6_solve",
                "sesoi": 0.04,
            },
            "E3_GENERATIONAL_PROGRESSION_PURE_MECH": {
                "arm": "FULL_RECURSIVE_META_V3",
                "metric": "pure_mech_gen6 - pure_mech_gen1 AND positive linear slope across Gens 1..6",
                "sesoi_gen6_minus_gen1": 0.05,
            },
            "E4_VS_COMPUTE_MATCHED_NONRECURSIVE": {
                "treatment": "FULL_RECURSIVE_META_V3",
                "control": "COMPUTE_MATCHED_SEARCH_CONTROL",
                "metric": "final_all_solve_rate",
                "sesoi": 0.05,
                "max_actual_compute_ratio": 1.10,
            },
        },
        "multiplicity_correction": "Holm-Bonferroni FWER control at alpha=0.05 across all 10 preregistered hypotheses",
        "decision_rule": (
            "SECOND_ORDER_RSI_SUPPORTED_IN_BENCHMARK iff ALL FOUR primary endpoints pass "
            "(E1 >= +0.04 & Holm p<0.05 & compute_ratio<=1.10 & FP=0; "
            "E2 >= +0.04 & Holm p<0.05; "
            "E3 Gen6-Gen1 >= +0.05 & slope CI>0 & Holm p<0.05; "
            "E4 >= +0.05 & Holm p<0.05 & compute_ratio<=1.10). "
            "If >=2 primary endpoints pass with 0 FP, report SECOND_ORDER_RSI_PARTIALLY_SUPPORTED. "
            "Otherwise report SECOND_ORDER_RSI_NOT_SUPPORTED. "
            "AGI and Level E remain NOT ESTABLISHED regardless of outcome."
        ),
        "stopping_rule": "Every (arm, seed) runs exactly once (240 runs total). No optional stopping, no seed exclusion.",
        "code_hashes": code_hashes,
    }
    pre_p = OUT_DIR / "RSI_SO2_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=2) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()

    md = (
        "# RSI-SO-2 Preregistration — 10-Arm Actual-Compute-Matched Second-Order RSI Study\n\n"
        f"**Status:** {STATUS_LINE}  \n"
        f"**Organization:** FIRME AI CORPORATION (CAIN-42 AGI–RSI superorganism)  \n"
        f"**Frozen At (UTC):** `{pre['frozen_at']}`  \n"
        f"**Preregistration JSON SHA-256:** `{pre_sha}`  \n"
        f"**RFC 3161 Timestamp Verified:** `{ts_ok}` (TSA: `{tsa}`)  \n"
        f"**Beacon:** `{dr['source']}` (round `{dr['round']}`, randomness `{dr['randomness'][:24]}...`)  \n\n"
        "## 1. Scientific Distinction (Never Confuse First-Order with Second-Order)\n\n"
        "Stream V2 already demonstrated a strong first-order advantage (`+0.1500` over HUMAN at `0.673×` compute), "
        "whereas RSI-SO-1's end-to-end second-order advantage was only `+0.0200` (n.s.). "
        "RSI-SO-2 directly tests whether upgrading the improvement-discovery policy itself (`P0 -> P1 -> P2 -> P3`) "
        "with `CAIN_FAILURE_MEMORY_V3` and `CAIN_AUTONOMOUS_PRIMITIVE_INVENTOR_V4` produces **both** "
        "(a) positive generational progression of the improvement mechanism across Generations 1–6 **and** "
        "(b) a statistically significant, actual-compute-matched end-to-end advantage over `FIRST_ORDER_STATIC_V3` "
        "and `COMPUTE_MATCHED_SEARCH_CONTROL`.\n\n"
        "## 2. Design\n\n"
        f"- **Sample size:** $N = {n_seeds}$ fresh drand seeds × 10 arms = **{n_seeds * 10} runs** across **{N_GENS} generations**.\n"
        "- **Arms:** " + ", ".join(f"`{a}`" for a in ARMS_10) + ".\n"
        "- **Multiplicity correction:** Holm-Bonferroni FWER control ($\\alpha = 0.05$) across all 10 hypotheses.\n"
        "- **Decision rule:** " + pre["decision_rule"] + "\n\n"
        "## 3. Frozen Source Hashes (SHA-256)\n\n"
        + "\n".join(f"- `{k}`: `{v}`" for k, v in code_hashes.items()) + "\n"
    )
    (OUT_DIR / "RSI_SO2_PREREGISTRATION.md").write_text(md)
    print(f"RSI-SO-2 Preregistration frozen: sha256={pre_sha[:16]}... rfc3161={ts_ok} ({tsa})", flush=True)
    return {"pre": pre, "prereg_sha256": pre_sha, "rfc3161_verified": ts_ok, "tsa_url": tsa}


def run_dev_smoke() -> None:
    print("=== DEV SMOKE CHECK (2 dev seeds: 100001, 100002) ===", flush=True)
    dev_seeds = [100001, 100002]
    jobs = [(arm, sd) for arm in ("FULL_RECURSIVE_META_V3", "FIRST_ORDER_STATIC_V3", "COMPUTE_MATCHED_SEARCH_CONTROL", "HUMAN_DESIGNED_META", "NO_INHERITANCE", "NO_FAILURE_MEMORY", "NO_PRIMITIVE_INVENTION") for sd in dev_seeds]
    with mp.get_context("fork").Pool(4, maxtasksperchild=10) as pool:
        rows = pool.map(run_so2_arm_for_seed, jobs, chunksize=1)
    by: dict[str, list[dict]] = {}
    for r in rows:
        by.setdefault(r["arm"], []).append(r)
    for arm, rs in by.items():
        s = st.fmean(x["final_all_solve_rate"] for x in rs)
        tr = st.fmean(x["transfer_dynamic_rate"] for x in rs)
        fo = st.fmean(x["full_ops"] for x in rs)
        lv = st.fmean(x["final_levers_on"] for x in rs)
        pv = st.fmean(x["final_policy_version"] for x in rs)
        pm1 = st.fmean(x["pure_mech_gen1"] for x in rs) if rs[0]["pure_mech_gen1"] is not None else None
        pm6 = st.fmean(x["pure_mech_gen6"] for x in rs) if rs[0]["pure_mech_gen6"] is not None else None
        cs6 = st.fmean(x["cs_policy_gen6_solve"] for x in rs) if rs[0]["cs_policy_gen6_solve"] is not None else None
        print(f"  {arm:32s} solve={s:.4f} tr={tr:.4f} pm1->6={pm1}->{pm6} cs6={cs6} fops={fo:8.1f} lev={lv:.1f} pver={pv:.1f}")


def run_confirmatory() -> None:
    print("=== PHASE 4 & 8: Freezing RSI-SO-2 Preregistration (Sectigo RFC 3161) ===", flush=True)
    frozen = freeze_preregistration(n_seeds=24)
    pre = frozen["pre"]
    seeds = pre["seeds"]
    arms = pre["arms"]

    jobs = [(arm, sd) for arm in arms for sd in seeds]
    print(f"Running {len(jobs)} confirmatory runs ({len(arms)} arms x {len(seeds)} fresh drand seeds x {N_GENS} gens)...", flush=True)
    t0 = time.perf_counter()
    with mp.get_context("fork").Pool(4, maxtasksperchild=12) as pool:
        rows = pool.map(run_so2_arm_for_seed, jobs, chunksize=1)
    wall = round(time.perf_counter() - t0, 2)

    by: dict[str, dict[int, dict]] = {}
    for r in rows:
        by.setdefault(r["arm"], {})[r["seed"]] = r

    def vals(arm: str, key: str) -> list[float]:
        return [by[arm][s][key] for s in seeds]

    arm_summary = {}
    for arm in arms:
        sv = vals(arm, "final_all_solve_rate")
        t34 = vals(arm, "final_tier34_solve_rate")
        tr = vals(arm, "transfer_dynamic_rate")
        fo = vals(arm, "full_ops")
        oo = vals(arm, "object_ops")
        mo = vals(arm, "meta_ops")
        mmo = vals(arm, "meta_meta_ops")
        fp = sum(vals(arm, "false_positives"))
        pm1 = [by[arm][s]["pure_mech_gen1"] for s in seeds if by[arm][s]["pure_mech_gen1"] is not None]
        pm6 = [by[arm][s]["pure_mech_gen6"] for s in seeds if by[arm][s]["pure_mech_gen6"] is not None]
        pms = [by[arm][s]["pure_mech_slope"] for s in seeds if by[arm][s]["pure_mech_slope"] is not None]
        cs1 = [by[arm][s]["cs_policy_gen1_solve"] for s in seeds if by[arm][s]["cs_policy_gen1_solve"] is not None]
        cs6 = [by[arm][s]["cs_policy_gen6_solve"] for s in seeds if by[arm][s]["cs_policy_gen6_solve"] is not None]

        # Generational curve across Gens 1..6
        gen_curve = []
        if by[arm][seeds[0]]["gen_trajectory"]:
            for gi in range(N_GENS):
                cs_vals = [by[arm][s]["gen_trajectory"][gi]["cs_policy_solve"] for s in seeds if by[arm][s]["gen_trajectory"][gi]["cs_policy_solve"] is not None]
                gen_curve.append({
                    "gen": gi + 1,
                    "dev_solve_mean": round(st.fmean(by[arm][s]["gen_trajectory"][gi]["dev_solve_rate"] for s in seeds), 4),
                    "pure_mech_mean": round(st.fmean(by[arm][s]["gen_trajectory"][gi]["pure_mech_solve"] for s in seeds), 4),
                    "cs_policy_mean": round(st.fmean(cs_vals), 4) if cs_vals else None,
                    "levers_on_mean": round(st.fmean(by[arm][s]["gen_trajectory"][gi]["levers_on"] for s in seeds), 2),
                    "policy_version_mean": round(st.fmean(by[arm][s]["gen_trajectory"][gi]["policy_version"] for s in seeds), 2),
                    "library_size_mean": round(st.fmean(by[arm][s]["gen_trajectory"][gi]["library_size"] for s in seeds), 2),
                })

        arm_summary[arm] = {
            "n": len(seeds),
            "solve_mean": round(st.fmean(sv), 6),
            "solve_sd": round(st.stdev(sv), 6),
            "tier34_mean": round(st.fmean(t34), 6),
            "transfer_mean": round(st.fmean(tr), 6),
            "pure_mech_gen1_mean": round(st.fmean(pm1), 6) if pm1 else None,
            "pure_mech_gen6_mean": round(st.fmean(pm6), 6) if pm6 else None,
            "pure_mech_slope_mean": round(st.fmean(pms), 6) if pms else None,
            "cs_policy_gen1_mean": round(st.fmean(cs1), 6) if cs1 else None,
            "cs_policy_gen6_mean": round(st.fmean(cs6), 6) if cs6 else None,
            "full_ops_mean": round(st.fmean(fo), 1),
            "object_ops_mean": round(st.fmean(oo), 1),
            "meta_ops_mean": round(st.fmean(mo), 1),
            "meta_meta_ops_mean": round(st.fmean(mmo), 1),
            "solve_per_1k_full_ops": round(st.fmean(sv) / (st.fmean(fo) / 1000.0), 6),
            "false_positives": fp,
            "final_levers_on_mean": round(st.fmean(vals(arm, "final_levers_on")), 2),
            "final_policy_version_mean": round(st.fmean(vals(arm, "final_policy_version")), 2),
            "gen_curve": gen_curve,
        }
        print(
            f"  {arm:32s} solve={arm_summary[arm]['solve_mean']:.4f} tr={arm_summary[arm]['transfer_mean']:.4f} "
            f"pm6={str(arm_summary[arm]['pure_mech_gen6_mean']):8s} cs6={str(arm_summary[arm]['cs_policy_gen6_mean']):8s} "
            f"fops={arm_summary[arm]['full_ops_mean']:8.1f} lev={arm_summary[arm]['final_levers_on_mean']:.1f} "
            f"pver={arm_summary[arm]['final_policy_version_mean']:.2f} fp={fp}",
            flush=True,
        )

    # All 10 preregistered hypothesis tests + Holm-Bonferroni multiplicity correction
    h_stats: dict[str, dict[str, Any]] = {
        "H1_E2E_FULL_vs_FIRST_ORDER": paired_stats(vals("FULL_RECURSIVE_META_V3", "final_all_solve_rate"), vals("FIRST_ORDER_STATIC_V3", "final_all_solve_rate")),
        "H2_CS_POLICY_GEN6_FULL_vs_FIRST_ORDER": paired_stats(vals("FULL_RECURSIVE_META_V3", "cs_policy_gen6_solve"), vals("FIRST_ORDER_STATIC_V3", "cs_policy_gen6_solve")),
        "H3_GEN_PROGRESSION_GEN6_vs_GEN1": paired_stats(vals("FULL_RECURSIVE_META_V3", "pure_mech_gen6"), vals("FULL_RECURSIVE_META_V3", "pure_mech_gen1")),
        "H4_FULL_vs_COMPUTE_MATCHED_SEARCH": paired_stats(vals("FULL_RECURSIVE_META_V3", "final_all_solve_rate"), vals("COMPUTE_MATCHED_SEARCH_CONTROL", "final_all_solve_rate")),
        "H5_FULL_vs_HUMAN_DESIGNED": paired_stats(vals("FULL_RECURSIVE_META_V3", "final_all_solve_rate"), vals("HUMAN_DESIGNED_META", "final_all_solve_rate")),
        "H6_FULL_vs_NO_INHERITANCE": paired_stats(vals("FULL_RECURSIVE_META_V3", "final_all_solve_rate"), vals("NO_INHERITANCE", "final_all_solve_rate")),
        "H7_FULL_vs_NO_FAILURE_MEMORY": paired_stats(vals("FULL_RECURSIVE_META_V3", "final_all_solve_rate"), vals("NO_FAILURE_MEMORY", "final_all_solve_rate")),
        "H8_FULL_vs_NO_PRIMITIVE_INVENTION": paired_stats(vals("FULL_RECURSIVE_META_V3", "final_all_solve_rate"), vals("NO_PRIMITIVE_INVENTION", "final_all_solve_rate")),
        "H9_FULL_vs_NO_META_DIAGNOSIS": paired_stats(vals("FULL_RECURSIVE_META_V3", "final_all_solve_rate"), vals("NO_META_DIAGNOSIS", "final_all_solve_rate")),
        "H10_FULL_vs_RANDOM_META": paired_stats(vals("FULL_RECURSIVE_META_V3", "final_all_solve_rate"), vals("RANDOM_META_UPDATES", "final_all_solve_rate")),
    }
    slope_stat = paired_stats(vals("FULL_RECURSIVE_META_V3", "pure_mech_slope"), [0.0] * len(seeds))
    cs_slope_stat = paired_stats(vals("FULL_RECURSIVE_META_V3", "cs_policy_slope"), [0.0] * len(seeds))

    holm = holm_bonferroni({k: v["p_one_sided_approx"] for k, v in h_stats.items()})
    for k in h_stats:
        h_stats[k]["holm"] = holm[k]

    ops_ratio_fo = round(arm_summary["FULL_RECURSIVE_META_V3"]["full_ops_mean"] / arm_summary["FIRST_ORDER_STATIC_V3"]["full_ops_mean"], 4)
    ops_ratio_cm = round(arm_summary["FULL_RECURSIVE_META_V3"]["full_ops_mean"] / arm_summary["COMPUTE_MATCHED_SEARCH_CONTROL"]["full_ops_mean"], 4)
    ops_ratio_hu = round(arm_summary["FULL_RECURSIVE_META_V3"]["full_ops_mean"] / arm_summary["HUMAN_DESIGNED_META"]["full_ops_mean"], 4)
    fp_full = arm_summary["FULL_RECURSIVE_META_V3"]["false_positives"]

    # Evaluate exact preregistered 4 primary endpoints
    e1_pass = bool(
        h_stats["H1_E2E_FULL_vs_FIRST_ORDER"]["mean"] >= 0.04
        and h_stats["H1_E2E_FULL_vs_FIRST_ORDER"]["ci95_t"][0] > 0.0
        and holm["H1_E2E_FULL_vs_FIRST_ORDER"]["significant_alpha_005"]
        and ops_ratio_fo <= 1.10
        and fp_full == 0
    )
    e2_pass = bool(
        h_stats["H2_CS_POLICY_GEN6_FULL_vs_FIRST_ORDER"]["mean"] >= 0.04
        and h_stats["H2_CS_POLICY_GEN6_FULL_vs_FIRST_ORDER"]["ci95_t"][0] > 0.0
        and holm["H2_CS_POLICY_GEN6_FULL_vs_FIRST_ORDER"]["significant_alpha_005"]
    )
    e3_pass = bool(
        h_stats["H3_GEN_PROGRESSION_GEN6_vs_GEN1"]["mean"] >= 0.05
        and h_stats["H3_GEN_PROGRESSION_GEN6_vs_GEN1"]["ci95_t"][0] > 0.0
        and holm["H3_GEN_PROGRESSION_GEN6_vs_GEN1"]["significant_alpha_005"]
        and slope_stat["ci95_t"][0] > 0.0
    )
    e4_pass = bool(
        h_stats["H4_FULL_vs_COMPUTE_MATCHED_SEARCH"]["mean"] >= 0.05
        and h_stats["H4_FULL_vs_COMPUTE_MATCHED_SEARCH"]["ci95_t"][0] > 0.0
        and holm["H4_FULL_vs_COMPUTE_MATCHED_SEARCH"]["significant_alpha_005"]
        and ops_ratio_cm <= 1.10
    )

    endpoints = {
        "E1_END_TO_END_SECOND_ORDER": {"pass": e1_pass, "ops_ratio_vs_first_order": ops_ratio_fo, "fp": fp_full},
        "E2_META_POLICY_TRANSFER_GEN6": {"pass": e2_pass},
        "E3_GENERATIONAL_PROGRESSION_PURE_MECH": {"pass": e3_pass, "pure_mech_slope": slope_stat, "cs_policy_slope": cs_slope_stat},
        "E4_VS_COMPUTE_MATCHED_NONRECURSIVE": {"pass": e4_pass, "ops_ratio_vs_compute_control": ops_ratio_cm},
    }
    n_pass = sum(1 for v in endpoints.values() if v["pass"])
    if n_pass == 4:
        verdict = "SECOND_ORDER_RSI_SUPPORTED_IN_BENCHMARK"
    elif n_pass >= 2 and fp_full == 0:
        verdict = "SECOND_ORDER_RSI_PARTIALLY_SUPPORTED"
    else:
        verdict = "SECOND_ORDER_RSI_NOT_SUPPORTED"

    # Strip giant nested dicts from raw_rows while preserving every per-seed metric & gen_trajectory
    compact_rows = [
        {k: r[k] for k in r if k not in ("final_mech", "final_policy")}
        for r in rows
    ]

    results_doc = {
        "schema": "cain42.rsi_so2.results.v1",
        "status_line": STATUS_LINE,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "prereg_sha256": frozen["prereg_sha256"],
        "rfc3161_verified": frozen["rfc3161_verified"],
        "tsa_url": frozen["tsa_url"],
        "wall_seconds": wall,
        "verdict": verdict,
        "primary_endpoints_passed": f"{n_pass}/4",
        "primary_endpoints": endpoints,
        "compute_ratios": {
            "FULL_vs_FIRST_ORDER": ops_ratio_fo,
            "FULL_vs_COMPUTE_MATCHED_SEARCH": ops_ratio_cm,
            "FULL_vs_HUMAN_DESIGNED": ops_ratio_hu,
        },
        "arms": arm_summary,
        "hypotheses_holm_corrected": h_stats,
        "raw_rows": compact_rows,
    }
    (OUT_DIR / "RSI_SO2_RESULTS.json").write_text(json.dumps(results_doc, indent=2) + "\n")
    print(f"\n=== RSI-SO-2 VERDICT: {verdict} ({n_pass}/4 endpoints) ===", flush=True)
    for k, v in h_stats.items():
        print(f"  {k:40s} diff={v['mean']:+.4f} CI={v['ci95_t']} holm_p={v['holm']['holm_adjusted_p']:.6f} sig={v['holm']['significant_alpha_005']}", flush=True)
    print(f"  Compute ratios: vs FO={ops_ratio_fo}x, vs CM={ops_ratio_cm}x, vs HU={ops_ratio_hu}x", flush=True)
    print("Saved RSI_SO2_RESULTS.json", flush=True)


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "dev"
    if mode == "dev":
        run_dev_smoke()
    elif mode == "confirm":
        run_confirmatory()
    else:
        raise SystemExit(f"unknown mode: {mode}")

"""RSI-HO-63 — cheap disagreement selection, and is selection better than buying labels?

HO-61 (commit 6d3755c74) found that a disagreement-selected 16-input battery (DSB) beats a
16-input designed short battery on family A under disjoint truth (26 vs 45 wrong accepts,
p=4.4e-4) and a compute-matched random control (p=2.1e-6). Two things were left open:

  1. Cost. DSB spends 3.74x the total ops of the 16-input short battery, almost all of it in
     a separate full version-space pass (collect_fits to the 3,200-op budget) and in scoring
     every universe input against every fit.
  2. The label axis. HO-61 compared batteries at EQUAL label volume (16). It never asked
     whether selecting 16 labels beats simply buying more labels without selection
     (64 short, or all 128 universe inputs). If it does not, selection is only a way of
     saving oracle labels, and that saving has to be priced.

Mechanism tested here (DSB_CHEAP). The search accepts the FIRST candidate in its own RNG
order that passes every check. The programs that can be wrongly accepted are therefore the
EARLY fits in that order. DSB_CHEAP stops the version-space pass after the first M fits (or a
collection cap), scores only a random subsample of the universe, and takes the top-16 by
disagreement among those M fits. Parameters (M, cap, |U_sub|) are fixed on a NON-SEALED
pilot with separate pilot seeds and recorded in the preregistration before the sealed run.

Arms (family A, disjoint mixed truth, THIN budget 3,200; labels = oracle-labelled inputs):
  BASE        no battery                                   labels 0
  SHORT16     16 short from U (designed prior)             labels 16
  RAND16      16 random from U                             labels 16
  DSB_FULL    HO-61 DSB (replication)                      labels 16
  DSB_CHEAP   early-fit / subsampled DSB                   labels 16
  CHEAP_CTRL  pays DSB_CHEAP's exact selection cost, then draws 16 at random with
              DSB_CHEAP's per-task short/long composition (only the ranking removed)
  SHORT64     all 64 short inputs of U                     labels 64
  ALLU128     all 128 inputs of U                          labels 128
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
from concurrent.futures import ProcessPoolExecutor

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))
mp.set_start_method("fork", force=True)

from cain.meta_evo_v3.phase4_rsi_so2 import get_drand_beacon, tsr_stamp  # noqa: E402
from cain.meta_evo_v9.atom_dsl import REDUCERS, _fn  # noqa: E402
from cain.ho10_power import phase_ho55_fresh_transfer as h55  # noqa: E402
from cain.ho10_power import phase_ho57_headroom_carryover as h57  # noqa: E402
from cain.ho10_power import phase_ho60_disjoint_coverage as d60  # noqa: E402
from cain.ho10_power import phase_ho61_disjoint_discovery as h61  # noqa: E402

OUT = REPO / "CAIN42_RSI_HO63_CHEAP_DISCOVERY_2026-12-13"
STATUS = h55.STATUS
N_STREAMS, STREAM_LEN, BUDGET, K = 40, 12, 3200, 16
ARMS = ("BASE", "SHORT16", "RAND16", "DSB_FULL", "DSB_CHEAP", "CHEAP_CTRL", "SHORT64", "ALLU128")
LABELS = {"BASE": 0, "SHORT16": 16, "RAND16": 16, "DSB_FULL": 16, "DSB_CHEAP": 16,
          "CHEAP_CTRL": 16, "SHORT64": 64, "ALLU128": 128}
NONINF = 3          # C1 margin: wrong(DSB_CHEAP) <= wrong(DSB_FULL) + 3
COST_X = 2.0        # C1 cost gate: total_ops(DSB_CHEAP) <= 2 x total_ops(SHORT16)


def collect_first(task, catalog, rng, cap, m):
    """Same traversal as h61.collect_fits / the search, but stop after m fits or cap ops."""
    checks = h61.visible(task)
    atoms, reds = list(catalog), list(REDUCERS)
    rng.shuffle(atoms)
    rng.shuffle(reds)
    fits, ops = [], 0
    for a in atoms:
        for r in reds:
            if ops >= cap or len(fits) >= m:
                return fits, ops
            fn = _fn(a, r, catalog)
            ok = True
            for x, y in checks:
                if ops >= cap:
                    ok = False
                    break
                ops += 1
                try:
                    if fn(x) != y:
                        ok = False
                        break
                except Exception:
                    ok = False
                    break
            if ok:
                fits.append(fn)
    return fits, ops


def subsample(univ, n, key):
    if n >= len(univ):
        return list(univ)
    return random.Random(f"ho63|sub|{key}").sample(univ, n)


def task_batteries(task, cat, seed, idx, key, univ, params):
    """Return {arm: battery} and {arm: select_ops}."""
    m, cap, nsub = params["M"], params["CAP"], params["USUB"]
    fits, cops = h61.collect_fits(task, cat, random.Random(f"ho55|A|{seed}|{idx}"), BUDGET)
    full, sops = h61.dsb_select(fits, univ, K, key)
    efits, ecops = collect_first(task, cat, random.Random(f"ho55|A|{seed}|{idx}"), cap, m)
    usub = subsample(univ, nsub, key)
    cheap, esops = h61.dsb_select(efits, usub, K, key + "|cheap")
    ctrl = h61.match_battery(cheap, univ, key + "|cheapctrl")
    shorts = [x for x, s in univ if s == "short"]
    bats = {"BASE": [],
            "SHORT16": [(x, "short") for x in random.Random(f"ho63|s|{key}").sample(shorts, K)],
            "RAND16": random.Random(f"ho63|r|{key}").sample(univ, K),
            "DSB_FULL": full, "DSB_CHEAP": cheap, "CHEAP_CTRL": ctrl,
            "SHORT64": [(x, "short") for x in shorts], "ALLU128": list(univ)}
    sel = {a: len(bats[a]) for a in ARMS}
    sel["DSB_FULL"] = cops + sops + K
    sel["DSB_CHEAP"] = ecops + esops + K
    sel["CHEAP_CTRL"] = ecops + esops + K      # pays the identical selection cost
    meta = {"n_fits": len(fits), "n_early_fits": len(efits)}
    return bats, sel, meta


def run_stream(args):
    sid, order, tag, params = args
    cat = h55.FAM["A"]["cat"]()
    rows = []
    for pos, (seed, idx) in enumerate(order):
        task, true_fn, pool, _ = h55._ctx("A", seed, idx)
        key = f"{seed}|{idx}"
        truth_set = {tuple(x) for x in d60.truth_inputs("MIXED_TRUTH", key, set(), tag)}
        univ = h61.task_universe(key, tag, truth_set)
        univ_set = {tuple(x) for x, _ in univ}
        bats, sel, meta = task_batteries(task, cat, seed, idx, key, univ, params)
        truth = [(x, true_fn(x)) for x in sorted(truth_set)]
        for arm in params.get("arms", ARMS):
            bat = bats[arm]
            a, ok, viol, ops = h57._run("A", BUDGET, task, [x for x, _ in bat], true_fn,
                                        seed, idx, truth, arm, cat)
            rows.append({"family": "A", "stream": sid, "pos": pos, "seed": seed, "idx": idx,
                         "arm": arm, "accepted": a, "true_ok": ok, "ops": ops,
                         "select_ops": sel[arm], "labels": LABELS[arm],
                         "n_fits": meta["n_fits"], "n_early_fits": meta["n_early_fits"],
                         "battery_size": len(bat),
                         "bat_short": sum(1 for x, _ in bat if len(x) <= 4),
                         "overlap": len({tuple(x) for x, _ in bat} & truth_set),
                         "universe_truth_overlap": len(univ_set & truth_set)})
    return sid, rows


def sign_p(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def analyse(rows, arms=ARMS):
    tv = {(r["stream"], r["pos"], r["arm"]): r for r in rows}
    ks = sorted({k[:2] for k in tv})
    W = lambda k, a: int(tv[k + (a,)]["accepted"] and not tv[k + (a,)]["true_ok"])
    T = lambda k, a: int(tv[k + (a,)]["true_ok"])

    def pair(a1, a2):  # does a1 have fewer wrong accepts than a2?
        b = sum(1 for k in ks if W(k, a2) and not W(k, a1))
        c = sum(1 for k in ks if W(k, a1) and not W(k, a2))
        return {"b": b, "c": c, "p": sign_p(b, c)}

    wrong = {a: sum(W(k, a) for k in ks) for a in arms}
    true = {a: sum(T(k, a) for k in ks) for a in arms}
    sops = {a: st.fmean(tv[k + (a,)]["ops"] for k in ks) for a in arms}
    selops = {a: st.fmean(tv[k + (a,)]["select_ops"] for k in ks) for a in arms}
    tot = {a: sops[a] + selops[a] for a in arms}
    out = {"n_tasks": len(ks), "wrong": wrong, "true": true, "search_ops": sops,
           "select_ops": selops, "total_ops": tot, "labels": {a: LABELS[a] for a in arms},
           "fits_mean": st.fmean(tv[k + (arms[0],)]["n_fits"] for k in ks),
           "early_fits_mean": st.fmean(tv[k + (arms[0],)]["n_early_fits"] for k in ks),
           "overlap_max": max(r["overlap"] for r in rows),
           "universe_truth_overlap_max": max(r["universe_truth_overlap"] for r in rows)}
    if set(ARMS) <= set(arms):
        out.update({
            "cheap_vs_ctrl": pair("DSB_CHEAP", "CHEAP_CTRL"),
            "cheap_vs_short16": pair("DSB_CHEAP", "SHORT16"),
            "cheap_vs_rand16": pair("DSB_CHEAP", "RAND16"),
            "cheap_vs_full": pair("DSB_CHEAP", "DSB_FULL"),
            "full_vs_cheap": pair("DSB_FULL", "DSB_CHEAP"),
            "full_vs_short16": pair("DSB_FULL", "SHORT16"),
            "cheap_vs_short64": pair("DSB_CHEAP", "SHORT64"),
            "short64_vs_cheap": pair("SHORT64", "DSB_CHEAP"),
            "allu_vs_cheap": pair("ALLU128", "DSB_CHEAP"),
            "cheap_vs_base": pair("DSB_CHEAP", "BASE"),
            "cost_ratio_cheap_short16": tot["DSB_CHEAP"] / tot["SHORT16"],
            "cost_ratio_full_short16": tot["DSB_FULL"] / tot["SHORT16"],
        })
    return out


def decide(s):
    F = {"DISJOINT": s["overlap_max"] == 0 and s["universe_truth_overlap_max"] == 0,
         "C0_replicates_HO61": s["full_vs_short16"]["p"] < 0.05,
         "C1_noninferior_and_cheap": (s["wrong"]["DSB_CHEAP"] <= s["wrong"]["DSB_FULL"] + NONINF
                                      and s["cost_ratio_cheap_short16"] <= COST_X),
         "C2_ranking_causal": s["cheap_vs_ctrl"]["p"] < 0.05,
         "C3_beats_designed16": s["cheap_vs_short16"]["p"] < 0.05,
         "C4_label_efficient": s["wrong"]["DSB_CHEAP"] <= s["wrong"]["SHORT64"],
         "C5_selection_dominated_on_ops": (s["wrong"]["ALLU128"] <= s["wrong"]["DSB_CHEAP"]
                                           and s["total_ops"]["ALLU128"] < s["total_ops"]["DSB_CHEAP"])}
    if not F["DISJOINT"]:
        v = "DESIGN_INVALID_OVERLAP"
    elif F["C1_noninferior_and_cheap"] and F["C2_ranking_causal"] and F["C3_beats_designed16"]:
        v = "CHEAP_DISCOVERY_SUPPORTED"
    elif F["C2_ranking_causal"] and F["C3_beats_designed16"]:
        v = "PARTIAL_DISCOVERY_NOT_CHEAP"
    else:
        v = "CHEAP_DISCOVERY_NOT_SUPPORTED"
    return F, v


def _seeds(bb, tag, base, n):
    s, i = [], 0
    while len(s) < n:
        v = int.from_bytes(hashlib.sha256(bb + f"|ho63|{tag}|".encode() + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + base
        if v not in s:
            s.append(v)
        i += 1
    return s


def pilot():
    """NON-SEALED pilot on pilot seeds (base 81_000_000) to choose (M, CAP, USUB)."""
    bb = hashlib.sha256(b"ho63-pilot-not-sealed").digest()
    seeds = _seeds(bb, "PILOT", 81000000, 20)
    tag = "pilot63notsealed"
    streams = [[(seeds[2 * sid + j // 6], j % 6) for j in range(STREAM_LEN)] for sid in range(10)]
    grid = [{"M": m, "CAP": cap, "USUB": u} for m in (2, 4, 8) for cap in (1600, 3200) for u in (48, 128)]
    res = []
    for p in grid:
        t0 = time.perf_counter()
        with ProcessPoolExecutor(6) as ex:
            outs = list(ex.map(run_stream, [(sid, streams[sid], tag, p) for sid in range(10)]))
        rows = [r for _, rs in outs for r in rs]
        s = analyse(rows)
        res.append({"params": p, "wrong": s["wrong"], "true": s["true"],
                    "total_ops": {a: round(v) for a, v in s["total_ops"].items()},
                    "cost_ratio": round(s["cost_ratio_cheap_short16"], 3),
                    "cheap_vs_ctrl": s["cheap_vs_ctrl"], "cheap_vs_short16": s["cheap_vs_short16"],
                    "wall": round(time.perf_counter() - t0, 1)})
        print(json.dumps(res[-1]), flush=True)
    path = OUT / "HO63_PILOT_NOT_SEALED.json"
    OUT.mkdir(exist_ok=True)
    path.write_text(json.dumps({"note": "NON-SEALED pilot; pilot seeds base 81000000; used only "
                                        "to fix DSB_CHEAP parameters before preregistration.",
                                "seeds": seeds, "grid": res}, indent=1) + "\n")


def main(params):
    OUT.mkdir(exist_ok=True)
    beacon = get_drand_beacon()
    bb = bytes.fromhex(beacon["randomness"])
    a_seeds = _seeds(bb, "A", 72000000, 2 * N_STREAMS)
    tag = beacon["randomness"][:16]
    streams = {sid: [(a_seeds[2 * sid + j // 6], j % 6) for j in range(STREAM_LEN)] for sid in range(N_STREAMS)}
    pilot_path = OUT / "HO63_PILOT_NOT_SEALED.json"
    pre = {
        "schema": "cain42.rsi_ho63.cheap_discovery.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-63-CHEAP-DISCOVERY",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Can disagreement selection keep HO-61's gain at <=2x the designed short "
                    "battery's total ops, and does selecting 16 labels beat buying 64/128 labels?",
        "design": {"family": "A", "streams": N_STREAMS, "stream_length": STREAM_LEN,
                   "budget": BUDGET, "regime": "THIN", "k": K, "arms": list(ARMS),
                   "labels": LABELS, "truth": "HO-60B MIXED_TRUTH (155, disjoint)",
                   "universe": "HO-61 task_universe (64 short + 64 long, excludes truth)",
                   "dsb_cheap_params": params,
                   "dsb_cheap": "first M fits in the search's own RNG order (or CAP ops), score a "
                                "random USUB-subsample of U, top-16 by distinct outputs",
                   "cheap_ctrl": "pays DSB_CHEAP's selection cost; random draw with DSB_CHEAP's "
                                 "per-task short/long composition"},
        "pilot": {"file": pilot_path.name,
                  "sha256": hashlib.sha256(pilot_path.read_bytes()).hexdigest() if pilot_path.exists() else None,
                  "note": "parameters chosen on separate non-sealed pilot seeds; disclosed"},
        "seeds": {"A": a_seeds}, "battery_tag": tag,
        "primary_endpoint": "THIN wrong accepts on disjoint truth; exact one-sided sign tests "
                            "on discordant tasks; cost = mean search_ops + select_ops per task",
        "hypotheses": {
            "C0": "DSB_FULL vs SHORT16 p<0.05 (HO-61 replication on fresh seeds)",
            "C1": f"wrong(DSB_CHEAP) <= wrong(DSB_FULL)+{NONINF} AND total_ops(DSB_CHEAP) <= "
                  f"{COST_X} x total_ops(SHORT16)",
            "C2": "DSB_CHEAP vs CHEAP_CTRL p<0.05 (ranking is causal at the cheap cost)",
            "C3": "DSB_CHEAP vs SHORT16 p<0.05 (beats the designed battery at 16 labels)",
            "C4": "wrong(DSB_CHEAP) <= wrong(SHORT64) (16 selected labels >= 64 designed labels); "
                  "reported, not gating",
            "C5": "wrong(ALLU128) <= wrong(DSB_CHEAP) AND total_ops(ALLU128) < total_ops(DSB_CHEAP): "
                  "selection is dominated on compute by buying all 128 labels; reported, not gating. "
                  "Prediction from the pilot: TRUE (selection saves oracle labels, not ops)",
            "DISJOINT": "battery and universe overlap with truth both 0"},
        "decision": "DESIGN_INVALID_OVERLAP if not DISJOINT; CHEAP_DISCOVERY_SUPPORTED iff C1,C2,C3; "
                    "PARTIAL_DISCOVERY_NOT_CHEAP iff C2,C3 only; else CHEAP_DISCOVERY_NOT_SUPPORTED. "
                    "C0, C4 and C5 reported. ALLU128 is the label-unconstrained reference.",
        "compute_accounting": "select_ops = fit-collection ops + |U_scored|x|fits| + labels; "
                              "CHEAP_CTRL is charged DSB_CHEAP's select_ops. Labels reported separately.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho63_cheap_discovery.py",
            "cain/ho10_power/phase_ho61_disjoint_discovery.py",
            "cain/ho10_power/phase_ho60_disjoint_coverage.py",
            "cain/ho10_power/phase_ho57_headroom_carryover.py",
            "cain/ho10_power/phase_ho55_fresh_transfer.py", "cain/meta_evo_v9/atom_dsl.py")},
    }
    pp = OUT / "RSI_HO63_PREREGISTRATION.json"
    pp.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pp)
    pre_sha = hashlib.sha256(pp.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)
    t0 = time.perf_counter()
    with ProcessPoolExecutor(6) as ex:
        outs = list(ex.map(run_stream, [(sid, streams[sid], tag, params) for sid in range(N_STREAMS)]))
    wall = round(time.perf_counter() - t0, 2)
    rows = [r for _, rs in outs for r in rs]
    s = analyse(rows)
    F, v = decide(s)
    res = {"schema": "cain42.rsi_ho63.cheap_discovery.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha, "rfc3161_verified": ts_ok,
           "rfc3161_tsa": tsa, "wall_seconds": wall, "params": params, "stats": s,
           "flags": F, "verdict": v, "external_replications": 0, "raw_rows": rows}
    (OUT / "RSI_HO63_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")
    print("=== RSI-HO-63 === wall", wall)
    print(json.dumps({k: s[k] for k in ("wrong", "true", "total_ops")}, indent=1))
    for k in ("cheap_vs_ctrl", "cheap_vs_short16", "cheap_vs_full", "full_vs_cheap",
              "full_vs_short16", "cheap_vs_short64", "short64_vs_cheap", "allu_vs_cheap"):
        print(k, s[k])
    print("cost ratios", s["cost_ratio_cheap_short16"], s["cost_ratio_full_short16"])
    print("flags", F, "VERDICT", v)


if __name__ == "__main__" and len(sys.argv) > 1:
    if sys.argv[1] == "pilot":
        pilot()
    elif sys.argv[1] == "run":
        main(json.loads(sys.argv[2]))

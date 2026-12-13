"""RSI-HO-65 — independent implementation of sequential version-space band discovery.

Withdrawn HO-64 note: a concurrent session owns HO-64 (sequential labels on the reachable
version space, phase_ho64_sequential_labels.py). This study is an independent implementation
on fresh seeds, using the FULL check-consistent version space (V0), not the 3,200-op prefix.
It tests the hypothesis ceiling; the concurrent study tests deployability. No result of the
concurrent study was consulted before this preregistration.

RSI-HO-64 — can sequential version-space pruning DISCOVER the band that one-shot
disagreement selection spends its probes missing?

HO-62 (BAND_EFFECT_ONLY) measured the failure exactly: on a short-insufficient family the
one-shot disagreement selector spends 15.8/16 probes on short inputs, where every near-miss
agrees by construction, and rejects 1.85 % of N — the same as random. A mid battery rejects
88.5 %, but the mid band was *given*. HO-63 then showed selection is a label-saving
mechanism: 16 selected labels beat 16 designed, but 64 designed labels beat 16 selected.

The missing capability is region discovery: decide *where* the error population lives without
being told. This study tests a different mechanism, not a different ranking:

  SEQ: maintain the version space V of programs consistent with every label seen so far
  (initial V = all catalog programs agreeing with the true function on the 8 visible checks).
  At each step choose the unqueried universe input whose output partition of V has maximum
  entropy, query its true label, prune V, repeat. No length hint anywhere.

Why this can discover the band: the first probes are informative on shorts, because V still
contains many programs that differ there. Those get pruned. The near-miss set N agrees on
every short input, so shorts become uninformative once the short-differing programs are gone,
and the entropy-maximising probe must move to mid. One-shot top-k cannot do this because it
commits all k probes before seeing any label.

Construction: exactly HO-62's (family-C catalog, precomputed behaviour table, 8 long checks,
truth T, universe U, near-miss set N scored but never used to select). Fresh beacon seeds.

Preregistered (480 headroom tasks, k = 16 labels):
  GATE  >= 480 tasks and mean |N| >= 12
  S1  SEQ > RAND        (p<0.05)   selection beats random labelling
  S2  SEQ > DSB_ONESHOT (p<0.05)   sequential beats the HO-62 failure mode
  S3  mean(SEQ) >= mean(MID) - 0.05  discovers the band without a hint
  S4  SEQ > RANDSEQ     (p<0.05)   the choice matters, not the pruning bookkeeping
  S5  mechanism (non-gating): mean mid fraction of SEQ queries >= 0.5
Decision: BAND_DISCOVERY_SUPPORTED iff GATE,S1,S2,S3,S4; PARTIAL iff S1 and S2; else
NOT_SUPPORTED.
Secondary: label-budget curve at k = 8/16/32 for SEQ vs MID vs RAND (prefixes of the same
32-label run).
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

import numpy as np  # noqa: E402

from cain.meta_evo_v3.phase4_rsi_so2 import get_drand_beacon, tsr_stamp  # noqa: E402
from cain.ho10_power import phase_ho62_nearmiss_battery as h62  # noqa: E402

OUT = REPO / "CAIN42_RSI_HO65_INDEPENDENT_SEQ_2026-12-13"
STATUS = h62.STATUS
K = 16
K_MAX = 32
SCORE_CAP = 256
N_TASKS = 480
GATE_MEAN_N = 12
ARMS = ("SHORT", "MID", "LONG", "RAND", "DSB", "SEQ", "RANDSEQ", "ORACLE")
CURVE_K = (8, 16, 32)


def task_objects(key):
    """Exactly HO-62's construction for a given key."""
    rng = random.Random(f"ho62b|task|{key}")
    f = rng.randrange(len(h62._PROGS))
    chk = rng.sample(range(len(h62.LONG_BANK)), h62.N_CHECK)
    rest_long = [i for i in range(len(h62.LONG_BANK)) if i not in chk]
    rng.shuffle(rest_long)
    T_long = rest_long[:h62.N_T["long"]]
    U_long = rest_long[h62.N_T["long"]:h62.N_T["long"] + h62.N_U["long"]]
    T_mid_i = rng.sample(range(len(h62.MID_BANK)), h62.N_T["mid"] + h62.N_U["mid"])
    T_mid, U_mid = T_mid_i[:h62.N_T["mid"]], T_mid_i[h62.N_T["mid"]:]
    T_short_i = rng.sample(range(len(h62.SHORT_BANK)), h62.N_T["short"] + h62.N_U["short"])
    T_short, U_short = T_short_i[:h62.N_T["short"]], T_short_i[h62.N_T["short"]:]
    T = [("mid", i) for i in T_mid] + [("short", i) for i in T_short] + [("long", i) for i in T_long]
    U = [("mid", i) for i in U_mid] + [("short", i) for i in U_short] + [("long", i) for i in U_long]
    fl = h62._PROGS[f]["long"]
    near = [pid for pid in h62._BY_SFP[h62._PROGS[f]["sfp"]]
            if pid != f
            and all(h62._PROGS[pid]["long"][j] == fl[j] for j in chk)
            and h62.wrong_on_T(pid, T, f)]
    return f, chk, T, U, near


def version_space(chk, f):
    fl = h62._PROGS[f]["long"]
    return [pid for pid, p in enumerate(h62._PROGS)
            if all(p["long"][j] == fl[j] for j in chk)]


def _entropy(counts):
    n = counts.sum()
    if n <= 1:
        return 0.0
    p = counts / n
    return float(-(p * np.log2(p)).sum())


def seq_battery(V, U, f, k, seed, informative=True):
    """Sequential max-entropy labelling + exact pruning. Returns (battery, ops, band_trace)."""
    rng = random.Random(f"ho65|seq|{seed}")
    frow = V.index(f)
    M = np.array([[h62._PROGS[pid][s][i] for (s, i) in U] for pid in V], dtype=np.int64)
    rows = list(range(len(V)))
    order = list(range(len(V)))
    rng.shuffle(order)
    probe_rows = np.array(sorted(order[:min(SCORE_CAP, len(order))]), dtype=np.int64)
    unq = list(range(len(U)))
    chosen, ops, trace = [], 0, []
    for _step in range(k):
        if not unq:
            break
        if informative and len(rows) > 1:
            best_c, best_h = None, -1.0
            for c in unq:
                cnt = np.unique(M[probe_rows, c], return_counts=True)[1]
                ops += len(probe_rows)
                h = _entropy(cnt)
                if h > best_h + 1e-12:
                    best_h, best_c = h, c
            c = best_c
        else:
            c = rng.choice(unq)
            ops += len(probe_rows)
        chosen.append(c)
        unq.remove(c)
        y = M[frow, c]
        rows = [r for r in rows if M[r, c] == y]
        probe_rows = probe_rows[np.isin(probe_rows, rows)]
        if probe_rows.size == 0 and rows:
            probe_rows = np.array(sorted(rows[:SCORE_CAP]), dtype=np.int64)
        trace.append({"band": U[c][0], "remaining": len(rows), "entropy": best_h if informative else None})
        if len(rows) <= 1:
            break
    while len(chosen) < k and unq:
        c = rng.choice(unq)
        chosen.append(c)
        unq.remove(c)
        trace.append({"band": U[c][0], "remaining": None, "entropy": None})
    return [U[c] for c in chosen], ops, trace


def run_task(args):
    task_id, key = args
    f, chk, T, U, near = task_objects(key)
    rng = random.Random(f"ho65|bats|{key}")
    V = version_space(chk, f)
    vops = len(h62._PROGS) * len(chk)
    rows = []

    def emit(arm, bat, selops):
        rej = [h62.rejects(pid, bat, f) for pid in near]
        rate = (sum(rej) / len(rej)) if rej else float("nan")
        for kk in CURVE_K:
            prefix = bat[:kk]
            rej_k = [h62.rejects(pid, prefix, f) for pid in near]
            rows.append({
                "task_id": task_id, "arm": arm, "k": kk,
                "rejection_rate": (sum(rej_k) / len(rej_k)) if rej_k else float("nan"),
                "n_rejected": sum(rej_k), "near_n": len(near),
                "battery_size": len(prefix),
                "bat_short": sum(1 for s, _ in prefix if s == "short"),
                "bat_mid": sum(1 for s, _ in prefix if s == "mid"),
                "bat_long": sum(1 for s, _ in prefix if s == "long"),
                "select_ops": selops, "v0_size": len(V), "n_fits": len(chk)})

    # fixed bands / random (draw 32, prefixes give the curve)
    for arm, sel in (("SHORT", "short"), ("MID", "mid"), ("LONG", "long"), ("RAND", None)):
        if sel is None:
            bat = [U[i] for i in rng.sample(range(len(U)), K_MAX)]
        else:
            idx = [i for i, u in enumerate(U) if u[0] == sel]
            bat = [U[i] for i in rng.sample(idx, K_MAX)]
        emit(arm, bat, K_MAX)

    # HO-62 one-shot DSB
    fits, cops = h62.budgeted_fits(f, chk, key)
    R = rng.sample(range(len(U)), min(48, len(U)))
    U48 = [U[i] for i in R]
    scored, rops = h62.rank_universe(fits, U48, f, key)
    dsb = [u for _c, _r, u in scored[:K_MAX]]
    emit("DSB", dsb, cops + rops + K_MAX)

    # sequential and its compute-matched random-order control
    seq, sops, trace = seq_battery(V, U, f, K_MAX, key, informative=True)
    emit("SEQ", seq, vops + sops + K_MAX)
    rseq, _rops, _ = seq_battery(V, U, f, K_MAX, key, informative=False)
    emit("RANDSEQ", rseq, vops + sops + K_MAX)  # charged the same as SEQ

    if near:
        orc, oops = h62.oracle_battery(near, U, f)
    else:
        orc, oops = [], 0
    emit("ORACLE", orc, vops + oops + K_MAX)

    # mechanism diagnostic at the primary k
    prim = [r for r in rows if r["arm"] == "SEQ" and r["k"] == K][0]
    prim["seq_mid_frac"] = prim["bat_mid"] / max(1, prim["battery_size"])
    prim["seq_trace"] = trace
    return rows


def sign_p(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def analyse(rows):
    by = {}
    for r in rows:
        by.setdefault((r["task_id"], r["k"]), {})[r["arm"]] = r
    head = {t: v for (t, kk), v in by.items() if kk == K and v["DSB"]["near_n"] >= h62.HEADROOM_MIN_N}
    tasks = sorted(head)

    def pair(a1, a2):
        b = c = 0
        for t in tasks:
            r1, r2 = head[t][a1]["rejection_rate"], head[t][a2]["rejection_rate"]
            if r1 > r2:
                b += 1
            elif r1 < r2:
                c += 1
        return {"b": b, "c": c, "p": sign_p(b, c)}

    mean = {a: st.fmean(head[t][a]["rejection_rate"] for t in tasks) for a in ARMS}
    comp = {a: {s: st.fmean(head[t][a][f"bat_{s}"] for t in tasks) for s in ("short", "mid", "long")}
            for a in ARMS}
    ops = {a: st.fmean(head[t][a]["select_ops"] for t in tasks) for a in ARMS}
    curve = {}
    for kk in CURVE_K:
        sel = {t: v for (t, k2), v in by.items() if k2 == kk and t in set(tasks)}
        curve[kk] = {a: st.fmean(sel[t][a]["rejection_rate"] for t in sel)
                     for a in ("SHORT", "MID", "RAND", "DSB", "SEQ", "RANDSEQ")}
    stats = {"n_tasks": len(tasks), "mean_near_n": st.fmean(head[t]["DSB"]["near_n"] for t in tasks),
             "mean_rejection": mean, "composition": comp, "mean_select_ops": ops,
             "pairs": {"SEQ_vs_RAND": pair("SEQ", "RAND"),
                       "SEQ_vs_DSB": pair("SEQ", "DSB"),
                       "SEQ_vs_MID": pair("SEQ", "MID"),
                       "SEQ_vs_RANDSEQ": pair("SEQ", "RANDSEQ"),
                       "MID_vs_RAND": pair("MID", "RAND")},
             "curve": curve,
             "seq_mid_frac": st.fmean(head[t]["SEQ"].get("seq_mid_frac", 0.0) for t in tasks)}
    F = {"GATE": len(tasks) >= N_TASKS and stats["mean_near_n"] >= GATE_MEAN_N,
         "S1": stats["pairs"]["SEQ_vs_RAND"]["p"] < 0.05,
         "S2": stats["pairs"]["SEQ_vs_DSB"]["p"] < 0.05,
         "S3": mean["SEQ"] >= mean["MID"] - 0.05,
         "S4": stats["pairs"]["SEQ_vs_RANDSEQ"]["p"] < 0.05,
         "S5": stats["seq_mid_frac"] >= 0.50}
    if not F["GATE"]:
        v = "HEADROOM_FAILED"
    elif all(F[x] for x in ("S1", "S2", "S3", "S4")):
        v = "BAND_DISCOVERY_SUPPORTED"
    elif F["S1"] and F["S2"]:
        v = "PARTIAL"
    else:
        v = "NOT_SUPPORTED"
    return stats, F, v


def main():
    global _PROGS
    OUT.mkdir(exist_ok=True)
    beacon = get_drand_beacon()
    bb = bytes.fromhex(beacon["randomness"])
    t0 = time.perf_counter()
    h62._PROGS, h62._KEYS, h62._ATOMS, h62._BY_SFP = h62.precompute()
    pre_s = round(time.perf_counter() - t0, 1)
    print("precompute", len(h62._PROGS), f"{pre_s}s", flush=True)

    seed_base = int.from_bytes(hashlib.sha256(bb + b"|ho65|base|").digest()[:4], "big") % 90000 + 72000000
    tasks, scanned = h62.make_tasks(seed_base, N_TASKS)
    print("tasks", len(tasks), "scanned", scanned, "yield", round(len(tasks) / scanned, 3), flush=True)

    pre = {
        "schema": "cain42.rsi_ho65.independent_seq.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-65-INDEPENDENT-SEQ",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Can sequential version-space pruning discover the informative band without a "
                    "length hint, where one-shot disagreement selection spends its probes on shorts?",
        "motivation": "HO-62: length-blind DSB rejects 1.85% of N (same as random) because 15.8/16 "
                      "probes are short; a mid battery gets 88.5% but the band was given. HO-63: "
                      "selection is a label-saving mechanism; one-shot top-k commits before labels.",
        "design": {"family": "HO-62 constructed family-C task family (reused construction)",
                   "tasks": N_TASKS, "k": K, "k_max": K_MAX, "arms": list(ARMS),
                   "score_cap": SCORE_CAP,
                   "SEQ": "max-entropy label query over the check-consistent version space, then exact pruning",
                   "RANDSEQ": "same version space, cost and pruning, random query order",
                   "universe": "40 mid + 40 short + 40 long, disjoint from truth and checks",
                   "near_miss": "same short fingerprint, agrees on all 8 checks, wrong on T"},
        "primary_endpoint": "rejection rate of the near-miss set N at k=16; exact paired sign tests",
        "hypotheses": {
            "GATE": f">= {N_TASKS} tasks and mean |N| >= {GATE_MEAN_N}",
            "S1": "SEQ > RAND p<0.05",
            "S2": "SEQ > DSB_ONESHOT p<0.05",
            "S3": "mean(SEQ) >= mean(MID) - 0.05",
            "S4": "SEQ > RANDSEQ p<0.05",
            "S5": "mechanism: mean mid fraction of SEQ queries >= 0.5 (non-gating)"},
        "decision": "BAND_DISCOVERY_SUPPORTED iff GATE,S1,S2,S3,S4; PARTIAL iff S1,S2; else NOT_SUPPORTED.",
        "secondary": "label-budget curve at k=8/16/32 for SEQ vs MID vs RAND (prefixes)",
        "prediction": "SEQ discovers mid by elimination: S1-S4 pass, mean rejection ~0.85-0.92, "
                      "mid fraction > 0.5; DSB stays near random. The curve should show SEQ closing "
                      "the gap to MID as labels increase.",
        "compute_accounting": "labels = k for every arm; V0 build = |catalog|*|checks|; SEQ scoring "
                              "charged |U|*min(|V|,256) per step; RANDSEQ charged identically.",
        "randomness_beacon": beacon, "seed_base": seed_base,
        "tasks": [t for _i, t in tasks], "scanned": scanned,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho65_independent_seq.py",
            "cain/ho10_power/phase_ho62_nearmiss_battery.py",
            "cain/ho10_power/family_c.py", "cain/meta_evo_v9/atom_dsl.py")},
    }
    pp = OUT / "RSI_HO65_PREREGISTRATION.json"
    pp.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pp)
    pre_sha = hashlib.sha256(pp.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    jobs = [(i, key) for i, key in tasks]
    with ProcessPoolExecutor(7) as ex:
        outs = list(ex.map(run_task, jobs))
    wall = round(time.perf_counter() - t0, 2)
    rows = [r for rs in outs for r in rs]
    stats, flags, verdict = analyse(rows)
    res = {"schema": "cain42.rsi_ho65.independent_seq.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "precompute_seconds": pre_s, "stats": stats, "flags": flags, "verdict": verdict,
           "external_replications": 0, "raw_rows": rows}
    (OUT / "RSI_HO65_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")
    print("\n=== RSI-HO-65 === wall", wall)
    print("mean rejection", {a: round(v, 4) for a, v in stats["mean_rejection"].items()})
    print("pairs", stats["pairs"])
    print("curve", {kk: {a: round(v, 3) for a, v in d.items()} for kk, d in stats["curve"].items()})
    print("seq mid frac", round(stats["seq_mid_frac"], 3), "mean |N|", round(stats["mean_near_n"], 1))
    print("flags", flags, "VERDICT", verdict)


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "run":
    main()

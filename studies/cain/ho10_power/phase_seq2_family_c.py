"""RSI-SEQ-2 — sequential version-space pruning on the short-insufficient family C.

WHY
---
HO-62 constructed family C, where near-miss programs agree with the target on all 155
short inputs and all 8 visible long checks, so no short battery can reject them. There,
length-blind one-shot disagreement selection (DSB) failed: `BAND_EFFECT_ONLY` — only a
battery given the mid-length band (DSB_MID) helped. SEQ-1 showed why sequential pruning is
inert on family A: the early version space is mostly functionally identical, so there is
nothing to query. Family C is the opposite regime: near-miss sets are dense (mean |N| ~ 178)
and behaviourally diverse. This study asks the question HO-62 could not:

  Does SEQUENTIAL pruning (label one input, prune, repeat) recover a length-blind adaptive
  battery on family C, where one-shot length-blind selection failed?

MECHANISM (SEQ)
  V = the budget-limited set of programs that agree with the 8 visible long checks (the same
      fits the search could accept), capped at 48 for cost.
  Repeat until K labels or |V| <= 1: among 48 universe inputs (all strata), pick the one
  maximising distinct outputs over V, ask the oracle for the target's label, prune
  V = {p in V : p(x) = label}. Fill any remaining labels at random from U.
Selection cost is charged (|V| evaluations per scored input + 1 per oracle label).

ARMS (family C, HO-62 construction; 480 tasks)
  SHORT, MID, LONG, RAND, DSB, DSBM (HO-62 reference arms)
  SEQ16      sequential pruning, 16 labels
  SEQ8       sequential pruning, 8 labels
  SEQ_CTRL   charged SEQ16's exact selection cost, 16 random inputs, no pruning

ENDPOINTS
  primary   wrong_accept_replay (the fit the search would accept: first fit not rejected)
  secondary rejection_rate on the near-miss set N

HYPOTHESES (preregistered)
  GATE  >= 480 tasks and mean |N| >= 40
  Q1    SEQ16 wrong_accept_replay < DSB (p<0.05)
  Q2    mean rejection(SEQ16) >= mean rejection(MID) - 0.05   (matches the band hint)
  Q3    SEQ16 vs SEQ_CTRL on wrong_accept_replay: p<0.05      (pruning, not compute)
  Q4    SEQ8 wrong_accept_replay < DSB (p<0.05)               (label efficiency)
  Q5    reported only: select_ops(SEQ16) / select_ops(DSB)

Decision: SEQUENTIAL_FAMILY_C_SUPPORTED iff GATE,Q1,Q2,Q3; LABEL_EFFICIENT additionally
iff Q4. Prediction: Q1, Q3 pass strongly; Q2 passes; Q4 likely passes.

PILOT DISCLOSURE (non-sealed, seed base 1, 40 tasks, before freezing)
  MID rej 0.937 / 7 wrong; RAND 0.832 / 9; DSB 0.000 / 21; SEQ 0.878 / 5;
  SEQ mean select ops 9,252 vs DSB ~3,400; mean |fits| 161, |N| 160.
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
from cain.ho10_power import phase_ho62_nearmiss_battery as h  # noqa: E402

OUT = REPO / "CAIN42_RSI_SEQ2_FAMILY_C_2026-12-13"
STATUS = h.STATUS
K = h.K
N_TASKS = 480
U_SUB = 48
ARMS = ("SHORT", "MID", "LONG", "RAND", "DSB", "DSBM", "SEQ8", "SEQ16", "SEQ_CTRL")


def seq_battery(fits, U, f, k, key):
    rng = random.Random(f"seq2|sub|{key}|{k}")
    cand = list(U)
    rng.shuffle(cand)
    cand = cand[:U_SUB]
    V = fits if len(fits) <= h.FIT_CAP else rng.sample(fits, h.FIT_CAP)
    if f in fits and f not in V:
        V = V[:-1] + [f]
    chosen, used, ops, steps = [], set(), 0, 0
    while len(chosen) < k and len(V) > 1:
        best, bx = -1, None
        for u in cand:
            if u in used:
                continue
            s_, i = u
            outs = {h._PROGS[pid][s_][i] for pid in V}
            ops += len(V)
            if len(outs) > best:
                best, bx = len(outs), u
            if best >= len(V):
                break
        if bx is None or best <= 1:
            break
        chosen.append(bx)
        used.add(bx)
        lab = h._PROGS[f][bx[0]][bx[1]]
        V = [pid for pid in V if h._PROGS[pid][bx[0]][bx[1]] == lab]
        steps += 1
    need = k - len(chosen)
    if need:
        pool = [u for u in U if u not in used]
        rng.shuffle(pool)
        chosen += pool[:need]
    return chosen, ops, len(V), steps


def build_task(key):
    rng = random.Random(f"ho62b|task|{key}")
    f = rng.randrange(len(h._PROGS))
    chk = rng.sample(range(len(h.LONG_BANK)), h.N_CHECK)
    rest = [i for i in range(len(h.LONG_BANK)) if i not in chk]
    rng.shuffle(rest)
    T_long = rest[:h.N_T["long"]]
    U_long = rest[h.N_T["long"]:h.N_T["long"] + h.N_U["long"]]
    mi = rng.sample(range(len(h.MID_BANK)), h.N_T["mid"] + h.N_U["mid"])
    T_mid, U_mid = mi[:h.N_T["mid"]], mi[h.N_T["mid"]:]
    si = rng.sample(range(len(h.SHORT_BANK)), h.N_T["short"] + h.N_U["short"])
    T_short, U_short = si[:h.N_T["short"]], si[h.N_T["short"]:]
    T = ([("mid", i) for i in T_mid] + [("short", i) for i in T_short]
         + [("long", i) for i in T_long])
    U = ([("mid", i) for i in U_mid] + [("short", i) for i in U_short]
         + [("long", i) for i in U_long])
    fl = h._PROGS[f]["long"]
    same = h._BY_SFP[h._PROGS[f]["sfp"]]
    near = [pid for pid in same if pid != f
            and not any(h._PROGS[pid]["long"][j] != fl[j] for j in chk)
            and h.wrong_on_T(pid, T, f)]
    fits, cops = h.budgeted_fits(f, chk, key)
    return rng, f, chk, T, U, near, fits, cops


def run_task(args):
    task_id, key = args
    rng, f, chk, T, U, near, fits, cops = build_task(key)
    scored, rops = h.rank_universe(fits, U, f, key)
    dsb = [u for _c, _r, u in scored[:K]]
    seq16, s16ops, v16, st16 = seq_battery(fits, U, f, K, key)
    seq8, s8ops, v8, st8 = seq_battery(fits, U, f, 8, key)
    rngc = random.Random(f"seq2|ctrl|{key}")
    u = list(U)
    rngc.shuffle(u)
    ctrl = u[:K]
    bats = {
        "SHORT": rng.sample([x for x in U if x[0] == "short"], K),
        "MID": rng.sample([x for x in U if x[0] == "mid"], K),
        "LONG": rng.sample([x for x in U if x[0] == "long"], K),
        "RAND": rng.sample(U, K),
        "DSB": dsb,
        "DSBM": h.match_composition(dsb, U, key),
        "SEQ8": seq8, "SEQ16": seq16, "SEQ_CTRL": ctrl,
    }
    sel = {a: K for a in ARMS}
    sel["DSB"] = cops + rops + K
    sel["DSBM"] = cops + rops + K
    sel["SEQ8"] = cops + s8ops + K
    sel["SEQ16"] = cops + s16ops + K
    sel["SEQ_CTRL"] = cops + s16ops + K
    rows = []
    for arm in ARMS:
        bat = bats[arm]
        rej = [h.rejects(pid, bat, f) for pid in near]
        rate = (sum(rej) / len(rej)) if rej else float("nan")
        acc, wrong = None, 0
        for pid in fits:
            if not h.rejects(pid, bat, f):
                acc = pid
                wrong = 1 if h.wrong_on_T(pid, T, f) else 0
                break
        rows.append({
            "task_id": task_id, "arm": arm, "f": f, "n_fits": len(fits),
            "near_n": len(near), "n_rejected": sum(rej), "rejection_rate": rate,
            "battery_size": len(bat),
            "bat_short": sum(1 for s, _i in bat if s == "short"),
            "bat_mid": sum(1 for s, _i in bat if s == "mid"),
            "bat_long": sum(1 for s, _i in bat if s == "long"),
            "select_ops": sel[arm], "wrong_accept_replay": wrong,
            "truth_size": len(T), "checks_size": len(chk),
            "V_final": v16 if arm == "SEQ16" else (v8 if arm == "SEQ8" else None),
            "steps": st16 if arm == "SEQ16" else (st8 if arm == "SEQ8" else None)})
    return rows


def sign_p(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def pair_wrong(tv, ks, a1, a2):
    b = sum(1 for k in ks if tv[(k, a2)]["wrong_accept_replay"] and not tv[(k, a1)]["wrong_accept_replay"])
    c = sum(1 for k in ks if tv[(k, a1)]["wrong_accept_replay"] and not tv[(k, a2)]["wrong_accept_replay"])
    return {"b": b, "c": c, "p_one_sided": sign_p(b, c)}


def analyse(rows):
    tv = {(r["task_id"], r["arm"]): r for r in rows}
    ks = sorted({r["task_id"] for r in rows})
    wrong = {a: sum(tv[(k, a)]["wrong_accept_replay"] for k in ks) for a in ARMS}
    rej = {a: st.fmean(tv[(k, a)]["rejection_rate"] for k in ks) for a in ARMS}
    ops = {a: st.fmean(tv[(k, a)]["select_ops"] for k in ks) for a in ARMS}
    near = st.fmean(tv[(k, "MID")]["near_n"] for k in ks)
    out = {"n_tasks": len(ks), "mean_near": near,
           "wrong": wrong, "rejection": {a: round(v, 6) for a, v in rej.items()},
           "select_ops": {a: round(v, 1) for a, v in ops.items()},
           "Q1": pair_wrong(tv, ks, "SEQ16", "DSB"),
           "Q3": pair_wrong(tv, ks, "SEQ16", "SEQ_CTRL"),
           "Q4": pair_wrong(tv, ks, "SEQ8", "DSB"),
           "rej_SEQ_minus_MID": rej["SEQ16"] - rej["MID"],
           "cost_x_seq_vs_dsb": ops["SEQ16"] / ops["DSB"] if ops["DSB"] else 0.0,
           "mean_steps": st.fmean(tv[(k, "SEQ16")]["steps"] for k in ks),
           "mean_V_final": st.fmean(tv[(k, "SEQ16")]["V_final"] for k in ks)}
    F = {"GATE": len(ks) >= N_TASKS and near >= 40,
         "Q1": out["Q1"]["p_one_sided"] < 0.05 and wrong["SEQ16"] < wrong["DSB"],
         "Q2": rej["SEQ16"] >= rej["MID"] - 0.05,
         "Q3": out["Q3"]["p_one_sided"] < 0.05 and wrong["SEQ16"] < wrong["SEQ_CTRL"],
         "Q4": out["Q4"]["p_one_sided"] < 0.05 and wrong["SEQ8"] < wrong["DSB"],
         "Q5": round(out["cost_x_seq_vs_dsb"], 3)}
    if not F["GATE"]:
        v = "GATE_FAILED"
    elif F["Q1"] and F["Q2"] and F["Q3"]:
        v = "SEQUENTIAL_FAMILY_C_SUPPORTED"
    else:
        v = "SEQUENTIAL_FAMILY_C_NOT_SUPPORTED"
    return out, F, v


def main():
    global _PROGS
    OUT.mkdir(exist_ok=True)
    beacon = get_drand_beacon()
    bb = bytes.fromhex(beacon["randomness"])
    t0 = time.perf_counter()
    h._PROGS, h._KEYS, h._ATOMS, h._BY_SFP = h.precompute()
    pre_s = round(time.perf_counter() - t0, 1)
    seed_base = int.from_bytes(hashlib.sha256(bb + b"|seq2|base|").digest()[:4], "big") % 90000 + 70000000
    tasks, scanned = h.make_tasks(seed_base, N_TASKS)
    print("precompute", len(h._PROGS), f"{pre_s}s", "tasks", len(tasks), "scanned", scanned, flush=True)

    pre = {
        "schema": "cain42.rsi_seq2.family_c.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-SEQ-2-FAMILY-C",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "On the short-insufficient family C, does sequential version-space pruning "
                    "recover a length-blind adaptive battery where one-shot DSB failed?",
        "construction": {"family": "C (HO-62 precomputed behaviour table, 10,956 programs)",
                         "checks": h.N_CHECK, "truth": h.N_T, "universe": h.N_U, "k": K,
                         "budget": h.BUDGET, "fit_cap": h.FIT_CAP, "near_headroom_min": h.HEADROOM_MIN_N,
                         "seed_base": seed_base, "task_scan": f"first {N_TASKS} with |N| >= {h.HEADROOM_MIN_N}",
                         "n_tasks": len(tasks), "scanned": scanned,
                         "pairwise_disjoint": "T, U and checks disjoint by index; batteries from U"},
        "mechanism": {"SEQ": "V = budget-limited fits (cap 48), label argmax-distinct-outputs "
                            "input from a 48-input per-task subsample of U, prune, repeat; "
                            "fill remaining labels at random from U",
                      "selection_cost": "|V| per scored input + 1 per oracle label"},
        "arms": list(ARMS),
        "endpoints": {"primary": "wrong_accept_replay over tasks",
                      "secondary": "mean rejection rate on the near-miss set N"},
        "hypotheses": {
            "GATE": f"{N_TASKS} tasks and mean |N| >= 40",
            "Q1": "SEQ16 wrong < DSB wrong, p<0.05",
            "Q2": "mean rejection(SEQ16) >= mean rejection(MID) - 0.05",
            "Q3": "SEQ16 wrong < SEQ_CTRL wrong, p<0.05",
            "Q4": "SEQ8 wrong < DSB wrong, p<0.05",
            "Q5": "reported: select_ops(SEQ16)/select_ops(DSB)"},
        "decision": "GATE_FAILED if not GATE; SEQUENTIAL_FAMILY_C_SUPPORTED iff Q1,Q2,Q3; "
                    "LABEL_EFFICIENT additionally iff Q4; else NOT_SUPPORTED.",
        "prediction": "Q1 and Q3 pass strongly, Q2 passes, Q4 likely passes: sequential labels "
                      "should reject near-misses without a length hint.",
        "pilot_disclosure": "NON-SEALED seed base 1, 40 tasks: MID rej 0.937/7 wrong; RAND "
                            "0.832/9; DSB 0.000/21; SEQ 0.878/5; SEQ mean select ops 9,252 vs "
                            "DSB ~3,400; mean |fits| 161, |N| 160. Parameters fixed before the "
                            "sealed run: V cap 48, per-step universe 48, K=16.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_seq2_family_c.py",
            "cain/ho10_power/phase_ho62_nearmiss_battery.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pp = OUT / "RSI_SEQ2_PREREGISTRATION.json"
    pp.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pp)
    pre_sha = hashlib.sha256(pp.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    with ProcessPoolExecutor(7) as ex:
        outs = list(ex.map(run_task, tasks))
    wall = round(time.perf_counter() - t0, 2)
    rows = [r for rs in outs for r in rs]
    stats, flags, verdict = analyse(rows)
    attribution = ("LABEL_EFFICIENT" if (verdict == "SEQUENTIAL_FAMILY_C_SUPPORTED" and flags["Q4"])
                   else "NOT_LABEL_EFFICIENT")
    res = {"schema": "cain42.rsi_seq2.family_c.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa,
           "precompute_seconds": pre_s, "wall_seconds": wall,
           "tasks": len(tasks), "scanned": scanned, "seed_base": seed_base,
           "stats": stats, "flags": flags, "verdict": verdict, "attribution": attribution,
           "external_replications": 0, "raw_rows": rows}
    (OUT / "RSI_SEQ2_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")
    print("\n=== RSI-SEQ-2 === wall", wall)
    print("wrong", stats["wrong"])
    print("rejection", stats["rejection"])
    print("select_ops", stats["select_ops"])
    print("Q1", stats["Q1"], "Q3", stats["Q3"], "Q4", stats["Q4"],
          "cost_x", round(stats["cost_x_seq_vs_dsb"], 2),
          "steps", round(stats["mean_steps"], 2), "Vf", round(stats["mean_V_final"], 2))
    print("flags", flags, "VERDICT", verdict, attribution)


if __name__ == "__main__":
    main()

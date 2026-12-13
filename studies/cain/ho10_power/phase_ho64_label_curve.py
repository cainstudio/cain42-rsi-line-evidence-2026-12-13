"""RSI-HO-64 — the label-budget curve, sequential version-space pruning, and an HO-62 audit.

HO-63 (1effa4bb0) showed that disagreement selection saves ORACLE LABELS, not compute: at
16 labels it beats the designed short battery, but 64 designed labels beat it and 128
unselected labels beat it at lower compute. The binding resource is therefore labels, and
the right object is a curve over label budgets B.

HO-62 (dfdd8507d) reported that length-blind disagreement selection fails on a
short-insufficient family C (rejection 0.0185 vs 0.885 for a random mid battery) because it
spends 15.8/16 probes on short inputs. AUDIT: `rank_universe` in HO-62 scores every SHORT
input as |fits| distinct outputs (`outs.add(("s", pid))`) instead of the programs' real
outputs. On 31 audit tasks the coded short score is ~32 while the real number of distinct
outputs is 2.7 on short and 3.1 on mid inputs. The short-heavy battery may be produced by
that line, not by the mechanism. HO-62's files are not edited; this study reproduces the
artifact (DSBBUG_16) and re-tests with correct scoring on fresh seeds.

New mechanism: SEQ (sequential pruning). Label ONE input (the one on which the surviving
version space disagrees most), drop every candidate that contradicts the label, re-rank,
repeat until B labels or until the surviving candidates agree everywhere. SEQF additionally
spends any unused labels on random universe inputs. One-shot DSB ranks once and labels B.

Family C block (HO-62 construction, precomputed behaviour table, headroom tasks |N|>=8,
endpoint = rejection rate of the near-miss set N, exact paired sign tests over tasks):
  B in {4,8,16,32}: SHORT_B, MID_B (band hint), RAND_B, DSB_B (correct scoring), SEQ_B, SEQF_B
  + DSBBUG_16 (HO-62's scoring, reproduction)
Family A block (HO-61/63 search harness, disjoint mixed truth, endpoint = wrong accepts):
  BASE, and for B in {4,8,16,32}: SHORT_B, RAND_B, DSB_B, SEQ_B, SEQF_B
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
from cain.ho10_power import phase_ho55_fresh_transfer as h55  # noqa: E402
from cain.ho10_power import phase_ho57_headroom_carryover as h57  # noqa: E402
from cain.ho10_power import phase_ho60_disjoint_coverage as d60  # noqa: E402
from cain.ho10_power import phase_ho61_disjoint_discovery as h61  # noqa: E402
from cain.ho10_power import phase_ho62_nearmiss_battery as h62  # noqa: E402

OUT = REPO / "CAIN42_RSI_HO64_LABEL_CURVE_2026-12-13"
STATUS = h55.STATUS
BUDGETS = (4, 8, 16, 32)
FIT_SAMPLE = 48
C_TASKS = 480
A_STREAMS, A_LEN, A_BUDGET = 40, 12, 3200
C_POL = ("SHORT", "MID", "RAND", "DSB", "SEQ", "SEQF")
A_POL = ("SHORT", "RAND", "DSB", "SEQ", "SEQF")
C_ARMS = tuple(f"{p}_{b}" for b in BUDGETS for p in C_POL) + ("DSBBUG_16",)
A_ARMS = ("BASE",) + tuple(f"{p}_{b}" for b in BUDGETS for p in A_POL)


def sign_p(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


# ---------------------------------------------------------------- generic selectors
def rank_once(pool, univ, out, B, rng):
    """One-shot: top-B of univ by distinct outputs across (a sample of) the pool."""
    fs = pool if len(pool) <= FIT_SAMPLE else rng.sample(pool, FIT_SAMPLE)
    scored, ops = [], 0
    for u in univ:
        vals = set()
        for p in fs:
            ops += 1
            vals.add(out(p, u))
        scored.append((len(vals), rng.random(), u))
    scored.sort(key=lambda z: (-z[0], z[1]))
    return [u for _, _, u in scored[:B]], ops


def seq_select(pool, univ, out, truth_out, B, rng, fill):
    """Sequential: label the max-disagreement input, prune contradicting candidates, repeat."""
    alive, rem, chosen, ops = list(pool), list(univ), [], 0
    while len(chosen) < B and len(alive) >= 2 and rem:
        fs = alive if len(alive) <= FIT_SAMPLE else rng.sample(alive, FIT_SAMPLE)
        best, bu = 0, None
        for u in rem:
            vals = set()
            for p in fs:
                ops += 1
                vals.add(out(p, u))
            score = (len(vals), rng.random())
            if bu is None or score > best:
                best, bu = score, u
        if best[0] <= 1:
            break
        chosen.append(bu)
        rem.remove(bu)
        y = truth_out(bu)
        ops += len(alive)
        alive = [p for p in alive if out(p, bu) == y]
    used = len(chosen)
    if fill and used < B:
        chosen += rng.sample(rem, min(B - used, len(rem)))
    return chosen, ops, used


# ---------------------------------------------------------------- family C block
def c_task(key):
    """Exactly HO-62's index draws (make_tasks/run_task) for a task key."""
    P = h62._PROGS
    rng = random.Random(f"ho62b|task|{key}")
    f = rng.randrange(len(P))
    chk = rng.sample(range(len(h62.LONG_BANK)), h62.N_CHECK)
    rest_long = [i for i in range(len(h62.LONG_BANK)) if i not in chk]
    rng.shuffle(rest_long)
    T_long = rest_long[:h62.N_T["long"]]
    U_long = rest_long[h62.N_T["long"]:h62.N_T["long"] + h62.N_U["long"]]
    mi = rng.sample(range(len(h62.MID_BANK)), h62.N_T["mid"] + h62.N_U["mid"])
    si = rng.sample(range(len(h62.SHORT_BANK)), h62.N_T["short"] + h62.N_U["short"])
    T = [("mid", i) for i in mi[:h62.N_T["mid"]]] + [("short", i) for i in si[:h62.N_T["short"]]] \
        + [("long", i) for i in T_long]
    U = [("mid", i) for i in mi[h62.N_T["mid"]:]] + [("short", i) for i in si[h62.N_T["short"]:]] \
        + [("long", i) for i in U_long]
    fl = P[f]["long"]
    near = [pid for pid in h62._BY_SFP[P[f]["sfp"]] if pid != f
            and all(P[pid]["long"][j] == fl[j] for j in chk) and h62.wrong_on_T(pid, T, f)]
    return f, chk, T, U, near


def c_scan(seed_base, n, limit=40000):
    tasks, scanned = [], 0
    for j in range(limit):
        key = f"{seed_base + j}|0"
        scanned += 1
        if len(c_task(key)[4]) >= h62.HEADROOM_MIN_N:
            tasks.append(key)
            if len(tasks) >= n:
                break
    return tasks, scanned


def c_run(args):
    tid, key = args
    P = h62._PROGS
    f, chk, T, U, near = c_task(key)
    fits, cops = h62.budgeted_fits(f, chk, key)
    out = lambda pid, u: P[pid][u[0]][u[1]]
    tout = lambda u: P[f][u[0]][u[1]]
    bats, cost, used = {}, {}, {}
    for B in BUDGETS:
        r = random.Random(f"ho64|C|{key}|{B}")
        bats[f"SHORT_{B}"] = r.sample([u for u in U if u[0] == "short"], B)
        bats[f"MID_{B}"] = r.sample([u for u in U if u[0] == "mid"], B)
        bats[f"RAND_{B}"] = r.sample(U, B)
        bats[f"DSB_{B}"], o = rank_once(fits, U, out, B, random.Random(f"ho64|C|dsb|{key}"))
        cost[f"DSB_{B}"] = cops + o
        for name, fill in (("SEQ", False), ("SEQF", True)):
            b, o, u_ = seq_select(fits, U, out, tout, B, random.Random(f"ho64|C|seq|{key}|{B}"), fill)
            bats[f"{name}_{B}"], cost[f"{name}_{B}"], used[f"{name}_{B}"] = b, cops + o, u_
    sc, o = h62.rank_universe(fits, U, f, key)
    bats["DSBBUG_16"], cost["DSBBUG_16"] = [u for _, _, u in sc[:16]], cops + o
    rows = []
    for arm in C_ARMS:
        bat = bats[arm]
        rej = sum(1 for pid in near if h62.rejects(pid, bat, f))
        wrong = 0
        for pid in fits:
            if not h62.rejects(pid, bat, f):
                wrong = 1 if h62.wrong_on_T(pid, T, f) else 0
                break
        rows.append({"block": "C", "task": tid, "key": key, "arm": arm, "near_n": len(near),
                     "n_rejected": rej, "rejection_rate": rej / len(near),
                     "wrong_accept_replay": wrong, "battery_size": len(bat),
                     "labels_used": used.get(arm, len(bat)),
                     "bat_short": sum(1 for s, _ in bat if s == "short"),
                     "bat_mid": sum(1 for s, _ in bat if s == "mid"),
                     "select_ops": cost.get(arm, 0), "n_fits": len(fits),
                     "overlap": len(set(bat) & set(T))})
    return rows


# ---------------------------------------------------------------- family A block
def a_stream(args):
    sid, order, tag = args
    cat = h55.FAM["A"]["cat"]()
    rows = []
    for pos, (seed, idx) in enumerate(order):
        task, true_fn, _pool, _ = h55._ctx("A", seed, idx)
        key = f"{seed}|{idx}"
        tset = {tuple(x) for x in d60.truth_inputs("MIXED_TRUTH", key, set(), tag)}
        univ = h61.task_universe(key, tag, tset)
        fits, cops = h61.collect_fits(task, cat, random.Random(f"ho55|A|{seed}|{idx}"), A_BUDGET)
        cache = {}

        def out(i, u):
            k = (i, tuple(u[0]))
            if k not in cache:
                try:
                    cache[k] = repr(fits[i](u[0]))
                except Exception:
                    cache[k] = "ERR"
            return cache[k]
        def tout(u):
            try:
                return repr(true_fn(u[0]))
            except Exception:
                return "ERR"
        pool = list(range(len(fits)))
        bats, cost, used = {"BASE": []}, {"BASE": 0}, {}
        for B in BUDGETS:
            r = random.Random(f"ho64|A|{key}|{B}")
            bats[f"SHORT_{B}"] = r.sample([u for u in univ if u[1] == "short"], B)
            bats[f"RAND_{B}"] = r.sample(univ, B)
            bats[f"DSB_{B}"], o = rank_once(pool, univ, out, B, random.Random(f"ho64|A|dsb|{key}"))
            cost[f"DSB_{B}"] = cops + o
            for name, fill in (("SEQ", False), ("SEQF", True)):
                b, o, u_ = seq_select(pool, univ, out, tout, B, random.Random(f"ho64|A|seq|{key}|{B}"), fill)
                bats[f"{name}_{B}"], cost[f"{name}_{B}"], used[f"{name}_{B}"] = b, cops + o, u_
        truth = [(x, true_fn(x)) for x in sorted(tset)]
        for arm in A_ARMS:
            bat = bats[arm]
            a, ok, _v, ops = h57._run("A", A_BUDGET, task, [list(x) for x, _ in bat], true_fn,
                                      seed, idx, truth, arm, cat)
            rows.append({"block": "A", "stream": sid, "pos": pos, "seed": seed, "idx": idx,
                         "arm": arm, "accepted": a, "true_ok": ok, "ops": ops,
                         "select_ops": cost.get(arm, len(bat)) + len(bat),
                         "battery_size": len(bat), "labels_used": used.get(arm, len(bat)),
                         "bat_short": sum(1 for _x, s in bat if s == "short"),
                         "n_fits": len(fits),
                         "overlap": len({tuple(x) for x, _ in bat} & tset)})
    return sid, rows


# ---------------------------------------------------------------- analysis
def analyse_c(rows):
    by = {}
    for r in rows:
        by.setdefault(r["task"], {})[r["arm"]] = r
    ts = sorted(by)
    R = lambda t, a: by[t][a]["rejection_rate"]

    def pair(a1, a2):  # a1 rejects more than a2?
        b = sum(1 for t in ts if R(t, a1) > R(t, a2))
        c = sum(1 for t in ts if R(t, a1) < R(t, a2))
        return {"b": b, "c": c, "p": sign_p(b, c)}
    mean = {a: st.fmean(R(t, a) for t in ts) for a in C_ARMS}
    s = {"n_tasks": len(ts), "mean_near_n": st.fmean(by[t][C_ARMS[0]]["near_n"] for t in ts),
         "mean_rejection": mean,
         "mean_labels_used": {a: st.fmean(by[t][a]["labels_used"] for t in ts) for a in C_ARMS},
         "mean_short": {a: st.fmean(by[t][a]["bat_short"] for t in ts) for a in C_ARMS},
         "mean_mid": {a: st.fmean(by[t][a]["bat_mid"] for t in ts) for a in C_ARMS},
         "wrong_replay": {a: sum(by[t][a]["wrong_accept_replay"] for t in ts) for a in C_ARMS},
         "overlap_max": max(r["overlap"] for r in rows),
         "dsb16_vs_bug16": pair("DSB_16", "DSBBUG_16"),
         "seqf8_vs_dsb8": pair("SEQF_8", "DSB_8"),
         "seqf8_vs_mid16": pair("SEQF_8", "MID_16"),
         "seqf16_vs_rand16": pair("SEQF_16", "RAND_16"),
         "dsb16_vs_mid16": pair("DSB_16", "MID_16")}
    s["pairs_by_budget"] = {B: {"SEQF_vs_DSB": pair(f"SEQF_{B}", f"DSB_{B}"),
                                "SEQF_vs_MID": pair(f"SEQF_{B}", f"MID_{B}"),
                                "SEQF_vs_RAND": pair(f"SEQF_{B}", f"RAND_{B}")} for B in BUDGETS}
    return s


def analyse_a(rows):
    tv = {(r["stream"], r["pos"], r["arm"]): r for r in rows}
    ks = sorted({k[:2] for k in tv})
    W = lambda k, a: int(tv[k + (a,)]["accepted"] and not tv[k + (a,)]["true_ok"])

    def pair(a1, a2):  # a1 fewer wrong accepts than a2?
        b = sum(1 for k in ks if W(k, a2) and not W(k, a1))
        c = sum(1 for k in ks if W(k, a1) and not W(k, a2))
        return {"b": b, "c": c, "p": sign_p(b, c)}
    s = {"n_tasks": len(ks),
         "wrong": {a: sum(W(k, a) for k in ks) for a in A_ARMS},
         "true": {a: sum(int(tv[k + (a,)]["true_ok"]) for k in ks) for a in A_ARMS},
         "mean_labels_used": {a: st.fmean(tv[k + (a,)]["labels_used"] for k in ks) for a in A_ARMS},
         "total_ops": {a: st.fmean(tv[k + (a,)]["ops"] + tv[k + (a,)]["select_ops"] for k in ks) for a in A_ARMS},
         "overlap_max": max(r["overlap"] for r in rows),
         "seqf8_vs_dsb8": pair("SEQF_8", "DSB_8"),
         "seqf8_vs_short16": pair("SEQF_8", "SHORT_16")}
    s["pairs_by_budget"] = {B: {"SEQF_vs_DSB": pair(f"SEQF_{B}", f"DSB_{B}"),
                                "SEQF_vs_SHORT": pair(f"SEQF_{B}", f"SHORT_{B}"),
                                "SEQF_vs_RAND": pair(f"SEQF_{B}", f"RAND_{B}")} for B in BUDGETS}
    return s


def decide(c, a):
    F = {"DISJOINT": c["overlap_max"] == 0 and a["overlap_max"] == 0,
         "G1_artifact_reproduced": c["mean_short"]["DSBBUG_16"] >= 12 and c["mean_rejection"]["DSBBUG_16"] <= 0.10,
         "C1_corrected_selector": c["dsb16_vs_bug16"]["p"] < 0.05
                                  and c["mean_rejection"]["DSB_16"] >= c["mean_rejection"]["MID_16"] - 0.05,
         "C2_seq_beats_oneshot_C": c["seqf8_vs_dsb8"]["p"] < 0.05,
         "C3_seq8_matches_mid16": c["mean_rejection"]["SEQF_8"] >= c["mean_rejection"]["MID_16"] - 0.02,
         "A1_seq_beats_oneshot_A": a["seqf8_vs_dsb8"]["p"] < 0.05,
         "A2_seq8_le_short16": a["wrong"]["SEQF_8"] <= a["wrong"]["SHORT_16"]}
    audit = ("HO62_SCORING_ARTIFACT_CONFIRMED" if F["G1_artifact_reproduced"] and F["C1_corrected_selector"]
             else "HO62_ARTIFACT_NOT_CONFIRMED")
    if not F["DISJOINT"]:
        v = "DESIGN_INVALID_OVERLAP"
    elif all(F[k] for k in ("C2_seq_beats_oneshot_C", "C3_seq8_matches_mid16", "A1_seq_beats_oneshot_A",
                            "A2_seq8_le_short16")):
        v = "SEQUENTIAL_LABEL_SAVING_SUPPORTED"
    elif (F["C2_seq_beats_oneshot_C"] and F["C3_seq8_matches_mid16"]) or \
         (F["A1_seq_beats_oneshot_A"] and F["A2_seq8_le_short16"]):
        v = "PARTIAL"
    else:
        v = "SEQUENTIAL_LABEL_SAVING_NOT_SUPPORTED"
    return F, audit, v


def _init_c():
    h62._PROGS, h62._KEYS, h62._ATOMS, h62._BY_SFP = h62.precompute()


def _seeds(bb, tag, base, n):
    s, i = [], 0
    while len(s) < n:
        v = int.from_bytes(hashlib.sha256(bb + f"|ho64|{tag}|".encode() + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + base
        if v not in s:
            s.append(v)
        i += 1
    return s


def execute(bb, tag, c_n, a_streams, workers=6):
    t0 = time.perf_counter()
    _init_c()
    c_base = int.from_bytes(hashlib.sha256(bb + b"|ho64|cbase|").digest()[:4], "big") % 90000 + 69000000
    keys, scanned = c_scan(c_base, c_n)
    with ProcessPoolExecutor(workers) as ex:
        c_rows = [r for rs in ex.map(c_run, list(enumerate(keys)), chunksize=8) for r in rs]
    a_seeds = _seeds(bb, "A", 73000000, 2 * a_streams)
    streams = [[(a_seeds[2 * sid + j // 6], j % 6) for j in range(A_LEN)] for sid in range(a_streams)]
    with ProcessPoolExecutor(workers) as ex:
        a_rows = [r for _, rs in ex.map(a_stream, [(sid, streams[sid], tag) for sid in range(a_streams)]) for r in rs]
    return {"c_rows": c_rows, "a_rows": a_rows, "c_base": c_base, "c_scanned": scanned,
            "c_keys": keys, "a_seeds": a_seeds, "wall": round(time.perf_counter() - t0, 1)}


def smoke():
    """NON-SEALED smoke run (correctness and wall time only; thresholds are not tuned)."""
    bb = hashlib.sha256(b"ho64-smoke-not-sealed").digest()
    r = execute(bb, "smoke64notsealed", 60, 4)
    c, a = analyse_c(r["c_rows"]), analyse_a(r["a_rows"])
    F, audit, v = decide(c, a)
    OUT.mkdir(exist_ok=True)
    (OUT / "HO64_SMOKE_NOT_SEALED.json").write_text(json.dumps(
        {"note": "NON-SEALED smoke on separate seeds (60 C tasks, 48 A tasks); correctness/runtime "
                 "only, thresholds fixed from HO-62/HO-63 before this run",
         "wall": r["wall"], "c": c, "a": a, "flags": F, "audit": audit, "verdict": v}, indent=1, default=str) + "\n")
    print("wall", r["wall"], "C rej", {k: round(x, 3) for k, x in c["mean_rejection"].items()})
    print("C labels", {k: round(x, 2) for k, x in c["mean_labels_used"].items() if "SEQ" in k})
    print("A wrong", a["wrong"])
    print(F, audit, v)


def main():
    OUT.mkdir(exist_ok=True)
    beacon = get_drand_beacon()
    bb = bytes.fromhex(beacon["randomness"])
    tag = beacon["randomness"][:16]
    smoke_p = OUT / "HO64_SMOKE_NOT_SEALED.json"
    pre = {
        "schema": "cain42.rsi_ho64.label_curve.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-64-LABEL-CURVE",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does sequential version-space pruning save oracle labels relative to one-shot "
                    "disagreement selection and designed batteries, across label budgets 4/8/16/32, "
                    "on a short-sufficient family (A) and a short-insufficient family (C)? And is "
                    "HO-62's failure of length-blind selection an artifact of its short-input scoring?",
        "audit_of_ho62": "HO-62 rank_universe scores SHORT inputs as |fits| distinct outputs "
                         "(outs.add(('s', pid))). Measured on 31 tasks: coded ~32 vs real 2.7 "
                         "(short) / 3.1 (mid). DSBBUG_16 reproduces that scoring; DSB_B uses real outputs.",
        "design": {"budgets": list(BUDGETS), "fit_sample": FIT_SAMPLE,
                   "C": {"construction": "HO-62 (phase_ho62_nearmiss_battery precompute + index draws)",
                         "tasks": C_TASKS, "headroom": "|N| >= 8, frozen scan order from c_base",
                         "arms": list(C_ARMS), "endpoint": "rejection rate of N; paired sign tests over tasks"},
                   "A": {"construction": "HO-61/63 search harness, disjoint MIXED_TRUTH, universe 64+64",
                         "streams": A_STREAMS, "stream_length": A_LEN, "budget": A_BUDGET,
                         "arms": list(A_ARMS), "endpoint": "THIN wrong accepts; discordant-task sign tests"},
                   "SEQ": "label argmax-disagreement input over surviving candidates (<=48 sampled), "
                          "prune contradicting candidates, repeat until B labels or agreement",
                   "SEQF": "SEQ, then spend unused labels on random universe inputs"},
        "smoke": {"file": smoke_p.name,
                  "sha256": hashlib.sha256(smoke_p.read_bytes()).hexdigest() if smoke_p.exists() else None,
                  "note": "non-sealed correctness/runtime smoke on separate seeds; thresholds were "
                          "set from HO-62/HO-63 and not changed after it"},
        "seeds": {"tag": tag},
        "hypotheses": {
            "G1": "DSBBUG_16: mean short probes >= 12 AND mean rejection <= 0.10 (HO-62 reproduced)",
            "C1": "DSB_16 > DSBBUG_16 p<0.05 AND mean DSB_16 >= mean MID_16 - 0.05",
            "C2": "C: SEQF_8 > DSB_8 on rejection, p<0.05",
            "C3": "C: mean SEQF_8 >= mean MID_16 - 0.02 (8 sequential labels ~ 16 band-hinted labels)",
            "A1": "A: SEQF_8 fewer wrong accepts than DSB_8, p<0.05",
            "A2": "A: wrong(SEQF_8) <= wrong(SHORT_16)",
            "DISJOINT": "every battery disjoint from truth in both blocks"},
        "decision": "Audit: HO62_SCORING_ARTIFACT_CONFIRMED iff G1 and C1. Main: "
                    "SEQUENTIAL_LABEL_SAVING_SUPPORTED iff C2,C3,A1,A2; PARTIAL iff (C2 and C3) or "
                    "(A1 and A2); else NOT_SUPPORTED; DESIGN_INVALID_OVERLAP if not DISJOINT. The full "
                    "curve (all budgets, all pairs) is reported descriptively.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho64_label_curve.py", "cain/ho10_power/phase_ho62_nearmiss_battery.py",
            "cain/ho10_power/phase_ho61_disjoint_discovery.py", "cain/ho10_power/phase_ho60_disjoint_coverage.py",
            "cain/ho10_power/phase_ho57_headroom_carryover.py", "cain/ho10_power/phase_ho55_fresh_transfer.py",
            "cain/ho10_power/family_c.py", "cain/meta_evo_v9/atom_dsl.py")},
    }
    pp = OUT / "RSI_HO64_PREREGISTRATION.json"
    pp.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pp)
    pre_sha = hashlib.sha256(pp.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)
    r = execute(bb, tag, C_TASKS, A_STREAMS)
    c, a = analyse_c(r["c_rows"]), analyse_a(r["a_rows"])
    F, audit, v = decide(c, a)
    res = {"schema": "cain42.rsi_ho64.label_curve.results.v1", "organization": "FIRME AI CORPORATION",
           "status_line": STATUS, "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": r["wall"],
           "c_base": r["c_base"], "c_scanned": r["c_scanned"], "c_keys": r["c_keys"], "a_seeds": r["a_seeds"],
           "stats_c": c, "stats_a": a, "flags": F, "audit_verdict": audit, "verdict": v,
           "external_replications": 0, "raw_rows_c": r["c_rows"], "raw_rows_a": r["a_rows"]}
    (OUT / "RSI_HO64_RESULTS.json").write_text(json.dumps(res, indent=1, default=str) + "\n")
    print("=== RSI-HO-64 === wall", r["wall"], "scanned", r["c_scanned"])
    print("C rejection", {k: round(x, 3) for k, x in c["mean_rejection"].items()})
    print("C labels used", {k: round(x, 2) for k, x in c["mean_labels_used"].items() if "SEQ" in k})
    print("A wrong", a["wrong"])
    print("A labels used", {k: round(x, 2) for k, x in a["mean_labels_used"].items() if "SEQ" in k})
    for k in ("dsb16_vs_bug16", "seqf8_vs_dsb8", "seqf8_vs_mid16", "dsb16_vs_mid16"):
        print("C", k, c[k])
    print("A seqf8_vs_dsb8", a["seqf8_vs_dsb8"], "seqf8_vs_short16", a["seqf8_vs_short16"])
    print("flags", F, "AUDIT", audit, "VERDICT", v)


if __name__ == "__main__" and len(sys.argv) > 1:
    {"smoke": smoke, "run": main}[sys.argv[1]]()

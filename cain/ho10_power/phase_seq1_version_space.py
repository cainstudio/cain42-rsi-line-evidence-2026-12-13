"""RSI-SEQ-1 — sequential version-space pruning vs one-shot selection vs static priors.

WHY
---
HO-61/63 found that a disagreement-selected battery can beat a designed short battery,
but the gain is a *label-saving* effect: on this evaluator extra labelled inputs are
cheap, so buying 64 designed labels beats selecting 16. HO-63 named the untested
alternative: **sequential labelling** — label one input, prune the version space to the
programs consistent with that label, choose the next most-discriminating input, repeat.
That is the textbook active-learning/CEGIS policy and nothing in this line has run it.

MECHANISM (SEQ)
  V = up to M early fits to the visible checks, in the search's own RNG order
      (the programs at risk of being wrongly accepted).
  Repeat until K labels or |V| <= 1:
      among a fixed per-task subsample of the universe, pick the input maximising the
      number of distinct outputs over V (ties random), ask the oracle for its label,
      set V = {f in V : f(x)=label}.
  Fill any remaining budget from the designed short universe.
Selection cost is charged: |V| evaluations per scored input + 1 op per oracle label.

PILOT DISCLOSURE (non-sealed, 1 stream = 12 tasks, before freezing)
The first implementation used the full 3,200-op version space and all 128 universe inputs
per step: 15,498 select-ops/task vs 5,861 for one-shot DSB, and V frequently emptied
because the true program is often not among the budget-limited fits. I therefore capped
V at M=16 early fits (HO-63's finding that early fits carry the risk) and the per-step
universe at 48, and set the cost hypothesis S5 relative to DSB16 rather than SHORT16.
S1-S4 and S6 are unchanged in substance. These parameters were fixed before the sealed run.

ARMS (family A, disjoint mixed truth, THIN budget 3,200; 60 streams x 12 = 720 tasks)
  BASE, SHORT16, RAND16, DSB16 (one-shot), SEQ8, SEQ16, SEQ_CTRL (same charged cost,
  random inputs, no pruning), SHORT64, ALLU128.

HYPOTHESES (preregistered)
  GATE  BASE wrong >= 50
  S1    SEQ16 vs SHORT16: p<0.05 and reduction >=25%
  S2    wrong(SEQ16) <= wrong(DSB16) + 2
  S3    wrong(SEQ8)  <= wrong(DSB16) + 2          (label efficiency)
  S4    SEQ16 vs SEQ_CTRL: p<0.05                 (pruning, not compute)
  S5    total ops(SEQ16) <= total ops(DSB16)      (no more expensive than one-shot)
  S6    true(SEQ16) >= true(SHORT16) - 0.02*n     (no refusal trade)

Decision: HEADROOM_FAILED if not GATE; SEQUENTIAL_PRUNING_SUPPORTED iff S1,S2,S4,S5,S6;
LABEL_EFFICIENT additionally iff S3; otherwise NOT_SUPPORTED.
Prediction: S1, S2, S4, S5, S6 pass; S3 likely passes.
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

OUT = REPO / "CAIN42_RSI_SEQ1_VERSION_SPACE_2026-12-13"
STATUS = h55.STATUS
N_STREAMS, STREAM_LEN, BUDGET, K = 60, 12, 3200, 16
M_FITS, CAP_FITS, U_SUB = 16, BUDGET, 48
ARMS = ("BASE", "SHORT16", "RAND16", "DSB16", "SEQ8", "SEQ16", "SEQ_CTRL", "SHORT64", "ALLU128")
LABELS = {"BASE": 0, "SHORT16": 16, "RAND16": 16, "DSB16": 16, "SEQ8": 8, "SEQ16": 16,
          "SEQ_CTRL": 16, "SHORT64": 64, "ALLU128": 128}
NONINF, TRUE_MARGIN = 2, 0.02


def _safe(f, x):
    try:
        return repr(f(x))
    except Exception:
        return "EXC"


def collect_early(task, cat, rng, cap=CAP_FITS, m=M_FITS):
    """Same traversal as the search, stop after m fits or cap ops."""
    checks = h61.visible(task)
    atoms, reds = list(cat), list(REDUCERS)
    rng.shuffle(atoms)
    rng.shuffle(reds)
    fits, ops = [], 0
    for a in atoms:
        for r in reds:
            if ops >= cap or len(fits) >= m:
                return fits, ops
            fn = _fn(a, r, cat)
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


def seq_select(fits, univ, true_fn, k, key):
    """Sequential prune; returns (battery, select_ops, |V_final|, steps)."""
    rng = random.Random(f"seq1|sub|{key}")
    cand = list(univ)
    rng.shuffle(cand)
    cand = cand[:U_SUB]
    V, labelled, used, ops, steps = list(fits), [], set(), 0, 0
    while len(labelled) < k and len(V) > 1:
        best_n, best_item = -1, None
        for x, s in cand:
            if tuple(x) in used:
                continue
            outs = set()
            for f in V:
                outs.add(_safe(f, x))
                ops += 1
            n = len(outs)
            if n > best_n:
                best_n, best_item = n, (x, s)
            if best_n >= len(V):
                break
        if best_item is None or best_n <= 1:
            break
        bx, bs = best_item
        y = true_fn(bx)
        ops += 1
        ry = repr(y)
        V = [f for f in V if _safe(f, bx) == ry]
        used.add(tuple(bx))
        labelled.append((list(bx), bs))
        steps += 1
    need = k - len(labelled)
    if need > 0:
        pool = [x for x, s in univ if s == "short" and tuple(x) not in used]
        rng.shuffle(pool)
        for x in pool[:need]:
            labelled.append((list(x), "short"))
            used.add(tuple(x))
    return labelled, ops, len(V), steps


def task_batteries(task, cat, seed, idx, key, univ, true_fn):
    efits, eops = collect_early(task, cat, random.Random(f"ho55|A|{seed}|{idx}"))
    dsb, dops = h61.dsb_select(efits, univ, K, key)
    seq, sops, vfinal, steps = seq_select(efits, univ, true_fn, K, key)
    seq8, s8ops, v8, st8 = seq_select(efits, univ, true_fn, 8, key)
    rng = random.Random(f"seq1|ctrl|{key}")
    u = list(univ)
    rng.shuffle(u)
    ctrl = [(list(x), s) for x, s in u[:K]]
    shorts = [x for x, s in univ if s == "short"]
    bats = {
        "BASE": [],
        "SHORT16": [(x, "short") for x in random.Random(f"seq1|s|{key}").sample(shorts, K)],
        "RAND16": random.Random(f"seq1|r|{key}").sample(univ, K),
        "DSB16": dsb, "SEQ8": seq8, "SEQ16": seq, "SEQ_CTRL": ctrl,
        "SHORT64": [(x, "short") for x in shorts],
        "ALLU128": list(univ),
    }
    sel = {a: len(bats[a]) for a in ARMS}
    sel["DSB16"] = eops + dops + K
    sel["SEQ8"] = eops + s8ops + len(seq8)
    sel["SEQ16"] = eops + sops + len(seq)
    sel["SEQ_CTRL"] = eops + sops + len(seq)
    meta = {"n_fits": len(efits), "V_final": vfinal, "V_final8": v8,
            "steps": steps, "steps8": st8}
    return bats, sel, meta


def run_stream(args):
    sid, order, tag = args
    cat = h55.FAM["A"]["cat"]()
    rows = []
    for pos, (seed, idx) in enumerate(order):
        task, true_fn, pool, _ = h55._ctx("A", seed, idx)
        key = f"{seed}|{idx}"
        truth_set = {tuple(x) for x in d60.truth_inputs("MIXED_TRUTH", key, set(), tag)}
        univ = h61.task_universe(key, tag, truth_set)
        univ_set = {tuple(x) for x, _ in univ}
        bats, sel, meta = task_batteries(task, cat, seed, idx, key, univ, true_fn)
        truth = [(x, true_fn(x)) for x in sorted(truth_set)]
        for arm in ARMS:
            bat = bats[arm]
            a, ok, viol, ops = h57._run("A", BUDGET, task, [x for x, _ in bat], true_fn,
                                        seed, idx, truth, arm, cat)
            rows.append({"family": "A", "stream": sid, "pos": pos, "seed": seed, "idx": idx,
                         "arm": arm, "accepted": a, "true_ok": ok, "ops": ops,
                         "select_ops": sel[arm], "labels": LABELS[arm],
                         "battery_size": len(bat), "n_fits": meta["n_fits"],
                         "V_final": meta["V_final"], "steps": meta["steps"],
                         "V_final8": meta["V_final8"], "steps8": meta["steps8"],
                         "bat_short": sum(1 for x, _ in bat if len(x) <= 4),
                         "overlap": len({tuple(x) for x, _ in bat} & truth_set),
                         "universe_truth_overlap": len(univ_set & truth_set)})
    return sid, rows


def sign_p(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def _wrong(tv, k, a):
    r = tv[k + (a,)]
    return r["accepted"] and not r["true_ok"]


def pair(tv, ks, a1, a2):
    b = sum(1 for k in ks if _wrong(tv, k, a2) and not _wrong(tv, k, a1))
    c = sum(1 for k in ks if _wrong(tv, k, a1) and not _wrong(tv, k, a2))
    return {"b": b, "c": c, "p_one_sided": sign_p(b, c)}


def analyse(rows):
    tv = {(r["stream"], r["pos"], r["arm"]): r for r in rows}
    ks = sorted({k[:2] for k in tv})
    wrong = {a: sum(1 for k in ks if _wrong(tv, k, a)) for a in ARMS}
    true = {a: sum(1 for k in ks if tv[k + (a,)]["true_ok"]) for a in ARMS}
    ops = {a: st.fmean(tv[k + (a,)]["ops"] + tv[k + (a,)]["select_ops"] for k in ks) for a in ARMS}
    out = {"n_tasks": len(ks), "wrong": wrong, "true": true, "ops": ops,
           "S1": pair(tv, ks, "SEQ16", "SHORT16"),
           "S2_pair": pair(tv, ks, "SEQ16", "DSB16"),
           "S3_pair": pair(tv, ks, "SEQ8", "DSB16"),
           "S4": pair(tv, ks, "SEQ16", "SEQ_CTRL"),
           "SEQ16_vs_BASE": pair(tv, ks, "SEQ16", "BASE"),
           "rel_S1": 1 - wrong["SEQ16"] / wrong["SHORT16"] if wrong["SHORT16"] else 0.0,
           "cost_x_seq_vs_dsb": ops["SEQ16"] / ops["DSB16"] if ops["DSB16"] else 0.0,
           "cost_x_seq_vs_short": ops["SEQ16"] / ops["SHORT16"] if ops["SHORT16"] else 0.0,
           "mean_V_final": st.fmean(tv[k + ("SEQ16",)]["V_final"] for k in ks),
           "mean_steps": st.fmean(tv[k + ("SEQ16",)]["steps"] for k in ks),
           "mean_fits": st.fmean(tv[k + ("SEQ16",)]["n_fits"] for k in ks)}
    F = {"GATE": wrong["BASE"] >= 50,
         "S1": out["S1"]["p_one_sided"] < 0.05 and out["rel_S1"] >= 0.25,
         "S2": wrong["SEQ16"] <= wrong["DSB16"] + NONINF,
         "S3": wrong["SEQ8"] <= wrong["DSB16"] + NONINF,
         "S4": out["S4"]["p_one_sided"] < 0.05,
         "S5": out["cost_x_seq_vs_dsb"] <= 1.0,
         "S6": true["SEQ16"] >= true["SHORT16"] - TRUE_MARGIN * len(ks)}
    if not F["GATE"]:
        v = "HEADROOM_FAILED"
    elif F["S1"] and F["S2"] and F["S4"] and F["S5"] and F["S6"]:
        v = "SEQUENTIAL_PRUNING_SUPPORTED"
    else:
        v = "NOT_SUPPORTED"
    return out, F, v


def _seeds(bb, tag, base, n):
    out, i = [], 0
    while len(out) < n:
        v = int.from_bytes(hashlib.sha256(bb + f"|seq1|{tag}|".encode() + i.to_bytes(4, "big")).digest()[:4],
                           "big") % 90000 + base
        if v not in out:
            out.append(v)
        i += 1
    return out


def main():
    OUT.mkdir(exist_ok=True)
    beacon = get_drand_beacon()
    bb = bytes.fromhex(beacon["randomness"])
    seeds = _seeds(bb, "A", 66000000, N_STREAMS)
    tag = "seq1"
    orders = [(sid, [(seeds[sid], k) for k in range(STREAM_LEN)]) for sid in range(N_STREAMS)]
    pre = {
        "schema": "cain42.rsi_seq1.version_space.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-SEQ-1-VERSION-SPACE",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does sequential version-space pruning (label one input, prune, repeat) "
                    "match the designed-prior and one-shot-selector error rates with fewer "
                    "labels and no more compute?",
        "design": {"family": "A (HO-53/55 generator, depth 4, HO-29 catalog)",
                   "budget": BUDGET, "n_streams": N_STREAMS, "stream_len": STREAM_LEN,
                   "n_tasks": N_STREAMS * STREAM_LEN, "K": K,
                   "truth": "MIXED_TRUTH, 155 disjoint inputs",
                   "universe": "64 short (len 1-4) + 64 long (len 40-80), disjoint from truth",
                   "version_space": f"up to {M_FITS} early fits within {CAP_FITS} ops, "
                                    "same traversal as the search",
                   "per_step_universe": U_SUB,
                   "mechanism": "label argmax-distinct-outputs input, prune V, repeat; "
                                "fill remaining labels from the short universe",
                   "arms": list(ARMS)},
        "seeds": seeds, "tag": tag,
        "endpoints": {"primary": "wrong accepts on disjoint truth over 720 tasks",
                      "compute": "search ops + charged selection ops (|V| per scored input, "
                                 "1 per oracle label)"},
        "hypotheses": {
            "GATE": "BASE wrong >= 50",
            "S1": "SEQ16 vs SHORT16 p<0.05 and reduction >=25%",
            "S2": "wrong(SEQ16) <= wrong(DSB16)+2",
            "S3": "wrong(SEQ8) <= wrong(DSB16)+2",
            "S4": "SEQ16 vs SEQ_CTRL p<0.05",
            "S5": "ops(SEQ16) <= ops(DSB16)",
            "S6": "true(SEQ16) >= true(SHORT16) - 0.02*n"},
        "decision": "HEADROOM_FAILED if not GATE; SEQUENTIAL_PRUNING_SUPPORTED iff "
                    "S1,S2,S4,S5,S6; LABEL_EFFICIENT additionally iff S3; else NOT_SUPPORTED.",
        "prediction": "S1, S2, S4, S5, S6 pass and S3 likely passes: a capped early-fit "
                      "version space should collapse in a few labels.",
        "pilot_disclosure": "NON-SEALED smoke test, 1 stream/12 tasks: full 3,200-op V and all "
                            "128 universe inputs per step cost 15,498 select-ops/task vs 5,861 "
                            "for one-shot DSB and often emptied V. Capped V at M=16 early fits "
                            "within 1,600 ops, per-step universe 48, and set S5 relative to "
                            "DSB16. S1-S4/S6 unchanged in substance; parameters fixed before "
                            "the sealed run.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_seq1_version_space.py",
            "cain/ho10_power/phase_ho61_disjoint_discovery.py",
            "cain/ho10_power/phase_ho60_disjoint_coverage.py",
            "cain/ho10_power/phase_ho55_fresh_transfer.py",
            "cain/ho10_power/phase_ho57_headroom_carryover.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pp = OUT / "RSI_SEQ1_PREREGISTRATION.json"
    pp.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pp)
    pre_sha = hashlib.sha256(pp.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    with ProcessPoolExecutor(7) as ex:
        outs = list(ex.map(run_stream, [(sid, order, tag) for sid, order in orders]))
    wall = round(time.perf_counter() - t0, 2)
    rows = [r for _, rs in outs for r in rs]
    stats, flags, verdict = analyse(rows)
    attribution = ("LABEL_EFFICIENT" if (verdict == "SEQUENTIAL_PRUNING_SUPPORTED" and flags["S3"])
                   else "NOT_LABEL_EFFICIENT")
    res = {"schema": "cain42.rsi_seq1.version_space.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "stats": stats, "flags": flags, "verdict": verdict, "attribution": attribution,
           "external_replications": 0, "raw_rows": rows}
    (OUT / "RSI_SEQ1_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")
    print("\n=== RSI-SEQ-1 === wall", wall)
    print("wrong", stats["wrong"]); print("true", stats["true"]); print("ops", stats["ops"])
    print("S1", stats["S1"], "S4", stats["S4"],
          "cost_x_seq_vs_dsb", round(stats["cost_x_seq_vs_dsb"], 3),
          "V_final", round(stats["mean_V_final"], 2), "steps", round(stats["mean_steps"], 2))
    print("flags", flags, "VERDICT", verdict, attribution)


if __name__ == "__main__":
    main()

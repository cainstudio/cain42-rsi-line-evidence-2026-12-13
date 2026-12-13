"""RSI-HO-54 — order-randomisation stress test of HO-53 online self-repair,
with a matched-volume random-input control.

HO-53 found ONLINE (pool + accumulated self-harvested counterexamples) beat BASE
(pool only) by +10.4 pp on the second half of ONE fixed 96-task stream. Two
alternative explanations remain:

  A. ORDER  — the gain is a property of which tasks happened to come first.
  B. VOLUME — any extra inputs of the same count would help; the counterexample
              CONTENT does not matter.

HO-54 holds the 96 tasks, seeds, budget and per-task search RNG of HO-53 fixed
and varies only the stream order (K = 8 beacon-derived permutations). BASE does
not depend on order, so it is computed once per task (and must reproduce HO-53's
BASE rows exactly — a determinism check). For every permutation two learning arms
run:

  ONLINE  = pool(task) ∪ accumulated counterexamples     (HO-53 mechanism)
  RANDACC = pool(task) ∪ accumulated RANDOM inputs, where after each task the
            accumulator grows by EXACTLY the number of inputs ONLINE harvested at
            that position (same volume, random content from the probe distribution).

Preregistered
-------------
  Q1 ROBUST    : P1_k = second-half mean(ONLINE - BASE) >= 0.05 in >= 6 of 8 perms
  Q2 VARIANCE  : report P1_k distribution; 95% percentile-bootstrap interval of
                 mean P1 over permutations (reported, not gated)
  Q3 COST      : mean ops(ONLINE) <= 3.0 * mean ops(BASE) in every permutation
  Q4 CONTENT   : second-half mean(ONLINE - RANDACC) > 0 in >= 6 of 8 perms AND the
                 pooled bootstrap CI (resampling permutations) excludes 0

  ONLINE_SELF_REPAIR_ROBUST iff Q1 and Q3; attribution CONTENT_SPECIFIC iff Q4,
  else VOLUME_NOT_EXCLUDED.

Assumption (unchanged from HO-53): delayed ground-truth feedback is available.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import random
import statistics as st
import sys
import time
from concurrent.futures import ProcessPoolExecutor

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.meta_evo_v3.phase4_rsi_so2 import get_drand_beacon, tsr_stamp  # noqa: E402
from cain.ho10_power.phase_ho47_calibration_transfer import _probe_pool  # noqa: E402
from cain.ho10_power import phase_ho53_online_repair_fixed as h53  # noqa: E402

OUT = REPO / "CAIN42_RSI_HO54_ORDER_ROBUSTNESS_2026-12-13"
OUT.mkdir(exist_ok=True)
STATUS = h53.STATUS
K = 8
WORKERS = 4
HO53_RES = REPO / "CAIN42_RSI_HO53_ONLINE_REPAIR_FIXED_2026-12-12/RSI_HO53_RESULTS.json"


def _rand_inputs(k, pos, n):
    out = []
    j = 0
    while len(out) < n:
        out += _probe_pool(random.Random(f"ho54|rand|{k}|{pos}|{j}"))[:36]
        j += 1
    return out[:n]


def _base_task(args):
    seed, idx = args
    task, true_fn, pool, truth = h53._ctx(seed, idx)
    acc, ok, _, ops = h53._run(task, list(pool), true_fn, seed, idx, truth, "BASE")
    return seed, idx, acc, ok, ops


def _perm_run(args):
    k, order = args
    online_acc, online_seen, rand_acc = [], set(), []
    rows = []
    for pos, (seed, idx) in enumerate(order):
        task, true_fn, pool, truth = h53._ctx(seed, idx)
        a1, ok1, viol, ops1 = h53._run(task, list(pool) + list(online_acc), true_fn,
                                       seed, idx, truth, "ONLINE")
        a2, ok2, _, ops2 = h53._run(task, list(pool) + list(rand_acc), true_fn,
                                    seed, idx, truth, "RANDACC")
        rows.append({"perm": k, "pos": pos, "seed": seed, "idx": idx, "arm": "ONLINE",
                     "accepted": a1, "true_ok": ok1, "ops": ops1,
                     "battery_size": len(pool) + len(online_acc)})
        rows.append({"perm": k, "pos": pos, "seed": seed, "idx": idx, "arm": "RANDACC",
                     "accepted": a2, "true_ok": ok2, "ops": ops2,
                     "battery_size": len(pool) + len(rand_acc)})
        added = 0
        for x in viol[:h53.CAP_PER_TASK]:
            t = tuple(x)
            if t not in online_seen and len(online_acc) < h53.CAP_TOTAL:
                online_seen.add(t)
                online_acc.append(list(x))
                added += 1
        if added:
            rand_acc += _rand_inputs(k, pos, added)
    return k, rows, len(online_acc), len(rand_acc)


def _boot(vals, seed, n=4000):
    rng = random.Random(seed)
    bs = sorted(st.fmean(rng.choice(vals) for _ in range(len(vals))) for _ in range(n))
    return [round(bs[int(0.025 * n)], 6), round(bs[int(0.975 * n) - 1], 6)]


def main():
    ho53 = json.loads(HO53_RES.read_text())
    seeds = ho53["seeds"]
    tasks = [(s, i) for s in seeds for i in range(h53.N_TASKS)]
    beacon = get_drand_beacon()
    b = bytes.fromhex(beacon["randomness"])
    perms = []
    for k in range(K):
        rng = random.Random(hashlib.sha256(b + b"|ho54|perm|" + bytes([k])).hexdigest())
        o = list(tasks)
        rng.shuffle(o)
        perms.append(o)

    pre = {
        "schema": "cain42.rsi_ho54.order_robustness.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-54-ORDER-ROBUSTNESS",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "falsifies": "RSI-HO-53-ONLINE-REPAIR-FIXED",
        "question": "Is the HO-53 online self-repair gain robust to stream order, and is "
                    "it caused by counterexample content rather than battery volume?",
        "tasks": "the 96 HO-53 tasks (16 seeds x 6), budget, per-task search RNG unchanged",
        "ho53_seeds": seeds, "K_permutations": K,
        "permutation_first_items": [p[:3] for p in perms],
        "permutation_sha256": hashlib.sha256(json.dumps(perms).encode()).hexdigest(),
        "arms": {"BASE": "pool(task); order-independent; computed once; must equal HO-53 BASE rows",
                 "ONLINE": "pool(task) + accumulated counterexamples (starts EMPTY)",
                 "RANDACC": "pool(task) + accumulated random probe-distribution inputs, "
                            "grown by exactly ONLINE's harvest count at each position"},
        "hypotheses": {
            "Q1": "P1_k = second-half mean(ONLINE-BASE) >= 0.05 in >= 6 of 8 permutations",
            "Q2": "report P1_k distribution and bootstrap CI of mean P1 (not gated)",
            "Q3": "mean ops(ONLINE) <= 3.0 * mean ops(BASE) in every permutation",
            "Q4": "second-half mean(ONLINE-RANDACC) > 0 in >= 6 of 8 permutations AND "
                  "bootstrap CI over permutations excludes 0",
        },
        "decision": "ONLINE_SELF_REPAIR_ROBUST iff Q1 and Q3; CONTENT_SPECIFIC iff Q4 "
                    "else VOLUME_NOT_EXCLUDED; otherwise retract HO-53's mechanism claim "
                    "as order-dependent.",
        "prediction": "Uncertain. HO-53 accumulated only 72 inputs from ~13 failures; a "
                      "permutation that front-loads the informative failures should help, "
                      "one that back-loads them should not. I predict Q1 passes in 5-7 of "
                      "8 (a coin-flip on the 6/8 bar) and Q4 passes (content-specific).",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho54_order_robustness.py",
            "cain/ho10_power/phase_ho53_online_repair_fixed.py",
            "cain/ho10_power/phase_ho47_calibration_transfer.py",
            "cain/ho10_power/phase_ho29_calibrated_loop.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pre_p = OUT / "RSI_HO54_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    with ProcessPoolExecutor(WORKERS) as ex:
        base = {(s, i): (a, ok, ops) for s, i, a, ok, ops in ex.map(_base_task, tasks)}
        print("BASE done", round(time.perf_counter() - t0, 1), flush=True)
        perm_out = list(ex.map(_perm_run, list(enumerate(perms))))
    wall = round(time.perf_counter() - t0, 2)

    # determinism check vs HO-53 BASE
    h53b = {(r["seed"], r["idx"]): (r["accepted"], r["true_ok"], r["ops"])
            for r in ho53["raw_rows"] if r["arm"] == "BASE"}
    base_mismatch = sum(1 for t in tasks if base[t] != h53b[t])

    rows = [{"perm": None, "pos": None, "seed": s, "idx": i, "arm": "BASE",
             "accepted": base[(s, i)][0], "true_ok": base[(s, i)][1], "ops": base[(s, i)][2]}
            for s, i in tasks]
    per = []
    for k, prow, n_on, n_rd in sorted(perm_out):
        rows += prow
        half = len(tasks) // 2
        on = {r["pos"]: r for r in prow if r["arm"] == "ONLINE"}
        rd = {r["pos"]: r for r in prow if r["arm"] == "RANDACC"}
        b_true = {p: base[(on[p]["seed"], on[p]["idx"])][1] for p in on}
        b_ops = {p: base[(on[p]["seed"], on[p]["idx"])][2] for p in on}
        sec = range(half, len(tasks))
        p1 = st.fmean([float(on[p]["true_ok"]) - float(b_true[p]) for p in sec])
        p4 = st.fmean([float(on[p]["true_ok"]) - float(rd[p]["true_ok"]) for p in sec])
        prd = st.fmean([float(rd[p]["true_ok"]) - float(b_true[p]) for p in sec])
        ratio = st.fmean([on[p]["ops"] for p in on]) / st.fmean([b_ops[p] for p in on])
        per.append({"perm": k, "P1": round(p1, 6), "ONLINE_minus_RANDACC_2nd": round(p4, 6),
                    "RANDACC_minus_BASE_2nd": round(prd, 6),
                    "ONLINE_true_all": round(st.fmean([float(on[p]["true_ok"]) for p in on]), 6),
                    "RANDACC_true_all": round(st.fmean([float(rd[p]["true_ok"]) for p in rd]), 6),
                    "ops_ratio": round(ratio, 4), "online_acc": n_on, "randacc_acc": n_rd})

    p1s = [x["P1"] for x in per]
    p4s = [x["ONLINE_minus_RANDACC_2nd"] for x in per]
    q1_count = sum(1 for v in p1s if v >= 0.05)
    q4_count = sum(1 for v in p4s if v > 0)
    p1_ci = _boot(p1s, 20261400)
    p4_ci = _boot(p4s, 20261401)
    Q1 = q1_count >= 6
    Q3 = all(x["ops_ratio"] <= 3.0 for x in per)
    Q4 = bool(q4_count >= 6 and p4_ci[0] > 0)
    verdict = ("ONLINE_SELF_REPAIR_ROBUST" if (Q1 and Q3) else "ONLINE_SELF_REPAIR_ORDER_DEPENDENT")
    attribution = "CONTENT_SPECIFIC" if Q4 else "VOLUME_NOT_EXCLUDED"
    base_true = round(st.fmean([float(base[t][1]) for t in tasks]), 6)

    res = {"schema": "cain42.rsi_ho54.order_robustness.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "workers": WORKERS, "base_true": base_true,
           "base_reproduces_ho53": base_mismatch == 0, "base_mismatch_tasks": base_mismatch,
           "permutations": [[list(t) for t in p] for p in perms],
           "per_permutation": per,
           "Q1_count": q1_count, "Q1_mean_P1": round(st.fmean(p1s), 6), "Q2_P1_ci": p1_ci,
           "Q4_count": q4_count, "Q4_mean": round(st.fmean(p4s), 6), "Q4_ci": p4_ci,
           "flags": {"Q1": Q1, "Q3": Q3, "Q4": Q4},
           "verdict": verdict, "attribution": attribution, "raw_rows": rows}
    (OUT / "RSI_HO54_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-54 ===  wall", wall, "base_true", base_true,
          "base reproduces HO-53:", base_mismatch == 0)
    for x in per:
        print(f"  perm {x['perm']}: P1 {x['P1']:+.3f}  ON-RAND {x['ONLINE_minus_RANDACC_2nd']:+.3f}"
              f"  RAND-BASE {x['RANDACC_minus_BASE_2nd']:+.3f}  ops {x['ops_ratio']:.3f}"
              f"  acc {x['online_acc']}/{x['randacc_acc']}")
    print(f"  Q1 {q1_count}/8 mean {st.fmean(p1s):+.4f} CI {p1_ci} -> {Q1}")
    print(f"  Q4 {q4_count}/8 mean {st.fmean(p4s):+.4f} CI {p4_ci} -> {Q4}")
    print("  VERDICT:", verdict, "|", attribution)


if __name__ == "__main__":
    main()

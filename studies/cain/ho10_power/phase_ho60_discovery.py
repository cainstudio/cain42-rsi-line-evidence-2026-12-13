"""SUPERSEDED, DO NOT RUN — preserved for design history.

This was the first HO-60 discovery design. It was withdrawn before execution because
its battery universe contained the same short inputs that the harness also put into the
truth set used to score wrong accepts (the confound audited by RSI-HO-60-DISJOINT-COVERAGE).
The executed study is RSI-HO-61-DISJOINT-DISCOVERY (phase_ho61_disjoint_discovery.py),
which draws a disjoint universe.

RSI-HO-60 — can the evaluator DISCOVER a discriminative battery without a length hint?

HO-58/59/59A closed the self-repair line: a designed static short-input battery dominates
online harvesting and harvesting adds nothing on top. But the short battery was *designed*.
The remaining question is discovery: can a selector that is told nothing about length find
a battery as good as the designed one?

Mechanism (no length information anywhere):
  1. enumerate every catalog program that fits the task's visible splits within budget B
     -> the task's version space V (mean |V| ~15 on family A, ~27 on family C);
  2. score each input in a length-BALANCED universe (155 short + 155 long) by the number
     of distinct outputs V produces on it (disagreement);
  3. take the top-k by disagreement (random tie-break), label with the true function;
  4. run the frozen search with that battery.

The decisive control is DSBM (disagreement-matched): a random battery drawn with the SAME
per-task short/long composition as the DSB battery. If DSB only wins because it happens to
pick more short inputs, DSBM ties it. If disagreement selection finds better probes at the
same composition, DSB beats DSBM.

Families: A (primary) and C (structurally different; secondary transfer).
40 cold-start streams x 12 tasks, THIN (pool_k=0), budget 3200, fresh beacon seeds.

Preregistered, family A (primary):
  D1 DSB vs BASE   p<0.05 and wrong-accept reduction >= 50%
  D2 DSB vs RAND   p<0.05 (beats a balanced random battery of equal size)
  D3 DSB vs DSBM   p<0.05 (beats a composition-matched random battery)
  D4 NONINFERIOR   wrong(DSB) <= wrong(SHORT) + 5 AND true(DSB) >= true(SHORT) - 3
  DISCOVERY_SUPPORTED iff D1..D4; PARTIAL iff D1 and D2; else NOT_SUPPORTED.
Family C (secondary, not gating the A verdict):
  T1 DSB vs BASE p<0.05, reduction >= 25%; T2 DSB vs DSBM p<0.05;
  T3 wrong(DSB) <= wrong(SHORT) + 5. TRANSFER_SUPPORTED iff T1..T3.

Compute is charged honestly: collect_fits ops + (|universe| x |V|) disagreement evaluations
+ battery labelling are recorded as select_ops and added to search ops.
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
from cain.ho10_power import family_c as fc  # noqa: E402

OUT = REPO / "CAIN42_RSI_HO60_DISCOVERY_2026-12-13"
STATUS = h55.STATUS
N_STREAMS, STREAM_LEN, BUDGET, K = 40, 12, 3200, 16
ARMS = ("BASE", "SHORT", "DSB", "DSBM", "RAND", "LONG")
NONINF_MARGIN_WRONG, NONINF_MARGIN_TRUE = 5, 3
FAMS = {"A": h55.FAM["A"], "C": None}  # C is filled below with local adapters


def ctx_c(seed, idx):
    task, true_fn = fc.build_task_c(seed + 1000 * idx)
    pool = fc.probe_pool_c(random.Random(f"ho60|p|{seed}|{idx}"))
    ground = [x for x, _ in fc.ground_c(random.Random(f"ho60|g|{seed}|{idx}"), true_fn)]
    fresh = fc.fresh_c(random.Random(f"ho60|f|{seed}|{idx}"))
    seen, ti = set(), []
    for x in list(pool) + fc.short_inputs_c() + ground + fresh:
        t = tuple(x)
        if t not in seen:
            seen.add(t)
            ti.append(list(x))
    return task, true_fn, pool, [(x, true_fn(x)) for x in ti]


def ctx_A(seed, idx):
    return h55._ctx("A", seed, idx)


FAMS["C"] = dict(cat=fc.catalog_c, build=fc.build_task_c, pool=fc.probe_pool_c,
                 fresh=fc.fresh_c, short=fc.short_inputs_c, ctx=ctx_c)
FAMS["A"]["ctx"] = ctx_A


def visible(task):
    return task["train"] + task.get("adv", []) + task.get("test", [])


def collect_fits(task, catalog, rng, budget):
    checks = visible(task)
    atoms, reds = list(catalog), list(REDUCERS)
    rng.shuffle(atoms)
    rng.shuffle(reds)
    fits, ops = [], 0
    for a in atoms:
        for r in reds:
            if ops >= budget:
                return fits, ops
            fn = _fn(a, r, catalog)
            ok = True
            for x, y in checks:
                if ops >= budget:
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


def long_pool(fam, rng, n):
    out, seen = [], set()
    while len(out) < n:
        for x in FAMS[fam]["fresh"](random.Random(rng.getrandbits(64))):
            if len(x) < 10:
                continue
            t = tuple(x)
            if t in seen:
                continue
            seen.add(t)
            out.append(list(x))
            if len(out) >= n:
                break
    return out


def universe(fam, seed, n_short=155):
    rng = random.Random(f"ho60|univ|{seed}")
    short = [list(x) for x in FAMS[fam]["short"]()][:n_short]
    longs = long_pool(fam, rng, len(short))
    u = [(x, "short") for x in short] + [(x, "long") for x in longs]
    rng.shuffle(u)
    return u


def dsb_select(fits, univ, k, seed):
    rng = random.Random(f"ho60|sel|{seed}")
    scored, ops = [], 0
    for x, stratum in univ:
        outs = []
        for fn in fits:
            ops += 1
            try:
                outs.append(repr(fn(x)))
            except Exception:
                outs.append("ERR")
        scored.append((len(set(outs)), rng.random(), x, stratum))
    scored.sort(key=lambda t: (-t[0], t[1]))
    return [(x, s) for _, _, x, s in scored[:k]], ops


def match_battery(selected, univ, k, seed):
    """Random battery with the same short/long counts as `selected`."""
    rng = random.Random(f"ho60|match|{seed}")
    need = {"short": sum(1 for _, s in selected if s == "short"),
            "long": sum(1 for _, s in selected if s == "long")}
    out = []
    for stratum in ("short", "long"):
        cand = [x for x, s in univ if s == stratum]
        out += [(x, stratum) for x in rng.sample(cand, min(need[stratum], len(cand)))]
    rng.shuffle(out)
    return out[:k]


def run_stream(args):
    fam, sid, order = args
    cat = FAMS[fam]["cat"]()
    rows = []
    for pos, (seed, idx) in enumerate(order):
        task, true_fn, pool, truth = FAMS[fam]["ctx"](seed, idx)
        univ = universe(fam, f"{seed}|{idx}")
        fits, cops = collect_fits(task, cat, random.Random(f"ho60|fits|{seed}|{idx}"), BUDGET)
        sel, sops = dsb_select(fits, univ, K, f"{seed}|{idx}")
        matched = match_battery(sel, univ, K, f"{seed}|{idx}")
        short_k = random.Random(f"ho60|short|{seed}|{idx}").sample(
            [list(x) for x in FAMS[fam]["short"]()], K)
        long_k = long_pool(fam, random.Random(f"ho60|long|{seed}|{idx}"), K)
        rand_k = random.Random(f"ho60|rand|{seed}|{idx}").sample(univ, K)
        batteries = {
            "BASE": [],
            "SHORT": [(x, "short") for x in short_k],
            "DSB": sel,
            "DSBM": matched,
            "RAND": rand_k,
            "LONG": [(x, "long") for x in long_k],
        }
        for arm in ARMS:
            bat = batteries[arm]
            inputs = [x for x, _ in bat]  # THIN: pool_k = 0
            a, ok, viol, ops = h57._run(fam, BUDGET, task, inputs, true_fn, seed, idx, truth, arm, cat)
            if arm == "DSB":
                select_ops = cops + sops + len(bat)
            elif arm == "DSBM":
                select_ops = len(bat)  # selection already paid by DSB in this harness
            else:
                select_ops = len(bat) if arm != "BASE" else 0
            rows.append({"family": fam, "stream": sid, "pos": pos, "seed": seed, "idx": idx,
                         "arm": arm, "accepted": a, "true_ok": ok, "ops": ops,
                         "select_ops": select_ops, "n_fits": len(fits),
                         "bat_short": sum(1 for x, _ in bat if len(x) <= 3),
                         "bat_long": sum(1 for x, _ in bat if len(x) >= 10),
                         "battery_size": len(inputs)})
    return fam, sid, rows


def sign_p(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def analyse(rows):
    out = {}
    for fam in ("A", "C"):
        tv = {(r["stream"], r["pos"], r["arm"]): r for r in rows if r["family"] == fam}
        ks = sorted({k[:2] for k in tv})
        W = lambda k, a: int(tv[k + (a,)]["accepted"] and not tv[k + (a,)]["true_ok"])
        T = lambda k, a: int(tv[k + (a,)]["true_ok"])

        def pair(a1, a2):
            b = sum(1 for k in ks if W(k, a2) and not W(k, a1))
            c = sum(1 for k in ks if W(k, a1) and not W(k, a2))
            return {"b": b, "c": c, "p": sign_p(b, c)}

        wrong = {a: sum(W(k, a) for k in ks) for a in ARMS}
        true = {a: sum(T(k, a) for k in ks) for a in ARMS}
        ops = {a: st.fmean(tv[k + (a,)]["ops"] for k in ks) for a in ARMS}
        selops = {a: st.fmean(tv[k + (a,)]["select_ops"] for k in ks) for a in ARMS}
        out[fam] = {"n_tasks": len(ks), "wrong": wrong, "true": true,
                    "search_ops": ops,
                    "select_ops": selops,
                    "total_ops": {a: ops[a] + selops[a] for a in ARMS},
                    "short_frac_dsb": st.fmean(tv[k + ("DSB",)]["bat_short"] / max(1, tv[k + ("DSB",)]["battery_size"]) for k in ks),
                    "fits_mean": st.fmean(tv[k + ("DSB",)]["n_fits"] for k in ks),
                    "dsb_vs_base": pair("DSB", "BASE"), "dsb_vs_rand": pair("DSB", "RAND"),
                    "dsb_vs_match": pair("DSB", "DSBM"), "dsb_vs_short": pair("DSB", "SHORT"),
                    "short_vs_match": pair("SHORT", "DSBM"),
                    "reduction_vs_base": (1 - wrong["DSB"] / wrong["BASE"]) if wrong["BASE"] else 0.0}
    A, C = out["A"], out["C"]
    F = {"D1": A["dsb_vs_base"]["p"] < 0.05 and A["reduction_vs_base"] >= 0.50,
         "D2": A["dsb_vs_rand"]["p"] < 0.05,
         "D3": A["dsb_vs_match"]["p"] < 0.05,
         "D4": A["wrong"]["DSB"] <= A["wrong"]["SHORT"] + NONINF_MARGIN_WRONG
               and A["true"]["DSB"] >= A["true"]["SHORT"] - NONINF_MARGIN_TRUE}
    verdict = ("DISCOVERY_SUPPORTED" if all(F.values()) else
               "PARTIAL" if (F["D1"] and F["D2"]) else "DISCOVERY_NOT_SUPPORTED")
    G = {"T1": C["dsb_vs_base"]["p"] < 0.05 and C["reduction_vs_base"] >= 0.25,
         "T2": C["dsb_vs_match"]["p"] < 0.05,
         "T3": C["wrong"]["DSB"] <= C["wrong"]["SHORT"] + NONINF_MARGIN_WRONG}
    tverdict = "TRANSFER_SUPPORTED" if all(G.values()) else "TRANSFER_NOT_SUPPORTED"
    return out, F, verdict, G, tverdict


def main():
    OUT.mkdir(exist_ok=True)
    beacon = get_drand_beacon()
    bb = bytes.fromhex(beacon["randomness"])

    def seeds(tag, base, n):
        s, i = [], 0
        while len(s) < n:
            v = int.from_bytes(hashlib.sha256(bb + f"|ho60|{tag}|".encode() + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + base
            if v not in s:
                s.append(v)
            i += 1
        return s
    a_seeds = seeds("A", 68000000, 2 * N_STREAMS)
    c_seeds = seeds("C", 69000000, 2 * N_STREAMS)
    streams = {"A": {sid: [(a_seeds[2 * sid + j // 6], j % 6) for j in range(STREAM_LEN)] for sid in range(N_STREAMS)},
               "C": {sid: [(c_seeds[2 * sid + j // 6], j % 6) for j in range(STREAM_LEN)] for sid in range(N_STREAMS)}}
    pre = {
        "schema": "cain42.rsi_ho60.discovery.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-60-DISCOVERY",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Can a disagreement-based selector discover a battery as good as the designed "
                    "short battery, without any length hint?",
        "motivation": "HO-58/59/59A: a designed static short battery dominates online harvesting and "
                      "harvest adds nothing on top. The short battery was designed, not discovered.",
        "design": {"streams": N_STREAMS, "stream_length": STREAM_LEN, "budget": BUDGET,
                   "regime": "THIN (pool_k=0)", "k": K, "arms": list(ARMS),
                   "universe": "155 short + 155 long inputs, shuffled; no length label exposed to selector",
                   "DSB": "top-k of universe by distinct-output count among visible-check fits",
                   "DSBM": "random battery with DSB's per-task short/long counts",
                   "families": {"A": "primary", "C": "structurally different, secondary transfer"}},
        "seeds": {"A": a_seeds, "C": c_seeds},
        "primary_endpoint": "family-A THIN wrong accepts; exact one-sided sign tests on discordant tasks",
        "hypotheses": {
            "D1": "DSB vs BASE p<0.05 and reduction >= 50%",
            "D2": "DSB vs RAND p<0.05 (balanced random, equal size)",
            "D3": "DSB vs DSBM p<0.05 (composition-matched random; the causal test)",
            "D4": f"wrong(DSB) <= wrong(SHORT)+{NONINF_MARGIN_WRONG} and true(DSB) >= true(SHORT)-{NONINF_MARGIN_TRUE}",
            "T1": "family C: DSB vs BASE p<0.05 and reduction >= 25%",
            "T2": "family C: DSB vs DSBM p<0.05",
            "T3": f"family C: wrong(DSB) <= wrong(SHORT)+{NONINF_MARGIN_WRONG}"},
        "decision": "DISCOVERY_SUPPORTED iff D1,D2,D3,D4; PARTIAL iff D1,D2; else NOT_SUPPORTED. "
                    "Family C reported separately (TRANSFER_SUPPORTED iff T1,T2,T3).",
        "compute_accounting": "select_ops = collect_fits ops + |universe|*|fits| disagreement evals "
                              "+ battery labels, added to search ops; DSBM pays labels only.",
        "prediction": "Family A DISCOVERY_SUPPORTED: DSB will select ~55-60% short without a hint, beat "
                      "RAND and the composition-matched DSBM, and be non-inferior to SHORT. Family C "
                      "transfer is genuinely uncertain (low headroom).",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho60_discovery.py",
            "cain/ho10_power/phase_ho57_headroom_carryover.py",
            "cain/ho10_power/phase_ho55_fresh_transfer.py", "cain/ho10_power/family_a.py",
            "cain/ho10_power/family_c.py", "cain/meta_evo_v9/atom_dsl.py")},
    }
    pp = OUT / "RSI_HO60_PREREGISTRATION.json"
    pp.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pp)
    pre_sha = hashlib.sha256(pp.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    jobs = [(fam, sid, streams[fam][sid]) for fam in ("A", "C") for sid in range(N_STREAMS)]
    with ProcessPoolExecutor(7) as ex:
        outs = list(ex.map(run_stream, jobs))
    wall = round(time.perf_counter() - t0, 2)
    rows = [r for _, _, rs in outs for r in rs]
    stats, flags, verdict, tflags, tverdict = analyse(rows)
    res = {"schema": "cain42.rsi_ho60.discovery.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "stats": stats, "flags": flags, "verdict": verdict,
           "transfer_flags": tflags, "transfer_verdict": tverdict,
           "external_replications": 0, "raw_rows": rows}
    (OUT / "RSI_HO60_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")
    print("\n=== RSI-HO-60 === wall", wall)
    for fam in ("A", "C"):
        s = stats[fam]
        print(fam, "wrong", s["wrong"], "true", s["true"])
        print("  DSB<BASE", s["dsb_vs_base"], "DSB<RAND", s["dsb_vs_rand"],
              "DSB<DSBM", s["dsb_vs_match"], "DSB<SHORT", s["dsb_vs_short"])
        print("  dsb short frac", round(s["short_frac_dsb"], 3), "fits", round(s["fits_mean"], 1))
        print("  total ops", {a: round(v) for a, v in s["total_ops"].items()})
    print("flags", flags, verdict)
    print("transfer", tflags, tverdict)


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "run":
    main()

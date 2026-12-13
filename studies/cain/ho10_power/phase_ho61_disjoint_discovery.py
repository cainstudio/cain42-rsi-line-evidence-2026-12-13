"""RSI-HO-61 — is the discriminative battery DISCOVERABLE when battery and truth are disjoint?

HO-60-DISJOINT-COVERAGE (concurrent, frozen 04:38Z) audits whether the short-battery
advantage survives when the acceptance battery and the evaluation truth set are
independent samples. It has no discovery arm. This study adds one, on the same
construction, so the two are comparable:

  * truth set T: 155 mixed inputs (half length 1-4, half 40-80), drawn first;
  * battery universe U: 64 short (1-4) + 64 long (40-80), drawn to exclude T
    -> U and T are disjoint by construction, measured per row;
  * DSB: top-16 of U by distinct-output count among all catalog programs that fit the
    task's visible splits (no length hint); DSBM is a random battery with DSB's exact
    per-task short/long composition; RAND is balanced 8+8; SHORT/LONG are 16 from U.

If the short advantage is an artifact of truth-set overlap, SHORT will fail here (E1)
and the discovery question changes meaning: can disagreement find a battery when the
designed prior does not work?

Preregistered (family A, 40 cold-start streams x 12 tasks, THIN, budget 3200):
  E1 SHORT vs BASE p<0.05 and reduction >= 50%   (does the disjoint short arm work?)
  E2 DSB   vs BASE p<0.05 and reduction >= 50%
  E3 DSB   vs DSBM p<0.05 (discovery beyond composition)
  E4 DSB   vs RAND p<0.05 (discovery beyond a balanced random battery)
  E5 wrong(DSB) <= wrong(SHORT)+5 and true(DSB) >= true(SHORT)-3
Decision: DISCOVERY_SUPPORTED iff E2,E3,E4,E5; PARTIAL iff E2,E4; else NOT_SUPPORTED.
E1 is diagnostic: if E1 fails, a DSB win is evidence of discovery *without* the prior.
Compute: select_ops = collect_fits + |U|*|fits| + labels, reported and added to search.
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

OUT = REPO / "CAIN42_RSI_HO61_DISJOINT_DISCOVERY_2026-12-13"
STATUS = h55.STATUS
N_STREAMS, STREAM_LEN, BUDGET, K = 40, 12, 3200, 16
N_SHORT_U, N_LONG_U = 64, 64
ARMS = ("BASE", "SHORT", "DSB", "DSBM", "RAND", "LONG")
MARGIN_WRONG, MARGIN_TRUE = 5, 3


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


def task_universe(key, tag, truth_set):
    rng = random.Random(f"ho61|univ|{tag}|{key}")
    sh = d60.gen_short(rng, N_SHORT_U, truth_set)
    ex = truth_set | {tuple(x) for x in sh}
    lo = d60.gen_long(rng, N_LONG_U, ex)
    u = [(x, "short") for x in sh] + [(x, "long") for x in lo]
    rng.shuffle(u)
    return u


def dsb_select(fits, univ, k, seed):
    rng = random.Random(f"ho61|sel|{seed}")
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


def match_battery(selected, univ, seed):
    rng = random.Random(f"ho61|match|{seed}")
    need = {"short": sum(1 for _, s in selected if s == "short"),
            "long": sum(1 for _, s in selected if s == "long")}
    out = []
    for stratum in ("short", "long"):
        cand = [x for x, s in univ if s == stratum]
        out += [(x, stratum) for x in rng.sample(cand, need[stratum])]
    rng.shuffle(out)
    return out


def run_stream(args):
    sid, order, tag = args
    cat = h55.FAM["A"]["cat"]()
    rows = []
    for pos, (seed, idx) in enumerate(order):
        task, true_fn, pool, _ = h55._ctx("A", seed, idx)
        key = f"{seed}|{idx}"
        truth_set = {tuple(x) for x in d60.truth_inputs("MIXED_TRUTH", key, set(), tag)}
        univ = task_universe(key, tag, truth_set)
        univ_set = {tuple(x) for x, _ in univ}
        fits, cops = collect_fits(task, cat, random.Random(f"ho55|A|{seed}|{idx}"), BUDGET)
        sel, sops = dsb_select(fits, univ, K, key)
        matched = match_battery(sel, univ, key)
        short_k = random.Random(f"ho61|s|{key}").sample([x for x, s in univ if s == "short"], K)
        long_k = random.Random(f"ho61|l|{key}").sample([x for x, s in univ if s == "long"], K)
        rand_k = random.Random(f"ho61|r|{key}").sample(univ, K)
        bats = {"BASE": [], "SHORT": [(x, "short") for x in short_k], "DSB": sel,
                "DSBM": matched, "RAND": rand_k, "LONG": [(x, "long") for x in long_k]}
        truth = [(x, true_fn(x)) for x in sorted(truth_set)]
        for arm in ARMS:
            bat = bats[arm]
            ins = [x for x, _ in bat]
            a, ok, viol, ops = h57._run("A", BUDGET, task, ins, true_fn, seed, idx, truth, arm, cat)
            if arm == "DSB":
                selops = cops + sops + len(bat)
            else:
                selops = len(bat)
            rows.append({"family": "A", "stream": sid, "pos": pos, "seed": seed, "idx": idx,
                         "arm": arm, "accepted": a, "true_ok": ok, "ops": ops,
                         "select_ops": selops, "n_fits": len(fits),
                         "battery_size": len(bat),
                         "bat_short": sum(1 for x, _ in bat if len(x) <= 4),
                         "bat_long": sum(1 for x, _ in bat if len(x) >= 40),
                         "truth_size": len(truth_set),
                         "overlap": len({tuple(x) for x, _ in bat} & truth_set),
                         "universe_truth_overlap": len(univ_set & truth_set)})
    return sid, rows


def sign_p(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def analyse(rows):
    tv = {(r["stream"], r["pos"], r["arm"]): r for r in rows}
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
    out = {"n_tasks": len(ks), "wrong": wrong, "true": true, "search_ops": ops,
           "select_ops": selops, "total_ops": {a: ops[a] + selops[a] for a in ARMS},
           "dsb_vs_base": pair("DSB", "BASE"), "dsb_vs_rand": pair("DSB", "RAND"),
           "dsb_vs_match": pair("DSB", "DSBM"), "dsb_vs_short": pair("DSB", "SHORT"),
           "short_vs_base": pair("SHORT", "BASE"), "short_vs_match": pair("SHORT", "DSBM"),
           "reduction_dsb": (1 - wrong["DSB"] / wrong["BASE"]) if wrong["BASE"] else 0.0,
           "reduction_short": (1 - wrong["SHORT"] / wrong["BASE"]) if wrong["BASE"] else 0.0,
           "short_frac_dsb": st.fmean(tv[k + ("DSB",)]["bat_short"] / max(1, tv[k + ("DSB",)]["battery_size"]) for k in ks),
           "fits_mean": st.fmean(tv[k + ("DSB",)]["n_fits"] for k in ks),
           "overlap_max": max(r["overlap"] for r in rows),
           "universe_truth_overlap_max": max(r["universe_truth_overlap"] for r in rows)}
    F = {"E1": out["short_vs_base"]["p"] < 0.05 and out["reduction_short"] >= 0.50,
         "E2": out["dsb_vs_base"]["p"] < 0.05 and out["reduction_dsb"] >= 0.50,
         "E3": out["dsb_vs_match"]["p"] < 0.05,
         "E4": out["dsb_vs_rand"]["p"] < 0.05,
         "E5": wrong["DSB"] <= wrong["SHORT"] + MARGIN_WRONG
               and true["DSB"] >= true["SHORT"] - MARGIN_TRUE,
         "DISJOINT": out["overlap_max"] == 0 and out["universe_truth_overlap_max"] == 0}
    if not F["DISJOINT"]:
        v = "DESIGN_INVALID_OVERLAP"
    elif all(F[x] for x in ("E2", "E3", "E4", "E5")):
        v = "DISCOVERY_SUPPORTED"
    elif F["E2"] and F["E4"]:
        v = "PARTIAL"
    else:
        v = "DISCOVERY_NOT_SUPPORTED"
    return out, F, v


def main():
    OUT.mkdir(exist_ok=True)
    beacon = get_drand_beacon()
    bb = bytes.fromhex(beacon["randomness"])

    def seeds(tag, base, n):
        s, i = [], 0
        while len(s) < n:
            v = int.from_bytes(hashlib.sha256(bb + f"|ho61|{tag}|".encode() + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + base
            if v not in s:
                s.append(v)
            i += 1
        return s
    a_seeds = seeds("A", 70000000, 2 * N_STREAMS)
    tag = beacon["randomness"][:16]
    streams = {sid: [(a_seeds[2 * sid + j // 6], j % 6) for j in range(STREAM_LEN)] for sid in range(N_STREAMS)}
    pre = {
        "schema": "cain42.rsi_ho61.disjoint_discovery.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-61-DISJOINT-DISCOVERY",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Is a disagreement-selected battery as good as the designed short battery "
                    "when the battery universe and the evaluation truth set are disjoint?",
        "motivation": "HO-60-DISJOINT-COVERAGE audits the truth-overlap confound in HO-58/59; "
                      "it has no discovery arm. HO-60-DISCOVERY was designed but superseded before "
                      "execution because its universe overlapped the truth set.",
        "design": {"family": "A", "streams": N_STREAMS, "stream_length": STREAM_LEN,
                   "budget": BUDGET, "regime": "THIN", "k": K, "arms": list(ARMS),
                   "truth": "155 mixed (half len 1-4, half 40-80), drawn first",
                   "universe": f"{N_SHORT_U} short (1-4) + {N_LONG_U} long (40-80), excludes truth",
                   "DSB": "top-k of universe by distinct-output count among visible fits",
                   "DSBM": "random with DSB's per-task short/long composition"},
        "seeds": {"A": a_seeds}, "battery_tag": tag,
        "primary_endpoint": "THIN wrong accepts; exact one-sided sign tests on discordant tasks",
        "hypotheses": {
            "E1": "SHORT vs BASE p<0.05 and reduction >= 50% (disjoint short diagnostic)",
            "E2": "DSB vs BASE p<0.05 and reduction >= 50%",
            "E3": "DSB vs DSBM p<0.05",
            "E4": "DSB vs RAND p<0.05",
            "E5": f"wrong(DSB) <= wrong(SHORT)+{MARGIN_WRONG} and true(DSB) >= true(SHORT)-{MARGIN_TRUE}",
            "DISJOINT": "battery-universe and battery overlap with truth are both 0"},
        "decision": "DESIGN_INVALID_OVERLAP if not DISJOINT; DISCOVERY_SUPPORTED iff E2,E3,E4,E5; "
                    "PARTIAL iff E2,E4; else NOT_SUPPORTED. E1 is diagnostic, not gating.",
        "compute_accounting": "select_ops = collect_fits + |U|*|fits| + labels, added to search ops.",
        "prediction": "Uncertain by design. If the disjoint audit replicates short, DSB should be "
                      "non-inferior to SHORT. If not, a DSB win shows discovery without the prior.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho61_disjoint_discovery.py",
            "cain/ho10_power/phase_ho60_disjoint_coverage.py",
            "cain/ho10_power/phase_ho57_headroom_carryover.py",
            "cain/ho10_power/phase_ho55_fresh_transfer.py", "cain/ho10_power/family_a.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pp = OUT / "RSI_HO61_PREREGISTRATION.json"
    pp.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pp)
    pre_sha = hashlib.sha256(pp.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    jobs = [(sid, streams[sid], tag) for sid in range(N_STREAMS)]
    with ProcessPoolExecutor(5) as ex:
        outs = list(ex.map(run_stream, jobs))
    wall = round(time.perf_counter() - t0, 2)
    rows = [r for _, rs in outs for r in rs]
    stats, flags, verdict = analyse(rows)
    res = {"schema": "cain42.rsi_ho61.disjoint_discovery.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "stats": stats, "flags": flags, "verdict": verdict,
           "external_replications": 0, "raw_rows": rows}
    (OUT / "RSI_HO61_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")
    print("\n=== RSI-HO-61 === wall", wall)
    print("wrong", stats["wrong"], "true", stats["true"])
    print("DSB<BASE", stats["dsb_vs_base"], "DSB<RAND", stats["dsb_vs_rand"],
          "DSB<DSBM", stats["dsb_vs_match"], "DSB<SHORT", stats["dsb_vs_short"])
    print("SHORT<BASE", stats["short_vs_base"])
    print("dsb short frac", round(stats["short_frac_dsb"], 3), "fits", round(stats["fits_mean"], 1))
    print("overlaps", stats["overlap_max"], stats["universe_truth_overlap_max"])
    print("total ops", {a: round(v) for a, v in stats["total_ops"].items()})
    print("flags", flags, "VERDICT", verdict)


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "run":
    main()

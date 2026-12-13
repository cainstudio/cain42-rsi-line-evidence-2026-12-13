"""RSI-HO-62 — does disagreement-selected probing transfer to a SHORT-INSUFFICIENT family?

Why this study (state of the line, 2026-12-13)
-----------------------------------------------
HO-60B (disjoint truth) showed a designed static short battery remains strong
(SHORT86 1/384 wrong vs EMPTY 85/384). HO-61 showed a disagreement-selected battery
(DSB, no length hint) beats a 16-probe designed short battery on family A
(26 vs 45 wrong, p=4.4e-4) and a compute/composition-matched random control
(26 vs 54, p=2.1e-6), at 3.74x total ops. But the HO-61 addenda narrowed the claim:
(a) it is a 16-probe result, not "better than full short coverage";
(b) family A is *short-sufficient* — measurement here finds that on family A every
catalog program that fits the visible checks and all 155 short inputs is also correct
on length 4-9 inputs (0 short-consistent wrong programs in 6/6 probed tasks).

The only regime in which "selection beats coverage" can be stated without a volume or
visibility caveat is a SHORT-INSUFFICIENT family: distinct catalog programs agree on all
length-1-3 inputs yet disagree on length 4-9 inputs. Family C is such a family. A
non-sealed feasibility probe (24 tasks, seeds 91,000,000-91,000,023) found:

  * task version space is bimodal: |V| = 1-2 on 14/24 tasks, |V| ~ 204-1194 on 10/24;
  * 6/24 tasks contain 31-42 programs that fit the visible checks AND all 155 short
    inputs but are wrong on length 4-6 inputs; 4/24 also contain long-only failures;
  * therefore a 16-probe short battery cannot reject the dominant short-consistent
    wrong population, while a mid-band probe can.

That measurement is design guidance, not evidence. This study is the confirmatory test.

Frozen design
-------------
Family C (depth 5, ops abs/cummin/sort/rle/diff, reducers longest_const_run/
val_changes/last/max_prefix_zero/drawdown, alphabet {-3,-1,0,1,3}).

Per task, three independent samples are drawn and pairwise disjoint by construction:
  T  truth set   : 45 short (len 1-3) + 55 mid (len 4-9) + 55 long (len 40-80) = 155
  U  universe    : 48 short + 48 mid + 48 long = 144, excludes T and visible checks
  F  feedback    : 60 mixed (20 short/20 mid/20 long), excludes T, U, visible checks
Every battery is drawn from U; ONLINE harvests only from F. Scored only on T.
Disjointness (battery∩T, U∩T, F∩T) is measured per row and must be 0.

Arms (7, all cold-start, THIN = no probe pool):
  BASE    no battery
  SHORT   16 from U_short (len 1-3)
  MID     16 from U_mid   (len 4-9)
  LONG    16 from U_long  (len 40-80)
  DSB     top-16 of U by distinct-output count among the task's budgeted version space
          (no length hint), tie-broken randomly
  DSBM    compute- and composition-matched random battery: identical fit enumeration,
          identical universe scoring cost, identical per-stratum counts as DSB, but the
          disagreement ranking is discarded
  ONLINE  battery grows from its own counterexamples on F (cap 40/task, 800/stream);
          diagnostic, the original self-repair mechanism under disjoint feedback

DSB selection is budgeted for cost: fit enumeration is capped at FIT_BUDGET=6400
operations (2x the search budget) with the same RNG order as the search; at most 96
fits are used for scoring (seeded subsample). Selection ops are counted honestly and
added to search ops.

Primary endpoint and analysis
-----------------------------
Primary sample: AMBIGUOUS stratum = tasks whose budgeted version space has n_fits >= 20
(a visible-check-only covariate, computable without any truth label). The whole family is
also reported (ALL). Primary endpoint: wrong accepts on T (accepted and fails >=1 T
input), exact one-sided paired sign tests over discordant tasks.

Preregistered hypotheses (AMBIGUOUS stratum unless stated):
  GATE  >= 60 ambiguous tasks and BASE wrong >= 30, else HEADROOM_FAILED
  H1    MID vs SHORT p < 0.05          (mid probes reject what short probes cannot:
                                        the short-insufficiency signature)
  H2    DSB vs SHORT p < 0.05          (discovery transfers)
  H3    DSB vs DSBM  p < 0.05          (causal: ranking, not composition or cost)
  H4    wrong(DSB) <= wrong(MID)+5 and true(DSB) >= true(MID)-3  (non-inferiority)
  H5    total_ops(DSB) <= 2.0 * total_ops(SHORT)                 (cost-competitive)
Decision:
  DISCOVERY_TRANSFERS_COST_COMPETITIVE iff GATE,H2,H3,H4,H5
  DISCOVERY_TRANSFERS_COSTLY             iff GATE,H2,H3 (and not H5)
  PARTIAL_SELECTION                      iff GATE,H2 (and not H3)
  SELECTION_DOES_NOT_TRANSFER            otherwise
H1 is diagnostic; if H1 fails the family is not behaving as designed and the verdict
is reported with that caveat. H4/H5 are part of the strict verdict, not retro-fitted.

Honesty
-------
Constructed DSL; one host; one team; external replications = 0. Battery inputs are
oracle-labelled from the true function (stated). This tests an acceptance mechanism,
not the synthesizer's core search or any claim of AGI/RSI.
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
from cain.meta_evo_v4.blinded_evaluator_v4 import IndependentBlindedEvaluatorV4  # noqa: E402
from cain.meta_evo_v9.atom_dsl import REDUCERS, _fn, attempt_dsl  # noqa: E402
from cain.ho10_power.phase_ho29_calibrated_loop import UnionBatteryEvaluator  # noqa: E402
from cain.ho10_power import family_c as fc  # noqa: E402

OUT = REPO / "CAIN42_RSI_HO62_SHORT_INSUFFICIENT_2026-12-13"
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"

N_STREAMS, STREAM_LEN, BUDGET, K = 32, 12, 3200, 16
FIT_BUDGET, FIT_CAP = 6400, 96
AMBIG_MIN_FITS = 20
N_TRUTH_SHORT, N_TRUTH_MID, N_TRUTH_LONG = 45, 55, 55
N_U_SHORT, N_U_MID, N_U_LONG = 48, 48, 48
N_FB_SHORT, N_FB_MID, N_FB_LONG = 20, 20, 20
STRATA = ("short", "mid", "long")
BAND = {"short": (1, 3), "mid": (4, 9), "long": (40, 80)}
ARMS = ("BASE", "SHORT", "MID", "LONG", "DSB", "DSBM", "ONLINE")
CAP_PER_TASK, CAP_TOTAL = 40, 800
ALPHA = (-3, -1, 0, 1, 3)
MARGIN_WRONG, MARGIN_TRUE = 5, 3


# ---------------------------------------------------------------- sampling
def _band_gen(rng, n, lo, hi, exclude):
    out, seen = [], set(exclude)
    while len(out) < n:
        x = tuple(rng.choice(ALPHA) for _ in range(rng.randint(lo, hi)))
        if x in seen:
            continue
        seen.add(x)
        out.append(list(x))
    return out


def visible(task):
    return task["train"] + task.get("adv", []) + task.get("test", [])


def sample_task(key):
    """Return task, true_fn, T, U, F with T/U/F pairwise disjoint (and disjoint visible)."""
    task, true_fn = fc.build_task_c(int(key.split("|")[0]) + 1000 * int(key.split("|")[1]))
    vis = {tuple(x) for x, _ in visible(task)}
    rng = random.Random(f"ho62|sample|{key}")
    t = (_band_gen(rng, N_TRUTH_SHORT, *BAND["short"], vis)
         + _band_gen(rng, N_TRUTH_MID, *BAND["mid"], vis)
         + _band_gen(rng, N_TRUTH_LONG, *BAND["long"], vis))
    tset = {tuple(x) for x in t}
    u = (_band_gen(rng, N_U_SHORT, *BAND["short"], vis | tset)
         + _band_gen(rng, N_U_MID, *BAND["mid"], vis | tset)
         + _band_gen(rng, N_U_LONG, *BAND["long"], vis | tset))
    uset = {tuple(x) for x in u}
    f = (_band_gen(rng, N_FB_SHORT, *BAND["short"], vis | tset | uset)
         + _band_gen(rng, N_FB_MID, *BAND["mid"], vis | tset | uset)
         + _band_gen(rng, N_FB_LONG, *BAND["long"], vis | tset | uset))
    fset = {tuple(x) for x in f}
    assert not (tset & uset) and not (tset & fset) and not (uset & fset)
    return task, true_fn, t, u, f


# ---------------------------------------------------------------- selector
def collect_fits(task, cat, rng, budget):
    """Budgeted version space in the same RNG order as the search."""
    checks = visible(task)
    atoms, reds = list(cat), list(REDUCERS)
    rng.shuffle(atoms)
    rng.shuffle(reds)
    fits, ops = [], 0
    for a in atoms:
        for r in reds:
            if ops >= budget:
                return fits, ops
            fn = _fn(a, r, cat)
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


def rank_universe(fits, univ, key, cap=FIT_CAP):
    """Disagreement score per universe input; returns ranked list and ops."""
    rng = random.Random(f"ho62|rank|{key}")
    fs = fits if len(fits) <= cap else rng.sample(fits, cap)
    scored, ops = [], 0
    for x, stratum in univ:
        outs = set()
        for fn in fs:
            ops += 1
            try:
                outs.add(repr(fn(x)))
            except Exception:
                outs.add("ERR")
        scored.append((len(outs), rng.random(), x, stratum))
    scored.sort(key=lambda z: (-z[0], z[1]))
    return scored, ops


def compose_match(scored, key, k=K):
    """Random battery with the same per-stratum counts as the ranked top-k."""
    top = scored[:k]
    need = {s: sum(1 for _, _, _, st_ in top if st_ == s) for s in STRATA}
    rng = random.Random(f"ho62|match|{key}")
    by = {s: [x for _, _, x, st_ in scored if st_ == s] for s in STRATA}
    out = []
    for s in STRATA:
        out += [(x, s) for x in rng.sample(by[s], need[s])]
    rng.shuffle(out)
    return out


# ---------------------------------------------------------------- execution
def run_arm(cat, task, inputs, true_fn, seed, idx, truth_t, feedback_f, arm):
    ev = UnionBatteryEvaluator(IndependentBlindedEvaluatorV4(), [(x, true_fn(x)) for x in inputs])
    res = attempt_dsl(task, BUDGET, cat, random.Random(f"ho55|C|{seed}|{idx}"),
                      evaluator=ev, blind_id=ev.blind_arm_id(f"HO62_{arm}"))
    acc = bool(res["solved"])
    ok, viol_t, viol_f = False, [], []
    if acc and res["fn"] is not None:
        ok = True
        for x, y in truth_t:
            try:
                if res["fn"](x) != y:
                    ok = False
                    viol_t.append(list(x))
            except Exception:
                ok = False
                viol_t.append(list(x))
        for x, y in feedback_f:
            try:
                if res["fn"](x) != y:
                    viol_f.append(list(x))
            except Exception:
                viol_f.append(list(x))
    return acc, ok, viol_f, res["total_ops"] + getattr(ev, "probe_checks", 0)


def run_stream(args):
    sid, order = args
    cat = fc.catalog_c()
    own, seen, rows = [], set(), []
    for pos, (seed, idx) in enumerate(order):
        key = f"{seed}|{idx}"
        task, true_fn, t, u, f = sample_task(key)
        truth_t = [(x, true_fn(x)) for x in t]
        feedback_f = [(x, true_fn(x)) for x in f]
        univ = [(x, s) for s in STRATA for x in
                ([y for y in u if len(y) <= (BAND[s][1]) and len(y) >= BAND[s][0]])]
        # The block above is exact by construction (u was generated per band in order).
        rng = random.Random(f"ho62|univ|{key}")
        rng.shuffle(univ)
        fits, cops = collect_fits(task, cat, random.Random(f"ho55|C|{seed}|{idx}"), FIT_BUDGET)
        scored, rops = rank_universe(fits, univ, key)
        dsb = [(x, s) for _, _, x, s in scored[:K]]
        dsbm = compose_match(scored, key)
        short_k = random.Random(f"ho62|s|{key}").sample([x for x, s in univ if s == "short"], K)
        mid_k = random.Random(f"ho62|m|{key}").sample([x for x, s in univ if s == "mid"], K)
        long_k = random.Random(f"ho62|l|{key}").sample([x for x, s in univ if s == "long"], K)
        bats = {"BASE": [], "SHORT": [(x, "short") for x in short_k],
                "MID": [(x, "mid") for x in mid_k], "LONG": [(x, "long") for x in long_k],
                "DSB": dsb, "DSBM": dsbm}
        sel_cost = {"BASE": 0, "SHORT": K, "MID": K, "LONG": K,
                    "DSB": cops + rops + K, "DSBM": cops + rops + K}
        viol_on = []
        for arm in ARMS:
            if arm == "ONLINE":
                inputs = list(own)
            else:
                inputs = [x for x, _ in bats[arm]]
            a, ok, viol_f, ops = run_arm(cat, task, inputs, true_fn, seed, idx,
                                         truth_t, feedback_f, arm)
            if arm == "ONLINE":
                for x in viol_f[:CAP_PER_TASK]:
                    tx = tuple(x)
                    if tx in seen or len(own) >= CAP_TOTAL:
                        continue
                    seen.add(tx)
                    own.append(list(x))
            bset = {tuple(x) for x in inputs}
            tset = {tuple(x) for x in t}
            uset = {tuple(x) for x in u}
            fset = {tuple(x) for x in f}
            rows.append({
                "family": "C", "stream": sid, "pos": pos, "seed": seed, "idx": idx,
                "arm": arm, "accepted": a, "true_ok": ok, "ops": ops,
                "select_ops": sel_cost.get(arm, 0), "n_fits": len(fits),
                "battery_size": len(inputs),
                "bat_short": sum(1 for x in inputs if len(x) <= 3),
                "bat_mid": sum(1 for x in inputs if 4 <= len(x) <= 9),
                "bat_long": sum(1 for x in inputs if len(x) >= 40),
                "truth_size": len(tset),
                "overlap": len(bset & tset),
                "universe_truth_overlap": len(uset & tset),
                "feedback_truth_overlap": len(fset & tset),
            })
    return sid, rows


# ---------------------------------------------------------------- analysis
def sign_p(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def holm(pvals):
    items = sorted(pvals.items(), key=lambda kv: kv[1])
    m, out, prev = len(items), {}, 0.0
    for i, (name, p) in enumerate(items):
        adj = min(1.0, max(prev, p * (m - i)))
        out[name] = adj
        prev = adj
    return out


def block(rows, ks, arms=ARMS):
    tv = {(r["stream"], r["pos"], r["arm"]): r for r in rows}
    W = lambda k, a: int(tv[k + (a,)]["accepted"] and not tv[k + (a,)]["true_ok"])
    T = lambda k, a: int(tv[k + (a,)]["true_ok"])

    def pair(a1, a2):
        b = sum(1 for k in ks if W(k, a2) and not W(k, a1))
        c = sum(1 for k in ks if W(k, a1) and not W(k, a2))
        return {"b": b, "c": c, "p": sign_p(b, c)}

    wrong = {a: sum(W(k, a) for k in ks) for a in arms}
    true = {a: sum(T(k, a) for k in ks) for a in arms}
    sops = {a: st.fmean(tv[k + (a,)]["ops"] for k in ks) for a in arms}
    sel = {a: st.fmean(tv[k + (a,)]["select_ops"] for k in ks) for a in arms}
    tot = {a: sops[a] + sel[a] for a in arms}
    out = {
        "n_tasks": len(ks), "wrong": wrong, "true": true,
        "search_ops": sops, "select_ops": sel, "total_ops": tot,
        "ratio_total_vs_short": {a: (tot[a] / tot["SHORT"] if tot["SHORT"] else 0.0) for a in arms},
        "short_vs_base": pair("SHORT", "BASE"), "mid_vs_base": pair("MID", "BASE"),
        "mid_vs_short": pair("MID", "SHORT"), "long_vs_base": pair("LONG", "BASE"),
        "dsb_vs_base": pair("DSB", "BASE"), "dsb_vs_short": pair("DSB", "SHORT"),
        "dsb_vs_mid": pair("DSB", "MID"), "dsb_vs_match": pair("DSB", "DSBM"),
        "online_vs_base": pair("ONLINE", "BASE"), "online_vs_short": pair("ONLINE", "SHORT"),
        "dsb_short_frac": st.fmean(tv[k + ("DSB",)]["bat_short"] / max(1, tv[k + ("DSB",)]["battery_size"]) for k in ks),
        "dsb_mid_frac": st.fmean(tv[k + ("DSB",)]["bat_mid"] / max(1, tv[k + ("DSB",)]["battery_size"]) for k in ks),
        "dsb_long_frac": st.fmean(tv[k + ("DSB",)]["bat_long"] / max(1, tv[k + ("DSB",)]["battery_size"]) for k in ks),
        "fits_mean": st.fmean(tv[k + ("DSB",)]["n_fits"] for k in ks),
    }
    out["reduction"] = {a: (1 - wrong[a] / wrong["BASE"]) if wrong["BASE"] else 0.0 for a in arms}
    out["ratio_total_vs_base"] = {a: (tot[a] / tot["BASE"] if tot["BASE"] else 0.0) for a in arms}
    return out


def analyse(rows):
    allk = sorted({(r["stream"], r["pos"]) for r in rows})
    ambk = [k for k in allk if _n_fits(rows, k) >= AMBIG_MIN_FITS]
    unambk = [k for k in allk if _n_fits(rows, k) < AMBIG_MIN_FITS]
    out = {"ALL": block(rows, allk), "AMBIG": block(rows, ambk), "UNAMBIG": block(rows, unambk)}
    A = out["AMBIG"]
    F = {
        "GATE": len(ambk) >= 60 and A["wrong"]["BASE"] >= 30,
        "H1": A["mid_vs_short"]["p"] < 0.05,
        "H2": A["dsb_vs_short"]["p"] < 0.05,
        "H3": A["dsb_vs_match"]["p"] < 0.05,
        "H4": (A["wrong"]["DSB"] <= A["wrong"]["MID"] + MARGIN_WRONG
               and A["true"]["DSB"] >= A["true"]["MID"] - MARGIN_TRUE),
        "H5": A["total_ops"]["DSB"] <= 2.0 * A["total_ops"]["SHORT"],
    }
    if not F["GATE"]:
        v = "HEADROOM_FAILED"
    elif F["H2"] and F["H3"] and F["H4"] and F["H5"]:
        v = "DISCOVERY_TRANSFERS_COST_COMPETITIVE"
    elif F["H2"] and F["H3"]:
        v = "DISCOVERY_TRANSFERS_COSTLY"
    elif F["H2"]:
        v = "PARTIAL_SELECTION"
    else:
        v = "SELECTION_DOES_NOT_TRANSFER"
    pv = {h: F[h] for h in F}
    pvals = {"H1": A["mid_vs_short"]["p"], "H2": A["dsb_vs_short"]["p"],
             "H3": A["dsb_vs_match"]["p"]}
    return out, F, v, {"n_ambig": len(ambk), "n_unambig": len(unambk),
                       "holm": holm(pvals), "flags": pv}


def _n_fits(rows, k):
    for r in rows:
        if (r["stream"], r["pos"]) == k:
            return r["n_fits"]
    return 0


# ---------------------------------------------------------------- main
def main():
    OUT.mkdir(exist_ok=True)
    beacon = get_drand_beacon()
    bb = bytes.fromhex(beacon["randomness"])

    def draw(tag, base, n):
        s, i = [], 0
        while len(s) < n:
            v = int.from_bytes(hashlib.sha256(bb + f"|ho62|{tag}|".encode() + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + base
            if v not in s:
                s.append(v)
            i += 1
        return s

    seeds = draw("C", 66000000, 2 * N_STREAMS)
    streams = {sid: [(seeds[2 * sid + j // 6], j % 6) for j in range(STREAM_LEN)]
               for sid in range(N_STREAMS)}
    pre = {
        "schema": "cain42.rsi_ho62.short_insufficient.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-62-SHORT-INSUFFICIENT",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does disagreement-selected probing transfer to a short-insufficient family, "
                    "and is it cost-competitive?",
        "motivation": "HO-60B: short battery survives disjoint truth. HO-61: DSB beats 16-probe "
                      "short battery on family A at 3.74x ops, but family A is short-sufficient "
                      "(0 short-consistent wrong programs in 6/6 probed tasks). HO-61 addendum "
                      "requires a short-insufficient family before any inheritance claim.",
        "family": "C (1996 atoms x 11 reducers = 10,956 pairs; alphabet {-3,-1,0,1,3})",
        "design": {"streams": N_STREAMS, "stream_length": STREAM_LEN, "budget": BUDGET,
                   "k": K, "fit_budget": FIT_BUDGET, "fit_cap": FIT_CAP,
                   "ambiguity_threshold_fits": AMBIG_MIN_FITS,
                   "truth": {"short_1_3": N_TRUTH_SHORT, "mid_4_9": N_TRUTH_MID,
                              "long_40_80": N_TRUTH_LONG, "size": 155},
                   "universe": {"short": N_U_SHORT, "mid": N_U_MID, "long": N_U_LONG},
                   "feedback": {"short": N_FB_SHORT, "mid": N_FB_MID, "long": N_FB_LONG},
                   "arms": list(ARMS),
                   "disjointness": "T, U, F pairwise disjoint and disjoint from visible checks"},
        "seeds": {"C": seeds},
        "mechanism": {
            "DSB": "top-K of U by distinct-output count across budgeted version-space fits "
                   "(no length hint), random tie-break; fit enumeration capped at 6400 ops, "
                   "at most 96 fits used for scoring",
            "DSBM": "identical fit enumeration and universe scoring cost, identical per-stratum "
                    "composition, disagreement ranking discarded",
            "ONLINE": "battery grows from own counterexamples on F, cap 40/task, 800/stream"},
        "primary_endpoint": "wrong accepts on disjoint T in the AMBIGUOUS stratum "
                            "(n_fits >= 20, visible-only covariate); exact one-sided paired sign test",
        "hypotheses": {
            "GATE": ">=60 ambiguous tasks and BASE wrong >=30",
            "H1": "MID vs SHORT p<0.05 (short-insufficiency signature)",
            "H2": "DSB vs SHORT p<0.05 (discovery transfers)",
            "H3": "DSB vs DSBM p<0.05 (ranking causes the gain)",
            "H4": "wrong(DSB) <= wrong(MID)+5 and true(DSB) >= true(MID)-3",
            "H5": "total_ops(DSB) <= 2.0 * total_ops(SHORT)"},
        "decision": "DISCOVERY_TRANSFERS_COST_COMPETITIVE iff GATE,H2,H3,H4,H5; "
                    "DISCOVERY_TRANSFERS_COSTLY iff GATE,H2,H3; PARTIAL_SELECTION iff GATE,H2; "
                    "else SELECTION_DOES_NOT_TRANSFER. H1 diagnostic.",
        "prediction": "H1 pass: mid probes reject programs that fit all shorts. H2 pass: DSB "
                      "beats a 16-probe short battery. H3 pass: ranking, not composition, drives "
                      "it. H5 uncertain: budgeted selection may still exceed 2x. H4 uncertain on "
                      "true solves because family C's true program is reachable only within budget.",
        "compute_limit": "384 tasks x 7 arms, search budget 3200, fit budget 6400; "
                         "single host, target wall < 30 min",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho62_short_insufficient.py",
            "cain/ho10_power/family_c.py",
            "cain/ho10_power/phase_ho29_calibrated_loop.py",
            "cain/meta_evo_v4/blinded_evaluator_v4.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pp = OUT / "RSI_HO62_PREREGISTRATION.json"
    pp.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pp)
    pre_sha = hashlib.sha256(pp.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    jobs = [(sid, streams[sid]) for sid in range(N_STREAMS)]
    with ProcessPoolExecutor(7) as ex:
        outs = list(ex.map(run_stream, jobs))
    wall = round(time.perf_counter() - t0, 2)
    rows = []
    for *_, r in outs:
        rows += r
    stats, flags, verdict, extra = analyse(rows)
    res = {"schema": "cain42.rsi_ho62.short_insufficient.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "extra": extra, "stats": stats, "flags": flags, "verdict": verdict,
           "external_replications": 0, "raw_rows": rows}
    (OUT / "RSI_HO62_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")
    print("\n=== RSI-HO-62 === wall", wall, "ambig", extra["n_ambig"])
    for name, s in stats.items():
        print(name, "wrong", s["wrong"], "true", s["true"])
        print("   mid_vs_short", s["mid_vs_short"], "dsb_vs_short", s["dsb_vs_short"],
              "dsb_vs_match", s["dsb_vs_match"])
        print("   total_ops", {a: round(v, 1) for a, v in s["total_ops"].items()},
              "ratio", {a: round(v, 2) for a, v in s["ratio_total_vs_short"].items()})
    print("flags", flags, "holm", extra["holm"], "VERDICT", verdict)


def pilot():
    """Non-sealed design calibration on held-out seeds. Not confirmatory."""
    print("PILOT (not sealed) — family C design calibration", flush=True)
    t0 = time.perf_counter()
    streams = {sid: [(92000000 + sid * 100 + j // 3, j % 3) for j in range(6)]
               for sid in range(6)}
    with ProcessPoolExecutor(7) as ex:
        outs = list(ex.map(run_stream, [(sid, streams[sid]) for sid in range(6)]))
    rows = []
    for *_, r in outs:
        rows += r
    allk = sorted({(r["stream"], r["pos"]) for r in rows})
    ambk = [k for k in allk if _n_fits(rows, k) >= AMBIG_MIN_FITS]
    print("wall", round(time.perf_counter() - t0, 1), "tasks", len(allk), "ambig", len(ambk))
    for label, ks in (("ALL", allk), ("AMBIG", ambk)):
        b = block(rows, ks)
        print(label, "n", b["n_tasks"])
        print("  wrong", b["wrong"])
        print("  true ", b["true"])
        print("  fits_mean", round(b["fits_mean"], 1), "dsb_frac S/M/L",
              round(b["dsb_short_frac"], 2), round(b["dsb_mid_frac"], 2), round(b["dsb_long_frac"], 2))
        print("  mid_vs_short", b["mid_vs_short"], "dsb_vs_short", b["dsb_vs_short"],
              "dsb_vs_match", b["dsb_vs_match"])
        print("  total_ops", {a: round(v, 1) for a, v in b["total_ops"].items()},
              "ratio_vs_short", round(b["ratio_total_vs_short"]["DSB"], 2))
        print("  overlap_max", max(r["overlap"] for r in rows),
              "u_t_max", max(r["universe_truth_overlap"] for r in rows),
              "f_t_max", max(r["feedback_truth_overlap"] for r in rows))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "pilot":
        pilot()
    elif len(sys.argv) > 1 and sys.argv[1] == "run":
        main()

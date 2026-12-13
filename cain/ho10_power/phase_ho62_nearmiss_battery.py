"""RSI-HO-62 — disagreement selection on a family where short inputs PROVABLY cannot reject.

Why this study
--------------
HO-61 found that a disagreement-selected battery (DSB, no length hint) beats a 16-probe
designed short battery on family A. Its own addenda bounded the claim: family A is
*short-sufficient*, so the win may only show that 16 short probes omit useful long probes.
The missing regime is a family where short inputs provably cannot separate candidate
programs. Two earlier attempts are recorded honestly:

  * `phase_ho62a_search_endpoint_pilot.py` (search-level, family C): a non-sealed 36-task
    pilot found the endpoint underpowered. Among programs consistent with the visible
    checks and all 155 short inputs, only ~3-4 % are wrong at length 4-9; the search
    accepts the first consistent candidate, so BASE wrong accepts are rare, and DSB cost
    5.7x-246x the short arm.
  * a budgeted version-space prefix (3,200 ops) contains mean |N| = 0.5 near-misses, so
    the rare regime cannot be sampled at feasible n.

This study therefore CONSTRUCTS the regime, with a precomputed behavioural table, so the
near-miss set is dense and the causal question is clean.

Construction (family C programs, constructed task family)
---------------------------------------------------------
Precompute, once, for every one of the 996 x 11 = 10,956 family-C programs, its output
on three fixed probe banks:
  SHORT 155 inputs, length 1-3 (the complete short space)
  MID    96 inputs, length 4-9
  LONG  128 inputs, length 40-80
(all over the family-C alphabet {-3,-1,0,1,3}).

A task is a configuration (f, checks):
  * f is a family-C program (the true function);
  * `checks` are 8 distinct LONG-bank inputs (4 train + 4 hidden_eval); every program
    that agrees with f on all 8 is in the task's version space V;
  * truth T = 40 MID + 30 SHORT + 30 LONG bank inputs, disjoint from `checks`;
  * universe U = 40 MID + 40 SHORT + 40 LONG bank inputs, disjoint from T and checks.
Batteries (K = 16) are drawn only from U; T is never in a battery.

NEAR-MISS SET N (primary unit):
  N = { g in V : g agrees with f on all 155 SHORT inputs
                 AND g differs from f on at least one T input }
These are exactly the wrong programs that NO short-input battery can reject (they agree
on every short input by construction) and that pass every visible check. |N| is measured
per task; a task is in the headroom sample iff |N| >= 8. Tasks are scanned in a frozen
order and the first 480 with |N| >= 8 are kept; the yield is recorded. N scores batteries
and is never used to select them.

Search-order version space and selectors
----------------------------------------
V_search is the prefix of programs, in the same shuffled atom-x-reducer order the search
uses, that agree with f on the 8 checks within a 3,200-op budget. DSB ranks U by the
number of distinct outputs across V_search (at most 48 fits used), with random ties.
DSBM is the compute- and composition-matched random battery (same enumeration and
scoring cost, same per-stratum counts as DSB, ranking discarded).
ORACLE is a greedy max-coverage battery over N using U (upper bound; labelled ORACLE).
SHORT / MID / LONG are 16 U inputs from one band; RAND is 16 uniform from U.

Primary endpoint: rejection rate on N (fraction of N rejected by the battery, i.e.
disagreeing with f on at least one battery input), over headroom tasks.

Preregistered hypotheses (headroom sample):
  GATE  >= 480 headroom tasks and mean |N| >= 12
  H1    SHORT rejection == 0 on every task (short inputs cannot reject N, by construction)
  H2    MID > RAND and MID > LONG (p < 0.05, exact paired sign tests)
  H3    DSB > DSBM (p < 0.05)                  <- selection vs matched random
  H4    mean(DSB) >= mean(MID) - 0.05          <- non-inferior to best fixed band
  H5    mean(DSB) >= 0.80 * mean(ORACLE)       <- near the coverage upper bound
Decision:
  SELECTION_ADDS_VALUE  iff GATE,H3,H4,H5
  BAND_EFFECT_ONLY      iff GATE,H2 (and not H3)
  NOT_SUPPORTED         otherwise
If H3 fails, HO-61's mechanism claim is deflated to "include mid probes" and that is the
reported result. If H1 fails, the construction is broken.

Secondary: search-level replay. Scanning V_search in order, the first program not rejected
by the battery is the accepted program; it is wrong if it differs from f on T. This ties
the mechanistic endpoint to the actual acceptance decision and is reported, not gated.

Honesty
-------
Constructed task family over the family-C catalog (not `build_task_c`); one host; one team;
external replications = 0. N and T are oracle-labelled for scoring; selectors see only
checks and U, never T or N. Rejection rate is a mechanistic endpoint. Selection cost is
recorded per row; no cost-competitiveness claim is made.
"""
from __future__ import annotations

import hashlib
import itertools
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
from cain.ho10_power import family_c as fc  # noqa: E402

OUT = REPO / "CAIN42_RSI_HO62_NEARMISS_BATTERY_2026-12-13"
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"

K = 16
BUDGET = 3200
FIT_CAP = 48
N_CHECK = 8
N_T = {"mid": 40, "short": 30, "long": 30}
N_U = {"mid": 40, "short": 40, "long": 40}
BANK = {"mid": 96, "long": 128}
BAND = {"short": (1, 3), "mid": (4, 9), "long": (40, 80)}
STRATA = ("short", "mid", "long")
ALPHA = (-3, -1, 0, 1, 3)
BATTERIES = ("SHORT", "MID", "LONG", "RAND", "DSB", "DSBM", "ORACLE",
             "DSB_MID", "DSB_ML")  # last two exploratory
HEADROOM_MIN_N = 8
N_TASKS = 480
GATE_MEAN_N = 12

SHORT_BANK = [list(t) for t in itertools.product(ALPHA, repeat=1)] + \
             [list(t) for t in itertools.product(ALPHA, repeat=2)] + \
             [list(t) for t in itertools.product(ALPHA, repeat=3)]

# filled before fork
_PROGS = None      # list of dicts: a, r, short_fp, mid(vec), long(vec)
_KEYS = None       # (a, r) -> index
_ATOMS = None      # catalog key order, for an exact shuffled enumeration order
_BY_SFP = None     # short fingerprint -> [program indices]


def _bank(name, seed, n, lo, hi):
    rng = random.Random(seed)
    out, seen = [], set()
    while len(out) < n:
        x = tuple(rng.choice(ALPHA) for _ in range(rng.randint(lo, hi)))
        if x in seen:
            continue
        seen.add(x)
        out.append(list(x))
    return out


MID_BANK = _bank("mid", 620101, BANK["mid"], *BAND["mid"])
LONG_BANK = _bank("long", 620202, BANK["long"], *BAND["long"])


def _out(fn, x):
    try:
        return fn(x)
    except Exception:
        return None


def precompute():
    cat = fc.catalog_c()
    progs, keys = [], {}
    for a in cat:
        for r in REDUCERS:
            fn = _fn(a, r, cat)
            sv = tuple(_out(fn, x) for x in SHORT_BANK)
            mv = tuple(_out(fn, x) for x in MID_BANK)
            lv = tuple(_out(fn, x) for x in LONG_BANK)
            keys[(a, r)] = len(progs)
            progs.append({"a": a, "r": r,
                          "sfp": hashlib.blake2b(repr(sv).encode(), digest_size=16).digest(),
                          "short": sv, "mid": mv, "long": lv})
    by = {}
    for i, p in enumerate(progs):
        by.setdefault(p["sfp"], []).append(i)
    return progs, keys, list(cat.keys()), by


def _score_shuffle(seed):
    atoms = list(_ATOMS)
    rng = random.Random(f"ho62b|order|{seed}")
    rng.shuffle(atoms)
    reds = list(REDUCERS)
    rng.shuffle(reds)
    return atoms, reds


def budgeted_fits(f, check_idx, seed, budget=BUDGET):
    """Programs agreeing with f on the 8 checks, in the search's shuffled order, within budget."""
    atoms, reds = _score_shuffle(seed)
    fl = _PROGS[f]["long"]
    fits, ops = [], 0
    for a in atoms:
        for r in reds:
            if ops >= budget:
                return fits, ops
            p = _PROGS[_KEYS[(a, r)]]
            ok = True
            for j in check_idx:
                ops += 1
                if p["long"][j] != fl[j]:
                    ok = False
                    break
            if ok:
                fits.append(_KEYS[(a, r)])
    return fits, ops


def _vec(pid, stratum):
    return _PROGS[pid][stratum]


def rank_universe(fits, uidxs, f, seed):
    """Disagreement rank of U inputs; uidxs = list of (stratum, bank_index)."""
    rng = random.Random(f"ho62b|rank|{seed}")
    fs = fits if len(fits) <= FIT_CAP else rng.sample(fits, FIT_CAP)
    scored, ops = [], 0
    for stratum, idx in uidxs:
        outs = set()
        for pid in fs:
            ops += 1
            if stratum == "short":
                outs.add(("s", pid))
            else:
                outs.add((stratum, _vec(pid, stratum)[idx]))
        scored.append((len(outs), rng.random(), (stratum, idx)))
    scored.sort(key=lambda z: (-z[0], z[1]))
    return scored, ops


def match_composition(top, uidxs, seed, k=K):
    need = {s: sum(1 for (st_, _i) in top if st_ == s) for s in STRATA}
    rng = random.Random(f"ho62b|match|{seed}")
    by = {s: [u for u in uidxs if u[0] == s] for s in STRATA}
    out = []
    for s in STRATA:
        out += rng.sample(by[s], need[s])
    rng.shuffle(out)
    return out


def rejects(pid, battery, f):
    """Does program pid disagree with f on any battery input? Short inputs never reject."""
    for stratum, idx in battery:
        if _PROGS[pid][stratum][idx] != _PROGS[f][stratum][idx]:
            return True
    return False


def oracle_battery(near, uidxs, f, k=K):
    remaining, chosen, ops = list(near), [], 0
    while len(chosen) < k and remaining:
        best, bx = -1, None
        for u in uidxs:
            stratum, idx = u
            cover = 0
            for pid in remaining:
                ops += 1
                if _PROGS[pid][stratum][idx] != _PROGS[f][stratum][idx]:
                    cover += 1
            if cover > best:
                best, bx = cover, u
        if bx is None or best <= 0:
            break
        chosen.append(bx)
        remaining = [pid for pid in remaining if not rejects(pid, [bx], f)]
    return chosen, ops


def wrong_on_T(pid, T, f):
    for stratum, idx in T:
        if _PROGS[pid][stratum][idx] != _PROGS[f][stratum][idx]:
            return True
    return False


def run_task(args):
    task_id, key = args
    rng = random.Random(f"ho62b|task|{key}")
    f = rng.randrange(len(_PROGS))
    # disjoint index draws from the banks
    chk = rng.sample(range(len(LONG_BANK)), N_CHECK)
    rest_long = [i for i in range(len(LONG_BANK)) if i not in chk]
    rng.shuffle(rest_long)
    T_long = rest_long[:N_T["long"]]
    U_long = rest_long[N_T["long"]:N_T["long"] + N_U["long"]]
    T_mid_i = rng.sample(range(len(MID_BANK)), N_T["mid"] + N_U["mid"])
    T_mid, U_mid = T_mid_i[:N_T["mid"]], T_mid_i[N_T["mid"]:]
    T_short_i = rng.sample(range(len(SHORT_BANK)), N_T["short"] + N_U["short"])
    T_short, U_short = T_short_i[:N_T["short"]], T_short_i[N_T["short"]:]
    T = [("mid", i) for i in T_mid] + [("short", i) for i in T_short] + [("long", i) for i in T_long]
    U = [("mid", i) for i in U_mid] + [("short", i) for i in U_short] + [("long", i) for i in U_long]

    # near-miss set: same short fingerprint, agree on checks, wrong on T
    fl = _PROGS[f]["long"]
    same_short = _BY_SFP[_PROGS[f]["sfp"]]
    near = []
    for pid in same_short:
        if pid == f:
            continue
        p = _PROGS[pid]
        if any(p["long"][j] != fl[j] for j in chk):
            continue
        if wrong_on_T(pid, T, f):
            near.append(pid)

    fits, cops = budgeted_fits(f, chk, key)
    scored, rops = rank_universe(fits, U, f, key)
    top = [u for _c, _r, u in scored[:K]]
    dsb = top
    dsbm = match_composition(top, U, key)
    bats = {
        "SHORT": rng.sample([u for u in U if u[0] == "short"], K),
        "MID": rng.sample([u for u in U if u[0] == "mid"], K),
        "LONG": rng.sample([u for u in U if u[0] == "long"], K),
        "RAND": rng.sample(U, K),
        "DSB": dsb,
        "DSBM": dsbm,
    }
    orc, oops = oracle_battery(near, U, f) if near else ([], 0)
    bats["ORACLE"] = orc
    # exploratory: same disagreement ranking, restricted to a band (uses a length hint)
    mid_only = [u for u in U if u[0] == "mid"]
    ml_only = [u for u in U if u[0] in ("mid", "long")]
    smid, _ = rank_universe(fits, mid_only, f, key)
    sml, _ = rank_universe(fits, ml_only, f, key)
    bats["DSB_MID"] = [u for _c, _r, u in smid[:K]]
    bats["DSB_ML"] = [u for _c, _r, u in sml[:K]]
    selops = {b: K for b in BATTERIES}
    selops["DSB"] = cops + rops + K
    selops["DSBM"] = cops + rops + K
    selops["DSB_MID"] = cops + rops + K
    selops["DSB_ML"] = cops + rops + K
    selops["ORACLE"] = cops + oops + len(orc)

    rows = []
    for arm in BATTERIES:
        bat = bats[arm]
        rej = [rejects(pid, bat, f) for pid in near]
        rate = (sum(rej) / len(rej)) if rej else float("nan")
        # replay: first fit in order not rejected
        acc, wrong = None, 0
        for pid in fits:
            if not rejects(pid, bat, f):
                acc = pid
                wrong = 1 if wrong_on_T(pid, T, f) else 0
                break
        rows.append({
            "task_id": task_id, "arm": arm, "f": f, "n_fits": len(fits),
            "near_n": len(near), "rejection_rate": rate, "n_rejected": sum(rej),
            "battery_size": len(bat),
            "bat_short": sum(1 for s, _i in bat if s == "short"),
            "bat_mid": sum(1 for s, _i in bat if s == "mid"),
            "bat_long": sum(1 for s, _i in bat if s == "long"),
            "select_ops": selops[arm], "wrong_accept_replay": wrong,
            "truth_size": len(T), "checks_size": len(chk),
        })
    return rows


def sign_p(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def pair_rate(by_task, a1, a2):
    b = c = 0
    for v in by_task.values():
        r1, r2 = v[a1]["rejection_rate"], v[a2]["rejection_rate"]
        if r1 > r2:
            b += 1
        elif r1 < r2:
            c += 1
    return {"b": b, "c": c, "p": sign_p(b, c)}


def analyse(rows, scan_stats):
    by_task = {}
    for r in rows:
        by_task.setdefault(r["task_id"], {})[r["arm"]] = r
    head = {k: v for k, v in by_task.items() if v["DSB"]["near_n"] >= HEADROOM_MIN_N}
    def block(sel):
        if not sel:
            return {"n_tasks": 0}
        mean = {a: st.fmean(v[a]["rejection_rate"] for v in sel.values()) for a in BATTERIES}
        selops = {a: st.fmean(v[a]["select_ops"] for v in sel.values()) for a in BATTERIES}
        wr = {a: sum(v[a]["wrong_accept_replay"] for v in sel.values()) for a in BATTERIES}
        return {
            "n_tasks": len(sel), "mean_rejection": mean,
            "mean_near_n": st.fmean(v["DSB"]["near_n"] for v in sel.values()),
            "median_near_n": st.median(v["DSB"]["near_n"] for v in sel.values()),
            "mean_select_ops": selops,
            "ratio_select_vs_short": {a: (selops[a] / selops["SHORT"] if selops["SHORT"] else 0.0)
                                      for a in BATTERIES},
            "replay_wrong_accepts": wr,
            "short_nonzero_tasks": sum(1 for v in sel.values() if v["SHORT"]["rejection_rate"] > 0),
            "unreachable_frac": st.fmean(1 - v["ORACLE"]["rejection_rate"] for v in sel.values()),
            "dsb_composition": {
                "short": st.fmean(v["DSB"]["bat_short"] for v in sel.values()),
                "mid": st.fmean(v["DSB"]["bat_mid"] for v in sel.values()),
                "long": st.fmean(v["DSB"]["bat_long"] for v in sel.values())},
            "pairs": {
                "MID_vs_RAND": pair_rate(sel, "MID", "RAND"),
                "MID_vs_LONG": pair_rate(sel, "MID", "LONG"),
                "DSB_vs_DSBM": pair_rate(sel, "DSB", "DSBM"),
                "DSB_vs_MID": pair_rate(sel, "DSB", "MID"),
                "DSB_vs_ORACLE": pair_rate(sel, "DSB", "ORACLE"),
                "DSBMID_vs_MID": pair_rate(sel, "DSB_MID", "MID"),
                "DSBML_vs_MID": pair_rate(sel, "DSB_ML", "MID"),
            },
        }
    out = {"ALL": block(by_task), "HEADROOM": block(head)}
    H = out["HEADROOM"]
    if not H.get("n_tasks"):
        F = {h: False for h in ("GATE", "H1", "H2", "H3", "H4", "H5")}
    else:
        pr, gr = H["pairs"], H["mean_rejection"]
        F = {
            "GATE": H["n_tasks"] >= N_TASKS and H["mean_near_n"] >= GATE_MEAN_N,
            "H1": H["short_nonzero_tasks"] == 0,
            "H2": pr["MID_vs_RAND"]["p"] < 0.05 and pr["MID_vs_LONG"]["p"] < 0.05,
            "H3": pr["DSB_vs_DSBM"]["p"] < 0.05,
            "H4": gr["DSB"] >= gr["MID"] - 0.05,
            "H5": gr["DSB"] >= 0.80 * gr["ORACLE"],
        }
    if not F["GATE"]:
        v = "HEADROOM_FAILED"
    elif F["H3"] and F["H4"] and F["H5"]:
        v = "SELECTION_ADDS_VALUE"
    elif F["H2"]:
        v = "BAND_EFFECT_ONLY"
    else:
        v = "NOT_SUPPORTED"
    return out, F, v


def make_tasks(seed_base, n_tasks, scan_limit=20000):
    """Frozen scan order: keep the first n_tasks configurations with |N| >= HEADROOM_MIN_N."""
    tasks, scanned = [], 0
    for j in range(scan_limit):
        key = f"{seed_base + j}|0"
        rng = random.Random(f"ho62b|task|{key}")
        f = rng.randrange(len(_PROGS))
        chk = rng.sample(range(len(LONG_BANK)), N_CHECK)
        rest_long = [i for i in range(len(LONG_BANK)) if i not in chk]
        rng.shuffle(rest_long)
        T_long = rest_long[:N_T["long"]]
        T_mid_i = rng.sample(range(len(MID_BANK)), N_T["mid"] + N_U["mid"])
        T_mid = T_mid_i[:N_T["mid"]]
        T_short_i = rng.sample(range(len(SHORT_BANK)), N_T["short"] + N_U["short"])
        T_short = T_short_i[:N_T["short"]]
        T = [("mid", i) for i in T_mid] + [("short", i) for i in T_short] + [("long", i) for i in T_long]
        fl = _PROGS[f]["long"]
        same_short = _BY_SFP[_PROGS[f]["sfp"]]
        n_near = 0
        for pid in same_short:
            if pid == f:
                continue
            p = _PROGS[pid]
            if any(p["long"][j] != fl[j] for j in chk):
                continue
            if wrong_on_T(pid, T, f):
                n_near += 1
        scanned += 1
        if n_near >= HEADROOM_MIN_N:
            tasks.append((len(tasks), key))
            if len(tasks) >= n_tasks:
                break
    return tasks, scanned


def main():
    global _PROGS, _KEYS, _ATOMS, _BY_SFP
    OUT.mkdir(exist_ok=True)
    beacon = get_drand_beacon()
    bb = bytes.fromhex(beacon["randomness"])
    t0 = time.perf_counter()
    _PROGS, _KEYS, _ATOMS, _BY_SFP = precompute()
    pre_s = round(time.perf_counter() - t0, 1)
    print("precompute", len(_PROGS), f"{pre_s}s", flush=True)

    seed_base = int.from_bytes(hashlib.sha256(bb + b"|ho62b|base|").digest()[:4], "big") % 90000 + 68000000
    tasks, scanned = make_tasks(seed_base, N_TASKS)
    print("tasks", len(tasks), "scanned", scanned, "yield", round(len(tasks) / scanned, 3), flush=True)

    pre = {
        "schema": "cain42.rsi_ho62.nearmiss_battery.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-62-NEARMISS-BATTERY",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "On a constructed family where short inputs provably cannot reject the near-miss "
                    "set, does disagreement selection beat fixed-band and matched-random batteries?",
        "motivation": "HO-61's DSB result is bounded by family A being short-sufficient. The "
                      "search-level pilot (phase_ho62a) was underpowered: mean |N| = 0.5 in a "
                      "3,200-op version-space prefix and DSB cost 5.7x-246x. This study constructs "
                      "the short-insufficient regime via a precomputed behaviour table.",
        "construction": {
            "programs": "family C, 996 atoms x 11 reducers = 10,956",
            "banks": {"short": len(SHORT_BANK), "mid": len(MID_BANK), "long": len(LONG_BANK)},
            "checks": "8 LONG inputs (4 train + 4 hidden_eval)",
            "truth": N_T, "universe": N_U, "k": K, "budget": BUDGET, "fit_cap": FIT_CAP,
            "near_miss": "same short fingerprint, agrees on all 8 checks, differs on >=1 truth input",
            "headroom_min_n": HEADROOM_MIN_N,
            "task_scan": f"frozen order from seed base {seed_base}; first {N_TASKS} with |N|>={HEADROOM_MIN_N}",
            "batteries": list(BATTERIES),
            "disjointness": "T, U, checks pairwise disjoint by index; batteries drawn from U"},
        "primary_endpoint": "rejection rate on the near-miss set N; exact paired sign tests over tasks",
        "hypotheses": {
            "GATE": f">= {N_TASKS} tasks and mean |N| >= {GATE_MEAN_N}",
            "H1": "SHORT rejection == 0 on every task",
            "H2": "MID > RAND and MID > LONG (p<0.05)",
            "H3": "DSB > DSBM (p<0.05)",
            "H4": "mean(DSB) >= mean(MID) - 0.05",
            "H5": "mean(DSB) >= 0.80 * mean(ORACLE)"},
        "exploratory": {
            "status": "EXPLORATORY_PILOT_INFORMED_NOT_CONFIRMATORY",
            "E1": "DSB_MID > MID (p<0.05): disagreement ranking given the mid band, vs random mid",
            "E2": "DSB_ML > MID (p<0.05): disagreement ranking given mid+long, vs random mid",
            "note": "DSB_MID/DSB_ML receive a length hint and are not candidate length-blind mechanisms."},
        "pilot_disclosure": {
            "seeds": "62000000+ (disjoint from the confirmatory beacon seed base)",
            "n_tasks": 120, "scanned": 607, "mean_N": 196.8,
            "pilot_rejection": {"SHORT": 0.0, "LONG": 0.227, "RAND": 0.770, "MID": 0.892,
                                "DSB": 0.017, "DSBM": 0.016, "ORACLE": 0.987,
                                "DSB_MID": 0.932, "DSB_ML": 0.939},
            "pilot_note": "The pilot found length-blind DSB collapses to short probes (1.7% rejection) "
                          "while random mid reaches 89.2%, and ranking within the mid band adds ~4 pp. "
                          "The confirmatory run tests this on fresh seeds and 480 tasks; H3 is expected "
                          "to fail and E1/E2 are pilot-informed exploratory tests."},
        "decision": "SELECTION_ADDS_VALUE iff GATE,H3,H4,H5; BAND_EFFECT_ONLY iff GATE,H2; "
                    "else NOT_SUPPORTED. H1 construction check.",
        "prediction": "H1 holds by construction. Pilot-informed: H2 passes, H3 fails because "
                      "length-blind disagreement spends probes on shorts where N agrees by "
                      "construction; E1/E2 test whether the ranking helps once the band is known.",
        "compute_limit": "480 tasks x 7 batteries, all scoring from a precomputed table; "
                         "V_search enumeration 3200 ops/task; selection cost recorded",
        "randomness_beacon": beacon,
        "seed_base": seed_base, "tasks": [t for _i, t in tasks], "scanned": scanned,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho62_nearmiss_battery.py",
            "cain/ho10_power/phase_ho62a_search_endpoint_pilot.py",
            "cain/ho10_power/family_c.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pp = OUT / "RSI_HO62_PREREGISTRATION.json"
    pp.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pp)
    pre_sha = hashlib.sha256(pp.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    jobs = [(i, key) for i, key in tasks]
    chunks = [run_task(j) for j in jobs]
    rows = [r for ch in chunks for r in ch]
    wall = round(time.perf_counter() - t0, 2)
    stats, flags, verdict = analyse(rows, {"scanned": scanned})
    res = {"schema": "cain42.rsi_ho62.nearmiss_battery.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa,
           "precompute_seconds": pre_s, "run_seconds": wall,
           "scanned": scanned, "n_tasks": len(tasks),
           "stats": stats, "flags": flags, "verdict": verdict,
           "external_replications": 0, "raw_rows": rows}
    (OUT / "RSI_HO62_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")
    print("\n=== RSI-HO-62 NEARMISS === wall", wall)
    for name, s in stats.items():
        if not s.get("n_tasks"):
            print(name, "n 0")
            continue
        print(name, "n", s["n_tasks"], "mean|N|", round(s["mean_near_n"], 1),
              "median", s["median_near_n"], "short_nonzero", s["short_nonzero_tasks"],
              "unreachable", round(s["unreachable_frac"], 3))
        print("  rejection", {a: round(v, 3) for a, v in s["mean_rejection"].items()})
        print("  replay_wrong", s["replay_wrong_accepts"])
        print("  pairs", {k: (v["b"], v["c"], f"{v['p']:.3g}") for k, v in s["pairs"].items()})
        print("  ratio_sel", {a: round(v, 1) for a, v in s["ratio_select_vs_short"].items()})
    print("flags", flags, "VERDICT", verdict)


def pilot():
    global _PROGS, _KEYS, _ATOMS, _BY_SFP
    t0 = time.perf_counter()
    _PROGS, _KEYS, _ATOMS, _BY_SFP = precompute()
    print("pilot precompute", round(time.perf_counter() - t0, 1), flush=True)
    tasks, scanned = make_tasks(62000000, 120, scan_limit=4000)
    print("tasks", len(tasks), "scanned", scanned, flush=True)
    t0 = time.perf_counter()
    rows = [r for i, key in tasks for r in run_task((i, key))]
    print("run", round(time.perf_counter() - t0, 1), flush=True)
    stats, flags, verdict = analyse(rows, {"scanned": scanned})
    for name, s in stats.items():
        if not s.get("n_tasks"):
            print(name, "n 0")
            continue
        print(name, "n", s["n_tasks"], "mean|N|", round(s["mean_near_n"], 1),
              "short_nonzero", s["short_nonzero_tasks"], "unreachable", round(s["unreachable_frac"], 3))
        print("  rejection", {a: round(v, 3) for a, v in s["mean_rejection"].items()})
        print("  pairs", {k: (v["b"], v["c"], f"{v['p']:.3g}") for k, v in s["pairs"].items()})
        print("  ratio_sel", {a: round(v, 1) for a, v in s["ratio_select_vs_short"].items()})
    print("flags", flags, "VERDICT", verdict)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "pilot":
        pilot()
    elif len(sys.argv) > 1 and sys.argv[1] == "run":
        main()

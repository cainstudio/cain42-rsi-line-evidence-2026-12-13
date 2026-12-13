"""RSI-HO-59 — is online counterexample harvesting redundant given a static short battery?

HO-53/54/55 credited an *online self-repair* mechanism: the evaluator accumulates its
own counterexamples and gets better at rejecting wrong programs. HO-58 found that a
randomly drawn short-input battery matches or beats a harvested battery, and that the
harvest itself was 78/86 short inputs. That raises a deflationary hypothesis: the
"self-repair" gain is the evaluator rediscovering the short-input prior, not a
distinct repair mechanism.

HO-59 runs the factorial the earlier studies never ran, on fresh seeds, in the same
cold-start wrong-accept regime:

  static battery  in {NONE, SHORT86, LONG86}
  x harvest       in {NO, YES}

  BASE          pool
  ONLINE        pool + own harvest (starts empty)                  [= HO-58 EMPTY]
  SHORT         pool + 86 static family-A short inputs (len 1-3), no harvest
  SHORT_ONLINE  pool + 86 short + own harvest
  LONG          pool + 86 static family-A long inputs (len >= 10), no harvest
  LONG_ONLINE   pool + 86 long + own harvest

Preregistered (THIN primary; exact one-sided sign tests on discordant tasks):
  H1 STATIC_SHORT : SHORT vs BASE   p<0.05 and wrong-accept reduction >= 50 %
  H2 BEATS_HARVEST: SHORT vs ONLINE p<0.05 (static short, no feedback, beats harvest)
  H3 LENGTH_SPEC  : SHORT vs LONG   p<0.05 at equal battery volume
  H4 EXTRA_GAIN   : SHORT_ONLINE vs SHORT p<0.05 (does harvest add anything on top?)
  H5 HARVEST_ANY  : LONG_ONLINE vs LONG  p<0.05 (does harvest help when starved of short?)
Decision:
  STATIC_SHORT_DOMINATES iff H1 and H2 and H3
  PARTIAL                iff H1 only
  NOT_SUPPORTED          otherwise
H4/H5 are reported, not gating.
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

# This host's default forkserver fails with ConnectionResetError; fork is
# semantically equivalent here because every job is a pure function of its args.
mp.set_start_method("fork", force=True)

from cain.meta_evo_v3.phase4_rsi_so2 import get_drand_beacon, tsr_stamp  # noqa: E402
from cain.ho10_power import phase_ho55_fresh_transfer as h55  # noqa: E402
from cain.ho10_power import phase_ho57_headroom_carryover as h57  # noqa: E402

OUT = REPO / "CAIN42_RSI_HO59_STATIC_SHORT_2026-12-13"
STATUS = h55.STATUS
N_STREAMS, STREAM_LEN, BUDGET_A = 32, 12, 3200
REGIMES = {"THIN": 0, "FULL": None}
ARMS = ("BASE", "ONLINE", "SHORT", "SHORT_ONLINE", "LONG", "LONG_ONLINE")
N_STATIC = 86
CAP_PER_TASK, CAP_TOTAL = h55.CAP_PER_TASK, h55.CAP_TOTAL
GATE_MIN_WRONG = 20
HARVESTING = {"ONLINE", "SHORT_ONLINE", "LONG_ONLINE"}
STATIC_OF = {"SHORT": "short", "SHORT_ONLINE": "short", "LONG": "long", "LONG_ONLINE": "long"}


def draw(family, rng, min_len, n):
    """n distinct family-A inputs with len >= min_len from fresh ground draws."""
    out, seen = [], set()
    while len(out) < n:
        for x in family["fresh"](random.Random(rng.getrandbits(64))):
            if len(x) < min_len:
                continue
            t = tuple(x)
            if t in seen:
                continue
            seen.add(t)
            out.append(list(x))
            if len(out) >= n:
                break
    return out


def make_static(kind, rng):
    if kind == "short":
        pool = h55.FAM["A"]["short"]()
        return rng.sample(pool, N_STATIC)
    return draw(h55.FAM["A"], rng, 10, N_STATIC)


def arm_stream(args):
    arm, order, static, budget, pool_k = args
    cat = h55.FAM["A"]["cat"]()
    own, seen, rows = [], set(), []
    static_set = {tuple(x) for x in static}
    for pos, (seed, idx) in enumerate(order):
        task, true_fn, pool, truth = h55._ctx("A", seed, idx)
        if pool_k is not None:
            pool = pool[:pool_k]
        extra = list(static) if arm in STATIC_OF else []
        if arm in HARVESTING:
            extra += own
        inp = list(pool) + extra
        a, ok, viol, ops = h57._run("A", budget, task, inp, true_fn, seed, idx, truth, arm, cat)
        rows.append({"family": "A", "pos": pos, "seed": seed, "idx": idx, "arm": arm,
                     "accepted": a, "true_ok": ok, "ops": ops, "battery_size": len(inp)})
        if arm in HARVESTING:
            for x in viol[:CAP_PER_TASK]:
                t = tuple(x)
                if t in seen or t in static_set or len(own) >= CAP_TOTAL:
                    continue
                seen.add(t)
                own.append(list(x))
    return arm, rows, len(own)


def _job(args):
    regime, sid, arm, order, static = args
    _, rows, own = arm_stream((arm, order, static, BUDGET_A, REGIMES[regime]))
    for r in rows:
        r.update(regime=regime, stream=sid)
    return regime, sid, arm, rows, own


def analyse(rows):
    tv = {(r["regime"], r["stream"], r["pos"], r["arm"]): r for r in rows if r["family"] == "A"}
    keys = sorted({k[:3] for k in tv})
    W = lambda k, a: int(tv[k + (a,)]["accepted"] and not tv[k + (a,)]["true_ok"])
    T = lambda k, a: int(tv[k + (a,)]["true_ok"])
    out = {}
    for reg in REGIMES:
        ks = [k for k in keys if k[0] == reg]

        def pair(a1, a2):
            b = sum(1 for k in ks if W(k, a2) and not W(k, a1))
            c = sum(1 for k in ks if W(k, a1) and not W(k, a2))
            return {"b": b, "c": c, "p_one_sided": h57.sign_test_p(b, c)}

        wrong = {a: sum(W(k, a) for k in ks) for a in ARMS}
        true = {a: sum(T(k, a) for k in ks) for a in ARMS}
        mo = lambda a: st.fmean(tv[k + (a,)]["ops"] for k in ks)
        out[reg] = {"n_tasks": len(ks), "wrong": wrong, "true": true,
                    "short_vs_base": pair("SHORT", "BASE"),
                    "short_vs_online": pair("SHORT", "ONLINE"),
                    "short_vs_long": pair("SHORT", "LONG"),
                    "short_online_vs_short": pair("SHORT_ONLINE", "SHORT"),
                    "long_online_vs_long": pair("LONG_ONLINE", "LONG"),
                    "rel_reduction_vs_base": (1 - wrong["SHORT"] / wrong["BASE"]) if wrong["BASE"] else 0.0,
                    "rel_reduction_vs_online": (1 - wrong["SHORT"] / wrong["ONLINE"]) if wrong["ONLINE"] else 0.0,
                    "ops_ratio_short_over_online": mo("SHORT") / mo("ONLINE") if mo("ONLINE") else 0.0,
                    "ops_ratio_online_over_base": mo("ONLINE") / mo("BASE") if mo("BASE") else 0.0}
    th = out["THIN"]
    F = {"H1": th["short_vs_base"]["p_one_sided"] < 0.05 and th["rel_reduction_vs_base"] >= 0.50,
         "H2": th["short_vs_online"]["p_one_sided"] < 0.05,
         "H3": th["short_vs_long"]["p_one_sided"] < 0.05,
         "H4": th["short_online_vs_short"]["p_one_sided"] < 0.05,
         "H5": th["long_online_vs_long"]["p_one_sided"] < 0.05}
    if not F["H1"]:
        v = "NOT_SUPPORTED"
    elif F["H1"] and F["H2"] and F["H3"]:
        v = "STATIC_SHORT_DOMINATES"
    elif F["H1"]:
        v = "PARTIAL"
    else:
        v = "NOT_SUPPORTED"
    return out, F, v


def main():
    OUT.mkdir(exist_ok=True)
    beacon = get_drand_beacon()
    bb = bytes.fromhex(beacon["randomness"])

    def seed_draw(tag, base, n):
        s, i = [], 0
        while len(s) < n:
            v = int.from_bytes(hashlib.sha256(bb + f"|ho59|{tag}|".encode() + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + base
            if v not in s:
                s.append(v)
            i += 1
        return s
    seeds_a = seed_draw("A", 64000000, 2 * N_STREAMS)
    rng_short = random.Random(int.from_bytes(hashlib.sha256(bb + b"|ho59|short|").digest()[:8], "big"))
    rng_long = random.Random(int.from_bytes(hashlib.sha256(bb + b"|ho59|long|").digest()[:8], "big"))
    short86 = make_static("short", rng_short)
    long86 = make_static("long", rng_long)

    streams = {sid: [(seeds_a[2 * sid + j // 6], j % 6) for j in range(STREAM_LEN)]
               for sid in range(N_STREAMS)}
    statics = {"short": short86, "long": long86}
    pre = {
        "schema": "cain42.rsi_ho59.static_short.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-59-STATIC-SHORT",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Is online counterexample harvesting redundant given a static short battery?",
        "motivation": "HO-58: 78/86 harvested inputs were short; a random short battery matched/beat "
                      "the harvest. HO-53/54/55 credited an online self-repair mechanism.",
        "design": {"A_streams": N_STREAMS, "stream_length": STREAM_LEN, "budget_A": BUDGET_A,
                   "regimes": {"THIN": "pool_k=0", "FULL": "full per-task probe pool"},
                   "arms": list(ARMS), "n_static": N_STATIC,
                   "static_short": "86 distinct A short inputs (length 1-3, alphabet 5)",
                   "static_long": "86 distinct A ground inputs (length >= 10)",
                   "harvest": "own counterexamples, dedup vs static, cap 40/task, 800 total"},
        "seeds": {"A": seeds_a},
        "static_batteries": {"short": short86, "long": long86},
        "primary_endpoint": "THIN wrong-accept count; exact one-sided sign test on discordant tasks",
        "hypotheses": {
            "H1": "SHORT vs BASE p<0.05 and reduction >= 50%",
            "H2": "SHORT vs ONLINE p<0.05 (static short with no feedback beats harvest)",
            "H3": "SHORT vs LONG p<0.05 at equal battery volume",
            "H4": "SHORT_ONLINE vs SHORT p<0.05 (harvest adds on top of static short)",
            "H5": "LONG_ONLINE vs LONG p<0.05 (harvest helps when starved of short)"},
        "decision": "STATIC_SHORT_DOMINATES iff H1,H2,H3; PARTIAL iff H1 only; else NOT_SUPPORTED. "
                    "H4/H5 reported, not gating.",
        "prediction": "H1,H2,H3 pass; H4 does not (floor). The harvest's apparent repair gain is "
                      "the short-input prior, so a static 86-input short battery should dominate a "
                      "dynamic harvest of up to 800 inputs at lower cost.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho59_static_short.py",
            "cain/ho10_power/phase_ho57_headroom_carryover.py",
            "cain/ho10_power/phase_ho55_fresh_transfer.py", "cain/ho10_power/family_a.py",
            "cain/ho10_power/phase_ho47_calibration_transfer.py", "cain/meta_evo_v9/atom_dsl.py")},
    }
    pp = OUT / "RSI_HO59_PREREGISTRATION.json"
    pp.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pp)
    pre_sha = hashlib.sha256(pp.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, "short", len(short86), "long", len(long86), flush=True)

    t0 = time.perf_counter()
    jobs = [(reg, sid, a, streams[sid], statics.get(STATIC_OF.get(a), []))
            for reg in REGIMES for sid in range(N_STREAMS) for a in ARMS]
    with ProcessPoolExecutor(7) as ex:
        outs = list(ex.map(_job, jobs))
    wall = round(time.perf_counter() - t0, 2)
    rows = []
    for *_, r, _n in outs:
        rows += r
    stats, flags, verdict = analyse(rows)
    res = {"schema": "cain42.rsi_ho59.static_short.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "static_sizes": {"short": len(short86), "long": len(long86)},
           "static_lengths": {"short": sorted({len(x) for x in short86}),
                              "long": sorted({len(x) for x in long86})},
           "stats": stats, "flags": flags, "verdict": verdict,
           "external_replications": 0, "raw_rows": rows}
    (OUT / "RSI_HO59_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")
    print("\n=== RSI-HO-59 === wall", wall)
    for reg, s in stats.items():
        print(reg, json.dumps(s))
    print("flags", flags, "VERDICT", verdict)


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "run":
    main()

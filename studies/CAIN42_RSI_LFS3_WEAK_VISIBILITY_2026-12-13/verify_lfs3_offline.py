#!/usr/bin/env python3
"""Zero-CAIN-import verifier for RSI-LFS-3 (weak visibility / selection headroom).

Recomputes every statistic from raw rows, all exact paired sign tests, the flags and
the preregistered verdict; checks the token, frozen code hashes, beacon order, protected
set size, battery starts and ONLINE/RAND_LONG volume matching; and re-derives the
post-hoc length-matched control's comparison from its raw rows.

Exit 0 = VERIFIED, exit 1 = FAILED.
"""
import hashlib
import json
import math
import pathlib
import statistics as st
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
ARMS = ("BASE", "STATIC_SHORT", "ONLINE", "RAND_LONG")
N, GATE = 192, 40


def fail(m):
    print("FAIL:", m)
    print("LFS3 VERIFY FAILED")
    raise SystemExit(1)


def sp(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def pair(tv, ks, a1, a2):
    b = sum(1 for k in ks if tv[(k, a2)]["P_wrong"] and not tv[(k, a1)]["P_wrong"])
    c = sum(1 for k in ks if tv[(k, a1)]["P_wrong"] and not tv[(k, a2)]["P_wrong"])
    return {"b": b, "c": c, "p_one_sided": sp(b, c)}


def main():
    pre_b = (HERE / "RSI_LFS3_PREREGISTRATION.json").read_bytes()
    pre = json.loads(pre_b)
    res = json.loads((HERE / "RSI_LFS3_RESULTS.json").read_text())
    if hashlib.sha256(pre_b).hexdigest() != res["prereg_sha256"]:
        fail("prereg sha")
    v = subprocess.run(["openssl", "ts", "-verify", "-data",
                        str(HERE / "RSI_LFS3_PREREGISTRATION.json"),
                        "-in", str(HERE / "RSI_LFS3_PREREGISTRATION.tsr"),
                        "-CAfile", "/etc/ssl/certs/ca-certificates.crt"],
                       capture_output=True, text=True)
    if "Verification: OK" not in (v.stdout + v.stderr):
        fail("RFC-3161 token")
    if res["status_line"] != STATUS or pre["status_line"] != STATUS:
        fail("status")
    for rel, want in pre["code_hashes"].items():
        if hashlib.sha256((REPO / rel).read_bytes()).hexdigest() != want:
            fail("code hash " + rel)

    order = [(s, k) for s in pre["seeds"] for k in range(6)][:N]
    rows = res["raw_rows"]
    tv = {(r["pos"], r["arm"]): r for r in rows}
    if len(tv) != N * len(ARMS):
        fail("row count")
    for pos in range(N):
        for a in ARMS:
            r = tv[(pos, a)]
            if (r["seed"], r["idx"]) != order[pos]:
                fail("order")
            if r["P_size"] != 60:
                fail("P size")
        if tv[(pos, "ONLINE")]["battery_size"] != tv[(pos, "RAND_LONG")]["battery_size"]:
            fail("volume match")
    if tv[(0, "BASE")]["battery_size"] != 0 or tv[(0, "ONLINE")]["battery_size"] != 0:
        fail("cold start")
    if tv[(0, "STATIC_SHORT")]["battery_size"] != 155:
        fail("static size")

    ks = list(range(N))
    wrong = {a: sum(tv[(k, a)]["P_wrong"] for k in ks) for a in ARMS}
    ops = {a: st.fmean(tv[(k, a)]["ops"] for k in ks) for a in ARMS}
    sb = pair(tv, ks, "STATIC_SHORT", "BASE")
    os_ = pair(tv, ks, "ONLINE", "STATIC_SHORT")
    orr = pair(tv, ks, "ONLINE", "RAND_LONG")
    ob = pair(tv, ks, "ONLINE", "BASE")
    rel_sb = 1 - wrong["STATIC_SHORT"] / wrong["BASE"]
    rel_os = 1 - wrong["ONLINE"] / wrong["STATIC_SHORT"]
    opsr = ops["ONLINE"] / ops["BASE"]
    s = res["stats"]
    if s["P_wrong"] != wrong:
        fail("P_wrong counts")
    for kk, mine in (("STATIC_vs_BASE", sb), ("ONLINE_vs_STATIC", os_),
                     ("ONLINE_vs_RAND", orr), ("ONLINE_vs_BASE", ob)):
        if s[kk] != mine:
            fail("pair " + kk)
    if abs(s["rel_STATIC_vs_BASE"] - rel_sb) > 1e-9 or abs(s["rel_ONLINE_vs_STATIC"] - rel_os) > 1e-9:
        fail("relative reductions")
    if abs(s["ops_ratio"] - opsr) > 1e-9:
        fail("ops ratio")

    F = {"GATE": wrong["BASE"] >= GATE,
         "H1": sb["p_one_sided"] < 0.05 and rel_sb >= 0.25,
         "H2": os_["p_one_sided"] < 0.05 and rel_os >= 0.25,
         "H3": orr["p_one_sided"] < 0.05,
         "H4": opsr <= 3.0}
    vd = ("HEADROOM_FAILED" if not F["GATE"] else "SELECTION_ADDS_VALUE" if F["H2"] and F["H3"]
          else "COVERAGE_SUFFICES_WEAK_VISIBILITY" if F["H1"] else "MIXED")
    if res["flags"] != F or res["verdict"] != vd:
        fail(f"flags/verdict {res['flags']} {F} {res['verdict']} {vd}")
    if res["external_replications"] != 0:
        fail("external claim")

    print(f"P_wrong {wrong}; P_true " +
          ", ".join(f"{a}={st.fmean(tv[(k,a)]['P_true'] for k in ks):.4f}" for a in ARMS))
    print(f"STATIC vs BASE   b={sb['b']} c={sb['c']} p={sb['p_one_sided']:.3g} rel={rel_sb:.3f}")
    print(f"ONLINE vs STATIC b={os_['b']} c={os_['c']} p={os_['p_one_sided']:.3g} rel={rel_os:.3f}")
    print(f"ONLINE vs RAND   b={orr['b']} c={orr['c']} p={orr['p_one_sided']:.3g}")
    print(f"ops ratio {opsr:.4f}")

    ex = json.loads((HERE / "RSI_LFS3_EXPLORATORY_LENGTH_CONTROL.json").read_text())
    if ex["label"] != "EXPLORATORY_POST_HOC_NOT_PREREGISTERED":
        fail("exploratory label")
    exr = {r["pos"]: r for r in ex["raw_rows"]}
    if len(exr) != N:
        fail("exploratory rows")
    for pos in range(N):
        if exr[pos]["battery_size"] != tv[(pos, "ONLINE")]["battery_size"]:
            fail("length control volume")
    if not ex["volume_matched_exactly"]:
        fail("length control flag")
    allr = dict(tv)
    allr.update({(r["pos"], "LEN_MATCHED"): r for r in ex["raw_rows"]})
    ol = pair(allr, ks, "ONLINE", "LEN_MATCHED")
    if ex["online_vs_len_matched"] != ol:
        fail("exploratory pair")
    lwrong = sum(exr[k]["P_wrong"] for k in ks)
    if ex["P_wrong"]["LEN_MATCHED"] != lwrong:
        fail("exploratory count")
    print(f"EXPLORATORY LEN_MATCHED P_wrong {lwrong}; ONLINE vs LEN_MATCHED "
          f"b={ol['b']} c={ol['c']} p={ol['p_one_sided']:.3g}; fallbacks {ex['length_fallback_items']}")
    print("flags", F, "verdict", vd)
    print("LFS3 VERIFIED")
    return 0


if __name__ == "__main__":
    sys.exit(main())

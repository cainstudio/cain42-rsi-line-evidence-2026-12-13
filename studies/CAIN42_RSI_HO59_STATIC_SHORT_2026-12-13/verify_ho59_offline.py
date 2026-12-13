#!/usr/bin/env python3
"""Zero-CAIN-import verifier for RSI-HO-59 (static short battery vs online harvest).

Recomputes every regime statistic, exact sign tests, flags and the verdict from the raw
rows, and checks the design invariants that make the comparison valid:
  * prereg hash, status line, hypothesis set;
  * stream order and task seeds;
  * static batteries: 86 distinct, short all len 1-3, long all len >= 10;
  * battery start volumes for all six arms;
  * no true_ok without an accept.
Exit 0 = VERIFIED, exit 1 = FAILED.
"""
import hashlib
import json
import math
import pathlib
import statistics as st
import sys

HERE = pathlib.Path(__file__).resolve().parent
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
ARMS = ("BASE", "ONLINE", "SHORT", "SHORT_ONLINE", "LONG", "LONG_ONLINE")
STATIC_ARMS = ("SHORT", "SHORT_ONLINE", "LONG", "LONG_ONLINE")
FLAG_KEYS = {"H1", "H2", "H3", "H4", "H5"}


def fail(m):
    print("FAIL:", m)
    print("HO59 VERIFY FAILED")
    return 1


def sp(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def main():
    res = json.loads((HERE / "RSI_HO59_RESULTS.json").read_text())
    pb = (HERE / "RSI_HO59_PREREGISTRATION.json").read_bytes()
    pre = json.loads(pb)
    if hashlib.sha256(pb).hexdigest() != res["prereg_sha256"]:
        return fail("prereg sha")
    if res["status_line"] != STATUS or pre["status_line"] != STATUS:
        return fail("status")
    if set(pre["hypotheses"]) != FLAG_KEYS:
        return fail("hypotheses")
    d = pre["design"]
    S, L = d["A_streams"], d["stream_length"]
    A = pre["seeds"]["A"]
    if d["arms"] != list(ARMS):
        return fail("arm list")

    # ---- static battery invariants ----------------------------------------
    sh = pre["static_batteries"]["short"]
    lo = pre["static_batteries"]["long"]
    if res["static_sizes"] != {"short": len(sh), "long": len(lo)}:
        return fail("static size record")
    if len(sh) != d["n_static"] or len(lo) != d["n_static"]:
        return fail("static battery size != n_static")
    if any(not (1 <= len(x) <= 3) for x in sh):
        return fail("short battery has an input outside length 1-3")
    if any(len(x) < 10 for x in lo):
        return fail("long battery has an input shorter than 10")
    if len({tuple(x) for x in sh}) != len(sh) or len({tuple(x) for x in lo}) != len(lo):
        return fail("static battery has duplicates")

    # ---- raw rows ----------------------------------------------------------
    tv = {(r["regime"], r["stream"], r["pos"], r["arm"]): r
          for r in res["raw_rows"] if r["family"] == "A"}
    if len(tv) != 2 * S * L * len(ARMS):
        return fail(f"row count {len(tv)} != {2 * S * L * len(ARMS)}")
    for reg in ("THIN", "FULL"):
        for sid in range(S):
            for p in range(L):
                exp = (A[2 * sid + p // 6], p % 6)
                for a in ARMS:
                    r = tv[(reg, sid, p, a)]
                    if (r["seed"], r["idx"]) != exp:
                        return fail("stream order")
                    if r["true_ok"] and not r["accepted"]:
                        return fail("true_ok without accept")
            b0 = tv[(reg, sid, 0, "BASE")]["battery_size"]
            if tv[(reg, sid, 0, "ONLINE")]["battery_size"] != b0:
                return fail("ONLINE should start empty")
            for a in STATIC_ARMS:
                if tv[(reg, sid, 0, a)]["battery_size"] != b0 + d["n_static"]:
                    return fail(f"{a} start volume")

    # ---- statistics --------------------------------------------------------
    W = lambda k, a: int(tv[k + (a,)]["accepted"] and not tv[k + (a,)]["true_ok"])
    T = lambda k, a: int(tv[k + (a,)]["true_ok"])
    out = {}
    for reg in ("THIN", "FULL"):
        ks = [(reg, s, p) for s in range(S) for p in range(L)]
        w = {a: sum(W(k, a) for k in ks) for a in ARMS}
        t = {a: sum(T(k, a) for k in ks) for a in ARMS}

        def pair(a1, a2):
            b = sum(1 for k in ks if W(k, a2) and not W(k, a1))
            c = sum(1 for k in ks if W(k, a1) and not W(k, a2))
            return b, c, sp(b, c)

        mo = lambda a: st.fmean(tv[k + (a,)]["ops"] for k in ks)
        out[reg] = dict(w=w, t=t,
                        sb=pair("SHORT", "BASE"), so=pair("SHORT", "ONLINE"),
                        sl=pair("SHORT", "LONG"), sos=pair("SHORT_ONLINE", "SHORT"),
                        lol=pair("LONG_ONLINE", "LONG"),
                        relb=1 - w["SHORT"] / w["BASE"] if w["BASE"] else 0.0,
                        relo=1 - w["SHORT"] / w["ONLINE"] if w["ONLINE"] else 0.0,
                        ops_s_o=mo("SHORT") / mo("ONLINE") if mo("ONLINE") else 0.0)
        s = res["stats"][reg]
        if s["wrong"] != w or s["true"] != t:
            return fail("counts " + reg)
        for key, ref in (("short_vs_base", "sb"), ("short_vs_online", "so"),
                         ("short_vs_long", "sl"), ("short_online_vs_short", "sos"),
                         ("long_online_vs_long", "lol")):
            if [s[key][x] for x in ("b", "c")] != list(out[reg][ref][:2]):
                return fail(f"pair {key} {reg}")

    th, fu = out["THIN"], out["FULL"]
    F = {"H1": th["sb"][2] < 0.05 and th["relb"] >= 0.50,
         "H2": th["so"][2] < 0.05,
         "H3": th["sl"][2] < 0.05,
         "H4": th["sos"][2] < 0.05,
         "H5": th["lol"][2] < 0.05}
    v = ("NOT_SUPPORTED" if not F["H1"] else
         "STATIC_SHORT_DOMINATES" if (F["H1"] and F["H2"] and F["H3"]) else "PARTIAL")
    if res["flags"] != F or res["verdict"] != v:
        return fail("flags/verdict")
    if res["external_replications"] != 0:
        return fail("external replication claim")

    for reg in ("THIN", "FULL"):
        o = out[reg]
        print(f"{reg}: wrong {o['w']}  "
              f"SHORT<BASE b={o['sb'][0]} c={o['sb'][1]} p={o['sb'][2]:.3g}  "
              f"SHORT<ONLINE b={o['so'][0]} c={o['so'][1]} p={o['so'][2]:.3g}  "
              f"SHORT<LONG b={o['sl'][0]} c={o['sl'][1]} p={o['sl'][2]:.3g}  "
              f"SO<SHORT b={o['sos'][0]} c={o['sos'][1]}  "
              f"LONG+ON<LONG b={o['lol'][0]} c={o['lol'][1]}")
    print("flags", F, "verdict", v)
    print("HO59 VERIFIED")
    return 0


sys.exit(main())

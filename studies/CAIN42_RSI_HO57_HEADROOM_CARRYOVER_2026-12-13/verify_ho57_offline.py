#!/usr/bin/env python3
"""Zero-CAIN-import verifier for RSI-HO-57 (headroom-gated carry-over).
Recomputes every regime statistic, the exact sign tests, all flags and the verdict
from the raw rows; checks prereg hash, seeds, stream order, arm starts and carry volume.
Exit 0 = VERIFIED, exit 1 = FAILED."""
import hashlib, json, math, pathlib, statistics as st, sys
HERE = pathlib.Path(__file__).resolve().parent
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
ARMS = ("BASE", "EMPTY", "CARRY", "CARRY_RAND")
def fail(m): print("FAIL:", m); print("HO57 VERIFY FAILED"); return 1
def sp(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n
def main():
    res = json.loads((HERE/"RSI_HO57_RESULTS.json").read_text())
    pb = (HERE/"RSI_HO57_PREREGISTRATION.json").read_bytes(); pre = json.loads(pb)
    if hashlib.sha256(pb).hexdigest() != res["prereg_sha256"]: return fail("prereg sha")
    if res["status_line"] != STATUS or pre["status_line"] != STATUS: return fail("status")
    if set(pre["hypotheses"]) != {"GATE","P1","P2","P3","P4","G1"}: return fail("hypotheses")
    d = pre["design"]; S, L = d["A_streams"], d["stream_length"]; A = pre["seeds"]["A"]
    tv = {(r["regime"], r["stream"], r["pos"], r["arm"]): r for r in res["raw_rows"] if r["family"] == "A"}
    if len(tv) != 2 * S * L * 4: return fail("row count")
    for reg in ("THIN", "FULL"):
        for sid in range(S):
            for p in range(L):
                exp = (A[2*sid + p//6], p % 6)
                for a in ARMS:
                    r = tv[(reg, sid, p, a)]
                    if (r["seed"], r["idx"]) != exp: return fail("order")
                    if r["true_ok"] and not r["accepted"]: return fail("true w/o accept")
            b0 = tv[(reg, sid, 0, "BASE")]["battery_size"]
            if tv[(reg, sid, 0, "EMPTY")]["battery_size"] != b0: return fail("empty start")
            if tv[(reg, sid, 0, "CARRY")]["battery_size"] != b0 + res["H_B_size"]: return fail("carry start")
            if tv[(reg, sid, 0, "CARRY_RAND")]["battery_size"] != b0 + res["H_B_size"]: return fail("rand volume")
    W = lambda k, a: int(tv[k+(a,)]["accepted"] and not tv[k+(a,)]["true_ok"])
    T = lambda k, a: int(tv[k+(a,)]["true_ok"])
    out = {}
    for reg in ("THIN", "FULL"):
        ks = [(reg, s, p) for s in range(S) for p in range(L)]
        w = {a: sum(W(k, a) for k in ks) for a in ARMS}; t = {a: sum(T(k, a) for k in ks) for a in ARMS}
        def pair(a1, a2):
            b = sum(1 for k in ks if W(k, a2) and not W(k, a1)); c = sum(1 for k in ks if W(k, a1) and not W(k, a2))
            return b, c, sp(b, c)
        mo = lambda a: st.fmean(tv[k+(a,)]["ops"] for k in ks)
        out[reg] = dict(w=w, t=t, ce=pair("CARRY","EMPTY"), cr=pair("CARRY","CARRY_RAND"),
                        rel=1 - w["CARRY"]/w["EMPTY"] if w["EMPTY"] else 0, td=(t["CARRY"]-t["EMPTY"])/len(ks),
                        ops=mo("CARRY")/mo("BASE"))
        s = res["stats"][reg]
        if s["wrong"] != w or s["true"] != t: return fail("counts " + reg)
        if [s["carry_vs_empty"][x] for x in ("b","c")] != list(out[reg]["ce"][:2]): return fail("pair ce")
        if [s["carry_vs_rand"][x] for x in ("b","c")] != list(out[reg]["cr"][:2]): return fail("pair cr")
    th, fu = out["THIN"], out["FULL"]
    F = {"GATE": th["w"]["EMPTY"] >= 20,
         "P1": th["ce"][2] < 0.05 and th["rel"] >= 0.25, "P2": th["cr"][2] < 0.05,
         "P3": th["td"] >= -0.02, "P4": th["ops"] <= 3.0,
         "G1": fu["ce"][2] < 0.05 and fu["w"]["CARRY"] < fu["w"]["EMPTY"]}
    v = "HEADROOM_FAILED" if not F["GATE"] else ("CARRYOVER_SUPPORTED" if F["P1"] and F["P3"] and F["P4"] else "CARRYOVER_NOT_SUPPORTED")
    if res["flags"] != F or res["verdict"] != v: return fail("flags/verdict")
    for reg in ("THIN","FULL"):
        o = out[reg]; print(f"{reg}: wrong {o['w']}  CARRY<EMPTY b={o['ce'][0]} c={o['ce'][1]} p={o['ce'][2]:.3g}  CARRY<RAND b={o['cr'][0]} c={o['cr'][1]} p={o['cr'][2]:.3g}")
    print("flags", F, "verdict", v); print("HO57 VERIFIED"); return 0
sys.exit(main())

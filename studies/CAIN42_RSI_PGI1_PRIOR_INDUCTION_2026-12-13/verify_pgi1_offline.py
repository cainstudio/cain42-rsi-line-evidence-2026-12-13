#!/usr/bin/env python3
"""Zero-CAIN-import verifier for RSI-PGI-1 (battery-generator induction).
Recomputes every P_wrong count, exact sign test, the Holm step-down, G4 and the verdict
from raw rows; checks the prereg hash, task grid, battery sizes, protected-set disjointness,
and that each generated battery respects its generator's support (lengths/values drawn
from the harvest for LEARNED, uniform ranges for UNIFORM, length<=3 for DESIGNED).
Exit 0 = VERIFIED, 1 = FAILED."""
import hashlib, json, math, pathlib, sys
HERE = pathlib.Path(__file__).resolve().parent
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
ARMS = ("EMPTY","GEN_LEARNED","GEN_RANDPOOL","GEN_UNIFORM","DESIGNED_SHORT","GEN_LEN_ONLY","GEN_VAL_ONLY")
def fail(m): print("FAIL:", m); print("PGI1 VERIFY FAILED"); return 1
def sp(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n+1)) / 2**n
def main():
    res = json.loads((HERE/"RSI_PGI1_RESULTS.json").read_text())
    pb = (HERE/"RSI_PGI1_PREREGISTRATION.json").read_bytes(); pre = json.loads(pb)
    if hashlib.sha256(pb).hexdigest() != res["prereg_sha256"]: return fail("prereg sha")
    if res["status_line"] != STATUS or res.get("model_calls") != 0: return fail("status/model calls")
    hl = {len(x) for x in res["harvest"]}; hv = {v for x in res["harvest"] for v in x}
    for f, bysize in res["batteries"].items():
        for N, b in bysize.items():
            N = int(N)
            for a in ARMS:
                if len(b[a]) != (0 if a == "EMPTY" else N): return fail(f"size {f} {N} {a}")
            if any(len(x) not in hl or any(v not in hv for v in x) for x in b["GEN_LEARNED"]): return fail("learned support")
            if any(len(x) not in hl or any(not -10 <= v <= 10 for v in x) for x in b["GEN_LEN_ONLY"]): return fail("lenonly support")
            if any(not 1 <= len(x) <= 60 or any(v not in hv for v in x) for x in b["GEN_VAL_ONLY"]): return fail("valonly support")
            if any(not 1 <= len(x) <= 60 or any(not -10 <= v <= 10 for v in x) for x in b["GEN_UNIFORM"]): return fail("uniform support")
            if any(len(x) > 3 for x in b["DESIGNED_SHORT"]): return fail("designed support")
    rows = res["raw_rows"]
    if any(r["P_overlap"] != 0 for r in rows): return fail("protected set overlaps a battery")
    grid = {(f, s, k) for f in ("A","C") for s in pre["seeds"][f] for k in range(6)}
    out = {}
    for N in (16, 8):
        R = [r for r in rows if r["size"] == N]
        tv = {(r["family"], r["seed"], r["idx"], r["arm"]): r for r in R}
        if {k[:3] for k in tv} != grid or len(tv) != len(grid) * len(ARMS): return fail("grid")
        if any(r["P_ok"] and not r["accepted"] for r in R): return fail("ok w/o accept")
        W = lambda k, a: int(tv[k+(a,)]["P_wrong"])
        def block(ks):
            pr = lambda a1, a2: (sum(1 for k in ks if W(k,a2) and not W(k,a1)), sum(1 for k in ks if W(k,a1) and not W(k,a2)))
            return {"w": {a: sum(W(k,a) for k in ks) for a in ARMS}, "LE": pr("GEN_LEARNED","EMPTY"),
                    "LR": pr("GEN_LEARNED","GEN_RANDPOOL"), "LU": pr("GEN_LEARNED","GEN_UNIFORM"),
                    "DL": pr("DESIGNED_SHORT","GEN_LEARNED")}
        out[N] = {"A": block(sorted(k for k in grid if k[0]=="A")), "C": block(sorted(k for k in grid if k[0]=="C")),
                  "POOLED": block(sorted(grid))}
        for nm, o in out[N].items():
            s = res["stats"][str(N)][nm]
            if s["P_wrong"] != o["w"]: return fail(f"P_wrong {N} {nm}")
            for key, f in (("LE","learned_vs_empty"),("LR","learned_vs_randpool"),("LU","learned_vs_uniform"),("DL","designed_vs_learned")):
                if (s[f]["b"], s[f]["c"]) != o[key]: return fail(f"pair {N} {nm} {f}")
    P = out[16]["POOLED"]
    ps = sorted([("G1", sp(*P["LE"])), ("G2", sp(*P["LR"])), ("G3", sp(*P["LU"]))], key=lambda t: t[1])
    F, alive = {}, True
    for i, (g, p) in enumerate(ps):
        alive = alive and p < 0.05 / (3 - i); F[g] = alive
    F = {"GATE": P["w"]["EMPTY"] >= 20, **F, "G4": P["w"]["GEN_LEARNED"] <= P["w"]["DESIGNED_SHORT"] + 5}
    v = ("HEADROOM_FAILED" if not F["GATE"] else
         ("PRIOR_INDUCED_AND_DESIGNER_REDISCOVERED" if F["G4"] else "PRIOR_INDUCED") if F["G1"] and F["G2"] and F["G3"]
         else "PRIOR_NOT_INDUCED")
    if res["flags"] != F or res["verdict"] != v: return fail("flags/verdict")
    for N in (16, 8):
        o = out[N]["POOLED"]
        print(f"N={N} pooled P_wrong {o['w']}  L<E {o['LE']} p={sp(*o['LE']):.3g}  L<R {o['LR']} p={sp(*o['LR']):.3g}  L<U {o['LU']} p={sp(*o['LU']):.3g}  D<L {o['DL']} p={sp(*o['DL']):.3g}")
    print("harvest: n", len(res["harvest"]), "lengths<=3", sum(len(x) <= 3 for x in res["harvest"]), "max|v|", max(abs(v) for v in hv))
    print("flags", F, "verdict", v); print("PGI1 VERIFIED"); return 0
sys.exit(main())

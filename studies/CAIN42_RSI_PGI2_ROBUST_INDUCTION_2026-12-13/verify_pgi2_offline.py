#!/usr/bin/env python3
"""Zero-CAIN-import verifier for RSI-PGI-2 (robust length-prior induction, 4 harvests).
Recomputes P_wrong counts, exact sign tests, Holm, H4 margin, the per-harvest robustness
count R and the verdict from raw rows; checks prereg hash, task grid, protected-set
disjointness and each battery's generator support. Exit 0 = VERIFIED, 1 = FAILED."""
import hashlib, json, math, pathlib, sys
HERE = pathlib.Path(__file__).resolve().parent
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
ARMS = ("EMPTY","LEN","LEN_RANDPOOL","CLIPPED","UNIFORM","DESIGNED")
def fail(m): print("FAIL:", m); print("PGI2 VERIFY FAILED"); return 1
def sp(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n+1)) / 2**n
def main():
    res = json.loads((HERE/"RSI_PGI2_RESULTS.json").read_text())
    pb = (HERE/"RSI_PGI2_PREREGISTRATION.json").read_bytes(); pre = json.loads(pb)
    if hashlib.sha256(pb).hexdigest() != res["prereg_sha256"]: return fail("prereg sha")
    if res["status_line"] != STATUS or res.get("model_calls") != 0: return fail("status")
    H = pre["design"]["harvests"]
    for key, bysize in res["batteries"].items():
        h = int(key.split("|")[0]); hv = res["harvests"][h]
        hl = {len(x) for x in hv} or {1}
        for N, b in bysize.items():
            N = int(N)
            for a in ARMS:
                if len(b[a]) != (0 if a == "EMPTY" else N): return fail(f"size {key} {N} {a}")
            if any(len(x) not in hl or any(not -10 <= v <= 10 for v in x) for x in b["LEN"]): return fail("LEN support")
            if any(len(x) not in hl or any(abs(v) > 10 for v in x) for x in b["CLIPPED"]): return fail("CLIPPED support")
            if any(not 1 <= len(x) <= 60 or any(not -10 <= v <= 10 for v in x) for x in b["UNIFORM"]): return fail("UNIFORM support")
            if any(len(x) > 3 for x in b["DESIGNED"]): return fail("DESIGNED support")
    rows = res["raw_rows"]
    if any(r["P_overlap"] != 0 for r in rows): return fail("protected overlap")
    grid = {(h, f, s, k) for h in range(H) for f in ("A","C") for s in pre["seeds"][f"{f}{h}"] for k in range(6)}
    out = {}
    for N in (8, 16):
        tv = {(r["harvest"], r["family"], r["seed"], r["idx"], r["arm"]): r for r in rows if r["size"] == N}
        if {k[:4] for k in tv} != grid or len(tv) != len(grid)*len(ARMS): return fail("grid")
        W = lambda k, a: int(tv[k+(a,)]["P_wrong"])
        def block(ks):
            pr = lambda a1, a2: (sum(1 for k in ks if W(k,a2) and not W(k,a1)), sum(1 for k in ks if W(k,a1) and not W(k,a2)))
            return {"w": {a: sum(W(k,a) for k in ks) for a in ARMS}, "LU": pr("LEN","UNIFORM"),
                    "LR": pr("LEN","LEN_RANDPOOL"), "CU": pr("CLIPPED","UNIFORM")}
        blk = {"POOLED": block(sorted(grid))}
        for h in range(H): blk[f"H{h}"] = block(sorted(k for k in grid if k[0] == h))
        for f in ("A","C"): blk[f] = block(sorted(k for k in grid if k[1] == f))
        for nm, o in blk.items():
            s = res["stats"][str(N)][nm]
            if s["P_wrong"] != o["w"]: return fail(f"counts {N} {nm}")
            for key, f in (("LU","len_vs_uniform"),("LR","len_vs_lenrandpool"),("CU","clipped_vs_uniform")):
                if (s[f]["b"], s[f]["c"]) != o[key]: return fail(f"pair {N} {nm} {f}")
        out[N] = blk
    P = out[8]["POOLED"]
    ps = sorted([("H1", sp(*P["LU"])), ("H2", sp(*P["LR"])), ("H3", sp(*P["CU"]))], key=lambda t: t[1])
    F, alive = {}, True
    for i, (g, p) in enumerate(ps):
        alive = alive and p < 0.05/(3-i); F[g] = alive
    w = P["w"]; margin = 0.25*(w["EMPTY"] - w["DESIGNED"])
    dirs = sum(1 for h in range(H) if out[8][f"H{h}"]["w"]["LEN"] < out[8][f"H{h}"]["w"]["UNIFORM"])
    F = {"GATE": w["EMPTY"] >= 40, **F, "H4": w["LEN"] <= w["DESIGNED"] + margin, "R": dirs >= 3}
    v = ("HEADROOM_FAILED" if not F["GATE"] else
         ("LENGTH_PRIOR_INDUCED_AND_REDISCOVERS_DESIGN" if F["H4"] else "LENGTH_PRIOR_INDUCED")
         if F["H1"] and F["H2"] and F["R"] else "LENGTH_PRIOR_NOT_INDUCED")
    if res["flags"] != F or res["verdict"] != v: return fail("flags/verdict")
    for N in (8, 16):
        o = out[N]["POOLED"]
        print(f"N={N} pooled {o['w']}  LEN<UNIF {o['LU']} p={sp(*o['LU']):.3g}  LEN<LENRP {o['LR']} p={sp(*o['LR']):.3g}  CLIP<UNIF {o['CU']} p={sp(*o['CU']):.3g}")
        print("   per-harvest LEN/UNIFORM:", [(out[N][f'H{h}']['w']['LEN'], out[N][f'H{h}']['w']['UNIFORM']) for h in range(H)])
    print("flags", F, "verdict", v); print("PGI2 VERIFIED"); return 0
sys.exit(main())

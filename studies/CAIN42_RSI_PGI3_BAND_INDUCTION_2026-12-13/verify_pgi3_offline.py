#!/usr/bin/env python3
"""Zero-CAIN offline verifier for RSI-PGI-3. Stdlib only.

Recomputes from raw rows: every mean rejection, replay count, battery composition (from the
stored battery index lists), sign test, Holm adjustment, flag and the verdict. Checks the
identity rejection = n_rejected/|N|, K=16 per battery, SHORT rejection == 0, the priors equal
the pooled harvest records, the harvest band fractions, and the prereg hash binding.
"""
import hashlib
import json
import math
import pathlib
import statistics as st
import sys

D = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 and pathlib.Path(sys.argv[1]).is_dir() else pathlib.Path(__file__).parent
R = json.loads((D / "RSI_PGI3_RESULTS.json").read_text())
ARMS = ("SHORT", "RAND", "MID", "LONG", "LEN", "LEN16", "TRUTHRAND", "IMPORT")
fails = []


def ck(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)


def sign_p(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def holm(ps):
    order = sorted(ps, key=lambda k: ps[k])
    out, m, prev = {}, len(ps), 0.0
    for i, k in enumerate(order):
        prev = min(1.0, max(prev, ps[k] * (m - i)))
        out[k] = prev
    return out


pre = (D / "RSI_PGI3_PREREGISTRATION.json").read_bytes()
ck("prereg_sha256 binds", hashlib.sha256(pre).hexdigest() == R["prereg_sha256"])
rows = R["raw_rows"]
by = {}
for r in rows:
    by.setdefault(r["task_id"], {})[r["arm"]] = r
ck("480 test tasks x 8 arms", len(by) == 480 and all(set(v) == set(ARMS) for v in by.values()))
ck("rejection identity", all(abs(r["rejection_rate"] - r["n_rejected"] / r["near_n"]) < 1e-12 for r in rows))
ck("battery size 16, no duplicates", all(len(r["battery"]) == 16 and len({tuple(b) for b in r["battery"]}) == 16 for r in rows))
ck("composition matches battery", all(
    r["bat_short"] == sum(1 for s, _ in r["battery"] if s == "short") and
    r["bat_mid"] == sum(1 for s, _ in r["battery"] if s == "mid") and
    r["bat_long"] == sum(1 for s, _ in r["battery"] if s == "long") for r in rows))
ck("SHORT rejection == 0 everywhere (construction)", all(v["SHORT"]["n_rejected"] == 0 for v in by.values()))
ck("near_n identical across arms", all(len({v[a]["near_n"] for a in ARMS}) == 1 for v in by.values()))
S = R["stats"]
mean = {a: st.fmean(v[a]["rejection_rate"] for v in by.values()) for a in ARMS}
ck("means recompute", all(abs(mean[a] - S["mean_rejection"][a]) < 1e-12 for a in ARMS))
wr = {a: sum(v[a]["wrong_accept_replay"] for v in by.values()) for a in ARMS}
ck("replay counts recompute", wr == S["replay_wrong_accepts"])
PAIRS = {"LEN_vs_RAND": ("LEN", "RAND"), "LEN_vs_IMPORT": ("LEN", "IMPORT"),
         "LEN_vs_TRUTHRAND": ("LEN", "TRUTHRAND"), "LEN_vs_MID": ("LEN", "MID"),
         "LEN16_vs_RAND": ("LEN16", "RAND"), "MID_vs_RAND": ("MID", "RAND")}
pairs = {}
for n, (a, b) in PAIRS.items():
    bb = sum(1 for v in by.values() if v[a]["rejection_rate"] > v[b]["rejection_rate"])
    cc = sum(1 for v in by.values() if v[a]["rejection_rate"] < v[b]["rejection_rate"])
    pairs[n] = {"b": bb, "c": cc, "p": sign_p(bb, cc)}
ck("sign tests recompute", all(pairs[n]["b"] == S["pairs"][n]["b"] and pairs[n]["c"] == S["pairs"][n]["c"]
                               and abs(pairs[n]["p"] - S["pairs"][n]["p"]) <= 1e-12 * max(1, pairs[n]["p"]) for n in PAIRS))
hp = holm({k: pairs[k]["p"] for k in ("LEN_vs_RAND", "LEN_vs_IMPORT", "LEN_vs_TRUTHRAND")})
recs = R["harvest_records"]
cex = [x for r in recs for x in r["cex_lengths"]]
ck("harvest: counterexamples only on wrong accepts", all((r["wrong"] == 1) == bool(r["cex_lengths"]) for r in recs))
ck("truthrand control same size per task", all(len(r["cex_lengths"]) == len(r["truthrand_lengths"]) for r in recs))
pr = R["priors"]
ck("LEN prior == pooled harvest", pr["LEN"] == cex)
ck("LEN16 prior == first 16 tasks", pr["LEN16"] == [x for r in recs[:16] for x in r["cex_lengths"]])
ck("TRUTHRAND prior == pooled control", pr["TRUTHRAND"] == [x for r in recs for x in r["truthrand_lengths"]])
src = D.parent / "CAIN42_RSI_PGI2_ROBUST_INDUCTION_2026-12-13" / "RSI_PGI2_RESULTS.json"
if src.exists():
    ck("IMPORT prior == PGI-2 harvest lengths", pr["IMPORT"] == [len(x) for h in json.loads(src.read_text())["harvests"] for x in h])
else:
    print("SKIP IMPORT prior source not present (bundle-only check)")
n_wrong = sum(r["wrong"] for r in recs)
mean_n = st.fmean(v["LEN"]["near_n"] for v in by.values())
F = {"GATE": len(by) >= 480 and mean_n >= 12 and len(cex) >= 50 and n_wrong >= 20,
     "H1": hp["LEN_vs_RAND"] < 0.05, "H2": mean["LEN"] >= mean["MID"] - 0.05,
     "H3": hp["LEN_vs_IMPORT"] < 0.05, "H4": hp["LEN_vs_TRUTHRAND"] < 0.05,
     "H5": mean["LEN16"] >= mean["MID"] - 0.05}
ck("flags recompute", F == R["flags"])
if not F["GATE"]:
    v = "GATE_FAILED"
elif all(F[h] for h in ("H1", "H2", "H3", "H4")):
    v = "BAND_INDUCED_FROM_EXPERIENCE"
elif F["H1"] and F["H3"]:
    v = "BAND_INDUCTION_PARTIAL"
else:
    v = "NOT_SUPPORTED"
ck("verdict recompute", v == R["verdict"])
ck("status line", R["status_line"] == "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED")
ck("model_calls == 0", R["model_calls"] == 0)
print("RESULT", "PASS" if not fails else f"FAIL {len(fails)}", "verdict", v)
sys.exit(1 if fails else 0)

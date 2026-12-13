"""EXPLORATORY length-matched falsification of RSI-LFS-3.

LFS-3 found ONLINE (123 harvested counterexamples) beating STATIC_SHORT (155 short)
and a volume-matched random-long battery. But ONLINE's battery has a different LENGTH
MIX (it contains long counterexamples as well as short ones). HO-58 showed that exact
confound can manufacture a fake "content" effect.

This control builds, for every harvested item, a random truth input with the SAME
length (nearest length only if that length is exhausted), never selected as a
counterexample. Battery size and length multiset are matched to ONLINE at every
position. If ONLINE still beats this control, the harvest's selection carries
information beyond its length mix; if it does not, LFS-3's "selection adds value"
verdict is a length-mix artifact and must be withdrawn.

Post hoc, not preregistered. Labelled accordingly.
"""
from __future__ import annotations

import json
import pathlib
import random
import sys

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.ho10_power import phase_ho55_fresh_transfer as h55  # noqa: E402
from cain.ho10_power import phase_lfs2_protected_selfrepair as lfs2  # noqa: E402
from cain.ho10_power import phase_lfs3_weak_visibility as m  # noqa: E402

OUT = m.OUT
RES = json.loads((OUT / "RSI_LFS3_RESULTS.json").read_text())
ORDER = [(r["seed"], r["idx"]) for r in RES["raw_rows"] if r["arm"] == "BASE" and r["pos"] < m.N_TASKS]
ORDER = sorted(ORDER) if False else ORDER
# reconstruct exact order from positions
_tmp = {}
for r in RES["raw_rows"]:
    if r["arm"] == "BASE":
        _tmp[r["pos"]] = (r["seed"], r["idx"])
ORDER = [_tmp[i] for i in range(m.N_TASKS)]


def sign_p(b, c):
    import math
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def main():
    cat = h55.FAM["B"]["cat"]()
    rng = random.Random("lfs3|length_matched")
    on, on_seen, lm, lm_used = [], set(), [], set()
    rows, fallbacks = [], 0
    frozen_online = {(r["pos"]): r for r in RES["raw_rows"] if r["arm"] == "ONLINE"}
    for pos, (seed, idx) in enumerate(ORDER):
        task0, fn, pool, truth = h55._ctx("B", seed, idx)
        task = m.weaken(task0)
        P = m.protected(seed, idx, fn, pool, truth, task)

        # ONLINE rerun (must reproduce the frozen row exactly)
        res_on, _ev = lfs2.run_arm(pool, list(on), task, fn, seed, idx, cat, "ONLINE")
        acc_on = bool(res_on["solved"])
        pw_on = bool(acc_on and res_on["fn"] is not None and lfs2.fails(res_on["fn"], P))
        if acc_on != frozen_online[pos]["accepted"] or pw_on != frozen_online[pos]["P_wrong"]:
            print("ONLINE DID NOT REPRODUCE at", pos, acc_on, pw_on,
                  "frozen", frozen_online[pos]["accepted"], frozen_online[pos]["P_wrong"])
            raise SystemExit(3)

        # length-matched control with the battery matched to ONLINE so far
        res_lm, ev_lm = lfs2.run_arm(pool, list(lm), task, fn, seed, idx, cat, "LEN_MATCHED")
        acc_lm = bool(res_lm["solved"])
        pw_lm = bool(acc_lm and res_lm["fn"] is not None and lfs2.fails(res_lm["fn"], P))
        rows.append({"pos": pos, "seed": seed, "idx": idx, "arm": "LEN_MATCHED",
                     "accepted": acc_lm, "P_wrong": pw_lm,
                     "battery_size": len(lm),
                     "ops": res_lm["total_ops"] + getattr(ev_lm, "probe_checks", 0)})

        # harvest exactly as LFS-3 does, then match each new item by length
        viol = lfs2.fails(res_on["fn"], truth) if acc_on and res_on["fn"] is not None else []
        newly = []
        for x in viol[:m.CAP_PER_TASK]:
            t = tuple(x)
            if t not in on_seen and len(on) < m.CAP_TOTAL:
                on_seen.add(t); on.append(list(x)); newly.append(list(x))
        truth_set = {tuple(y) for y, _ in truth}
        for x in newly:
            cands = [y for y, _ in truth
                     if len(y) == len(x) and tuple(y) in truth_set
                     and tuple(y) not in lm_used and tuple(y) not in on_seen]
            if not cands:
                lens = sorted({len(y) for y, _ in truth},
                              key=lambda n: abs(n - len(x)))
                for n in lens:
                    cands = [y for y, _ in truth if len(y) == n
                             and tuple(y) not in lm_used and tuple(y) not in on_seen]
                    if cands:
                        break
                fallbacks += 1
            pick = rng.choice(cands)
            lm_used.add(tuple(pick))
            lm.append(list(pick))
        if pos % 48 == 47:
            print("pos", pos, "done; ONLINE", len(on), "LM", len(lm), flush=True)

    ks = list(range(m.N_TASKS))
    frozen = {(r["pos"], r["arm"]): r for r in RES["raw_rows"]}
    allr = dict(frozen)
    allr.update({(r["pos"], "LEN_MATCHED"): r for r in rows})

    def pair(a1, a2):
        b = sum(1 for k in ks if allr[(k, a2)]["P_wrong"] and not allr[(k, a1)]["P_wrong"])
        c = sum(1 for k in ks if allr[(k, a1)]["P_wrong"] and not allr[(k, a2)]["P_wrong"])
        return {"b": b, "c": c, "p_one_sided": sign_p(b, c)}
    wrong = {a: sum(allr[(k, a)]["P_wrong"] for k in ks)
             for a in ("BASE", "STATIC_SHORT", "ONLINE", "RAND_LONG", "LEN_MATCHED")}
    sizes_ok = all(allr[(k, "LEN_MATCHED")]["battery_size"]
                   == allr[(k, "ONLINE")]["battery_size"] for k in ks)
    out = {"schema": "cain42.rsi_lfs3.length_matched_control.v1",
           "organization": "FIRME AI CORPORATION", "status_line": m.STATUS,
           "label": "EXPLORATORY_POST_HOC_NOT_PREREGISTERED",
           "parent_prereg_sha256": RES["prereg_sha256"],
           "question": "Is LFS-3's ONLINE advantage over STATIC_SHORT/RAND_LONG due to the "
                       "harvest's selection, or only to its length mix?",
           "volume_matched_exactly": sizes_ok,
           "length_fallback_items": fallbacks,
           "P_wrong": wrong,
           "online_vs_len_matched": pair("ONLINE", "LEN_MATCHED"),
           "len_matched_vs_static": pair("LEN_MATCHED", "STATIC_SHORT"),
           "len_matched_vs_rand": pair("LEN_MATCHED", "RAND_LONG"),
           "external_replications": 0, "raw_rows": rows}
    (OUT / "RSI_LFS3_EXPLORATORY_LENGTH_CONTROL.json").write_text(json.dumps(out, indent=1) + "\n")
    print("\nEXPLORATORY length control: volume matched", sizes_ok, "fallbacks", fallbacks)
    print("P_wrong", wrong)
    print("ONLINE vs LEN_MATCHED", out["online_vs_len_matched"])
    print("LEN_MATCHED vs STATIC ", out["len_matched_vs_static"])
    print("LEN_MATCHED vs RAND   ", out["len_matched_vs_rand"])


if __name__ == "__main__":
    main()

"""RSI-HO-37 — behavioural independence: is the adjacent-seed attack even real?

HO-35/36 treated "seeds shifted by one from the originals" as a leakage threat
and closed it with an authority-signed allocation. But in this programme's
generator the task *function* is drawn from the seed too, so seed+1 may produce a
completely different task — in which case the attack is void and the trusted
signer is unnecessary.

This study measures it directly, without trusting anyone: fingerprint each task
by its true function's values on a fixed 20-input probe battery, then compare

  ADJACENT pairs   (s, s+1)
  FAR pairs        (s, s+100003)      — the independent baseline

for each original seed s. Collision = identical fingerprint. Similarity =
fraction of probe outputs that agree.

Preregistered
-------------
  V1 NO_DUPLICATES : adjacent fingerprint-collision rate <= 5%
  V2 NO_LEAK       : |mean similarity(adjacent) - mean similarity(far)| <= 0.05
  V3 NO_NEAR_DUP   : fraction of adjacent pairs with similarity >= 0.95 <= 5%
  ATTACK_VOID iff V1 and V2 and V3 (adjacency carries no task leakage; the
  authority step can be dropped in favour of behavioural checking).
  Else ADJACENCY_LEAKS (authority-signed allocation remains necessary).
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import random
import statistics as st
import sys

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.meta_evo_v3.phase4_rsi_so2 import get_drand_beacon, tsr_stamp  # noqa: E402
from cain.meta_evo_v9.atom_dsl import REDUCERS  # noqa: E402
from cain.ho10_power.depth_closure import build_tasks_from_specs, compose_atom  # noqa: E402
from cain.ho10_power.phase_ho22_witness_repair import BASE_NAMES  # noqa: E402

OUT = REPO / "CAIN42_RSI_HO37_BEHAVIOURAL_INDEPENDENCE_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
FAR_OFFSET = 100003
PROBES = [
    [3, -1, 4, -1, 5, 9, -2, 6],
    [0, 1, 0, 1, 0, 1],
    [-4, -2, 0, 2, 4],
    [5, 5, 5, 3, 3, 7],
    [2, 3, 5, 7, 11, 13],
    list(range(12)),
    [7] * 10,
    [0] * 12,
    [1, -1] * 8,
    [-5, 5] * 8,
    [9, 8, 7, 6, 5, 4, 3, 2, 1],
    [1, 1, 2, 2, 3, 3, 5, 5, 7, 7],
    [13, 0, 13, 0, 13, 0],
    [-3, -5, -7, -11, -13],
    [4, 4, 4, 4, 4, 4],
    [2, 4, 8, 16, 32, 64],
    [17, 19, 23, 29, 31, 37],
    [6, -6, 6, -6, 6, -6],
    [1, 3, 1, 3, 1, 3],
    [0, -1, -2, -3, -4, -5],
]


def task_layout(seed: int):
    rng = random.Random(f"ho22|ho22|{seed}")  # frozen recipe used in HO-22..32
    names = [rng.choice(BASE_NAMES) for _ in range(4)]
    red = rng.choice(list(REDUCERS))
    return names, red


def fingerprint(seed: int) -> tuple[tuple, str]:
    names, red = task_layout(seed)
    atom = compose_atom(names)
    r = REDUCERS[red]
    vals = []
    for x in PROBES:
        try:
            vals.append(r(atom(x)))
        except Exception:
            vals.append(("__ERR__",))
    tup = tuple(vals)
    return tup, hashlib.sha256(str(tup).encode()).hexdigest()


def similarity(a: tuple, b: tuple) -> float:
    return sum(1 for x, y in zip(a, b) if x == y) / len(a)


def _boot_ci(vals, seed, n=4000):
    rng = random.Random(seed)
    bs = sorted(st.fmean(rng.choice(vals) for _ in range(len(vals))) for _ in range(n))
    return [round(bs[int(0.025 * n)], 6), round(bs[int(0.975 * n) - 1], 6)]


def main():
    seeds_p = REPO / "CAIN42_RSI_HO34_REPL_PROTOCOL_2026-12-12" / "original_seeds.json"
    base_seeds = [int(s) for s in json.loads(seeds_p.read_text())["seeds"]]

    adj_sims, far_sims = [], []
    adj_coll = far_coll = 0
    adj_near = 0
    rows = []
    for s in base_seeds:
        a, ha = fingerprint(s)
        b, hb = fingerprint(s + 1)
        c, hc = fingerprint(s + FAR_OFFSET)
        sa, sc = similarity(a, b), similarity(a, c)
        adj_sims.append(sa); far_sims.append(sc)
        adj_coll += 1 if ha == hb else 0
        far_coll += 1 if ha == hc else 0
        adj_near += 1 if sa >= 0.95 else 0
        rows.append({"seed": s, "adjacent_similarity": round(sa, 4),
                     "far_similarity": round(sc, 4), "adjacent_collision": ha == hb})

    n = len(base_seeds)
    ca, cf = adj_coll / n, far_coll / n
    m_adj, m_far = st.fmean(adj_sims), st.fmean(far_sims)
    diff_ci = _boot_ci([x - y for x, y in zip(adj_sims, far_sims)], 20261215)
    near_rate = adj_near / n
    V1 = bool(ca <= 0.05)
    # preregistered rule: the bootstrap CI must lie WITHIN +-0.05, not merely
    # overlap it. (An earlier implementation used the wrong CI direction.)
    V2 = bool(abs(m_adj - m_far) <= 0.05 and diff_ci[0] >= -0.05 and diff_ci[1] <= 0.05)
    V3 = bool(near_rate <= 0.05)
    verdict = "ATTACK_VOID_BEHAVIOURAL_INDEPENDENCE" if (V1 and V2 and V3) else "ADJACENCY_LEAKS"

    pre = {
        "schema": "cain42.rsi_ho37.behavioural_independence.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-37-BEHAVIOURAL-INDEPENDENCE",
        "frozen_at": __import__("time").strftime("%Y-%m-%dT%H:%M:%SZ", __import__("time").gmtime()),
        "base_seeds": base_seeds, "far_offset": FAR_OFFSET, "probe_battery_size": len(PROBES),
        "hypotheses": {
            "V1": "adjacent fingerprint-collision rate <= 5%",
            "V2": "|mean similarity(adjacent) - mean similarity(far)| <= 0.05 (bootstrap CI within +-0.05)",
            "V3": "fraction of adjacent pairs with similarity >= 0.95 <= 5%",
        },
        "decision": "ATTACK_VOID iff V1 and V2 and V3; else ADJACENCY_LEAKS.",
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho37_behavioural_independence.py",
            "cain/ho10_power/depth_closure.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    # timestamp the prereg (written before any analysis output is published)
    pre_p = OUT / "RSI_HO37_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()

    res = {"schema": "cain42.rsi_ho37.behavioural_independence.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa,
           "n_pairs": n, "far_offset": FAR_OFFSET,
           "adjacent_collision_rate": round(ca, 6), "far_collision_rate": round(cf, 6),
           "mean_adjacent_similarity": round(m_adj, 6), "mean_far_similarity": round(m_far, 6),
           "similarity_difference_ci": diff_ci,
           "adjacent_near_duplicate_rate": round(near_rate, 6),
           "flags": {"V1": V1, "V2": V2, "V3": V3}, "verdict": verdict,
           "rows": rows}
    (OUT / "RSI_HO37_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-37 ===")
    print(f"pairs {n}  adjacent collision {ca:.4f}  far collision {cf:.4f}")
    print(f"mean similarity adjacent {m_adj:.4f}  far {m_far:.4f}  diff CI {diff_ci}")
    print(f"adjacent near-duplicate rate (>=0.95) {near_rate:.4f}")
    print("  flags", V1, V2, V3, "->", verdict)


if __name__ == "__main__":
    main()

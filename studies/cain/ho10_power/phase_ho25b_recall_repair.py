"""RSI-HO-25b — deployable recall repair: dedupe the atom catalog on a RICH
probe set instead of the 4-input `_PROBES`.

Audit finding (CAIN42_RSI_HO25_AUDIT): HO-25's floor is one task whose true
function is absent from the catalog because `_PROBES` (4 sequences) cannot
separate its behavioural class; dedupe keeps a proxy that diverges on richer
inputs. Fix: dedupe on ~64 diverse inputs (incl. extremes). Then the true class
is retained and the task becomes solvable (see probe: union already separates
truth from all atoms once it is present).

Stage 1 (cheap, decisive): recall-defect rate, std vs rich dedupe, same 48 tasks.
Stage 2: for any task recovered by the rich catalog, run max-distinctness witness
over the union and report over-report at k<=8.

Prediction (pre-stated): rich dedupe reduces recall defects from >=1 to 0 and the
recovered task's over-report falls to 0; std reproduces the audit's 1 defect.
Falsifier: rich dedupe keeps a recall defect (a true class collapses even on 64
probes) -> then the repair is insufficient.
"""
from __future__ import annotations

import itertools
import json
import pathlib
import random
import sys

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

import cain.meta_evo_v9.atom_dsl as A
from cain.meta_evo_v9.atom_dsl import BASE_OPS, REDUCERS, _PROBES
from cain.ho10_power.depth_closure import compose_atom
from cain.ho10_power.phase_ho22_witness_repair import BASE_NAMES, _matches, _ground, _probe_pool

OUT = REPO / "CAIN42_RSI_HO25B_RECALL_2026-12-12"
OUT.mkdir(exist_ok=True)

SEEDS = [20089729, 20003576, 20054245, 20006212, 20014862, 20077083,
         20061810, 20015923, 20044701, 20078800, 20010336, 20044162,
         20012609, 20004423, 20053928, 20085157, 20067930, 20022333,
         20052225, 20002752, 20028979, 20081768, 20006940, 20082212]
K_MAX = 8


def _dedupe(atoms, probes):
    seen, out = set(), {}
    for name, fn in atoms.items():
        try:
            sig = tuple(tuple(fn(p)) for p in probes)
        except Exception:
            continue
        if sig in seen:
            continue
        seen.add(sig)
        out[name] = fn
    return out


def _extend(cat, probes):
    cand = dict(cat)
    for an, af in cat.items():
        for on, of in BASE_OPS.items():
            cand[f"{an}_o_{on}"] = (lambda xs, _a=af, _o=of: _a(_o(xs)))
            cand[f"{on}_o_{an}"] = (lambda xs, _a=af, _o=of: _o(_a(xs)))
    return _dedupe(cand, probes)


def build_catalog(probes):
    old = A._PROBES
    A._PROBES = probes
    try:
        cat = A.build_atom_catalog(depth=2)
    finally:
        A._PROBES = old
    cat = _extend(cat, probes)
    cat = _extend(cat, probes)
    return cat


def rich_probes():
    rng = random.Random("ho25b|rich")
    POOL = [2, 3, 5, 7, 11, 13, -3, -5, -7, 0, 1, 4, 6, 9, 15, -2, 8, -4]
    xs = list(_PROBES)
    xs += [[rng.choice(POOL) for _ in range(rng.randint(5, 30))] for _ in range(24)]
    xs += [[rng.randint(-10**6, 10**6) for _ in range(rng.randint(5, 20))] for _ in range(16)]
    xs += [[7] * 10, [0] * 10, [-3] * 10, [1, -1] * 7, [0] * 14, [10**6, -10**6] * 4]
    xs += [list(t) for n in (1, 2, 3) for t in itertools.product([-3, 0, 1, 2, 3], repeat=n)]
    return xs


def task_parts(seed, k_i):
    s = seed + 1000 * k_i
    rng = random.Random(f"ho22|ho22|{s}")
    names = [rng.choice(BASE_NAMES) for _ in range(4)]
    red_name = rng.choice(list(REDUCERS))
    atom = compose_atom(names)
    red = REDUCERS[red_name]
    true_fn = lambda xs: red(atom(xs))
    return s, names, red_name, red


def candidates(cat, red, vis, hid):
    C = []
    for an, af in cat.items():
        f = lambda xs, _a=af, _r=red: _r(_a(xs))
        if _matches(f, vis) and _matches(f, hid):
            C.append((an, f))
    return C


def truth_present(C, ground):
    return any(_matches(f, ground) for _, f in C)


def main():
    std_cat = build_catalog(_PROBES)
    rich_cat = build_catalog(rich_probes())
    result = {
        "schema": "cain42.rsi_ho25b.recall_repair.v1",
        "status_line": "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED",
        "catalog_sizes": {"std": len(std_cat), "rich": len(rich_cat)},
        "tasks": [], "stage1": {}, "stage2": {},
    }
    defects_std, defects_rich = [], []
    for seed in SEEDS:
        for k_i in range(2):
            s, names, red_name, red = task_parts(seed, k_i)
            # visible/hidden exactly as build_tasks_from_specs (tag ho22)
            from cain.ho10_power.depth_closure import build_tasks_from_specs
            task = build_tasks_from_specs(s, [(names, red_name)], "ho22")[0]
            vis = task["train"] + task["adv"] + task["test"]
            hid = task["hidden_eval"]
            ground = _ground(random.Random(f"ho24|g|{s}|{k_i}"),
                             lambda xs, _a=compose_atom(names), _r=red: _r(_a(xs)))
            C_std = candidates(std_cat, red, vis, hid)
            C_rich = candidates(rich_cat, red, vis, hid)
            tp_std = truth_present(C_std, ground)
            tp_rich = truth_present(C_rich, ground)
            rec = {"seed": seed, "k_i": k_i, "true_atom": names, "reducer": red_name,
                   "C_std": len(C_std), "truth_std": tp_std,
                   "C_rich": len(C_rich), "truth_rich": tp_rich}
            result["tasks"].append(rec)
            if not tp_std:
                defects_std.append((seed, k_i))
            if not tp_rich:
                defects_rich.append((seed, k_i))
    result["stage1"] = {
        "n_tasks": len(result["tasks"]),
        "recall_defects_std": defects_std,
        "n_recall_defects_std": len(defects_std),
        "recall_defects_rich": defects_rich,
        "n_recall_defects_rich": len(defects_rich),
    }

    # Stage 2: for each task recovered by the rich catalog, confirm it becomes
    # solvable: run max-distinctness (min-largest-group) witness over the union.
    recovered = [(s, k) for (s, k) in defects_std if (s, k) not in defects_rich]
    stage2 = []
    for seed, k_i in recovered:
        s, names, red_name, red = task_parts(seed, k_i)
        from cain.ho10_power.depth_closure import build_tasks_from_specs
        task = build_tasks_from_specs(s, [(names, red_name)], "ho22")[0]
        # rebuild C_rich for this task
        vis = task["train"] + task["adv"] + task["test"]
        hid = task["hidden_eval"]
        C = candidates(rich_cat, red, vis, hid)
        ground = _ground(random.Random(f"ho24|g|{s}|{k_i}"),
                         lambda xs, _a=compose_atom(names), _r=red: _r(_a(xs)))
        truth_flags = [_matches(f, ground) for _, f in C]
        union = _probe_pool(random.Random(f"ho24|p|{s}|{k_i}")) + \
            [list(t) for n in (1, 2, 3) for t in itertools.product([-3, 0, 1, 2, 3], repeat=n)]
        P = []
        for _, f in C:
            row = []
            for x in union:
                try:
                    row.append(f(x))
                except Exception:
                    row.append(("ERR",))
            P.append(row)
        alive = list(range(len(C)))
        used = set()
        curve = []
        for _ in range(K_MAX):
            over = (sum(1 for i in alive if not truth_flags[i]) / len(alive)) if alive else 0.0
            curve.append(round(over, 6))
            if len(alive) <= 1:
                curve.extend([curve[-1]] * (K_MAX - len(curve)))
                break
            best, bd = None, 10**9
            for j in range(len(union)):
                if j in used:
                    continue
                g = {}
                for i in alive:
                    g[P[i][j]] = g.get(P[i][j], 0) + 1
                mx = max(g.values())
                if mx < bd:
                    bd, best = mx, j
            used.add(best)
            true_val = None
            # true output on this input: evaluate the true fn
            x = union[best]
            try:
                true_val = red(compose_atom(names)(x))
            except Exception:
                true_val = ("ERR",)
            alive = [i for i in alive if P[i][best] == true_val]
        stage2.append({"seed": seed, "k_i": k_i, "C_rich": len(C),
                       "truth_present": any(truth_flags), "curve": curve})
    result["stage2"] = {"recovered": recovered, "curves": stage2}

    # Stage 3: fair comparison — full over-report curve, std vs rich catalog, all
    # 48 tasks, same max-distinctness policy. Checks that the repair does not
    # trade recall for new ambiguity.
    def task_curve(cat, red, names, vis, hid, ground, union, k_max):
        C = candidates(cat, red, vis, hid)
        truth_flags = [_matches(f, ground) for _, f in C]
        true_atom = compose_atom(names)

        def safe(f, x):
            try:
                return f(x)
            except Exception:
                return ("ERR",)

        def true_val(x):
            try:
                return red(true_atom(x))
            except Exception:
                return ("ERR",)

        if not C:
            return [0.0] * (k_max + 1)
        P = [[safe(f, x) for x in union] for _, f in C]
        tv = [true_val(x) for x in union]

        def over(alive):
            return round((sum(1 for i in alive if not truth_flags[i]) / len(alive)) if alive else 0.0, 6)

        alive = list(range(len(C)))
        used, curve = set(), [over(alive)]
        for _ in range(k_max):
            if len(alive) <= 1:
                curve.append(curve[-1])
                continue
            best, bd = None, 10**9
            for j in range(len(union)):
                if j in used:
                    continue
                g = {}
                for i in alive:
                    g[P[i][j]] = g.get(P[i][j], 0) + 1
                mx = max(g.values())
                if mx < bd:
                    bd, best = mx, j
            used.add(best)
            alive = [i for i in alive if P[i][best] == tv[best]]
            curve.append(over(alive))
        return curve

    stage3 = {"std": [], "rich": []}
    for seed in SEEDS:
        for k_i in range(2):
            s, names, red_name, red = task_parts(seed, k_i)
            from cain.ho10_power.depth_closure import build_tasks_from_specs
            task = build_tasks_from_specs(s, [(names, red_name)], "ho22")[0]
            vis = task["train"] + task["adv"] + task["test"]
            hid = task["hidden_eval"]
            ground = _ground(random.Random(f"ho24|g|{s}|{k_i}"),
                             lambda xs, _a=compose_atom(names), _r=red: _r(_a(xs)))
            union = _probe_pool(random.Random(f"ho24|p|{s}|{k_i}")) + \
                [list(t) for n in (1, 2, 3) for t in itertools.product([-3, 0, 1, 2, 3], repeat=n)]
            for label, cat in (("std", std_cat), ("rich", rich_cat)):
                stage3[label].append(task_curve(cat, red, names, vis, hid, ground, union, K_MAX))
    import statistics as st
    result["stage3"] = {
        "k8_mean_std": round(st.fmean(c[K_MAX] for c in stage3["std"]), 6),
        "k8_mean_rich": round(st.fmean(c[K_MAX] for c in stage3["rich"]), 6),
        "k4_mean_std": round(st.fmean(c[4] for c in stage3["std"]), 6),
        "k4_mean_rich": round(st.fmean(c[4] for c in stage3["rich"]), 6),
        "curves": stage3,
    }

    # Stage 4: fresh-seed replication on HO-26's 48 tasks (falsification test):
    # the repair must not worsen over-report where no defect existed.
    ho26 = json.loads((REPO / "CAIN42_RSI_HO26_BALANCED_WITNESS_2026-12-12" / "RSI_HO26_RESULTS.json").read_text())
    SEEDS26 = ho26["seeds"]
    s4_defects_std, s4_defects_rich = [], []
    s4_std, s4_rich = [], []
    for seed in SEEDS26:
        for k_i in range(2):
            s, names, red_name, red = task_parts(seed, k_i)
            from cain.ho10_power.depth_closure import build_tasks_from_specs
            task = build_tasks_from_specs(s, [(names, red_name)], "ho22")[0]
            vis = task["train"] + task["adv"] + task["test"]
            hid = task["hidden_eval"]
            ground = _ground(random.Random(f"ho24|g|{s}|{k_i}"),
                             lambda xs, _a=compose_atom(names), _r=red: _r(_a(xs)))
            if not truth_present(candidates(std_cat, red, vis, hid), ground):
                s4_defects_std.append((seed, k_i))
            if not truth_present(candidates(rich_cat, red, vis, hid), ground):
                s4_defects_rich.append((seed, k_i))
            union = _probe_pool(random.Random(f"ho24|p|{s}|{k_i}")) + \
                [list(t) for n in (1, 2, 3) for t in itertools.product([-3, 0, 1, 2, 3], repeat=n)]
            s4_std.append(task_curve(std_cat, red, names, vis, hid, ground, union, K_MAX))
            s4_rich.append(task_curve(rich_cat, red, names, vis, hid, ground, union, K_MAX))
    result["stage4_fresh_seeds"] = {
        "source": "HO-26 seeds",
        "n_tasks": len(s4_std),
        "recall_defects_std": s4_defects_std,
        "recall_defects_rich": s4_defects_rich,
        "k8_mean_std": round(st.fmean(c[K_MAX] for c in s4_std), 6),
        "k8_mean_rich": round(st.fmean(c[K_MAX] for c in s4_rich), 6),
        "per_task_rich_worse": sum(1 for a, b in zip(s4_std, s4_rich) if b[K_MAX] > a[K_MAX] + 1e-9),
        "per_task_rich_better": sum(1 for a, b in zip(s4_std, s4_rich) if b[K_MAX] < a[K_MAX] - 1e-9),
        "delta": [(i, round(a[K_MAX], 6), round(b[K_MAX], 6)) for i, (a, b) in
                  enumerate(zip(s4_std, s4_rich)) if abs(b[K_MAX] - a[K_MAX]) > 1e-9],
    }

    # verdict
    s1 = result["stage1"]
    s4 = result["stage4_fresh_seeds"]
    s2_ok = all(c["curve"][-1] == 0.0 for c in stage2) if stage2 else None
    replicated = (s4["per_task_rich_worse"] == 0 and s4["k8_mean_rich"] <= s4["k8_mean_std"] + 1e-12)
    if s1["n_recall_defects_std"] >= 1 and s1["n_recall_defects_rich"] == 0 and (s2_ok is not False) and replicated:
        verdict = "RECALL_REPAIR_SUPPORTED"
    else:
        verdict = "RECALL_REPAIR_NOT_SUPPORTED"
    result["verdict"] = verdict
    result["decision"] = ("RECALL_REPAIR_SUPPORTED iff (discovery) std has >=1 defect, rich has 0, "
                          "recovered tasks reach over=0 by k<=8, AND (fresh seeds) rich is no worse than std")
    (OUT / "RECALL_REPAIR_RESULTS.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps({k: result[k] for k in ("catalog_sizes", "stage1", "stage2", "verdict")}, indent=1))
    print("stage3:", json.dumps({k: result["stage3"][k] for k in ("k8_mean_std", "k8_mean_rich", "k4_mean_std", "k4_mean_rich")}))
    print("stage4:", json.dumps(result["stage4_fresh_seeds"], indent=1))


if __name__ == "__main__":
    main()

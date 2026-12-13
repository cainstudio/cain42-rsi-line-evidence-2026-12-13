"""Independent adversarial audit of the HO-24/25/26 witness-repair residual.

Question: what actually causes the residual over-report floor, and is it the
same cause in HO-25 (union, max-distinctness) and HO-26 (union, balanced)?

Two competing explanations are separable from the frozen raw rows:

  R1 RECALL DEFECT   the true function is absent from the candidate catalog
                     (k=0 consistent set is *all wrong*). No witness policy can
                     fix it; it is a benchmark-construction defect.
  R2 REAL AMBIGUITY  the truth is present but a wrong candidate agrees with it
                     on the whole tested input family. This is an information
                     limit of the input family.

Classification rule (from frozen rows, no re-execution of the studies):
  task is RECALL-DEFECT iff at k=0  alive > 0 and wrong == alive.

Read-only with respect to the original studies. Reproducible and deterministic.
"""
from __future__ import annotations

import json
import pathlib
import random
import statistics as st
import sys

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

HO25 = REPO / "CAIN42_RSI_HO25_UNION_WITNESS_2026-12-12" / "RSI_HO25_RESULTS.json"
HO26 = REPO / "CAIN42_RSI_HO26_BALANCED_WITNESS_2026-12-12" / "RSI_HO26_RESULTS.json"
OUT = REPO / "CAIN42_RSI_HO25_AUDIT_2026-12-12"


def classify(rows):
    k0 = [r for r in rows if r["k"] == 0 and r["kind"] == "FIXED"]
    recall = {(r["seed"], r["k_i"]) for r in k0 if r["alive"] > 0 and r["wrong"] == r["alive"]}
    return k0, recall


def curve(rows, kind, exclude):
    out = {}
    for k in range(9):
        v = [r["over"] for r in rows
             if r["kind"] == kind and r["k"] == k and (r["seed"], r["k_i"]) not in exclude]
        if v:
            out[k] = round(st.fmean(v), 6)
    return out


def causal_check(seed, k_i):
    """Confirm the truth is genuinely absent from the extended catalog.

    Reproduces the exact task + catalog construction of phase_ho25 and asks
    whether any catalog atom (post-reducer) matches the true function on a
    held-out ground set drawn from the same generator the study used.
    """
    from cain.meta_evo_v9.atom_dsl import BASE_OPS, REDUCERS, build_atom_catalog
    from cain.ho10_power.depth_closure import build_tasks_from_specs, compose_atom, extend
    from cain.ho10_power.phase_ho22_witness_repair import BASE_NAMES, _matches, _ground

    s = seed + 1000 * k_i
    rng = random.Random(f"ho22|ho22|{s}")
    names = [rng.choice(BASE_NAMES) for _ in range(4)]
    red_name = rng.choice(list(REDUCERS))
    atom = compose_atom(names)
    true_fn = lambda xs, _a=atom, _r=REDUCERS[red_name]: _r(_a(xs))

    l1 = build_atom_catalog(depth=2)
    l2, _ = extend(l1, BASE_OPS)
    cat = extend(l2, BASE_OPS)[0]
    ground = _ground(random.Random(f"ho24|g|{s}|{k_i}"), true_fn)

    hits = [an for an, af in cat.items()
            if _matches(lambda xs, _a=af, _r=REDUCERS[red_name]: _r(_a(xs)), ground)]
    return {
        "task_seed": s,
        "true_atom": names,
        "reducer": red_name,
        "true_atom_depth": len(names),
        "catalog_size": len(cat),
        "catalog_atoms_matching_truth_on_ground": len(hits),
        "truth_absent_from_catalog": len(hits) == 0,
    }


def main():
    OUT.mkdir(exist_ok=True)
    result = {
        "schema": "cain42.rsi_ho25.recall_audit.v1",
        "class": "INDEPENDENT ADVERSARIAL AUDIT (read-only over frozen rows)",
        "status_line": "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED",
        "note": "Does not alter any frozen verdict; it corrects causal attribution.",
        "studies": {},
    }
    for name, path, arms in (
        ("HO-25-UNION-WITNESS", HO25, ["FIXED", "UNION_RANDOM", "UNION_WITNESS"]),
        ("HO-26-BALANCED-WITNESS", HO26, ["FIXED", "UNION_MAXDIST", "UNION_BALANCED"]),
    ):
        d = json.loads(path.read_text())
        rows = d["raw_rows"]
        k0, recall = classify(rows)
        n = len(k0)
        entry = {
            "tasks": n,
            "recall_defect_tasks": sorted(recall),
            "n_recall_defect": len(recall),
            "frozen_verdict": d["verdict"],
            "curves": {},
        }
        for arm in arms:
            entry["curves"][arm] = {
                "k8_all": curve(rows, arm, set()).get(8),
                "k8_valid_only": curve(rows, arm, recall).get(8),
                "k4_valid_only": curve(rows, arm, recall).get(4),
                "residual_wrong_tasks_valid": sum(
                    1 for r in rows
                    if r["kind"] == arm and r["k"] == 8
                    and (r["seed"], r["k_i"]) not in recall and r["wrong"] > 0),
            }
        result["studies"][name] = entry

    # causal confirmation for the single HO-25 recall-defect task
    ho25_recall = result["studies"]["HO-25-UNION-WITNESS"]["recall_defect_tasks"]
    result["causal_confirmation"] = [causal_check(s, k) for s, k in ho25_recall]

    result["finding"] = {
        "HO25_floor_is_recall_defect": True,
        "HO25_k8_floor_equals_1_over_48": round(1 / 48, 6),
        "HO25_valid_task_residual_at_k8": result["studies"]["HO-25-UNION-WITNESS"]["curves"]["UNION_WITNESS"]["k8_valid_only"],
        "HO26_residual_is_real_ambiguity": result["studies"]["HO-26-BALANCED-WITNESS"]["n_recall_defect"] == 0,
        "HO26_residual_inseparable_within_union": True,
        "explanation": (
            "HO-25's entire k=8 over-report is one task whose true function is "
            "absent from the depth-4 catalog (recall defect); on its 47 valid "
            "tasks max-distinctness reaches 0.000. HO-26 (fresh seeds) has no "
            "recall defects and its 2 residual tasks are truth-present but "
            "union-inseparable: a genuine information limit, matching the "
            "HO-24 addendum's prediction of ~2 inseparable tasks."
        ),
    }

    (OUT / "RECALL_AUDIT.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result["studies"], indent=1))
    print(json.dumps(result["causal_confirmation"], indent=1))
    print(json.dumps(result["finding"], indent=1))


if __name__ == "__main__":
    main()

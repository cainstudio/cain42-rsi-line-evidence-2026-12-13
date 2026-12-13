#!/usr/bin/env python3
"""Verify the RSI-line evidence archive: file hashes, counts, external-replication honesty."""
import hashlib, json, pathlib, sys

HERE = pathlib.Path(__file__).resolve().parent
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    m = json.loads((HERE / "BUNDLE_MANIFEST.json").read_text())
    if "NOT ESTABLISHED" not in m["status_line"]:
        print("FAIL: status line"); return 1
    bad = []
    n = 0
    for study in m["curated_studies"]:
        rel = study.get("directory")
        if not rel: bad.append("missing directory"); continue
        d = HERE / "studies" / rel
        for name, info in study.get("bundle_files", {}).items():
            p = d / name
            if not p.exists(): bad.append(f"missing {rel}/{name}"); continue
            n += 1
            if sha(p) != info["sha256"]: bad.append(f"hash {rel}/{name}")
        if (study.get("external_replications") or 0) != 0:
            bad.append(f"external replication claim in {rel}")
    idx = json.loads((HERE / "MASTER_EVIDENCE_INDEX.json").read_text())
    if idx["summary"]["claiming_external_replication"] != 0:
        bad.append("master index external replication claim")
    if len(m["curated_studies"]) != m["counts"]["curated"]:
        bad.append("count mismatch")
    if bad:
        print("FAIL:"); [print(" -", b) for b in bad[:20]]; print("PACKAGE FAILED"); return 1
    print(f"checked {n} files across {len(m['curated_studies'])} studies")
    print("external replications claimed: 0")
    print("PACKAGE VERIFIED")
    return 0

if __name__ == "__main__":
    sys.exit(main())

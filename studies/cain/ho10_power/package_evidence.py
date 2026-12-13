#!/usr/bin/env python3
"""Build the evidence package for a study directory.

Produces, in the target directory:
  SHA256SUMS.txt        sha256 of every content file
  MERKLE_MANIFEST.json  RFC-6962-style Merkle root over the content files
  MERKLE_MANIFEST.json.sig  Ed25519 signature (raw) over the manifest bytes
  SIGNING_PUBLIC_KEY.pem
  PUBLICATION_LOG.json  what was sealed, by what code, with what hashes

A valid seal proves *integrity of recorded evidence at sealing time*.  It does
not prove scientific truth and is not an external CA signature.

Usage: python3 package_evidence.py <study_dir_name> [--key <path>]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import time

REPO = pathlib.Path("/root/cain-studio-platform")
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
SELF = {"SHA256SUMS.txt", "MERKLE_MANIFEST.json", "MERKLE_MANIFEST.json.sig",
        "SIGNING_PUBLIC_KEY.pem", "PUBLICATION_LOG.json"}


def sha256(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def merkle_root(hexes: list[str]) -> str:
    level = [hashlib.sha256(b"\x00" + bytes.fromhex(h)).digest() for h in hexes]
    while len(level) > 1:
        nxt = []
        for i in range(0, len(level), 2):
            if i + 1 < len(level):
                nxt.append(hashlib.sha256(b"\x01" + level[i] + level[i + 1]).digest())
            else:
                nxt.append(level[i])
        level = nxt
    return level[0].hex() if level else hashlib.sha256(b"").hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("study_dir")
    ap.add_argument("--key", default=None)
    ap.add_argument("--include", nargs="*", default=None,
                    help="explicit file names (relative to study_dir) to seal; "
                         "if omitted, all content files are sealed")
    a = ap.parse_args()
    d = REPO / a.study_dir
    if not d.is_dir():
        print("no such dir", d)
        return 2

    if a.include:
        files = sorted(d / rel for rel in a.include)
        missing = [str(f) for f in files if not f.is_file()]
        if missing:
            print("missing include files:", missing)
            return 2
    else:
        files = sorted(p for p in d.rglob("*") if p.is_file()
                       and p.name not in SELF and "__pycache__" not in p.parts)
    entries = []
    for p in files:
        entries.append({"path": str(p.relative_to(d)), "bytes": p.stat().st_size,
                        "sha256": sha256(p)})
    root = merkle_root([e["sha256"] for e in entries])

    (d / "SHA256SUMS.txt").write_text(
        "".join(f"{e['sha256']}  {e['path']}\n" for e in entries))

    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    manifest = {
        "schema": "cain42.rfc6962_merkle_manifest.v1",
        "generated_at": now,
        "organization": "FIRME AI CORPORATION",
        "status_line": STATUS,
        "study_dir": a.study_dir,
        "key_disclosure": "Signed with an internal FIRME AI CORPORATION Ed25519 key "
                          "(SIGNING_PUBLIC_KEY.pem). NOT an external CA signature and NOT "
                          "a statement that the scientific claims are true.",
        "file_count": len(entries),
        "merkle_root": root,
        "files": entries,
    }
    mp = d / "MERKLE_MANIFEST.json"
    mp.write_text(json.dumps(manifest, indent=1) + "\n")

    priv = pathlib.Path(a.key or "/root/.cain-ho10-ho11-ed25519.pem")
    pub = d / "SIGNING_PUBLIC_KEY.pem"
    if not priv.exists():
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(priv)],
                       check=True, capture_output=True)
        os.chmod(priv, 0o600)
    subprocess.run(["openssl", "pkey", "-in", str(priv), "-pubout", "-out", str(pub)],
                   check=True, capture_output=True)
    subprocess.run(["openssl", "pkeyutl", "-sign", "-inkey", str(priv), "-rawin",
                    "-in", str(mp), "-out", str(d / "MERKLE_MANIFEST.json.sig")],
                   check=True, capture_output=True)
    verify = subprocess.run(["openssl", "pkeyutl", "-verify", "-pubin", "-inkey", str(pub),
                             "-rawin", "-in", str(mp),
                             "-sigfile", str(d / "MERKLE_MANIFEST.json.sig")],
                            capture_output=True, text=True)

    log = {
        "schema": "cain42.publication_log.v1",
        "generated_at": now,
        "status_line": STATUS,
        "directory": a.study_dir,
        "sealed_files": len(entries),
        "merkle_root": root,
        "signature_verified_locally": "Signature Verified Successfully" in (verify.stdout + verify.stderr),
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/board_power.py",
            "cain/ho10_power/phase_ho10_instrument_power.py",
            "cain/ho10_power/phase_ho11_holdout.py",
            "cain/ho10_power/holdout_pool.py",
        ) if (REPO / f).exists()},
        "external_replications": 0,
        "external_review": "NOT OBTAINED",
        "note": "Internal integrity only. No external replication. No AGI/RSI upgrade.",
    }
    (d / "PUBLICATION_LOG.json").write_text(json.dumps(log, indent=1) + "\n")

    print(f"sealed {len(entries)} files")
    print("merkle_root", root)
    print("signature", "OK" if log["signature_verified_locally"] else "FAIL")
    return 0 if log["signature_verified_locally"] else 1


if __name__ == "__main__":
    sys.exit(main())

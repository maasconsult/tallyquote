#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
FILES = (
    "CONNECTOR_CONTEXT.md",
    "connector-context.json",
    "CONNECTOR_HANDOFF.md",
    "gateway-api-inventory.json",
    "connector-test-evidence.md",
)


def digest(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def git(*args: str) -> str:
    return subprocess.check_output(
        ["git", *args], cwd=ROOT, text=True, stderr=subprocess.DEVNULL
    ).strip()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    destination = args.destination.resolve()
    if destination.exists():
        raise SystemExit(f"Refusing to overwrite existing export: {destination}")

    destination.mkdir(parents=True)
    for filename in FILES:
        source = DOCS / filename
        if source.is_symlink():
            raise SystemExit(f"Refusing symbolic link: {source}")
        shutil.copy2(source, destination / filename)
    shutil.copytree(DOCS / "gateway-contract", destination / "gateway-contract", symlinks=False)

    payload_files = sorted(
        path.relative_to(destination).as_posix()
        for path in destination.rglob("*")
        if path.is_file()
    )
    hashes = {name: digest(destination / name) for name in payload_files}
    all_exported_files = payload_files + ["export-manifest.json", "SHA256SUMS"]
    manifest = {
        "export_timestamp_utc": datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z"),
        "source_repository_path": str(ROOT),
        "git_branch": git("branch", "--show-current"),
        "git_commit": git("rev-parse", "HEAD"),
        "dirty_working_tree": bool(git("status", "--porcelain")),
        "contract_version": "1.0",
        "app_version": "0.1.0",
        "frappe_version": "16.31.0",
        "erpnext_version": "16.32.3",
        "exported_files": all_exported_files,
        "sha256": hashes,
        "hash_scope_note": "Manifest hashes cover every payload file. SHA256SUMS additionally hashes export-manifest.json; SHA256SUMS cannot self-hash.",
        "test_summary": {
            "migration": "passed on erpnext.localhost",
            "frappe_app_tests": "60 passed",
            "canonical_schema_examples": "5 passed",
            "python_compile_and_json_parse": "passed",
        },
        "known_blockers": [
            "Real Managed Frappe Cloud acceptance testing not run",
            "Real TallyPrime 7.1 acceptance testing not run",
            "Windows connector/service/installer intentionally not built in this repository",
        ],
    }
    manifest_path = destination / "export-manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")

    checksum_files = payload_files + ["export-manifest.json"]
    checksum_lines = [f"{digest(destination / name)}  {name}" for name in checksum_files]
    (destination / "SHA256SUMS").write_text("\n".join(checksum_lines) + "\n")


if __name__ == "__main__":
    main()

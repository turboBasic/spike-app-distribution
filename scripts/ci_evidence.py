#!/usr/bin/env python3
"""Summarize per-target CI versions, timings and artifact digests."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ("darwin-arm64", "linux-amd64", "windows-amd64")


def _record(path: Path) -> dict[str, int | str]:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return {"name": path.name, "bytes": path.stat().st_size, "sha256": digest.hexdigest()}


def collect(build: Path, evidence: Path) -> dict[str, object]:
    package = json.loads((build / "package.json").read_text())
    preflight = json.loads((evidence / "preflight.json").read_text())
    doctor = json.loads((evidence / "uv-install" / "doctor.json").read_text())
    versions = {
        key: value
        for line in (evidence / "versions.txt").read_text().splitlines()
        if "=" in line
        for key, value in (line.split("=", 1),)
    }
    timings = {
        name: int(seconds)
        for name, seconds in (line.split() for line in (evidence / "timings.txt").read_text().splitlines())
    }
    artifacts = [_record(Path(package[key])) for key in ("wheel", "archive")]
    examples = sorted((build / "uv-install-output").glob("*"))
    if {path.name for path in examples} != {"elevation.tif", "elevation-map.png", "metadata.json"}:
        raise RuntimeError("uv installation did not retain the expected TIFF, PNG and JSON examples")
    return {
        "target": preflight["target"],
        "platform": {"os": preflight["os"], "architecture": preflight["architecture"]},
        "versions": {
            **versions,
            "host_platform": doctor["platform"],
            "pbs_python": preflight["version"],
            "application": package["version"],
            "dependencies": doctor["dependencies"],
        },
        "timings_seconds": timings,
        "artifacts": artifacts,
        "examples": [_record(path) for path in examples],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True, choices=TARGETS)
    args = parser.parse_args()
    build = ROOT / "tmp" / "build" / args.target
    evidence = ROOT / "tmp" / "evidence" / args.target
    try:
        result = collect(build, evidence)
        output = evidence / "ci-evidence.json"
        output.write_text(json.dumps(result, indent=2) + "\n")
    except (OSError, KeyError, ValueError, RuntimeError) as error:
        print(f"CI evidence collection failed: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

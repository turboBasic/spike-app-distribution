#!/usr/bin/env python3
"""Verify a target's PBS input and locked binary wheels before building."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tomllib
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ROOT / "scripts" / "targets.toml"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_digest(path: Path, expected: str) -> None:
    actual = sha256(path)
    if actual != expected:
        raise ValueError(f"PBS SHA-256 mismatch: expected {expected}, got {actual}")


def python_executable(root: Path) -> Path:
    candidates = [*root.rglob("python3.13"), *root.rglob("python.exe")]
    candidates = [path for path in candidates if path.is_file()]
    if len(candidates) != 1:
        raise RuntimeError(f"expected one PBS Python 3.13 executable, found {len(candidates)}")
    return candidates[0]


def verify_host(target: dict[str, str], probe: dict[str, str]) -> None:
    actual = (probe["os"], probe["architecture"])
    expected = (target["os"], target["architecture"])
    if actual != expected:
        raise RuntimeError(f"host mismatch: expected {expected[0]}/{expected[1]}, got {actual[0]}/{actual[1]}")


def run_locked_wheel_install(
    python: Path, project_root: Path, environment: Path, log: Path
) -> None:
    env = dict(os.environ, UV_PROJECT_ENVIRONMENT=str(environment))
    env.pop("VIRTUAL_ENV", None)
    with log.open("w") as output:
        subprocess.run(
            ["uv", "sync", "--locked", "--no-install-project", "--no-build", "--python", str(python)],
            cwd=project_root,
            env=env,
            check=True,
            stdout=output,
            stderr=subprocess.STDOUT,
        )


def preflight(target_name: str, build_root: Path, evidence_root: Path) -> dict[str, str]:
    config = tomllib.loads(TARGETS.read_text())
    target = config["targets"][target_name]
    build_root.mkdir(parents=True, exist_ok=True)
    evidence_root.mkdir(parents=True, exist_ok=True)
    archive = build_root / "pbs-install-only.tar.gz"
    urllib.request.urlretrieve(target["pbs_url"], archive)
    verify_digest(archive, target["pbs_sha256"])

    runtime = build_root / "pbs"
    if runtime.exists():
        shutil.rmtree(runtime)
    runtime.mkdir()
    with tarfile.open(archive, "r:gz") as bundle:
        bundle.extractall(runtime, filter="data")
    interpreter = python_executable(runtime)
    output = subprocess.check_output(
        [str(interpreter), "-c", "import json,platform,sys; print(json.dumps({'version':platform.python_version(),'os':platform.system(),'architecture':platform.machine()}))"],
        text=True,
    )
    probe = json.loads(output)
    if probe["version"] != config["python"]["version"]:
        raise RuntimeError(f"PBS Python mismatch: expected {config['python']['version']}, got {probe['version']}")
    verify_host(target, probe)
    run_locked_wheel_install(
        interpreter, ROOT, build_root / "venv", evidence_root / "preflight.log"
    )
    result = {"target": target_name, **probe, "python": str(interpreter), "pbs_sha256": target["pbs_sha256"]}
    (evidence_root / "preflight.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True, choices=("darwin-arm64", "linux-amd64", "windows-amd64"))
    args = parser.parse_args()
    target_root = ROOT / "tmp" / "build" / args.target
    try:
        result = preflight(args.target, target_root, ROOT / "tmp" / "evidence" / args.target)
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as error:
        print(f"preflight failed: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

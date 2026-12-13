#!/usr/bin/env python3
"""Build both native executables once for the current host."""

import hashlib
import json
import os
import platform
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGETS = {
    ("Darwin", "arm64"): "darwin-arm64",
    ("Linux", "x86_64"): "linux-amd64",
    ("Windows", "AMD64"): "windows-amd64",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build() -> dict[str, object]:
    host = (platform.system(), platform.machine())
    try:
        target = TARGETS[host]
    except KeyError as error:
        raise RuntimeError(f"unsupported build host: {host[0]}/{host[1]}") from error

    output = ROOT / "tmp/build" / target
    output.mkdir(parents=True, exist_ok=True)
    prebuilt = os.environ.get("PREBUILT_NATIVE_WORKER") == "1"
    if prebuilt and target != "linux-amd64":
        raise RuntimeError("prebuilt native binaries are supported only on Linux")
    extension = ".exe" if platform.system() == "Windows" else ""
    if prebuilt:
        binaries_dir = ROOT / "native/target/release"
        for name in ("geo-worker", "standalone-launcher"):
            binary = binaries_dir / f"{name}{extension}"
            if not binary.is_file() or not os.access(binary, os.X_OK):
                raise RuntimeError(f"prebuilt Linux binary is missing or not executable: {binary}")
    if not prebuilt:
        subprocess.run(
            ["cargo", "build", "--locked", "--release", "--manifest-path", str(ROOT / "native/Cargo.toml"), "--bin", "geo-worker", "--bin", "standalone-launcher"],
            cwd=ROOT,
            check=True,
        )
    binaries = {}
    for name in ("geo-worker", "standalone-launcher"):
        source = ROOT / "native/target/release" / f"{name}{extension}"
        if not source.is_file():
            raise RuntimeError(f"Cargo did not produce {source}")
        destination = output / source.name
        destination.write_bytes(source.read_bytes())
        if not extension:
            destination.chmod(0o755)
        binaries[name] = {"path": str(destination.resolve()), "sha256": sha256(destination)}

    worker = subprocess.check_output(
        [str(output / f"geo-worker{extension}"), "--version"], text=True, timeout=10
    ).strip()
    if worker != _project_version():
        raise RuntimeError(f"worker version does not match project: {worker}")
    manifest = {
        "target": target,
        "os": host[0],
        "architecture": host[1],
        "version": _project_version(),
        "worker_version": worker,
        "binaries": binaries,
    }
    (output / "build.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def _project_version() -> str:
    import tomllib

    with (ROOT / "pyproject.toml").open("rb") as stream:
        return tomllib.load(stream)["project"]["version"]


def main() -> int:
    try:
        print(json.dumps(build(), indent=2))
    except (OSError, RuntimeError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        print(f"build failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

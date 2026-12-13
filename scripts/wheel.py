#!/usr/bin/env python3
"""Build and inspect the native worker wheel for this host."""

import json
import platform
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGETS = {
    ("Darwin", "arm64"): ("darwin-arm64", "macosx_13_0_arm64"),
    ("Linux", "x86_64"): ("linux-amd64", "manylinux_2_28_x86_64"),
    ("Windows", "AMD64"): ("windows-amd64", "win_amd64"),
}


def build() -> Path:
    host = (platform.system(), platform.machine())
    if host not in TARGETS:
        raise RuntimeError(f"unsupported wheel host: {host[0]}/{host[1]}")
    target, expected_platform = TARGETS[host]
    build_dir = ROOT / "tmp/build" / target
    manifest_path = build_dir / "build.json"
    if not manifest_path.is_file():
        raise RuntimeError(f"native build record missing: {manifest_path}; run scripts/build.py first")
    manifest = json.loads(manifest_path.read_text())
    if manifest["target"] != target or manifest["version"] != _version():
        raise RuntimeError("native build record target or version does not match this build")

    dist = build_dir / "dist"
    dist.mkdir(parents=True, exist_ok=True)
    subprocess.run(["uv", "build", "--wheel", "--out-dir", str(dist)], cwd=ROOT, check=True)
    wheels = list(dist.glob("*.whl"))
    if len(wheels) != 1:
        raise RuntimeError(f"expected one wheel in {dist}, found {len(wheels)}")
    wheel = wheels[0]
    if target == "linux-amd64":
        subprocess.run(["auditwheel", "show", str(wheel)], check=True)
        repaired = build_dir / "repaired"
        repaired.mkdir(exist_ok=True)
        subprocess.run(["auditwheel", "repair", "--plat", expected_platform, "--wheel-dir", str(repaired), str(wheel)], check=True)
        wheel = wheel_artifact(build_dir, target)
    if not wheel.name.endswith("-" + expected_platform + ".whl"):
        raise RuntimeError(f"unsupported or unexpected wheel tag: {wheel.name}")
    _inspect_native(worker=worker_artifact(build_dir, target), target=target)
    _verify_wheel(wheel, manifest["binaries"]["geo-worker"]["sha256"])
    return wheel


def wheel_artifact(build_dir: Path, target: str) -> Path:
    if target not in {target_name for target_name, _ in TARGETS.values()}:
        raise RuntimeError(f"unsupported wheel target: {target}")
    directory = build_dir / ("repaired" if target == "linux-amd64" else "dist")
    wheels = sorted(directory.glob("*.whl"))
    if len(wheels) != 1:
        raise RuntimeError(f"expected one {target} wheel in {directory}, found {len(wheels)}")
    return wheels[0]


def worker_artifact(build_dir: Path, target: str) -> Path:
    if target not in {target_name for target_name, _ in TARGETS.values()}:
        raise RuntimeError(f"unsupported worker target: {target}")
    return build_dir / ("geo-worker.exe" if target == "windows-amd64" else "geo-worker")


def _inspect_native(worker: Path, target: str) -> None:
    if target == "darwin-arm64":
        result = subprocess.run(["otool", "-l", str(worker)], check=True, capture_output=True, text=True).stdout
        versions = re.findall(r"\bminos\s+(\d+\.\d+)", result)
        if versions and any(tuple(map(int, version.split("."))) > (13, 0) for version in versions):
            raise RuntimeError(f"worker requires macOS newer than the wheel tag: {versions}")
        subprocess.run(["otool", "-L", str(worker)], check=True)
    elif target == "linux-amd64":
        subprocess.run(["readelf", "--version-info", str(worker)], check=True)
    else:
        dumpbin = shutil.which("dumpbin")
        if not dumpbin:
            raise RuntimeError("dumpbin is required to inspect Windows worker DLL and CRT imports")
        subprocess.run([dumpbin, "/DEPENDENTS", str(worker)], check=True)


def _verify_wheel(wheel: Path, expected_digest: str) -> None:
    from hashlib import sha256

    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        records = [name for name in names if name.endswith(".dist-info/RECORD")]
        metadata_paths = [name for name in names if name.endswith(".dist-info/WHEEL")]
        workers = [name for name in names if name.endswith("/bin/geo-worker") or name.endswith("/bin/geo-worker.exe")]
        if len(records) != 1 or len(metadata_paths) != 1 or len(workers) != 1:
            raise RuntimeError("wheel must contain one WHEEL, RECORD and private worker")
        wheel_metadata = archive.read(metadata_paths[0]).decode()
        if "Tag: py3-none-any" in wheel_metadata or "Root-Is-Purelib: true" in wheel_metadata:
            raise RuntimeError("native worker wheel is incorrectly marked universal or pure")
        if sha256(archive.read(workers[0])).hexdigest() != expected_digest:
            raise RuntimeError("wheel worker digest differs from native build output")
        info = archive.getinfo(workers[0])
        if not workers[0].endswith(".exe") and (info.external_attr >> 16) & 0o111 != 0o111:
            raise RuntimeError("Unix worker does not have executable mode in wheel")
        import csv
        import io

        record_rows = list(csv.reader(io.StringIO(archive.read(records[0]).decode())))
        import base64

        for path, digest, size in record_rows:
            if not digest:
                continue
            data = archive.read(path)
            actual = "sha256=" + base64.urlsafe_b64encode(sha256(data).digest()).decode().rstrip("=")
            if digest != actual or size != str(len(data)):
                raise RuntimeError(f"invalid wheel RECORD entry: {path}")


def _version() -> str:
    import tomllib

    with (ROOT / "pyproject.toml").open("rb") as stream:
        return tomllib.load(stream)["project"]["version"]


def main() -> int:
    try:
        print(build())
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"wheel build failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

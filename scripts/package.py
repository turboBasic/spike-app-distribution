#!/usr/bin/env python3
"""Stage the verified wheel and locked dependencies inside the pinned PBS runtime."""

import hashlib
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tomllib
import zipfile
from email.parser import BytesParser, Parser
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.preflight import verify_digest
from scripts.wheel import TARGETS as WHEEL_TARGETS, _verify_wheel, wheel_artifact, worker_artifact

TARGETS = {
    host: wheel_target
    for host, (wheel_target, _) in WHEEL_TARGETS.items()
}
LAUNCHER = "portable-geo-spike.exe" if platform.system() == "Windows" else "portable-geo-spike"
ARCHIVES = {
    "darwin-arm64": (".tar.gz", "tar.gz"),
    "linux-amd64": (".tar.gz", "tar.gz"),
    "windows-amd64": (".zip", "zip"),
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _python_executable(root: Path) -> Path:
    candidates = [*root.rglob("python3.13"), *root.rglob("python.exe")]
    candidates = [path for path in candidates if path.is_file()]
    if len(candidates) != 1:
        raise RuntimeError(f"expected one PBS Python 3.13 executable, found {len(candidates)}")
    return candidates[0]


def _probe(python: Path) -> dict[str, object]:
    code = (
        "import json, platform, sys, sysconfig; "
        "print(json.dumps({'version': platform.python_version(), 'os': platform.system(), "
        "'architecture': platform.machine(), 'executable': sys.executable, "
        "'paths': {key: sysconfig.get_path(key) for key in ('purelib', 'platlib', 'scripts', 'data')}}))"
    )
    return json.loads(subprocess.check_output([str(python), "-I", "-c", code], text=True, encoding="utf-8"))


def _wheel_identity(wheel: Path) -> tuple[str, str]:
    with zipfile.ZipFile(wheel) as archive:
        metadata_paths = [name for name in archive.namelist() if name.endswith(".dist-info/METADATA")]
        if len(metadata_paths) != 1:
            raise RuntimeError(f"expected one wheel METADATA file, found {len(metadata_paths)}")
        metadata = Parser().parsestr(archive.read(metadata_paths[0]).decode())
    if not metadata.get("Name") or not metadata.get("Version"):
        raise RuntimeError("wheel metadata is missing its distribution name or version")
    return metadata["Name"], metadata["Version"]


def _remove_direct_wheel_reference(site_packages: Path, name: str, version: str) -> None:
    normalize = lambda value: re.sub(r"[-_.]+", "-", value).lower()
    matches = []
    for metadata_path in site_packages.glob("*.dist-info/METADATA"):
        metadata = BytesParser().parsebytes(metadata_path.read_bytes())
        if normalize(metadata.get("Name", "")) == normalize(name) and metadata.get("Version") == version:
            matches.append(metadata_path.parent / "direct_url.json")
    if len(matches) != 1:
        raise RuntimeError(f"expected one installed {name} {version} metadata directory, found {len(matches)}")
    matches[0].unlink(missing_ok=True)


def _archive_root(name: str, version: str, target: str) -> str:
    for part in (name, version, target):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", part) or part in {".", ".."}:
            raise RuntimeError(f"unsafe archive root component: {part!r}")
    return f"{name}-{version}-{target}"


def _member_name(root: str, relative: Path) -> str:
    member = PurePosixPath(root, *relative.parts)
    if member.is_absolute() or any(part in {"", ".", ".."} for part in member.parts):
        raise RuntimeError(f"unsafe archive path: {relative}")
    return member.as_posix()


def _strings(value: object):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for nested in value.values():
            yield from _strings(nested)
    elif isinstance(value, list):
        for nested in value:
            yield from _strings(nested)


def _validate_staging(staging: Path, target: str, root: str) -> None:
    launcher_name = "portable-geo-spike.exe" if target == "windows-amd64" else "portable-geo-spike"
    launcher = staging / "bin" / launcher_name
    if not (staging / "runtime").is_dir() or not any((staging / "LICENSES").rglob("*")):
        raise RuntimeError("staging is missing runtime or LICENSES")
    if not launcher.is_file() or {path.name for path in (staging / "bin").iterdir()} != {launcher_name}:
        raise RuntimeError("staging bin must contain only the public launcher")
    manifest_path = staging / "release-manifest.json"
    if not manifest_path.is_file():
        raise RuntimeError("staging is missing release-manifest.json")
    manifest = json.loads(manifest_path.read_text())
    if manifest.get("target") != target or root != _archive_root(
        manifest.get("distribution", ""), manifest.get("version", ""), target
    ):
        raise RuntimeError("release manifest does not match the archive root")
    build_path = str(staging.parent.resolve()).encode()
    if any(build_path in value.encode() for value in _strings(manifest)):
        raise RuntimeError("release manifest contains a build or staging path")
    if target != "windows-amd64" and not launcher.stat().st_mode & 0o111:
        raise RuntimeError("public launcher is not executable")
    worker_name = "geo-worker.exe" if target == "windows-amd64" else "geo-worker"
    workers = [
        path for path in (staging / "runtime").rglob(worker_name)
        if path.parent.name == "bin" and path.parent.parent.name == "portable_geo_spike"
    ]
    if len(workers) != 1 or _sha256(workers[0]) != manifest.get("worker_sha256"):
        raise RuntimeError("staging worker is missing or differs from the release manifest")
    if target != "windows-amd64" and not workers[0].stat().st_mode & 0o111:
        raise RuntimeError("staged worker is not executable")
    if _sha256(launcher) != manifest.get("launcher_sha256"):
        raise RuntimeError("staging launcher differs from the release manifest")
    for directory in (staging / "runtime").rglob("bin"):
        for path in directory.iterdir():
            if path.is_file() and build_path in path.read_bytes():
                raise RuntimeError(f"runtime script contains a build path: {path.relative_to(staging)}")
    for direct_url in (staging / "runtime").rglob("direct_url.json"):
        if build_path in direct_url.read_bytes():
            raise RuntimeError(f"installed metadata contains a build path: {direct_url.relative_to(staging)}")
    for path in staging.rglob("*"):
        if path.is_symlink() and not path.resolve().is_relative_to(staging.resolve()):
            raise RuntimeError(f"staging symlink escapes package root: {path.relative_to(staging)}")
        _member_name(root, path.relative_to(staging))


def _write_archive(staging: Path, destination: Path, root: str, archive_format: str, target: str) -> Path:
    if archive_format not in {"tar.gz", "zip"}:
        raise RuntimeError(f"unsupported archive format: {archive_format}")
    _validate_staging(staging, target, root)
    temporary = destination.with_name(destination.name + ".tmp")
    temporary.unlink(missing_ok=True)
    paths = sorted(staging.rglob("*"), key=lambda path: path.relative_to(staging).as_posix())
    try:
        if archive_format == "tar.gz":
            with tarfile.open(temporary, "w:gz") as archive:
                archive.add(staging, arcname=root, recursive=False)
                for path in paths:
                    archive.add(path, arcname=_member_name(root, path.relative_to(staging)), recursive=False)
        else:
            with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                root_info = zipfile.ZipInfo(root + "/")
                root_info.external_attr = (stat.S_IFDIR | 0o755) << 16
                archive.writestr(root_info, "")
                for path in paths:
                    name = _member_name(root, path.relative_to(staging))
                    info = zipfile.ZipInfo(name + ("/" if path.is_dir() and not path.is_symlink() else ""))
                    info.create_system = 3
                    info.external_attr = path.lstat().st_mode << 16
                    if path.is_symlink():
                        archive.writestr(info, os.readlink(path))
                    elif path.is_dir():
                        archive.writestr(info, "")
                    else:
                        archive.write(path, name, compress_type=zipfile.ZIP_DEFLATED)
        temporary.replace(destination)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return destination


def _copy_licenses(runtime: Path, licenses: Path) -> None:
    pbs_license = runtime / "python" / "lib" / "python3.13" / "LICENSE.txt"
    if not pbs_license.is_file():
        pbs_license = runtime / "python" / "LICENSE.txt"
    if not pbs_license.is_file():
        raise RuntimeError("PBS license file is missing")
    destination = licenses / "python-build-standalone" / pbs_license.name
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(pbs_license, destination)

    site_packages = next((path for path in runtime.rglob("site-packages") if path.is_dir()), None)
    if site_packages is None:
        raise RuntimeError("PBS site-packages directory is missing")
    markers = {"license", "copying", "notice", "authors"}
    for source in site_packages.rglob("*"):
        if source.is_file() and source.name.split(".", 1)[0].lower() in markers:
            destination = licenses / "python-packages" / source.relative_to(site_packages)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)


def package(target: str | None = None) -> Path:
    host = (platform.system(), platform.machine())
    target = target or TARGETS.get(host)
    if target is None or target != TARGETS.get(host):
        raise RuntimeError(f"unsupported or non-native package target: {target or f'{host[0]}/{host[1]}'}")

    build = ROOT / "tmp" / "build" / target
    evidence = ROOT / "tmp" / "evidence" / target
    preflight_path = evidence / "preflight.json"
    build_path = build / "build.json"
    if not preflight_path.is_file() or not build_path.is_file():
        raise RuntimeError(f"preflight and native build outputs are required for {target}")
    preflight = json.loads(preflight_path.read_text())
    build_manifest = json.loads(build_path.read_text())
    if preflight["target"] != target or build_manifest["target"] != target:
        raise RuntimeError("preflight or native build target does not match")

    target_config = tomllib.loads((ROOT / "scripts" / "targets.toml").read_text())
    config = target_config["targets"][target]
    archive = build / "pbs-install-only.tar.gz"
    if not archive.is_file():
        raise RuntimeError(f"verified PBS archive is missing: run scripts/preflight.py --target {target}")
    verify_digest(archive, config["pbs_sha256"])
    if preflight["pbs_sha256"] != config["pbs_sha256"]:
        raise RuntimeError("preflight PBS digest does not match the pinned target digest")

    wheel = wheel_artifact(build, target)
    wheel_platform = WHEEL_TARGETS[host][1]
    if not wheel.name.endswith(f"-py3-none-{wheel_platform}.whl"):
        raise RuntimeError(f"wheel tag does not match {target}: {wheel.name}")
    wheel_name, wheel_version = _wheel_identity(wheel)
    if wheel_version != build_manifest["version"]:
        raise RuntimeError(f"wheel version does not match native build: {wheel_version}")
    worker = worker_artifact(build, target)
    worker_digest = build_manifest["binaries"]["geo-worker"]["sha256"]
    if _sha256(worker) != worker_digest:
        raise RuntimeError("native worker differs from the recorded build output")
    _verify_wheel(wheel, worker_digest)

    staging = build / "staging"
    working = build / "staging.new"
    if staging.is_symlink() or working.is_symlink():
        raise RuntimeError("refusing to replace a symlink staging directory")
    if working.exists():
        shutil.rmtree(working)
    runtime = working / "runtime"
    runtime.mkdir(parents=True)
    with tarfile.open(archive, "r:gz") as bundle:
        bundle.extractall(runtime, filter="data")

    python = _python_executable(runtime)
    probe = _probe(python)
    expected = target_config["python"]["version"]
    if probe["version"] != expected:
        raise RuntimeError(f"PBS Python mismatch: expected {expected}, got {probe['version']}")
    if (probe["os"], probe["architecture"]) != (config["os"], config["architecture"]):
        raise RuntimeError("PBS runtime platform does not match the configured target")
    for name, value in probe["paths"].items():
        if not Path(value).resolve().is_relative_to(runtime.resolve()):
            raise RuntimeError(f"PBS {name} install path escapes staged runtime: {value}")
    scripts = Path(probe["paths"]["scripts"])
    pbs_scripts = {path.name for path in scripts.iterdir()}

    requirements = build / "runtime-requirements.txt"
    subprocess.run(
        ["uv", "export", "--locked", "--no-dev", "--no-emit-project", "--format", "requirements.txt", "--output-file", str(requirements)],
        cwd=ROOT,
        check=True,
    )
    install_env = dict(os.environ)
    install_env.pop("VIRTUAL_ENV", None)
    install_env.pop("PYTHONHOME", None)
    install_env.pop("PYTHONPATH", None)
    install_env["UV_NO_PROGRESS"] = "1"
    subprocess.run(
        ["uv", "pip", "install", "--python", str(python), "--break-system-packages", "--only-binary", ":all:", "--require-hashes", "-r", str(requirements)],
        cwd=build,
        env=install_env,
        check=True,
    )
    subprocess.run(
        ["uv", "pip", "install", "--python", str(python), "--break-system-packages", "--no-deps", "--no-build", str(wheel)],
        cwd=build,
        env=install_env,
        check=True,
    )
    _remove_direct_wheel_reference(Path(probe["paths"]["purelib"]), wheel_name, wheel_version)

    for path in scripts.iterdir():
        if path.name not in pbs_scripts:
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            else:
                path.unlink()
    launcher_source = build / ("standalone-launcher.exe" if platform.system() == "Windows" else "standalone-launcher")
    launcher_digest = build_manifest["binaries"]["standalone-launcher"]["sha256"]
    if _sha256(launcher_source) != launcher_digest:
        raise RuntimeError("native launcher differs from the recorded build output")
    launcher = working / "bin" / LAUNCHER
    launcher.parent.mkdir(parents=True)
    shutil.copy2(launcher_source, launcher)
    if platform.system() != "Windows":
        launcher.chmod(0o755)

    licenses = working / "LICENSES"
    _copy_licenses(runtime, licenses)
    launcher_digest = build_manifest["binaries"]["standalone-launcher"]["sha256"]
    wheel_digest = _sha256(wheel)
    root = _archive_root(wheel_name, wheel_version, target)
    release_manifest = {
        "distribution": wheel_name,
        "version": wheel_version,
        "target": target,
        "platform": {"os": config["os"], "architecture": config["architecture"]},
        "python_version": expected,
        "pbs_sha256": config["pbs_sha256"],
        "wheel_sha256": wheel_digest,
        "worker_sha256": worker_digest,
        "launcher_sha256": launcher_digest,
    }
    (working / "release-manifest.json").write_text(json.dumps(release_manifest, indent=2) + "\n")
    if staging.exists():
        shutil.rmtree(staging)
    working.replace(staging)
    python = _python_executable(staging / "runtime")
    probe = _probe(python)
    launcher = staging / "bin" / LAUNCHER
    suffix, archive_format = ARCHIVES[target]
    archive = _write_archive(staging, build / f"{root}{suffix}", root, archive_format, target)
    result = {
        "target": target,
        "version": build_manifest["version"],
        "python": str(python),
        "paths": probe["paths"],
        "wheel": str(wheel),
        "wheel_sha256": wheel_digest,
        "worker_sha256": worker_digest,
        "archive": str(archive),
        "launcher": str(launcher),
        "pbs_sha256": config["pbs_sha256"],
    }
    (build / "package.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    return staging


def main() -> int:
    try:
        package()
    except (OSError, RuntimeError, KeyError, ValueError, subprocess.CalledProcessError, tarfile.TarError, zipfile.BadZipFile) as error:
        print(f"package failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

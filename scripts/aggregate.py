#!/usr/bin/env python3
"""Validate tested target artifacts and assemble a release bundle."""

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import tarfile
import tempfile
import tomllib
import zipfile
from email.parser import Parser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.wheel import TARGETS as WHEEL_TARGETS, _verify_wheel

PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
CONFIG = tomllib.loads((ROOT / "scripts/targets.toml").read_text())
TARGETS = CONFIG["targets"]
WHEEL_PLATFORMS = {target: platform for target, platform in WHEEL_TARGETS.values()}
ARCHIVE_SUFFIXES = {"darwin-arm64": ".tar.gz", "linux-amd64": ".tar.gz", "windows-amd64": ".zip"}
RUNNER_LABELS = {
    "darwin-arm64": {"macos-15", "macos-26"},
    "linux-amd64": {"ubuntu-24.04"},
    "windows-amd64": {"windows-2022", "windows-2025"},
}
HEX_SHA256 = re.compile(r"[0-9a-f]{64}")
RELEASE_TAG = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load_json(path: Path) -> dict[str, object]:
    if path.is_symlink() or not path.is_file():
        raise RuntimeError(f"required artifact metadata is missing: {path.name}")
    try:
        result = json.loads(path.read_text())
    except (OSError, ValueError) as error:
        raise RuntimeError(f"invalid JSON in {path.name}: {error}") from error
    if not isinstance(result, dict):
        raise RuntimeError(f"expected an object in {path.name}")
    return result


def _path_basename(value: object, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise RuntimeError(f"{label} path is missing")
    return value.replace("\\", "/").rsplit("/", 1)[-1]


def _normalize_name(value: str, separator: str = "-") -> str:
    return re.sub(r"[-_.]+", separator, value).lower()


def _target_files(directory: Path, target: str, wheel_name: str) -> tuple[Path, Path]:
    wheel_files = sorted(path for path in directory.rglob("*.whl") if path.is_file())
    if any(path.is_symlink() for path in wheel_files):
        raise RuntimeError(f"{target}: wheel artifacts must not be symlinks")
    selected = [path for path in wheel_files if path.name == wheel_name]
    if len(selected) != 1:
        raise RuntimeError(f"{target}: expected one tested wheel named {wheel_name}, found {len(selected)}")
    if target == "linux-amd64":
        # CI uploads the original wheel beside the repaired, tested manylinux wheel.
        original_name = wheel_name.removesuffix("manylinux_2_28_x86_64.whl") + "linux_x86_64.whl"
        allowed_wheels = {wheel_name, original_name}
    else:
        allowed_wheels = {wheel_name}
    if any(path.name not in allowed_wheels for path in wheel_files):
        raise RuntimeError(f"{target}: unexpected wheel input")
    if sum(path.name != wheel_name for path in wheel_files) > 1:
        raise RuntimeError(f"{target}: duplicate original wheel input")
    archives = sorted(
        path for path in directory.rglob("*")
        if path.is_file() and (path.name.endswith(".tar.gz") or path.name.endswith(".zip"))
    )
    if len(archives) != 1:
        raise RuntimeError(f"{target}: expected one archive, found {len(archives)}")
    for path in (*selected, *archives):
        if path.is_symlink():
            raise RuntimeError(f"{target}: artifact must not be a symlink: {path.name}")
    return selected[0], archives[0]


def _wheel_metadata(path: Path, target: str, distribution: str, version: str) -> None:
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)):
                raise RuntimeError(f"{target}: wheel contains duplicate paths")
            metadata_paths = [name for name in names if name.endswith(".dist-info/METADATA")]
            wheel_paths = [name for name in names if name.endswith(".dist-info/WHEEL")]
            if len(metadata_paths) != 1 or len(wheel_paths) != 1:
                raise RuntimeError(f"{target}: wheel must contain one METADATA and WHEEL")
            metadata = Parser().parsestr(archive.read(metadata_paths[0]).decode())
            if _normalize_name(metadata.get("Name", "")) != _normalize_name(distribution):
                raise RuntimeError(f"{target}: wheel distribution does not match project metadata")
            if len(metadata.get_all("Name", [])) != 1 or len(metadata.get_all("Version", [])) != 1:
                raise RuntimeError(f"{target}: wheel metadata must have one Name and Version")
            if metadata.get("Version") != version:
                raise RuntimeError(f"{target}: wheel version does not match release tag")
            tags = [line.removeprefix("Tag: ") for line in archive.read(wheel_paths[0]).decode().splitlines() if line.startswith("Tag: ")]
            expected_tag = f"py3-none-{WHEEL_PLATFORMS[target]}"
            expected_name = f"{_normalize_name(distribution, '_')}-{version}-{expected_tag}.whl"
            if tags != [expected_tag] or path.name != expected_name:
                raise RuntimeError(f"{target}: wheel filename or platform tag is invalid")
    except (OSError, UnicodeDecodeError, zipfile.BadZipFile) as error:
        raise RuntimeError(f"{target}: unreadable wheel: {error}") from error


def _safe_member(name: str, target: str) -> None:
    if "\\" in name or name.startswith("/") or any(part in {"", ".", ".."} for part in name.split("/")):
        raise RuntimeError(f"{target}: unsafe archive member: {name}")


def _archive_contents(path: Path, target: str, expected_root: str) -> tuple[dict[str, object], bytes, list[dict[str, object]]]:
    manifest_path = f"{expected_root}/release-manifest.json"
    launcher_path = f"{expected_root}/bin/portable-geo-spike" + (".exe" if target == "windows-amd64" else "")
    license_prefix = f"{expected_root}/LICENSES/"
    license_records: list[dict[str, object]] = []
    try:
        if path.name.endswith(".zip"):
            with zipfile.ZipFile(path) as archive:
                infos = archive.infolist()
                names = [info.filename.rstrip("/") for info in infos]
                if len(names) != len(set(names)):
                    raise RuntimeError(f"{target}: archive contains duplicate paths")
                for info in infos:
                    _safe_member(info.filename.rstrip("/"), target)
                if names.count(manifest_path) != 1 or names.count(launcher_path) != 1:
                    raise RuntimeError(f"{target}: archive is missing its release manifest or launcher")
                by_name = {info.filename.rstrip("/"): info for info in infos}
                for name in (manifest_path, launcher_path):
                    info = by_name[name]
                    mode = info.external_attr >> 16
                    if info.is_dir() or stat.S_ISLNK(mode) or (mode and stat.S_IFMT(mode) not in {0, stat.S_IFREG}):
                        raise RuntimeError(f"{target}: {name} is not a regular file")
                manifest = json.loads(archive.read(by_name[manifest_path]))
                launcher = archive.read(by_name[launcher_path])
                for info in infos:
                    name = info.filename.rstrip("/")
                    if name.startswith(license_prefix) and not info.is_dir():
                        mode = info.external_attr >> 16
                        if stat.S_ISLNK(mode) or (mode and stat.S_IFMT(mode) not in {0, stat.S_IFREG}):
                            raise RuntimeError(f"{target}: license inventory contains a non-file")
                        data = archive.read(info)
                        license_records.append({
                            "path": name[len(expected_root) + 1:], "bytes": len(data), "sha256": _digest(data),
                        })
        else:
            with tarfile.open(path, "r:gz") as archive:
                members = archive.getmembers()
                names = [member.name.rstrip("/") for member in members]
                if len(names) != len(set(names)):
                    raise RuntimeError(f"{target}: archive contains duplicate paths")
                for name in names:
                    _safe_member(name, target)
                if names.count(manifest_path) != 1 or names.count(launcher_path) != 1:
                    raise RuntimeError(f"{target}: archive is missing its release manifest or launcher")
                by_name = {member.name.rstrip("/"): member for member in members}
                manifest_member = by_name[manifest_path]
                launcher_member = by_name[launcher_path]
                if not manifest_member.isfile() or not launcher_member.isfile():
                    raise RuntimeError(f"{target}: release manifest or launcher is not a regular file")
                manifest_stream = archive.extractfile(manifest_member)
                launcher_stream = archive.extractfile(launcher_member)
                if manifest_stream is None or launcher_stream is None:
                    raise RuntimeError(f"{target}: could not read release manifest or launcher")
                manifest = json.loads(manifest_stream.read())
                launcher = launcher_stream.read()
                for name, member in by_name.items():
                    if name.startswith(license_prefix) and not member.isdir():
                        if not member.isfile():
                            raise RuntimeError(f"{target}: license inventory contains a non-file")
                        stream = archive.extractfile(member)
                        if stream is None:
                            raise RuntimeError(f"{target}: could not read license file {name}")
                        data = stream.read()
                        license_records.append({
                            "path": name[len(expected_root) + 1:], "bytes": len(data), "sha256": _digest(data),
                        })
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, tarfile.TarError, zipfile.BadZipFile) as error:
        raise RuntimeError(f"{target}: unreadable archive: {error}") from error
    if not isinstance(manifest, dict):
        raise RuntimeError(f"{target}: archive release manifest must be an object")
    if not license_records:
        raise RuntimeError(f"{target}: archive has no license files")
    return manifest, launcher, sorted(license_records, key=lambda item: str(item["path"]))


def _recorded_artifacts(evidence: dict[str, object], wheel: Path, archive: Path, target: str) -> dict[str, dict[str, object]]:
    records = evidence.get("artifacts")
    if not isinstance(records, list) or len(records) != 2 or not all(isinstance(item, dict) for item in records):
        raise RuntimeError(f"{target}: CI evidence must record exactly one wheel and one archive")
    by_name = {item.get("name"): item for item in records}
    if len(by_name) != 2 or set(by_name) != {wheel.name, archive.name}:
        raise RuntimeError(f"{target}: CI evidence artifact names do not match the supplied files")
    result = {}
    for kind, path in (("wheel", wheel), ("archive", archive)):
        record = by_name[path.name]
        expected_digest = record.get("sha256")
        if not isinstance(expected_digest, str) or not HEX_SHA256.fullmatch(expected_digest):
            raise RuntimeError(f"{target}: invalid recorded {kind} SHA-256")
        if record.get("bytes") != path.stat().st_size or _sha256(path) != expected_digest:
            raise RuntimeError(f"{target}: {kind} hash mismatch against CI evidence")
        result[kind] = {"filename": path.name, "bytes": path.stat().st_size, "sha256": expected_digest}
    return result


def _validate_target(artifacts: Path, target: str, version: str, distribution: str) -> tuple[dict[str, object], list[dict[str, object]], dict[str, Path]]:
    directory = artifacts / target
    if directory.is_symlink() or not directory.is_dir():
        raise RuntimeError(f"missing target artifact set: {target}")
    build = _load_json(directory / "build.json")
    package = _load_json(directory / "package.json")
    evidence = _load_json(directory / "ci-evidence.json")
    wheel_name = _path_basename(package.get("wheel"), "wheel")
    wheel, archive = _target_files(directory, target, wheel_name)
    config = TARGETS[target]
    expected_archive = f"{distribution}-{version}-{target}{ARCHIVE_SUFFIXES[target]}"

    if build.get("target") != target:
        raise RuntimeError(f"{target}: build target does not match")
    if package.get("target") != target or evidence.get("target") != target:
        raise RuntimeError(f"{target}: package or CI evidence target does not match")
    if (build.get("os"), build.get("architecture")) != (config["os"], config["architecture"]):
        raise RuntimeError(f"{target}: build platform does not match configured target")
    if evidence.get("platform") != {"os": config["os"], "architecture": config["architecture"]}:
        raise RuntimeError(f"{target}: CI evidence platform does not match configured target")
    for label, value in (("build", build.get("version")), ("worker", build.get("worker_version")),
                         ("package", package.get("version"))):
        if value != version:
            raise RuntimeError(f"{target}: {label} version does not match release tag")
    versions = evidence.get("versions")
    if not isinstance(versions, dict) or versions.get("application") != version or versions.get("pbs_python") != CONFIG["python"]["version"]:
        raise RuntimeError(f"{target}: CI evidence version does not match release metadata")
    required_versions = ("runner_label", "python", "uv", "rustc", "cargo", "mise", "host_platform")
    if any(not isinstance(versions.get(key), str) or not versions[key] for key in required_versions):
        raise RuntimeError(f"{target}: CI evidence is missing tool or runner versions")
    if versions["runner_label"] not in RUNNER_LABELS[target]:
        raise RuntimeError(f"{target}: CI runner label is not supported for this target")
    dependencies = versions.get("dependencies")
    timings = evidence.get("timings_seconds")
    if not isinstance(dependencies, dict) or not isinstance(timings, dict) or any(
        not isinstance(value, (int, float)) or value < 0 for value in timings.values()
    ):
        raise RuntimeError(f"{target}: CI evidence dependencies or timings are invalid")
    if not archive.name == expected_archive:
        raise RuntimeError(f"{target}: archive name does not match release target and version")
    expected_wheel = f"{_normalize_name(distribution, '_')}-{version}-py3-none-{WHEEL_PLATFORMS[target]}.whl"
    if wheel.name != expected_wheel:
        raise RuntimeError(f"{target}: wheel name does not match release target and version")
    if _path_basename(package.get("wheel"), "wheel") != wheel.name or _path_basename(package.get("archive"), "archive") != archive.name:
        raise RuntimeError(f"{target}: package record paths do not match the supplied artifacts")

    binaries = build.get("binaries")
    if not isinstance(binaries, dict):
        raise RuntimeError(f"{target}: build binary hashes are missing")
    worker = binaries.get("geo-worker", {}).get("sha256") if isinstance(binaries.get("geo-worker"), dict) else None
    launcher_digest = binaries.get("standalone-launcher", {}).get("sha256") if isinstance(binaries.get("standalone-launcher"), dict) else None
    if not isinstance(worker, str) or not HEX_SHA256.fullmatch(worker) or not isinstance(launcher_digest, str) or not HEX_SHA256.fullmatch(launcher_digest):
        raise RuntimeError(f"{target}: build binary hashes are invalid")
    if package.get("worker_sha256") != worker:
        raise RuntimeError(f"{target}: package worker hash does not match build output")

    try:
        _wheel_metadata(wheel, target, distribution, version)
        _verify_wheel(wheel, worker)
    except (RuntimeError, zipfile.BadZipFile, KeyError) as error:
        raise RuntimeError(f"{target}: invalid wheel: {error}") from error
    wheel_digest = _sha256(wheel)
    if package.get("wheel_sha256") != wheel_digest:
        raise RuntimeError(f"{target}: wheel hash does not match package record")
    recorded = _recorded_artifacts(evidence, wheel, archive, target)
    if recorded["wheel"]["sha256"] != wheel_digest:
        raise RuntimeError(f"{target}: wheel hash does not match CI evidence")
    if package.get("pbs_sha256") != config["pbs_sha256"]:
        raise RuntimeError(f"{target}: package PBS hash does not match pinned input")

    expected_root = f"{distribution}-{version}-{target}"
    release, launcher, licenses = _archive_contents(archive, target, expected_root)
    release_platform = {"os": config["os"], "architecture": config["architecture"]}
    expected_release = {
        "target": target,
        "distribution": distribution,
        "version": version,
        "platform": release_platform,
        "python_version": CONFIG["python"]["version"],
        "pbs_sha256": config["pbs_sha256"],
        "wheel_sha256": wheel_digest,
        "worker_sha256": worker,
        "launcher_sha256": launcher_digest,
    }
    if any(release.get(key) != value for key, value in expected_release.items()):
        raise RuntimeError(f"{target}: archive release manifest does not match tested build metadata")
    if _digest(launcher) != launcher_digest:
        raise RuntimeError(f"{target}: archived launcher hash does not match build output")

    python_version = versions["pbs_python"]
    manifest = {
        "platform": {**release_platform, "rust_target": config["rust"]},
        "python_build_standalone": {
            "version": python_version,
            "release": CONFIG["python"]["pbs_release"],
            "sha256": config["pbs_sha256"],
        },
        "versions": {key: value for key, value in versions.items() if key not in {"application", "pbs_python"}},
        "timings_seconds": evidence.get("timings_seconds", {}),
        "binaries": {"geo-worker": worker, "standalone-launcher": launcher_digest},
        "artifacts": recorded,
    }
    return manifest, licenses, {"wheel": wheel, "archive": archive}


def _write(output: Path, tag: str, distribution: str, targets: dict[str, dict[str, object]],
           license_files: dict[str, list[dict[str, object]]], artifacts: dict[str, dict[str, Path]]) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=f".{output.name}.tmp-", dir=output.parent))
    try:
        for target in sorted(artifacts):
            for path in artifacts[target].values():
                shutil.copyfile(path, temporary / path.name)
        build_manifest = {
            "tag": tag,
            "distribution": distribution,
            "version": tag[1:],
            "targets": targets,
        }
        (temporary / "build-manifest.json").write_text(json.dumps(build_manifest, indent=2, sort_keys=True) + "\n")
        (temporary / "LICENSES.json").write_text(json.dumps({"targets": license_files}, indent=2, sort_keys=True) + "\n")
        notes = [f"# {distribution} {tag}", "", "Tested artifacts:", ""]
        for target in sorted(targets):
            for kind in ("wheel", "archive"):
                artifact = targets[target]["artifacts"][kind]
                notes.append(f"- {target}: `{artifact['filename']}` — SHA-256 `{artifact['sha256']}`")
        (temporary / "RELEASE_NOTES.md").write_text("\n".join(notes) + "\n")
        checksums = [
            f"{_sha256(path)}  {path.name}"
            for path in sorted(temporary.iterdir(), key=lambda item: item.name)
            if path.is_file()
        ]
        (temporary / "SHA256SUMS").write_text("\n".join(checksums) + "\n")
        if output.exists() or output.is_symlink():
            raise RuntimeError(f"output directory already exists: {output}")
        os.replace(temporary, output)
    except BaseException:
        shutil.rmtree(temporary, ignore_errors=True)
        raise


def aggregate(artifacts_dir: Path, tag: str, output_dir: Path) -> dict[str, object]:
    match = RELEASE_TAG.fullmatch(tag)
    if not match:
        raise RuntimeError(f"release tag must be strict vX.Y.Z: {tag}")
    version = ".".join(match.groups())
    if version != PROJECT["version"]:
        raise RuntimeError(f"tag version {version} does not match project version {PROJECT['version']}")
    if artifacts_dir.is_symlink() or not artifacts_dir.is_dir():
        raise RuntimeError(f"artifact directory does not exist: {artifacts_dir}")
    entries = list(artifacts_dir.iterdir())
    if any(path.is_file() or path.is_symlink() for path in entries):
        raise RuntimeError("artifact directory must contain only one directory per target")
    found = {path.name for path in entries}
    expected = set(TARGETS)
    if found - expected:
        raise RuntimeError(f"unexpected target artifacts, including possible duplicates: {sorted(found - expected)}")
    if expected - found:
        raise RuntimeError(f"missing target artifacts: {sorted(expected - found)}")
    output_dir = output_dir.absolute()
    if output_dir.exists() or output_dir.is_symlink():
        raise RuntimeError(f"output directory already exists: {output_dir}")
    if output_dir == artifacts_dir.absolute() or artifacts_dir.absolute() in output_dir.parents:
        raise RuntimeError("output directory must be outside the input artifact directory")

    target_manifest = {}
    license_files = {}
    artifact_files = {}
    for target in sorted(TARGETS):
        target_manifest[target], license_files[target], artifact_files[target] = _validate_target(
            artifacts_dir, target, version, PROJECT["name"]
        )
    _write(output_dir, tag, PROJECT["name"], target_manifest, license_files, artifact_files)
    return {"tag": tag, "output": str(output_dir), "targets": target_manifest}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts-dir", type=Path, required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        result = aggregate(args.artifacts_dir, args.tag, args.output_dir)
    except (OSError, RuntimeError, tarfile.TarError, zipfile.BadZipFile) as error:
        print(f"aggregation failed: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

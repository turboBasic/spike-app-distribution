#!/usr/bin/env python3
"""Validate a successful TestPyPI release run and its promotion bundle."""

import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

TAG_PATTERN = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
SHA256_PATTERN = re.compile(r"[0-9a-f]{64}")
RELEASE_WORKFLOW = ".github/workflows/release.yml"
TARGETS = {
    "darwin-arm64": "macosx_13_0_arm64",
    "linux-amd64": "manylinux_2_28_x86_64",
    "windows-amd64": "win_amd64",
}


def _read_json(path: Path) -> dict[str, object]:
    try:
        value = json.loads(path.read_text())
    except (OSError, ValueError) as error:
        raise ValueError(f"could not read JSON object from {path}: {error}") from error
    if not isinstance(value, dict):
        raise ValueError(f"expected a JSON object in {path}")
    return value


def validate_source(
    repository: str,
    source_run_id: int,
    tag: str,
    dispatch_ref: str,
    run: dict[str, object],
    workflow: dict[str, object],
    artifact_response: dict[str, object],
) -> tuple[str, str]:
    match = TAG_PATTERN.fullmatch(tag)
    if not match:
        raise ValueError(f"tag must be strict vX.Y.Z: {tag}")
    if dispatch_ref != f"refs/tags/{tag}":
        raise ValueError("dispatch ref must be the requested version tag")
    if run.get("id") != source_run_id:
        raise ValueError("GitHub API returned a different source run")
    if run.get("repository", {}).get("full_name") != repository:
        raise ValueError("source run belongs to a different repository")
    if run.get("workflow_id") != workflow.get("id") or workflow.get("path") != RELEASE_WORKFLOW:
        raise ValueError("source run did not use release.yml")
    if run.get("event") != "push" or run.get("head_branch") != tag:
        raise ValueError("source run was not a push for the requested tag")
    if run.get("status") != "completed" or run.get("conclusion") != "success":
        raise ValueError("source release run did not conclude successfully")
    head_sha = run.get("head_sha")
    if not isinstance(head_sha, str) or not re.fullmatch(r"[0-9a-f]{40,64}", head_sha):
        raise ValueError("source run is missing a valid commit SHA")

    expected_name = f"portable-python-release-{tag}-{head_sha}"
    artifacts = artifact_response.get("artifacts")
    if not isinstance(artifacts, list):
        raise ValueError("source run artifact list is invalid")
    matches = [artifact for artifact in artifacts if isinstance(artifact, dict) and artifact.get("name") == expected_name]
    if len(matches) != 1 or matches[0].get("expired") is not False:
        raise ValueError(f"source run must contain one unexpired {expected_name} artifact")
    return expected_name, head_sha


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _expected_wheel(target: str, version: str) -> str:
    return f"portable_geo_spike-{version}-py3-none-{TARGETS[target]}.whl"


def select_target_wheel(manifest: dict[str, object], target: str) -> dict[str, str]:
    if target not in TARGETS:
        raise ValueError(f"unsupported registry smoke target: {target}")
    targets = manifest.get("targets")
    target_data = targets.get(target) if isinstance(targets, dict) else None
    artifacts = target_data.get("artifacts") if isinstance(target_data, dict) else None
    wheel = artifacts.get("wheel") if isinstance(artifacts, dict) else None
    version = manifest.get("version")
    if not isinstance(version, str) or not re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", version):
        raise ValueError("aggregate manifest version is invalid")
    if not isinstance(wheel, dict):
        raise ValueError(f"aggregate manifest is missing the {target} wheel")
    filename = wheel.get("filename")
    digest = wheel.get("sha256")
    if filename != _expected_wheel(target, version) or not isinstance(digest, str) or not SHA256_PATTERN.fullmatch(digest):
        raise ValueError(f"aggregate manifest wheel record is invalid for {target}")
    return {"filename": filename, "version": version, "sha256": digest}


def verify_target_wheel(path: Path, manifest: dict[str, object], target: str) -> dict[str, str]:
    record = select_target_wheel(manifest, target)
    if path.is_symlink() or not path.is_file() or path.name != record["filename"]:
        raise ValueError(f"registry returned an unexpected wheel for {target}")
    if _sha256(path) != record["sha256"]:
        raise ValueError(f"registry wheel digest differs from the aggregate manifest for {target}")
    return record


def validate_bundle(bundle_dir: Path, tag: str, wheel_dir: Path) -> list[Path]:
    match = TAG_PATTERN.fullmatch(tag)
    if not match:
        raise ValueError(f"tag must be strict vX.Y.Z: {tag}")
    version = ".".join(match.groups())
    if bundle_dir.is_symlink() or not bundle_dir.is_dir():
        raise ValueError("aggregate bundle directory is missing")

    entries: dict[str, str] = {}
    for line in (bundle_dir / "SHA256SUMS").read_text().splitlines():
        parts = line.split("  ", 1)
        if len(parts) != 2 or not SHA256_PATTERN.fullmatch(parts[0]) or not parts[1] or "/" in parts[1] or "\\" in parts[1]:
            raise ValueError("SHA256SUMS contains an invalid entry")
        if parts[1] in entries:
            raise ValueError("SHA256SUMS contains duplicate filenames")
        entries[parts[1]] = parts[0]

    manifest_path = bundle_dir / "build-manifest.json"
    manifest = _read_json(manifest_path)
    if manifest.get("tag") != tag or manifest.get("version") != version:
        raise ValueError("aggregate manifest tag or version does not match the requested tag")
    if manifest.get("distribution") != "portable-geo-spike":
        raise ValueError("aggregate manifest distribution does not match")
    targets = manifest.get("targets")
    if not isinstance(targets, dict) or set(targets) != set(TARGETS):
        raise ValueError("aggregate manifest does not contain exactly the expected targets")

    expected_files = {"build-manifest.json", "LICENSES.json", "RELEASE_NOTES.md"}
    wheels: list[Path] = []
    for target in TARGETS:
        target_data = targets[target]
        artifacts = target_data.get("artifacts") if isinstance(target_data, dict) else None
        wheel = artifacts.get("wheel") if isinstance(artifacts, dict) else None
        archive = artifacts.get("archive") if isinstance(artifacts, dict) else None
        if not isinstance(wheel, dict) or not isinstance(archive, dict):
            raise ValueError(f"aggregate manifest is missing artifacts for {target}")
        wheel_name = _expected_wheel(target, version)
        if wheel.get("filename") != wheel_name or archive.get("filename") != f"portable-geo-spike-{version}-{target}{'.zip' if target == 'windows-amd64' else '.tar.gz'}":
            raise ValueError(f"aggregate manifest artifact filenames do not match {target}")
        for artifact in (wheel, archive):
            filename = artifact.get("filename")
            digest = artifact.get("sha256")
            if not isinstance(filename, str) or not isinstance(digest, str) or not SHA256_PATTERN.fullmatch(digest):
                raise ValueError(f"aggregate manifest has an invalid artifact digest for {target}")
            if entries.get(filename) != digest:
                raise ValueError(f"aggregate checksum does not match manifest for {filename}")
            expected_files.add(filename)
        wheels.append(bundle_dir / wheel_name)

    if set(entries) != expected_files:
        raise ValueError("aggregate checksum file set does not match the expected bundle")
    for filename, digest in entries.items():
        path = bundle_dir / filename
        if path.is_symlink() or not path.is_file() or _sha256(path) != digest:
            raise ValueError(f"aggregate bundle digest verification failed for {filename}")

    if any(not wheel.is_file() for wheel in wheels):
        raise ValueError("aggregate bundle is missing an expected wheel")
    if wheel_dir.exists():
        raise ValueError(f"wheel output directory already exists: {wheel_dir}")
    wheel_dir.mkdir(parents=True)
    for wheel in wheels:
        shutil.copyfile(wheel, wheel_dir / wheel.name)
    return wheels


def _validate_source_command(args: argparse.Namespace) -> int:
    try:
        artifact_name, head_sha = validate_source(
            args.repository,
            args.source_run_id,
            args.tag,
            args.dispatch_ref,
            _read_json(args.run),
            _read_json(args.workflow),
            _read_json(args.artifacts),
        )
    except (OSError, ValueError) as error:
        print(f"source validation failed: {error}", file=sys.stderr)
        return 1
    if args.output:
        args.output.write_text(f"artifact_name={artifact_name}\nhead_sha={head_sha}\n")
    else:
        print(json.dumps({"artifact_name": artifact_name, "head_sha": head_sha}))
    return 0


def _validate_bundle_command(args: argparse.Namespace) -> int:
    try:
        wheels = validate_bundle(args.bundle_dir, args.tag, args.wheel_dir)
    except (OSError, ValueError) as error:
        print(f"bundle validation failed: {error}", file=sys.stderr)
        return 1
    print("\n".join(path.name for path in wheels))
    return 0


def _wheel_info_command(args: argparse.Namespace) -> int:
    try:
        record = select_target_wheel(_read_json(args.manifest), args.target)
    except (OSError, ValueError) as error:
        print(f"wheel selection failed: {error}", file=sys.stderr)
        return 1
    if args.output:
        args.output.write_text("".join(f"{key}={value}\n" for key, value in record.items()))
    else:
        print(json.dumps(record))
    return 0


def _verify_wheel_command(args: argparse.Namespace) -> int:
    try:
        record = verify_target_wheel(args.wheel, _read_json(args.manifest), args.target)
    except (OSError, ValueError) as error:
        print(f"registry wheel verification failed: {error}", file=sys.stderr)
        return 1
    print(json.dumps(record))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    source = commands.add_parser("validate-source")
    source.add_argument("--repository", required=True)
    source.add_argument("--source-run-id", type=int, required=True)
    source.add_argument("--tag", required=True)
    source.add_argument("--dispatch-ref", required=True)
    source.add_argument("--run", type=Path, required=True)
    source.add_argument("--workflow", type=Path, required=True)
    source.add_argument("--artifacts", type=Path, required=True)
    source.add_argument("--output", type=Path)
    source.set_defaults(handler=_validate_source_command)
    bundle = commands.add_parser("validate-bundle")
    bundle.add_argument("--bundle-dir", type=Path, required=True)
    bundle.add_argument("--tag", required=True)
    bundle.add_argument("--wheel-dir", type=Path, required=True)
    bundle.set_defaults(handler=_validate_bundle_command)
    wheel_info = commands.add_parser("wheel-info")
    wheel_info.add_argument("--manifest", type=Path, required=True)
    wheel_info.add_argument("--target", required=True)
    wheel_info.add_argument("--output", type=Path)
    wheel_info.set_defaults(handler=_wheel_info_command)
    verify_wheel = commands.add_parser("verify-wheel")
    verify_wheel.add_argument("--manifest", type=Path, required=True)
    verify_wheel.add_argument("--target", required=True)
    verify_wheel.add_argument("--wheel", type=Path, required=True)
    verify_wheel.set_defaults(handler=_verify_wheel_command)
    args = parser.parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    raise SystemExit(main())

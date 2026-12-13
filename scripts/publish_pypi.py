#!/usr/bin/env python3
"""Validate a successful TestPyPI release run and its promotion bundle."""

import argparse
import hashlib
import json
import re
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

TAG_PATTERN = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
SHA256_PATTERN = re.compile(r"[0-9a-f]{64}")
RELEASE_WORKFLOW = ".github/workflows/release.yml"
REQUIRED_SOURCE_JOBS = (
    "TestPyPI wheel publisher",
    "TestPyPI install smoke (darwin-arm64)",
    "TestPyPI install smoke (linux-amd64)",
    "TestPyPI install smoke (windows-amd64)",
)
REQUIRED_SMOKE_SOURCE_JOBS = (
    "validate-version",
    "aggregate",
    "TestPyPI wheel publisher",
)
RECOVERY_RUN_ID = 49162510420
RECOVERY_TAG = "v0.3.0"
REQUIRED_NATIVE_JOBS = (
    "native-builds / linux-amd64",
    "native-builds / darwin-arm64",
    "native-builds / darwin-arm64",
    "native-builds / windows-amd64",
    "native-builds / windows-amd64",
)
TARGETS = {
    "darwin-arm64": "macosx_13_0_arm64",
    "linux-amd64": "manylinux_2_28_x86_64",
    "windows-amd64": "win_amd64",
}
REQUIRED_SMOKE_JOBS = tuple(f"TestPyPI install smoke ({target})" for target in TARGETS)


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
    dispatch_sha: str,
    run: dict[str, object],
    workflow: dict[str, object],
    artifact_response: dict[str, object],
    jobs_response: dict[str, object],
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
    if dispatch_sha != head_sha:
        raise ValueError("dispatch tag does not resolve to the source run commit SHA")

    jobs = jobs_response.get("jobs")
    if not isinstance(jobs, list):
        raise ValueError("source run job list is invalid")
    for expected_name in REQUIRED_SOURCE_JOBS:
        matches = [job for job in jobs if isinstance(job, dict) and job.get("name") == expected_name]
        if len(matches) != 1 or matches[0].get("status") != "completed" or matches[0].get("conclusion") != "success":
            raise ValueError(f"source run job did not succeed: {expected_name}")

    expected_name = f"portable-python-release-{tag}-{head_sha}"
    artifacts = artifact_response.get("artifacts")
    if not isinstance(artifacts, list):
        raise ValueError("source run artifact list is invalid")
    matches = [artifact for artifact in artifacts if isinstance(artifact, dict) and artifact.get("name") == expected_name]
    if len(matches) != 1 or matches[0].get("expired") is not False:
        raise ValueError(f"source run must contain one unexpired {expected_name} artifact")
    return expected_name, head_sha


def validate_smoke_source(repository, source_run_id, tag, run, workflow, artifact_response, jobs_response):
    if source_run_id != RECOVERY_RUN_ID or tag != RECOVERY_TAG:
        raise ValueError(f"smoke recovery is restricted to run {RECOVERY_RUN_ID} and tag {RECOVERY_TAG}")
    if not TAG_PATTERN.fullmatch(tag):
        raise ValueError(f"tag must be strict vX.Y.Z: {tag}")
    if run.get("id") != source_run_id or run.get("repository", {}).get("full_name") != repository:
        raise ValueError("source run belongs to a different repository or run ID")
    if run.get("workflow_id") != workflow.get("id") or workflow.get("path") != RELEASE_WORKFLOW:
        raise ValueError("source run did not use release.yml")
    if run.get("event") != "push" or run.get("head_branch") != tag:
        raise ValueError("source run was not a push for the requested tag")
    if run.get("status") != "completed" or run.get("conclusion") not in {"success", "failure"}:
        raise ValueError("source release run did not complete successfully or with smoke-only failures")
    head_sha = run.get("head_sha")
    if not isinstance(head_sha, str) or not re.fullmatch(r"[0-9a-f]{40,64}", head_sha):
        raise ValueError("source run is missing a valid commit SHA")
    jobs = jobs_response.get("jobs")
    if not isinstance(jobs, list):
        raise ValueError("source run job list is invalid")
    for expected_name in REQUIRED_SMOKE_SOURCE_JOBS:
        matches = [job for job in jobs if isinstance(job, dict) and job.get("name") == expected_name]
        if len(matches) != 1 or matches[0].get("status") != "completed" or matches[0].get("conclusion") != "success":
            raise ValueError(f"source run job did not succeed: {expected_name}")
    native = [job for job in jobs if isinstance(job, dict) and job.get("name", "").startswith("native-builds / ")]
    if sorted(job.get("name") for job in native) != sorted(REQUIRED_NATIVE_JOBS) or any(
        job.get("status") != "completed" or job.get("conclusion") != "success" for job in native
    ):
        raise ValueError("source run must contain the five successful native-builds jobs from the source run")
    smoke = [job for job in jobs if isinstance(job, dict) and job.get("name", "").startswith("TestPyPI install smoke (")]
    if sorted(job.get("name") for job in smoke) != sorted(REQUIRED_SMOKE_JOBS) or any(
        job.get("status") != "completed" or job.get("conclusion") not in {"success", "failure"} for job in smoke
    ):
        raise ValueError("source run must contain three completed TestPyPI smoke jobs")
    failed = [job for job in jobs if isinstance(job, dict) and job.get("conclusion") == "failure"]
    smoke_failed = any(job.get("conclusion") == "failure" for job in smoke)
    if any(job not in smoke for job in failed) or (run.get("conclusion") == "failure") != smoke_failed:
        raise ValueError("source run conclusion must match failures limited to TestPyPI smoke jobs")
    if any(
        job not in smoke and (
            job.get("status") != "completed"
            or job.get("conclusion") != "success"
            and not (job.get("name") == "publish-github-release" and job.get("conclusion") == "skipped")
        )
        for job in jobs
        if isinstance(job, dict)
    ):
        raise ValueError("non-smoke source jobs must succeed; only GitHub Release may be skipped")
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


def plan_missing_wheels(expected: dict[str, str], existing: dict[str, str]) -> list[str]:
    missing = []
    for filename, digest in expected.items():
        present_digest = existing.get(filename)
        if present_digest is None:
            missing.append(filename)
        elif present_digest != digest:
            raise ValueError(f"registry already contains {filename} with a different SHA-256; use a new version")
    return missing


def expected_wheels(manifest: dict[str, object]) -> dict[str, str]:
    return {
        record["filename"]: record["sha256"]
        for target in TARGETS
        for record in (select_target_wheel(manifest, target),)
    }


def registry_file_digests(response: dict[str, object]) -> dict[str, str]:
    urls = response.get("urls")
    if not isinstance(urls, list):
        raise ValueError("registry project version response has no file list")
    files: dict[str, str] = {}
    for item in urls:
        if not isinstance(item, dict):
            raise ValueError("registry project version response contains an invalid file")
        filename = item.get("filename")
        digests = item.get("digests")
        digest = digests.get("sha256") if isinstance(digests, dict) else None
        if not isinstance(filename, str) or not isinstance(digest, str) or not SHA256_PATTERN.fullmatch(digest):
            raise ValueError("registry project version response contains an invalid filename or SHA-256")
        if filename in files:
            raise ValueError(f"registry project version response repeats {filename}")
        files[filename] = digest
    return files


def query_registry_files(index_url: str, version: str) -> dict[str, str]:
    url = f"{index_url.rstrip('/')}/portable-geo-spike/{urllib.parse.quote(version, safe='')}/json"
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.loads(response.read())
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return {}
        raise ValueError(f"registry query failed with HTTP {error.code}") from error
    except (OSError, ValueError) as error:
        raise ValueError(f"registry query failed: {error}") from error
    if not isinstance(data, dict):
        raise ValueError("registry project version response is invalid")
    return registry_file_digests(data)


def prepare_missing_wheels(
    manifest: dict[str, object], source_dir: Path, output_dir: Path, existing: dict[str, str]
) -> list[str]:
    expected = expected_wheels(manifest)
    missing = plan_missing_wheels(expected, existing)
    if source_dir.is_symlink() or not source_dir.is_dir():
        raise ValueError("verified wheel source directory is missing")
    if output_dir.exists() or output_dir.is_symlink():
        raise ValueError(f"upload output directory already exists: {output_dir}")
    for filename, digest in expected.items():
        wheel = source_dir / filename
        if wheel.is_symlink() or not wheel.is_file() or _sha256(wheel) != digest:
            raise ValueError(f"local wheel differs from aggregate manifest: {filename}")
    output_dir.mkdir(parents=True)
    for filename in missing:
        shutil.copyfile(source_dir / filename, output_dir / filename)
    return missing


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
            args.dispatch_sha,
            _read_json(args.run),
            _read_json(args.workflow),
            _read_json(args.artifacts),
            _read_json(args.jobs),
        )
    except (OSError, ValueError) as error:
        print(f"source validation failed: {error}", file=sys.stderr)
        return 1
    if args.output:
        args.output.write_text(f"artifact_name={artifact_name}\nhead_sha={head_sha}\n")
    else:
        print(json.dumps({"artifact_name": artifact_name, "head_sha": head_sha}))
    return 0


def _validate_smoke_source_command(args: argparse.Namespace) -> int:
    try:
        artifact_name, head_sha = validate_smoke_source(
            args.repository, args.source_run_id, args.tag, _read_json(args.run),
            _read_json(args.workflow), _read_json(args.artifacts), _read_json(args.jobs),
        )
    except (OSError, ValueError) as error:
        print(f"source validation failed: {error}", file=sys.stderr)
        return 1
    args.output.write_text(f"artifact_name={artifact_name}\nhead_sha={head_sha}\n")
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


def _prepare_upload_command(args: argparse.Namespace) -> int:
    try:
        manifest = _read_json(args.manifest)
        existing = query_registry_files(args.index_url, str(manifest.get("version", "")))
        missing = prepare_missing_wheels(manifest, args.source_dir, args.output_dir, existing)
    except (OSError, ValueError) as error:
        print(f"registry upload preflight failed: {error}", file=sys.stderr)
        return 1
    if args.output:
        args.output.write_text(f"has_missing={'true' if missing else 'false'}\nmissing_files={','.join(missing)}\n")
    print(json.dumps({"missing_files": missing}))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    source = commands.add_parser("validate-source")
    source.add_argument("--repository", required=True)
    source.add_argument("--source-run-id", type=int, required=True)
    source.add_argument("--tag", required=True)
    source.add_argument("--dispatch-ref", required=True)
    source.add_argument("--dispatch-sha", required=True)
    source.add_argument("--run", type=Path, required=True)
    source.add_argument("--workflow", type=Path, required=True)
    source.add_argument("--artifacts", type=Path, required=True)
    source.add_argument("--jobs", type=Path, required=True)
    source.add_argument("--output", type=Path)
    source.set_defaults(handler=_validate_source_command)
    smoke_source = commands.add_parser("validate-smoke-source")
    smoke_source.add_argument("--repository", required=True)
    smoke_source.add_argument("--source-run-id", type=int, required=True)
    smoke_source.add_argument("--tag", required=True)
    for name in ("run", "workflow", "artifacts", "jobs"):
        smoke_source.add_argument(f"--{name}", type=Path, required=True)
    smoke_source.add_argument("--output", type=Path, required=True)
    smoke_source.set_defaults(handler=_validate_smoke_source_command)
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
    upload = commands.add_parser("prepare-upload")
    upload.add_argument("--index-url", required=True)
    upload.add_argument("--manifest", type=Path, required=True)
    upload.add_argument("--source-dir", type=Path, required=True)
    upload.add_argument("--output-dir", type=Path, required=True)
    upload.add_argument("--output", type=Path)
    upload.set_defaults(handler=_prepare_upload_command)
    args = parser.parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    raise SystemExit(main())

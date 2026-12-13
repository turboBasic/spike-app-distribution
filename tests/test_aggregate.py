import base64
import csv
import hashlib
import io
import json
import shutil
import tarfile
import tempfile
import tomllib
import zipfile
from pathlib import Path
from unittest import TestCase

from scripts.aggregate import aggregate


ROOT = Path(__file__).resolve().parents[1]
TARGETS = {
    "darwin-arm64": ("Darwin", "arm64", "macosx_13_0_arm64", ".tar.gz"),
    "linux-amd64": ("Linux", "x86_64", "manylinux_2_28_x86_64", ".tar.gz"),
    "windows-amd64": ("Windows", "AMD64", "win_amd64", ".zip"),
}
PBS = tomllib.loads((ROOT / "scripts/targets.toml").read_text())
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _record(path: Path) -> dict[str, int | str]:
    data = path.read_bytes()
    return {"name": path.name, "bytes": len(data), "sha256": _digest(data)}


def _wheel(path: Path, target: str, worker: bytes, platform_tag: str | None = None) -> str:
    _, _, target_platform, _ = TARGETS[target]
    platform_tag = platform_tag or target_platform
    metadata = b"Metadata-Version: 2.4\nName: portable-geo-spike\nVersion: " + VERSION.encode() + b"\n"
    worker_name = "geo-worker.exe" if target == "windows-amd64" else "geo-worker"
    dist_info = f"portable_geo_spike-{VERSION}.dist-info"
    entries = {
        f"{dist_info}/METADATA": metadata,
        f"{dist_info}/WHEEL": (
            "Wheel-Version: 1.0\nRoot-Is-Purelib: false\n"
            f"Tag: py3-none-{platform_tag}\n"
        ).encode(),
        f"portable_geo_spike/bin/{worker_name}": worker,
    }
    record = io.StringIO(newline="")
    writer = csv.writer(record, lineterminator="\n")
    for name, data in entries.items():
        digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")
        writer.writerow((name, f"sha256={digest}", len(data)))
    record_name = f"{dist_info}/RECORD"
    entries[record_name] = record.getvalue().encode()
    wheel_name = f"portable_geo_spike-{VERSION}-py3-none-{platform_tag}.whl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in entries.items():
            info = zipfile.ZipInfo(name)
            info.create_system = 3
            mode = 0o755 if name.endswith(("/geo-worker", "/geo-worker.exe")) else 0o644
            info.external_attr = (0o100000 | mode) << 16
            archive.writestr(info, data)
    return wheel_name


def _archive(path: Path, target: str, worker_digest: str, wheel_digest: str, launcher: bytes,
             embedded_version: str = VERSION) -> str:
    _, _, _, suffix = TARGETS[target]
    distribution = "portable-geo-spike"
    root = f"{distribution}-{VERSION}-{target}"
    config = PBS["targets"][target]
    launcher_name = "portable-geo-spike.exe" if target == "windows-amd64" else "portable-geo-spike"
    manifest = {
        "distribution": distribution,
        "version": embedded_version,
        "target": target,
        "platform": {"os": config["os"], "architecture": config["architecture"]},
        "python_version": PBS["python"]["version"],
        "pbs_sha256": config["pbs_sha256"],
        "wheel_sha256": wheel_digest,
        "worker_sha256": worker_digest,
        "launcher_sha256": _digest(launcher),
    }
    members = {
        f"{root}/release-manifest.json": json.dumps(manifest).encode(),
        f"{root}/bin/{launcher_name}": launcher,
        f"{root}/LICENSES/python-build-standalone/LICENSE.txt": b"PBS license text\n",
        f"{root}/LICENSES/python-packages/numpy/LICENSE.txt": b"NumPy license text\n",
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    if suffix == ".zip":
        with zipfile.ZipFile(path, "w") as archive:
            for name, data in members.items():
                archive.writestr(name, data)
    else:
        with tarfile.open(path, "w:gz") as archive:
            for name, data in members.items():
                info = tarfile.TarInfo(name)
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
    return root + suffix


def _artifact_set(root: Path, target: str) -> None:
    os_name, architecture, _, suffix = TARGETS[target]
    config = PBS["targets"][target]
    target_root = root / target
    target_root.mkdir(parents=True)
    worker = f"worker:{target}".encode()
    launcher = f"launcher:{target}".encode()
    worker_digest = _digest(worker)
    launcher_digest = _digest(launcher)
    wheel_name = f"portable_geo_spike-{VERSION}-py3-none-{TARGETS[target][2]}.whl"
    wheel_dir = target_root / ("repaired" if target == "linux-amd64" else "dist")
    wheel_path = wheel_dir / wheel_name
    _wheel(wheel_path, target, worker)
    if target == "linux-amd64":
        _wheel(
            target_root / "dist" / f"portable_geo_spike-{VERSION}-py3-none-linux_x86_64.whl",
            target,
            worker,
            "linux_x86_64",
        )
    wheel_digest = _digest(wheel_path.read_bytes())
    archive_name = f"portable-geo-spike-{VERSION}-{target}{suffix}"
    archive_path = target_root / archive_name
    _archive(archive_path, target, worker_digest, wheel_digest, launcher)
    (target_root / "build.json").write_text(json.dumps({
        "target": target,
        "os": os_name,
        "architecture": architecture,
        "version": VERSION,
        "worker_version": VERSION,
        "binaries": {
            "geo-worker": {"path": f"build/{target}/geo-worker", "sha256": worker_digest},
            "standalone-launcher": {"path": f"build/{target}/standalone-launcher", "sha256": launcher_digest},
        },
    }))
    (target_root / "package.json").write_text(json.dumps({
        "target": target,
        "version": VERSION,
        "wheel": f"C:\\build\\{wheel_name}" if target == "windows-amd64" else f"/build/{wheel_name}",
        "wheel_sha256": wheel_digest,
        "worker_sha256": worker_digest,
        "archive": f"C:\\build\\{archive_name}" if target == "windows-amd64" else f"/build/{archive_name}",
        "pbs_sha256": config["pbs_sha256"],
    }))
    evidence = {
        "target": target,
        "platform": {"os": os_name, "architecture": architecture},
        "versions": {
            "runner_label": {"darwin-arm64": "macos-15", "linux-amd64": "ubuntu-24.04", "windows-amd64": "windows-2022"}[target],
            "python": f"Python {PBS['python']['version']}",
            "uv": "uv 0.13.14",
            "rustc": "rustc 1.100.1",
            "cargo": "cargo 1.100.1",
            "mise": "mise 2026.12.7",
            "host_platform": f"test-{target}",
            "application": VERSION,
            "pbs_python": PBS["python"]["version"],
            "dependencies": {"numpy": "2.5.5"},
        },
        "timings_seconds": {"build": 1},
        "artifacts": [_record(wheel_path), _record(archive_path)],
    }
    (target_root / "ci-evidence.json").write_text(json.dumps(evidence))


class AggregateTests(TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.artifacts = self.root / "artifacts"
        self.artifacts.mkdir()
        self.output = self.root / "release"
        for target in TARGETS:
            _artifact_set(self.artifacts, target)

    def tearDown(self):
        self.temporary.cleanup()

    def test_complete_run_writes_three_wheels_archives_and_release_inventory(self):
        result = aggregate(self.artifacts, f"v{VERSION}", self.output)

        self.assertEqual(len(list(self.output.glob("*.whl"))), 3)
        self.assertEqual(len(list(self.output.glob("*.tar.gz"))) + len(list(self.output.glob("*.zip"))), 3)
        self.assertFalse(any(path.name.endswith("linux_x86_64.whl") for path in self.output.glob("*.whl")))
        self.assertEqual(len(result["targets"]), 3)
        self.assertTrue((self.output / "SHA256SUMS").is_file())
        self.assertTrue((self.output / "build-manifest.json").is_file())
        self.assertTrue((self.output / "LICENSES.json").is_file())
        self.assertTrue((self.output / "RELEASE_NOTES.md").is_file())
        manifest = json.loads((self.output / "build-manifest.json").read_text())
        for target, target_config in PBS["targets"].items():
            self.assertEqual(manifest["targets"][target]["python_build_standalone"]["sha256"], target_config["pbs_sha256"])
            self.assertEqual(len(manifest["targets"][target]["artifacts"]), 2)
        lines = (self.output / "SHA256SUMS").read_text().splitlines()
        self.assertEqual(len(lines), 9)
        for line in lines:
            digest, name = line.split("  ", 1)
            self.assertEqual(_digest((self.output / name).read_bytes()), digest)
        licenses = json.loads((self.output / "LICENSES.json").read_text())
        self.assertEqual(len(licenses["targets"]), 3)
        self.assertEqual(len(licenses["targets"]["darwin-arm64"]), 2)
        self.assertIn(f"v{VERSION}", (self.output / "RELEASE_NOTES.md").read_text())

    def test_missing_target_fails_without_writing_output(self):
        shutil.rmtree(self.artifacts / "windows-amd64")
        with self.assertRaisesRegex(RuntimeError, "missing target"):
            aggregate(self.artifacts, f"v{VERSION}", self.output)
        self.assertFalse(self.output.exists())

    def test_duplicate_wheel_fails_without_writing_output(self):
        source = next((self.artifacts / "darwin-arm64" / "dist").glob("*.whl"))
        duplicate = self.artifacts / "darwin-arm64" / "duplicate" / source.name
        duplicate.parent.mkdir()
        shutil.copyfile(source, duplicate)
        with self.assertRaisesRegex(RuntimeError, "expected one tested wheel"):
            aggregate(self.artifacts, f"v{VERSION}", self.output)
        self.assertFalse(self.output.exists())

    def test_corrupt_artifact_fails_without_writing_output(self):
        path = self.artifacts / "linux-amd64" / f"portable-geo-spike-{VERSION}-linux-amd64.tar.gz"
        path.write_bytes(path.read_bytes() + b"corrupt")
        with self.assertRaisesRegex(RuntimeError, "hash mismatch"):
            aggregate(self.artifacts, f"v{VERSION}", self.output)
        self.assertFalse(self.output.exists())

    def test_wrong_tag_fails_without_writing_output(self):
        with self.assertRaisesRegex(RuntimeError, "tag version"):
            aggregate(self.artifacts, "v0.2.0", self.output)
        self.assertFalse(self.output.exists())

    def test_non_semver_tag_fails_without_writing_output(self):
        with self.assertRaisesRegex(RuntimeError, "strict vX.Y.Z"):
            aggregate(self.artifacts, "v0.1.0-rc.1", self.output)
        self.assertFalse(self.output.exists())

    def test_embedded_wrong_version_fails_without_writing_output(self):
        path = self.artifacts / "darwin-arm64" / "package.json"
        package = json.loads(path.read_text())
        package["version"] = "0.2.0"
        path.write_text(json.dumps(package))
        with self.assertRaisesRegex(RuntimeError, "package version"):
            aggregate(self.artifacts, f"v{VERSION}", self.output)
        self.assertFalse(self.output.exists())

    def test_archive_embedded_wrong_version_fails_without_writing_output(self):
        target = "darwin-arm64"
        directory = self.artifacts / target
        worker = f"worker:{target}".encode()
        launcher = f"launcher:{target}".encode()
        wheel = next((directory / "dist").glob("*.whl"))
        archive = directory / f"portable-geo-spike-{VERSION}-{target}.tar.gz"
        _archive(archive, target, _digest(worker), _digest(wheel.read_bytes()), launcher, "0.2.0")
        evidence_path = directory / "ci-evidence.json"
        evidence = json.loads(evidence_path.read_text())
        evidence["artifacts"][1] = _record(archive)
        evidence_path.write_text(json.dumps(evidence))
        with self.assertRaisesRegex(RuntimeError, "archive release manifest"):
            aggregate(self.artifacts, f"v{VERSION}", self.output)
        self.assertFalse(self.output.exists())

    def test_wrong_target_fails_without_writing_output(self):
        path = self.artifacts / "windows-amd64" / "build.json"
        build = json.loads(path.read_text())
        build["target"] = "linux-amd64"
        path.write_text(json.dumps(build))
        with self.assertRaisesRegex(RuntimeError, "build target"):
            aggregate(self.artifacts, f"v{VERSION}", self.output)
        self.assertFalse(self.output.exists())

    def test_incompatible_runner_label_fails_without_writing_output(self):
        path = self.artifacts / "windows-amd64" / "ci-evidence.json"
        evidence = json.loads(path.read_text())
        evidence["versions"]["runner_label"] = "macos-15"
        path.write_text(json.dumps(evidence))
        with self.assertRaisesRegex(RuntimeError, "runner label"):
            aggregate(self.artifacts, f"v{VERSION}", self.output)
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    import unittest

    unittest.main()

import hashlib
import json
import platform
import shutil
import stat
import subprocess
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path, PurePosixPath

from scripts.package import (
    ARCHIVES,
    TARGETS,
    _archive_root,
    _member_name,
    _validate_staging,
    _write_archive,
)
from scripts.package import _python_executable

ROOT = Path(__file__).resolve().parents[1]


def _extract_zip(archive: zipfile.ZipFile, destination: Path) -> None:
    for info in archive.infolist():
        member = PurePosixPath(info.filename)
        if member.is_absolute() or any(part in {"", ".", ".."} for part in member.parts):
            raise AssertionError(f"unsafe ZIP member: {info.filename}")
        path = destination.joinpath(*member.parts)
        mode = info.external_attr >> 16
        if stat.S_ISLNK(mode):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.symlink_to(archive.read(info).decode())
        elif info.is_dir():
            path.mkdir(parents=True, exist_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(archive.read(info))
            if mode:
                path.chmod(stat.S_IMODE(mode))


def _worker_bytes(path: Path, archive_format: str, suffix: str) -> bytes:
    if archive_format == "zip":
        with zipfile.ZipFile(path) as archive:
            name = next(name for name in archive.namelist() if name.endswith(suffix))
            return archive.read(name)
    with tarfile.open(path, "r:gz") as archive:
        member = next(member for member in archive.getmembers() if member.name.endswith(suffix))
        return archive.extractfile(member).read()


class ArchiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.target = TARGETS[(platform.system(), platform.machine())]
        cls.build = ROOT / "tmp" / "build" / cls.target
        cls.staging = cls.build / "staging"
        cls.package = json.loads((cls.build / "package.json").read_text())
        cls.archive = Path(cls.package["archive"])
        cls.suffix, cls.archive_format = ARCHIVES[cls.target]
        cls.manifest = json.loads((cls.staging / "release-manifest.json").read_text())
        cls.root = _archive_root(cls.manifest["distribution"], cls.manifest["version"], cls.target)
        cls.launcher_name = "portable-geo-spike.exe" if cls.target == "windows-amd64" else "portable-geo-spike"
        cls.worker_suffix = "/portable_geo_spike/bin/geo-worker.exe" if cls.target == "windows-amd64" else "/portable_geo_spike/bin/geo-worker"

    def test_native_archive_is_safe_complete_and_relocatable(self):
        self.assertTrue(self.archive.name.endswith(self.suffix))
        if self.archive_format == "zip":
            with zipfile.ZipFile(self.archive) as source:
                names = source.namelist()
                worker = _worker_bytes(self.archive, self.archive_format, self.worker_suffix)
                temporary = tempfile.TemporaryDirectory()
                with source:
                    _extract_zip(source, Path(temporary.name))
        else:
            with tarfile.open(self.archive, "r:gz") as source:
                names = [member.name for member in source.getmembers()]
                worker_member = next(member for member in source.getmembers() if member.name.endswith(self.worker_suffix))
                if self.target != "windows-amd64":
                    self.assertTrue(worker_member.mode & 0o111)
                worker = _worker_bytes(self.archive, self.archive_format, self.worker_suffix)
                temporary = tempfile.TemporaryDirectory()
                source.extractall(temporary.name, filter="data")
        self.addCleanup(temporary.cleanup)

        paths = [PurePosixPath(name) for name in names]
        self.assertTrue(paths)
        self.assertEqual({path.parts[0] for path in paths}, {self.root})
        self.assertTrue(all(not path.is_absolute() and ".." not in path.parts for path in paths))
        self.assertIn(f"{self.root}/runtime", {path.as_posix() for path in paths})
        self.assertIn(f"{self.root}/LICENSES", {path.as_posix() for path in paths})
        self.assertIn(f"{self.root}/release-manifest.json", {path.as_posix() for path in paths})
        self.assertEqual(hashlib.sha256(worker).hexdigest(), self.manifest["worker_sha256"])
        self.assertNotIn(str(self.build).encode(), json.dumps(self.manifest).encode())

        extracted = Path(temporary.name) / self.root
        launcher = extracted / "bin" / self.launcher_name
        self.assertEqual([path.name for path in (extracted / "bin").iterdir()], [self.launcher_name])
        if platform.system() != "Windows":
            self.assertTrue(launcher.stat().st_mode & 0o111)
        python = _python_executable(extracted / "runtime")
        origins = json.loads(subprocess.check_output(
            [str(python), "-I", "-c", "import json, portable_geo_spike, rasterio, sysconfig; print(json.dumps([portable_geo_spike.__file__, rasterio.__file__, sysconfig.get_path('purelib')]))"],
            text=True,
        ))
        self.assertTrue(all(Path(origin).resolve().is_relative_to((extracted / "runtime").resolve()) for origin in origins))
        doctor = json.loads(subprocess.check_output([str(launcher), "doctor", "--json"], cwd=ROOT.parent, text=True))
        self.assertTrue(all(check["ok"] for check in doctor["checks"].values()))
        self.assertEqual(hashlib.sha256(Path(doctor["worker"]["path"]).read_bytes()).hexdigest(), self.manifest["worker_sha256"])

        with tempfile.TemporaryDirectory() as link_dir:
            alias = Path(link_dir) / self.launcher_name
            try:
                alias.symlink_to(launcher)
            except (OSError, NotImplementedError):
                self.skipTest("launcher symlinks are unavailable on this host")
            version = subprocess.check_output([str(alias), "--version"], cwd=link_dir, text=True).strip()
            self.assertEqual(version, self.manifest["version"])

        other_format = "zip" if self.archive_format == "tar.gz" else "tar.gz"
        with tempfile.TemporaryDirectory() as temporary:
            mirrored = _write_archive(
                self.staging,
                Path(temporary) / f"mirror.{other_format}",
                self.root,
                other_format,
                self.target,
            )
            mirror_worker = _worker_bytes(mirrored, other_format, self.worker_suffix)
            self.assertEqual(hashlib.sha256(mirror_worker).hexdigest(), self.manifest["worker_sha256"])
            self.assertEqual(mirror_worker, worker)

    def test_archive_path_rejects_traversal(self):
        with self.assertRaisesRegex(RuntimeError, "unsafe archive path"):
            _member_name("release-1.0.0-target", Path("../escape"))

    def test_archive_rejects_missing_resources_and_bad_modes(self):
        target = TARGETS[(platform.system(), platform.machine())]
        with tempfile.TemporaryDirectory() as temporary:
            staging = Path(temporary) / "staging"
            (staging / "runtime").mkdir(parents=True)
            (staging / "bin").mkdir()
            (staging / "LICENSES").mkdir()
            launcher = staging / "bin" / ("portable-geo-spike.exe" if target == "windows-amd64" else "portable-geo-spike")
            launcher.write_bytes(b"launcher")
            launcher.chmod(0o644)
            worker = staging / "runtime" / "portable_geo_spike" / "bin" / ("geo-worker.exe" if target == "windows-amd64" else "geo-worker")
            worker.parent.mkdir(parents=True)
            worker.write_bytes(b"worker")
            worker.chmod(0o755)
            (staging / "LICENSES" / "LICENSE").write_text("license")
            (staging / "release-manifest.json").write_text(
                json.dumps({
                    "distribution": "example",
                    "version": "1.0.0",
                    "target": target,
                    "worker_sha256": hashlib.sha256(b"worker").hexdigest(),
                    "launcher_sha256": hashlib.sha256(b"launcher").hexdigest(),
                })
            )
            if target != "windows-amd64":
                with self.assertRaisesRegex(RuntimeError, "not executable"):
                    _validate_staging(staging, target, _archive_root("example", "1.0.0", target))
                launcher.chmod(0o755)
                worker.chmod(0o644)
                with self.assertRaisesRegex(RuntimeError, "worker is not executable"):
                    _validate_staging(staging, target, _archive_root("example", "1.0.0", target))
                worker.chmod(0o755)
            shutil.rmtree(staging / "LICENSES")
            with self.assertRaisesRegex(RuntimeError, "runtime or LICENSES"):
                _validate_staging(staging, target, _archive_root("example", "1.0.0", target))

    def test_archive_rejects_build_path_in_manifest_and_escaping_symlink(self):
        target = TARGETS[(platform.system(), platform.machine())]
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            staging = parent / "staging"
            (staging / "runtime").mkdir(parents=True)
            (staging / "bin").mkdir()
            (staging / "LICENSES").mkdir()
            (staging / "LICENSES" / "LICENSE").write_text("license")
            launcher = staging / "bin" / ("portable-geo-spike.exe" if target == "windows-amd64" else "portable-geo-spike")
            launcher.write_bytes(b"launcher")
            launcher.chmod(0o755)
            worker = staging / "runtime" / "portable_geo_spike" / "bin" / ("geo-worker.exe" if target == "windows-amd64" else "geo-worker")
            worker.parent.mkdir(parents=True)
            worker.write_bytes(b"worker")
            worker.chmod(0o755)
            manifest = {
                "distribution": "example",
                "version": "1.0.0",
                "target": target,
                "worker_sha256": hashlib.sha256(b"worker").hexdigest(),
                "launcher_sha256": hashlib.sha256(b"launcher").hexdigest(),
                "source": str(parent.resolve()),
            }
            (staging / "release-manifest.json").write_text(json.dumps(manifest))
            with self.assertRaisesRegex(RuntimeError, "build or staging path"):
                _validate_staging(staging, target, _archive_root("example", "1.0.0", target))
            manifest.pop("source")
            (staging / "release-manifest.json").write_text(json.dumps(manifest))
            outside = parent / "outside"
            outside.write_text("outside")
            try:
                (staging / "runtime" / "escape").symlink_to(outside)
            except (OSError, NotImplementedError):
                self.skipTest("symlink creation is unavailable on this host")
            with self.assertRaisesRegex(RuntimeError, "symlink escapes"):
                _validate_staging(staging, target, _archive_root("example", "1.0.0", target))


if __name__ == "__main__":
    unittest.main()

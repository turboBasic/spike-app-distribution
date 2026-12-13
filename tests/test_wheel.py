import hashlib
import json
import platform
import tempfile
import unittest
import zipfile
from pathlib import Path
import tomllib

from scripts.wheel import TARGETS, _verify_wheel, wheel_artifact, worker_artifact

ROOT = Path(__file__).resolve().parents[1]


class WheelTests(unittest.TestCase):
    def test_built_wheel_matches_native_worker_and_target(self):
        target, wheel_platform = TARGETS[(platform.system(), platform.machine())]
        build = ROOT / "tmp" / "build" / target
        manifest = json.loads((build / "build.json").read_text())
        wheel = wheel_artifact(build, target)
        self.assertTrue(wheel.name.endswith(f"-py3-none-{wheel_platform}.whl"))
        digest = hashlib.sha256(worker_artifact(build, target).read_bytes()).hexdigest()
        self.assertEqual(digest, manifest["binaries"]["geo-worker"]["sha256"])
        _verify_wheel(wheel, digest)
        with zipfile.ZipFile(wheel) as archive:
            metadata = next(name for name in archive.namelist() if name.endswith(".dist-info/METADATA"))
            content = archive.read(metadata).decode()
            project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
            self.assertIn(f"Name: {project['name']}", content)
            self.assertIn(f"Version: {manifest['version']}", content)

    def test_wheel_rejects_changed_worker_digest(self):
        target = TARGETS[(platform.system(), platform.machine())][0]
        wheel = wheel_artifact(ROOT / "tmp" / "build" / target, target)
        with self.assertRaisesRegex(RuntimeError, "worker digest"):
            _verify_wheel(wheel, "0" * 64)

    def test_linux_selection_uses_repaired_wheel(self):
        with tempfile.TemporaryDirectory() as temporary:
            build = Path(temporary)
            (build / "dist").mkdir()
            (build / "repaired").mkdir()
            (build / "dist" / "original.whl").touch()
            repaired = build / "repaired" / "repaired.whl"
            repaired.touch()
            self.assertEqual(wheel_artifact(build, "linux-amd64"), repaired)

    def test_wheel_selection_rejects_ambiguous_artifacts(self):
        with tempfile.TemporaryDirectory() as temporary:
            build = Path(temporary)
            dist = build / "dist"
            dist.mkdir()
            (dist / "one.whl").touch()
            (dist / "two.whl").touch()
            with self.assertRaisesRegex(RuntimeError, "found 2"):
                wheel_artifact(build, "darwin-arm64")

    def test_windows_worker_selection_includes_exe_suffix(self):
        self.assertEqual(worker_artifact(Path("build"), "windows-amd64").name, "geo-worker.exe")


if __name__ == "__main__":
    unittest.main()

import hashlib
import json
import platform
import unittest
import zipfile
from pathlib import Path

from scripts.wheel import TARGETS, _verify_wheel

ROOT = Path(__file__).resolve().parents[1]


class WheelTests(unittest.TestCase):
    def test_built_wheel_matches_native_worker_and_target(self):
        target, wheel_platform = TARGETS[(platform.system(), platform.machine())]
        build = ROOT / "tmp" / "build" / target
        manifest = json.loads((build / "build.json").read_text())
        wheel = next((build / "dist").glob("*.whl"))
        self.assertTrue(wheel.name.endswith(f"-py3-none-{wheel_platform}.whl"))
        digest = hashlib.sha256((build / "geo-worker").read_bytes()).hexdigest()
        self.assertEqual(digest, manifest["binaries"]["geo-worker"]["sha256"])
        _verify_wheel(wheel, digest)
        with zipfile.ZipFile(wheel) as archive:
            metadata = next(name for name in archive.namelist() if name.endswith(".dist-info/METADATA"))
            content = archive.read(metadata).decode()
            self.assertIn("Name: portable-geo-spike", content)
            self.assertIn(f"Version: {manifest['version']}", content)

    def test_wheel_rejects_changed_worker_digest(self):
        target = TARGETS[(platform.system(), platform.machine())][0]
        wheel = next((ROOT / "tmp" / "build" / target / "dist").glob("*.whl"))
        with self.assertRaisesRegex(RuntimeError, "worker digest"):
            _verify_wheel(wheel, "0" * 64)


if __name__ == "__main__":
    unittest.main()

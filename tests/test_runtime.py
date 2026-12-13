import hashlib
import json
import os
import platform
import subprocess
import unittest
from pathlib import Path
import zipfile

from scripts.package import TARGETS, _python_executable, package

ROOT = Path(__file__).resolve().parents[1]


class RuntimeTests(unittest.TestCase):
    def test_staged_runtime_owns_imports_worker_and_launcher(self):
        target = TARGETS[(platform.system(), platform.machine())]
        staging = package(target)
        runtime = staging / "runtime"
        build = ROOT / "tmp" / "build" / target
        build_manifest = json.loads((build / "build.json").read_text())
        wheel = next((build / "dist").glob("*.whl"))
        with zipfile.ZipFile(wheel) as archive:
            wheel_worker = next(name for name in archive.namelist() if name.endswith("/bin/geo-worker") or name.endswith("/bin/geo-worker.exe"))
            wheel_worker_digest = hashlib.sha256(archive.read(wheel_worker)).hexdigest()
        self.assertEqual(wheel_worker_digest, build_manifest["binaries"]["geo-worker"]["sha256"])
        python = _python_executable(runtime)
        probe = subprocess.check_output(
            [str(python), "-I", "-c", "import json, portable_geo_spike, rasterio, sysconfig; print(json.dumps({'app': portable_geo_spike.__file__, 'rasterio': rasterio.__file__, 'purelib': sysconfig.get_path('purelib'), 'scripts': sysconfig.get_path('scripts')}))"],
            text=True,
        )
        origins = json.loads(probe)
        for value in origins.values():
            self.assertTrue(Path(value).resolve().is_relative_to(runtime.resolve()), value)

        launcher = staging / "bin" / ("portable-geo-spike.exe" if platform.system() == "Windows" else "portable-geo-spike")
        doctor = json.loads(subprocess.check_output([str(launcher), "doctor", "--json"], cwd=ROOT.parent, env=dict(os.environ, PYTHONPATH="/invalid", PYTHONHOME="/invalid"), text=True))
        self.assertEqual(doctor["version"], build_manifest["version"])
        self.assertTrue(Path(doctor["python"]["executable"]).resolve().is_relative_to(runtime.resolve()))
        self.assertTrue(Path(doctor["worker"]["path"]).resolve().is_relative_to(runtime.resolve()))
        self.assertEqual(hashlib.sha256(Path(doctor["worker"]["path"]).read_bytes()).hexdigest(), wheel_worker_digest)
        self.assertTrue(all(check["ok"] for check in doctor["checks"].values()))
        self.assertFalse((Path(origins["scripts"]) / "portable-geo-spike").exists())
        self.assertEqual([path.name for path in (staging / "bin").iterdir()], [launcher.name])
        for path in Path(origins["scripts"]).iterdir():
            if path.is_file():
                self.assertNotIn(str(ROOT / "tmp" / "build").encode(), path.read_bytes())
        self.assertTrue(any((staging / "LICENSES").rglob("*")))
        if platform.system() != "Windows":
            self.assertTrue(launcher.stat().st_mode & 0o111)
        self.assertTrue(wheel.is_file())


if __name__ == "__main__":
    unittest.main()

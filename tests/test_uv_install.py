import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
import platform

from scripts.wheel import TARGETS, wheel_artifact

ROOT = Path(__file__).resolve().parents[1]


class UvInstallTests(unittest.TestCase):
    def test_platform_wheel_installs_and_runs_outside_checkout(self):
        build = ROOT / "tmp" / "build" / TARGETS[(platform.system(), platform.machine())][0]
        wheel = wheel_artifact(build, TARGETS[(platform.system(), platform.machine())][0])
        manifest = json.loads((build / "build.json").read_text())
        uv = Path(shutil.which("uv") or "uv").resolve()
        with tempfile.TemporaryDirectory(prefix="portable geo tool ") as temporary:
            root = Path(temporary)
            env = dict(os.environ)
            env.update(
                UV_TOOL_DIR=str(root / "tools"),
                UV_TOOL_BIN_DIR=str(root / "bin"),
                UV_CACHE_DIR=str(root / "cache"),
                UV_PYTHON_DOWNLOADS="automatic",
            )
            subprocess.run(
                [str(uv), "tool", "install", "--python", "3.13.18", "--no-build", str(wheel)],
                cwd=root,
                env=env,
                check=True,
            )
            command = root / "bin" / ("portable-geo-spike.exe" if platform.system() == "Windows" else "portable-geo-spike")
            version = subprocess.check_output([str(command), "--version"], cwd=root, env=env, text=True).strip()
            self.assertEqual(version, manifest["version"])
            doctor = json.loads(subprocess.check_output([str(command), "doctor", "--json"], cwd=root, env=env, text=True))
            calculate = subprocess.check_output(
                [str(command), "calculate", "--seed", "42", "--samples", "100000"], cwd=root, env=env, text=True
            )
            self.assertIn('"samples":100000', calculate.replace(" ", ""))
            output = root / "map output"
            subprocess.run([str(command), "map", "--seed", "42", "--output-dir", str(output)], cwd=root, env=env, check=True)
            for name in ("elevation.tif", "elevation-map.png", "metadata.json"):
                self.assertTrue((output / name).is_file(), name)
            metadata = json.loads((output / "metadata.json").read_text())
            self.assertEqual(metadata["worker"]["seed"], 42)
            installed_worker = Path(doctor["worker"]["path"])
            import hashlib

            self.assertEqual(hashlib.sha256(installed_worker.read_bytes()).hexdigest(), manifest["binaries"]["geo-worker"]["sha256"])
            self.assertTrue(installed_worker.resolve().is_relative_to((root / "tools").resolve()))
            self.assertEqual(doctor["python"]["version"], "3.13.18")
            self.assertTrue(Path(doctor["python"]["executable"]).is_relative_to(root / "tools" / "portable-geo-spike"))
            import rasterio
            from PIL import Image

            with rasterio.open(output / "elevation.tif") as dataset:
                elevation = dataset.read(1)
                self.assertEqual(dataset.crs.to_string(), "EPSG:32632")
                self.assertGreater(float(elevation.max()), float(elevation.min()))
            with Image.open(output / "elevation-map.png") as image:
                self.assertEqual(image.size, (960, 720))
            retained = build / "uv-install-output"
            retained.mkdir(parents=True, exist_ok=True)
            for name in ("elevation.tif", "elevation-map.png", "metadata.json"):
                shutil.copy2(output / name, retained / name)
            evidence = ROOT / "tmp" / "evidence" / TARGETS[(platform.system(), platform.machine())][0] / "uv-install"
            evidence.mkdir(parents=True, exist_ok=True)
            (evidence / "doctor.json").write_text(json.dumps(doctor, indent=2) + "\n")
            (evidence / "calculate.json").write_text(calculate)


if __name__ == "__main__":
    unittest.main()

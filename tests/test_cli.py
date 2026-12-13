import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.build import TARGETS


class CliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path("tmp/build/development-install").resolve()
        shutil.rmtree(cls.root, ignore_errors=True)
        subprocess.run(["uv", "venv", "--python", str(Path(sys.executable).resolve()), str(cls.root)], check=True, capture_output=True)
        scripts = "Scripts" if os.name == "nt" else "bin"
        cls.python = cls.root / scripts / ("python.exe" if os.name == "nt" else "python")
        subprocess.run(["uv", "pip", "install", "--python", str(cls.python), "."], check=True, capture_output=True)
        package_dir = Path(subprocess.check_output([str(cls.python), "-c", "import portable_geo_spike; print(portable_geo_spike.__file__)"], text=True).strip()).parent
        cls.worker_dir = package_dir / "bin"
        cls.worker_dir.mkdir(parents=True, exist_ok=True)
        name = "geo-worker.exe" if os.name == "nt" else "geo-worker"
        target = TARGETS[(platform.system(), platform.machine())]
        shutil.copy2(Path("tmp/build") / target / name, cls.worker_dir / name)
        if os.name != "nt":
            (cls.worker_dir / name).chmod(0o755)
        command = "portable-geo-spike.exe" if os.name == "nt" else "portable-geo-spike"
        cls.command = cls.root / scripts / command
        cls.env = {**os.environ, "PYTHONPATH": str(cls.root), "PYTHONNOUSERSITE": "1"}
        if os.name == "nt":
            cls.env.pop("PYTHONPATH", None)
            cls.env["PYTHONPATH"] = str(package_dir.parent)

    def run_cli(self, *args):
        return subprocess.run([str(self.python), "-m", "portable_geo_spike", *args], env=self.env, text=True, capture_output=True)

    def run_script(self, *args):
        return subprocess.run([str(self.command), *args], env=self.env, text=True, capture_output=True)

    def test_module_version_and_calculate(self):
        version = self.run_cli("--version")
        self.assertEqual((version.returncode, version.stdout.strip()), (0, "0.1.0"))
        script_version = self.run_script("--version")
        self.assertEqual((script_version.returncode, script_version.stdout.strip()), (0, "0.1.0"))
        result = self.run_cli("calculate", "--seed", "42", "--samples", "100000")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["estimate"], 3.1356)
        script_result = self.run_script("calculate", "--seed", "42", "--samples", "100000")
        self.assertEqual(json.loads(script_result.stdout), json.loads(result.stdout))

    def test_invalid_samples_fail_before_worker_spawn(self):
        result = self.run_cli("calculate", "--seed", "42", "--samples", "0")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid worker request", result.stderr)

    def test_map_writes_outputs_and_invalid_options_write_nothing(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "map"
            result = self.run_cli("map", "--seed", "42", "--output-dir", str(output))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual({path.name for path in output.iterdir()},
                             {"elevation.tif", "elevation-map.png", "metadata.json"})
            metadata = json.loads((output / "metadata.json").read_text())
            self.assertEqual(metadata["worker"]["estimate"], 3.1356)
            invalid = Path(directory) / "invalid"
            result = self.run_cli("map", "--seed", "42", "--width", "8", "--output-dir", str(invalid))
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(invalid.exists())

    def test_doctor_reports_process_versions_and_functional_checks(self):
        result = self.run_cli("doctor", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["version"], "0.1.0")
        self.assertEqual(Path(report["python"]["executable"]), self.python)
        worker_name = "geo-worker.exe" if os.name == "nt" else "geo-worker"
        self.assertEqual(Path(report["worker"]["path"]), self.worker_dir / worker_name)
        self.assertTrue(report["checks"]["worker"]["ok"])
        self.assertTrue(report["checks"]["geospatial"]["ok"])
        self.assertIn("pydantic", report["dependencies"])
        self.assertIn("gdal", report["dependencies"])
        worker = self.worker_dir / worker_name
        saved = worker.read_bytes()
        try:
            worker.unlink()
            missing = self.run_cli("doctor", "--json")
            self.assertNotEqual(missing.returncode, 0)
            self.assertFalse(json.loads(missing.stdout)["checks"]["worker"]["ok"])
        finally:
            worker.write_bytes(saved)
            worker.chmod(0o755)


if __name__ == "__main__":
    unittest.main()

import json
import os
import platform
import shutil
import subprocess
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path, PurePosixPath

import numpy
import rasterio
from PIL import Image, ImageChops

from scripts.package import ARCHIVES, TARGETS, _archive_root, _python_executable

ROOT = Path(__file__).resolve().parents[1]


def _extract(archive_path: Path, destination: Path, archive_format: str) -> None:
    if archive_format == "tar.gz":
        with tarfile.open(archive_path, "r:gz") as archive:
            archive.extractall(destination, filter="data")
        return
    with zipfile.ZipFile(archive_path) as archive:
        for info in archive.infolist():
            member = PurePosixPath(info.filename)
            if member.is_absolute() or any(part in {"", ".", ".."} for part in member.parts):
                raise AssertionError(f"unsafe archive member: {info.filename}")
            path = destination.joinpath(*member.parts)
            mode = info.external_attr >> 16
            if mode & 0o170000 == 0o120000:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.symlink_to(archive.read(info).decode())
            elif info.is_dir():
                path.mkdir(parents=True, exist_ok=True)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(archive.read(info))
                if mode:
                    path.chmod(mode & 0o777)


def _run(command: Path, args: list[str], cwd: Path, env: dict[str, str]) -> str:
    return subprocess.check_output([str(command), *args], cwd=cwd, env=env, text=True)


def _environment(root: Path, cache: Path) -> dict[str, str]:
    env = dict(os.environ)
    for key in (
        "PYTHONHOME", "PYTHONPATH", "PYTHONUSERBASE", "PYTHONSTARTUP",
        "PYTHONEXECUTABLE", "PROJ_DATA", "PROJ_LIB", "GDAL_DATA",
        "GDAL_DRIVER_PATH", "MPLCONFIGDIR", "XDG_CACHE_HOME", "TMPDIR",
        "DYLD_LIBRARY_PATH", "LD_LIBRARY_PATH",
    ):
        env.pop(key, None)
    env.update({
        "PATH": "/usr/bin:/bin",
        "HOME": str(root / "home"),
        "PYTHONHOME": str(root / "hostile-python"),
        "PYTHONPATH": str(root / "hostile-path"),
        "PYTHONUSERBASE": str(root / "hostile-user"),
        "PYTHONSTARTUP": str(root / "hostile-startup.py"),
        "PYTHONEXECUTABLE": str(root / "hostile-python"),
        "PYTHONNOUSERSITE": "0",
        "UV_OFFLINE": "1",
        "PIP_NO_INDEX": "1",
        "PROJ_NETWORK": "OFF",
        "XDG_CACHE_HOME": str(cache),
        "MPLCONFIGDIR": str(cache / "matplotlib"),
        "TMPDIR": str(cache / "tmp"),
    })
    for path in (root / "home", cache / "matplotlib", cache / "tmp"):
        path.mkdir(parents=True, exist_ok=True)
    return env


def _native_probe(python: Path, env: dict[str, str]) -> dict[str, object]:
    code = (
        "import json, pyproj.datadir, pyproj._crs, rasterio._base, rasterio._env, shapely.lib; "
        "print(json.dumps({'proj_data': pyproj.datadir.get_data_dir(), "
        "'gdal_data': rasterio._env.GDALDataFinder().search(), "
        "'libraries': [pyproj._crs.__file__, rasterio._base.__file__, shapely.lib.__file__]}))"
    )
    isolated_env = {key: value for key, value in env.items() if not key.startswith("PYTHON")}
    return json.loads(subprocess.check_output([str(python), "-I", "-c", code], cwd=python.parent, env=isolated_env, text=True))


def _compare_maps(reference: Path, actual: Path) -> None:
    with rasterio.open(reference / "elevation.tif") as expected, rasterio.open(actual / "elevation.tif") as found:
        numpy.testing.assert_array_equal(found.read(1), expected.read(1))
        numpy.testing.assert_array_equal(found.read_masks(1), expected.read_masks(1))
        assert found.crs == expected.crs
        assert found.transform == expected.transform
    with Image.open(reference / "elevation-map.png") as expected, Image.open(actual / "elevation-map.png") as found:
        assert found.size == expected.size
        assert ImageChops.difference(found.convert("RGBA"), expected.convert("RGBA")).getbbox() is None
    expected_metadata = json.loads((reference / "metadata.json").read_text())
    actual_metadata = json.loads((actual / "metadata.json").read_text())
    assert actual_metadata == expected_metadata


class InstalledTests(unittest.TestCase):
    def test_archive_survives_two_moves_offline(self):
        target = TARGETS[(platform.system(), platform.machine())]
        build = ROOT / "tmp" / "build" / target
        package = json.loads((build / "package.json").read_text())
        manifest = json.loads((build / "staging" / "release-manifest.json").read_text())
        archive_format = ARCHIVES[target][1]
        archive = Path(package["archive"])
        root_name = _archive_root(manifest["distribution"], manifest["version"], target)
        wheel_output = build / "uv-install-output"
        self.assertTrue((wheel_output / "metadata.json").is_file())
        wheel_calculation = json.loads((ROOT / "tmp" / "evidence" / target / "uv-install" / "calculate.json").read_text())

        with tempfile.TemporaryDirectory(prefix="portable relocation ") as temporary:
            root = Path(temporary)
            extraction = root / "initial extract"
            first = root / "Moved once 東京"
            second = root / "Moved twice München"
            extraction.mkdir()
            _extract(archive, extraction, archive_format)
            shutil.move(extraction / root_name, first)
            shutil.rmtree(extraction)
            self.assertFalse(extraction.exists())

            first_results = self._run_at(first, root, wheel_calculation, wheel_output, "first")
            shutil.move(first, second)
            self.assertFalse(first.exists())
            second_results = self._run_at(second, root, wheel_calculation, wheel_output, "second")

            for name in ("calculate", "metadata"):
                self.assertEqual(first_results[name], second_results[name])
            self.assertEqual(first_results["doctor"]["checks"], second_results["doctor"]["checks"])
            self.assertEqual(first_results["doctor"]["dependencies"], second_results["doctor"]["dependencies"])
            _compare_maps(wheel_output, first_results["output"])
            _compare_maps(wheel_output, second_results["output"])

    def _run_at(
        self,
        installation: Path,
        temp_root: Path,
        wheel_calculation: dict[str, object],
        wheel_output: Path,
        label: str,
    ) -> dict[str, object]:
        runtime = installation / "runtime"
        launcher = installation / "bin" / ("portable-geo-spike.exe" if platform.system() == "Windows" else "portable-geo-spike")
        python = _python_executable(runtime)
        cwd = temp_root / f"unrelated cwd {label}"
        cache = temp_root / f"writable cache {label}"
        output = temp_root / f"map output {label}"
        cwd.mkdir()
        env = _environment(temp_root, cache)

        version = _run(launcher, ["--version"], cwd, env).strip()
        self.assertEqual(version, json.loads((installation / "release-manifest.json").read_text())["version"])
        native = _native_probe(python, env)
        self.assertTrue(Path(native["proj_data"]).resolve().is_relative_to(runtime.resolve()))
        self.assertTrue(Path(native["gdal_data"]).resolve().is_relative_to(runtime.resolve()))
        self.assertTrue(all(Path(path).resolve().is_relative_to(runtime.resolve()) for path in native["libraries"]))
        env.update(PROJ_DATA=str(native["proj_data"]), PROJ_LIB=str(native["proj_data"]), GDAL_DATA=str(native["gdal_data"]))

        doctor = json.loads(_run(launcher, ["doctor", "--json"], cwd, env))
        self.assertTrue(all(check["ok"] for check in doctor["checks"].values()))
        self.assertTrue(Path(doctor["python"]["executable"]).resolve().is_relative_to(runtime.resolve()))
        self.assertTrue(Path(doctor["worker"]["path"]).resolve().is_relative_to(runtime.resolve()))
        calculation = json.loads(_run(launcher, ["calculate", "--seed", "42", "--samples", "100000"], cwd, env))
        self.assertEqual(calculation["seed"], wheel_calculation["seed"])
        self.assertEqual(calculation["samples"], wheel_calculation["samples"])
        self.assertLessEqual(abs(calculation["estimate"] - wheel_calculation["estimate"]), 1e-12)
        _run(launcher, ["map", "--seed", "42", "--output-dir", str(output)], cwd, env)
        return {"calculate": calculation, "doctor": doctor, "output": output, "metadata": json.loads((output / "metadata.json").read_text())}


if __name__ == "__main__":
    unittest.main()

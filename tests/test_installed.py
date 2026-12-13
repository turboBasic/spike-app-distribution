import json
import hashlib
import os
import platform
import signal
import shutil
import subprocess
import tarfile
import tempfile
import time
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
    code = """
import ctypes
import json
import os
import pathlib
import re
import sys
import numpy
import pyproj
import pyproj._crs
import rasterio
import rasterio._base
import rasterio._env
from rasterio.io import MemoryFile
import shapely
import shapely.lib

pyproj.Transformer.from_crs("EPSG:4326", "EPSG:32632", always_xy=True).transform(8.2417, 50.0782)
with rasterio.Env() as environment:
    environment.drivers()
with MemoryFile() as memory_file:
    with memory_file.open(driver="GTiff", width=1, height=1, count=1, dtype="uint8") as dataset:
        dataset.write(numpy.zeros((1, 1, 1), dtype="uint8"))

if sys.platform == "darwin":
    dyld = ctypes.CDLL(None)
    dyld._dyld_image_count.restype = ctypes.c_uint32
    dyld._dyld_get_image_name.argtypes = [ctypes.c_uint32]
    dyld._dyld_get_image_name.restype = ctypes.c_char_p
    loaded = [os.fsdecode(dyld._dyld_get_image_name(i)) for i in range(dyld._dyld_image_count())]
elif os.name == "nt":
    from ctypes import wintypes
    psapi = ctypes.WinDLL("psapi.dll")
    kernel32 = ctypes.WinDLL("kernel32.dll")
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    psapi.EnumProcessModules.argtypes = (
        wintypes.HANDLE, ctypes.POINTER(wintypes.HMODULE), wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    )
    psapi.EnumProcessModules.restype = wintypes.BOOL
    psapi.GetModuleFileNameExW.argtypes = (
        wintypes.HANDLE, wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD,
    )
    psapi.GetModuleFileNameExW.restype = wintypes.DWORD
    process = kernel32.GetCurrentProcess()
    modules = (wintypes.HMODULE * 4096)()
    needed = wintypes.DWORD()
    if not psapi.EnumProcessModules(process, modules, ctypes.sizeof(modules), ctypes.byref(needed)):
        raise ctypes.WinError()
    loaded = []
    for module in modules[:needed.value // ctypes.sizeof(wintypes.HMODULE)]:
        path = ctypes.create_unicode_buffer(32768)
        if psapi.GetModuleFileNameExW(process, module, path, len(path)):
            loaded.append(path.value)
else:
    loaded = []
    with open("/proc/self/maps", encoding="utf-8") as maps:
        for line in maps:
            parts = line.split()
            if len(parts) >= 6 and parts[-1].startswith("/"):
                loaded.append(re.sub(r"\\\\([0-7]{3})", lambda match: chr(int(match.group(1), 8)), parts[-1]))

native_libraries = [
    path for path in set(loaded)
    if any(token in pathlib.Path(path).name.lower() for token in ("gdal", "proj", "geos"))
]
native_components = {
    component: [path for path in native_libraries if component in pathlib.Path(path).name.lower()]
    for component in ("gdal", "proj", "geos")
}
if os.name != "nt" and sys.platform != "darwin":
    for component, extension in (("gdal", rasterio._base), ("proj", pyproj._crs), ("geos", shapely.lib)):
        if not native_components[component]:
            native_components[component] = [extension.__file__]
print(json.dumps({
    "proj_data": pyproj.datadir.get_data_dir(),
    "gdal_data": rasterio._env.GDALDataFinder().search(),
    "extensions": [pyproj._crs.__file__, rasterio._base.__file__, shapely.lib.__file__],
    "native_libraries": sorted(native_libraries),
    "native_components": native_components,
}))
"""
    isolated_env = {key: value for key, value in env.items() if not key.startswith("PYTHON")}
    return json.loads(subprocess.check_output([str(python), "-I", "-c", code], cwd=python.parent, env=isolated_env, text=True))


def _native_relative(native: dict[str, object], runtime: Path) -> dict[str, object]:
    relative = {}
    for key, value in native.items():
        if key in {"extensions", "native_libraries"}:
            relative[key] = sorted(Path(path).resolve().relative_to(runtime.resolve()).as_posix() for path in value)
        elif key == "native_components":
            relative[key] = {
                component: sorted(Path(path).resolve().relative_to(runtime.resolve()).as_posix() for path in paths)
                for component, paths in value.items()
            }
        else:
            relative[key] = Path(value).resolve().relative_to(runtime.resolve()).as_posix()
    return relative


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


def _snapshot(root: Path) -> dict[str, tuple[str, int, str]]:
    snapshot = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        mode = path.lstat().st_mode
        if path.is_symlink():
            snapshot[relative] = ("link", mode, os.readlink(path))
        elif path.is_dir():
            snapshot[relative] = ("directory", mode, "")
        else:
            snapshot[relative] = ("file", mode, hashlib.sha256(path.read_bytes()).hexdigest())
    return snapshot


def _make_read_only(root: Path) -> None:
    for path in sorted(root.rglob("*"), reverse=True):
        if not path.is_symlink():
            try:
                path.chmod(path.stat().st_mode & ~0o222)
            except OSError:
                pass
    try:
        root.chmod(root.stat().st_mode & ~0o222)
    except OSError:
        pass


def _make_writable(root: Path) -> None:
    for path in sorted(root.rglob("*"), reverse=True):
        if not path.is_symlink():
            try:
                path.chmod(path.stat().st_mode | (0o700 if path.is_dir() else 0o600))
            except OSError:
                pass
    try:
        root.chmod(root.stat().st_mode | 0o700)
    except OSError:
        pass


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
            self.assertEqual(
                _native_relative(first_results["native"], first_results["runtime"]),
                _native_relative(second_results["native"], second_results["runtime"]),
            )
            _compare_maps(wheel_output, first_results["output"])
            _compare_maps(wheel_output, second_results["output"])
            self._assert_failures_leave_read_only_install_unchanged(second, root)
            evidence = ROOT / "tmp" / "evidence" / target
            evidence.mkdir(parents=True, exist_ok=True)
            (evidence / "installed.json").write_text(json.dumps({
                "target": target,
                "sanitized_local": "PASS",
                "clean_machine": "NOT RUN: no clean machine was available",
                "native_data": {
                    "proj": first_results["native"]["proj_data"],
                    "gdal": first_results["native"]["gdal_data"],
                },
                "native_libraries": first_results["native"]["native_libraries"],
            }, indent=2) + "\n")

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
        self._assert_bundled_native_libraries(native, runtime)
        env.update(PROJ_DATA=str(native["proj_data"]), PROJ_LIB=str(native["proj_data"]), GDAL_DATA=str(native["gdal_data"]))

        doctor = json.loads(_run(launcher, ["doctor", "--json"], cwd, env))
        self.assertTrue(all(check["ok"] for check in doctor["checks"].values()))
        python_executable = doctor["python"]["executable"]
        if os.name == "nt" and python_executable.startswith("\\\\?\\"):
            python_executable = python_executable[4:]
        self.assertTrue(Path(python_executable).resolve().is_relative_to(runtime.resolve()), python_executable)
        self.assertTrue(Path(doctor["worker"]["path"]).resolve().is_relative_to(runtime.resolve()))
        calculation = json.loads(_run(launcher, ["calculate", "--seed", "42", "--samples", "100000"], cwd, env))
        self.assertEqual(calculation["seed"], wheel_calculation["seed"])
        self.assertEqual(calculation["samples"], wheel_calculation["samples"])
        self.assertLessEqual(abs(calculation["estimate"] - wheel_calculation["estimate"]), 1e-12)
        _run(launcher, ["map", "--seed", "42", "--output-dir", str(output)], cwd, env)
        return {
            "calculate": calculation,
            "doctor": doctor,
            "native": native,
            "output": output,
            "metadata": json.loads((output / "metadata.json").read_text()),
            "runtime": runtime,
        }

    def _assert_bundled_native_libraries(self, native: dict[str, object], runtime: Path) -> None:
        self.assertTrue(all(Path(path).resolve().is_relative_to(runtime.resolve()) for path in native["extensions"]))
        for component, libraries in native["native_components"].items():
            self.assertTrue(libraries, f"no loaded {component} library found")
            self.assertTrue(all(Path(path).resolve().is_relative_to(runtime.resolve()) for path in libraries), libraries)

    def _assert_failures_leave_read_only_install_unchanged(self, installation: Path, temp_root: Path) -> None:
        _make_read_only(installation)
        try:
            self._check_read_only_failures(installation, temp_root)
        finally:
            _make_writable(installation)

    def _check_read_only_failures(self, installation: Path, temp_root: Path) -> None:
        before = _snapshot(installation)
        runtime = installation / "runtime"
        launcher = installation / "bin" / ("portable-geo-spike.exe" if platform.system() == "Windows" else "portable-geo-spike")
        python = _python_executable(runtime)
        cwd = temp_root / "failure check cwd"
        cache = temp_root / "failure check cache"
        output = temp_root / "quoted output 雪 and spaces"
        cwd.mkdir()
        env = _environment(temp_root, cache)
        native = _native_probe(python, env)
        self._assert_bundled_native_libraries(native, runtime)
        env.update(PROJ_DATA=str(native["proj_data"]), PROJ_LIB=str(native["proj_data"]), GDAL_DATA=str(native["gdal_data"]))

        quoted = subprocess.run(
            [str(launcher), "map", "--seed", "42", "--output-dir", str(output)],
            cwd=cwd,
            env=env,
            text=True,
            capture_output=True,
            check=True,
        )
        self.assertTrue(json.loads(quoted.stdout))
        self.assertEqual(quoted.stderr, "")
        self.assertTrue((output / "elevation.tif").is_file())

        failed = subprocess.run(
            [str(launcher), "calculate", "--seed", "42", "--samples", "0"],
            cwd=cwd,
            env=env,
            text=True,
            capture_output=True,
        )
        self.assertNotEqual(failed.returncode, 0)
        self.assertEqual(failed.stdout, "")
        self.assertIn("invalid worker request", failed.stderr)

        cancel_output = temp_root / "cancelled map"
        command = [str(launcher), "map", "--seed", "42", "--width", "1024", "--height", "1024", "--output-dir", str(cancel_output)]
        options = {"cwd": cwd, "env": env, "stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "text": True}
        if os.name == "nt":
            process = subprocess.Popen(command, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP, **options)
        else:
            process = subprocess.Popen(command, start_new_session=True, **options)
        process_group = process.pid
        deadline = time.monotonic() + 15
        raster = cancel_output / "elevation.tif"
        while process.poll() is None and not raster.is_file() and time.monotonic() < deadline:
            time.sleep(0.02)
        if process.poll() is not None or not raster.is_file():
            if os.name == "nt":
                process.kill()
            else:
                os.killpg(process_group, signal.SIGKILL)
            process.communicate()
            self.fail("map did not reach a cancellable phase")
        if os.name == "nt":
            process.send_signal(signal.CTRL_BREAK_EVENT)
        else:
            os.killpg(process_group, signal.SIGINT)
        try:
            stdout, stderr = process.communicate(timeout=15)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                process.kill()
            else:
                os.killpg(process_group, signal.SIGKILL)
            stdout, stderr = process.communicate()
            self.fail(f"cancelled map did not exit: {stdout}{stderr}")
        self.assertNotEqual(process.returncode, 0)
        self.assertEqual(_snapshot(installation), before)
        # Windows may terminate the launcher on CTRL_BREAK before it can emit stderr.
        if os.name != "nt":
            self.assertTrue(stdout or stderr, f"interrupted map exited {process.returncode} without output")
        if os.name != "nt":
            orphan_deadline = time.monotonic() + 3
            while time.monotonic() < orphan_deadline:
                try:
                    os.killpg(process_group, 0)
                except ProcessLookupError:
                    break
                time.sleep(0.02)
            else:
                self.fail(f"cancelled process group {process_group} still has processes")


if __name__ == "__main__":
    unittest.main()

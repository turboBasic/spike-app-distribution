from __future__ import annotations

import argparse
import json
import platform
import sys
from pathlib import Path

import matplotlib
import numpy
import pydantic
import pyproj
import rasterio
import shapely

from . import __version__
from .geo import MapOptions, create_map, raster_probe
from .worker import WorkerError, calculate, worker_path


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(prog="portable-geo-spike")
    result.add_argument("--version", action="version", version=__version__)
    commands = result.add_subparsers(dest="command", required=True)
    command = commands.add_parser("calculate", help="estimate pi with the native worker")
    command.add_argument("--seed", type=int, required=True)
    command.add_argument("--samples", type=int, required=True)
    map_command = commands.add_parser("map", help="write a simulated elevation map")
    map_command.add_argument("--seed", type=int, default=42)
    map_command.add_argument("--output-dir", type=Path, default=Path("output"))
    map_command.add_argument("--width", type=int, default=128)
    map_command.add_argument("--height", type=int, default=128)
    doctor_command = commands.add_parser("doctor", help="report runtime and functional checks")
    doctor_command.add_argument("--json", action="store_true", required=True)
    return result


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == "doctor":
            try:
                calculation = calculate(42, 100_000)
                worker_check = {"ok": True, "protocol_version": calculation.protocol_version,
                                "estimate": calculation.estimate}
            except WorkerError as error:
                worker_check = {"ok": False, "error": str(error)}
            try:
                raster_check = raster_probe()
                raster_ok = raster_check["crs"] == "EPSG:32632" and raster_check["max"] > raster_check["min"]
                raster_check["ok"] = raster_ok
            except Exception as error:
                raster_check = {"ok": False, "error": str(error)}
            checks = {"worker": worker_check, "geospatial": raster_check}
            result = {
                "version": __version__,
                "python": {"executable": sys.executable, "version": platform.python_version()},
                "platform": platform.platform(),
                "dependencies": {
                    "matplotlib": matplotlib.__version__, "numpy": numpy.__version__,
                    "pydantic": pydantic.__version__,
                    "pyproj": pyproj.__version__, "rasterio": rasterio.__version__,
                    "shapely": shapely.__version__,
                    "gdal": rasterio.__gdal_version__, "proj": pyproj.proj_version_str,
                    "geos": shapely.geos_version_string,
                },
                "worker": {"path": str(worker_path()), **worker_check},
                "checks": checks,
            }
            print(json.dumps(result, sort_keys=True))
            return 0 if all(check["ok"] for check in checks.values()) else 1
        if args.command == "map":
            options = MapOptions(seed=args.seed, width=args.width, height=args.height)
            result = calculate(args.seed, 100_000)
            paths = create_map(args.output_dir, options, result.model_dump(mode="json"))
            print(json.dumps({key: str(path) for key, path in paths.items()}, sort_keys=True))
            return 0
        response = calculate(args.seed, args.samples)
    except WorkerError as error:
        print(f"portable-geo-spike: {error}", file=sys.stderr)
        return 1
    print(json.dumps(response.model_dump(mode="json"), sort_keys=True))
    return 0

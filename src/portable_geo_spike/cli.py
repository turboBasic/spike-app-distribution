from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .geo import MapOptions, create_map
from .worker import WorkerError, calculate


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
    return result


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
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

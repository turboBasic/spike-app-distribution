from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .worker import WorkerError, calculate


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(prog="portable-geo-spike")
    result.add_argument("--version", action="version", version=__version__)
    commands = result.add_subparsers(dest="command", required=True)
    command = commands.add_parser("calculate", help="estimate pi with the native worker")
    command.add_argument("--seed", type=int, required=True)
    command.add_argument("--samples", type=int, required=True)
    return result


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        response = calculate(args.seed, args.samples)
    except WorkerError as error:
        print(f"portable-geo-spike: {error}", file=sys.stderr)
        return 1
    print(json.dumps(response.model_dump(mode="json"), sort_keys=True))
    return 0

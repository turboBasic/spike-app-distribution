from __future__ import annotations

import json
import os
import subprocess
import threading
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationError

PROTOCOL_VERSION = 1
MAX_REQUEST_BYTES = 4096
MAX_RESPONSE_BYTES = 4096
MAX_STDERR_BYTES = 4096


class WorkerError(RuntimeError):
    """The worker could not complete or return a valid response."""


class CalculationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    operation: str = "calculate"
    protocol_version: Annotated[int, Field(ge=1, le=1)] = PROTOCOL_VERSION
    seed: Annotated[int, Field(ge=0, le=2**64 - 1)]
    samples: Annotated[int, Field(ge=1, le=10_000_000)]


class CalculationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    protocol_version: Annotated[int, Field(ge=1, le=1)]
    operation: Annotated[str, Field(pattern="^calculate$")]
    seed: Annotated[int, Field(ge=0, le=2**64 - 1)]
    samples: Annotated[int, Field(ge=1, le=10_000_000)]
    estimate: Annotated[float, Field(gt=0, lt=4)]


def worker_path() -> Path:
    return Path(__file__).resolve().parent / "bin" / ("geo-worker.exe" if os.name == "nt" else "geo-worker")


def calculate(seed: int, samples: int, *, timeout: float = 30) -> CalculationResponse:
    try:
        request = CalculationRequest(seed=seed, samples=samples)
    except ValidationError as error:
        raise WorkerError(f"invalid worker request: {error}") from error
    payload = request.model_dump_json().encode("utf-8")
    if len(payload) > MAX_REQUEST_BYTES:
        raise WorkerError("worker request exceeds size limit")
    executable = worker_path()
    if not executable.is_file():
        raise WorkerError(f"worker executable not found: {executable}")
    if os.name != "nt" and not os.access(executable, os.X_OK):
        raise WorkerError(f"worker executable is not executable: {executable}")
    process = subprocess.Popen([str(executable)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    stdout = bytearray()
    stderr = bytearray()
    oversized = threading.Event()

    def drain(stream, buffer: bytearray, limit: int, stop_on_limit: bool = False) -> None:
        total = 0
        while chunk := stream.read(1024):
            total += len(chunk)
            if len(buffer) < limit:
                buffer.extend(chunk[: limit - len(buffer)])
            if stop_on_limit and total > limit:
                oversized.set()
                process.kill()
                break

    readers = [
        threading.Thread(target=drain, args=(process.stdout, stdout, MAX_RESPONSE_BYTES, True)),
        threading.Thread(target=drain, args=(process.stderr, stderr, MAX_STDERR_BYTES)),
    ]
    for reader in readers:
        reader.start()
    try:
        process.stdin.write(payload)
        process.stdin.close()
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired as error:
        process.kill()
        process.wait()
        raise WorkerError(f"worker timed out after {timeout} seconds") from error
    except OSError as error:
        process.kill()
        process.wait()
        raise WorkerError(f"worker communication failed: {error}") from error
    except BaseException:
        process.kill()
        process.wait()
        raise
    finally:
        for reader in readers:
            reader.join()
        process.stdout.close()
        process.stderr.close()
    stderr_message = error_text(bytes(stderr))
    if oversized.is_set():
        raise WorkerError("worker response exceeds size limit")
    if process.returncode:
        raise WorkerError(f"worker exited with status {process.returncode}: {stderr_message}")
    try:
        response = CalculationResponse.model_validate_json(bytes(stdout))
    except (ValidationError, ValueError) as error:
        diagnostic = f": {stderr_message}" if stderr_message else ""
        raise WorkerError(f"worker returned invalid response{diagnostic}: {error}") from error
    if response.seed != seed or response.samples != samples:
        raise WorkerError("worker response does not match the request")
    return response


def error_text(stderr: bytes) -> str:
    return stderr.decode("utf-8", errors="replace").strip()

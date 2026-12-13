import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from portable_geo_spike import worker


class WorkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tempdir = tempfile.TemporaryDirectory()
        executable = Path(cls.tempdir.name) / ("geo-worker.exe" if os.name == "nt" else "geo-worker")
        source = Path("tmp/build/darwin-arm64/geo-worker")
        shutil.copy2(source, executable)
        if os.name != "nt":
            executable.chmod(0o755)
        cls.executable = executable

    @classmethod
    def tearDownClass(cls):
        cls.tempdir.cleanup()

    def invoke(self, seed=42, samples=100_000, **kwargs):
        with patch.object(worker, "worker_path", return_value=self.executable):
            return worker.calculate(seed, samples, **kwargs)

    def test_real_worker_response_and_repeatability(self):
        first = self.invoke()
        second = self.invoke()
        self.assertEqual(first, second)
        self.assertEqual((first.protocol_version, first.seed, first.samples), (1, 42, 100_000))
        self.assertAlmostEqual(first.estimate, 3.1356)

    def test_invalid_request_fails_before_process_launch(self):
        with patch.object(worker.subprocess, "run") as run:
            with self.assertRaises(worker.WorkerError):
                self.invoke(samples=0)
        run.assert_not_called()

    def test_missing_worker_reports_path(self):
        with patch.object(worker, "worker_path", return_value=Path(self.tempdir.name) / "missing"):
            with self.assertRaisesRegex(worker.WorkerError, "not found"):
                worker.calculate(1, 1)

    def test_timeout_and_process_failures_are_reported(self):
        with patch.object(worker, "worker_path", return_value=self.executable), patch.object(
            worker.subprocess, "run", side_effect=worker.subprocess.TimeoutExpired("worker", 0.01)
        ):
            with self.assertRaisesRegex(worker.WorkerError, "timed out"):
                worker.calculate(1, 1, timeout=0.01)
        failing = Path(self.tempdir.name) / "failing"
        failing.write_text("#!/bin/sh\ncat >/dev/null\necho 'bad request' >&2\nexit 2\n")
        failing.chmod(0o755)
        with patch.object(worker, "worker_path", return_value=failing):
            with self.assertRaisesRegex(worker.WorkerError, "bad request"):
                worker.calculate(1, 1)

    def test_malformed_oversized_and_mismatched_responses_fail(self):
        cases = [
            (b"not json", b""),
            (b" " * (worker.MAX_RESPONSE_BYTES + 1), b""),
            (json.dumps({"protocol_version": 1, "operation": "calculate", "seed": 2, "samples": 1, "estimate": 3.0}).encode(), b""),
        ]
        for stdout, stderr in cases:
            with self.subTest(stdout=stdout[:16]), patch.object(worker, "worker_path", return_value=self.executable), patch.object(
                worker.subprocess, "run", return_value=worker.subprocess.CompletedProcess([], 0, stdout, stderr)
            ):
                with self.assertRaises(worker.WorkerError):
                    worker.calculate(1, 1)

    def test_oversized_child_output_is_terminated_and_reaped(self):
        script = Path(self.tempdir.name) / "oversized.py"
        script.write_text("import sys\nsys.stdin.read()\nsys.stdout.write('x' * 10000000)\n")
        executable = Path(self.tempdir.name) / "oversized"
        executable.write_text(f"#!/bin/sh\nexec {os.sys.executable} {script}\n")
        executable.chmod(0o755)
        with patch.object(worker, "worker_path", return_value=executable):
            with self.assertRaisesRegex(worker.WorkerError, "exceeds size limit"):
                worker.calculate(1, 1)


if __name__ == "__main__":
    unittest.main()

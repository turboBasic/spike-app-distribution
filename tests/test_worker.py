import io
import json
import os
import platform
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from portable_geo_spike import worker
from scripts.build import TARGETS


class FakeProcess:
    def __init__(self, stdout=b"", stderr=b"", returncode=0, timeout=False, interrupt=False):
        self.stdin = io.BytesIO()
        self.stdout = io.BytesIO(stdout)
        self.stderr = io.BytesIO(stderr)
        self.result = returncode
        self.timeout = timeout
        self.interrupt = interrupt
        self.wait_calls = 0
        self.killed = False
        self.returncode = None

    def wait(self, timeout=None):
        if self.wait_calls == 0 and self.timeout:
            self.wait_calls += 1
            raise worker.subprocess.TimeoutExpired("worker", timeout)
        if self.wait_calls == 0 and self.interrupt:
            self.wait_calls += 1
            raise KeyboardInterrupt
        self.wait_calls += 1
        self.returncode = -9 if self.killed else self.result
        return self.returncode

    def kill(self):
        self.killed = True


class WorkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tempdir = tempfile.TemporaryDirectory()
        executable = Path(cls.tempdir.name) / ("geo-worker.exe" if os.name == "nt" else "geo-worker")
        target = TARGETS[(platform.system(), platform.machine())]
        source = Path("tmp/build") / target / ("geo-worker.exe" if os.name == "nt" else "geo-worker")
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
        with patch.object(worker.subprocess, "Popen") as popen:
            with self.assertRaises(worker.WorkerError):
                self.invoke(samples=0)
        popen.assert_not_called()

    def test_missing_worker_reports_path(self):
        with patch.object(worker, "worker_path", return_value=Path(self.tempdir.name) / "missing"):
            with self.assertRaisesRegex(worker.WorkerError, "not found"):
                worker.calculate(1, 1)

    def test_timeout_and_process_failures_are_reported(self):
        timed_out = FakeProcess(timeout=True)
        with patch.object(worker.subprocess, "Popen", return_value=timed_out):
            with self.assertRaisesRegex(worker.WorkerError, "timed out"):
                self.invoke(1, 1, timeout=0.01)
        self.assertTrue(timed_out.killed)
        self.assertEqual(timed_out.wait_calls, 2)

        failed = FakeProcess(stderr=b"bad request", returncode=2)
        with patch.object(worker.subprocess, "Popen", return_value=failed):
            with self.assertRaisesRegex(worker.WorkerError, "bad request"):
                self.invoke(1, 1)

    def test_malformed_oversized_and_mismatched_responses_fail(self):
        cases = [b"not json", b" " * (worker.MAX_RESPONSE_BYTES + 1), json.dumps({"protocol_version": 1, "operation": "calculate", "seed": 2, "samples": 1, "estimate": 3.0}).encode()]
        for stdout in cases:
            process = FakeProcess(stdout=stdout)
            with self.subTest(stdout=stdout[:16]), patch.object(worker.subprocess, "Popen", return_value=process):
                with self.assertRaises(worker.WorkerError):
                    self.invoke(1, 1)

    def test_oversized_child_output_is_terminated_and_reaped(self):
        process = FakeProcess(stdout=b"x" * (worker.MAX_RESPONSE_BYTES + 1024))
        with patch.object(worker.subprocess, "Popen", return_value=process):
            with self.assertRaisesRegex(worker.WorkerError, "exceeds size limit"):
                self.invoke(1, 1)
        self.assertTrue(process.killed)
        self.assertEqual(process.wait_calls, 1)

    def test_worker_resolution_ignores_path_decoys(self):
        decoy_dir = Path(self.tempdir.name) / "decoys"
        decoy_dir.mkdir()
        decoy = decoy_dir / "geo-worker"
        decoy.write_text("decoy")
        with patch.dict(os.environ, {"PATH": str(decoy_dir)}):
            response = self.invoke()
        self.assertEqual(response.estimate, 3.1356)

    def test_interrupt_kills_and_reaps_child(self):
        process = FakeProcess(interrupt=True)
        with patch.object(worker.subprocess, "Popen", return_value=process):
            with self.assertRaises(KeyboardInterrupt):
                self.invoke(1, 1)
        self.assertTrue(process.killed)
        self.assertEqual(process.wait_calls, 2)


if __name__ == "__main__":
    unittest.main()

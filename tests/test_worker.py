import json
import os
import shutil
import tempfile
import threading
import time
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
        cases = [b"not json", b" " * (worker.MAX_RESPONSE_BYTES + 1), json.dumps({"protocol_version": 1, "operation": "calculate", "seed": 2, "samples": 1, "estimate": 3.0}).encode()]
        for index, stdout in enumerate(cases):
            executable = Path(self.tempdir.name) / f"response-{index}"
            executable.write_text(f"#!/bin/sh\ncat >/dev/null\nprintf '%s' '{stdout.decode()}'\n")
            executable.chmod(0o755)
            with self.subTest(stdout=stdout[:16]), patch.object(worker, "worker_path", return_value=executable):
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

    def test_worker_resolution_ignores_path_decoys(self):
        decoy_dir = Path(self.tempdir.name) / "decoys"
        decoy_dir.mkdir()
        decoy = decoy_dir / "geo-worker"
        decoy.write_text("#!/bin/sh\necho decoy\n")
        decoy.chmod(0o755)
        with patch.dict(os.environ, {"PATH": str(decoy_dir)}):
            response = self.invoke()
        self.assertEqual(response.estimate, 3.1356)

    def test_interrupt_kills_and_reaps_child(self):
        pidfile = Path(self.tempdir.name) / "child.pid"
        sleeper = Path(self.tempdir.name) / "sleeper"
        sleeper.write_text(f"#!{os.sys.executable}\nimport sys, time\nsys.stdin.read()\nopen({str(pidfile)!r}, 'w').write(str(__import__('os').getpid()))\ntime.sleep(30)\n")
        sleeper.chmod(0o755)
        original_popen = worker.subprocess.Popen

        class InterruptingProcess:
            def __init__(self, *args, **kwargs):
                self.child = original_popen(*args, **kwargs)
                self.interrupted = False

            def __getattr__(self, name):
                return getattr(self.child, name)

            def wait(self, *args, **kwargs):
                if not self.interrupted:
                    self.interrupted = True
                    for _ in range(100):
                        if pidfile.exists():
                            break
                        time.sleep(0.01)
                    raise KeyboardInterrupt
                return self.child.wait(*args, **kwargs)

        with patch.object(worker, "worker_path", return_value=sleeper), patch.object(worker.subprocess, "Popen", InterruptingProcess):
            with self.assertRaises(KeyboardInterrupt):
                worker.calculate(1, 1)
        pid = int(pidfile.read_text())
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)


if __name__ == "__main__":
    unittest.main()

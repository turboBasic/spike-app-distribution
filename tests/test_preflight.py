import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.preflight import run_locked_wheel_install, verify_digest, verify_host


class PreflightTests(unittest.TestCase):
    def test_digest_rejects_changed_archive(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "pbs.tar.gz"
            archive.write_bytes(b"not the pinned archive")
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                verify_digest(archive, "0" * 64)

    def test_host_probe_must_match_native_target(self):
        with self.assertRaisesRegex(RuntimeError, "host mismatch"):
            verify_host(
                {"os": "Linux", "architecture": "x86_64"},
                {"os": "Darwin", "architecture": "arm64"},
            )

    @patch("scripts.preflight.subprocess.run")
    def test_locked_install_forbids_source_builds(self, run):
        with tempfile.TemporaryDirectory() as directory:
            run_locked_wheel_install(
                Path("/runtime/python"),
                Path("/project"),
                Path(directory) / "venv",
                Path(directory) / "preflight.log",
            )
        args, kwargs = run.call_args
        self.assertIn("--no-build", args[0])
        self.assertIn("--locked", args[0])
        self.assertTrue(kwargs["check"])


if __name__ == "__main__":
    unittest.main()

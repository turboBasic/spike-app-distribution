import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import build


class BuildTests(unittest.TestCase):
    @patch.object(build.platform, "system", return_value="Linux")
    @patch.object(build.platform, "machine", return_value="x86_64")
    def test_prebuilt_binaries_are_checked_before_manifesting(self, *_):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "native/target/release"
            target.mkdir(parents=True)
            for name in ("geo-worker", "standalone-launcher"):
                binary = target / name
                binary.write_text("#!/bin/sh\necho 0.1.0\n")
                binary.chmod(0o755)
            with patch.object(build, "ROOT", root), patch.object(build, "_project_version", return_value="0.1.0"), patch.dict(os.environ, {"PREBUILT_NATIVE_WORKER": "1"}):
                manifest = build.build()
            self.assertEqual(manifest["target"], "linux-amd64")
            self.assertTrue((root / "tmp/build/linux-amd64/build.json").is_file())

    @patch.object(build.platform, "system", return_value="Darwin")
    @patch.object(build.platform, "machine", return_value="arm64")
    def test_prebuilt_binaries_rejected_off_linux(self, *_):
        with patch.dict(os.environ, {"PREBUILT_NATIVE_WORKER": "1"}), self.assertRaisesRegex(RuntimeError, "only on Linux"):
            build.build()


if __name__ == "__main__":
    unittest.main()

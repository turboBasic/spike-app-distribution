import tempfile
import unittest
from pathlib import Path

from scripts.package import _remove_direct_wheel_reference


class PackageTests(unittest.TestCase):
    def test_installed_metadata_is_parsed_as_bytes(self):
        with tempfile.TemporaryDirectory() as temporary:
            metadata = Path(temporary) / "portable_geo_spike-0.1.0.dist-info"
            metadata.mkdir()
            (metadata / "METADATA").write_bytes(
                b"Name: portable-geo-spike\r\nVersion: 0.1.0\r\n\r\n" + b"x" * 112199 + b"\x9d"
            )
            direct_url = metadata / "direct_url.json"
            direct_url.write_text("{}")

            _remove_direct_wheel_reference(Path(temporary), "portable-geo-spike", "0.1.0")

            self.assertFalse(direct_url.exists())


if __name__ == "__main__":
    unittest.main()

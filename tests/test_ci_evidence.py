import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scripts.ci_evidence import collect


class CiEvidenceTests(unittest.TestCase):
    def test_inventory_contains_versions_timings_sizes_and_hashes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            build = root / "build"
            evidence = root / "evidence"
            examples = build / "uv-install-output"
            examples.mkdir(parents=True)
            (evidence / "uv-install").mkdir(parents=True)
            for name in ("wheel.whl", "archive.tar.gz"):
                (build / name).write_bytes(name.encode())
            for name in ("elevation.tif", "elevation-map.png", "metadata.json"):
                (examples / name).write_bytes(name.encode())
            (build / "package.json").write_text(json.dumps({
                "wheel": str(build / "wheel.whl"),
                "archive": str(build / "archive.tar.gz"),
                "version": "0.1.0",
            }))
            (evidence / "preflight.json").write_text(json.dumps({
                "target": "darwin-arm64", "os": "Darwin", "architecture": "arm64", "version": "3.13.18",
            }))
            (evidence / "uv-install" / "doctor.json").write_text(json.dumps({
                "platform": "macOS-test-arm64", "dependencies": {"numpy": "2.5.5"},
            }))
            (evidence / "versions.txt").write_text("runner_label=macos-26\nuv=uv 0.13.14\n")
            (evidence / "timings.txt").write_text("build 12\n")

            result = collect(build, evidence)

        self.assertEqual(result["versions"]["uv"], "uv 0.13.14")
        self.assertEqual(result["versions"]["runner_label"], "macos-26")
        self.assertEqual(result["versions"]["host_platform"], "macOS-test-arm64")
        self.assertEqual(result["timings_seconds"], {"build": 12})
        self.assertEqual(result["artifacts"][0]["bytes"], len(b"wheel.whl"))
        self.assertEqual(result["artifacts"][0]["sha256"], hashlib.sha256(b"wheel.whl").hexdigest())
        self.assertEqual({item["name"] for item in result["examples"]}, {
            "elevation.tif", "elevation-map.png", "metadata.json",
        })


if __name__ == "__main__":
    unittest.main()

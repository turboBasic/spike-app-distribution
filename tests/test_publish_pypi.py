import copy
import hashlib
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from scripts.publish_pypi import (
    TARGETS,
    REQUIRED_SOURCE_JOBS,
    expected_wheels,
    download_testpypi_wheel,
    prepare_missing_wheels,
    select_target_wheel,
    validate_bundle,
    validate_source,
    verify_target_wheel,
)


TAG = "v0.3.4"
VERSION = "0.3.4"
REPOSITORY = "turboBasic/spike-app-distribution"
RUN_ID = 1234
HEAD_SHA = "a" * 40


def _source_records():
    run = {
        "id": RUN_ID,
        "repository": {"full_name": REPOSITORY},
        "workflow_id": 7,
        "event": "push",
        "head_branch": TAG,
        "head_sha": HEAD_SHA,
        "status": "completed",
        "conclusion": "success",
    }
    workflow = {"id": 7, "path": ".github/workflows/release.yml"}
    artifact = {"name": f"portable-python-release-{TAG}-{HEAD_SHA}", "expired": False}
    jobs = {
        "jobs": [
            {"name": name, "status": "completed", "conclusion": "success"}
            for name in REQUIRED_SOURCE_JOBS
        ],
    }
    return run, workflow, {"artifacts": [artifact]}, jobs


class PublishPypiSourceTests(unittest.TestCase):
    @patch("scripts.publish_pypi.time.sleep")
    @patch("scripts.publish_pypi.subprocess.run")
    def test_testpypi_download_retries_only_missing_version(self, run, sleep):
        run.side_effect = [
            unittest.mock.Mock(
                returncode=1,
                stderr=f"ERROR: No matching distribution found for portable-geo-spike=={VERSION}",
            ),
            unittest.mock.Mock(returncode=0, stderr=""),
        ]
        with tempfile.TemporaryDirectory() as temporary:
            download_testpypi_wheel(VERSION, Path(temporary))
        self.assertEqual(run.call_count, 2)
        self.assertEqual(
            run.call_args.args[0][:7],
            ["uv", "tool", "run", "--with", "pip", "pip", "download"],
        )
        sleep.assert_called_once_with(10)

    @patch("scripts.publish_pypi.time.sleep")
    @patch("scripts.publish_pypi.subprocess.run")
    def test_testpypi_download_fails_fast_for_other_errors(self, run, sleep):
        run.return_value = unittest.mock.Mock(returncode=1, stderr="ERROR: network unavailable")
        with tempfile.TemporaryDirectory() as temporary, self.assertRaisesRegex(RuntimeError, "network unavailable"):
            download_testpypi_wheel(VERSION, Path(temporary))
        run.assert_called_once()
        sleep.assert_not_called()

    @patch("scripts.publish_pypi.time.sleep")
    @patch("scripts.publish_pypi.subprocess.run")
    def test_testpypi_download_fails_fast_when_another_requirement_is_missing(self, run, sleep):
        run.return_value = unittest.mock.Mock(
            returncode=1,
            stderr="ERROR: No matching distribution found for another-package==1.0",
        )
        with tempfile.TemporaryDirectory() as temporary, self.assertRaisesRegex(RuntimeError, "another-package"):
            download_testpypi_wheel(VERSION, Path(temporary))
        run.assert_called_once()
        sleep.assert_not_called()

    def test_accepts_successful_testpypi_release_run(self):
        result = validate_source(REPOSITORY, RUN_ID, TAG, f"refs/tags/{TAG}", HEAD_SHA, *_source_records())
        self.assertEqual(result, (f"portable-python-release-{TAG}-{HEAD_SHA}", HEAD_SHA))

    def test_rejects_wrong_source_identity(self):
        mutations = (
            ("run", lambda data: data[0].update(id=RUN_ID + 1)),
            ("repository", lambda data: data[0]["repository"].update(full_name="attacker/other")),
            ("workflow", lambda data: data[1].update(path=".github/workflows/ci.yml")),
            ("event", lambda data: data[0].update(event="workflow_dispatch")),
            ("conclusion", lambda data: data[0].update(conclusion="failure")),
            ("tag", lambda data: data[0].update(head_branch="v0.2.1")),
            ("artifact name", lambda data: data[2]["artifacts"][0].update(name="unexpected-artifact")),
            ("expired artifact", lambda data: data[2]["artifacts"][0].update(expired=True)),
            ("publisher skipped", lambda data: data[3]["jobs"][0].update(conclusion="skipped")),
            ("smoke failed", lambda data: data[3]["jobs"][1].update(conclusion="failure")),
            ("smoke incomplete", lambda data: data[3]["jobs"][2].update(status="in_progress")),
            ("smoke missing", lambda data: data[3]["jobs"].pop()),
        )
        for label, mutate in mutations:
            with self.subTest(label=label):
                records = copy.deepcopy(_source_records())
                mutate(records)
                with self.assertRaises(ValueError):
                    validate_source(REPOSITORY, RUN_ID, TAG, f"refs/tags/{TAG}", HEAD_SHA, *records)

    def test_rejects_dispatch_from_a_different_ref(self):
        with self.assertRaises(ValueError):
            validate_source(REPOSITORY, RUN_ID, TAG, "refs/heads/main", HEAD_SHA, *_source_records())

    def test_rejects_dispatch_when_version_tag_moved_to_another_commit(self):
        with self.assertRaisesRegex(ValueError, "source run commit SHA"):
            validate_source(REPOSITORY, RUN_ID, TAG, f"refs/tags/{TAG}", "b" * 40, *_source_records())

    def test_accepts_smoke_recovery_from_failed_smokes_and_preserves_aggregate_identity(self):
        records = _source_records()
        records[0]["conclusion"] = "failure"
        records[3]["jobs"].append({"name": "aggregate", "status": "completed", "conclusion": "success"})
        for job in records[3]["jobs"]:
            if job["name"].startswith("TestPyPI install smoke"):
                job["conclusion"] = "failure"
        artifact_name, head_sha = validate_source(
            REPOSITORY, RUN_ID, TAG, None, None, *records, smoke_recovery=True
        )
        self.assertEqual(artifact_name, f"portable-python-release-{TAG}-{HEAD_SHA}")
        self.assertEqual(head_sha, HEAD_SHA)

    def test_smoke_recovery_requires_successful_aggregate_and_publisher(self):
        for name in ("aggregate", "TestPyPI wheel publisher"):
            records = _source_records()
            records[0]["conclusion"] = "failure"
            records[3]["jobs"].append({"name": "aggregate", "status": "completed", "conclusion": "success"})
            if name == "aggregate":
                records[3]["jobs"][-1]["conclusion"] = "failure"
            else:
                records[3]["jobs"][0]["conclusion"] = "failure"
            with self.subTest(job=name), self.assertRaises(ValueError):
                validate_source(REPOSITORY, RUN_ID, TAG, None, None, *records, smoke_recovery=True)



class PublishPypiBundleTests(unittest.TestCase):
    def _bundle(self, root: Path):
        bundle = root / "bundle"
        bundle.mkdir()
        manifest_targets = {}
        payloads = {"LICENSES.json": b"{}\n", "RELEASE_NOTES.md": b"release notes\n"}
        for target in TARGETS:
            suffix = ".zip" if target == "windows-amd64" else ".tar.gz"
            wheel_name = f"portable_geo_spike-{VERSION}-py3-none-{TARGETS[target]}.whl"
            archive_name = f"portable-geo-spike-{VERSION}-{target}{suffix}"
            wheel_bytes = f"wheel:{target}".encode()
            archive_bytes = f"archive:{target}".encode()
            payloads[wheel_name] = wheel_bytes
            payloads[archive_name] = archive_bytes
            manifest_targets[target] = {
                "artifacts": {
                    "wheel": {"filename": wheel_name, "sha256": hashlib.sha256(wheel_bytes).hexdigest()},
                    "archive": {"filename": archive_name, "sha256": hashlib.sha256(archive_bytes).hexdigest()},
                },
            }
        manifest = {"tag": TAG, "version": VERSION, "distribution": "portable-geo-spike", "targets": manifest_targets}
        manifest_bytes = (json.dumps(manifest, sort_keys=True) + "\n").encode()
        payloads["build-manifest.json"] = manifest_bytes
        for name, content in payloads.items():
            (bundle / name).write_bytes(content)
        sums = "".join(f"{hashlib.sha256(content).hexdigest()}  {name}\n" for name, content in sorted(payloads.items()))
        (bundle / "SHA256SUMS").write_text(sums)
        return bundle, manifest

    def test_selects_target_wheel_and_rejects_digest_mismatch(self):
        for target in TARGETS:
            with self.subTest(target=target), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                bundle, manifest = self._bundle(root)
                record = select_target_wheel(manifest, target)
                self.assertEqual(record["filename"], next(bundle.glob(f"*{TARGETS[target]}.whl")).name)
                wheel = bundle / record["filename"]
                verify_target_wheel(wheel, manifest, target)
                wheel.write_bytes(b"wrong registry wheel")
                with self.assertRaisesRegex(ValueError, "digest"):
                    verify_target_wheel(wheel, manifest, target)

    def test_retry_plan_handles_absent_subset_complete_and_wrong_digest(self):
        for state in ("absent", "subset", "complete", "wrong digest"):
            with self.subTest(state=state), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                source, manifest = self._bundle(root)
                expected = expected_wheels(manifest)
                existing = {}
                if state == "subset":
                    existing = dict(list(expected.items())[:1])
                elif state == "complete":
                    existing = expected.copy()
                elif state == "wrong digest":
                    first = next(iter(expected))
                    existing[first] = "0" * 64

                output = root / "missing-wheels"
                if state == "wrong digest":
                    with self.assertRaisesRegex(ValueError, "different SHA-256"):
                        prepare_missing_wheels(manifest, source, output, existing)
                    self.assertFalse(output.exists())
                    continue

                missing = prepare_missing_wheels(manifest, source, output, existing)
                self.assertEqual(set(missing), set(expected) - set(existing))
                self.assertEqual({path.name for path in output.iterdir()}, set(missing))

    def test_accepts_exact_manifest_and_three_wheels(self):
        with tempfile.TemporaryDirectory() as temporary:
            bundle, _ = self._bundle(Path(temporary))
            output = Path(temporary) / "selected-wheels"
            wheels = validate_bundle(bundle, TAG, output)
            self.assertEqual(len(wheels), 3)
            self.assertEqual({path.name for path in output.iterdir()}, {path.name for path in wheels})

    def test_rejects_digest_manifest_version_or_wheel_set_mismatch(self):
        for label in ("digest", "manifest version", "wheel set"):
            with self.subTest(label=label), tempfile.TemporaryDirectory() as temporary:
                bundle, manifest = self._bundle(Path(temporary))
                if label == "digest":
                    wheel = next(bundle.glob("*.whl"))
                    wheel.write_bytes(b"tampered wheel")
                elif label == "manifest version":
                    manifest["version"] = "0.2.1"
                    (bundle / "build-manifest.json").write_text(json.dumps(manifest))
                else:
                    manifest["targets"].pop("windows-amd64")
                    (bundle / "build-manifest.json").write_text(json.dumps(manifest))
                with self.assertRaises(ValueError):
                    validate_bundle(bundle, TAG, Path(temporary) / "selected-wheels")


if __name__ == "__main__":
    unittest.main()

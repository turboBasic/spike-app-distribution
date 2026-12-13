import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scripts.publish_pypi import (
    TARGETS,
    REQUIRED_SOURCE_JOBS,
    REQUIRED_NATIVE_JOBS,
    REQUIRED_SMOKE_JOBS,
    RECOVERY_RUN_ID,
    RECOVERY_TAG,
    validate_smoke_source,
    expected_wheels,
    prepare_missing_wheels,
    select_target_wheel,
    validate_bundle,
    validate_source,
    verify_target_wheel,
)


TAG = "v0.3.0"
VERSION = "0.3.0"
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

    def test_accepts_completed_smoke_only_failure_source(self):
        records = list(_source_records())
        records[0]["conclusion"] = "failure"
        records[3]["jobs"] = [
            {"name": name, "status": "completed", "conclusion": "success"}
            for name in ("validate-version", "aggregate", "TestPyPI wheel publisher")
        ] + [
            {"name": name, "status": "completed", "conclusion": "success"}
            for name in REQUIRED_NATIVE_JOBS
        ] + [
            {"name": f"TestPyPI install smoke ({target})", "status": "completed", "conclusion": "failure" if target == "linux-amd64" else "success"}
            for target in ("darwin-arm64", "linux-amd64", "windows-amd64")
        ]
        records[0]["id"] = RECOVERY_RUN_ID
        result = validate_smoke_source(REPOSITORY, RECOVERY_RUN_ID, RECOVERY_TAG, *records)
        self.assertEqual(result, (f"portable-python-release-{TAG}-{HEAD_SHA}", HEAD_SHA))

    def test_rejects_non_smoke_failure_and_missing_native_job(self):
        for label in ("other failure", "missing native"):
            with self.subTest(label=label):
                records = list(_source_records())
                records[3]["jobs"] = [
                    {"name": name, "status": "completed", "conclusion": "success"}
                    for name in ("validate-version", "aggregate", "TestPyPI wheel publisher")
                ] + [
                    {"name": name, "status": "completed", "conclusion": "success"}
                    for name in (REQUIRED_NATIVE_JOBS[:4] if label == "missing native" else REQUIRED_NATIVE_JOBS)
                ] + [
                    {"name": f"TestPyPI install smoke ({target})", "status": "completed", "conclusion": "failure" if target == "linux-amd64" else "success"}
                    for target in ("darwin-arm64", "linux-amd64", "windows-amd64")
                ]
                if label == "other failure":
                    records[3]["jobs"].append({"name": "aggregate", "status": "completed", "conclusion": "failure"})
                records[0]["conclusion"] = "failure"
                records[0]["id"] = RECOVERY_RUN_ID
                if label == "other failure":
                    records[3]["jobs"].append({"name": "unrelated job", "status": "completed", "conclusion": "failure"})
                with self.assertRaises(ValueError):
                    validate_smoke_source(REPOSITORY, RECOVERY_RUN_ID, RECOVERY_TAG, *records)

    def test_smoke_recovery_rejects_a_different_run_id(self):
        with self.assertRaisesRegex(ValueError, "restricted to run"):
            validate_smoke_source(REPOSITORY, RUN_ID, RECOVERY_TAG, *_source_records())

    def test_smoke_recovery_rejects_a_different_tag(self):
        records = list(_source_records())
        records[0]["id"] = RECOVERY_RUN_ID
        with self.assertRaisesRegex(ValueError, "restricted to run"):
            validate_smoke_source(REPOSITORY, RECOVERY_RUN_ID, "v0.3.1", *records)

    def test_smoke_recovery_rejects_duplicate_native_entry(self):
        records = list(_source_records())
        records[0].update(id=RECOVERY_RUN_ID, conclusion="failure")
        records[3]["jobs"] = [
            {"name": name, "status": "completed", "conclusion": "success"}
            for name in ("validate-version", "aggregate", "TestPyPI wheel publisher")
        ] + [
            {"name": name, "status": "completed", "conclusion": "success"}
            for name in (*REQUIRED_NATIVE_JOBS[:-1], REQUIRED_NATIVE_JOBS[0])
        ] + [
            {"name": f"TestPyPI install smoke ({target})", "status": "completed", "conclusion": "failure" if target == "linux-amd64" else "success"}
            for target in ("darwin-arm64", "linux-amd64", "windows-amd64")
        ]
        with self.assertRaisesRegex(ValueError, "five successful native"):
            validate_smoke_source(REPOSITORY, RECOVERY_RUN_ID, RECOVERY_TAG, *records)

    def test_smoke_recovery_rejects_substituted_native_and_smoke_targets(self):
        for field in ("native", "smoke"):
            records = list(_source_records())
            records[0].update(id=RECOVERY_RUN_ID, conclusion="failure")
            records[3]["jobs"] = [
                {"name": name, "status": "completed", "conclusion": "success"}
                for name in ("validate-version", "aggregate", "TestPyPI wheel publisher")
            ] + [
                {"name": name, "status": "completed", "conclusion": "success"}
                for name in REQUIRED_NATIVE_JOBS
            ] + [
                {"name": name, "status": "completed", "conclusion": "failure" if "linux-amd64" in name else "success"}
                for name in REQUIRED_SMOKE_JOBS
            ]
            if field == "native":
                records[3]["jobs"][3]["name"] = "native-builds / unexpected"
            else:
                records[3]["jobs"][-1]["name"] = REQUIRED_SMOKE_JOBS[0]
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_smoke_source(REPOSITORY, RECOVERY_RUN_ID, RECOVERY_TAG, *records)

    def test_smoke_recovery_rejects_incomplete_smoke_results(self):
        for status, conclusion in (("completed", "cancelled"), ("in_progress", None)):
            records = list(_source_records())
            records[0].update(id=RECOVERY_RUN_ID, conclusion="failure")
            records[3]["jobs"] = [
                {"name": name, "status": "completed", "conclusion": "success"}
                for name in ("validate-version", "aggregate", "TestPyPI wheel publisher")
            ] + [
                {"name": name, "status": "completed", "conclusion": "success"}
                for name in REQUIRED_NATIVE_JOBS
            ] + [
                {
                    "name": name,
                    "status": status if "linux-amd64" in name else "completed",
                    "conclusion": conclusion if "linux-amd64" in name else "failure" if "windows-amd64" in name else "success",
                }
                for name in REQUIRED_SMOKE_JOBS
            ]
            with self.subTest(status=status, conclusion=conclusion), self.assertRaisesRegex(ValueError, "three completed"):
                validate_smoke_source(REPOSITORY, RECOVERY_RUN_ID, RECOVERY_TAG, *records)

    def test_smoke_recovery_rejects_non_smoke_timed_out_job(self):
        records = list(_source_records())
        records[0].update(id=RECOVERY_RUN_ID, conclusion="failure")
        records[3]["jobs"] = [
            {"name": name, "status": "completed", "conclusion": "success"}
            for name in ("validate-version", "aggregate", "TestPyPI wheel publisher")
        ] + [
            {"name": name, "status": "completed", "conclusion": "success"}
            for name in REQUIRED_NATIVE_JOBS
        ] + [
            {"name": name, "status": "completed", "conclusion": "failure" if "linux-amd64" in name else "success"}
            for name in REQUIRED_SMOKE_JOBS
        ] + [{"name": "unrelated job", "status": "completed", "conclusion": "timed_out"}]
        with self.assertRaisesRegex(ValueError, "non-smoke source jobs"):
            validate_smoke_source(REPOSITORY, RECOVERY_RUN_ID, RECOVERY_TAG, *records)

    def test_smoke_recovery_requires_run_conclusion_to_match_smoke_failures(self):
        records = list(_source_records())
        records[0].update(id=RECOVERY_RUN_ID, conclusion="success")
        records[3]["jobs"] = [
            {"name": name, "status": "completed", "conclusion": "success"}
            for name in ("validate-version", "aggregate", "TestPyPI wheel publisher")
        ] + [
            {"name": name, "status": "completed", "conclusion": "success"}
            for name in REQUIRED_NATIVE_JOBS
        ] + [
            {"name": name, "status": "completed", "conclusion": "failure" if "linux-amd64" in name else "success"}
            for name in REQUIRED_SMOKE_JOBS
        ]
        with self.assertRaisesRegex(ValueError, "run conclusion must match"):
            validate_smoke_source(REPOSITORY, RECOVERY_RUN_ID, RECOVERY_TAG, *records)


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

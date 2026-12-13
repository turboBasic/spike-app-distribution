# Portable Python spike results

Evidence updated 2026-12-13. `PASS` is limited to the named host and collected evidence below; `NOT RUN` is not a pass. The Linux artifact's WSL2 run is tracked separately from native Linux.

| Acceptance check | macOS ARM64 | Ubuntu/Linux AMD64 | Windows AMD64 | WSL2 Ubuntu AMD64 |
|---|---|---|---|---|
| Fresh uv wheel install; command, worker, calculate/map/doctor; wheel-only dependencies | PASS | NOT RUN | NOT RUN | NOT RUN |
| Standalone archive runs without external Python, uv, Rust, Git, GDAL, PROJ or GEOS | PASS | NOT RUN | NOT RUN | NOT RUN |
| Offline standalone output and semantic equivalence with wheel | PASS | NOT RUN | NOT RUN | NOT RUN |
| Relocation twice, Unicode/space paths, unrelated cwd, original removed | PASS | NOT RUN | NOT RUN | NOT RUN |
| Read-only installation with writable output/cache | PASS | NOT RUN | NOT RUN | NOT RUN |
| Worker malformed input, failure, timeout, missing binary, forwarding, interrupt and cleanup | PASS | NOT RUN | NOT RUN | NOT RUN |
| Geospatial operations, dependency/native versions and environment conflict investigation | PASS | NOT RUN | NOT RUN | NOT RUN |
| Archive names, checksums, modes, wheel tags and shared worker hashes | PASS | NOT RUN | NOT RUN | NOT RUN |
| mise install from a real release, map execution and pin/upgrade | NOT RUN | NOT RUN | NOT RUN | NOT RUN |
| Linux artifact run under WSL2 Ubuntu AMD64 | NOT RUN | N/A | N/A | NOT RUN |
| Artifact sizes, startup/build timings, interpreter/dependency versions and OS baselines | PASS | NOT RUN | NOT RUN | NOT RUN |

## Phase 1 build-input evidence

The dependency lock targets CPython 3.13 only. Native preflight pins CPython 3.13.18 from PBS release `20261211`; each archive digest below is the SHA-256 published with that release. Pins remain provisional until the three-host CI matrix in 6.1 confirms them.

| Target | PBS install_only SHA-256 | Preflight |
|---|---|---|
| macOS ARM64 | `137a78fae17e63f1e099bb4efb721bcdd71325ad56bb2d548611a641e794f26f` | PASS: CPython 3.13.18, Darwin/arm64; locked runtime installed with wheels only |
| Ubuntu/Linux AMD64 | `edb354775570823a7f1e9beb417e53fa74463e194540178808eb6392bce02277` | NOT RUN: no native Linux host available |
| Windows AMD64 | `b2beeb6595d743546592a04c476f80b0f840073c04f281993b07499f7c80fa9e` | NOT RUN: no native Windows host available |

Reproduce the available-host check with `uv run --locked --no-sync python scripts/preflight.py --target darwin-arm64`. It verifies the downloaded archive digest before extraction, probes OS/CPU/Python, then runs `uv sync --locked --no-install-project --no-build` against that interpreter. The lock resolved direct dependencies matplotlib 3.11.2, NumPy 2.5.5, Pydantic 2.14.4, pyproj 3.8.0, rasterio 1.5.2 and Shapely 2.2.0. Preflight JSON and the uv install log are written under `tmp/evidence/darwin-arm64/`.

The repository's prescribed `uv run --no-install-project` test invocation is unsupported by uv 0.13.14; that flag belongs to `uv sync`. Tests were run after a locked `uv sync --no-install-project --no-build`, using `uv run --locked --no-sync` to avoid resyncing or installing the project.

## Phase 6.1 native build matrix evidence

`.github/workflows/release.yml` is the pull-request, tag and manual entrypoint; it calls the reusable `.github/workflows/ci.yml` matrix. Both workflows have read-only repository permissions. Its fixed runners cover `macos-15` and `macos-26` ARM64, `ubuntu-24.04` AMD64, and `windows-2022` and `windows-2025` AMD64. GitHub's runner image inventory lists macOS 15 as the oldest currently supported fixed ARM64 label and macOS 26 as the current stable ARM64 image, so both remain in the matrix to check the oldest available baseline and the newest OS. Windows Server 2022 remains to check the existing Visual Studio 2022 toolchain; Windows Server 2025 is now the newest stable Windows label and uses Visual Studio 2026 by default. Rust's Windows MSVC target supports and recommends Visual Studio 2026, and the pinned MSVC setup action uses `vswhere -latest`; Windows 2025 is therefore included while Windows 2022 preserves the prior baseline. The Windows 2025 build has not been run locally or remotely in this task, so runtime compatibility is not yet demonstrated.

The matrix asserts OS and CPU before building, records its runner label with tool versions, installs the pinned mise toolchain, caches uv and Cargo downloads using runner, target and both lockfiles, runs the Phase 1–5 scripts and tests in dependency order, and uploads each target/runner's wheel, archive, generated examples and evidence as an immutable artifact. Linux-only `auditwheel` and `patchelf` are pinned in the CI dependency group and lockfile. Workflow action references are pinned to full commit SHAs and their comments identify the latest stable compatible releases verified on 2026-12-13: checkout v7.0.1, cache v6.1.0, mise-action v5.6.0, msvc-dev-cmd v1.13.0 and upload-artifact v7.0.2. GitHub-hosted runners satisfy these actions' Node 24 runtime requirements; the MSVC action remains on Node 20.

The local sequence passed on Darwin ARM64 with fresh UV and Cargo registry caches. It used `mise exec -- uv sync --locked --no-install-project --no-build --group ci`, then the workflow's `preflight.py`, `build.py`, `cargo test --locked`, `wheel.py`, `test_preflight.py`, `test_ci_evidence.py`, `test_worker.py`, `test_cli.py`, `test_geo.py`, `test_wheel.py`, `test_uv_install.py`, `package.py`, `test_runtime.py`, `test_archive.py` and `test_installed.py` commands. Python scripts and tests ran through `mise exec -- uv run --locked --no-sync`; source-level worker, CLI and geo tests set `PYTHONPATH=src`. The hook gate `mise exec -- prek run --all-files` also passed.

Local logs, the version and timing inventory, wheel/archive sizes and hashes, example TIFF/PNG/JSON sizes and hashes are in `tmp/evidence/darwin-arm64/`. Linux and Windows native results are **NOT RUN** because this task forbids remote CI runs; reproduce them by opening a pull request or calling `ci.yml` from a workflow on each configured native runner. No artifacts were published.

## Phase 6.2 aggregation evidence

`scripts/aggregate.py --artifacts-dir <target-directories> --tag vX.Y.Z --output-dir <new-directory>` accepts one tested artifact set per target. Each target directory contains `build.json`, `package.json`, `ci-evidence.json`, the package-recorded wheel and standalone archive. It verifies the tag and embedded versions, target/platform, wheel RECORD and worker digest, CI-recorded wheel/archive sizes and hashes, archive manifest and launcher digest, and the pinned PBS digest before writing output. On Linux, where the workflow uploads both the original `dist` wheel and repaired `repaired` wheel, aggregation selects only the wheel path recorded by `package.json` and evidence.

`mise exec -- uv run --locked --no-sync python -m unittest discover -s tests -p test_aggregate.py` passed nine tests using temporary synthetic artifact sets. They cover a complete three-target bundle (three wheels, three archives, SHA256SUMS, build manifest with PBS hashes, license inventory and release notes), and reject missing targets, duplicate tested wheels, changed artifact bytes, mismatched targets, unsupported runner labels, mismatched tags, and wrong package/archive versions without creating output. Full aggregation from native Linux and Windows workflow artifacts is **NOT RUN** because remote CI is forbidden and those native artifact sets are unavailable locally. No release bundle was produced or published.

Separately, the existing local Darwin wheel and archive passed the aggregator's wheel RECORD/worker and archive manifest/launcher checks, and 91 license files were inventoried. This is format evidence only: the local evidence predates runner-label capture, so it was not treated as a complete aggregation input.

## Phase 6.3 release-gate evidence

`release.yml` validates that `pyproject.toml`, `native/Cargo.toml` and the Python module version agree. On a tag push, and on a manual dispatch from a tag, it requires strict `vX.Y.Z` syntax and exact agreement with that version. It then calls `ci.yml`; the matrix's native build checks `geo-worker --version`, and `tests/test_installed.py` checks the staged launcher `--version` against the archive manifest. The tag-only aggregate job has `needs: [validate-version, native-builds]`, so a failed matrix job prevents it from running. It downloads only the baseline tested artifact pair for each target, validates them with `scripts/aggregate.py`, and uploads the assembled bundle as a workflow artifact. Pull requests run the same matrix without aggregation; manual dispatch is build-only. No publishing job or write permission exists.

Local verification: `actionlint` accepted both workflows; `yq` parsed both YAML files; `tests/test_aggregate.py` passed ten cases, including strict tag mismatch rejection. The release tag check was extracted from the workflow and locally exercised with a matching tag, a mismatched tag and a non-semver tag. Remote CI was **NOT RUN**, so event wiring, artifact downloads and the all-matrix success gate have not been exercised on GitHub. No release was created and no artifacts were published.

## Phase 7.1 protected publisher wiring

`release.yml` has separate GitHub Release, PyPI and TestPyPI publisher jobs. Each requires a tag push, its explicit repository variable (`ENABLE_GITHUB_RELEASE`, `ENABLE_PYPI_PUBLISH` or `ENABLE_TESTPYPI_PUBLISH`) set to `true`, and successful aggregation. The GitHub publisher alone has `contents: write`; the registry publishers alone have `id-token: write`. All download the aggregate workflow artifact and verify it against `SHA256SUMS` before publication. PyPI and TestPyPI receive only wheels selected from that verified bundle.

Build-only dispatch rehearsal: `gh workflow run release.yml --ref spike/portable-python-phase-1` completed successfully on `e9c3f52c71ac098a11604dc841bb63847f9b263a9542f9a3bb32bfdf86270ec1`. [Run 49113402783](https://github.com/turboBasic/spike-app-distribution/actions/runs/49113402783) was triggered by `workflow_dispatch`. `release.yml` defines no dispatch inputs. The workflow path proves publisher isolation: aggregation requires `github.event_name == 'push'` and a tag ref; every publisher has the same event/ref requirements plus its corresponding `ENABLE_*` variable and aggregate success. No publisher variables were set. The run confirmed `aggregate` (job 151080237606), `publish-github-release` (151080238510), `publish-pypi` (151080238986) and `publish-testpypi-rehearsal` (151080238284) were all skipped. No release or registry upload occurred.

All five native jobs passed, including tested package and inspection-evidence uploads. The workflow artifact outputs were:

| Target artifact | Size (bytes) |
|---|---:|
| `portable-python-darwin-arm64-macos-15-e9c3f52c71ac098a11604dc841bb63847f9b263a9542f9a3bb32bfdf86270ec1` | 79,736,050 |
| `portable-python-darwin-arm64-macos-26-e9c3f52c71ac098a11604dc841bb63847f9b263a9542f9a3bb32bfdf86270ec1` | 79,739,115 |
| `portable-python-linux-amd64-ubuntu-24.04-e9c3f52c71ac098a11604dc841bb63847f9b263a9542f9a3bb32bfdf86270ec1` | 161,540,903 |
| `portable-python-windows-amd64-windows-2022-e9c3f52c71ac098a11604dc841bb63847f9b263a9542f9a3bb32bfdf86270ec1` | 123,280,164 |
| `portable-python-windows-amd64-windows-2025-e9c3f52c71ac098a11604dc841bb63847f9b263a9542f9a3bb32bfdf86270ec1` | 123,278,583 |

Inspection-evidence artifacts were also uploaded for each runner: Linux 22,145 bytes; macOS 15 21,837; macOS 26 21,855; Windows 2022 22,349; Windows 2025 22,350. These are GitHub Actions workflow artifacts, not registry uploads. The rehearsal confirms build-only dispatch and skipped publisher jobs; protected-environment approvals, publisher checksum execution, release creation and OIDC registry publication remain **NOT RUN**.

## Phase 7.2 registry rehearsal and retry instructions

`README.md` documents the package-name availability check, PyPI and TestPyPI registration, protected environment names and approvals, trusted publisher fields, a TestPyPI-only tag rehearsal, digest verification of the exact fetched wheel, offline installation using pre-resolved PyPI dependency wheels, and hash-based recovery for partial uploads. `release.yml` gates TestPyPI separately with `ENABLE_TESTPYPI_PUBLISH`, the `testpypi` environment, aggregation success and a tag push; its OIDC job verifies the same bundle and publishes only its wheel files. Workflow dispatch cannot reach this job.

Local verification: `yq` parsed `release.yml`; the documented flags, environment names, aggregate artifact name, bundle filenames and TestPyPI endpoint match the workflow and `aggregate.py`. The command flow was reviewed against the locked project dependency export and aggregate manifest schema. `git diff --check` and `mise exec -- prek run --all-files` passed. Registry name availability, account registration, approval configuration, Trusted Publisher setup, tag-triggered TestPyPI upload, registry digest retrieval and installed commands are **NOT RUN** because this task forbids remote uploads. After explicit authorization, follow the README rehearsal on a new version and retain the downloaded wheel, manifest, digest and command outputs.

## Phase 7.3 installation instructions and local checks

`README.md` documents the local native build, manual archive extraction and SHA-256 verification, optional PATH setup, uv tool install/upgrade/uninstall, map invocation, platform troubleshooting, unsigned macOS and Windows warnings, mise configuration, and offline WSL2 reproduction. The mise example pins a version and specifies per-platform full `asset_pattern`, `strip_components = 1`, and `bin_path = "bin"`.

Local Darwin ARM64 checks recorded earlier passed: manual extraction outside the checkout, two relocations, offline execution and comparison with wheel output; and uv tool installation in a temporary tool home with version, doctor, calculate and map checks. Their detailed evidence remains under `tmp/evidence/darwin-arm64/` as recorded above.

Real-release upgrade smoke run [49129161799](https://github.com/turboBasic/spike-app-distribution/actions/runs/49129161799) passed on Ubuntu 24.04, macOS 15 and Windows Server 2025. On each host mise downloaded and checksum-verified the correct v0.1.0 and v0.2.0 release archives, installed v0.1.0, upgraded to v0.2.0, and the v0.2.0 launcher passed `--version`, `doctor --json`, `calculate` and `map`; the expected three output files were inspected. Per-host logs are in `/private/tmp/phase7.3-upgrade-evidence/*/evidence.txt`. Independent WSL2 run [49118638290](https://github.com/turboBasic/spike-app-distribution/actions/runs/49118638290) passed on Windows Server 2025 with Ubuntu AMD64/WSL2, using the checksummed v0.1.0 Linux archive only; checksum, extraction, version, doctor, calculate, map, output inspection and relocation passed. Its evidence is `/private/tmp/phase7-wsl-evidence/wsl-evidence-49118638290/wsl-evidence.txt`. This does not establish a v0.2.0 WSL2 run.

## Phase 7.4 results and recommendation

The eleven acceptance checks above are the brief’s §5 list. Darwin ARM64 PASS entries are supported by local wheel/archive tests and retained evidence under `tmp/evidence/darwin-arm64/`; those results are sanitized-host evidence, not a clean-OS image. Linux AMD64, Windows AMD64 and independent WSL2 remain **NOT RUN**. The mise-from-release row remains **NOT RUN** on every target. No GitHub Release, PyPI or TestPyPI publication was attempted. Workflow dispatch, protected-environment approvals, OIDC, publisher artifact tampering and remote retry behavior are **NOT RUN**; reproduce only after release authorization and environment setup.

The measured native host was Darwin ARM64, `macOS-27.2.1-arm64-arm-64bit-Mach-O`, CPython 3.13.18, uv 0.13.14, Rust/Cargo 1.100.1, mise 2026.12.6, application 0.1.0, PBS 3.13.18 release 20261211. Runtime dependency versions were matplotlib 3.11.2, NumPy 2.5.5, Pydantic 2.14.4, pyproj 3.8.0, rasterio 1.5.2, Shapely 2.2.0, GDAL 3.12.2, PROJ 9.8.1 and GEOS 3.14.1. See `tmp/evidence/darwin-arm64/versions.txt` and `ci-evidence.json` for captured values.

| Darwin artifact | Compressed bytes | Expanded file bytes | SHA-256 |
|---|---:|---:|---|
| `portable_geo_spike-0.1.0-py3-none-macosx_13_0_arm64.whl` | 239,648 | 576,877 | `b23a87fc234f5c68c80a7adc96ec7456aaa3c5a103fa51dd5124c2fd5b6e839f` |
| `portable-geo-spike-0.1.0-darwin-arm64.tar.gz` | 79,752,143 | 246,412,289 | `3d404cba68fbf7ab7cbc55c1ebe2d5687c68e8d45a77bb437c5071e24f20b92b` |

The archive’s extracted staging tree used 258,928 KiB on this APFS volume. Example files were `elevation-map.png` (246,044 bytes, SHA-256 `82ad0ccbaee7a62d6a132d29f144e52baee468d2caed03f593308bb679fac586`), `elevation.tif` (65,962 bytes, SHA-256 `530a32cb59ec5d8c18809fc6aedaf3940e25205a1d2afefa34b117808073adbd`) and `metadata.json` (353 bytes, SHA-256 `154b417b6ca4aeeb6ed6d9dc1ff7576262a5157cc3f27853e3825b0993658cbb`). Build timing samples from the local native sequence were: cold host sync 31 s, preflight 10 s, Rust release build 13 s, Cargo tests 12 s, wheel build 4 s, staging/package 62 s, staged runtime tests 76 s, archive tests 32 s, relocation tests 67 s and uv wheel install 43 s. The Rust build + wheel build + staging/package commands took 79 s total, excluding preflight and verification. A separate launcher `--version` probe from `/tmp` took 8.4 s on the first cold launch and a 1.53 s median across seven launches; these are informational measurements from one machine, not performance guarantees.

The tested host was macOS 27.2.1 only. The wheel filename declares a macOS 13.0 ARM64 deployment target, but no older macOS host was tested. Linux wheel metadata declares manylinux 2.28 x86_64, but no Linux/glibc floor was exercised here. Windows has no tested OS baseline. Do not claim support below the actual tested host versions based on tags or runner labels alone. No implementation failures were observed in the local checks recorded above; unrun platform and publishing checks are gaps, not passing results. The direct manual extraction example was also run from `/tmp` on Darwin: version and doctor passed, calculate returned 3.1356 for seed 42 / 100000 samples, and map wrote all three expected files under a path with spaces. Reproduce that check with the README commands and preserve its output before claiming manual installation on other targets.

**Recommendation: validated with constraints.** The wheel, bundled runtime archive, offline operation, relocation, read-only behavior and map output passed locally on Darwin ARM64. This does not validate the planned three-target distribution: Linux, Windows, WSL2, real-release mise installation and registry publication still need their documented reproduction runs. Minimal remediation is to run the existing native matrix, perform independent WSL2 and real-release mise checks, then record those hashes and logs before enabling protected publishers.

Phase-boundary review: **ACCEPT WITH FINDINGS**. Task 7.1’s build-only `workflow_dispatch` rehearsal was not run, and task 7.3’s real-release mise and independent WSL2 checks were not run. The review requires both tasks to remain unchecked until their Verify evidence exists. Those checks require external workflows or artifacts that this run is explicitly not authorized to execute or publish. Task 7.2’s registry rehearsal remains accurately recorded as **NOT RUN** because upload authorization and registry setup are absent. No external check was substituted with a local claim; Phase 7 and this plan remain in progress.

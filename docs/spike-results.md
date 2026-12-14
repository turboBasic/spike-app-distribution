# Portable Python spike results

Evidence updated 2026-12-14. `PASS` is limited to the named host and collected evidence below; `PARTIAL` means only the explicitly named subchecks passed; `NOT RUN` is not a pass. The Linux artifact's WSL2 run is tracked separately from native Linux. Registry status in the original 2026-12-13 checkpoint below has since been superseded by the v0.3.3 TestPyPI and PyPI records.

| Acceptance check | macOS ARM64 | Ubuntu/Linux AMD64 | Windows AMD64 | WSL2 Ubuntu AMD64 |
|---|---|---|---|---|
| Fresh uv wheel install; command, worker, calculate/map/doctor; wheel-only dependencies | PASS | PASS | PASS | NOT RUN |
| Standalone archive runs without external Python, uv, Rust, Git, GDAL, PROJ or GEOS | PASS | PASS | PASS | PASS (v0.1.0 and v0.2.0) |
| Offline standalone output and semantic equivalence with wheel | PASS | PASS | PASS | Partial: v0.2.0 offline outputs passed; wheel semantic comparison NOT RUN |
| Relocation twice, Unicode/space paths, unrelated cwd, original removed | PASS | PASS | PASS | Partial: v0.2.0 passed two relocations through paths with spaces; Unicode path and unrelated cwd NOT RUN |
| Read-only installation with writable output/cache | PASS | PASS | PASS | NOT RUN |
| Worker malformed input, failure, timeout, missing binary, forwarding, interrupt and cleanup | PASS | PASS | PASS | NOT RUN |
| Geospatial operations, dependency/native versions and environment conflict investigation | PASS | PASS | PASS | Partial: v0.2.0 doctor/map and dependency/native version checks passed; environment-conflict investigation NOT RUN |
| Archive names, checksums, modes, wheel tags and shared worker hashes | PASS | PASS | PASS | Partial: v0.2.0 archive checksum passed; wheel tags, modes and shared-worker hashes NOT RUN |
| mise install from a real release, map execution and pin/upgrade | PASS (0.1.0→0.2.0) | PASS (0.1.0→0.2.0) | PASS (0.1.0→0.2.0) | NOT RUN |
| Linux artifact run under WSL2 Ubuntu AMD64 | N/A | N/A | N/A | PASS (v0.1.0 and v0.2.0) |
| Artifact sizes, startup/build timings, interpreter/dependency versions and OS baselines | PARTIAL: compressed sizes, build timings, versions and baselines recorded; expanded size and v0.2.0 cold-start NOT MEASURED | PARTIAL: compressed sizes, build timings, versions and baselines recorded; expanded size and v0.2.0 cold-start NOT MEASURED | PARTIAL: compressed sizes, build timings, versions and baselines recorded; expanded size and v0.2.0 cold-start NOT MEASURED | Partial: v0.2.0 compressed size, output sizes, runtime/dependency versions and host baseline recorded; expanded archive size and startup timing NOT RUN |

## Phase 1 build-input evidence

The dependency lock targets CPython 3.13 only. Native preflight pins CPython 3.13.18 from PBS release `20261211`; each archive digest below is the SHA-256 published with that release. These pins were subsequently exercised by the five-runner native matrix in tag run 49128430459; the observed baselines are summarized in Phase 7.4.

| Target | PBS install_only SHA-256 | Preflight |
|---|---|---|
| macOS ARM64 | `137a78fae17e63f1e099bb4efb721bcdd71325ad56bb2d548611a641e794f26f` | PASS: CPython 3.13.18, Darwin/arm64; locked runtime installed with wheels only |
| Ubuntu/Linux AMD64 | `edb354775570823a7f1e9beb417e53fa74463e194540178808eb6392bce02277` | PASS in later Ubuntu 24.04 matrix run 49128430459 |
| Windows AMD64 | `b2beeb6595d743546592a04c476f80b0f840073c04f281993b07499f7c80fa9e` | PASS in later Windows 2022 and 2025 matrix runs; see run 49128430459 |

Reproduce the available-host check with `uv run --locked --no-sync python scripts/preflight.py --target darwin-arm64`. It verifies the downloaded archive digest before extraction, probes OS/CPU/Python, then runs `uv sync --locked --no-install-project --no-build` against that interpreter. The lock resolved direct dependencies matplotlib 3.11.2, NumPy 2.5.5, Pydantic 2.14.4, pyproj 3.8.0, rasterio 1.5.2 and Shapely 2.2.0. Preflight JSON and the uv install log are written under `tmp/evidence/darwin-arm64/`.

The repository's prescribed `uv run --no-install-project` test invocation is unsupported by uv 0.13.14; that flag belongs to `uv sync`. Tests were run after a locked `uv sync --no-install-project --no-build`, using `uv run --locked --no-sync` to avoid resyncing or installing the project.

## Phase 6.1 native build matrix evidence

`.github/workflows/release.yml` is the pull-request, tag and manual entrypoint; it calls the reusable `.github/workflows/ci.yml` matrix. Both workflows have read-only repository permissions. Its fixed runners cover `macos-15` and `macos-26` ARM64, `ubuntu-24.04` AMD64, and `windows-2022` and `windows-2025` AMD64. GitHub's runner image inventory lists macOS 15 as the oldest currently supported fixed ARM64 label and macOS 26 as the current stable ARM64 image, so both remain in the matrix to check the oldest available baseline and the newest OS. Windows Server 2022 remains to check the existing Visual Studio 2022 toolchain; Windows Server 2025 is now the newest stable Windows label and uses Visual Studio 2026 by default. Rust's Windows MSVC target supports and recommends Visual Studio 2026, and the pinned MSVC setup action uses `vswhere -latest`; Windows 2025 is therefore included while Windows 2022 preserves the prior baseline. At the 6.1 checkpoint Windows 2025 had not yet been exercised; the later tag run 49128430459 passed its native build and runtime gates on that runner.

The matrix asserts OS and CPU before building, records its runner label with tool versions, installs the pinned mise toolchain, caches uv and Cargo downloads using runner, target and both lockfiles, runs the Phase 1–5 scripts and tests in dependency order, and uploads each target/runner's wheel, archive, generated examples and evidence as an immutable artifact. Linux-only `auditwheel` and `patchelf` are pinned in the CI dependency group and lockfile. Workflow action references are pinned to full commit SHAs and their comments identify the latest stable compatible releases verified on 2026-12-13: checkout v7.0.1, cache v6.1.0, mise-action v5.6.0, msvc-dev-cmd v1.13.0 and upload-artifact v7.0.2. GitHub-hosted runners satisfy these actions' Node 24 runtime requirements; the MSVC action remains on Node 20.

The local sequence passed on Darwin ARM64 with fresh UV and Cargo registry caches. It used `mise exec -- uv sync --locked --no-install-project --no-build --group ci`, then the workflow's `preflight.py`, `build.py`, `cargo test --locked`, `wheel.py`, `test_preflight.py`, `test_ci_evidence.py`, `test_worker.py`, `test_cli.py`, `test_geo.py`, `test_wheel.py`, `test_uv_install.py`, `package.py`, `test_runtime.py`, `test_archive.py` and `test_installed.py` commands. Python scripts and tests ran through `mise exec -- uv run --locked --no-sync`; source-level worker, CLI and geo tests set `PYTHONPATH=src`. The hook gate `mise exec -- prek run --all-files` also passed.

Local logs, the version and timing inventory, wheel/archive sizes and hashes, example TIFF/PNG/JSON sizes and hashes are in `tmp/evidence/darwin-arm64/`. At the 6.1 checkpoint, Linux and Windows native results were **NOT RUN** because remote CI had not yet been authorized. Later evidence supersedes that status: tag run 49128430459 passed all five configured native runner jobs and uploaded the tested artifact pairs; see Phase 7.4 below.

## Phase 6.2 aggregation evidence

`scripts/aggregate.py --artifacts-dir <target-directories> --tag vX.Y.Z --output-dir <new-directory>` accepts one tested artifact set per target. Each target directory contains `build.json`, `package.json`, `ci-evidence.json`, the package-recorded wheel and standalone archive. It verifies the tag and embedded versions, target/platform, wheel RECORD and worker digest, CI-recorded wheel/archive sizes and hashes, archive manifest and launcher digest, and the pinned PBS digest before writing output. On Linux, where the workflow uploads both the original `dist` wheel and repaired `repaired` wheel, aggregation selects only the wheel path recorded by `package.json` and evidence.

`mise exec -- uv run --locked --no-sync python -m unittest discover -s tests -p test_aggregate.py` passed nine tests using temporary synthetic artifact sets. They cover a complete three-target bundle (three wheels, three archives, SHA256SUMS, build manifest with PBS hashes, license inventory and release notes), and reject missing targets, duplicate tested wheels, changed artifact bytes, mismatched targets, unsupported runner labels, mismatched tags, and wrong package/archive versions without creating output. At the 6.2 checkpoint, full aggregation from native Linux and Windows workflow artifacts was **NOT RUN** because those artifact sets were not available. Later tag run 49128430459 successfully aggregated the three tested target artifact sets; see Phase 7.4 below.

Separately, the existing local Darwin wheel and archive passed the aggregator's wheel RECORD/worker and archive manifest/launcher checks, and 91 license files were inventoried. This is format evidence only: the local evidence predates runner-label capture, so it was not treated as a complete aggregation input.

## Phase 6.3 release-gate evidence

`release.yml` validates that `pyproject.toml`, `native/Cargo.toml` and the Python module version agree. On a tag push, and on a manual dispatch from a tag, it requires strict `vX.Y.Z` syntax and exact agreement with that version. It then calls `ci.yml`; the matrix's native build checks `geo-worker --version`, and `tests/test_installed.py` checks the staged launcher `--version` against the archive manifest. The tag-only aggregate job has `needs: [validate-version, native-builds]`, so a failed matrix job prevents it from running. It downloads only the baseline tested artifact pair for each target, validates them with `scripts/aggregate.py`, and uploads the assembled bundle as a workflow artifact. Pull requests run the same matrix without aggregation; manual dispatch is build-only. At the 6.3 checkpoint this workflow had no publishing jobs or write permissions; Phase 7.1 later added gated publishers with narrowly scoped permissions, and tag run 49128430459 exercised the GitHub Release publisher. Registry publishers remain unrun.

Local verification: `actionlint` accepted both workflows; `yq` parsed both YAML files; `tests/test_aggregate.py` passed ten cases, including strict tag mismatch rejection. The release tag check was extracted from the workflow and locally exercised with a matching tag, a mismatched tag and a non-semver tag. At the 6.3 checkpoint, remote CI had not exercised event wiring, artifact downloads or the all-matrix gate. Later tag run 49128430459 passed version validation, all five native jobs, aggregation and GitHub Release publication; see Phase 7.4 below.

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

Historical checkpoint (2026-12-13): local verification parsed `release.yml` and matched the README flags, environments, aggregate artifact, bundle filenames and TestPyPI endpoint to the workflow and `aggregate.py`; the command flow was checked against the locked dependency export and manifest schema. At that checkpoint, registry name/account setup, approvals, Trusted Publisher setup, upload, registry digest retrieval and installed commands were **NOT RUN**. The later v0.3.3 TestPyPI rehearsal and production PyPI promotion, including upload, matching registry/manifest hashes and all three target install/CLI smoke jobs, are recorded below.

## Phase 7.3 installation instructions and local checks

`README.md` documents the local native build, manual archive extraction and SHA-256 verification, optional PATH setup, uv tool install/upgrade/uninstall, map invocation, platform troubleshooting, unsigned macOS and Windows warnings, mise configuration, and offline WSL2 reproduction. The mise example pins a version and specifies per-platform full `asset_pattern`, `strip_components = 1`, and `bin_path = "bin"`.

Local Darwin ARM64 checks recorded earlier passed: manual extraction outside the checkout, two relocations, offline execution and comparison with wheel output; and uv tool installation in a temporary tool home with version, doctor, calculate and map checks. Their detailed evidence remains under `tmp/evidence/darwin-arm64/` as recorded above.

Real-release upgrade smoke run [49129161799](https://github.com/turboBasic/spike-app-distribution/actions/runs/49129161799) passed on Ubuntu 24.04, macOS 15 and Windows Server 2025. On each host mise downloaded and checksum-verified the correct v0.1.0 and v0.2.0 release archives, installed v0.1.0, upgraded to v0.2.0, and the v0.2.0 launcher passed `--version`, `doctor --json`, `calculate` and `map`; the expected three output files were inspected. Per-host logs are in `/private/tmp/phase7.3-upgrade-evidence/*/evidence.txt`. Independent WSL2 run [49118638290](https://github.com/turboBasic/spike-app-distribution/actions/runs/49118638290) passed on Windows Server 2025 with Ubuntu AMD64/WSL2 using the v0.1.0 Linux archive; checksum, extraction, version, doctor, calculate, map, output inspection and one relocation passed. The v0.2.0 WSL run and retained evidence details follow.

## WSL2 v0.2.0 Linux archive smoke

Independent WSL2 run [49246711109](https://github.com/turboBasic/spike-app-distribution/actions/runs/49246711109) passed on branch `codex/github-pypi-integration` at HEAD `8602693e0f6fbdd8c211ffe10c1f3939abffd8476646c9dd65e3ab35badde787`. It consumed the exact v0.2.0 source release run [49128430459](https://github.com/turboBasic/spike-app-distribution/actions/runs/49128430459), tag `v0.2.0`, source SHA `a5fac237d37788a8d4a9aeca2333e3c07b8f6180722bdc42a3968370b1900748`. The host was Windows Server 2025 build 26100, runner image `win25-vs2026` version `20261207.335.1`, WSL 3.0.5.0, Ubuntu Noble x86_64 on kernel `6.18.58.1-microsoft-standard-WSL2`, glibc 2.39. The pinned rootfs SHA-256 was `8251e27ffff381a4af5f41dcb94d867de3e0d9774a9241908ab34555d99315ea`.

The Linux archive `portable-geo-spike-0.2.0-linux-amd64.tar.gz` SHA-256 was `678d9c6581b3e568ed2603dab30772afe201a17b8c7a0a3a383e24dc9a278e83`. Offline checksum verification, extraction, `--version` (0.2.0), `doctor --json` (geospatial and worker `ok: true`), `calculate --seed 42 --samples 100000`, and `map --seed 42` passed. The map produced nonempty `elevation.tif` (65,962 bytes), `elevation-map.png` (256,334 bytes), and `metadata.json` (353 bytes). After two sequential relocations through paths containing spaces, with prior locations removed, `doctor` passed again. Python was 3.13.18; runtime/native dependency versions were GDAL 3.12.2, GEOS 3.14.1, matplotlib 3.11.2, NumPy 2.5.5, PROJ 9.8.1, Pydantic 2.14.4, pyproj 3.8.0, rasterio 1.5.2 and Shapely 2.2.0.

Retained artifact [`wsl-evidence-49246711109`](https://github.com/turboBasic/spike-app-distribution/actions/runs/49246711109) (ID `16731194838`, digest `sha256:3534c6c8992e56a99a5a62468072a74fd3662b1e5fec68f5695240a532da4c6a`) expires 2027-03-14. This evidence does not cover a fresh wheel, read-only install, worker negative cases, Unicode paths, below-floor compatibility, wheel/archive semantic comparison, expanded archive size, startup timing, or environment-conflict investigation; these remain NOT RUN or PARTIAL in the matrix above.

## Phase 7.4 results and recommendation

The eleven acceptance checks above are the brief’s §5 list. This evidence covers both local Darwin ARM64 work and the completed native CI/release jobs. `PASS` is limited to the named runner/host and retained evidence; it does not establish support below the tested OS baseline. The three-target native matrix passed in [tag run 49128430459](https://github.com/turboBasic/spike-app-distribution/actions/runs/49128430459); its validate-version, five runner legs, aggregate, and GitHub Release jobs succeeded. Independent PR matrix [run 49127752112](https://github.com/turboBasic/spike-app-distribution/actions/runs/49127752112) also passed. Real-release mise upgrade [run 49129161799](https://github.com/turboBasic/spike-app-distribution/actions/runs/49129161799) passed on Ubuntu 24.04, macOS 15 and Windows Server 2025; independent [WSL2 run 49118638290](https://github.com/turboBasic/spike-app-distribution/actions/runs/49118638290) tested v0.1.0 only. The later v0.3.3 TestPyPI and PyPI install evidence is summarized in the recommendation and detailed below.

| Acceptance check | macOS ARM64 | Ubuntu/Linux AMD64 | Windows AMD64 | WSL2 Ubuntu AMD64 |
|---|---|---|---|---|
| Fresh uv wheel install; command, worker, calculate/map/doctor; wheel-only dependencies | PASS (local; macOS 27.2.1) | PASS (Ubuntu 24.04 runner) | PASS (Windows 2022 and 2025 runners) | NOT RUN |
| Standalone archive runs without external Python, uv, Rust, Git, GDAL, PROJ or GEOS | PASS (local; macOS 27.2.1) | PASS (Ubuntu 24.04 runner) | PASS (Windows 2022 and 2025 runners) | PASS (v0.1.0 and v0.2.0 artifacts) |
| Offline standalone output and semantic equivalence with wheel | PASS (local; macOS 27.2.1) | PASS (Ubuntu 24.04 runner) | PASS (Windows 2022 and 2025 runners) | Partial: v0.2.0 offline outputs passed; wheel semantic comparison NOT RUN |
| Relocation twice, Unicode/space paths, unrelated cwd, original removed | PASS (local; macOS 27.2.1) | PASS (Ubuntu 24.04 runner) | PASS (Windows 2022 and 2025 runners) | Partial: v0.2.0 passed two relocations through paths with spaces; Unicode path and unrelated cwd NOT RUN |
| Read-only installation with writable output/cache | PASS (local; macOS 27.2.1) | PASS (Ubuntu 24.04 runner) | PASS (Windows 2022 and 2025 runners) | NOT RUN |
| Worker malformed input, failure, timeout, missing binary, forwarding, interrupt and cleanup | PASS (local; macOS 27.2.1) | PASS (Ubuntu 24.04 runner) | PASS (Windows 2022 and 2025 runners) | NOT RUN |
| Geospatial operations, dependency/native versions and environment conflict investigation | PASS (local; macOS 27.2.1) | PASS (Ubuntu 24.04 runner) | PASS (Windows 2022 and 2025 runners) | Partial: v0.2.0 doctor/map and dependency/native versions passed; environment-conflict investigation NOT RUN |
| Archive names, checksums, modes, wheel tags and shared worker hashes | PASS (local and release artifact) | PASS (runner and release artifact) | PASS (runner and release artifact) | Partial: v0.2.0 archive checksum passed; modes, wheel tags and shared-worker hashes NOT RUN |
| mise install from a real release, map execution and pin/upgrade | PASS (mise run on macOS 15; v0.1.0→v0.2.0) | PASS (mise run on Ubuntu 24.04; v0.1.0→v0.2.0) | PASS (mise run on Windows 2025; v0.1.0→v0.2.0) | NOT RUN |
| Linux artifact run under WSL2 Ubuntu AMD64 | N/A | N/A | N/A | PASS (v0.1.0 and v0.2.0) |
| Artifact sizes, startup/build timings, interpreter/dependency versions and OS baselines | PARTIAL: CI build timings, versions and tested baselines recorded; expanded size and v0.2.0 cold-start NOT MEASURED | PARTIAL: CI build timings, versions and tested baseline recorded; expanded size and v0.2.0 cold-start NOT MEASURED | PARTIAL: CI build timings, versions and tested baselines recorded; expanded size and v0.2.0 cold-start NOT MEASURED | Partial: v0.2.0 compressed size, output sizes, runtime/dependency versions and host baseline recorded; expanded archive size and startup timing NOT RUN |

### v0.2.0 published artifact inventory

The following compressed sizes and digests are from the GitHub Release API and `build-manifest.json` downloaded from the release. Expanded archive sizes were not measured and are **NOT MEASURED**. Wheel compressed sizes are listed for reference; expanded wheel sizes were also not measured.

| Target artifact | Compressed bytes | SHA-256 | Expanded bytes |
|---|---:|---|---|
| `portable-geo-spike-0.2.0-darwin-arm64.tar.gz` | 79,742,600 | `edc5b485b421a4c67566834f937133a8eec06fb3e84fc5949dbcd6cbb13774e1` | NOT MEASURED |
| `portable_geo_spike-0.2.0-py3-none-macosx_13_0_arm64.whl` | 239,541 | `20fd53ab825035bdfeed68839b825547035073dc69f0a9a79ee7f7483182f616` | NOT MEASURED |
| `portable-geo-spike-0.2.0-linux-amd64.tar.gz` | 162,241,928 | `678d9c6581b3e568ed2603dab30772afe201a17b8c7a0a3a383e24dc9a278e83` | NOT MEASURED |
| `portable_geo_spike-0.2.0-py3-none-manylinux_2_28_x86_64.whl` | 261,921 | `8dba94282d676ce343b05afea8311f677f44fcc3267128c6d2c30b75470bbf22` | NOT MEASURED |
| `portable-geo-spike-0.2.0-windows-amd64.zip` | 125,314,090 | `6d825a1116c6a0bf2f8df34904a9cfda6f05825fd6f8d61d68fde209261641f1` | NOT MEASURED |
| `portable_geo_spike-0.2.0-py3-none-win_amd64.whl` | 135,630 | `2146a3da8fd105d20f86e14c155a5cfd45daf47a99bcdbf5144a770838a581bf` | NOT MEASURED |

### Tested execution baselines and versions

The release workflow tested `macos-15` (captured host macOS 15.8.3, ARM64) and `macos-26` (macOS 26.7.3, ARM64), Ubuntu 24.04 on Linux x86_64 with captured kernel image `Linux-7.0.0-1018-aws` and glibc 2.39, Windows Server 2022 build 20348 and Windows Server 2025 build 26100. WSL runs on Windows Server 2025 build 26100 recorded Ubuntu AMD64, kernel `6.18.58.1-microsoft-standard-WSL2` and glibc 2.39; the v0.2.0 run additionally recorded WSL 3.0.5.0, Ubuntu Noble, runner image `win25-vs2026` version `20261207.335.1`, and the pinned rootfs digest above.

All five v0.2.0 matrix jobs used CPython/PBS 3.13.18, uv 0.13.14, Rust/Cargo 1.100.1, mise 2026.12.7 and the locked runtime dependencies: matplotlib 3.11.2, NumPy 2.5.5, Pydantic 2.14.4, pyproj 3.8.0, rasterio 1.5.2, Shapely 2.2.0, GDAL 3.12.2, PROJ 9.8.1 and GEOS 3.14.1. Local Darwin evidence recorded macOS 27.2.1 and mise 2026.12.6 for earlier checks. The real-release mise smoke recorded macOS 15.8.3, Ubuntu 24.04 runner image and Windows Server 2025 build 26100; each verified version 0.1.0 then 0.2.0 and doctor/calculate/map outputs.

These are observed runner and host baselines, not a broader compatibility guarantee. The macOS wheel tag declares macOS 13.0 ARM64, but macOS 13 was not tested. Linux wheel metadata declares manylinux 2.28 x86_64, but the lowest observed Linux/glibc host was Ubuntu 24.04/glibc 2.39; glibc 2.28 itself was not tested. Windows Server 2022 and 2025 are observed test systems; older Windows versions were not tested. WSL evidence covers the v0.1.0 and v0.2.0 standalone Linux artifacts on the observed Windows Server 2025/Ubuntu Noble host.

### Timings and prior failures

`ci-evidence.json` and `timings.txt` for each of the five native jobs record integer-second timings by step; `build-manifest.json` carries the baseline artifact timing records. Representative build-stage measurements (seconds, per runner) were:

| Runner | Native build | Wheel build | Package/staging | Archive | Relocation | uv install |
|---|---:|---:|---:|---:|---:|---:|
| macOS 15 | 14 | 2 | 32 | 19 | 27 | 9 |
| macOS 26 | 13 | 2 | 35 | 30 | 36 | 7 |
| Ubuntu 24.04 | 23 (the timing record also contains a later 0-second no-op entry) | 1 | 88 | 28 | 20 | 4 |
| Windows 2022 | 14 | 2 | 26 | 75 | 50 | 24 |
| Windows 2025 | 12 | 2 | 25 | 78 | 47 | 23 |

The available logs include preflight, Rust tests, CLI and geospatial checks, staged runtime, relocation and install timings. The raw Ubuntu `timings.txt` contains two distinct `native-build` entries, 23 seconds followed by 0 seconds; both are reported as recorded, with no combined duration or inferred interpretation. CI does not collect a standalone-launcher cold-start benchmark, so startup timing is **NOT MEASURED** for the three release targets. The older local Darwin startup sample (8.4 seconds first cold launch and 1.53-second median over seven launches) is from a different application version and environment; it is informational only and is not a v0.2.0 performance result. Total build time is not inferred by summing step timings.

Historical v0.1.0 Darwin size measurements on the local macOS 27.2.1/APFS host were: archive expanded file bytes 246,412,289, wheel expanded file bytes 576,877, and 258,928 KiB used by the archive extracted staging tree. These values describe that earlier build and host only; they are not v0.2.0 expansion measurements.

Historical evidence records two resolved invocation issues: uv 0.13.14 does not support `uv run --no-install-project`; the documented/check sequence uses `uv sync --no-install-project` followed by `uv run --no-sync`. The first GitHub CLI attempt to dispatch the build-only rehearsal did not complete as expected; retrying with `gh workflow run release.yml --ref spike/portable-python-phase-1` produced successful run 49113402783, with aggregation and publisher jobs skipped. No unresolved implementation failure appears in the recorded v0.2.0 matrix, upgrade smoke or WSL smoke. The timing record contains `native-build 23` followed by `native-build 0`; these remain separate raw entries and no aggregate or cause is inferred. Windows 2025 compatibility is now demonstrated by its successful native build and upgrade smoke on that runner.

### Publication boundary and recommendation

Historical checkpoint (2026-12-13): tag run 49128430459 validated the version, passed all five configured native runner jobs, aggregated the tested target artifacts and successfully created the GitHub Release; its PyPI and TestPyPI jobs were skipped. Workflow dispatch run [49113402783](https://github.com/turboBasic/spike-app-distribution/actions/runs/49113402783) was build-only and skipped aggregation and publisher jobs. At that checkpoint, registry name/account setup, protected-environment approval, Trusted Publisher/OIDC configuration, uploads, digest retrieval, registry-wheel post-install checks and partial-publication recovery were **NOT RUN**. The v0.3.3 TestPyPI rehearsal and production PyPI promotion below supersede the upload, digest, smoke and approval statuses: both switches were read back false after successful runs.

**Recommendation: validated with constraints.** Native CI and real-release mise checks demonstrate the wheel/archive build and install flows on the configured macOS ARM64, Ubuntu AMD64 and Windows AMD64 runners; real mise upgrades from v0.1.0 to v0.2.0 passed on all three platforms. Independent WSL2 evidence now covers standalone Linux archives v0.1.0 and v0.2.0, with v0.2.0 offline checks and two relocations; it does not fill the wheel, read-only, worker-negative, Unicode-path, semantic-comparison or compatibility-floor gaps. Registry promotion is complete for v0.3.3: TestPyPI run [49181407458](https://github.com/turboBasic/spike-app-distribution/actions/runs/49181407458) and production PyPI run [49188549173](https://github.com/turboBasic/spike-app-distribution/actions/runs/49188549173) verified the same three manifest wheel hashes, and all three target install/CLI smoke jobs passed on each registry; the production `pypi` environment approval was used. Keep the claim bounded to tested environments: older OS/glibc floors are not established below tested baselines, WSL expanded archive size and startup timing remain unmeasured, and v0.2.0 cold-start was not collected. The v0.1.0 size and startup figures above are historical only.

Phase-boundary review: **PENDING**. The 7.4 evidence and plan closure are recorded in the following commit; the final boundary review is delegated to the existing reviewer terminal t74. Do not push main until that reviewer accepts.

## TestPyPI v0.3.0 rehearsal and recovery

The prior registry status above predates this rehearsal. Source release run [49162510420](https://github.com/turboBasic/spike-app-distribution/actions/runs/49162510420) uploaded the v0.3.0 (`v0.3.0`) wheel set from commit `d3338e6b8f28fd76fc7e3cd4ebd1fff6fb9bedf6a8c0cdca1a1fa4d32059e691`. Its first native TestPyPI smoke attempt failed on Linux and Windows because pinned uv 0.13.14 has no `uv pip download` subcommand. The wheelhouse step now uses `python -m pip download` with exported hash-locked production requirements and keeps the installation offline.

The manual smoke recovery [run 49166329400](https://github.com/turboBasic/spike-app-distribution/actions/runs/49166329400) completed successfully for macOS ARM64, Ubuntu AMD64 and Windows AMD64 using the original source run's exact aggregate artifact. Source `SHA256SUMS` passed all nine entries. Each TestPyPI wheel file's local SHA-256 matched the aggregate manifest, the runner's `verified-wheel.json`, and TestPyPI's version JSON digest. Python 3.13.18 and version 0.3.0 were recorded on every target. `--version`, `doctor --json`, `calculate --seed 42 --samples 100000` and `map --seed 42` passed; `doctor` reported both geospatial and worker checks `ok: true`.

| Target | Exact TestPyPI wheel | SHA-256 (manifest, runner file, TestPyPI API) | `elevation-map.png` | `elevation.tif` | `metadata.json` |
|---|---|---|---|---|---|
| macOS ARM64 (`darwin-arm64`) | `portable_geo_spike-0.3.0-py3-none-macosx_13_0_arm64.whl` | `f1d1a9f236ee7459bd2841d43358e49051db504d1677bfe8d60c05b6634d2036` | `82ad0ccbaee7a62d6a132d29f144e52baee468d2caed03f593308bb679fac586` | `530a32cb59ec5d8c18809fc6aedaf3940e25205a1d2afefa34b117808073adbd` | `154b417b6ca4aeeb6ed6d9dc1ff7576262a5157cc3f27853e3825b0993658cbb` |
| Ubuntu AMD64 (`linux-amd64`) | `portable_geo_spike-0.3.0-py3-none-manylinux_2_28_x86_64.whl` | `a363ad41224d992240ada1f96af879384004d3c14314acd2155662bb4e78d0fa` | `5d49481986db62cf0307410bfda384e4f3a3baa9f583e03953d17051b573642d` | `530a32cb59ec5d8c18809fc6aedaf3940e25205a1d2afefa34b117808073adbd` | `154b417b6ca4aeeb6ed6d9dc1ff7576262a5157cc3f27853e3825b0993658cbb` |
| Windows AMD64 (`windows-amd64`) | `portable_geo_spike-0.3.0-py3-none-win_amd64.whl` | `04b984c8c9705f0a1111e6e4ae82177c9fc54c62f52cc79ca810984cf386f0ae` | `6fe0f2fb675c28ad8dc8d79a1ee3ed0612a9f7206c4d26a55bf11752b5a218bf` | `530a32cb59ec5d8c18809fc6aedaf3940e25205a1d2afefa34b117808073adbd` | `dcc90da76395b34027350377d7a8f328fb39a260768a7d2785c8fea99a09838c` |

Recovery attempts [49165917874](https://github.com/turboBasic/spike-app-distribution/actions/runs/49165917874), [49166028067](https://github.com/turboBasic/spike-app-distribution/actions/runs/49166028067) and [49166124678](https://github.com/turboBasic/spike-app-distribution/actions/runs/49166124678) exposed recovery workflow issues before the final pass: first, the stdlib-only validator was incorrectly invoked through unavailable uv; then `sha256sum` ran from the repository root instead of the aggregate bundle directory. The final workflow invokes the validator with system `python` and checks sums from `tmp/release-bundle` in a subshell. Recovery performed no build, aggregation, or publishing. The original source run was not rerun or changed.

Twine emitted two metadata warnings for each uploaded wheel: `long_description_content_type` was missing and defaulted to `text/x-rst`, and `long_description` was missing. All three uploads and all three later installs succeeded. At task 3.3 settings readback, `ENABLE_TESTPYPI_PUBLISH=false` and `ENABLE_PYPI_PUBLISH=false`; no production PyPI action was taken. Sanitized runner and source-artifact records are retained under ignored `tmp/evidence/pypi/`, including `task-3.2-recovery-49166329400.md`.

## TestPyPI v0.3.2 rehearsal

Preflight run [49177439097](https://github.com/turboBasic/spike-app-distribution/actions/runs/49177439097) passed all five native build legs from commit `6cc2d500408f32ece9c8f55fa1d963d706734a630e9642f3f65e348da9942d2e`. The annotated `v0.3.2` tag then triggered [run 49178057372](https://github.com/turboBasic/spike-app-distribution/actions/runs/49178057372): all five native builds, aggregation, and the TestPyPI publisher succeeded; the `testpypi` deployment alone was approved. All three native smoke jobs failed at exact-wheel download because their mise `.venv` Python lacked the `pip` module. No retry, rebuild or retag was performed. Commit `52c2a735d6fc21e0060366ba1abf8e8819e609dab94c811f35ee2b8f5f9899aa` changes the shared downloader to run pip through uv's isolated tool environment; the exact missing-candidate response remains the only bounded retry, and the callers still verify each wheel digest against the aggregate manifest. Both PyPI publishing variables were read back false afterward; production publishing remained disabled. Full logs and the run record are retained in ignored `tmp/evidence/rehearsal-v0.3.2/`.


## TestPyPI v0.3.3 rehearsal

Both package version endpoints returned 404 and no local or remote `v0.3.3` tag existed at preflight. Branch preflight [run 49180750209](https://github.com/turboBasic/spike-app-distribution/actions/runs/49180750209) passed all five native builds on reviewed commit `99490e88275a6295f082979294ed3ab10eeffe18bd86c7b6d2187b6f014e01b6`. Annotated tag `v0.3.3` points to that same commit. Tagged [release run 49181407458](https://github.com/turboBasic/spike-app-distribution/actions/runs/49181407458) passed version validation, all five native builds, aggregation, the TestPyPI publisher, and all three native install smoke jobs. Only the `testpypi` environment was approved; the GitHub Release and production PyPI publisher were skipped.

The aggregate manifest, runner wheel hashes, and TestPyPI JSON API agree:

| Target | TestPyPI wheel | SHA-256 |
|---|---|---|
| macOS ARM64 | `portable_geo_spike-0.3.3-py3-none-macosx_13_0_arm64.whl` | `eb1825e8f9e787043407c1997e18e61da11106b981c4b93278694ac5d9b156e6` |
| Linux AMD64 | `portable_geo_spike-0.3.3-py3-none-manylinux_2_28_x86_64.whl` | `f91ff3aa27a45fcf565590aa964c522ba3a1286250040403bada1ec80396e910` |
| Windows AMD64 | `portable_geo_spike-0.3.3-py3-none-win_amd64.whl` | `22916b66bf87c813ae0cbc8709e8694ddaac0627edba7a1f42d916a4fa0dd972` |

Each smoke job downloaded its exact manifest wheel, verified its digest, installed locked runtime dependencies offline, ran installed CLI checks including version/doctor/calculate/map, and succeeded. Retained artifacts are `testpypi-smoke-darwin-arm64-99490e88275a6295f082979294ed3ab10eeffe18bd86c7b6d2187b6f014e01b6`, `testpypi-smoke-linux-amd64-99490e88275a6295f082979294ed3ab10eeffe18bd86c7b6d2187b6f014e01b6`, and `testpypi-smoke-windows-amd64-99490e88275a6295f082979294ed3ab10eeffe18bd86c7b6d2187b6f014e01b6`; each includes CLI and generated map evidence. After completion, both `ENABLE_TESTPYPI_PUBLISH` and `ENABLE_PYPI_PUBLISH` were read back `false`. No production publishing or dispatch occurred.

## Production PyPI v0.3.3 promotion

Manual promotion run [49188549173](https://github.com/turboBasic/spike-app-distribution/actions/runs/49188549173) completed successfully from `v0.3.3` at source SHA `99490e88275a6295f082979294ed3ab10eeffe18bd86c7b6d2187b6f014e01b6`. It selected the successful tagged source run [49181407458](https://github.com/turboBasic/spike-app-distribution/actions/runs/49181407458), whose tested commit and tag point to that same SHA. The aggregate artifact was `portable-python-release-v0.3.3-99490e88275a6295f082979294ed3ab10eeffe18bd86c7b6d2187b6f014e01b6`; its `SHA256SUMS` check and manifest/wheel selection passed in the publisher job. The `pypi` environment deployment approval ID is `8522512297` (approved by `turboBasic`). The Trusted Publishing upload succeeded for all three wheels.

| Target | PyPI wheel | SHA-256 (source aggregate manifest and PyPI JSON API) |
|---|---|---|
| macOS ARM64 | `portable_geo_spike-0.3.3-py3-none-macosx_13_0_arm64.whl` | `eb1825e8f9e787043407c1997e18e61da11106b981c4b93278694ac5d9b156e6` |
| Linux AMD64 | `portable_geo_spike-0.3.3-py3-none-manylinux_2_28_x86_64.whl` | `f91ff3aa27a45fcf565590aa964c522ba3a1286250040403bada1ec80396e910` |
| Windows AMD64 | `portable_geo_spike-0.3.3-py3-none-win_amd64.whl` | `22916b66bf87c813ae0cbc8709e8694ddaac0627edba7a1f42d916a4fa0dd972` |

The production PyPI install smoke jobs all passed: macOS ARM64 job `151318564745`, Linux AMD64 job `151318564748`, and Windows AMD64 job `151318564750`. Each selected the same source aggregate, downloaded the exact PyPI wheel, verified its digest, installed locked dependencies offline, and passed the installed CLI/version, doctor, calculate and map checks. Their retained artifacts (not downloaded locally) are `pypi-smoke-darwin-arm64-99490e88275a6295f082979294ed3ab10eeffe18bd86c7b6d2187b6f014e01b6` (ID `16707386493`), `pypi-smoke-linux-amd64-99490e88275a6295f082979294ed3ab10eeffe18bd86c7b6d2187b6f014e01b6` (ID `16706999437`), and `pypi-smoke-windows-amd64-99490e88275a6295f082979294ed3ab10eeffe18bd86c7b6d2187b6f014e01b6` (ID `16707805553`). Final repository variable readback showed both `ENABLE_PYPI_PUBLISH=false` and `ENABLE_TESTPYPI_PUBLISH=false`. No production smoke artifact contents were downloaded for local inspection.

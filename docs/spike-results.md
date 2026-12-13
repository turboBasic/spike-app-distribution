# Portable Python spike results

Initial evidence status on 2026-12-13: `NOT RUN` means no implementation evidence has been collected yet. The Linux artifact's WSL2 run is tracked separately from native Linux.

| Acceptance check | macOS ARM64 | Ubuntu/Linux AMD64 | Windows AMD64 | WSL2 Ubuntu AMD64 |
|---|---|---|---|---|
| Fresh uv wheel install; command, worker, calculate/map/doctor; wheel-only dependencies | NOT RUN | NOT RUN | NOT RUN | NOT RUN |
| Standalone archive runs without external Python, uv, Rust, Git, GDAL, PROJ or GEOS | NOT RUN | NOT RUN | NOT RUN | NOT RUN |
| Offline standalone output and semantic equivalence with wheel | NOT RUN | NOT RUN | NOT RUN | NOT RUN |
| Relocation twice, Unicode/space paths, unrelated cwd, original removed | NOT RUN | NOT RUN | NOT RUN | NOT RUN |
| Read-only installation with writable output/cache | NOT RUN | NOT RUN | NOT RUN | NOT RUN |
| Worker malformed input, failure, timeout, missing binary, forwarding, interrupt and cleanup | NOT RUN | NOT RUN | NOT RUN | NOT RUN |
| Geospatial operations, dependency/native versions and environment conflict investigation | NOT RUN | NOT RUN | NOT RUN | NOT RUN |
| Archive names, checksums, modes, wheel tags and shared worker hashes | NOT RUN | NOT RUN | NOT RUN | NOT RUN |
| mise install from a real release, map execution and pin/upgrade | NOT RUN | NOT RUN | NOT RUN | NOT RUN |
| Linux artifact run under WSL2 Ubuntu AMD64 | NOT RUN | N/A | N/A | NOT RUN |
| Artifact sizes, startup/build timings, interpreter/dependency versions and OS baselines | NOT RUN | NOT RUN | NOT RUN | NOT RUN |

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

`.github/workflows/ci.yml` is callable and runs on pull requests with read-only repository permissions. Its fixed runners are `macos-15` ARM64, `ubuntu-24.04` AMD64 and `windows-2022` AMD64. It asserts the OS and CPU before building, installs the pinned mise toolchain, caches uv and Cargo downloads using the target and both lockfiles, runs the Phase 1–5 scripts and tests in dependency order, and uploads each target's wheel, archive, generated examples and evidence as an immutable artifact. Linux-only `auditwheel` and `patchelf` are pinned in the CI dependency group and lockfile.

The local sequence passed on Darwin ARM64 with fresh UV and Cargo registry caches. It used `mise exec -- uv sync --locked --no-install-project --no-build --group ci`, then the workflow's `preflight.py`, `build.py`, `cargo test --locked`, `wheel.py`, `test_preflight.py`, `test_ci_evidence.py`, `test_worker.py`, `test_cli.py`, `test_geo.py`, `test_wheel.py`, `test_uv_install.py`, `package.py`, `test_runtime.py`, `test_archive.py` and `test_installed.py` commands. Python scripts and tests ran through `mise exec -- uv run --locked --no-sync`; source-level worker, CLI and geo tests set `PYTHONPATH=src`. The hook gate `mise exec -- prek run --all-files` also passed.

Local logs, the version and timing inventory, wheel/archive sizes and hashes, example TIFF/PNG/JSON sizes and hashes are in `tmp/evidence/darwin-arm64/`. Linux and Windows native results are **NOT RUN** because this task forbids remote CI runs; reproduce them by opening a pull request or calling `ci.yml` from a workflow on each configured native runner. No artifacts were published.

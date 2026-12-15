# Portable Python distribution spike

**Status: complete (2026-12-14).**

## Ground rules

- Follow [the brief](../../../../dxc/github/oasis-wiki/pages/portable-python-spike-prompt.md) lines 9–130 and [the accepted architecture](../../../../dxc/github/oasis-wiki/pages/distribution-architecture.md) §§1–9. Record deviations and their evidence in docs/spike-results.md. Stop an affected build on a missing binary dependency.
- Baseline on 2026-12-13 before the scratch exclusion: six tracked files, no application, workflows or test suite. mise.toml lines 2–5 select Python 3.13, Go 1.27.5, Rust 1.100.1 and floating prek. git diff --check was clean and prek run --all-files reported four Passed results (.pre-commit-config.yaml lines 5–8).
- Each checkbox is one green commit. Run the existing hooks and applicable tests at each step. Use local checks first. Remote runs and publication require separate authorization. Record unavailable checks as NOT RUN with reason and reproduction steps. A failed check stays FAIL.
- One version from pyproject.toml, one native release build per target, one tested wheel consumed by both channels. Keep the public distribution name configurable before build. Use portable-geo-spike by default and keep portable_geo_spike as the module.

## Out of scope

- Go, FFI, persistent workers, alternative bundlers, runtime containers and extra distribution channels would change the experiment. Remove the unused Go pin during setup.
- Real terrain, downloads, GUI and services would compromise the deterministic offline fixture. Signing infrastructure and additional CPUs require separate validation.

## Execution guide for GPT-6-Luna

Open this file by explicit path. Work through the first unfinished phase in order. For each checkbox read the referenced brief section, the named files and the preceding commit. Assume no previous shell, build products or chat history. Add a failing test first for new behavior. Run the stated check and repository gates before committing and ticking. At the phase boundary report commit IDs, commands, results, unresolved checks and the next task number.

Run each named Python test file with `uv run --locked --no-install-project python -m unittest discover -s tests -p '<filename>'`. Use the same Python prefix for scripts from repository root. Keep source imports in development tests only. Invoke installed commands by absolute path outside the checkout.

Keep local outputs in `tmp/build/<target>/` and logs in `tmp/evidence/<target>/`. For missing local outputs replay preflight, build, wheel and package scripts in order up to the required input at the same revision. Never regenerate publication inputs. A failed local check blocks the checkbox. An unavailable remote check remains NOT RUN with reproduction steps and blocks claims about that platform.

### Native targets

| Native host | Rust target | Archive suffix |
|---|---|---|
| macOS ARM64 | aarch64-apple-darwin | darwin-arm64.tar.gz |
| Ubuntu AMD64 | x86_64-unknown-linux-gnu | linux-amd64.tar.gz |
| Windows AMD64 | x86_64-pc-windows-msvc | windows-amd64.zip |

## Phase 1 — Lock build inputs

Model: GPT-6-Luna

Read brief §2 and §3.

- [x] **1.1 The evidence matrix covers every target.** Start docs/spike-results.md with one row per brief §5 check and per-target status, including separate WSL2 evidence.

    Verify: Compare docs/spike-results.md against brief lines 101–115. All eleven checks have initial statuses and separate WSL2 coverage.

- [x] **1.2 The dependency lock resolves without building the application.** Set up pyproject.toml and uv.lock for Python 3.13 only. Remove Go from mise.toml and pin uv, Rust, prek and the build backend. Include NumPy explicitly alongside Pydantic, pyproj, rasterio, Shapely and matplotlib. Use Hatchling for its hook to include a prebuilt executable without compiling an extension.

    Verify: uv lock --check succeeds. Inspect all six direct runtime dependencies and confirm no Go tool is required.

- [x] **1.3 Native build inputs are reproducible.** In mise.toml, pyproject.toml, uv.lock and scripts/targets.toml record exact tools, runtime requirements and per-target PBS install_only URLs with trusted SHA-256 values. Start with CPython 3.13 and restrict Requires-Python to the tested minor. Use 3.12 if 3.13 fails and document why. Pin the patch and PBS release only after scripts/preflight.py verifies digests and installs the locked runtime set from wheels only on each target. Implement tests/test_preflight.py using temporary inputs.

    Verify: Run tests/test_preflight.py. Run scripts/preflight.py locally and through the same probe on available native hosts. Compare actual OS, CPU and interpreter to the table. Reject a changed digest and an absent wheel before any source build. Keep unverified pins provisional until 6.1 confirms all three.

## Phase 2 — Connect Python to Rust

Model: GPT-6-Luna

Read brief §1, Rust worker.

- [x] **2.1 The worker implements a bounded JSON protocol.** In native/Cargo.toml, Cargo.lock under native/ and native/src/bin/geo-worker.rs implement seeded Monte Carlo pi with pinned ChaCha8, a u64 seed and 1–10,000,000 samples. Include operation, protocol version, seed, count, estimate, structured errors, stderr diagnostics and a version query. Pass the application version into the Rust build.

    Verify: cargo test --locked --manifest-path native/Cargo.toml covers repeated identical requests, a plausible estimate at seed 42 with 100000 samples, malformed JSON, unknown operation/version and both sample boundaries with adjacent invalid values.

- [x] **2.2 The worker client enforces protocol v1.** Implement src/portable_geo_spike/worker.py. Use Pydantic for strict request and response checks including echoed inputs. Launch the private absolute package-relative binary by argument list with bounded UTF-8 streams, timeout and child cleanup. Stage a local test copy outside tracked sources.

    Verify: Run tests/test_worker.py with the real worker and failure fixtures. A PATH decoy never runs. Missing binary, malformed or oversized output, mismatched response, timeout, interrupt and nonzero exit produce diagnostics and leave no child.

- [x] **2.3 Both Python entry points share argparse and worker handling.** Wire project.scripts and src/portable_geo_spike/{__init__,__main__,cli,worker}.py for --version and calculate. Use a temporary development install for console-script tests.

    Verify: Run tests/test_cli.py. Compare --version and calculate --seed 42 --samples 100000 through both entry points. Invalid samples exit nonzero before spawning the worker.

## Phase 3 — Generate and inspect simulated terrain

Model: GPT-6-Luna

Read brief §1, geospatial application.

- [x] **3.1 The raster and polygon share one projected CRS.** In geo.py validate map options, project a known Wiesbaden point with always_xy into EPSG:32632 and generate simulated elevation in metres with seeded NumPy. Write and reopen elevation.tif, intersect a valid Shapely polygon with the raster footprint and mask with rasterio.

    Verify: Run tests/test_geo.py for known projected position, inverse error below 1e-6 degrees, affine transform, CRS, nonconstant heights and partial nonempty mask.

- [x] **3.2 Map writes three files to the requested directory.** Wire map in cli.py to geo.py and the worker. Render elevation-map.png using Agg, bundled fonts, contours, overlay, labels, title and colorbar. Include worker results, CRS and simulation notice in metadata.json. Use writable external cache and output paths.

    Verify: Extend and run tests/test_geo.py for expected PNG dimensions and pixel variation, and metadata matching calculate. Invalid options fail before writing.

- [x] **3.3 Doctor reports functional checks.** In cli.py reuse worker and geo probes in a temporary directory. Report Python path/version, platform, app, dependency and native library versions, worker location/version and functional probes in doctor --json. Use writable external cache and output paths.

    Verify: Run tests/test_cli.py. Parse doctor --json, check versions and paths against the running process and verify a missing worker produces a failed check and nonzero status.

## Phase 4 — Build and inspect the wheel

Model: GPT-6-Luna

Read brief §3, channel A.

- [x] **4.1 Both native executables come from one build.** Add the thin standalone-launcher.rs to the same Cargo package before scripts/build.py builds both release binaries once with --locked. Resolve the real launcher path, run sibling runtime Python with -I -B -m portable_geo_spike and forward native arguments, streams, cancellation and status without a shell. Record paths, versions and hashes in the target build directory.

    Verify: Run cargo test --locked --manifest-path native/Cargo.toml and scripts/build.py. Check two release binaries and the worker version. Verify launcher execution in 5.1.

- [x] **4.2 The wheel tag matches the inspected worker.** In scripts/wheel.py consume the recorded binaries without invoking Cargo. Use hatch_build.py to include only the private worker with Unix execute bits and justified py3-none platform tag. Build Linux on a pinned native manylinux baseline, inspect ELF dependencies and symbol versions with readelf and auditwheel. Check macOS deployment target and linked libraries with otool and Windows DLL/CRT imports with dumpbin. Reject unsupported tags.

    Verify: Run scripts/wheel.py then tests/test_wheel.py. tests/test_wheel.py checks metadata, RECORD hashes, platform, modes and worker SHA-256 against build output. Reject a universal tag or changed worker.

- [x] **4.3 A platform wheel installs through uv.** Implement tests/test_uv_install.py using a temporary tool home. In fresh UV_TOOL_DIR and UV_TOOL_BIN_DIR with source builds disabled run uv tool install --python <patch> <wheel-path>. Exercise --version, doctor --json, calculate and map outside checkout and retain outputs.

    Verify: Run tests/test_uv_install.py. Compare doctor paths with the temporary installation, check the installed worker digest and validate all three output files using phase 3 assertions.

## Phase 5 — Stage and relocate PBS

Model: GPT-6-Luna

Read brief §3, channel B and §5.

- [x] **5.1 The staged interpreter owns all installed files.** In scripts/package.py safely extract verified PBS under runtime/. Query its interpreter and sysconfig paths. Target that interpreter with uv for locked third-party wheels and the exact tested application wheel without editable installs or re-resolution. Scope any externally managed override to staging. Remove build-path wrappers while preserving data, native libraries and licenses. Copy the launcher into bin/.

    Verify: Run scripts/package.py and tests/test_runtime.py against staging. Check isolated import origins, compare worker hashes with the wheel and run doctor through the actual launcher.

- [x] **5.2 Each archive contains a complete relocatable runtime.** Extend scripts/package.py to archive staging. Include LICENSES/, release-manifest.json and only the public launcher under bin/. Package one relative root named <name>-<version>-<target> using the table suffixes.

    Verify: Run scripts/package.py then tests/test_archive.py. tests/test_archive.py rejects unsafe paths, broken modes, staging references and missing resources. Check isolated import origins inside runtime/, compare installed worker hashes across both formats and invoke the launcher through a symlink where supported.

- [x] **5.3 Extraction works after two moves.** In tests/test_installed.py move extraction before first launch and again afterward to Unicode paths with spaces, removing original locations. Use unrelated cwd, restricted PATH, offline execution, hostile Python/user-site settings and separate writable cache/output. Check native data overrides and loaded library paths.

    Verify: Run tests/test_installed.py. Run all commands at both locations. Compare wheel and archive seed, count, estimate within tolerance, raster values, CRS, mask and rendered content.

- [x] **5.4 The installation remains unchanged after failures.** Extend tests/test_installed.py. Enforce read-only installation where possible and compare tree contents before and after.

    Verify: Run tests/test_installed.py. Check quoted arguments, stdout/stderr, failure status and cancellation without orphan processes. Record clean-machine tests separately from sanitized hosted runs.

## Phase 6 — Gate the three native builds

Model: GPT-6-Luna

Read brief §4.

- [x] **6.1 Pull requests share one reusable build matrix.** Make .github/workflows/ci.yml callable and PR-safe with read-only permissions, SHA-pinned actions, verified fixed OS labels and CPU assertions. Run phases 1–5 on each host using reusable scripts. Cache downloads by target and locks. Upload immutable artifacts, inspection logs, example TIFF/PNG/JSON, timings, versions, sizes and hashes.

    Verify: Inspect ci.yml for three target entries, architecture assertions before compilation and read-only permissions. Run the local sequence with an empty project cache. Record remote outcomes separately.

- [x] **6.2 Aggregation rejects incomplete releases.** Implement scripts/aggregate.py and tests/test_aggregate.py against temporary artifact sets. Validate target, tag, embedded versions and hashes before writing output.

    Verify: Run tests/test_aggregate.py. Exercise aggregation against missing, duplicate, corrupt and wrong-version inputs. Each fails. A complete run yields three wheels and three archives, SHA256SUMS, build manifest including PBS hashes, license inventory and release notes.

- [x] **6.3 PRs and version tags share one native matrix.** In release.yml require strict vX.Y.Z agreement with metadata and both binaries via launcher --version. Aggregate only after all targets succeed. Call ci.yml and scripts/aggregate.py. Add manual build-only dispatch.

    Verify: Trace dependencies in release.yml. A failed matrix leg prevents aggregation. Check tag mismatch rejection with tests/test_aggregate.py. No publishing permission exists yet.

## Phase 7 — Publish only authorized artifacts and document results

Model: GPT-6-Luna

Read brief §4–7.

- [x] **7.1 Only protected jobs can publish.** Gate separate protected jobs in release.yml behind successful aggregation and explicit configuration. Grant contents write only to GitHub Release creation and id-token write only to the Linux PyPA Trusted Publishing job. Publish archives and supporting files to GitHub and wheels to the selected registry.

    Verify: Inspect workflow conditions for PR, dispatch, unauthorized tag and authorized tag. Only the last may reach publishers. A build-only rehearsal reaches neither publisher. Compare each job input to the tested manifest and reject altered bytes.

- [x] **7.2 Registry rehearsal and retry instructions are reproducible.** Document owner, name availability, registration, environment approval, OIDC setup and TestPyPI rehearsal in README.md. For registry tests fetch the exact project wheel from the intended index, verify its digest and use pre-resolved PyPI dependency wheels. Recover partial releases by comparing remote hashes and retrying missing files only. Require a new version on mismatch.

    Verify: README commands match workflow environment names and artifact paths. TestPyPI run 49181407458 and production PyPI run 49188549173 on v0.3.3 succeeded; both registries verified the same three manifest wheel hashes and all three target install/CLI smoke jobs passed. The pypi approval was used; both publishing switches were read back false afterward. No rebuild was used for retry.

- [x] **7.3 Users can reproduce all three installation paths.** Complete README.md with local build, manual extraction, optional PATH, uv tool install/upgrade/uninstall, map invocation, platform troubleshooting and unsigned quarantine/SmartScreen limits. Verify pinned mise GitHub backend syntax against a real authorized release including asset selection, stripping and bin_path. Document WSL2 Ubuntu AMD64 steps to verify Linux checksum, extract, run doctor/calculate/map offline and inspect outputs.

    Verify: Local manual extraction and uv examples passed outside the checkout; real-release mise evidence confirms correct assets, intact runtime, public launcher and map, plus v0.1.0→v0.2.0 pin/upgrade on Ubuntu 24.04, macOS 15 and Windows Server 2025. Independent WSL2 run [49246711109](https://github.com/turboBasic/spike-app-distribution/actions/runs/49246711109), using v0.2.0 from source run [49128430459](https://github.com/turboBasic/spike-app-distribution/actions/runs/49128430459), passed offline checksum/extraction, version, doctor, calculate/map and two sequential relocations through paths with spaces. Artifact `wsl-evidence-49246711109` (ID 16731194838; expires 2027-03-14); details and remaining NOT RUN/PARTIAL checks are in docs/spike-results.md.

- [x] **7.4 The results support a bounded recommendation.** In docs/spike-results.md record clean OS and WSL results, actual tested OS/glibc floors, commands, run links, hashes, compressed and expanded sizes, startup/build durations, failures and remediation in docs/spike-results.md. Recommend validated, validated with constraints or not validated. Mark this scratch plan complete with the execution date after the final commit.

    Verify: Cross-check all eleven §5 bullets against PASS, FAIL or NOT RUN per applicable host. Require real mise evidence of correct asset, intact runtime, public launcher and map, plus pin/upgrade with two versions when available. Require independent WSL evidence. No PASS without logs or measurements and no compatibility claims below tested baselines.

## Technical debt

None.

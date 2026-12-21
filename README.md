# Portable Geo Spike

This CLI packages a Python geospatial demo and a native Rust worker as either a platform wheel or a relocatable runtime archive. The map uses deterministic simulated terrain; it does not download real terrain.

## Release channels and publisher setup

The normalized distribution name is `portable-geo-spike`. Check ownership and availability independently on [PyPI](https://pypi.org/project/portable-geo-spike/) and [TestPyPI](https://test.pypi.org/project/portable-geo-spike/) before configuring either publisher. Existing projects use a normal trusted publisher configured on that project’s publishing settings. If a project does not exist yet, configure a pending publisher from the account settings; it does not reserve the project name and is claimed only after the first successful upload. Stop if the project exists but is not controlled by the intended account, or if ownership/name availability is unclear.

The publisher identities are separate:

| Registry/channel | Workflow | GitHub environment | Repository variable |
| --- | --- | --- | --- |
| GitHub Release archives | `.github/workflows/release.yml` | `github-release` | `ENABLE_GITHUB_RELEASE` |
| TestPyPI wheels | `.github/workflows/release.yml` | `testpypi` | `ENABLE_TESTPYPI_PUBLISH` |
| Production PyPI wheels | `.github/workflows/publish-pypi.yml` | `pypi` | `ENABLE_PYPI_PUBLISH` |

Configure the TestPyPI trusted publisher for owner `turboBasic`, repository `spike-app-distribution`, workflow `.github/workflows/release.yml` and environment `testpypi`. Configure the PyPI publisher for the same owner/repository, workflow `.github/workflows/publish-pypi.yml` and environment `pypi`. Use the normal or pending publisher path according to whether the project already exists. Do not create GitHub API-token secrets; both publisher jobs use GitHub OIDC. Configure the GitHub environments with the intended tag restrictions and approval rules before enabling a publisher variable. These instructions describe the required setup; they are not evidence that an account, environment or publisher has been configured.

All three variables are independent and should be absent or `false` by default. `ENABLE_GITHUB_RELEASE` controls only archive/support-file releases. `ENABLE_TESTPYPI_PUBLISH` controls only the TestPyPI tag publisher. `ENABLE_PYPI_PUBLISH` controls only the separate manual PyPI workflow. The release tag workflow has no production PyPI publishing job. Pull requests and manual dispatches of `release.yml` do not publish; the production workflow additionally requires a manual dispatch at the exact version tag and the `pypi` environment approval.

### TestPyPI rehearsal

After the TestPyPI publisher and environment are configured, set only `ENABLE_TESTPYPI_PUBLISH=true` and push the project’s exact `vX.Y.Z` tag. The release workflow validates the tag against the synchronized project versions, builds native artifacts, and creates the `portable-python-release-<tag>-<commit-sha>` aggregate. Before uploading, it verifies `SHA256SUMS`, checks the aggregate manifest, queries TestPyPI’s version JSON, and stages only wheel filenames absent from the index. A matching existing filename is accepted only when its registry SHA-256 equals the manifest; a mismatch fails and requires a new version.

After a successful TestPyPI upload, `testpypi-install-smoke` runs on macOS ARM64 (`darwin-arm64`), Ubuntu AMD64 (`linux-amd64`) and Windows AMD64 (`windows-amd64`). Each runner downloads its target wheel from TestPyPI, verifies the exact manifest filename and digest, resolves locked runtime dependencies from production PyPI, then installs offline. It runs `--version`, `doctor --json`, `calculate --seed 42 --samples 100000` and `map --seed 42 --output-dir ...`. The `testpypi-smoke-<target>-<commit-sha>` run artifacts retain the wheel record, runtime version, command output and generated map hashes. A successful upload alone does not establish an installation pass.

The v0.3.0 TestPyPI rehearsal passed for all three targets in [recovery run 49166329400](https://github.com/turboBasic/spike-app-distribution/actions/runs/49166329400), using source run [49162510420](https://github.com/turboBasic/spike-app-distribution/actions/runs/49162510420). See [spike results](docs/spike-results.md#testpypi-v030-rehearsal-and-recovery) for wheel and map hashes, remediation history and retained evidence. Twine warned for each upload that `long_description_content_type` was missing (defaulting to `text/x-rst`) and `long_description` was missing; publication and installs succeeded.

The aggregate `build-manifest.json` records the release `tag`, `version`, `distribution`, and each target’s wheel and archive filenames and SHA-256 values under `targets.<target>.artifacts`. The wheel targets are `darwin-arm64`, `linux-amd64` and `windows-amd64`. Keep the aggregate from the source run; do not rebuild during rehearsal or promotion.

### Manual production PyPI promotion

Only after reviewing the TestPyPI source run and all three native install records, enable `ENABLE_PYPI_PUBLISH=true` for the promotion window. Dispatch the separate publisher at the same exact version tag, passing the source `release.yml` run ID and matching tag. The source run and all required jobs, including the three native install smoke jobs, must succeed.

```sh
TAG=vX.Y.Z
SOURCE_RUN_ID=<successful-release-run-id>
gh workflow run publish-pypi.yml --ref "$TAG" \
  -f source_run_id="$SOURCE_RUN_ID" -f tag="$TAG"
```

The workflow requires the dispatch ref to equal `refs/tags/<tag>`. Through GitHub’s API it checks source identity, successful conclusion, required jobs and the exact aggregate artifact. It downloads that source run’s `portable-python-release-<tag>-<commit-sha>` artifact, checks all bundle hashes and the exact three-wheel set, then queries PyPI and publishes only missing, digest-matching wheels after the `pypi` environment gate. After publishing, a read-only three-platform matrix downloads those exact PyPI wheels, verifies their hashes against the source manifest, installs locked dependencies offline and records CLI/map evidence. The workflow does not rebuild or import project code from the artifact. Leave `ENABLE_PYPI_PUBLISH` absent or `false` outside the promotion window.

Candidate `v0.3.3` returned 404 from both PyPI and TestPyPI version endpoints. TestPyPI smoke downloads run pip through `uv tool run --with pip`, isolated from the project `.venv`; only the exact missing-candidate response gets a bounded retry. Each platform then verifies the downloaded wheel digest against the source manifest. Do not publish `v0.3.0`.

### Partial release recovery

Never rebuild to recover an upload. For a GitHub Release, download existing assets with `gh release download vX.Y.Z`, compare each SHA-256 with that version’s `SHA256SUMS`, and upload only missing filenames with `gh release upload vX.Y.Z <missing-files...>`. If any existing asset’s bytes differ, stop and prepare a new version.

PyPI and TestPyPI do not replace published files. Before either workflow uploads, `scripts/publish_pypi.py prepare-upload` queries the selected index’s project/version JSON API and compares each expected wheel filename and `digests.sha256` with the aggregate manifest. It stages only absent wheels; an existing filename with a different digest stops the job and requires a new version. `skip-existing` remains false. If all expected wheels already match, the upload step is skipped. The step reports its exact `missing_files` list. Retry the failed publisher against the same source run and tag so it verifies and reuses the same aggregate artifact; never rebuild. Keep the aggregate bundle and logs for the release record.

The TestPyPI and production workflows verify the aggregate bundle before selecting wheels. They publish the artifacts made by the native matrix; they do not rebuild. The separate manual PyPI workflow requires a successful TestPyPI release run ID and its exact tag.

## Build locally

From a native macOS ARM64, Ubuntu AMD64 or Windows AMD64 host with the pinned mise tools installed:

```sh
mise install
uv sync --locked --no-install-project --no-build --group ci
uv run --locked --no-sync python scripts/preflight.py --target darwin-arm64
uv run --locked --no-sync python scripts/build.py
cargo test --locked --manifest-path native/Cargo.toml
uv run --locked --no-sync cibuildwheel --output-dir tmp/build/<target>/dist .
uv run --locked --no-sync python scripts/wheel.py --target <target>
uv run --locked --no-sync python scripts/package.py
```

Replace `<target>` with `darwin-arm64`, `linux-amd64` or `windows-amd64` for the native host. On Linux, direct cibuildwheel output to `tmp/build/linux-amd64/repaired` because it repairs the wheel in the pinned manylinux container. Preflight verifies the pinned PBS runtime and installs locked dependencies before the build. Outputs are under `tmp/build/<target>/`. Do not reuse one target’s output for another.

## Install a standalone archive

Download all assets from the same GitHub Release into one directory, so every entry in `SHA256SUMS` is present. Check the hashes before extracting, then run the public launcher directly:

```sh
sha256sum --check SHA256SUMS
mkdir portable-geo-spike
tar -xzf portable-geo-spike-0.1.0-linux-amd64.tar.gz -C portable-geo-spike
portable-geo-spike/portable-geo-spike-0.1.0-linux-amd64/bin/portable-geo-spike --version
```

On macOS, use `shasum -a 256 -c SHA256SUMS` and the `darwin-arm64.tar.gz` archive. On Windows, verify with `Get-FileHash <archive> -Algorithm SHA256` against the matching entry in `SHA256SUMS`, extract the `windows-amd64.zip` file with Explorer or `Expand-Archive`, then run `portable-geo-spike-0.1.0-windows-amd64\bin\portable-geo-spike.exe --version` in PowerShell. Replace `0.1.0` with the release version. The archive has one versioned root directory and needs no external Python or project dependencies.

To put the launcher on `PATH`, add the extracted archive’s `bin` directory to your user PATH. Keep the adjacent `runtime` directory in place; the launcher resolves it relative to its own location. Remove that PATH entry before deleting the extracted directory.

## Install with uv

Install the platform wheel from PyPI, then run it from any directory:

```sh
uv tool install --python 3.13 portable-geo-spike
portable-geo-spike --version
portable-geo-spike doctor --json
portable-geo-spike calculate --seed 42 --samples 100000
portable-geo-spike map --seed 42 --output-dir "$PWD/map output"
```

Upgrade after a new version is published with `uv tool upgrade portable-geo-spike`. Remove it with `uv tool uninstall portable-geo-spike`. To test a release wheel without publishing, pass its local wheel path to `uv tool install --python 3.13 <wheel-path>`; use a temporary `UV_TOOL_DIR` and `UV_TOOL_BIN_DIR` when checking an isolated install.

## Install with mise from a GitHub Release

In a project's `.mise.toml`, pin the GitHub release and use the archive names produced by this project:

```toml
[tools."github:turboBasic/spike-app-distribution"]
version = "0.3.4"
strip_components = 1
bin_path = "bin"

[tools."github:turboBasic/spike-app-distribution".platforms]
macos-arm64 = { asset_pattern = "portable-geo-spike-{{ version }}-darwin-arm64.tar.gz" }
linux-x64 = { asset_pattern = "portable-geo-spike-{{ version }}-linux-amd64.tar.gz" }
windows-x64 = { asset_pattern = "portable-geo-spike-{{ version }}-windows-amd64.zip" }
```

Then run `mise install` and `mise exec -- portable-geo-spike --version`. To upgrade from `0.1.0`, update the pinned version to `0.3.4` and run `mise install` again. The archive contains `bin/` after removing its versioned root, so `bin_path = "bin"` exposes the launcher while retaining its adjacent runtime. The `asset_pattern` values match the full archive names; the mise GitHub release smoke workflow exercises these patterns and the `0.1.0` to `0.2.0` upgrade on native Linux AMD64, macOS ARM64 and Windows AMD64 runners.

## Run offline under WSL2

Use Ubuntu on WSL2 with an AMD64 Windows host. Download all assets from the same release inside WSL, then check, extract and run from a path containing spaces. Independent smoke runs passed for v0.1.0 and v0.2.0; the latter's host, artifact, retained evidence and scope are recorded in [spike results](docs/spike-results.md#wsl2-v020-linux-archive-smoke).

```sh
sha256sum --check SHA256SUMS
mkdir -p "$HOME/portable geo test"
tar -xzf portable-geo-spike-0.1.0-linux-amd64.tar.gz -C "$HOME/portable geo test"
APP="$HOME/portable geo test/portable-geo-spike-0.1.0-linux-amd64/bin/portable-geo-spike"
mkdir -p "$HOME/portable geo outputs" "$HOME/portable geo cache"
env -i HOME="$HOME" PATH=/usr/bin:/bin PROJ_NETWORK=OFF UV_OFFLINE=1 \
  XDG_CACHE_HOME="$HOME/portable geo cache" \
  "$APP" doctor --json
env -i HOME="$HOME" PATH=/usr/bin:/bin PROJ_NETWORK=OFF UV_OFFLINE=1 \
  "$APP" calculate --seed 42 --samples 100000
env -i HOME="$HOME" PATH=/usr/bin:/bin PROJ_NETWORK=OFF UV_OFFLINE=1 \
  "$APP" map --seed 42 --output-dir "$HOME/portable geo outputs/map"
ls -l "$HOME/portable geo outputs/map"
file "$HOME/portable geo outputs/map"/*
```

Keep the launcher and its `runtime` directory together. `doctor --json` should report passing worker and geospatial checks; the map output directory should contain `elevation.tif`, `elevation-map.png` and `metadata.json`. Record the WSL distribution/version, kernel, host CPU, archive SHA-256, command output and file sizes as independent evidence.

## Troubleshooting

- The standalone archives include CPython and native dependencies. Check that you selected the matching OS and CPU archive and did not move `bin/` away from `runtime/`.
- The Linux wheel targets the pinned manylinux baseline. On an older distribution, inspect its glibc version and use the standalone archive if that baseline is unavailable.
- On macOS, Gatekeeper may warn because these spike artifacts are unsigned and not notarized. Only continue if the release and checksum match the trusted project release. The project does not remove quarantine attributes for you.
- Windows SmartScreen may warn because the executable is unsigned. Verify the release checksum and source before choosing “Run anyway”; no signing identity is configured.
- `doctor --json` reports native dependency checks. Preserve its output and the command’s stderr when a check fails; do not copy system GDAL, PROJ or GEOS libraries into the packaged runtime.

## Validation status

Real-release mise installation, correct asset selection, intact runtime, public launcher, map generation and pin/upgrade from v0.1.0 to v0.2.0: **PASS** on Ubuntu 24.04, macOS 15 and Windows Server 2025. Independent WSL2 Ubuntu AMD64 smoke using the v0.1.0 and v0.2.0 Linux artifacts: **PASS**. v0.2.0 evidence covers offline checksum and CLI/map operations, output inspection, and two sequential relocations through paths with spaces; it does not cover every acceptance check. See [spike results](docs/spike-results.md) for run links and evidence limits.

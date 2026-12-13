# Portable Geo Spike

This CLI packages a Python geospatial demo and a native Rust worker as either a platform wheel or a relocatable runtime archive. The map uses deterministic simulated terrain; it does not download real terrain.

## Release ownership and registry setup

The distribution name is `portable-geo-spike`. Before the first release, the owner must check that the name is available and register it on both [PyPI](https://pypi.org/project/portable-geo-spike/) and [TestPyPI](https://test.pypi.org/project/portable-geo-spike/). If either name is already taken, stop and choose a new project name before building: published project names and versions cannot be renamed safely.

In GitHub repository settings, create protected environments named `github-release`, `pypi` and `testpypi`. Require the release owner’s approval for all three and restrict deployments to version tags. Set repository variables `ENABLE_GITHUB_RELEASE`, `ENABLE_PYPI_PUBLISH` and `ENABLE_TESTPYPI_PUBLISH` to `true` only after their corresponding protection and publisher configuration is ready. With a variable absent or false, its job is skipped. Pull requests and `workflow_dispatch` remain build-only.

Configure the PyPI Trusted Publisher for owner/repository, workflow `.github/workflows/release.yml`, and environment `pypi`. Configure a separate TestPyPI Trusted Publisher with the same owner, repository and workflow, and environment `testpypi`. The workflow publisher jobs use OIDC and need no long-lived upload token. GitHub Release creation uses the `github-release` environment and the workflow’s scoped `contents: write` permission.

### TestPyPI rehearsal

Use a new version and the same tag and aggregated workflow artifact that will be considered for release. Enable `ENABLE_TESTPYPI_PUBLISH` only after TestPyPI Trusted Publishing and the `testpypi` approval environment are configured. Push the version tag, approve only the `testpypi` environment, and verify that the job logs check `SHA256SUMS` before uploading the three platform wheels. GitHub Release and production PyPI remain independently gated. Do not rerun or rebuild if the upload is partial.

Download the `portable-python-release-<tag>-<sha>` workflow artifact from the same GitHub run to `tmp/release-bundle`. Fetch the exact Linux wheel from TestPyPI, verify it against that bundle’s recorded digest, then install it with dependencies resolved from PyPI. Run on each native target for platform-specific wheel coverage:

```sh
VERSION=0.1.0
TARGET=linux-amd64
mkdir -p tmp/testpypi/wheel tmp/testpypi/deps
(
  cd tmp/release-bundle
  sha256sum --check SHA256SUMS
)
python -m pip download --index-url https://test.pypi.org/simple --no-deps --only-binary=:all: \
  --dest tmp/testpypi/wheel "portable-geo-spike==$VERSION"
uv export --locked --no-dev --no-emit-project --format requirements-txt > tmp/testpypi/requirements.txt
uv pip download --only-binary=:all: --dest tmp/testpypi/deps \
  --requirement tmp/testpypi/requirements.txt
```

Compare the downloaded wheel with its exact filename and `targets.$TARGET.artifacts.wheel.sha256` digest in the verified `build-manifest.json`:

```sh
EXPECTED=$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["targets"][sys.argv[2]]["artifacts"]["wheel"]["sha256"])' \
  tmp/release-bundle/build-manifest.json "$TARGET")
WHEEL=$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["targets"][sys.argv[2]]["artifacts"]["wheel"]["filename"])' \
  tmp/release-bundle/build-manifest.json "$TARGET")
printf '%s  %s\n' "$EXPECTED" "tmp/testpypi/wheel/$WHEEL" | sha256sum --check
UV_TOOL_DIR="$PWD/tmp/testpypi/tools" UV_TOOL_BIN_DIR="$PWD/tmp/testpypi/bin" \
  uv tool install --python 3.13 --no-index --find-links tmp/testpypi/deps \
  "tmp/testpypi/wheel/$WHEEL"
```

Use the wheel filename and target from the manifest on macOS and Windows. Run the installed command’s `--version`, `doctor --json`, `calculate --seed 42 --samples 100000` and `map --output-dir <external-directory>`. Keep the dependency wheel directory and tool home isolated so the check cannot use packages from the checkout. Preserve the fetched wheel, its SHA-256, command output and generated map files as rehearsal evidence.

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
uv run --locked --no-sync python scripts/wheel.py
uv run --locked --no-sync python scripts/package.py
```

Set `--target` to `linux-amd64` or `windows-amd64` on those hosts. Preflight verifies the pinned PBS runtime and installs locked dependencies before the build. Outputs are under `tmp/build/<target>/`. Do not reuse one target’s output for another.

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
version = "0.2.0"
strip_components = 1
bin_path = "bin"

[tools."github:turboBasic/spike-app-distribution".platforms]
macos-arm64 = { asset_pattern = "portable-geo-spike-{{ version }}-darwin-arm64.tar.gz" }
linux-x64 = { asset_pattern = "portable-geo-spike-{{ version }}-linux-amd64.tar.gz" }
windows-x64 = { asset_pattern = "portable-geo-spike-{{ version }}-windows-amd64.zip" }
```

Then run `mise install` and `mise exec -- portable-geo-spike --version`. To upgrade from `0.1.0`, update the pinned version to `0.2.0` and run `mise install` again. The archive contains `bin/` after removing its versioned root, so `bin_path = "bin"` exposes the launcher while retaining its adjacent runtime. The `asset_pattern` values match the full archive names; the mise GitHub release smoke workflow exercises these patterns and the `0.1.0` to `0.2.0` upgrade on native Linux AMD64, macOS ARM64 and Windows AMD64 runners.

## Run offline under WSL2

Use Ubuntu on WSL2 with an AMD64 Windows host. Download all assets from the same release inside WSL, then check, extract and run from a path containing spaces:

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

Real-release mise installation, correct asset selection, intact runtime, public launcher, map generation and pin/upgrade from v0.1.0 to v0.2.0: **PASS** on Ubuntu 24.04, macOS 15 and Windows Server 2025. Independent WSL2 Ubuntu AMD64 smoke using the v0.1.0 Linux artifact (checksum, doctor, calculate, map, output inspection and one relocation): **PASS**. WSL2 validation of v0.2.0 remains **NOT RUN**. See `docs/spike-results.md` for run links and evidence limits.

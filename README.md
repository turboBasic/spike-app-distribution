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

Never rebuild to recover an upload. For a GitHub Release, download existing assets with `gh release download vX.Y.Z`, compare each SHA-256 with that version’s `SHA256SUMS`, and upload only missing filenames with `gh release upload vX.Y.Z <missing-files...>`. If any existing asset’s bytes differ, stop and prepare a new version. PyPI and TestPyPI do not support replacing a published file: compare each file’s JSON API `digests.sha256` with the aggregate manifest, retry only filenames absent from the index, and require a new version if any published digest differs. Keep the aggregate bundle and logs for the release record.

The production and TestPyPI workflows verify the aggregate bundle before selecting wheels. They publish the artifacts made by the native matrix; they do not rebuild. A manual workflow dispatch is for a build-only rehearsal and cannot publish.

# Python and Rust CLI distribution

The spike validated a Python CLI that delegates compute-heavy work to a packaged Rust executable. Start with a platform wheel for users who can use a managed Python environment. Add a standalone archive when users need to install or run the application offline without provisioning Python or its dependencies.

## Python and Rust integration

Keep the public command, argument parsing, and workflow in Python. Give Rust a complete unit of work in one subprocess call. The spike sent a versioned JSON request over stdin, read a structured result from stdout, and used stderr for diagnostics. Python found the executable relative to the installed package, so the same command worked from an unrelated working directory without looking for a worker on PATH.

Keep the contract small. Validate requests and responses, set a timeout, and define how worker failures and cancellation surface through the public command. Exercise malformed replies, missing executables, timeouts, and interrupt cleanup through the installed CLI. This contract is the part to carry over. Size limits, serialization libraries, and subprocess plumbing can follow the receiving project's workload and conventions.

The subprocess worked for the spike's coarse-grained calculation. Measure representative workloads before choosing finer-grained calls. If process startup, serialization, or large transfers dominate, try batching first and use those measurements to decide whether an in-process extension is worth the added integration work.

## Distribution and release

- **Platform wheel first.** Package the Rust executable alongside the Python code and expose the command as a Python console entry point. The executable makes the wheel specific to an OS and architecture even though it uses no Python extension ABI. Check that the selected Python version and the complete dependency set have compatible wheels for each supported target. Smoke-test a fresh installation with uv and run the installed command outside the checkout.
- **Standalone archive when needed.** Bundle an interpreter, the application and its dependencies, and a launcher that resolves the runtime relative to itself. Use the same CLI and tested worker for both formats. Publish archives as release assets for direct download or version-pinned mise installation. Test after moving the extracted directory, with a read-only install and separate writable output and cache locations. Budget for the entire installed runtime when comparing size. The wheel relies on separately installed dependencies.
- **Promote the artifacts that passed.** Build for each supported target and run the installed CLI on representative hosts. Keep the tested artifacts with a manifest covering version, target, and digest. Promote the same wheel files through TestPyPI and PyPI, then download and smoke-test each published wheel. For an interrupted upload, compare existing files against the manifest and resume with the missing files from the same bundle.

## Tooling to reuse

| Job | Tooling decision |
|---|---|
| Compile and package the worker | Use **Cargo** to build the executable and **Hatchling** for the Python wheel and console entry point. The spike uses a Hatchling build hook to insert the prebuilt worker and set a platform wheel tag. Keep the packaging hook focused on that handoff. |
| Build platform wheels | Use **cibuildwheel** in a **GitHub Actions** target matrix. On Linux, use a pinned **manylinux** image and let cibuildwheel run **auditwheel** repair. Feed the repaired wheel into install tests and release promotion. Verify the bundled executable and final wheel tags on every target. |
| Lock and install Python dependencies | Use **uv** for lockfiles, wheel-only dependency checks, and clean CLI installs. For a wheelhouse used in offline smoke tests, use **pip download** in an isolated tool environment and install from the downloaded files. The spike hit failures by assuming uv had a download subcommand or that the runner's virtual environment already had pip. |
| Bundle and install a standalone runtime | Use a pinned **Python Build Standalone** `install_only` distribution, verified by digest, and stage the application and locked dependency wheels into it. Publish the archive on **GitHub Releases**. **mise** can pin and install those archives by platform, and it can pin build tools for CI. Your project still owns the archive layout, launcher, and relocation checks. |
| Publish registry wheels | Use **PyPI Trusted Publishing** through the **PyPA GitHub Action**, with separate TestPyPI and production environments. Keep version, filename, and digest checks in the promotion workflow so publishing and retrying reuse the tested bundle. |

cibuildwheel was adopted after the v0.3.3 registry promotion. It is the spike's current wheel build choice. The registry evidence below covers the earlier build pipeline. [Wheel configuration](../pyproject.toml), [CI build matrix](../.github/workflows/ci.yml), [production publishing workflow](../.github/workflows/publish-pypi.yml).

## What the spike established

- **Native builds and installs.** The v0.2.0 wheel and standalone archive passed on macOS ARM64, Ubuntu AMD64, and Windows AMD64. The native matrix used macOS 15 and 26, Ubuntu 24.04, and Windows Server 2022 and 2025. Installed wheels and archives produced equivalent results on the tested hosts. A real mise install and upgrade from v0.1.0 to v0.2.0 passed on one host per OS. [Native release run](https://github.com/turboBasic/spike-app-distribution/actions/runs/49128430459), [mise upgrade run](https://github.com/turboBasic/spike-app-distribution/actions/runs/49129161799).
- **Registry promotion.** The v0.3.3 TestPyPI rehearsal and production PyPI promotion used the same three wheel digests. Both runs passed fresh install and CLI smoke checks on all three targets. [TestPyPI run](https://github.com/turboBasic/spike-app-distribution/actions/runs/49181407458), [PyPI run](https://github.com/turboBasic/spike-app-distribution/actions/runs/49188549173).
- **WSL2.** Ubuntu AMD64 under WSL2 ran the v0.2.0 Linux artifacts offline. The follow-up checked Unicode paths, two archive relocations, a read-only installation, and equivalent wheel and archive output. The archive contained about 519 MiB of expanded regular files, which illustrates the cost of bundling the interpreter and dependencies for this workload. [WSL2 follow-up](https://github.com/turboBasic/spike-app-distribution/actions/runs/49266023295).

For the receiving project, establish the support floor on the oldest OS and runtime you intend to support. The spike used CPython 3.13, and the macOS 13 and manylinux 2.28 wheel tags reach further back than the observed hosts. Measure startup and footprint with the new project's dependencies. If WSL2 is a supported environment, exercise worker failure and cancellation there as well. If you ship desktop archives, plan for signing and macOS notarization as part of the installation experience. The spike used unsigned artifacts.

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

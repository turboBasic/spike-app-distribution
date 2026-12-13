from __future__ import annotations

import json
import platform
from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class CustomBuildHook(BuildHookInterface):
    def initialize(self, version: str, build_data: dict[str, object]) -> None:
        if self.target_name != "wheel":
            return
        root = Path(self.root)
        target = {
            ("Darwin", "arm64"): "darwin-arm64",
            ("Linux", "x86_64"): "linux-amd64",
            ("Windows", "AMD64"): "windows-amd64",
        }.get((platform.system(), platform.machine()))
        if target is None:
            raise RuntimeError(f"unsupported wheel host: {platform.system()}/{platform.machine()}")
        record = root / "tmp" / "build" / target / "build.json"
        if not record.is_file():
            raise RuntimeError(f"native build record missing: {record}; run scripts/build.py first")
        manifest = json.loads(record.read_text())
        worker = root / "tmp" / "build" / target / ("geo-worker.exe" if target == "windows-amd64" else "geo-worker")
        if manifest["version"] != self.metadata.version or manifest["binaries"]["geo-worker"]["sha256"] != _sha256(worker):
            raise RuntimeError("native worker build record does not match project version or bytes")
        if target != "windows-amd64":
            build_data["force_include"] = {str(worker): "portable_geo_spike/bin/geo-worker"}
        else:
            build_data["force_include"] = {str(worker): "portable_geo_spike/bin/geo-worker.exe"}
        build_data["pure_python"] = False
        build_data["tag"] = _wheel_tag(target)


def _sha256(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


def _wheel_tag(target: str) -> str:
    return {
        "darwin-arm64": "py3-none-macosx_13_0_arm64",
        "linux-amd64": "py3-none-linux_x86_64",
        "windows-amd64": "py3-none-win_amd64",
    }[target]

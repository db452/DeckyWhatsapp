#!/usr/bin/env python3
"""Package the production Decky plugin for a versioned GitHub release."""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import tempfile
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
PLUGIN_ROOT = ROOT / "decky-plugin"
ARCHIVE_PREFIX = "decky-whatsapp-decky-plugin-"
VERSION_PATTERN = re.compile(
    r"^v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?$"
)
FILES = (
    "dist/index.js",
    "dist/index.js.map",
    "main.py",
    "package.json",
    "plugin.json",
)


def archive_manifest(relative_path: str, version: str) -> bytes:
    path = PLUGIN_ROOT / relative_path
    with path.open(encoding="utf-8") as source:
        manifest = json.load(source)
    if not isinstance(manifest, dict):
        raise ValueError(f"Expected a JSON object in {relative_path}")
    manifest["version"] = version
    return (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def package_plugin(tag: str, output_dir: Path) -> Path:
    match = VERSION_PATTERN.fullmatch(tag)
    if not match:
        raise ValueError("Release tag must use vMAJOR.MINOR.PATCH with an optional prerelease or build suffix")

    version = tag[1:]
    archive_path = output_dir / f"{ARCHIVE_PREFIX}{tag}.zip"
    if archive_path.exists():
        raise FileExistsError(f"Refusing to overwrite existing plugin archive: {archive_path}")

    entries: list[tuple[str, bytes]] = []
    for relative_path in FILES:
        source = PLUGIN_ROOT / relative_path
        if not source.is_file():
            raise FileNotFoundError(f"Required production plugin file is missing: {relative_path}")
        contents = (
            archive_manifest(relative_path, version)
            if relative_path in ("package.json", "plugin.json")
            else source.read_bytes()
        )
        entries.append((f"decky-whatsapp/{relative_path}", contents))

    output_dir.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{archive_path.name}.", suffix=".tmp", dir=output_dir
    )
    os.close(descriptor)
    temporary_path = Path(temporary_name)
    try:
        with zipfile.ZipFile(
            temporary_path, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
        ) as archive:
            for member_name, contents in sorted(entries):
                info = zipfile.ZipInfo(member_name, date_time=(1980, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = (stat.S_IFREG | 0o644) << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, contents, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)

        with zipfile.ZipFile(temporary_path, mode="r") as archive:
            bad_member = archive.testzip()
            if bad_member is not None:
                raise ValueError(f"ZIP integrity check failed at {bad_member}")
            expected = {name for name, _contents in entries}
            if set(archive.namelist()) != expected:
                raise ValueError("ZIP entries differ from the production plugin file list")

        if os.name == "nt":
            # Windows rename is atomic within this directory and refuses to replace a target.
            os.rename(temporary_path, archive_path)
        else:
            # A hard link publishes atomically and fails if another build made the target.
            os.link(temporary_path, archive_path)
    finally:
        temporary_path.unlink(missing_ok=True)

    print(f"Created {archive_path}")
    return archive_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True, help="GitHub release tag, such as v1.2.0")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "releases")
    args = parser.parse_args()

    try:
        package_plugin(args.tag, args.output_dir.resolve())
    except (FileNotFoundError, FileExistsError, ValueError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

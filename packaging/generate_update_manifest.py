#!/usr/bin/env python3
"""Generate latest.json (and optional SHA256SUMS.txt) for GitHub Releases."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from urllib.parse import quote

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.updater import normalize_version_str, parse_version  # noqa: E402
from core.version import GITHUB_OWNER, GITHUB_REPO, read_app_version  # noqa: E402


def compute_sha256(file_path: Path) -> str:
    hasher = hashlib.sha256()
    with open(file_path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest().lower()


def build_manifest(
    *,
    version: str,
    repo: str,
    notes: str = "",
    macos_zip: Path | None = None,
    windows_exe: Path | None = None,
    published_at: str | None = None,
) -> dict[str, object]:
    normalized_version = normalize_version_str(version)
    # Validate SemVer format early so broken tags fail the build.
    parse_version(normalized_version)

    tag = f"v{normalized_version}"
    base_download_url = f"https://github.com/{repo}/releases/download/{quote(tag)}"
    release_url = f"https://github.com/{repo}/releases/tag/{quote(tag)}"

    targets: dict[str, dict[str, object]] = {}

    if macos_zip is not None:
        if not macos_zip.is_file():
            raise FileNotFoundError(f"macOS update ZIP not found: {macos_zip}")
        targets["darwin-arm64"] = {
            "url": f"{base_download_url}/{quote(macos_zip.name)}",
            "sha256": compute_sha256(macos_zip),
            "size": macos_zip.stat().st_size,
            "kind": "macos_app_zip",
        }

    if windows_exe is not None:
        if not windows_exe.is_file():
            raise FileNotFoundError(f"Windows installer EXE not found: {windows_exe}")
        targets["win-x64"] = {
            "url": f"{base_download_url}/{quote(windows_exe.name)}",
            "sha256": compute_sha256(windows_exe),
            "size": windows_exe.stat().st_size,
            "kind": "windows_inno_setup",
        }

    if not targets:
        raise ValueError("At least one platform artifact (--macos-zip or --windows-exe) is required.")

    timestamp = published_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "schema_version": 1,
        "version": normalized_version,
        "published_at": timestamp,
        "release_url": release_url,
        "notes": notes.strip(),
        "targets": targets,
    }


def write_sha256_sums(files: list[Path], output_path: Path) -> None:
    lines: list[str] = []
    for file_path in files:
        if not file_path.is_file():
            raise FileNotFoundError(f"Checksum input file not found: {file_path}")
        lines.append(f"{compute_sha256(file_path)}  {file_path.name}")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate latest.json update manifest for D&D Campaign Presenter releases."
    )
    parser.add_argument(
        "--version",
        default=read_app_version(),
        help="Release version (default: read from root VERSION file).",
    )
    parser.add_argument(
        "--repo",
        default=f"{GITHUB_OWNER}/{GITHUB_REPO}",
        help="GitHub repository in 'owner/repo' format.",
    )
    parser.add_argument(
        "--notes",
        default="",
        help="Inline release notes text.",
    )
    parser.add_argument(
        "--notes-file",
        type=Path,
        default=None,
        help="Path to a UTF-8 file containing release notes (overrides --notes).",
    )
    parser.add_argument(
        "--macos-zip",
        type=Path,
        default=None,
        help="Path to DND-Campaign-Presenter-<version>-macOS.zip.",
    )
    parser.add_argument(
        "--macos-dmg",
        type=Path,
        default=None,
        help="Optional path to macOS .dmg (included in --checksums-output).",
    )
    parser.add_argument(
        "--windows-exe",
        type=Path,
        default=None,
        help="Path to DND-Campaign-Presenter-<version>-Windows-x64-Setup.exe.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / "packaging" / "output" / "latest.json",
        help="Destination path for latest.json.",
    )
    parser.add_argument(
        "--checksums-output",
        type=Path,
        default=None,
        help="Optional destination path for SHA256SUMS.txt.",
    )
    args = parser.parse_args(argv)

    notes = args.notes
    if args.notes_file is not None:
        notes = args.notes_file.read_text(encoding="utf-8")

    manifest = build_manifest(
        version=args.version,
        repo=args.repo,
        notes=notes,
        macos_zip=args.macos_zip,
        windows_exe=args.windows_exe,
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote update manifest: {args.output}")

    if args.checksums_output is not None:
        checksum_files = [
            p
            for p in (args.macos_dmg, args.macos_zip, args.windows_exe)
            if p is not None
        ]
        write_sha256_sums(checksum_files, args.checksums_output)
        print(f"Wrote checksums file: {args.checksums_output}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

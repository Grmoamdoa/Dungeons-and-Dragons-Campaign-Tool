from __future__ import annotations

import copy
import json
import ntpath
import os
import posixpath
import stat
import shutil
import tempfile
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

MAX_MANIFEST_BYTES = 32 * 1024 * 1024
MAX_EXTRACTED_ASSET_BYTES = 512 * 1024 * 1024
MAX_TOTAL_EXTRACTED_BYTES = 2 * 1024 * 1024 * 1024
PACKAGE_MANIFEST_NAME = "manifest.json"
PACKAGE_FORMAT = "dcp_package_v1"
ASSET_URI_PREFIX = "asset://"
LATEST_PROJECT_VERSION = "1.5"
_WINDOWS_INVALID_FILENAME_CHARS = frozenset('<>:"/\\|?*')
_WINDOWS_RESERVED_DEVICE_NAMES = frozenset({
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
})
_MAX_DISPLAY_STEM_LENGTH = 120


class PackageSizeLimitError(ValueError):
    """Raised when a campaign package exceeds default save/load size limits."""


PRECOMPRESSED_ASSET_EXTENSIONS = frozenset({
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".gif",
    ".mp3",
    ".ogg",
    ".flac",
    ".m4a",
    ".aac",
    ".opus",
    ".mp4",
    ".webm",
})


@dataclass
class LoadedProject:
    project_data: dict[str, Any]
    extracted_dir: str | None = None


def _normalize_asset_path(path: str) -> str:
    return os.path.normpath(os.path.abspath(path))


def _asset_uri(asset_id: str) -> str:
    return f"{ASSET_URI_PREFIX}{asset_id}"


def _asset_id_from_uri(value: str) -> str | None:
    if not isinstance(value, str):
        return None
    if not value.startswith(ASSET_URI_PREFIX):
        return None
    return value[len(ASSET_URI_PREFIX):]


def _cleanup_extracted_dir(extracted_dir: str) -> None:
    if os.path.isdir(extracted_dir):
        try:
            shutil.rmtree(extracted_dir)
        except Exception:
            # Best-effort cleanup path for temporary extracted package contents.
            pass


def _package_member(archive: zipfile.ZipFile, filename: Any) -> zipfile.ZipInfo:
    if not isinstance(filename, str) or not filename.strip() or "\x00" in filename:
        raise ValueError("Invalid project package: missing or invalid filename.")
    path = filename.replace("\\", "/")
    normalized = posixpath.normpath(path)
    if (normalized == "." or path.startswith("/") or path.endswith("/")
            or ".." in path.split("/") or ntpath.splitdrive(normalized)[0]):
        raise ValueError(f"Invalid project package: unsafe path ({filename}).")
    try:
        member = archive.getinfo(normalized)
    except KeyError as exc:
        raise ValueError(f"Invalid project package: missing {normalized}.") from exc
    mode = member.external_attr >> 16
    if (member.is_dir() or stat.S_ISDIR(mode) or stat.S_ISLNK(mode)
            or member.external_attr & 0x10 or member.orig_filename != member.filename):
        raise ValueError(f"Invalid project package: unsafe member ({filename}).")
    return member


def _sanitize_portable_component(value: str) -> str:
    return "".join(
        "_" if (ch in _WINDOWS_INVALID_FILENAME_CHARS or ord(ch) < 32) else ch
        for ch in value
    )


def _portable_stem_and_ext(raw_name: Any, fallback_extension: str) -> tuple[str, str] | None:
    if not isinstance(raw_name, str):
        return None
    name = ntpath.basename(raw_name.strip())
    if not name or name in (".", "..") or "\x00" in name:
        return None

    cleaned = _sanitize_portable_component(name).rstrip(" .")
    if not cleaned:
        return None

    stem, extension = os.path.splitext(cleaned)
    extension = _sanitize_portable_component(extension).rstrip(" .")
    if extension == ".":
        extension = ""
    if not extension:
        extension = fallback_extension

    stem = stem.strip(" .")
    if not stem or stem in (".", ".."):
        return None

    if len(stem) > _MAX_DISPLAY_STEM_LENGTH:
        stem = stem[:_MAX_DISPLAY_STEM_LENGTH].rstrip(" .")
        if not stem or stem in (".", ".."):
            return None

    if stem.split(".", 1)[0].upper() in _WINDOWS_RESERVED_DEVICE_NAMES:
        stem = f"_{stem}"

    return stem, extension


def _display_asset_path(
    display_dir: str,
    source_path: str,
    info: dict[str, Any],
    used_display_names: set[str],
) -> str:
    _, raw_source_ext = os.path.splitext(ntpath.basename(source_path))
    fallback_extension = _sanitize_portable_component(raw_source_ext).rstrip(" .")
    if fallback_extension == ".":
        fallback_extension = ""

    stem, extension = "asset", fallback_extension
    for value in (info.get("original_name"), info.get("original_path"), source_path):
        parsed = _portable_stem_and_ext(value, fallback_extension)
        if parsed is not None:
            stem, extension = parsed
            break

    candidate_name = f"{stem}{extension}"
    suffix = 2
    while candidate_name.lower() in used_display_names:
        candidate_name = f"{stem}_{suffix}{extension}"
        suffix += 1
    used_display_names.add(candidate_name.lower())

    return os.path.join(display_dir, candidate_name)


def _open_extraction_target(
    display_dir: str,
    asset_id: str,
    member_filename: str,
    info: dict[str, Any],
    used_display_names: set[str],
) -> tuple[str, Any]:
    preferred_path = _display_asset_path(display_dir, member_filename, info, used_display_names)
    try:
        return preferred_path, open(preferred_path, "xb")
    except OSError:
        fallback_name = ntpath.basename(member_filename) or asset_id
        fallback_path = _display_asset_path(
            display_dir,
            member_filename,
            {"original_name": fallback_name},
            used_display_names,
        )
        if fallback_path == preferred_path:
            raise
        return fallback_path, open(fallback_path, "xb")


def _extract_package(
    archive: zipfile.ZipFile,
    extracted_dir: str,
    *,
    enforce_size_limits: bool = True,
) -> dict[str, Any]:
    manifest = _package_member(archive, PACKAGE_MANIFEST_NAME)
    with archive.open(manifest) as stream:
        if enforce_size_limits:
            raw = stream.read(MAX_MANIFEST_BYTES + 1)
            if len(raw) > MAX_MANIFEST_BYTES:
                raise PackageSizeLimitError("Invalid project package: manifest exceeds size limit.")
        else:
            raw = stream.read()
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict) or data.get("package_format") != PACKAGE_FORMAT:
        raise ValueError("Invalid project package: unsupported package format.")
    index = data.get("asset_index")
    if not isinstance(index, dict):
        raise ValueError("Invalid project package: asset_index must be a JSON object.")

    members = {}
    for asset_id, info in index.items():
        if not isinstance(asset_id, str) or not asset_id.strip() or not isinstance(info, dict):
            raise ValueError("Invalid project package: invalid asset_index entry.")
        members[asset_id] = _package_member(archive, info.get("filename"))

    display_dir = os.path.join(extracted_dir, "assets_display")
    os.mkdir(display_dir)
    names: set[str] = set()
    paths = {}
    remaining = MAX_TOTAL_EXTRACTED_BYTES
    for asset_id, member in members.items():
        path, target = _open_extraction_target(display_dir, asset_id, member.filename, index[asset_id], names)
        with archive.open(member, "r") as source, target:
            if enforce_size_limits:
                allowance = min(remaining, MAX_EXTRACTED_ASSET_BYTES)
                while chunk := source.read(min(1024 * 1024, allowance + 1)):
                    if len(chunk) > allowance:
                        raise PackageSizeLimitError("Invalid project package: asset extraction exceeds size limit.")
                    target.write(chunk)
                    allowance -= len(chunk)
                    remaining -= len(chunk)
            else:
                while chunk := source.read(1024 * 1024):
                    target.write(chunk)
        paths[asset_id] = path

    project = _replace_asset_uris_with_paths(data, paths)
    project.pop("asset_index")
    project.pop("package_format")
    return project


def _iter_stage_asset_fields(encounter: dict[str, Any]) -> Iterator[tuple[dict[str, Any], str]]:
    tiers = encounter.get("map_tiers")
    if not isinstance(tiers, list):
        return
    for tier in tiers:
        if not isinstance(tier, dict):
            continue
        if "map_path" in tier:
            yield tier, "map_path"
        tokens = tier.get("tokens")
        if isinstance(tokens, list):
            for token in tokens:
                if isinstance(token, dict):
                    for field in ("path", "skin_path"):
                        if field in token:
                            yield token, field


def _iter_referenced_asset_paths(project_data: dict[str, Any]) -> set[str]:
    paths: set[str] = set()

    assets = project_data.get("assets", {})
    if isinstance(assets, dict):
        for category in ("images", "audio", "tokens"):
            category_paths = assets.get(category, [])
            if isinstance(category_paths, list):
                for path in category_paths:
                    if isinstance(path, str) and path:
                        paths.add(_normalize_asset_path(path))

    timeline = project_data.get("timeline", [])
    if isinstance(timeline, list):
        for clip in timeline:
            if not isinstance(clip, dict):
                continue
            track = clip.get("track")
            if track in ("Image", "Audio"):
                clip_path = clip.get("path")
                if isinstance(clip_path, str) and clip_path:
                    paths.add(_normalize_asset_path(clip_path))
            elif track == "Battle":
                map_path = clip.get("map_path")
                if isinstance(map_path, str) and map_path:
                    paths.add(_normalize_asset_path(map_path))

                battle_music = clip.get("battle_music_path")
                if isinstance(battle_music, str) and battle_music:
                    paths.add(_normalize_asset_path(battle_music))

                tokens = clip.get("tokens", [])
                if isinstance(tokens, list):
                    for token in tokens:
                        if isinstance(token, dict):
                            for field in ("path", "skin_path"):
                                token_path = token.get(field)
                                if isinstance(token_path, str) and token_path:
                                    paths.add(_normalize_asset_path(token_path))

                for item, field in _iter_stage_asset_fields(clip):
                    stage_asset_path = item[field]
                    if isinstance(stage_asset_path, str) and stage_asset_path:
                        paths.add(_normalize_asset_path(stage_asset_path))

    token_profiles = project_data.get("token_profiles", {})
    if isinstance(token_profiles, dict):
        for token_path in token_profiles.keys():
            if isinstance(token_path, str) and token_path:
                paths.add(_normalize_asset_path(token_path))

    encounter_runtime = project_data.get("encounter_runtime", {})
    if isinstance(encounter_runtime, dict):
        for runtime in encounter_runtime.values():
            if not isinstance(runtime, dict):
                continue
            runtime_map = runtime.get("map_path")
            if isinstance(runtime_map, str) and runtime_map:
                paths.add(_normalize_asset_path(runtime_map))

            runtime_music = runtime.get("battle_music_path")
            if isinstance(runtime_music, str) and runtime_music:
                paths.add(_normalize_asset_path(runtime_music))

            runtime_tokens = runtime.get("tokens", [])
            if isinstance(runtime_tokens, list):
                for token in runtime_tokens:
                    if isinstance(token, dict):
                        token_path = token.get("path")
                        if isinstance(token_path, str) and token_path:
                            paths.add(_normalize_asset_path(token_path))
                        skin_path = token.get("skin_path")
                        if isinstance(skin_path, str) and skin_path:
                            paths.add(_normalize_asset_path(skin_path))

            for item, field in _iter_stage_asset_fields(runtime):
                stage_asset_path = item[field]
                if isinstance(stage_asset_path, str) and stage_asset_path:
                    paths.add(_normalize_asset_path(stage_asset_path))

    return paths


def _replace_paths_with_asset_uris(project_data: dict[str, Any], path_to_asset_id: dict[str, str]) -> dict[str, Any]:
    data = copy.deepcopy(project_data)

    def rewrite_path(value: Any) -> Any:
        if not isinstance(value, str) or not value:
            return value
        normalized = _normalize_asset_path(value)
        asset_id = path_to_asset_id.get(normalized)
        if asset_id is None:
            return value
        return _asset_uri(asset_id)

    assets = data.get("assets", {})
    if isinstance(assets, dict):
        for category in ("images", "audio", "tokens"):
            category_paths = assets.get(category)
            if isinstance(category_paths, list):
                assets[category] = [rewrite_path(path) for path in category_paths]

    timeline = data.get("timeline", [])
    if isinstance(timeline, list):
        for clip in timeline:
            if not isinstance(clip, dict):
                continue
            clip["path"] = rewrite_path(clip.get("path"))
            clip["map_path"] = rewrite_path(clip.get("map_path"))
            clip["battle_music_path"] = rewrite_path(clip.get("battle_music_path"))

            tokens = clip.get("tokens")
            if isinstance(tokens, list):
                for token in tokens:
                    if isinstance(token, dict):
                        token["path"] = rewrite_path(token.get("path"))
                        token["skin_path"] = rewrite_path(token.get("skin_path"))

            if clip.get("track") == "Battle":
                for item, field in _iter_stage_asset_fields(clip):
                    item[field] = rewrite_path(item[field])

    profiles = data.get("token_profiles", {})
    if isinstance(profiles, dict):
        rewritten_profiles: dict[str, Any] = {}
        for token_path, profile in profiles.items():
            if isinstance(token_path, str):
                rewritten_profiles[rewrite_path(token_path)] = profile
        data["token_profiles"] = rewritten_profiles

    encounter_runtime = data.get("encounter_runtime", {})
    if isinstance(encounter_runtime, dict):
        for runtime in encounter_runtime.values():
            if not isinstance(runtime, dict):
                continue
            runtime["map_path"] = rewrite_path(runtime.get("map_path"))
            runtime["battle_music_path"] = rewrite_path(runtime.get("battle_music_path"))
            tokens = runtime.get("tokens")
            if isinstance(tokens, list):
                for token in tokens:
                    if isinstance(token, dict):
                        token["path"] = rewrite_path(token.get("path"))
                        token["skin_path"] = rewrite_path(token.get("skin_path"))

            for item, field in _iter_stage_asset_fields(runtime):
                item[field] = rewrite_path(item[field])

    data["version"] = LATEST_PROJECT_VERSION
    return data


def _replace_asset_uris_with_paths(project_data: dict[str, Any], asset_id_to_path: dict[str, str]) -> dict[str, Any]:
    data = copy.deepcopy(project_data)

    def resolve_uri(value: Any) -> Any:
        if not isinstance(value, str):
            return value
        asset_id = _asset_id_from_uri(value)
        if asset_id is None:
            return value
        return asset_id_to_path.get(asset_id, value)

    assets = data.get("assets", {})
    if isinstance(assets, dict):
        for category in ("images", "audio", "tokens"):
            category_paths = assets.get(category)
            if isinstance(category_paths, list):
                assets[category] = [resolve_uri(path) for path in category_paths]

    timeline = data.get("timeline", [])
    if isinstance(timeline, list):
        for clip in timeline:
            if not isinstance(clip, dict):
                continue
            clip["path"] = resolve_uri(clip.get("path"))
            clip["map_path"] = resolve_uri(clip.get("map_path"))
            clip["battle_music_path"] = resolve_uri(clip.get("battle_music_path"))

            tokens = clip.get("tokens")
            if isinstance(tokens, list):
                for token in tokens:
                    if isinstance(token, dict):
                        token["path"] = resolve_uri(token.get("path"))
                        token["skin_path"] = resolve_uri(token.get("skin_path"))

            if clip.get("track") == "Battle":
                for item, field in _iter_stage_asset_fields(clip):
                    item[field] = resolve_uri(item[field])

    profiles = data.get("token_profiles", {})
    if isinstance(profiles, dict):
        rewritten_profiles: dict[str, Any] = {}
        for token_path, profile in profiles.items():
            rewritten_profiles[resolve_uri(token_path)] = profile
        data["token_profiles"] = rewritten_profiles

    encounter_runtime = data.get("encounter_runtime", {})
    if isinstance(encounter_runtime, dict):
        for runtime in encounter_runtime.values():
            if not isinstance(runtime, dict):
                continue
            runtime["map_path"] = resolve_uri(runtime.get("map_path"))
            runtime["battle_music_path"] = resolve_uri(runtime.get("battle_music_path"))
            tokens = runtime.get("tokens")
            if isinstance(tokens, list):
                for token in tokens:
                    if isinstance(token, dict):
                        token["path"] = resolve_uri(token.get("path"))
                        token["skin_path"] = resolve_uri(token.get("skin_path"))

            for item, field in _iter_stage_asset_fields(runtime):
                item[field] = resolve_uri(item[field])

    return data


def save_project_package(
    file_path: str,
    project_data: dict[str, Any],
    *,
    enforce_size_limits: bool = True,
) -> None:
    referenced_paths = _iter_referenced_asset_paths(project_data)

    path_to_asset_id: dict[str, str] = {}
    asset_index: dict[str, dict[str, str]] = {}

    ordered_paths = sorted(referenced_paths)
    asset_counter = 0
    for source_path in ordered_paths:
        if not os.path.exists(source_path):
            # Keep unresolved paths in manifest as-is so users can still diagnose issues.
            continue

        asset_id = f"a{asset_counter:04d}"
        asset_counter += 1

        _, extension = os.path.splitext(source_path)
        extension = extension.lower()
        relative_name = f"assets/{asset_id}{extension}"

        path_to_asset_id[source_path] = asset_id
        asset_index[asset_id] = {
            "filename": relative_name,
            "original_name": os.path.basename(source_path),
            "original_path": source_path,
        }

    manifest_data = _replace_paths_with_asset_uris(project_data, path_to_asset_id)
    manifest_data["package_format"] = PACKAGE_FORMAT
    manifest_data["asset_index"] = asset_index
    manifest_bytes = json.dumps(manifest_data, indent=2).encode("utf-8")

    if enforce_size_limits:
        if len(manifest_bytes) > MAX_MANIFEST_BYTES:
            raise PackageSizeLimitError(
                "Project package manifest exceeds the maximum size limit."
            )
        total_asset_bytes = 0
        for source_path in path_to_asset_id:
            asset_size = os.path.getsize(source_path)
            if asset_size > MAX_EXTRACTED_ASSET_BYTES:
                raise PackageSizeLimitError(
                    f"Asset '{os.path.basename(source_path)}' exceeds the single-asset package size limit."
                )
            total_asset_bytes += asset_size
            if total_asset_bytes > MAX_TOTAL_EXTRACTED_BYTES:
                raise PackageSizeLimitError(
                    "Project package assets exceed the total package size limit."
                )

    # Build beside the destination so a failed archive write cannot damage an
    # existing campaign and replacement stays on the same filesystem.
    directory = os.path.dirname(os.path.abspath(file_path))
    with tempfile.NamedTemporaryFile(dir=directory, prefix=".dcp-", delete=False) as temporary:
        temporary_path = temporary.name
    try:
        with zipfile.ZipFile(temporary_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(PACKAGE_MANIFEST_NAME, manifest_bytes)
            written_asset_bytes = 0
            for source_path, asset_id in path_to_asset_id.items():
                target_info = asset_index[asset_id]
                _, asset_ext = os.path.splitext(target_info["filename"])
                compress_type = (
                    zipfile.ZIP_STORED
                    if asset_ext.lower() in PRECOMPRESSED_ASSET_EXTENSIONS
                    else zipfile.ZIP_DEFLATED
                )
                archive.write(source_path, target_info["filename"], compress_type=compress_type)
                if enforce_size_limits:
                    written_size = archive.getinfo(target_info["filename"]).file_size
                    if written_size > MAX_EXTRACTED_ASSET_BYTES:
                        raise PackageSizeLimitError(
                            f"Asset '{os.path.basename(source_path)}' exceeds the single-asset package size limit."
                        )
                    written_asset_bytes += written_size
                    if written_asset_bytes > MAX_TOTAL_EXTRACTED_BYTES:
                        raise PackageSizeLimitError(
                            "Project package assets exceed the total package size limit."
                        )
        os.replace(temporary_path, file_path)
    finally:
        if os.path.exists(temporary_path):
            os.unlink(temporary_path)


def load_project_file(
    file_path: str,
    *,
    enforce_size_limits: bool = True,
) -> LoadedProject:
    if not zipfile.is_zipfile(file_path):
        with open(file_path, "r", encoding="utf-8") as handle:
            legacy_data = json.load(handle)
        return LoadedProject(project_data=legacy_data, extracted_dir=None)

    extracted_dir = tempfile.mkdtemp(prefix="dcp_project_")
    load_succeeded = False
    try:
        with zipfile.ZipFile(file_path, "r") as archive:
            project_data = _extract_package(
                archive,
                extracted_dir,
                enforce_size_limits=enforce_size_limits,
            )
        load_succeeded = True
        return LoadedProject(project_data=project_data, extracted_dir=extracted_dir)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid project package JSON content: {exc}") from exc
    except zipfile.BadZipFile as exc:
        raise RuntimeError(f"Could not open project package '{os.path.basename(file_path)}': {exc}") from exc
    except OSError as exc:
        raise RuntimeError(f"Failed to load project package '{os.path.basename(file_path)}': {exc}") from exc
    finally:
        if not load_succeeded:
            _cleanup_extracted_dir(extracted_dir)

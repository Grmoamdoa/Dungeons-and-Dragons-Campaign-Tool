"""Core self-update checker, verifier, and platform handoff helpers.

This module intentionally has zero PyQt dependencies so it can be tested
independently and used from background worker threads.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import json
import os
from pathlib import Path, PurePosixPath
import platform
import plistlib
import re
import secrets
import shlex
import shutil
import ssl
import stat
import subprocess
import sys
import tempfile
import time
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
import urllib.request
import zipfile

from core.version import (
    APP_BUNDLE_NAME,
    APP_VERSION,
    GITHUB_LATEST_RELEASE_API_URL,
    GITHUB_OWNER,
    GITHUB_REPO,
    GITHUB_RELEASES_URL,
    UPDATE_MANIFEST_URL,
)

EXPECTED_MACOS_BUNDLE_ID = "com.dndcampaigntool.presenter"
INNO_SETUP_APP_ID = "{7D819BD3-F92A-43FC-BC64-9A8A9F0F4F7A}"
INNO_UNINSTALL_SUBKEY = (
    rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{INNO_SETUP_APP_ID}_is1"
)

MAX_MANIFEST_BYTES = 1024 * 1024  # 1 MiB
MAX_PACKAGE_BYTES = 512 * 1024 * 1024  # 512 MiB
MAX_ZIP_ENTRIES = 25000
MAX_ZIP_UNCOMPRESSED_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB
DOWNLOAD_CHUNK_BYTES = 64 * 1024  # 64 KiB
DEFAULT_NETWORK_TIMEOUT_SECONDS = 20.0
DOWNLOAD_TIMEOUT_SECONDS = 60.0
DOWNLOAD_OVERALL_DEADLINE_SECONDS = 15 * 60.0
UPDATE_TEMP_ROOT_NAME = "dnd_campaign_presenter_updates"

_GITHUB_ASSET_REDIRECT_HOSTS = frozenset(
    {
        "objects.githubusercontent.com",
        "release-assets.githubusercontent.com",
    }
)
_REPO_RELEASES_PREFIX = f"/{GITHUB_OWNER.lower()}/{GITHUB_REPO.lower()}/releases/"
_REPO_API_LATEST_PATH = f"/repos/{GITHUB_OWNER.lower()}/{GITHUB_REPO.lower()}/releases/latest"

_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_VERSION_RE = re.compile(
    r"^[vV]?(?P<major>\d+)\.(?P<minor>\d+)(?:\.(?P<patch>\d+))?"
    r"(?:-(?P<prerelease>[0-9A-Za-z.-]+))?"
    r"(?:\+[0-9A-Za-z.-]+)?$"
)


class UpdateError(Exception):
    """Base error for update operations."""


class UpdateNetworkError(UpdateError):
    """Raised when network requests fail."""


class UpdateManifestError(UpdateError):
    """Raised when the remote release manifest is invalid."""


class UpdateVerificationError(UpdateError):
    """Raised when a downloaded update fails integrity or bundle checks."""


class UpdateCancelledError(UpdateError):
    """Raised when the user cancels a download."""


class UpdateInstallError(UpdateError):
    """Raised when staging or launching the updater handoff fails."""


@dataclass(frozen=True)
class ReleaseAsset:
    url: str
    sha256: str
    kind: str
    size: int | None = None


@dataclass(frozen=True)
class UpdateInfo:
    current_version: str
    latest_version: str
    is_update_available: bool
    notes: str
    release_url: str
    published_at: str
    target: str
    asset: ReleaseAsset | None
    manual_only_reason: str | None = None


@dataclass(frozen=True)
class InstallContext:
    is_frozen: bool
    platform_target: str
    can_self_update: bool
    requires_elevation: bool
    install_path: Path | None
    reason: str | None = None
    install_scope: str | None = None  # "currentuser" | "allusers" on Windows
    is_already_elevated: bool = False


@dataclass(frozen=True)
class PreparedUpdate:
    version: str
    kind: str
    downloaded_path: Path
    staging_dir: Path
    extracted_app_path: Path | None = None


def parse_version(version_str: str) -> tuple[tuple[int, int, int], int, tuple[tuple[int, int | str], ...]]:
    """Parse a semantic version string into a comparable tuple.

    Precedence follows SemVer 2.0:
      1.2.4 < 1.2.5-alpha.1 < 1.2.5-beta.1 < 1.2.5-rc.2 < 1.2.5
    """
    cleaned = (version_str or "").strip()
    match = _VERSION_RE.match(cleaned)
    if not match:
        raise ValueError(f"Unsupported version format: {version_str!r}")

    major = int(match.group("major"))
    minor = int(match.group("minor"))
    patch = int(match.group("patch") or 0)
    prerelease = match.group("prerelease")

    if not prerelease:
        return ((major, minor, patch), 1, ())

    parts: list[tuple[int, int | str]] = []
    for identifier in prerelease.split("."):
        if identifier.isdigit():
            parts.append((0, int(identifier)))
        else:
            parts.append((1, identifier.lower()))
    return ((major, minor, patch), 0, tuple(parts))


def is_newer_version(candidate: str, current: str) -> bool:
    """Return True if *candidate* is strictly newer than *current*."""
    return parse_version(candidate) > parse_version(current)


def normalize_version_str(version_str: str) -> str:
    cleaned = (version_str or "").strip()
    if cleaned.startswith(("v", "V")):
        cleaned = cleaned[1:]
    return cleaned


def get_platform_target(
    platform_name: str | None = None,
    machine_name: str | None = None,
) -> str:
    """Map OS + CPU architecture to a manifest target key."""
    plat = (platform_name or sys.platform).lower()
    arch = (machine_name or platform.machine()).lower()

    if plat == "darwin":
        if arch in ("arm64", "aarch64"):
            return "darwin-arm64"
        if arch in ("x86_64", "amd64"):
            return "darwin-x64"
        return f"darwin-{arch or 'unknown'}"

    if plat.startswith("win"):
        if arch in ("amd64", "x86_64"):
            return "win-x64"
        if arch in ("arm64", "aarch64"):
            return "win-arm64"
        return f"win-{arch or 'unknown'}"

    return f"{plat}-{arch or 'unknown'}"


def get_default_manifest_url(*, is_frozen: bool | None = None) -> str:
    """Return the manifest URL.

    Environment overrides are ignored in frozen production builds so an
    environment variable cannot redirect the updater away from this repository.
    """
    frozen = bool(getattr(sys, "frozen", False)) if is_frozen is None else bool(is_frozen)
    if not frozen:
        override = os.environ.get("DND_UPDATER_MANIFEST_URL", "").strip()
        if override:
            return override
    return UPDATE_MANIFEST_URL


def create_ssl_context() -> ssl.SSLContext:
    """Build an SSLContext using certifi's CA bundle when available."""
    try:
        import certifi  # type: ignore[import-untyped]

        cafile = certifi.where()
        if cafile and os.path.isfile(cafile):
            return ssl.create_default_context(cafile=cafile)
    except Exception:
        pass
    return ssl.create_default_context()


def _is_repo_github_release_url(host: str, path: str) -> bool:
    norm_host = host.lower().rstrip(".")
    norm_path = path.lower()
    if norm_host == "github.com":
        return norm_path == _REPO_RELEASES_PREFIX.rstrip("/") or norm_path.startswith(
            _REPO_RELEASES_PREFIX
        )
    return False


def _is_repo_github_api_url(host: str, path: str) -> bool:
    return host.lower().rstrip(".") == "api.github.com" and path.lower() == _REPO_API_LATEST_PATH


def _validate_url(
    url: str,
    *,
    purpose: str = "entry",  # "entry" | "redirect" | "api" | "release_page"
    allowed_extra_hosts: set[str] | None = None,
    allow_insecure_localhost: bool = False,
) -> str:
    parsed = urlparse((url or "").strip())
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower().rstrip(".")
    path = parsed.path or "/"
    if not host:
        raise UpdateManifestError(f"Invalid URL (missing host): {url!r}")

    if scheme == "https":
        pass
    elif scheme == "http" and allow_insecure_localhost and host in ("127.0.0.1", "localhost", "::1"):
        pass
    else:
        raise UpdateManifestError(f"Blocked non-HTTPS update URL: {url!r}")

    extra_hosts = {h.lower().rstrip(".") for h in (allowed_extra_hosts or set()) if h}
    if host in extra_hosts:
        return url

    if purpose == "api":
        if _is_repo_github_api_url(host, path):
            return url
        raise UpdateManifestError(f"Blocked untrusted GitHub API URL: {url!r}")

    if purpose in ("entry", "release_page"):
        if _is_repo_github_release_url(host, path):
            return url
        raise UpdateManifestError(
            f"Blocked update URL outside repository releases ({GITHUB_OWNER}/{GITHUB_REPO}): {url!r}"
        )

    if purpose == "redirect":
        if _is_repo_github_release_url(host, path) or host in _GITHUB_ASSET_REDIRECT_HOSTS:
            return url
        raise UpdateManifestError(f"Blocked untrusted update redirect target: {url!r}")

    raise UpdateManifestError(f"Unknown URL validation purpose: {purpose!r}")


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def __init__(
        self,
        *,
        allowed_extra_hosts: set[str] | None = None,
        allow_insecure_localhost: bool = False,
    ) -> None:
        super().__init__()
        self._allowed_extra_hosts = allowed_extra_hosts
        self._allow_insecure_localhost = allow_insecure_localhost

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_url(
            newurl,
            purpose="redirect",
            allowed_extra_hosts=self._allowed_extra_hosts,
            allow_insecure_localhost=self._allow_insecure_localhost,
        )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _build_url_opener(
    *,
    allowed_extra_hosts: set[str] | None = None,
    allow_insecure_localhost: bool = False,
) -> urllib.request.OpenerDirector:
    ssl_context = create_ssl_context()
    handlers: list[Any] = [
        _SafeRedirectHandler(
            allowed_extra_hosts=allowed_extra_hosts,
            allow_insecure_localhost=allow_insecure_localhost,
        ),
        urllib.request.HTTPSHandler(context=ssl_context),
    ]
    return urllib.request.build_opener(*handlers)


def _fetch_json(
    url: str,
    *,
    purpose: str = "entry",
    timeout: float = DEFAULT_NETWORK_TIMEOUT_SECONDS,
    allowed_extra_hosts: set[str] | None = None,
    allow_insecure_localhost: bool = False,
) -> dict[str, Any]:
    _validate_url(
        url,
        purpose=purpose,
        allowed_extra_hosts=allowed_extra_hosts,
        allow_insecure_localhost=allow_insecure_localhost,
    )
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"DND-Campaign-Presenter/{APP_VERSION}",
            "Accept": "application/json",
        },
    )
    opener = _build_url_opener(
        allowed_extra_hosts=allowed_extra_hosts,
        allow_insecure_localhost=allow_insecure_localhost,
    )
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read(MAX_MANIFEST_BYTES + 1)
    except HTTPError:
        raise
    except (URLError, TimeoutError, OSError) as exc:
        raise UpdateNetworkError(f"Could not reach update server: {exc}") from exc

    if len(raw) > MAX_MANIFEST_BYTES:
        raise UpdateManifestError("Update manifest exceeded maximum allowed size.")

    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise UpdateManifestError(f"Update manifest is not valid JSON: {exc}") from exc

    if not isinstance(data, dict):
        raise UpdateManifestError("Update manifest root must be a JSON object.")
    return data


def _expected_kind_for_target(target: str) -> str | None:
    if target.startswith("darwin-"):
        return "macos_app_zip"
    if target.startswith("win-"):
        return "windows_inno_setup"
    return None


def _parse_manifest_payload(
    payload: dict[str, Any],
    *,
    current_version: str,
    target: str,
    allowed_extra_hosts: set[str] | None = None,
    allow_insecure_localhost: bool = False,
) -> UpdateInfo:
    raw_version = payload.get("version")
    if not isinstance(raw_version, str) or not raw_version.strip():
        raise UpdateManifestError("Manifest is missing a valid 'version' field.")
    latest_version = normalize_version_str(raw_version)

    try:
        update_available = is_newer_version(latest_version, current_version)
    except ValueError as exc:
        raise UpdateManifestError(f"Invalid version in update manifest: {exc}") from exc

    notes = payload.get("notes")
    if not isinstance(notes, str):
        notes = ""

    published_at = payload.get("published_at")
    if not isinstance(published_at, str):
        published_at = ""

    release_url = payload.get("release_url")
    if not isinstance(release_url, str) or not release_url.strip():
        release_url = f"{GITHUB_RELEASES_URL}/tag/v{latest_version}"
    else:
        _validate_url(
            release_url,
            purpose="release_page",
            allowed_extra_hosts=allowed_extra_hosts,
            allow_insecure_localhost=allow_insecure_localhost,
        )

    targets = payload.get("targets")
    asset: ReleaseAsset | None = None
    manual_only_reason: str | None = None

    if not isinstance(targets, dict):
        manual_only_reason = "This release manifest does not list platform download packages."
    else:
        resolved_target_key = target
        target_entry = targets.get(target)
        # Windows on Arm runs x64 Inno Setup installers (ArchitecturesAllowed=x64compatible)
        if target_entry is None and target == "win-arm64" and "win-x64" in targets:
            resolved_target_key = "win-x64"
            target_entry = targets.get("win-x64")

        if target_entry is None:
            manual_only_reason = (
                f"No one-click package was published for platform '{target}'. "
                "You can still check the GitHub Releases page."
            )
        elif not isinstance(target_entry, dict):
            raise UpdateManifestError(f"Invalid target metadata for '{resolved_target_key}'.")
        else:
            asset_url = target_entry.get("url")
            sha256 = target_entry.get("sha256")
            kind = target_entry.get("kind")
            size_val = target_entry.get("size")

            if not isinstance(asset_url, str) or not asset_url.strip():
                raise UpdateManifestError(
                    f"Missing download URL for target '{resolved_target_key}'."
                )
            _validate_url(
                asset_url,
                purpose="entry",
                allowed_extra_hosts=allowed_extra_hosts,
                allow_insecure_localhost=allow_insecure_localhost,
            )

            if not isinstance(sha256, str) or not _SHA256_RE.match(sha256.strip()):
                raise UpdateManifestError(
                    f"Missing or malformed SHA-256 checksum for target '{resolved_target_key}'."
                )

            expected_kind = _expected_kind_for_target(resolved_target_key)
            if kind not in ("macos_app_zip", "windows_inno_setup") or (
                expected_kind is not None and kind != expected_kind
            ):
                raise UpdateManifestError(
                    f"Package kind '{kind}' is invalid for target '{resolved_target_key}'."
                )

            parsed_size: int | None = None
            if size_val is not None:
                if (
                    isinstance(size_val, bool)
                    or not isinstance(size_val, int)
                    or size_val <= 0
                    or size_val > MAX_PACKAGE_BYTES
                ):
                    raise UpdateManifestError(
                        f"Invalid package size for target '{resolved_target_key}'."
                    )
                parsed_size = size_val

            asset = ReleaseAsset(
                url=asset_url.strip(),
                sha256=sha256.strip().lower(),
                kind=kind,
                size=parsed_size,
            )

    return UpdateInfo(
        current_version=normalize_version_str(current_version),
        latest_version=latest_version,
        is_update_available=update_available,
        notes=notes.strip(),
        release_url=release_url.strip(),
        published_at=published_at.strip(),
        target=target,
        asset=asset,
        manual_only_reason=manual_only_reason,
    )


def _check_github_api_fallback(
    *,
    current_version: str,
    target: str,
    api_url: str,
    timeout: float,
    allowed_extra_hosts: set[str] | None = None,
    allow_insecure_localhost: bool = False,
) -> UpdateInfo:
    try:
        payload = _fetch_json(
            api_url,
            purpose="api",
            timeout=timeout,
            allowed_extra_hosts=allowed_extra_hosts,
            allow_insecure_localhost=allow_insecure_localhost,
        )
    except HTTPError as exc:
        if exc.code == 404:
            return UpdateInfo(
                current_version=normalize_version_str(current_version),
                latest_version=normalize_version_str(current_version),
                is_update_available=False,
                notes="",
                release_url=GITHUB_RELEASES_URL,
                published_at="",
                target=target,
                asset=None,
                manual_only_reason="No GitHub releases have been published yet.",
            )
        raise UpdateNetworkError(f"GitHub API returned HTTP {exc.code}.") from exc

    tag_name = payload.get("tag_name")
    if not isinstance(tag_name, str) or not tag_name.strip():
        raise UpdateManifestError("GitHub release response is missing 'tag_name'.")

    latest_version = normalize_version_str(tag_name)
    try:
        update_available = is_newer_version(latest_version, current_version)
    except ValueError as exc:
        raise UpdateManifestError(f"Unsupported GitHub release tag {tag_name!r}: {exc}") from exc

    html_url = payload.get("html_url")
    if not isinstance(html_url, str) or not html_url.strip():
        html_url = f"{GITHUB_RELEASES_URL}/tag/{tag_name}"
    else:
        _validate_url(
            html_url,
            purpose="release_page",
            allowed_extra_hosts=allowed_extra_hosts,
            allow_insecure_localhost=allow_insecure_localhost,
        )

    body = payload.get("body")
    published_at = payload.get("published_at")
    return UpdateInfo(
        current_version=normalize_version_str(current_version),
        latest_version=latest_version,
        is_update_available=update_available,
        notes=body.strip() if isinstance(body, str) else "",
        release_url=html_url.strip(),
        published_at=published_at.strip() if isinstance(published_at, str) else "",
        target=target,
        asset=None,
        manual_only_reason=(
            "This release does not include an automatic update manifest (latest.json). "
            "Download it from the GitHub Releases page."
        ),
    )


def check_for_updates(
    *,
    current_version: str = APP_VERSION,
    manifest_url: str | None = None,
    github_api_url: str = GITHUB_LATEST_RELEASE_API_URL,
    target: str | None = None,
    timeout: float = DEFAULT_NETWORK_TIMEOUT_SECONDS,
    allow_insecure_localhost: bool = False,
) -> UpdateInfo:
    """Check for a newer release using latest.json (with GitHub API 404 fallback)."""
    resolved_manifest_url = (manifest_url or get_default_manifest_url()).strip()
    resolved_target = target or get_platform_target()

    allowed_extra_hosts: set[str] = set()
    if resolved_manifest_url != UPDATE_MANIFEST_URL:
        manifest_host = urlparse(resolved_manifest_url).hostname
        if manifest_host:
            allowed_extra_hosts.add(manifest_host)

    try:
        payload = _fetch_json(
            resolved_manifest_url,
            purpose="entry",
            timeout=timeout,
            allowed_extra_hosts=allowed_extra_hosts,
            allow_insecure_localhost=allow_insecure_localhost,
        )
        return _parse_manifest_payload(
            payload,
            current_version=current_version,
            target=resolved_target,
            allowed_extra_hosts=allowed_extra_hosts,
            allow_insecure_localhost=allow_insecure_localhost,
        )
    except HTTPError as exc:
        if exc.code == 404 and github_api_url:
            return _check_github_api_fallback(
                current_version=current_version,
                target=resolved_target,
                api_url=github_api_url,
                timeout=timeout,
                allowed_extra_hosts=allowed_extra_hosts,
                allow_insecure_localhost=allow_insecure_localhost,
            )
        raise UpdateNetworkError(f"Update check failed with HTTP {exc.code}.") from exc


def _normalize_windows_path_for_compare(path: str | Path) -> str:
    try:
        resolved = Path(path).resolve()
    except OSError:
        resolved = Path(path)
    return os.path.normcase(os.path.normpath(str(resolved))).rstrip("\\/")


def _lookup_windows_inno_installs() -> list[tuple[str, Path]]:
    """Return registered Inno Setup installations as (scope, install_dir) pairs."""
    if sys.platform != "win32":
        return []
    try:
        import winreg  # type: ignore[import-not-found]
    except ImportError:
        return []

    results: list[tuple[str, Path]] = []
    roots = (
        ("currentuser", winreg.HKEY_CURRENT_USER),
        ("allusers", winreg.HKEY_LOCAL_MACHINE),
    )
    views = (0, getattr(winreg, "KEY_WOW64_64KEY", 0), getattr(winreg, "KEY_WOW64_32KEY", 0))
    seen: set[tuple[str, str]] = set()

    for scope, hive in roots:
        for view in views:
            try:
                with winreg.OpenKey(hive, INNO_UNINSTALL_SUBKEY, 0, winreg.KEY_READ | view) as key:
                    install_loc, _ = winreg.QueryValueEx(key, "InstallLocation")
            except OSError:
                continue
            if not isinstance(install_loc, str) or not install_loc.strip():
                continue
            norm = _normalize_windows_path_for_compare(install_loc)
            if (scope, norm) not in seen:
                seen.add((scope, norm))
                results.append((scope, Path(install_loc.strip())))
    return results


def _is_windows_admin() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def detect_install_context(
    *,
    is_frozen: bool | None = None,
    executable_path: str | Path | None = None,
    platform_name: str | None = None,
    machine_name: str | None = None,
    windows_install_lookup: Callable[[], list[tuple[str, Path]]] | None = None,
    is_windows_admin: bool | None = None,
) -> InstallContext:
    """Inspect how the app is currently running to see if self-update is supported."""
    frozen = bool(getattr(sys, "frozen", False)) if is_frozen is None else bool(is_frozen)
    plat = (platform_name or sys.platform).lower()
    target = get_platform_target(platform_name=plat, machine_name=machine_name)

    if not frozen:
        return InstallContext(
            is_frozen=False,
            platform_target=target,
            can_self_update=False,
            requires_elevation=False,
            install_path=None,
            reason=(
                "You are running from a source checkout. "
                "Update with git pull, or install a packaged release for one-click updates."
            ),
        )

    exe = Path(executable_path or sys.executable).resolve()

    if plat == "darwin":
        app_bundle = find_enclosing_macos_app(exe)
        if app_bundle is None:
            return InstallContext(
                is_frozen=True,
                platform_target=target,
                can_self_update=False,
                requires_elevation=False,
                install_path=exe.parent,
                reason="Could not locate the enclosing macOS .app bundle.",
            )

        app_parts = app_bundle.parts
        is_translocated = "AppTranslocation" in app_parts
        is_volume_mount = len(app_parts) >= 2 and app_parts[1] == "Volumes"
        if is_translocated or is_volume_mount:
            return InstallContext(
                is_frozen=True,
                platform_target=target,
                can_self_update=False,
                requires_elevation=False,
                install_path=app_bundle,
                reason=(
                    f"The app is running from a temporary or read-only location ({app_bundle.parent}). "
                    f"Move '{APP_BUNDLE_NAME}.app' into Applications first to enable one-click updates."
                ),
            )

        writable = os.access(app_bundle.parent, os.W_OK) and os.access(app_bundle, os.W_OK)
        if not writable:
            return InstallContext(
                is_frozen=True,
                platform_target=target,
                can_self_update=False,
                requires_elevation=True,
                install_path=app_bundle,
                reason=(
                    f"The install folder ({app_bundle.parent}) is not writable by your user account. "
                    "Download the latest macOS DMG from the GitHub Releases page to update manually."
                ),
            )

        return InstallContext(
            is_frozen=True,
            platform_target=target,
            can_self_update=True,
            requires_elevation=False,
            install_path=app_bundle,
            reason=None,
        )

    if plat.startswith("win"):
        install_dir = exe.parent
        lookup = windows_install_lookup or _lookup_windows_inno_installs
        registered_installs = lookup()
        norm_running = _normalize_windows_path_for_compare(install_dir)

        matched_scope: str | None = None
        for scope, registered_dir in registered_installs:
            if _normalize_windows_path_for_compare(registered_dir) == norm_running:
                matched_scope = scope
                break

        if matched_scope is None:
            return InstallContext(
                is_frozen=True,
                platform_target=target,
                can_self_update=False,
                requires_elevation=False,
                install_path=install_dir,
                reason=(
                    "This copy does not match an installed Windows package (it may be a portable "
                    "or moved folder). Download the Windows installer from GitHub Releases to update."
                ),
            )

        elevated = _is_windows_admin() if is_windows_admin is None else bool(is_windows_admin)
        return InstallContext(
            is_frozen=True,
            platform_target=target,
            can_self_update=True,
            requires_elevation=(matched_scope == "allusers" and not elevated),
            install_path=install_dir,
            reason=None,
            install_scope=matched_scope,
            is_already_elevated=elevated,
        )

    return InstallContext(
        is_frozen=True,
        platform_target=target,
        can_self_update=False,
        requires_elevation=False,
        install_path=exe.parent,
        reason=f"One-click self-update is not supported on platform '{target}'.",
    )


def find_enclosing_macos_app(executable_path: Path) -> Path | None:
    """Walk parent directories of *executable_path* to find the enclosing .app bundle."""
    for candidate in (executable_path, *executable_path.parents):
        if candidate.suffix.lower() == ".app":
            return candidate
    return None


def _get_update_temp_root(base_dir: Path | None = None) -> Path:
    root = base_dir or (Path(tempfile.gettempdir()) / UPDATE_TEMP_ROOT_NAME)
    root.mkdir(parents=True, exist_ok=True)
    return root


def _create_staging_dir(version: str, base_dir: Path | None = None) -> Path:
    root = _get_update_temp_root(base_dir)
    safe_ver = re.sub(r"[^0-9A-Za-z._-]", "_", version)
    staging = root / f"update-{safe_ver}-{secrets.token_hex(6)}"
    staging.mkdir(parents=True, exist_ok=False)
    return staging


def _fixed_staging_filename(asset: ReleaseAsset) -> str:
    if asset.kind == "macos_app_zip":
        return "update-macos.zip"
    if asset.kind == "windows_inno_setup":
        return "update-windows-setup.exe"
    raise UpdateInstallError(f"Unsupported update package kind: {asset.kind!r}")


def download_and_verify_update(
    update_info: UpdateInfo,
    *,
    progress_callback: Callable[[int, int | None], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    staging_root: Path | None = None,
    timeout: float = DOWNLOAD_TIMEOUT_SECONDS,
    overall_deadline_seconds: float = DOWNLOAD_OVERALL_DEADLINE_SECONDS,
    allowed_extra_hosts: set[str] | None = None,
    allow_insecure_localhost: bool = False,
) -> PreparedUpdate:
    """Download the release asset for *update_info* and verify its SHA-256 checksum."""
    asset = update_info.asset
    if asset is None:
        raise UpdateInstallError("This release does not include a downloadable self-update package.")

    extra_hosts = set(allowed_extra_hosts or set())
    if not getattr(sys, "frozen", False):
        custom_manifest_url = os.environ.get("DND_UPDATER_MANIFEST_URL", "").strip()
        if custom_manifest_url:
            custom_host = urlparse(custom_manifest_url).hostname
            if custom_host:
                extra_hosts.add(custom_host)

    _validate_url(
        asset.url,
        purpose="entry",
        allowed_extra_hosts=extra_hosts,
        allow_insecure_localhost=allow_insecure_localhost,
    )

    max_allowed_bytes = asset.size if asset.size is not None else MAX_PACKAGE_BYTES
    if max_allowed_bytes <= 0 or max_allowed_bytes > MAX_PACKAGE_BYTES:
        raise UpdateVerificationError("Update package exceeds maximum allowed download size.")

    staging_dir = _create_staging_dir(update_info.latest_version, base_dir=staging_root)
    filename = _fixed_staging_filename(asset)
    dest_path = staging_dir / filename
    part_path = staging_dir / f"{filename}.part"

    req = urllib.request.Request(
        asset.url,
        headers={"User-Agent": f"DND-Campaign-Presenter/{APP_VERSION}"},
    )
    opener = _build_url_opener(
        allowed_extra_hosts=extra_hosts,
        allow_insecure_localhost=allow_insecure_localhost,
    )

    hasher = hashlib.sha256()
    downloaded = 0
    deadline = time.monotonic() + overall_deadline_seconds
    try:
        with opener.open(req, timeout=timeout) as resp:
            content_length_header = resp.headers.get("Content-Length")
            total_bytes: int | None = asset.size
            if content_length_header and content_length_header.isdigit():
                header_size = int(content_length_header)
                if header_size > max_allowed_bytes:
                    raise UpdateVerificationError(
                        f"Update response Content-Length ({header_size} bytes) exceeds limit ({max_allowed_bytes} bytes)."
                    )
                if total_bytes is None:
                    total_bytes = header_size

            if progress_callback:
                progress_callback(0, total_bytes)

            with open(part_path, "wb") as handle:
                while True:
                    if cancel_check and cancel_check():
                        raise UpdateCancelledError("Update download cancelled.")
                    if time.monotonic() > deadline:
                        raise UpdateNetworkError("Update download timed out before completing.")
                    chunk = resp.read(DOWNLOAD_CHUNK_BYTES)
                    if not chunk:
                        break
                    if downloaded + len(chunk) > max_allowed_bytes:
                        raise UpdateVerificationError(
                            f"Downloaded update exceeded expected size limit ({max_allowed_bytes} bytes)."
                        )
                    handle.write(chunk)
                    hasher.update(chunk)
                    downloaded += len(chunk)
                    if progress_callback:
                        progress_callback(downloaded, total_bytes)

        if cancel_check and cancel_check():
            raise UpdateCancelledError("Update download cancelled.")

        if asset.size is not None and downloaded != asset.size:
            raise UpdateVerificationError(
                f"Downloaded file size mismatch: expected {asset.size} bytes, got {downloaded} bytes."
            )

        actual_sha256 = hasher.hexdigest().lower()
        if not hmac.compare_digest(actual_sha256, asset.sha256.lower()):
            raise UpdateVerificationError(
                "Downloaded update failed SHA-256 integrity verification and was discarded."
            )

        part_path.replace(dest_path)

        extracted_app: Path | None = None
        if asset.kind == "macos_app_zip":
            if cancel_check and cancel_check():
                raise UpdateCancelledError("Update download cancelled.")
            extracted_app = _extract_and_validate_macos_app(
                dest_path,
                staging_dir,
                expected_version=update_info.latest_version,
            )

        if cancel_check and cancel_check():
            raise UpdateCancelledError("Update download cancelled.")

        return PreparedUpdate(
            version=update_info.latest_version,
            kind=asset.kind,
            downloaded_path=dest_path,
            staging_dir=staging_dir,
            extracted_app_path=extracted_app,
        )
    except Exception:
        shutil.rmtree(staging_dir, ignore_errors=True)
        raise


def _preflight_macos_zip(zip_path: Path) -> str:
    """Validate archive structure, bounds, paths, and symlinks before extraction."""
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            infos = zf.infolist()
            if not infos:
                raise UpdateVerificationError("Update ZIP archive is empty.")
            if len(infos) > MAX_ZIP_ENTRIES:
                raise UpdateVerificationError(
                    f"Update ZIP archive has too many entries ({len(infos)} > {MAX_ZIP_ENTRIES})."
                )

            total_uncompressed = 0
            top_level_apps: set[str] = set()

            for info in infos:
                total_uncompressed += max(0, int(info.file_size))
                if total_uncompressed > MAX_ZIP_UNCOMPRESSED_BYTES:
                    raise UpdateVerificationError(
                        "Update ZIP uncompressed size exceeds safety limit."
                    )

                raw_name = info.filename
                if "\\" in raw_name or raw_name.startswith("/"):
                    raise UpdateVerificationError(
                        f"Update archive contains unsafe absolute/backslash path: {raw_name!r}"
                    )

                posix = PurePosixPath(raw_name)
                if any(part == ".." for part in posix.parts):
                    raise UpdateVerificationError(
                        f"Update archive contains path traversal entry: {raw_name!r}"
                    )

                if not posix.parts:
                    continue
                top = posix.parts[0]
                if top == "__MACOSX":
                    continue
                if not top.lower().endswith(".app"):
                    raise UpdateVerificationError(
                        f"Unexpected non-.app top-level entry in macOS update archive: {top!r}"
                    )
                top_level_apps.add(top)

                # Inspect symlink targets inside archive to prevent symlink escapes.
                unix_mode = (info.external_attr >> 16) & 0o170000
                if unix_mode == stat.S_IFLNK:
                    link_target = zf.read(info).decode("utf-8", errors="strict")
                    if link_target.startswith("/"):
                        raise UpdateVerificationError(
                            f"Update archive contains absolute symlink: {raw_name!r} -> {link_target!r}"
                        )
                    # Resolve relative to entry's parent inside the virtual archive root
                    combined = os.path.normpath(
                        os.path.join(str(posix.parent), link_target)
                    )
                    if combined == ".." or combined.startswith("../") or not (
                        combined == top or combined.startswith(f"{top}/")
                    ):
                        raise UpdateVerificationError(
                            f"Update archive symlink escapes app bundle: {raw_name!r} -> {link_target!r}"
                        )

            if len(top_level_apps) != 1:
                raise UpdateVerificationError(
                    f"Expected exactly 1 .app bundle in update archive, found {len(top_level_apps)}."
                )
            return next(iter(top_level_apps))
    except zipfile.BadZipFile as exc:
        raise UpdateVerificationError(f"Update archive is not a valid ZIP file: {exc}") from exc


def _extract_and_validate_macos_app(
    zip_path: Path,
    staging_dir: Path,
    *,
    expected_version: str | None = None,
) -> Path:
    expected_app_name = _preflight_macos_zip(zip_path)

    extract_dir = staging_dir / "extracted"
    extract_dir.mkdir(parents=True, exist_ok=True)

    ditto_bin = shutil.which("ditto")
    if sys.platform == "darwin" and ditto_bin:
        result = subprocess.run(
            [ditto_bin, "-x", "-k", str(zip_path), str(extract_dir)],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise UpdateVerificationError(
                f"Failed to extract macOS update archive: {result.stderr.strip() or result.stdout.strip()}"
            )
    else:
        extract_root = extract_dir.resolve()
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(extract_root)

    extract_root = extract_dir.resolve()
    app_candidate = extract_root / expected_app_name
    if not app_candidate.is_dir() or app_candidate.is_symlink():
        raise UpdateVerificationError(
            f"Expected app bundle '{expected_app_name}' not found after extraction."
        )

    app_bundle = app_candidate.resolve()
    if not app_bundle.is_relative_to(extract_root):
        raise UpdateVerificationError("Extracted .app bundle resolved outside staging directory.")

    info_plist_path = app_bundle / "Contents" / "Info.plist"
    if not info_plist_path.is_file() or info_plist_path.is_symlink():
        raise UpdateVerificationError("Extracted .app bundle is missing Contents/Info.plist.")

    try:
        with open(info_plist_path, "rb") as plist_handle:
            plist_data = plistlib.load(plist_handle)
    except Exception as exc:
        raise UpdateVerificationError(f"Could not read Info.plist from update bundle: {exc}") from exc

    bundle_id = plist_data.get("CFBundleIdentifier")
    if bundle_id != EXPECTED_MACOS_BUNDLE_ID:
        raise UpdateVerificationError(
            f"Unexpected macOS bundle identifier {bundle_id!r} (expected {EXPECTED_MACOS_BUNDLE_ID!r})."
        )

    if expected_version:
        bundle_version = plist_data.get("CFBundleShortVersionString")
        if not isinstance(bundle_version, str) or normalize_version_str(
            bundle_version
        ) != normalize_version_str(expected_version):
            raise UpdateVerificationError(
                f"Update bundle version {bundle_version!r} does not match expected version {expected_version!r}."
            )

    executable_name = plist_data.get("CFBundleExecutable")
    if not isinstance(executable_name, str) or not executable_name.strip():
        raise UpdateVerificationError("Update bundle Info.plist is missing CFBundleExecutable.")

    bundle_exec = (app_bundle / "Contents" / "MacOS" / executable_name).resolve()
    if (
        not bundle_exec.is_relative_to(app_bundle)
        or not bundle_exec.is_file()
        or bundle_exec.is_symlink()
    ):
        raise UpdateVerificationError(
            f"Update bundle executable is missing: Contents/MacOS/{executable_name}"
        )

    return app_bundle


def build_macos_swap_script(
    *,
    staged_app: Path,
    target_app: Path,
    token: str | None = None,
) -> str:
    """Build a crash-safe, same-volume macOS bundle swap script (no elevation, no xattr removal)."""
    suffix = token or secrets.token_hex(4)
    parent_dir = target_app.parent
    new_app = parent_dir / f".{target_app.stem}.new.{suffix}.app"
    backup_app = parent_dir / f".{target_app.stem}.backup.{suffix}.app"
    lock_dir = parent_dir / f".{target_app.stem}.update.lock"

    q_staged = shlex.quote(str(staged_app))
    q_target = shlex.quote(str(target_app))
    q_new = shlex.quote(str(new_app))
    q_backup = shlex.quote(str(backup_app))
    q_lock = shlex.quote(str(lock_dir))

    return "\n".join(
        [
            "#!/bin/sh",
            "set -eu",
            f"STAGED_APP={q_staged}",
            f"TARGET_APP={q_target}",
            f"NEW_APP={q_new}",
            f"BACKUP_APP={q_backup}",
            f"LOCK_DIR={q_lock}",
            'if [ ! -d "$STAGED_APP" ] || [ ! -f "$STAGED_APP/Contents/Info.plist" ]; then',
            '  echo "Staged app bundle not found or incomplete: $STAGED_APP" >&2',
            "  exit 1",
            "fi",
            'if ! mkdir "$LOCK_DIR" 2>/dev/null; then',
            '  echo "Another update is already in progress for $TARGET_APP" >&2',
            "  exit 1",
            "fi",
            "cleanup() {",
            '  rm -rf "$NEW_APP" 2>/dev/null || true',
            '  rmdir "$LOCK_DIR" 2>/dev/null || true',
            "}",
            "trap cleanup EXIT",
            "# Stage a full copy on the destination volume first so the final swap is same-directory rename(2).",
            'rm -rf "$NEW_APP"',
            'if command -v ditto >/dev/null 2>&1; then',
            '  ditto "$STAGED_APP" "$NEW_APP"',
            "else",
            '  cp -pRP "$STAGED_APP" "$NEW_APP"',
            "fi",
            'if [ ! -f "$NEW_APP/Contents/Info.plist" ]; then',
            '  echo "Destination volume staging verification failed." >&2',
            "  exit 1",
            "fi",
            'if [ -e "$TARGET_APP" ]; then',
            '  mv "$TARGET_APP" "$BACKUP_APP"',
            "fi",
            'if ! mv "$NEW_APP" "$TARGET_APP"; then',
            '  rm -rf "$TARGET_APP" 2>/dev/null || true',
            '  if [ -e "$BACKUP_APP" ]; then',
            '    mv "$BACKUP_APP" "$TARGET_APP" || true',
            "  fi",
            "  exit 1",
            "fi",
            'rm -rf "$BACKUP_APP"',
            "",
        ]
    )


def build_macos_launcher_script(
    *,
    old_pid: int,
    target_app: Path,
    swap_script: Path,
    staging_dir: Path,
    relaunch_app: bool = True,
) -> str:
    """Build the detached macOS updater script that waits for exit, swaps, and relaunches."""
    q_target = shlex.quote(str(target_app))
    q_swap = shlex.quote(str(swap_script))
    q_staging = shlex.quote(str(staging_dir))

    lines = [
        "#!/bin/sh",
        "set -eu",
        f"OLD_PID={int(old_pid)}",
        f"TARGET_APP={q_target}",
        f"SWAP_SCRIPT={q_swap}",
        f"STAGING_DIR={q_staging}",
        "WAIT_COUNT=0",
        'while kill -0 "$OLD_PID" 2>/dev/null; do',
        "  WAIT_COUNT=$((WAIT_COUNT + 1))",
        '  if [ "$WAIT_COUNT" -ge 150 ]; then',
        '    echo "Timed out waiting for application process $OLD_PID to exit." >&2',
        "    exit 1",
        "  fi",
        "  sleep 0.2",
        "done",
        '"$SWAP_SCRIPT"',
    ]

    if relaunch_app:
        lines.append('open -n "$TARGET_APP" || open "$TARGET_APP"')

    lines.append('rm -rf "$STAGING_DIR" || true')
    lines.append("")
    return "\n".join(lines)


def build_windows_updater_script() -> str:
    """Build a parameterized PowerShell updater script for Windows Inno Setup upgrades.

    Paths and options are passed as CLI parameters (not interpolated into source),
    and the script is written with a UTF-8 BOM for Windows PowerShell 5.1 safety.
    """
    return "\n".join(
        [
            "param(",
            "  [Parameter(Mandatory=$true)][int]$OldPid,",
            "  [Parameter(Mandatory=$true)][string]$InstallerPath,",
            "  [Parameter(Mandatory=$true)][string]$StagingDir,",
            "  [Parameter(Mandatory=$true)][string]$LogPath,",
            "  [Parameter(Mandatory=$true)][string]$InstallDir,",
            "  [Parameter(Mandatory=$true)][ValidateSet('currentuser','allusers')][string]$InstallScope,",
            "  [switch]$Relaunch",
            ")",
            "$ErrorActionPreference = 'Stop'",
            "function Write-UpdateLog([string]$Message) {",
            "  $stamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'",
            "  Add-Content -LiteralPath $LogPath -Value \"[$stamp] $Message\" -Encoding UTF8",
            "}",
            "Write-UpdateLog \"Starting update handoff (OldPid=$OldPid, Scope=$InstallScope, Dir=$InstallDir)\"",
            "$deadline = (Get-Date).AddSeconds(30)",
            "while ($true) {",
            "  $proc = Get-Process -Id $OldPid -ErrorAction SilentlyContinue",
            "  if ($null -eq $proc) { break }",
            "  if ((Get-Date) -ge $deadline) {",
            "    Write-UpdateLog \"ERROR: Timed out waiting for PID $OldPid to exit. Aborting update.\"",
            "    exit 2",
            "  }",
            "  Start-Sleep -Milliseconds 250",
            "}",
            "Start-Sleep -Milliseconds 400",
            "$scopeArg = if ($InstallScope -eq 'allusers') { '/ALLUSERS' } else { '/CURRENTUSER' }",
            "$installerArgs = @(",
            "  '/SP-',",
            "  '/SILENT',",
            "  '/SUPPRESSMSGBOXES',",
            "  '/CLOSEAPPLICATIONS',",
            "  '/NORESTART',",
            "  $scopeArg,",
            "  (\"/DIR=\" + $InstallDir)",
            ")",
            "if ($Relaunch) { $installerArgs += '/RELAUNCH=1' }",
            "try {",
            "  Write-UpdateLog \"Launching Inno Setup installer: $InstallerPath\"",
            "  $setupProc = Start-Process -FilePath $InstallerPath -ArgumentList $installerArgs -PassThru -Wait",
            "  $exitCode = if ($null -ne $setupProc) { $setupProc.ExitCode } else { -1 }",
            "  Write-UpdateLog \"Inno Setup exited with code $exitCode\"",
            "  if ($exitCode -ne 0) {",
            "    exit $exitCode",
            "  }",
            "  Start-Sleep -Seconds 2",
            "  Remove-Item -LiteralPath $StagingDir -Recurse -Force -ErrorAction SilentlyContinue",
            "} catch {",
            "  Write-UpdateLog (\"ERROR: \" + $_.Exception.Message)",
            "  exit 1",
            "}",
            "",
        ]
    )


def get_windows_powershell_executable() -> str:
    system_root = os.environ.get("SystemRoot", r"C:\Windows")
    return str(
        Path(system_root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    )


def build_windows_powershell_command(
    *,
    script_path: Path,
    old_pid: int,
    installer_path: Path,
    staging_dir: Path,
    log_path: Path,
    install_dir: Path,
    install_scope: str,
    relaunch_app: bool,
) -> list[str]:
    cmd = [
        get_windows_powershell_executable(),
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-WindowStyle",
        "Hidden",
        "-File",
        str(script_path),
        "-OldPid",
        str(int(old_pid)),
        "-InstallerPath",
        str(installer_path),
        "-StagingDir",
        str(staging_dir),
        "-LogPath",
        str(log_path),
        "-InstallDir",
        str(install_dir),
        "-InstallScope",
        install_scope,
    ]
    if relaunch_app:
        cmd.append("-Relaunch")
    return cmd


def launch_prepared_update(
    prepared: PreparedUpdate,
    context: InstallContext,
    *,
    current_pid: int | None = None,
    relaunch_app: bool = True,
) -> Path:
    """Spawn the detached platform updater helper and return the persistent log path.

    The caller should exit the application immediately after this succeeds.
    """
    if not context.can_self_update or context.install_path is None:
        raise UpdateInstallError(context.reason or "Self-update is not available in this environment.")

    pid = os.getpid() if current_pid is None else int(current_pid)
    # Persist logs outside staging_dir so diagnostics survive cleanup or failure.
    log_path = prepared.staging_dir.parent / f"updater-{prepared.version}-{secrets.token_hex(3)}.log"

    if prepared.kind == "macos_app_zip":
        if prepared.extracted_app_path is None or not prepared.extracted_app_path.is_dir():
            raise UpdateInstallError("Extracted macOS .app bundle is missing.")

        swap_script_path = prepared.staging_dir / "swap_app.sh"
        swap_script_path.write_text(
            build_macos_swap_script(
                staged_app=prepared.extracted_app_path,
                target_app=context.install_path,
            ),
            encoding="utf-8",
        )
        os.chmod(swap_script_path, 0o700)

        launcher_script_path = prepared.staging_dir / "apply_update.sh"
        launcher_script_path.write_text(
            build_macos_launcher_script(
                old_pid=pid,
                target_app=context.install_path,
                swap_script=swap_script_path,
                staging_dir=prepared.staging_dir,
                relaunch_app=relaunch_app,
            ),
            encoding="utf-8",
        )
        os.chmod(launcher_script_path, 0o700)

        with open(log_path, "wb") as log_handle:
            subprocess.Popen(
                ["/bin/sh", str(launcher_script_path)],
                stdin=subprocess.DEVNULL,
                stdout=log_handle,
                stderr=log_handle,
                start_new_session=True,
                close_fds=True,
            )
        return log_path

    if prepared.kind == "windows_inno_setup":
        if not prepared.downloaded_path.is_file():
            raise UpdateInstallError("Downloaded Windows installer is missing.")
        if context.install_scope not in ("currentuser", "allusers"):
            raise UpdateInstallError("Could not determine verified Windows installation scope.")

        script_path = prepared.staging_dir / "apply_update.ps1"
        # UTF-8 with BOM is required for Windows PowerShell 5.1 to decode UTF-8 reliably.
        script_path.write_text(build_windows_updater_script(), encoding="utf-8-sig")

        # Inno's runasoriginaluser cannot de-elevate if the caller is already elevated.
        effective_relaunch = bool(relaunch_app and not context.is_already_elevated)

        cmd = build_windows_powershell_command(
            script_path=script_path,
            old_pid=pid,
            installer_path=prepared.downloaded_path,
            staging_dir=prepared.staging_dir,
            log_path=log_path,
            install_dir=context.install_path,
            install_scope=context.install_scope,
            relaunch_app=effective_relaunch,
        )

        creation_flags = 0
        if sys.platform == "win32":
            creation_flags = (
                getattr(subprocess, "DETACHED_PROCESS", 0)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                | getattr(subprocess, "CREATE_NO_WINDOW", 0)
            )

        with open(log_path, "ab") as log_handle:
            subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=log_handle,
                stderr=log_handle,
                creationflags=creation_flags,
                close_fds=True,
            )
        return log_path

    raise UpdateInstallError(f"Unsupported update package kind: {prepared.kind!r}")


def cleanup_stale_update_dirs(
    *,
    base_dir: Path | None = None,
    max_age_seconds: int = 24 * 60 * 60,
) -> None:
    """Best-effort cleanup of old temporary update staging folders and logs."""
    root = base_dir or (Path(tempfile.gettempdir()) / UPDATE_TEMP_ROOT_NAME)
    if not root.is_dir():
        return
    cutoff = time.time() - max_age_seconds
    for child in root.iterdir():
        try:
            if child.stat().st_mtime < cutoff:
                if child.is_dir():
                    shutil.rmtree(child, ignore_errors=True)
                else:
                    child.unlink(missing_ok=True)
        except OSError:
            continue

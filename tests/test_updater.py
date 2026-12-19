"""Unit and integration tests for the self-updater and release manifest tooling."""

from __future__ import annotations

import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import plistlib
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
import zipfile

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.updater import (  # noqa: E402
    EXPECTED_MACOS_BUNDLE_ID,
    InstallContext,
    PreparedUpdate,
    ReleaseAsset,
    UpdateCancelledError,
    UpdateInfo,
    UpdateManifestError,
    UpdateVerificationError,
    build_macos_swap_script,
    build_windows_powershell_command,
    build_windows_updater_script,
    check_for_updates,
    detect_install_context,
    download_and_verify_update,
    get_default_manifest_url,
    get_platform_target,
    is_newer_version,
    launch_prepared_update,
    parse_version,
)
from core.version import APP_VERSION, UPDATE_MANIFEST_URL, read_app_version  # noqa: E402


def _load_manifest_generator_main():
    script_path = PROJECT_ROOT / "packaging" / "generate_update_manifest.py"
    spec = importlib.util.spec_from_file_location("generate_update_manifest", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.main


generate_manifest_main = _load_manifest_generator_main()


def _make_fake_macos_app_bundle(
    parent_dir: Path,
    *,
    app_name: str = "DND Campaign Presenter.app",
    bundle_id: str = EXPECTED_MACOS_BUNDLE_ID,
    version: str = "1.2.5",
    marker_text: str = "new-version",
) -> Path:
    app_dir = parent_dir / app_name
    macos_dir = app_dir / "Contents" / "MacOS"
    macos_dir.mkdir(parents=True, exist_ok=True)

    exe_name = "DND Campaign Presenter"
    exe_path = macos_dir / exe_name
    exe_path.write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
    os.chmod(exe_path, 0o755)

    (app_dir / "Contents" / "marker.txt").write_text(marker_text, encoding="utf-8")

    plist_data = {
        "CFBundleName": "DND Campaign Presenter",
        "CFBundleDisplayName": "DND Campaign Presenter",
        "CFBundleIdentifier": bundle_id,
        "CFBundleExecutable": exe_name,
        "CFBundleShortVersionString": version,
        "CFBundleVersion": version,
    }
    with open(app_dir / "Contents" / "Info.plist", "wb") as handle:
        plistlib.dump(plist_data, handle)

    return app_dir


def _zip_directory(source_dir: Path, zip_path: Path) -> None:
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(source_dir.rglob("*")):
            arcname = path.relative_to(source_dir.parent)
            if path.is_dir():
                continue
            zf.write(path, arcname=str(arcname))


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().lower()


class _LocalUpdateServer:
    def __init__(self, routes: dict[str, tuple[int, bytes, str]]) -> None:
        self.routes = routes
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.base_url = ""

    def __enter__(self) -> "_LocalUpdateServer":
        routes = self.routes

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                entry = routes.get(self.path)
                if entry is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                status, body, content_type = entry
                if status in (301, 302, 307, 308):
                    self.send_response(status)
                    self.send_header("Location", content_type)
                    self.end_headers()
                    return
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):  # noqa: A002
                return

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = self._server.server_address[1]
        self.base_url = f"http://127.0.0.1:{port}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=2)


class VersionAndTargetTests(unittest.TestCase):
    def test_root_version_matches_app_version(self) -> None:
        file_version = (PROJECT_ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(read_app_version(), file_version)
        self.assertEqual(APP_VERSION, file_version)

    def test_semver_comparison(self) -> None:
        self.assertTrue(is_newer_version("1.2.5", "1.2.4"))
        self.assertTrue(is_newer_version("v1.3.0", "1.2.9"))
        self.assertTrue(is_newer_version("1.2.5", "1.2.5-rc.1"))
        self.assertTrue(is_newer_version("1.2.5-rc.10", "1.2.5-rc.2"))
        self.assertFalse(is_newer_version("1.2.4", "1.2.4"))
        self.assertFalse(is_newer_version("1.2.3", "1.2.4"))
        self.assertFalse(is_newer_version("1.2.5-beta.1", "1.2.5"))
        with self.assertRaises(ValueError):
            parse_version("not-a-version")

    def test_platform_target_mapping(self) -> None:
        self.assertEqual(get_platform_target("darwin", "arm64"), "darwin-arm64")
        self.assertEqual(get_platform_target("darwin", "x86_64"), "darwin-x64")
        self.assertEqual(get_platform_target("win32", "AMD64"), "win-x64")
        self.assertEqual(get_platform_target("win32", "ARM64"), "win-arm64")

    def test_frozen_build_ignores_manifest_env_override(self) -> None:
        with mock.patch.dict(os.environ, {"DND_UPDATER_MANIFEST_URL": "https://evil.example/latest.json"}):
            self.assertEqual(get_default_manifest_url(is_frozen=True), UPDATE_MANIFEST_URL)
            self.assertEqual(
                get_default_manifest_url(is_frozen=False),
                "https://evil.example/latest.json",
            )


class ManifestAndDownloadTests(unittest.TestCase):
    def test_check_and_download_verified_macos_zip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            app_dir = _make_fake_macos_app_bundle(tmp_path / "build", version="1.2.5")
            zip_path = tmp_path / "DND-Campaign-Presenter-1.2.5-macOS.zip"
            _zip_directory(app_dir, zip_path)
            zip_bytes = zip_path.read_bytes()
            zip_sha = _sha256_file(zip_path)

            routes: dict[str, tuple[int, bytes, str]] = {}
            with _LocalUpdateServer(routes) as srv:
                manifest = {
                    "schema_version": 1,
                    "version": "1.2.5",
                    "published_at": "2026-12-03T12:00:00Z",
                    "release_url": f"{srv.base_url}/releases/v1.2.5",
                    "notes": "- Added one-click self updates",
                    "targets": {
                        "darwin-arm64": {
                            "url": f"{srv.base_url}/assets/{zip_path.name}",
                            "sha256": zip_sha,
                            "size": len(zip_bytes),
                            "kind": "macos_app_zip",
                        }
                    },
                }
                routes["/latest.json"] = (
                    200,
                    json.dumps(manifest).encode("utf-8"),
                    "application/json",
                )
                routes[f"/assets/{zip_path.name}"] = (
                    200,
                    zip_bytes,
                    "application/zip",
                )

                info = check_for_updates(
                    current_version="1.2.4",
                    manifest_url=f"{srv.base_url}/latest.json",
                    target="darwin-arm64",
                    allow_insecure_localhost=True,
                )
                self.assertTrue(info.is_update_available)
                self.assertEqual(info.latest_version, "1.2.5")
                self.assertIsNotNone(info.asset)

                progress_events: list[tuple[int, int | None]] = []
                prepared = download_and_verify_update(
                    info,
                    progress_callback=lambda d, t: progress_events.append((d, t)),
                    staging_root=tmp_path / "staging",
                    allowed_extra_hosts={"127.0.0.1"},
                    allow_insecure_localhost=True,
                )
                self.assertTrue(progress_events)
                self.assertEqual(progress_events[-1][0], len(zip_bytes))
                self.assertEqual(prepared.downloaded_path.name, "update-macos.zip")
                self.assertTrue(prepared.downloaded_path.is_file())
                self.assertIsNotNone(prepared.extracted_app_path)
                assert prepared.extracted_app_path is not None
                self.assertTrue(
                    (prepared.extracted_app_path / "Contents" / "Info.plist").is_file()
                )

    def test_windows_arm64_falls_back_to_win_x64_asset(self) -> None:
        routes: dict[str, tuple[int, bytes, str]] = {}
        with _LocalUpdateServer(routes) as srv:
            manifest = {
                "schema_version": 1,
                "version": "1.2.5",
                "notes": "Arm64 compatible",
                "targets": {
                    "win-x64": {
                        "url": f"{srv.base_url}/setup.exe",
                        "sha256": "a" * 64,
                        "size": 100,
                        "kind": "windows_inno_setup",
                    }
                },
            }
            routes["/latest.json"] = (
                200,
                json.dumps(manifest).encode("utf-8"),
                "application/json",
            )
            info = check_for_updates(
                current_version="1.2.4",
                manifest_url=f"{srv.base_url}/latest.json",
                target="win-arm64",
                allow_insecure_localhost=True,
            )
            self.assertIsNotNone(info.asset)
            assert info.asset is not None
            self.assertEqual(info.asset.kind, "windows_inno_setup")

    def test_mismatched_target_and_kind_is_rejected(self) -> None:
        routes: dict[str, tuple[int, bytes, str]] = {}
        with _LocalUpdateServer(routes) as srv:
            manifest = {
                "schema_version": 1,
                "version": "1.2.5",
                "notes": "",
                "targets": {
                    "darwin-arm64": {
                        "url": f"{srv.base_url}/setup.exe",
                        "sha256": "a" * 64,
                        "size": 100,
                        "kind": "windows_inno_setup",
                    }
                },
            }
            routes["/latest.json"] = (
                200,
                json.dumps(manifest).encode("utf-8"),
                "application/json",
            )
            with self.assertRaises(UpdateManifestError):
                check_for_updates(
                    current_version="1.2.4",
                    manifest_url=f"{srv.base_url}/latest.json",
                    target="darwin-arm64",
                    allow_insecure_localhost=True,
                )

    def test_sha256_mismatch_and_oversized_response_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            payload = b"corrupted installer bytes"
            routes: dict[str, tuple[int, bytes, str]] = {}
            with _LocalUpdateServer(routes) as srv:
                routes["/setup.exe"] = (200, payload, "application/octet-stream")
                info = UpdateInfo(
                    current_version="1.2.4",
                    latest_version="1.2.5",
                    is_update_available=True,
                    notes="",
                    release_url="https://github.com/Grmoamdoa/Dungeons-and-Dragons-Campaign-Tool/releases/tag/v1.2.5",
                    published_at="",
                    target="win-x64",
                    asset=ReleaseAsset(
                        url=f"{srv.base_url}/setup.exe",
                        sha256="0" * 64,
                        kind="windows_inno_setup",
                        size=len(payload),
                    ),
                )
                staging_root = tmp_path / "staging"
                with self.assertRaises(UpdateVerificationError):
                    download_and_verify_update(
                        info,
                        staging_root=staging_root,
                        allowed_extra_hosts={"127.0.0.1"},
                        allow_insecure_localhost=True,
                    )
                self.assertEqual(list(staging_root.iterdir()), [])

                # Declared size smaller than server payload must reject before writing excess
                oversized_info = UpdateInfo(
                    current_version="1.2.4",
                    latest_version="1.2.5",
                    is_update_available=True,
                    notes="",
                    release_url="https://github.com/Grmoamdoa/Dungeons-and-Dragons-Campaign-Tool/releases/tag/v1.2.5",
                    published_at="",
                    target="win-x64",
                    asset=ReleaseAsset(
                        url=f"{srv.base_url}/setup.exe",
                        sha256=hashlib.sha256(payload).hexdigest(),
                        kind="windows_inno_setup",
                        size=5,
                    ),
                )
                with self.assertRaises(UpdateVerificationError):
                    download_and_verify_update(
                        oversized_info,
                        staging_root=staging_root,
                        allowed_extra_hosts={"127.0.0.1"},
                        allow_insecure_localhost=True,
                    )
                self.assertEqual(list(staging_root.iterdir()), [])

    def test_macos_zip_preflight_blocks_traversal_symlink_escape_and_version_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)

            # 1) Path traversal entry
            trav_zip = tmp_path / "trav.zip"
            with zipfile.ZipFile(trav_zip, "w") as zf:
                zf.writestr("../escape.txt", "boom")

            # 2) Symlink escaping the .app bundle
            sym_zip = tmp_path / "sym.zip"
            with zipfile.ZipFile(sym_zip, "w") as zf:
                zi = zipfile.ZipInfo("DND Campaign Presenter.app/Contents/bad_link")
                zi.create_system = 3  # Unix
                zi.external_attr = (stat.S_IFLNK | 0o777) << 16
                zf.writestr(zi, "../../../etc/passwd")

            # 3) Version mismatch inside Info.plist
            wrong_ver_app = _make_fake_macos_app_bundle(tmp_path / "wrong_ver", version="1.2.4")
            wrong_ver_zip = tmp_path / "wrong_ver.zip"
            _zip_directory(wrong_ver_app, wrong_ver_zip)

            # 4) Wrong bundle ID
            wrong_id_app = _make_fake_macos_app_bundle(
                tmp_path / "wrong_id",
                bundle_id="com.evil.impostor",
                version="1.2.5",
            )
            wrong_id_zip = tmp_path / "wrong_id.zip"
            _zip_directory(wrong_id_app, wrong_id_zip)

            for bad_zip in (trav_zip, sym_zip, wrong_ver_zip, wrong_id_zip):
                data = bad_zip.read_bytes()
                routes: dict[str, tuple[int, bytes, str]] = {}
                with _LocalUpdateServer(routes) as srv:
                    routes["/pkg.zip"] = (200, data, "application/zip")
                    info = UpdateInfo(
                        current_version="1.2.4",
                        latest_version="1.2.5",
                        is_update_available=True,
                        notes="",
                        release_url="https://github.com/Grmoamdoa/Dungeons-and-Dragons-Campaign-Tool/releases/tag/v1.2.5",
                        published_at="",
                        target="darwin-arm64",
                        asset=ReleaseAsset(
                            url=f"{srv.base_url}/pkg.zip",
                            sha256=hashlib.sha256(data).hexdigest(),
                            kind="macos_app_zip",
                            size=len(data),
                        ),
                    )
                    with self.assertRaises(UpdateVerificationError, msg=f"Failed to reject {bad_zip.name}"):
                        download_and_verify_update(
                            info,
                            staging_root=tmp_path / "staging",
                            allowed_extra_hosts={"127.0.0.1"},
                            allow_insecure_localhost=True,
                        )

    def test_download_cancellation_cleans_up(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            payload = b"A" * (256 * 1024)
            routes: dict[str, tuple[int, bytes, str]] = {}
            with _LocalUpdateServer(routes) as srv:
                routes["/big.exe"] = (200, payload, "application/octet-stream")
                info = UpdateInfo(
                    current_version="1.2.4",
                    latest_version="1.2.5",
                    is_update_available=True,
                    notes="",
                    release_url="https://github.com/Grmoamdoa/Dungeons-and-Dragons-Campaign-Tool/releases/tag/v1.2.5",
                    published_at="",
                    target="win-x64",
                    asset=ReleaseAsset(
                        url=f"{srv.base_url}/big.exe",
                        sha256=hashlib.sha256(payload).hexdigest(),
                        kind="windows_inno_setup",
                        size=len(payload),
                    ),
                )
                staging_root = tmp_path / "staging"
                with self.assertRaises(UpdateCancelledError):
                    download_and_verify_update(
                        info,
                        cancel_check=lambda: True,
                        staging_root=staging_root,
                        allowed_extra_hosts={"127.0.0.1"},
                        allow_insecure_localhost=True,
                    )
                self.assertEqual(list(staging_root.iterdir()), [])

    def test_untrusted_host_other_github_repo_and_bad_redirect_are_blocked(self) -> None:
        routes: dict[str, tuple[int, bytes, str]] = {}
        with _LocalUpdateServer(routes) as srv:
            # 1) Unrelated third-party host
            manifest_evil = {
                "schema_version": 1,
                "version": "1.2.5",
                "notes": "",
                "targets": {
                    "win-x64": {
                        "url": "https://evil.example.com/setup.exe",
                        "sha256": "a" * 64,
                        "kind": "windows_inno_setup",
                    }
                },
            }
            routes["/evil.json"] = (200, json.dumps(manifest_evil).encode("utf-8"), "application/json")
            with self.assertRaises(UpdateManifestError):
                check_for_updates(
                    current_version="1.2.4",
                    manifest_url=f"{srv.base_url}/evil.json",
                    target="win-x64",
                    allow_insecure_localhost=True,
                )

            # 2) Unrelated GitHub repository
            manifest_other_repo = {
                "schema_version": 1,
                "version": "1.2.5",
                "notes": "",
                "targets": {
                    "win-x64": {
                        "url": "https://github.com/Attacker/OtherRepo/releases/download/v1.2.5/setup.exe",
                        "sha256": "a" * 64,
                        "kind": "windows_inno_setup",
                    }
                },
            }
            routes["/other_repo.json"] = (
                200,
                json.dumps(manifest_other_repo).encode("utf-8"),
                "application/json",
            )
            with self.assertRaises(UpdateManifestError):
                check_for_updates(
                    current_version="1.2.4",
                    manifest_url=f"{srv.base_url}/other_repo.json",
                    target="win-x64",
                    allow_insecure_localhost=True,
                )

            # 3) Untrusted 302 redirect during download
            routes["/redirect.exe"] = (302, b"", "https://evil.example.com/setup.exe")
            info = UpdateInfo(
                current_version="1.2.4",
                latest_version="1.2.5",
                is_update_available=True,
                notes="",
                release_url="https://github.com/Grmoamdoa/Dungeons-and-Dragons-Campaign-Tool/releases/tag/v1.2.5",
                published_at="",
                target="win-x64",
                asset=ReleaseAsset(
                    url=f"{srv.base_url}/redirect.exe",
                    sha256="a" * 64,
                    kind="windows_inno_setup",
                    size=10,
                ),
            )
            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaises(UpdateManifestError):
                    download_and_verify_update(
                        info,
                        staging_root=Path(tmp) / "staging",
                        allowed_extra_hosts={"127.0.0.1"},
                        allow_insecure_localhost=True,
                    )

    def test_404_manifest_falls_back_to_manual_github_api_check(self) -> None:
        routes: dict[str, tuple[int, bytes, str]] = {}
        with _LocalUpdateServer(routes) as srv:
            routes["/api/latest"] = (
                200,
                json.dumps(
                    {
                        "tag_name": "v1.3.0",
                        "html_url": "https://github.com/Grmoamdoa/Dungeons-and-Dragons-Campaign-Tool/releases/tag/v1.3.0",
                        "body": "Legacy release without latest.json",
                        "published_at": "2026-12-03T00:00:00Z",
                    }
                ).encode("utf-8"),
                "application/json",
            )
            info = check_for_updates(
                current_version="1.2.4",
                manifest_url=f"{srv.base_url}/latest.json",
                github_api_url=f"{srv.base_url}/api/latest",
                target="darwin-arm64",
                allow_insecure_localhost=True,
            )
            self.assertTrue(info.is_update_available)
            self.assertEqual(info.latest_version, "1.3.0")
            self.assertIsNone(info.asset)
            self.assertIn("latest.json", info.manual_only_reason or "")


class InstallContextAndHandoffTests(unittest.TestCase):
    def test_macos_install_context_detection(self) -> None:
        source_ctx = detect_install_context(is_frozen=False)
        self.assertFalse(source_ctx.can_self_update)

        dmg_ctx = detect_install_context(
            is_frozen=True,
            executable_path="/Volumes/DND Campaign Presenter/DND Campaign Presenter.app/Contents/MacOS/DND Campaign Presenter",
            platform_name="darwin",
            machine_name="arm64",
        )
        self.assertFalse(dmg_ctx.can_self_update)
        self.assertIn("Applications", dmg_ctx.reason or "")

        translocated_ctx = detect_install_context(
            is_frozen=True,
            executable_path="/private/var/folders/xx/T/AppTranslocation/ABC/d/DND Campaign Presenter.app/Contents/MacOS/DND Campaign Presenter",
            platform_name="darwin",
            machine_name="arm64",
        )
        self.assertFalse(translocated_ctx.can_self_update)

        with tempfile.TemporaryDirectory() as tmp:
            app_dir = _make_fake_macos_app_bundle(Path(tmp), version="1.2.4")
            exe_path = app_dir / "Contents" / "MacOS" / "DND Campaign Presenter"
            macos_ctx = detect_install_context(
                is_frozen=True,
                executable_path=exe_path,
                platform_name="darwin",
                machine_name="arm64",
            )
            self.assertTrue(macos_ctx.can_self_update)
            self.assertFalse(macos_ctx.requires_elevation)
            self.assertEqual(macos_ctx.install_path, app_dir.resolve())

            # Non-writable macOS install must fall back to manual download (no root escalation)
            with mock.patch("os.access", return_value=False):
                readonly_ctx = detect_install_context(
                    is_frozen=True,
                    executable_path=exe_path,
                    platform_name="darwin",
                    machine_name="arm64",
                )
                self.assertFalse(readonly_ctx.can_self_update)
                self.assertTrue(readonly_ctx.requires_elevation)

    def test_windows_install_context_and_scope_matching(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            user_dir = Path(tmp) / "LocalApp" / "DND Campaign Presenter"
            machine_dir = Path(tmp) / "ProgramFiles" / "DND Campaign Presenter"
            portable_dir = Path(tmp) / "Portable" / "DND Campaign Presenter"
            for d in (user_dir, machine_dir, portable_dir):
                d.mkdir(parents=True, exist_ok=True)

            lookup = lambda: [
                ("currentuser", user_dir),
                ("allusers", machine_dir),
            ]

            ctx_user = detect_install_context(
                is_frozen=True,
                executable_path=user_dir / "DND Campaign Presenter.exe",
                platform_name="win32",
                machine_name="AMD64",
                windows_install_lookup=lookup,
                is_windows_admin=False,
            )
            self.assertTrue(ctx_user.can_self_update)
            self.assertEqual(ctx_user.install_scope, "currentuser")
            self.assertFalse(ctx_user.requires_elevation)

            ctx_machine = detect_install_context(
                is_frozen=True,
                executable_path=machine_dir / "DND Campaign Presenter.exe",
                platform_name="win32",
                machine_name="AMD64",
                windows_install_lookup=lookup,
                is_windows_admin=False,
            )
            self.assertTrue(ctx_machine.can_self_update)
            self.assertEqual(ctx_machine.install_scope, "allusers")
            self.assertTrue(ctx_machine.requires_elevation)

            ctx_portable = detect_install_context(
                is_frozen=True,
                executable_path=portable_dir / "DND Campaign Presenter.exe",
                platform_name="win32",
                machine_name="AMD64",
                windows_install_lookup=lookup,
                is_windows_admin=False,
            )
            self.assertFalse(ctx_portable.can_self_update)

    @unittest.skipUnless(sys.platform == "darwin", "macOS shell swap test runs on macOS")
    def test_macos_live_swap_waits_for_pid_and_replaces_bundle(self) -> None:
        with tempfile.TemporaryDirectory(prefix="dnd space test ") as tmp:
            tmp_path = Path(tmp)
            apps_dir = tmp_path / "Applications"
            apps_dir.mkdir()
            target_app = _make_fake_macos_app_bundle(
                apps_dir,
                version="1.2.4",
                marker_text="old-1.2.4",
            )

            staging_dir = tmp_path / "staging"
            staging_dir.mkdir()
            staged_app = _make_fake_macos_app_bundle(
                staging_dir / "extracted",
                version="1.2.5",
                marker_text="new-1.2.5",
            )

            dummy_zip = staging_dir / "update-macos.zip"
            dummy_zip.write_bytes(b"zip")

            dummy_proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.4)"])
            try:
                prepared = PreparedUpdate(
                    version="1.2.5",
                    kind="macos_app_zip",
                    downloaded_path=dummy_zip,
                    staging_dir=staging_dir,
                    extracted_app_path=staged_app,
                )
                context = InstallContext(
                    is_frozen=True,
                    platform_target="darwin-arm64",
                    can_self_update=True,
                    requires_elevation=False,
                    install_path=target_app,
                )
                log_path = launch_prepared_update(
                    prepared,
                    context,
                    current_pid=dummy_proc.pid,
                    relaunch_app=False,
                )
                self.assertEqual(log_path.parent, staging_dir.parent)

                # While dummy_proc is still alive, old version should still be in place
                self.assertEqual(
                    (target_app / "Contents" / "marker.txt").read_text(encoding="utf-8"),
                    "old-1.2.4",
                )
                dummy_proc.wait(timeout=5)
            finally:
                if dummy_proc.poll() is None:
                    dummy_proc.kill()

            deadline = time.time() + 10.0
            while time.time() < deadline:
                marker_file = target_app / "Contents" / "marker.txt"
                if marker_file.is_file() and marker_file.read_text(encoding="utf-8") == "new-1.2.5":
                    if not staging_dir.exists():
                        break
                time.sleep(0.1)

            self.assertEqual(
                (target_app / "Contents" / "marker.txt").read_text(encoding="utf-8"),
                "new-1.2.5",
            )
            self.assertFalse(staging_dir.exists())
            self.assertEqual(list(apps_dir.glob("*.backup.*")), [])
            self.assertEqual(list(apps_dir.glob("*.update.lock")), [])

    @unittest.skipUnless(sys.platform == "darwin", "macOS rollback test runs on macOS")
    def test_macos_swap_restores_backup_if_second_rename_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            apps_dir = tmp_path / "Applications"
            apps_dir.mkdir()
            target_app = _make_fake_macos_app_bundle(
                apps_dir,
                version="1.2.4",
                marker_text="original-1.2.4",
            )
            staged_app = _make_fake_macos_app_bundle(
                tmp_path / "staging",
                version="1.2.5",
                marker_text="new-1.2.5",
            )

            # Create a shim 'mv' that succeeds on the 1st call (TARGET -> BACKUP),
            # fails on the 2nd call (NEW -> TARGET), and succeeds on the 3rd call (BACKUP -> TARGET).
            shim_dir = tmp_path / "bin"
            shim_dir.mkdir()
            count_file = tmp_path / "mv_count"
            mv_shim = shim_dir / "mv"
            mv_shim.write_text(
                "#!/bin/sh\n"
                f'COUNT_FILE="{count_file}"\n'
                'COUNT=0\n'
                '[ -f "$COUNT_FILE" ] && COUNT="$(cat "$COUNT_FILE")"\n'
                'COUNT=$((COUNT + 1))\n'
                'echo "$COUNT" > "$COUNT_FILE"\n'
                'if [ "$COUNT" -eq 2 ]; then\n'
                '  echo "simulated swap failure" >&2\n'
                '  exit 1\n'
                'fi\n'
                'exec /bin/mv "$@"\n',
                encoding="utf-8",
            )
            os.chmod(mv_shim, 0o755)

            script_path = tmp_path / "swap.sh"
            script_path.write_text(
                build_macos_swap_script(staged_app=staged_app, target_app=target_app),
                encoding="utf-8",
            )
            os.chmod(script_path, 0o700)

            env = os.environ.copy()
            env["PATH"] = f"{shim_dir}:{env.get('PATH', '')}"
            result = subprocess.run(["/bin/sh", str(script_path)], env=env, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(count_file.read_text(encoding="utf-8").strip(), "3")
            self.assertEqual(
                (target_app / "Contents" / "marker.txt").read_text(encoding="utf-8"),
                "original-1.2.4",
            )
            self.assertEqual(list(apps_dir.glob("*.update.lock")), [])
            self.assertEqual(list(apps_dir.glob("*.new.*")), [])

    def test_windows_updater_script_and_command_generation(self) -> None:
        script = build_windows_updater_script()
        self.assertIn("[string]$InstallerPath", script)
        self.assertIn("[string]$InstallDir", script)
        self.assertIn("[ValidateSet('currentuser','allusers')][string]$InstallScope", script)
        self.assertIn("Aborting update", script)
        self.assertIn("if ($exitCode -ne 0)", script)
        self.assertIn("'/RELAUNCH=1'", script)

        cmd_normal = build_windows_powershell_command(
            script_path=Path("C:/Temp/apply_update.ps1"),
            old_pid=4321,
            installer_path=Path("C:/Users/O'Brien/Temp/update-windows-setup.exe"),
            staging_dir=Path("C:/Users/O'Brien/Temp/staging"),
            log_path=Path("C:/Users/O'Brien/Temp/updater.log"),
            install_dir=Path("C:/Program Files/DND Campaign Presenter"),
            install_scope="allusers",
            relaunch_app=True,
        )
        self.assertTrue(cmd_normal[0].lower().endswith("powershell.exe"))
        self.assertIn("-InstallScope", cmd_normal)
        self.assertIn("allusers", cmd_normal)
        self.assertIn("-Relaunch", cmd_normal)

        cmd_elevated = build_windows_powershell_command(
            script_path=Path("C:/Temp/apply_update.ps1"),
            old_pid=4321,
            installer_path=Path("C:/Temp/update-windows-setup.exe"),
            staging_dir=Path("C:/Temp/staging"),
            log_path=Path("C:/Temp/updater.log"),
            install_dir=Path("C:/Program Files/DND Campaign Presenter"),
            install_scope="allusers",
            relaunch_app=False,
        )
        self.assertNotIn("-Relaunch", cmd_elevated)


class ManifestGeneratorCliTests(unittest.TestCase):
    def test_generate_update_manifest_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            mac_dmg = tmp_path / "DND-Campaign-Presenter-1.2.5-macOS.dmg"
            mac_zip = tmp_path / "DND-Campaign-Presenter-1.2.5-macOS.zip"
            win_exe = tmp_path / "DND-Campaign-Presenter-1.2.5-Windows-x64-Setup.exe"
            notes_file = tmp_path / "notes.md"
            manifest_out = tmp_path / "latest.json"
            sums_out = tmp_path / "SHA256SUMS.txt"

            mac_dmg.write_bytes(b"dmg-bytes")
            mac_zip.write_bytes(b"zip-bytes")
            win_exe.write_bytes(b"exe-bytes")
            notes_file.write_text("Release 1.2.5 notes\n", encoding="utf-8")

            rc = generate_manifest_main(
                [
                    "--version",
                    "1.2.5",
                    "--repo",
                    "Grmoamdoa/Dungeons-and-Dragons-Campaign-Tool",
                    "--notes-file",
                    str(notes_file),
                    "--macos-dmg",
                    str(mac_dmg),
                    "--macos-zip",
                    str(mac_zip),
                    "--windows-exe",
                    str(win_exe),
                    "--output",
                    str(manifest_out),
                    "--checksums-output",
                    str(sums_out),
                ]
            )
            self.assertEqual(rc, 0)
            data = json.loads(manifest_out.read_text(encoding="utf-8"))
            self.assertEqual(data["version"], "1.2.5")
            self.assertEqual(data["notes"], "Release 1.2.5 notes")
            self.assertEqual(data["targets"]["darwin-arm64"]["sha256"], _sha256_file(mac_zip))
            self.assertEqual(data["targets"]["win-x64"]["sha256"], _sha256_file(win_exe))
            sums_text = sums_out.read_text(encoding="utf-8")
            self.assertIn(mac_dmg.name, sums_text)
            self.assertIn(mac_zip.name, sums_text)
            self.assertIn(win_exe.name, sums_text)


class UpdateDialogUiSmokeTests(unittest.TestCase):
    def test_update_dialog_states_and_cancel_close_races_offscreen(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtCore import QSettings
        from PyQt6.QtWidgets import QApplication
        from ui.update_dialog import SKIPPED_VERSION_SETTINGS_KEY, UpdateDialog

        app = QApplication.instance() or QApplication([])
        self.assertIsNotNone(app)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            settings = QSettings(str(tmp_path / "test.ini"), QSettings.Format.IniFormat)
            self.enterContext(mock.patch("ui.window_geometry._settings", return_value=settings))
            info = UpdateInfo(
                current_version="1.2.4",
                latest_version="1.2.5",
                is_update_available=True,
                notes="- Fixed bug\n- Added updater",
                release_url="https://github.com/Grmoamdoa/Dungeons-and-Dragons-Campaign-Tool/releases/tag/v1.2.5",
                published_at="2026-12-03T12:00:00Z",
                target="darwin-arm64",
                asset=ReleaseAsset(
                    url="https://github.com/Grmoamdoa/Dungeons-and-Dragons-Campaign-Tool/releases/download/v1.2.5/DND-Campaign-Presenter-1.2.5-macOS.zip",
                    sha256="a" * 64,
                    kind="macos_app_zip",
                    size=1024 * 1024,
                ),
            )
            frozen_ctx = InstallContext(
                is_frozen=True,
                platform_target="darwin-arm64",
                can_self_update=True,
                requires_elevation=False,
                install_path=Path("/Applications/DND Campaign Presenter.app"),
            )

            # 1) Standard UI state + skip version
            dlg = UpdateDialog(
                settings=settings,
                preloaded_update=info,
                install_context=frozen_ctx,
                auto_start_check=False,
            )
            self.assertFalse(dlg.primary_button.isHidden())
            self.assertIn("1.2.5", dlg.headline_label.text())
            self.assertIn("Added updater", dlg.notes_edit.toPlainText())
            dlg._skip_current_update()
            self.assertEqual(settings.value(SKIPPED_VERSION_SETTINGS_KEY), "1.2.5")
            dlg.close()

            # 2) Race test A: Late downloadSucceeded after user clicked Cancel must NOT install
            staging_cancel = tmp_path / "staging_cancel"
            staging_cancel.mkdir()
            (staging_cancel / "file.bin").write_bytes(b"abc")
            prepared_cancel = PreparedUpdate(
                version="1.2.5",
                kind="macos_app_zip",
                downloaded_path=staging_cancel / "update-macos.zip",
                staging_dir=staging_cancel,
            )
            with mock.patch("ui.update_dialog.launch_prepared_update") as mock_launch:
                dlg_cancel = UpdateDialog(
                    settings=settings,
                    preloaded_update=info,
                    install_context=frozen_ctx,
                    auto_start_check=False,
                )
                dlg_cancel._active_download_id = 1
                dlg_cancel._download_cancelled = True
                dlg_cancel._on_download_succeeded(1, prepared_cancel)
                mock_launch.assert_not_called()
                self.assertFalse(staging_cancel.exists())
                self.assertTrue(dlg_cancel.cancel_or_close_button.isEnabled())
                self.assertTrue(dlg_cancel.primary_button.isEnabled())
                dlg_cancel.close()

            # 3) Race test B: Late downloadSucceeded after reject()/close must NOT install
            staging_closed = tmp_path / "staging_closed"
            staging_closed.mkdir()
            (staging_closed / "file.bin").write_bytes(b"abc")
            prepared_closed = PreparedUpdate(
                version="1.2.5",
                kind="macos_app_zip",
                downloaded_path=staging_closed / "update-macos.zip",
                staging_dir=staging_closed,
            )
            with mock.patch("ui.update_dialog.launch_prepared_update") as mock_launch:
                dlg_closed = UpdateDialog(
                    settings=settings,
                    preloaded_update=info,
                    install_context=frozen_ctx,
                    auto_start_check=False,
                )
                dlg_closed._active_download_id = 1
                dlg_closed.reject()
                dlg_closed._on_download_succeeded(1, prepared_closed)
                mock_launch.assert_not_called()
                self.assertFalse(staging_closed.exists())

            # 4) Running from source disables one-click install cleanly
            source_ctx = detect_install_context(is_frozen=False)
            dlg2 = UpdateDialog(
                settings=settings,
                preloaded_update=info,
                install_context=source_ctx,
                auto_start_check=False,
            )
            self.assertTrue(dlg2.primary_button.isHidden())
            self.assertFalse(dlg2.notice_label.isHidden())
            dlg2.close()


if __name__ == "__main__":
    unittest.main()

"""PyQt6 dialogs and background worker threads for in-app self-updates."""

from __future__ import annotations

import shutil
import threading
import time
from typing import Callable

from PyQt6 import sip
from PyQt6.QtCore import QSettings, QThread, QUrl, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QDialog,
    QBoxLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from core.updater import (
    InstallContext,
    PreparedUpdate,
    UpdateCancelledError,
    UpdateError,
    UpdateInfo,
    check_for_updates,
    detect_install_context,
    download_and_verify_update,
    launch_prepared_update,
)
from core.version import APP_NAME, APP_VERSION, GITHUB_RELEASES_URL
from .theme import BrassCheckBox, EnamelButton, LeatherFrame, ParchmentCard, ScopeBadge, apply_v13_theme
from .theme.tokens import CONTROL_GAP
from .window_geometry import install_dialog_geometry_persistence

AUTO_UPDATE_CHECK_SETTINGS_KEY = "updates/auto_check_enabled"
LAST_UPDATE_CHECK_SETTINGS_KEY = "updates/last_check_timestamp"
SKIPPED_VERSION_SETTINGS_KEY = "updates/skipped_version"
AUTO_UPDATE_CHECK_INTERVAL_SECONDS = 24 * 60 * 60

# Process-wide registry of live updater QThreads. Cleanup is always connected
# *before* thread.start() so detaching a running thread can never race with
# its finished signal.
_LIVE_UPDATER_THREADS: set[QThread] = set()


def start_managed_thread(thread: QThread) -> None:
    """Register *thread* for safe lifetime management before starting it."""
    _LIVE_UPDATER_THREADS.add(thread)
    thread.finished.connect(lambda t=thread: _finalize_managed_thread(t))
    thread.start()


def detach_running_thread(thread: QThread) -> None:
    """Safely detach *thread* from a closing widget without risking QThread abort."""
    if sip.isdeleted(thread):
        _LIVE_UPDATER_THREADS.discard(thread)
        return
    thread.setParent(None)
    if not thread.isRunning():
        _finalize_managed_thread(thread)


def _finalize_managed_thread(thread: QThread) -> None:
    _LIVE_UPDATER_THREADS.discard(thread)
    if isinstance(thread, UpdateDownloadThread):
        thread.cleanup_unclaimed_staging()
    if not sip.isdeleted(thread):
        thread.deleteLater()


def _format_bytes(num_bytes: int) -> str:
    value = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024.0 or unit == "GB":
            if unit == "B":
                return f"{int(value)} {unit}"
            return f"{value:.1f} {unit}"
        value /= 1024.0
    return f"{value:.1f} GB"


def _unsigned_platform_notice(context: InstallContext) -> str:
    if context.platform_target.startswith("darwin"):
        return (
            "Note: This release is unsigned. macOS may ask you to confirm opening the "
            "updated app on first launch."
        )
    if context.platform_target.startswith("win"):
        if context.is_already_elevated:
            return (
                "Note: This app is running as Administrator and this release is unsigned. "
                "The app will close while the installer updates it; reopen it manually once installation finishes."
            )
        return (
            "Note: This release is unsigned. Windows SmartScreen or User Account Control "
            "(UAC) may prompt you to approve the installer."
        )
    return ""


class UpdateCheckThread(QThread):
    """Background thread that checks GitHub Releases for a newer version."""

    checkSucceeded = pyqtSignal(object)  # UpdateInfo
    checkFailed = pyqtSignal(str)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        current_version: str = APP_VERSION,
        manifest_url: str | None = None,
    ) -> None:
        super().__init__(parent)
        self._current_version = current_version
        self._manifest_url = manifest_url

    def run(self) -> None:
        try:
            info = check_for_updates(
                current_version=self._current_version,
                manifest_url=self._manifest_url,
            )
        except Exception as exc:
            self.checkFailed.emit(str(exc) or repr(exc))
            return
        self.checkSucceeded.emit(info)


class UpdateDownloadThread(QThread):
    """Background thread that downloads, verifies SHA-256, and stages an update."""

    progressChanged = pyqtSignal(int, object, object)  # (download_id, downloaded, total | None)
    stageChanged = pyqtSignal(int, str)
    downloadSucceeded = pyqtSignal(int, object)  # (download_id, PreparedUpdate)
    downloadFailed = pyqtSignal(int, str)
    downloadCancelled = pyqtSignal(int)

    def __init__(
        self,
        update_info: UpdateInfo,
        download_id: int,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._update_info = update_info
        self._download_id = int(download_id)
        self._cancel_event = threading.Event()
        self._staging_lock = threading.Lock()
        self._unclaimed_staging_dir = None

    def request_cancel(self) -> None:
        self._cancel_event.set()

    def claim_staging(self, staging_dir) -> None:
        with self._staging_lock:
            if self._unclaimed_staging_dir == staging_dir:
                self._unclaimed_staging_dir = None

    def cleanup_unclaimed_staging(self) -> None:
        with self._staging_lock:
            staging_dir = self._unclaimed_staging_dir
            self._unclaimed_staging_dir = None
        if staging_dir is not None:
            shutil.rmtree(staging_dir, ignore_errors=True)

    def run(self) -> None:
        self.stageChanged.emit(self._download_id, "Downloading update package...")
        last_emitted = 0.0

        def _on_progress(downloaded: int, total: int | None) -> None:
            nonlocal last_emitted
            now = time.monotonic()
            if downloaded == 0 or (total and downloaded >= total) or (now - last_emitted) >= 0.05:
                last_emitted = now
                self.progressChanged.emit(self._download_id, downloaded, total)
                if total and downloaded >= total:
                    self.stageChanged.emit(
                        self._download_id,
                        "Verifying SHA-256 checksum and staging files...",
                    )

        try:
            prepared = download_and_verify_update(
                self._update_info,
                progress_callback=_on_progress,
                cancel_check=self._cancel_event.is_set,
            )
        except UpdateCancelledError:
            self.downloadCancelled.emit(self._download_id)
            return
        except Exception as exc:
            self.downloadFailed.emit(self._download_id, str(exc) or repr(exc))
            return

        # Track staging ownership before checking cancellation/emitting so closing
        # the dialog in the final race window can never orphan the staged folder.
        with self._staging_lock:
            if self._cancel_event.is_set():
                shutil.rmtree(prepared.staging_dir, ignore_errors=True)
                self.downloadCancelled.emit(self._download_id)
                return
            self._unclaimed_staging_dir = prepared.staging_dir

        self.downloadSucceeded.emit(self._download_id, prepared)


class UpdateDialog(QDialog):
    """Modal dialog for checking, downloading, and launching self-updates."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        settings: QSettings | None = None,
        preloaded_update: UpdateInfo | None = None,
        install_context: InstallContext | None = None,
        on_prepare_app_exit: Callable[[], bool] | None = None,
        on_trigger_app_exit: Callable[[], None] | None = None,
        auto_start_check: bool = True,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Software Update - {APP_NAME}")
        self.setMinimumSize(540, 420)
        self.resize(600, 460)
        install_dialog_geometry_persistence(self, "software_update")

        self._settings = settings or QSettings(APP_NAME, APP_NAME)
        self._install_context = install_context or detect_install_context()
        self._on_prepare_app_exit = on_prepare_app_exit
        self._on_trigger_app_exit = on_trigger_app_exit

        self._update_info: UpdateInfo | None = preloaded_update
        self._prepared_update: PreparedUpdate | None = None
        self._handoff_launched = False
        self._closed = False
        self._download_cancelled = False
        self._active_download_id = 0
        self._check_thread: UpdateCheckThread | None = None
        self._download_thread: UpdateDownloadThread | None = None

        self._build_ui()
        self._connect_signals()

        if preloaded_update is not None:
            self._apply_update_info(preloaded_update)
        elif auto_start_check:
            self.start_check()
        else:
            self._set_idle_ready_state()

    def _build_ui(self) -> None:
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        shell = LeatherFrame(self)
        outer_layout.addWidget(shell)
        layout = QVBoxLayout(shell)
        layout.setSpacing(CONTROL_GAP)

        self.version_label = ScopeBadge(f"Current version: v{APP_VERSION}")
        summary_card = ParchmentCard(
            "Checking for updates...", shell, header_widget=self.version_label
        )
        layout.addWidget(summary_card)
        self.headline_label = summary_card.title_label
        self.headline_label.setWordWrap(True)

        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        summary_card.content_layout.addWidget(self.status_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setVisible(False)
        summary_card.content_layout.addWidget(self.progress_bar)

        self._notes_card = ParchmentCard("Release Notes", shell)
        self.notes_header_label = self._notes_card.title_label
        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setReadOnly(True)
        self.notes_edit.setProperty("themeReadingPane", True)
        self.notes_edit.setAccessibleName("Release Notes")
        self.notes_edit.setPlaceholderText("No release notes were provided for this release.")
        self._notes_card.content_layout.addWidget(self.notes_edit, 1)
        layout.addWidget(self._notes_card, 1)
        self._set_release_notes_visible(False)

        self.notice_label = QLabel("")
        self.notice_label.setWordWrap(True)
        self.notice_label.setProperty("themeOverride", True)
        self.notice_label.setVisible(False)
        layout.addWidget(self.notice_label)

        layout.addStretch(0)
        self.auto_check_checkbox = BrassCheckBox("Automatically check for updates on startup")
        auto_enabled = self._settings.value(AUTO_UPDATE_CHECK_SETTINGS_KEY, True, type=bool)
        self.auto_check_checkbox.setChecked(bool(auto_enabled))
        layout.addWidget(self.auto_check_checkbox)

        release_row = QHBoxLayout()
        release_row.setSpacing(CONTROL_GAP)
        button_row = QHBoxLayout()
        button_row.setSpacing(CONTROL_GAP)
        self.open_release_button = EnamelButton("Open Release Page", variant="secondary")
        self.skip_version_button = EnamelButton("Skip This Version", variant="secondary")
        self.skip_version_button.setVisible(False)

        self.check_again_button = EnamelButton("Check Again", variant="accent")
        self.check_again_button.setVisible(False)

        self.primary_button = EnamelButton(
            "Download && Install", variant="primary", icon_name="download-update"
        )
        self.primary_button.setVisible(False)

        self.cancel_or_close_button = EnamelButton("Close", variant="secondary")

        release_row.addWidget(self.open_release_button)
        release_row.addWidget(self.skip_version_button)
        release_row.addStretch(1)
        button_row.addStretch(1)
        button_row.addWidget(self.check_again_button)
        button_row.addWidget(self.primary_button)
        button_row.addWidget(self.cancel_or_close_button)
        self._footer = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._footer.addLayout(release_row)
        self._footer.addLayout(button_row)
        layout.addLayout(self._footer)
        apply_v13_theme(self, "mixed")

    def _show_install_action(self, visible: bool) -> None:
        self.primary_button.setVisible(visible)
        self._footer.setDirection(
            QBoxLayout.Direction.TopToBottom if visible else QBoxLayout.Direction.LeftToRight
        )

    def _set_release_notes_visible(self, visible: bool) -> None:
        self._notes_card.setVisible(visible)
        self.notes_header_label.setVisible(visible)
        self.notes_edit.setVisible(visible)

    def _set_cancel_or_close_text(self, text: str) -> None:
        self.cancel_or_close_button.setText(text)
        self.cancel_or_close_button.set_variant(
            "destructive" if text == "Cancel Download" else "secondary"
        )

    def _connect_signals(self) -> None:
        self.auto_check_checkbox.toggled.connect(self._handle_auto_check_toggled)
        self.open_release_button.clicked.connect(self._open_release_page)
        self.skip_version_button.clicked.connect(self._skip_current_update)
        self.check_again_button.clicked.connect(self.start_check)
        self.primary_button.clicked.connect(self._handle_primary_clicked)
        self.cancel_or_close_button.clicked.connect(self._handle_cancel_or_close)

    def _set_idle_ready_state(self) -> None:
        self.headline_label.setText(f"{APP_NAME} v{APP_VERSION}")
        self.version_label.set_kind("authored")
        self.version_label.setText(f"Current version: v{APP_VERSION}")
        self.status_label.setText("Click 'Check Again' to check GitHub Releases for a newer version.")
        self.progress_bar.setVisible(False)
        self._set_release_notes_visible(False)
        self.notice_label.setVisible(False)
        self.skip_version_button.setVisible(False)
        self._show_install_action(False)
        self.check_again_button.setVisible(True)
        self._set_cancel_or_close_text("Close")

    @pyqtSlot(bool)
    def _handle_auto_check_toggled(self, checked: bool) -> None:
        self._settings.setValue(AUTO_UPDATE_CHECK_SETTINGS_KEY, bool(checked))
        self._settings.sync()

    @pyqtSlot()
    def start_check(self) -> None:
        if self._closed:
            return
        if self._check_thread is not None and self._check_thread.isRunning():
            return
        if self._download_thread is not None and self._download_thread.isRunning():
            return

        self._cleanup_unused_staging()
        self._update_info = None

        self.headline_label.setText("Checking for updates...")
        self.version_label.set_kind("authored")
        self.version_label.setText(f"Current version: v{APP_VERSION}")
        self.status_label.setText("Contacting GitHub Releases...")
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setFormat("Checking...")
        self.progress_bar.setVisible(True)
        self._set_release_notes_visible(False)
        self.notice_label.setVisible(False)
        self.skip_version_button.setVisible(False)
        self._show_install_action(False)
        self.check_again_button.setVisible(False)
        self._set_cancel_or_close_text("Close")
        self.cancel_or_close_button.setEnabled(True)

        thread = UpdateCheckThread(self, current_version=APP_VERSION)
        self._check_thread = thread
        thread.checkSucceeded.connect(self._on_check_succeeded)
        thread.checkFailed.connect(self._on_check_failed)
        thread.finished.connect(lambda t=thread: self._clear_check_thread(t))
        start_managed_thread(thread)

    def _clear_check_thread(self, thread: UpdateCheckThread) -> None:
        if self._check_thread is thread:
            self._check_thread = None

    def _clear_download_thread(self, thread: UpdateDownloadThread) -> None:
        if self._download_thread is thread:
            self._download_thread = None

    @pyqtSlot(object)
    def _on_check_succeeded(self, info: UpdateInfo) -> None:
        if self._closed:
            return
        self._settings.setValue(LAST_UPDATE_CHECK_SETTINGS_KEY, int(time.time()))
        self._settings.sync()
        self._apply_update_info(info)

    @pyqtSlot(str)
    def _on_check_failed(self, error_message: str) -> None:
        if self._closed:
            return
        self.headline_label.setText("Update Check Failed")
        self.version_label.set_kind("authored")
        self.version_label.setText(f"Current version: v{APP_VERSION}")
        self.status_label.setText(error_message)
        self.progress_bar.setVisible(False)
        self._set_release_notes_visible(False)
        self.notice_label.setVisible(False)
        self.skip_version_button.setVisible(False)
        self._show_install_action(False)
        self.check_again_button.setVisible(True)
        self._set_cancel_or_close_text("Close")
        self.cancel_or_close_button.setEnabled(True)

    def _apply_update_info(self, info: UpdateInfo) -> None:
        self._update_info = info
        self.progress_bar.setVisible(False)
        self._set_cancel_or_close_text("Close")
        self.cancel_or_close_button.setEnabled(True)

        if not info.is_update_available:
            self.headline_label.setText("You're up to date")
            self.version_label.set_kind("authored")
            self.version_label.setText(
                f"Current version: v{info.current_version}"
            )
            self.status_label.setText(
                f"{APP_NAME} is already running the latest available version."
            )
            self._set_release_notes_visible(False)
            self.notice_label.setVisible(False)
            self.skip_version_button.setVisible(False)
            self._show_install_action(False)
            self.check_again_button.setVisible(True)
            return

        self.headline_label.setText(f"Version v{info.latest_version} is available")
        self.version_label.set_kind("success")
        version_text = f"v{info.current_version} → v{info.latest_version}"
        if info.asset and info.asset.size:
            version_text += f" · {_format_bytes(info.asset.size)}"
        self.version_label.setText(version_text)
        self._set_release_notes_visible(True)
        self.notes_edit.setPlainText(
            info.notes or f"Version v{info.latest_version} is ready on GitHub Releases."
        )
        self.skip_version_button.setVisible(True)
        self.check_again_button.setVisible(False)
        self._set_cancel_or_close_text("Later")

        can_auto_install = (
            info.asset is not None and self._install_context.can_self_update
        )
        if can_auto_install:
            self.status_label.setText(
                "Download and verify the update, then restart with the new version."
            )
            self.primary_button.setText("Download && Install")
            self.primary_button.setEnabled(True)
            self._show_install_action(True)
            notice = _unsigned_platform_notice(self._install_context)
            self.notice_label.setText(notice)
            self.notice_label.setVisible(bool(notice))
        else:
            reason = info.manual_only_reason or self._install_context.reason or (
                "Automatic installation is not available in this environment."
            )
            self.status_label.setText(
                "One-click install is unavailable here. Use 'Open Release Page' to download manually."
            )
            self.notice_label.setText(reason)
            self.notice_label.setVisible(True)
            self._show_install_action(False)

    @pyqtSlot()
    def _handle_primary_clicked(self) -> None:
        if self._closed:
            return
        if self._prepared_update is not None:
            self._trigger_install_and_restart()
            return
        if self._update_info is None or self._update_info.asset is None:
            return
        if self._download_thread is not None and self._download_thread.isRunning():
            return

        self._download_cancelled = False
        self._active_download_id += 1
        download_id = self._active_download_id

        self.primary_button.setEnabled(False)
        self.skip_version_button.setEnabled(False)
        self.open_release_button.setEnabled(False)
        self._set_cancel_or_close_text("Cancel Download")
        self.cancel_or_close_button.setEnabled(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("Starting download...")
        self.progress_bar.setVisible(True)
        self.status_label.setText("Downloading update package...")

        thread = UpdateDownloadThread(self._update_info, download_id, self)
        self._download_thread = thread
        thread.progressChanged.connect(self._on_download_progress)
        thread.stageChanged.connect(self._on_download_stage)
        thread.downloadSucceeded.connect(self._on_download_succeeded)
        thread.downloadFailed.connect(self._on_download_failed)
        thread.downloadCancelled.connect(self._on_download_cancelled)
        thread.finished.connect(lambda t=thread: self._clear_download_thread(t))
        start_managed_thread(thread)

    @pyqtSlot(int, object, object)
    def _on_download_progress(
        self,
        download_id: int,
        downloaded: int,
        total: int | None,
    ) -> None:
        if self._closed or self._download_cancelled or download_id != self._active_download_id:
            return
        if total and total > 0:
            percent = min(100, int((downloaded * 100) / total))
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(percent)
            self.progress_bar.setFormat(
                f"{percent}% ({_format_bytes(downloaded)} / {_format_bytes(total)})"
            )
        else:
            self.progress_bar.setRange(0, 0)
            self.progress_bar.setFormat(f"Downloaded {_format_bytes(downloaded)}...")

    @pyqtSlot(int, str)
    def _on_download_stage(self, download_id: int, message: str) -> None:
        if self._closed or self._download_cancelled or download_id != self._active_download_id:
            return
        self.status_label.setText(message)

    @pyqtSlot(int, object)
    def _on_download_succeeded(self, download_id: int, prepared: PreparedUpdate) -> None:
        sender = self.sender()
        if isinstance(sender, UpdateDownloadThread):
            sender.claim_staging(prepared.staging_dir)
        # Never launch installation if the dialog was closed, cancelled, or superseded.
        if self._closed or download_id != self._active_download_id:
            shutil.rmtree(prepared.staging_dir, ignore_errors=True)
            return
        if self._download_cancelled:
            shutil.rmtree(prepared.staging_dir, ignore_errors=True)
            self._on_download_cancelled(download_id)
            return

        self._prepared_update = prepared
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100)
        self.progress_bar.setFormat("Verified (SHA-256 OK)")
        self.status_label.setText("Update verified and ready to install.")
        self.primary_button.setText("Install && Restart")
        self.primary_button.setEnabled(True)
        self.open_release_button.setEnabled(True)
        self.skip_version_button.setEnabled(True)
        self._set_cancel_or_close_text("Later")
        self.cancel_or_close_button.setEnabled(True)
        self._trigger_install_and_restart()

    @pyqtSlot(int, str)
    def _on_download_failed(self, download_id: int, error_message: str) -> None:
        if self._closed or download_id != self._active_download_id:
            return
        self.progress_bar.setVisible(False)
        self.status_label.setText(f"Download failed: {error_message}")
        self.primary_button.setText("Retry Download")
        self.primary_button.setEnabled(True)
        self.open_release_button.setEnabled(True)
        self.skip_version_button.setEnabled(True)
        self._set_cancel_or_close_text("Close")
        self.cancel_or_close_button.setEnabled(True)

    @pyqtSlot(int)
    def _on_download_cancelled(self, download_id: int) -> None:
        if self._closed or download_id != self._active_download_id:
            return
        self.progress_bar.setVisible(False)
        self.status_label.setText("Update download was cancelled.")
        self.primary_button.setText("Download && Install")
        self.primary_button.setEnabled(True)
        self.open_release_button.setEnabled(True)
        self.skip_version_button.setEnabled(True)
        self._set_cancel_or_close_text("Later")
        self.cancel_or_close_button.setEnabled(True)

    def _trigger_install_and_restart(self) -> None:
        if self._closed or self._download_cancelled or self._prepared_update is None:
            return

        if self._on_prepare_app_exit is not None:
            try:
                can_exit = bool(self._on_prepare_app_exit())
            except Exception as exc:
                QMessageBox.critical(
                    self,
                    "Update Cancelled",
                    f"Could not prepare the application to close:\n{exc}",
                )
                return
            if not can_exit:
                self.status_label.setText(
                    "Update is downloaded and verified. Click 'Install & Restart' when ready."
                )
                return

        if self._closed or self._download_cancelled or self._prepared_update is None:
            return

        try:
            launch_prepared_update(self._prepared_update, self._install_context)
        except UpdateError as exc:
            QMessageBox.critical(
                self,
                "Update Error",
                f"Could not start the updater:\n{exc}",
            )
            return
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Update Error",
                f"Unexpected error starting the updater:\n{exc}",
            )
            return

        self._handoff_launched = True
        self.accept()
        if self._on_trigger_app_exit is not None:
            self._on_trigger_app_exit()

    @pyqtSlot()
    def _open_release_page(self) -> None:
        url = (
            self._update_info.release_url
            if (self._update_info and self._update_info.release_url)
            else GITHUB_RELEASES_URL
        )
        QDesktopServices.openUrl(QUrl(url))

    @pyqtSlot()
    def _skip_current_update(self) -> None:
        if self._update_info and self._update_info.latest_version:
            self._settings.setValue(
                SKIPPED_VERSION_SETTINGS_KEY,
                self._update_info.latest_version,
            )
            self._settings.sync()
        self.reject()

    @pyqtSlot()
    def _handle_cancel_or_close(self) -> None:
        if self._download_thread is not None and self._download_thread.isRunning():
            self._download_cancelled = True
            self.status_label.setText("Cancelling download...")
            self.cancel_or_close_button.setEnabled(False)
            self._download_thread.request_cancel()
            return
        self.reject()

    def _cleanup_unused_staging(self) -> None:
        if self._prepared_update is not None and not self._handoff_launched:
            shutil.rmtree(self._prepared_update.staging_dir, ignore_errors=True)
            self._prepared_update = None

    def _begin_close_teardown(self) -> None:
        self._closed = True
        self._download_cancelled = True
        self._active_download_id += 1

        if self._download_thread is not None:
            thread = self._download_thread
            self._download_thread = None
            thread.request_cancel()
            try:
                thread.progressChanged.disconnect()
                thread.stageChanged.disconnect()
                thread.downloadSucceeded.disconnect()
                thread.downloadFailed.disconnect()
                thread.downloadCancelled.disconnect()
            except TypeError:
                pass
            detach_running_thread(thread)

        if self._check_thread is not None:
            thread = self._check_thread
            self._check_thread = None
            try:
                thread.checkSucceeded.disconnect()
                thread.checkFailed.disconnect()
            except TypeError:
                pass
            detach_running_thread(thread)

        self._cleanup_unused_staging()

    def closeEvent(self, event) -> None:
        if not self._handoff_launched:
            self._begin_close_teardown()
        super().closeEvent(event)

    def reject(self) -> None:
        self._begin_close_teardown()
        super().reject()

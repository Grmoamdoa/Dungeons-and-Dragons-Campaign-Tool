from __future__ import annotations

import os
from typing import Union

from PyQt6.QtCore import QMargins, QSize, Qt
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import QApplication, QLabel, QSizePolicy, QVBoxLayout, QWidget


class PlayerViewWindow(QWidget):
    """Player-facing output window used in presentation sessions."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setProperty("_audience_view", True)
        self.setWindowTitle("D&D Player View")
        self.setStyleSheet("background-color: black;")

        self._current_pixmap: Union[QPixmap, None] = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.display_label = QLabel("Waiting for presentation...")
        self.display_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.display_label.setMinimumSize(1, 1)
        self.display_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.display_label.setStyleSheet("color: white; font-size: 22px; background-color: black;")
        layout.addWidget(self.display_label)

    def show_windowed(self, screen) -> None:
        self.showNormal()
        target_screen = screen or self.screen() or QApplication.primaryScreen()
        if target_screen is None:
            self.resize(1280, 720)
            return
        available = target_screen.availableGeometry()
        handle = self.windowHandle()
        margins = handle.frameMargins() if handle is not None else QMargins()
        client = available.marginsRemoved(margins)
        units = max(1, min(80, client.width() // 16, client.height() // 9))
        geometry = self.geometry()
        geometry.setSize(QSize(16 * units, 9 * units))
        geometry.moveCenter(client.center())
        self.setGeometry(geometry)

    def clear_display(self, message: str = "Waiting for presentation...") -> None:
        self._current_pixmap = None
        self.display_label.setPixmap(QPixmap())
        self.display_label.setText(message)

    def show_image_path(self, image_path: str) -> None:
        if not image_path or not os.path.exists(image_path):
            self.clear_display("No active scene")
            return

        pixmap = QPixmap(image_path)
        if pixmap.isNull():
            self.clear_display("Unable to load scene")
            return

        self.show_pixmap(pixmap)

    def show_pixmap(self, pixmap: QPixmap, message_if_empty: str = "") -> None:
        if pixmap.isNull():
            self.clear_display(message_if_empty or "No active scene")
            return

        self._current_pixmap = QPixmap(pixmap)
        scaled = self._current_pixmap.scaled(
            self.get_render_size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.display_label.setText("")
        self.display_label.setPixmap(scaled)

    def show_status(self, text: str) -> None:
        self._current_pixmap = None
        self.display_label.setPixmap(QPixmap())
        self.display_label.setText(text)

    def get_render_size(self) -> QSize:
        return self.size().expandedTo(QSize(1, 1))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._current_pixmap and not self._current_pixmap.isNull():
            self.show_pixmap(self._current_pixmap)

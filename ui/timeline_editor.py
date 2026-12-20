# ui/timeline_editor.py
# Manages the timeline view, clip manipulation, playback, and encounter triggering.
# Includes horizontal scrolling and fixes for class definition order.

import os
import math
import time
import traceback
import copy
import weakref
from functools import partial
import pygame # Keep for mixer usage check
from typing import Union, cast, TYPE_CHECKING, Any

from PyQt6 import sip
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame, QSizePolicy,
    QApplication, QPushButton, QMessageBox, QDialog, QInputDialog,
    QLineEdit, QFormLayout, QScrollBar
)
from PyQt6.QtCore import (
    Qt, pyqtSignal, QPoint, QPointF, QRectF, pyqtSlot,
    QTimer, QObject, QEvent
)
from PyQt6.QtGui import (
    QDragEnterEvent, QDropEvent, QDragMoveEvent, QMouseEvent, QCursor,
    QBrush, QLinearGradient, QPainter, QPen, QColor, QPaintEvent, QPolygonF, QResizeEvent
)

from core.audio_waveform import (
    AudioWaveform, audio_mixer_lock, get_cached_waveform, request_waveform, slice_waveform,
)
from .theme.icons import svg_pixmap
from .theme.textures import reduced_decoration
from .theme.tokens import (
    BRASS_BRIGHT, BRASS_DARK, BRASS_MID, FOCUS_ON_DARK, INK_ON_DARK,
    INK_MUTED_DARK,
    TIMELINE_CLIP_FILLS, TIMELINE_HIDDEN_FILL, TIMELINE_PLAYHEAD, heading_font, ui_font,
)

# --- Import handling for dependencies ---
try:
    from .asset_bin import ASSET_PATH_MIME_TYPE, AssetBinWidget
except ImportError:
    print("Warning: TimelineEditorWidget could not import AssetBinWidget.")
    ASSET_PATH_MIME_TYPE = "application/x-dnd-asset-path"
    # Basic fallback if AssetBinWidget is not available during isolated testing
    if TYPE_CHECKING: AssetBinWidget = QWidget 
    else: AssetBinWidget = type("AssetBinWidget", (QWidget,), {})


try:
    from .battle_map_widget import DEFAULT_MAP_PATH
    from .encounter_setup_dialog import EncounterSetupDialog
except ImportError as e:
    print(f"Warning: TimelineEditorWidget could not import EncounterSetupDialog/DEFAULT_MAP_PATH dependencies: {e}")
    DEFAULT_MAP_PATH = ""
    if TYPE_CHECKING: EncounterSetupDialog = QDialog
    else: EncounterSetupDialog = type("EncounterSetupDialog", (QDialog,), {})

# --- Constants ---
SNAP_THRESHOLD = 10
VERTICAL_MARGIN = 3
BASE_PIXELS_PER_SECOND = 30
MIN_ZOOM_LEVEL = 0.2
MAX_ZOOM_LEVEL = 5.0
ZOOM_SENSITIVITY = 0.008

DEFAULT_CLIP_DURATION_SECONDS = 5.0
TRACK_LABEL_WIDTH = 104
PLAYHEAD_WIDTH = 14
PLAYBACK_TIMER_INTERVAL_MS = 33 # Approx 30 FPS
RESIZE_MARGIN = 5
MIN_CLIP_WIDTH_PX = 10
BATTLE_CLIP_WIDTH = 30 # Fixed width for battle clips

DEFAULT_GRID_SIZE = 50
DEFAULT_GRID_OFFSET = 0
DEFAULT_SHOW_GRID = True


LANE_ICONS = {"Image": "image", "Audio": "music", "Battle": "crossed-swords"}


def _paint_timeline_clip(painter, bounds, track_type, hidden, selected, radius=4):
    painter.save()
    painter.setPen(Qt.PenStyle.NoPen)
    fill = QColor(TIMELINE_HIDDEN_FILL if hidden else
                  "#133a32" if track_type == "Audio" else TIMELINE_CLIP_FILLS[track_type])
    # Keep the glyph backing dark even at the top of the bevel.
    gloss = fill.lighter(107)
    bevel = QLinearGradient(bounds.topLeft(), bounds.bottomLeft())
    bevel.setColorAt(0, gloss)
    bevel.setColorAt(.20, fill)
    bevel.setColorAt(.61, fill)
    bevel.setColorAt(1, fill.darker(113))
    painter.setBrush(QBrush(bevel))
    painter.drawRoundedRect(bounds, radius, radius)

    if hidden:
        hatch = QColor(BRASS_BRIGHT)
        hatch.setAlpha(24)
        painter.setBrush(QBrush(hatch, Qt.BrushStyle.BDiagPattern))
        painter.drawRoundedRect(bounds, radius, radius)
    elif bounds.width() > 2 * radius + 2:
        painter.setPen(QPen(gloss, 1))
        painter.drawLine(QPointF(bounds.left() + radius, bounds.top() + 2),
                         QPointF(bounds.right() - radius, bounds.top() + 2))

    painter.setBrush(Qt.BrushStyle.NoBrush)
    edge = QColor("#4d9382") if track_type == "Audio" else fill.lighter(155)
    if selected:
        edge = QColor(FOCUS_ON_DARK)
    elif hidden:
        edge = QColor(BRASS_BRIGHT)
    style = Qt.PenStyle.DashLine if hidden and not selected else Qt.PenStyle.SolidLine
    painter.setPen(QPen(edge, 2 if selected else 1, style))
    painter.drawRoundedRect(bounds, radius, radius)
    if hidden and selected and bounds.width() >= 10:
        painter.setPen(QPen(QColor(BRASS_BRIGHT), 1, Qt.PenStyle.DashLine))
        painter.drawRoundedRect(bounds.adjusted(2, 2, -2, -2), radius - 1, radius - 1)
    painter.restore()


def _waveform_repaint(widget):
    reference = weakref.ref(widget)

    def repaint():
        target = reference()
        if target is not None and not sip.isdeleted(target):
            target.update()

    return repaint


def paint_audio_waveform(
    painter: QPainter, rect: QRectF, waveform: AudioWaveform, *,
    clip_duration: float | None, text_end_x: float = 0.0,
    selected: bool = False, compact: bool = False,
):
    inner = rect.adjusted(4, 3, -4, -3)
    pitch, width = (3.0, 1.4) if compact else (3.5, 1.8)
    bar_count = int(inner.width() / pitch)
    if bar_count < 1 or inner.height() <= width:
        return
    visible = inner.intersected(painter.clipBoundingRect()) if painter.hasClipping() else inner
    if visible.isEmpty():
        return

    painter.save()
    painter.setBrush(Qt.BrushStyle.NoBrush)
    label_end = text_end_x + 10.0
    transition = 17.0
    center_y = inner.center().y()
    horizon = QColor(205, 238, 228, 38)
    if text_end_x > rect.left():
        # Give the title a darker backing so the two translucent layers can
        # intersect under the text without compromising its contrast.
        backing = QLinearGradient(label_end, 0, label_end + transition, 0)
        backing.setColorAt(0, QColor(0, 0, 0, 62))
        backing.setColorAt(1, QColor(0, 0, 0, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(backing))
        painter.drawRoundedRect(rect.adjusted(1.5, 1.5, -1.5, -1.5), 2, 2)
        horizon_gradient = QLinearGradient(label_end, 0, label_end + transition, 0)
        horizon_gradient.setColorAt(0, QColor(205, 238, 228, 8))
        horizon_gradient.setColorAt(1, horizon)
        painter.setPen(QPen(QBrush(horizon_gradient), 1))
    else:
        painter.setPen(QPen(horizon, 1))
    painter.drawLine(QPointF(inner.left(), center_y), QPointF(inner.right(), center_y))

    peaks = slice_waveform(waveform, clip_duration, min(bar_count, 512))
    first_x = inner.left() + (inner.width() - (bar_count - 1) * pitch) / 2
    first_bar = max(0, math.floor((visible.left() - first_x) / pitch))
    last_bar = min(bar_count - 1, math.ceil((visible.right() - first_x) / pitch))
    scale = (len(peaks) - 1) / max(1, bar_count - 1)
    max_height = (inner.height() - width) / 2
    color = QColor("#E8DCBA" if selected else "#C6ECE2")
    pen = QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    for i in range(first_bar, last_bar + 1):
        x = first_x + pitch * i
        position = i * scale
        index = min(int(position), len(peaks) - 1)
        peak = peaks[index] + (peaks[min(index + 1, len(peaks) - 1)] - peaks[index]) * (position - index)
        blend = max(0.0, min(1.0, (x - label_end) / transition)) if text_end_x > rect.left() else 1.0
        alpha = round(36 + 68 * blend * blend * (3 - 2 * blend))
        color.setAlpha(alpha)
        pen.setColor(color)
        painter.setPen(pen)
        shaped = peak ** 1.45
        half_height = min(max_height, 0.55 + shaped * (max_height - 0.55))
        painter.drawLine(QPointF(x, center_y - half_height), QPointF(x, center_y + half_height))
    painter.restore()


def _paint_timeline_playhead(painter, x, tip_y, bottom):
    painter.save()
    stem = QRectF(round(x) - 1, tip_y, 2, max(0, bottom - tip_y))
    painter.fillRect(stem.adjusted(-1, 0, 1, 0), QColor("#24160B"))
    painter.fillRect(stem, QColor(TIMELINE_PLAYHEAD))

    peak_y = tip_y - 10
    brass = QLinearGradient(x, peak_y, x, tip_y + 1)
    brass.setColorAt(0, QColor("#F8DE9E"))
    brass.setColorAt(.45, QColor(TIMELINE_PLAYHEAD))
    brass.setColorAt(1, QColor(BRASS_MID))
    painter.setPen(QPen(QColor(BRASS_DARK), 1))
    painter.setBrush(QBrush(brass))
    painter.drawPolygon(QPolygonF([
        QPointF(x, peak_y), QPointF(x + 5.5, tip_y - 4.5),
        QPointF(x, tip_y + 1), QPointF(x - 5.5, tip_y - 4.5),
    ]))
    painter.restore()


# --- ClipLabel Class ---
# This class needs to be defined BEFORE TimelineEditorWidget if used directly (not just as type hint)
class ClipLabel(QLabel):
    battleClipDoubleClicked = pyqtSignal(dict) # Emits the clip_data dictionary
    dragFinished = pyqtSignal(dict)           # Emits the clip_data dictionary after drag/resize
    clipSelected = pyqtSignal(object)         # Emits self (ClipLabel instance) for selection

    class DragMode:
        NONE, MOVE, RESIZE_RIGHT = range(3)

    def __init__(self, clip_data_ref: dict, track_type: str, timeline_ref: 'TimelineEditorWidget', parent=None):
        super().__init__(parent)
        self._drag_start_global_position = QPoint()
        self._drag_start_scroll = 0
        self._drag_start_time = 0.0
        self._drag_start_width = 0
        self._drag_pending_start_time: float | None = None
        self._drag_pending_duration: float | None = None
        self.clip_data = clip_data_ref
        self.track_type = track_type
        self.timeline_editor = timeline_ref # Correctly store the timeline_ref
        self.asset_path = clip_data_ref.get("path")
        self.drag_mode = self.DragMode.NONE
        self._is_dragging = False

        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._selected = False
        self._runtime_hidden = False
        self._waveform_ready = _waveform_repaint(self)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setFont(ui_font(11))
        self.refresh_caption()

    def _paint_scene(self, painter, bounds, label_end):
        """Use the Asset Bin thumbnail with a dark, legible title backing."""
        image = self._scene
        inside = bounds.adjusted(2, 2, -2, -2)
        if image.isNull() or inside.width() < 40 or reduced_decoration(self):
            return
        painter.save()
        painter.setClipRect(inside, Qt.ClipOperation.IntersectClip)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        scale = max(inside.width()/image.width(), inside.height()/image.height())
        source = QRectF(0, 0, inside.width()/scale, inside.height()/scale)
        source.moveCenter(QRectF(image.rect()).center())
        painter.drawPixmap(inside, image, source)
        shade = QLinearGradient(inside.topLeft(), inside.topRight())
        shade.setColorAt(0, QColor(12, 16, 16, 243))
        shade.setColorAt(min(.98, label_end/inside.width()), QColor(12, 16, 16, 208))
        shade.setColorAt(1, QColor(12, 16, 16, 46))
        painter.fillRect(inside, shade)
        painter.restore()

    def refresh_caption(self):
        self._scene = None
        if self.track_type in ("Image", "Battle"):
            path = self.asset_path if self.track_type == "Image" else self.clip_data.get("map_path")
            thumbnail = getattr(self.timeline_editor._asset_bin_ref, "scene_thumbnail", None)
            if path and thumbnail:
                self._scene = thumbnail(path)
        name = self.clip_data.get("name") or os.path.basename(self.asset_path or "") or self.track_type
        self.setText(name)
        if self.track_type == "Audio" and self.asset_path:
            request_waveform(self.asset_path, fallback_key=name, on_ready=self._waveform_ready)
        tip = f"{self.track_type}: {name}"
        if self.track_type == "Battle" and self.timeline_editor.authored_editing_enabled:
            tip += "\nDouble-click to edit"
        if self._runtime_hidden:
            tip += "\nHidden"
        self.setToolTip(tip)

    def set_selected(self, selected: bool):
        self._selected = selected
        self.update()

    def set_runtime_hidden(self, hidden: bool):
        if self._runtime_hidden != hidden:
            self._runtime_hidden = hidden
            self.refresh_caption()
            self.setAccessibleDescription("Hidden" if hidden else "")
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setClipRect(event.rect())
        bounds = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        _paint_timeline_clip(painter, bounds, self.track_type, self._runtime_hidden, self._selected)

        icon_name = "eye-hidden" if self._runtime_hidden else LANE_ICONS[self.track_type]
        icon_size = min(17, self.width() - 6)
        text = ""
        text_rect = self.rect().adjusted(29, 0, -6, 0)
        if self.width() >= 48:
            painter.setFont(self.font())
            title = f"Hidden · {self.text()}" if self._runtime_hidden else self.text()
            text = painter.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, text_rect.width())
        if not self._runtime_hidden and self._scene is not None:
            self._paint_scene(painter, bounds, 34 + painter.fontMetrics().horizontalAdvance(text))
        if (self.track_type == "Audio" and not self._runtime_hidden
                and not reduced_decoration(self) and bounds.width() >= 28):
            text_end_x = (29 + painter.fontMetrics().horizontalAdvance(text)
                          if self.width() >= 48 else (self.width() + icon_size) / 2)
            duration = self._drag_pending_duration
            if duration is None:
                duration = self.timeline_editor._effective_clip_duration(self.clip_data)
            waveform = get_cached_waveform(self.asset_path, fallback_key=self.text())
            paint_audio_waveform(painter, bounds, waveform, clip_duration=duration,
                                 text_end_x=text_end_x, selected=self._selected)

        painter.setClipRect(bounds.adjusted(2, 2, -2, -2), Qt.ClipOperation.IntersectClip)
        if icon_size >= 8:
            painter.drawPixmap(
                6 if self.width() >= 48 else (self.width() - icon_size) // 2,
                (self.height() - icon_size) // 2,
                svg_pixmap(icon_name, icon_size, INK_ON_DARK, self.devicePixelRatioF()),
            )
        if text:
            painter.setPen(QColor(INK_ON_DARK))
            painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter, text)

    def mouseDoubleClickEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            if self.track_type == "Battle":
                if self.timeline_editor.authored_editing_enabled and not self.timeline_editor.is_playing:
                    self.battleClipDoubleClicked.emit(self.clip_data)
                self.clipSelected.emit(self) # Also select for property view
            elif self.track_type == "Image" or self.track_type == "Audio":
                self.clipSelected.emit(self) # Selects for property view in MainWindow
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent):
        if self.timeline_editor.is_playing or not self.timeline_editor.authored_editing_enabled:
            super().mouseMoveEvent(event)
            return
        if not self._is_dragging and self.drag_mode != self.DragMode.NONE:
            # Check if drag threshold is met to start actual drag operation
            if (event.globalPosition().toPoint() - self._drag_start_global_position).manhattanLength() >= QApplication.startDragDistance():
                self._is_dragging = True
                if self.drag_mode == self.DragMode.MOVE: self.setCursor(Qt.CursorShape.ClosedHandCursor)
                elif self.drag_mode == self.DragMode.RESIZE_RIGHT: self.setCursor(Qt.CursorShape.SizeHorCursor)
        
        if self._is_dragging:
            self._handle_drag(event)
        else: # Not dragging, just update cursor for hover-over-edge resize
            can_resize = self.timeline_editor.authored_editing_enabled and self.track_type != "Battle"
            if can_resize and event.position().x() >= self.width() - RESIZE_MARGIN:
                self.setCursor(Qt.CursorShape.SizeHorCursor)
            else:
                self.setCursor(Qt.CursorShape.OpenHandCursor)
        super().mouseMoveEvent(event) # Pass event for other handling if needed

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            if self.timeline_editor.is_playing or not self.timeline_editor.authored_editing_enabled:
                event.ignore()
                return
            self._drag_start_global_position = event.globalPosition().toPoint()
            self._drag_start_scroll = self.timeline_editor._horizontal_scroll_offset_pixels
            self._drag_start_time = self.clip_data["start_time"]
            self._drag_start_width = self.width()
            self._drag_pending_start_time = None
            self._drag_pending_duration = None
            self._is_dragging = False # Reset flag, drag starts on move after threshold

            pos_x_in_label = event.position().x()
            can_resize = self.track_type != "Battle"
            if can_resize and pos_x_in_label >= self.width() - RESIZE_MARGIN:
                self.drag_mode = self.DragMode.RESIZE_RIGHT
            else:
                self.drag_mode = self.DragMode.MOVE
            
            # Let the container select the topmost clip or seek on empty lanes.
            event.ignore()
        else:
            self.drag_mode = self.DragMode.NONE # Reset for other mouse buttons
            super().mousePressEvent(event) # Let base class handle other buttons if needed

    def _handle_drag(self, event: QMouseEvent):
        if not (event.buttons() & Qt.MouseButton.LeftButton and self._is_dragging):
            self.drag_mode = self.DragMode.NONE
            self._is_dragging = False
            self._drag_pending_start_time = None
            self._drag_pending_duration = None
            return

        scroll = self.timeline_editor._horizontal_scroll_offset_pixels
        delta_x = (event.globalPosition().x() - self._drag_start_global_position.x()
                   + scroll - self._drag_start_scroll)
        pps = self.timeline_editor.effective_pixels_per_second()
        if pps <= 0:
            return
        if self.drag_mode == self.DragMode.MOVE:
            conceptual_x = max(0.0, self._drag_start_time * pps + delta_x)
            self._drag_pending_start_time = conceptual_x / pps
            self.move(int(round(conceptual_x)) - scroll, self.y())
        elif self.drag_mode == self.DragMode.RESIZE_RIGHT:
            new_width = max(MIN_CLIP_WIDTH_PX, int(round(self._drag_start_width + delta_x)))
            self._drag_pending_duration = new_width / pps
            self.setFixedWidth(new_width)

    def mouseReleaseEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            timeline = self.timeline_editor
            was_dragging = self._is_dragging
            drag_mode = self.drag_mode
            pending_start = self._drag_pending_start_time
            pending_duration = self._drag_pending_duration
            self.drag_mode = self.DragMode.NONE
            self._is_dragging = False
            self._drag_pending_start_time = None
            self._drag_pending_duration = None
            self.setCursor(Qt.CursorShape.OpenHandCursor) # Reset cursor
            if was_dragging and timeline.authored_editing_enabled and not timeline.is_playing:
                pps = timeline.effective_pixels_per_second()
                if drag_mode == self.DragMode.MOVE:
                    if pending_start is not None:
                        self.clip_data["start_time"] = max(0.0, pending_start)
                    elif pps > 0:
                        self.clip_data["start_time"] = max(
                            0.0, (self.x() + timeline._horizontal_scroll_offset_pixels) / pps
                        )
                    timeline._update_single_clip_geometry(self)
                elif drag_mode == self.DragMode.RESIZE_RIGHT:
                    if pending_duration is not None:
                        self.clip_data["duration"] = (
                            max(MIN_CLIP_WIDTH_PX / pps, pending_duration) if pps > 0 else pending_duration
                        )
                    elif pps > 0:
                        self.clip_data["duration"] = max(MIN_CLIP_WIDTH_PX, self.width()) / pps
                    timeline._update_single_clip_geometry(self)
                self.dragFinished.emit(self.clip_data)
        super().mouseReleaseEvent(event)


# --- TrackContentFrame Class ---
class TrackContentFrame(QFrame):
    assetDropped = pyqtSignal(str, QPointF) # asset_path, position within this frame
    
    def __init__(self, timeline_ref: 'TimelineEditorWidget', parent=None): # timeline_ref needed for PPS and scroll
        super().__init__(parent)
        self.timeline_editor = timeline_ref # Store reference
        self.setAcceptDrops(True)
        self.setMouseTracking(True)

    def paintEvent(self, event):
        painter = QPainter(self)
        well = QLinearGradient(0, 0, 0, self.height())
        well.setColorAt(0, QColor("#070909"))
        well.setColorAt(.5, QColor("#14191a"))
        well.setColorAt(1, QColor("#101415"))
        painter.fillRect(self.rect(), well)
        editor = self.timeline_editor
        step = editor.ruler_frame.chosen_major_tick_seconds * editor.effective_pixels_per_second()
        if step >= 1 and not reduced_decoration(self):
            painter.setPen(QColor(213, 191, 142, 30))
            x = (-editor._horizontal_scroll_offset_pixels) % step
            while x < self.width():
                painter.drawLine(round(x), 0, round(x), self.height())
                x += step
        painter.setPen(QColor("#665637"))
        painter.drawLine(0, self.height() - 1, self.width(), self.height() - 1)

    def dragEnterEvent(self, event: QDragEnterEvent):
        if self.timeline_editor.authored_editing_enabled and event.mimeData().hasFormat(ASSET_PATH_MIME_TYPE):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event: QDragMoveEvent): # Added for completeness
        if self.timeline_editor.authored_editing_enabled and event.mimeData().hasFormat(ASSET_PATH_MIME_TYPE):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent):
        if self.timeline_editor.authored_editing_enabled and event.mimeData().hasFormat(ASSET_PATH_MIME_TYPE):
            asset_path_bytes = event.mimeData().data(ASSET_PATH_MIME_TYPE)
            asset_path = asset_path_bytes.data().decode('utf-8')
            # event.position() is QPointF relative to this TrackContentFrame
            self.assetDropped.emit(asset_path, event.position())
            event.acceptProposedAction()
        else:
            event.ignore()


# --- RulerFrame Class ---
class RulerFrame(QFrame):
    def __init__(self, label_column_width: int, timeline_ref: 'TimelineEditorWidget', parent=None):
        super().__init__(parent)
        self.label_offset = label_column_width
        self.timeline_editor = timeline_ref
        self.setFixedHeight(36)
        self.setMouseTracking(True)
        self.major_tick_seconds_options = [0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600]
        self.minor_ticks_per_major = 5 # Default, adjusted dynamically
        self.major_tick_height = 10
        self.minor_tick_height = 5
        self.text_margin = 2
        self.label_font = ui_font(10, tabular=True)
        self.chosen_major_tick_seconds = 1.0 # Initialize with a float

    def format_time(self, total_seconds: float) -> str: # Ensure type hint is float if not already
        total_seconds = max(0.0, total_seconds)
        minutes = int(total_seconds // 60)
        seconds_part = total_seconds % 60 # Use this for fractional part
        seconds_int = int(seconds_part)
        
        # OLD condition:
        # if total_seconds < 10 and self.chosen_major_tick_seconds <= 2 :
        
        # NEW condition:
        if self.chosen_major_tick_seconds <= 2.0: # Show hundredths if major ticks are 2s or less (float compare)
            hundredths = int(round((seconds_part - seconds_int) * 100))
            if hundredths == 100:
                seconds_int += 1
                hundredths = 0
                if seconds_int == 60:
                    minutes += 1
                    seconds_int = 0
            # Show hundredths if they are non-zero, OR if it's exactly 0.00 and we want that precision
            if hundredths > 0 or (self.chosen_major_tick_seconds <= 1.0): # Show .00 if ticks are 1s or less
                 return f"{minutes:01}:{seconds_int:02}.{hundredths:02}"
        
        return f"{minutes:01}:{seconds_int:02}" # Default format for larger tick intervals

    def paintEvent(self, event: QPaintEvent):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#1c2020"))
        painter.setPen(QColor(BRASS_DARK))
        painter.drawLine(self.label_offset, self.height() - 1, self.width(), self.height() - 1)
        painter.setPen(QColor(INK_ON_DARK))
        painter.setFont(self.label_font)

        visible_widget_width = self.width()
        height = self.height()
        # content_start_x_on_widget is where the timeline markings begin (after track labels)
        content_start_x_on_widget = self.label_offset 

        current_pps = self.timeline_editor.effective_pixels_per_second()
        if current_pps <= 1e-6: current_pps = BASE_PIXELS_PER_SECOND # Avoid division by zero/tiny

        scroll_offset_pixels = self.timeline_editor._horizontal_scroll_offset_pixels

        # Determine optimal major tick spacing
        optimal_major_tick_spacing_px = 70 # Increased for less clutter
        major_tick_seconds_candidate = optimal_major_tick_spacing_px / current_pps
        
        self.chosen_major_tick_seconds = self.major_tick_seconds_options[-1]
        for ts_opt in self.major_tick_seconds_options:
            if ts_opt >= major_tick_seconds_candidate:
                self.chosen_major_tick_seconds = ts_opt; break
        
        current_major_tick_px = self.chosen_major_tick_seconds * current_pps
        if current_major_tick_px < 40 and self.chosen_major_tick_seconds != self.major_tick_seconds_options[-1]: # Min pixels for major tick
            idx = self.major_tick_seconds_options.index(self.chosen_major_tick_seconds)
            if idx + 1 < len(self.major_tick_seconds_options):
                self.chosen_major_tick_seconds = self.major_tick_seconds_options[idx+1]
        elif current_major_tick_px > 200 and self.chosen_major_tick_seconds != self.major_tick_seconds_options[0]: # Max pixels
            idx = self.major_tick_seconds_options.index(self.chosen_major_tick_seconds)
            if idx - 1 >= 0: self.chosen_major_tick_seconds = self.major_tick_seconds_options[idx-1]

        minor_ticks_count_per_major = self.minor_ticks_per_major
        if self.chosen_major_tick_seconds == 0.5: minor_ticks_count_per_major = 5 # 0.1s minor
        elif self.chosen_major_tick_seconds == 1: minor_ticks_count_per_major = 5 # 0.2s minor
        elif self.chosen_major_tick_seconds == 2: minor_ticks_count_per_major = 4 # 0.5s minor
        # ... add more rules if needed for other major tick values ...
        
        seconds_per_minor_tick = self.chosen_major_tick_seconds / minor_ticks_count_per_major if minor_ticks_count_per_major > 0 else self.chosen_major_tick_seconds
        minor_tick_interval_px = seconds_per_minor_tick * current_pps
        
        if minor_tick_interval_px < 4.0: # If minor ticks too dense, only draw major ticks & 0 line
            seconds_per_minor_tick = self.chosen_major_tick_seconds # Effectively no minor ticks
            minor_tick_interval_px = self.chosen_major_tick_seconds * current_pps

        last_major_label_end_x_on_widget = -float('inf')
        
        # Time corresponding to the very left edge of the scrollable content area
        view_offset_time_seconds = scroll_offset_pixels / current_pps
        
        # Start drawing ticks from the first minor tick mark that would be at or before the visible scrolled region
        start_time_for_iteration = math.floor(view_offset_time_seconds / seconds_per_minor_tick) * seconds_per_minor_tick
        if start_time_for_iteration < 0: start_time_for_iteration = 0.0

        current_time_s = start_time_for_iteration
        # Max time to draw: time at right edge of visible area + one tick interval for buffer
        max_time_to_draw_s = (scroll_offset_pixels + (visible_widget_width - content_start_x_on_widget) + minor_tick_interval_px) / current_pps


        while current_time_s <= max_time_to_draw_s + 1e-6 : # Add epsilon for float comparisons
            pixel_x_conceptual = current_time_s * current_pps # Absolute X on the conceptual timeline
            pixel_x_on_widget = content_start_x_on_widget + pixel_x_conceptual - scroll_offset_pixels

            # Optimization: if current tick is way left of widget (not just content area), skip
            if pixel_x_on_widget < -minor_tick_interval_px :
                current_time_s += seconds_per_minor_tick
                if seconds_per_minor_tick < 0.001 and current_time_s > start_time_for_iteration + 0.01: break
                continue
            
            # Only draw if the tick is within the actual drawing area of the ruler widget itself (right of labels)
            if pixel_x_on_widget >= content_start_x_on_widget and pixel_x_on_widget < visible_widget_width + minor_tick_interval_px:
                is_major_tick_time = abs(current_time_s % self.chosen_major_tick_seconds) < (seconds_per_minor_tick * 0.01) or \
                                     abs(current_time_s % self.chosen_major_tick_seconds - self.chosen_major_tick_seconds) < (seconds_per_minor_tick * 0.01)
                is_zero_time = abs(current_time_s) < (seconds_per_minor_tick * 0.01)

                tick_h = self.major_tick_height if is_major_tick_time or is_zero_time else self.minor_tick_height
                painter.drawLine(int(pixel_x_on_widget), height - tick_h, int(pixel_x_on_widget), height)

                if is_major_tick_time or is_zero_time:
                    label_text = self.format_time(current_time_s)
                    text_fm = painter.fontMetrics()
                    text_width = text_fm.horizontalAdvance(label_text)
                    
                    label_x_start_on_widget = int(pixel_x_on_widget - text_width / 2)
                    if is_zero_time:
                        label_x_start_on_widget = int(pixel_x_on_widget + self.text_margin / 2) # Position 0:00 label slightly right of tick
                    
                    # Ensure label starts within the drawable area (right of fixed labels) and doesn't overlap previous label
                    if label_x_start_on_widget >= content_start_x_on_widget and \
                       label_x_start_on_widget > last_major_label_end_x_on_widget + self.text_margin and \
                       label_x_start_on_widget + text_width < visible_widget_width - self.text_margin:
                        painter.drawText(label_x_start_on_widget, height - self.major_tick_height - self.text_margin - 1 , label_text)
                        last_major_label_end_x_on_widget = label_x_start_on_widget + text_width
            
            current_time_s += seconds_per_minor_tick
            if seconds_per_minor_tick < 0.001 and current_time_s > start_time_for_iteration + 0.01 : break


class _LaneHeader(QLabel):
    def __init__(self, name):
        super().__init__(name)
        self.setFixedWidth(TRACK_LABEL_WIDTH)
        self.setFont(heading_font(11))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#1c2020"))
        painter.setPen(QColor(BRASS_DARK))
        painter.drawLine(self.width() - 1, 0, self.width() - 1, self.height())
        painter.drawLine(0, self.height() - 1, self.width(), self.height() - 1)
        icon_size = 18
        painter.drawPixmap(
            12, (self.height() - icon_size) // 2,
            svg_pixmap(LANE_ICONS[self.text()], icon_size, INK_ON_DARK, self.devicePixelRatioF()),
        )
        painter.setFont(self.font())
        painter.setPen(QColor(INK_ON_DARK))
        painter.drawText(self.rect().adjusted(38, 0, -4, 0), Qt.AlignmentFlag.AlignVCenter, self.text())


class _BrassPlayhead(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        _paint_timeline_playhead(painter, self.width() / 2, 11, self.height())


class _TimelineFocusOverlay(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)

    def paintEvent(self, event):
        parent = self.parentWidget()
        if parent is None or not parent.hasFocus():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(FOCUS_ON_DARK), 2.0))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0), 3.0, 3.0)


# --- TimelineEditorWidget Class ---
class TimelineEditorWidget(QWidget):
    # Signals
    imageClipSelected = pyqtSignal(str)
    audioClipSelected = pyqtSignal(str)
    imageClipEnded = pyqtSignal()
    audioClipEnded = pyqtSignal()
    playbackStarted = pyqtSignal()
    playbackStopped = pyqtSignal()
    battleEncounterTriggered = pyqtSignal(dict)
    timeHovered = pyqtSignal(str)
    timelineModified = pyqtSignal()
    tokenProfileModified = pyqtSignal()
    clip_selection_changed = pyqtSignal(object) # Emits 'ClipLabel' or None
    dmRuntimeChanged = pyqtSignal()

    def __init__(self, asset_bin_ref: Union['AssetBinWidget', None] = None, 
                 token_profiles_ref: Union[dict, None] = None, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Timeline clips")
        self.current_time_seconds = 0.0
        self.timeline_clips: list[dict] = []
        self.is_playing = False
        self.is_paused = False
        self._is_continuous_play_mode = False
        self.last_playback_update_time = 0.0 # For precise delta time in update_playback
        self.activated_during_play: set[str] = set()
        self._asset_bin_ref = asset_bin_ref
        self.token_profiles = token_profiles_ref if token_profiles_ref is not None else {}

        self._zoom_level = 1.0
        self._is_zoom_dragging = False
        self._zoom_drag_start_x = 0
        self._zoom_level_at_drag_start = 1.0
        self._horizontal_scroll_offset_pixels = 0

        self.authored_editing_enabled = True
        self.selected_clip_widget: Union['ClipLabel', None] = None
        self.just_finished_battle_clip_uid: Union[str, None] = None # For handling battle resumption
        self._completed_battle_time: float | None = None
        self._completed_battle_uids: set[str] = set()
        self._active_audio_clip_uid: Union[str, None] = None
        self._audio_paused_by_timeline = False
        self._dm_runtime_state: dict[str, Any] = {
            "clip_overrides": {},
            "skip_ranges": [],
            "meta": {},
        }

        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(0,0,0,0)
        self.main_layout.setSpacing(0)

        self.timeline_area_container = QWidget()
        self.timeline_area_container.setMouseTracking(True)
        self.timeline_area_container.installEventFilter(self)
        self.timeline_area_layout = QVBoxLayout(self.timeline_area_container)
        self.timeline_area_layout.setContentsMargins(0,0,0,0)
        self.timeline_area_layout.setSpacing(0)
        self.main_layout.addWidget(self.timeline_area_container)

        self.h_scrollbar = QScrollBar(Qt.Orientation.Horizontal)
        self.h_scrollbar.valueChanged.connect(self.handle_horizontal_scroll)
        self.main_layout.addWidget(self.h_scrollbar)
        self._focus_overlay = _TimelineFocusOverlay(self)
        self._focus_overlay.raise_()

        self.ruler_frame = RulerFrame(TRACK_LABEL_WIDTH, self) # RulerFrame needs 'TimelineEditorWidget' type hint
        self.timeline_area_layout.addWidget(self.ruler_frame)

        self.tracks_area_widget = QWidget()
        self.tracks_layout = QVBoxLayout(self.tracks_area_widget)
        self.tracks_layout.setContentsMargins(0,0,0,0)
        self.tracks_layout.setSpacing(0)
        self.timeline_area_layout.addWidget(self.tracks_area_widget)
        
        self.track_content_frames: dict[str, 'TrackContentFrame'] = {} # TrackContentFrame needs 'TimelineEditorWidget' type hint
        self.image_track_widget, self.image_content_frame = self._create_track_widget("Image")
        self.audio_track_widget, self.audio_content_frame = self._create_track_widget("Audio")
        self.battle_track_widget, self.battle_content_frame = self._create_track_widget("Battle")
        
        for tn, cfw in [("Image", self.image_content_frame), ("Audio", self.audio_content_frame), ("Battle", self.battle_content_frame)]:
            self.track_content_frames[tn] = cfw
        
        self.image_content_frame.assetDropped.connect(self.handle_image_drop)
        self.audio_content_frame.assetDropped.connect(self.handle_audio_drop)

        for track in (self.image_track_widget, self.audio_track_widget, self.battle_track_widget):
            self.tracks_layout.addWidget(track, 1)

        self.playhead = _BrassPlayhead(self.timeline_area_container)
        self.playhead.hide()

        self.playback_timer = QTimer(self)
        self.playback_timer.setInterval(PLAYBACK_TIMER_INTERVAL_MS)
        self.playback_timer.timeout.connect(self.update_playback) # This line requires update_playback to be a method
        
        QTimer.singleShot(0, self.reset_playhead)
        QTimer.singleShot(10, self._update_timeline_visuals)

    def set_authored_editing_enabled(self, enabled: bool):
        if self.authored_editing_enabled != enabled:
            self.authored_editing_enabled = enabled
            self._update_all_clip_geometries()
            for clip in self.timeline_clips:
                clip["widget"].refresh_caption()

    @staticmethod
    def _clamp_unit_float(value: Any, default: float = 1.0) -> float:
        try:
            numeric_value = float(value)
        except (TypeError, ValueError):
            return default
        return max(0.0, min(1.0, numeric_value))

    def _clip_uid(self, clip_data: dict) -> str:
        clip_uid = clip_data.get("id")
        if isinstance(clip_uid, str) and clip_uid:
            return clip_uid
        clip_path = clip_data.get("path")
        if isinstance(clip_path, str) and clip_path:
            return clip_path
        clip_name = clip_data.get("name")
        if isinstance(clip_name, str) and clip_name:
            return clip_name
        return str(id(clip_data))

    def _normalize_dm_runtime_state(self, state: dict[str, Any]) -> dict[str, Any]:
        normalized: dict[str, Any] = {"clip_overrides": {}, "skip_ranges": [], "meta": {}}
        if not isinstance(state, dict):
            return normalized

        raw_overrides = state.get("clip_overrides", {})
        if isinstance(raw_overrides, dict):
            for clip_uid, override in raw_overrides.items():
                if not isinstance(clip_uid, str) or not clip_uid or not isinstance(override, dict):
                    continue
                normalized_override: dict[str, Any] = {}
                if "hidden" in override:
                    normalized_override["hidden"] = bool(override.get("hidden"))
                if "start_time" in override:
                    try:
                        normalized_override["start_time"] = max(0.0, float(override.get("start_time")))
                    except (TypeError, ValueError):
                        pass
                if "duration" in override:
                    try:
                        normalized_override["duration"] = max(0.01, float(override.get("duration")))
                    except (TypeError, ValueError):
                        pass
                if "volume" in override:
                    normalized_override["volume"] = self._clamp_unit_float(override.get("volume"))
                if "battle_music_volume" in override:
                    normalized_override["battle_music_volume"] = self._clamp_unit_float(
                        override.get("battle_music_volume")
                    )
                if "battle_music_loop" in override:
                    normalized_override["battle_music_loop"] = bool(override.get("battle_music_loop"))
                if normalized_override:
                    normalized["clip_overrides"][clip_uid] = normalized_override

        raw_ranges = state.get("skip_ranges", [])
        if isinstance(raw_ranges, list):
            for index, raw_range in enumerate(raw_ranges):
                if not isinstance(raw_range, dict):
                    continue
                try:
                    start_time = float(raw_range.get("start"))
                    end_time = float(raw_range.get("end"))
                except (TypeError, ValueError):
                    continue
                if end_time <= start_time:
                    continue
                range_id = raw_range.get("id")
                if not isinstance(range_id, str) or not range_id:
                    range_id = f"range_{index}"
                normalized["skip_ranges"].append(
                    {
                        "id": range_id,
                        "start": max(0.0, start_time),
                        "end": max(0.0, end_time),
                        "enabled": bool(raw_range.get("enabled", True)),
                    }
                )

        raw_meta = state.get("meta", {})
        if isinstance(raw_meta, dict):
            normalized["meta"] = {str(key): value for key, value in raw_meta.items()}
        return normalized

    def _get_clip_override(self, clip_uid: str) -> dict[str, Any]:
        clip_overrides = self._dm_runtime_state.get("clip_overrides", {})
        if isinstance(clip_overrides, dict):
            override = clip_overrides.get(clip_uid)
            if isinstance(override, dict):
                return override
        return {}

    def _battle_clip_duration_seconds(self) -> float:
        current_pps = self.effective_pixels_per_second()
        if current_pps <= 1e-6:
            return 0.01
        return BATTLE_CLIP_WIDTH / current_pps

    def _is_clip_effectively_visible(self, clip_data: dict) -> bool:
        clip_uid = self._clip_uid(clip_data)
        override = self._get_clip_override(clip_uid)
        enabled = bool(clip_data.get("enabled", True))
        return not override["hidden"] if "hidden" in override else enabled

    def _effective_clip_start(self, clip_data: dict) -> float:
        clip_uid = self._clip_uid(clip_data)
        override = self._get_clip_override(clip_uid)
        if "start_time" in override:
            try:
                return max(0.0, float(override["start_time"]))
            except (TypeError, ValueError):
                return 0.0
        try:
            return max(0.0, float(clip_data.get("start_time", 0.0)))
        except (TypeError, ValueError):
            return 0.0

    def _effective_clip_duration(self, clip_data: dict) -> float:
        if clip_data.get("track") == "Battle":
            return self._battle_clip_duration_seconds()
        clip_uid = self._clip_uid(clip_data)
        override = self._get_clip_override(clip_uid)
        if "duration" in override:
            try:
                return max(0.01, float(override["duration"]))
            except (TypeError, ValueError):
                return DEFAULT_CLIP_DURATION_SECONDS
        try:
            return max(0.01, float(clip_data.get("duration", DEFAULT_CLIP_DURATION_SECONDS)))
        except (TypeError, ValueError):
            return DEFAULT_CLIP_DURATION_SECONDS

    def _effective_audio_volume(self, clip_data: dict) -> float:
        clip_uid = self._clip_uid(clip_data)
        override = self._get_clip_override(clip_uid)
        if "volume" in override:
            return self._clamp_unit_float(override["volume"])
        return self._clamp_unit_float(clip_data.get("volume", 1.0))

    def _effective_battle_music_volume(self, clip_data: dict) -> float:
        clip_uid = self._clip_uid(clip_data)
        override = self._get_clip_override(clip_uid)
        if "battle_music_volume" in override:
            return self._clamp_unit_float(override["battle_music_volume"])
        return self._clamp_unit_float(clip_data.get("battle_music_volume", 1.0))

    def _effective_battle_music_loop(self, clip_data: dict) -> bool:
        clip_uid = self._clip_uid(clip_data)
        override = self._get_clip_override(clip_uid)
        if "battle_music_loop" in override:
            return bool(override["battle_music_loop"])
        return bool(clip_data.get("battle_music_loop", True))

    def _effective_clip_entries(self) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        for clip_data in self.timeline_clips:
            if not isinstance(clip_data, dict):
                continue
            clip_uid = self._clip_uid(clip_data)
            start_time = self._effective_clip_start(clip_data)
            duration = self._effective_clip_duration(clip_data)
            track_type = clip_data.get("track")
            entries.append(
                {
                    "clip_uid": clip_uid,
                    "clip_data": clip_data,
                    "track_type": track_type,
                    "start_time": start_time,
                    "duration": duration,
                    "end_time": start_time + duration,
                    "is_visible": self._is_clip_effectively_visible(clip_data),
                    "audio_volume": self._effective_audio_volume(clip_data),
                    "battle_music_volume": self._effective_battle_music_volume(clip_data),
                    "battle_music_loop": self._effective_battle_music_loop(clip_data),
                }
            )
        entries.sort(key=lambda entry: (entry["start_time"], str(entry["clip_uid"])))
        return entries

    def _merged_skip_ranges(self) -> list[dict[str, float]]:
        raw_ranges = self._dm_runtime_state.get("skip_ranges", [])
        normalized_ranges: list[dict[str, float]] = []
        if isinstance(raw_ranges, list):
            for raw_range in raw_ranges:
                if not isinstance(raw_range, dict) or not bool(raw_range.get("enabled", True)):
                    continue
                try:
                    start_value = float(raw_range.get("start"))
                    end_value = float(raw_range.get("end"))
                except (TypeError, ValueError):
                    continue
                if end_value <= start_value:
                    continue
                normalized_ranges.append({"start": max(0.0, start_value), "end": max(0.0, end_value)})

        normalized_ranges.sort(key=lambda item: item["start"])
        merged_ranges: list[dict[str, float]] = []
        for item in normalized_ranges:
            if not merged_ranges:
                merged_ranges.append(item)
                continue
            previous = merged_ranges[-1]
            if item["start"] <= previous["end"] + 1e-5:
                previous["end"] = max(previous["end"], item["end"])
            else:
                merged_ranges.append(item)
        return merged_ranges

    def _apply_skip_ranges_to_time(
        self,
        base_time: float,
        merged_ranges: list[dict[str, float]] | None = None,
    ) -> float:
        resolved_time = max(0.0, base_time)
        if merged_ranges is None:
            merged_ranges = self._merged_skip_ranges()
        moved = True
        while moved:
            moved = False
            for merged_range in merged_ranges:
                if merged_range["start"] <= resolved_time < merged_range["end"]:
                    resolved_time = merged_range["end"]
                    moved = True
                    break
        return resolved_time

    def _stop_timeline_audio(self, *, stop_if_busy_untracked: bool = False) -> bool:
        timeline_owns_audio = bool(self._active_audio_clip_uid or self._audio_paused_by_timeline)
        stopped = False
        if pygame.mixer.get_init() and (
            timeline_owns_audio or (stop_if_busy_untracked and pygame.mixer.music.get_busy())
        ):
            try:
                pygame.mixer.music.stop()
            except pygame.error:
                pass
            stopped = True
        self._audio_paused_by_timeline = False
        self._active_audio_clip_uid = None
        if stopped:
            self.audioClipEnded.emit()
        return stopped

    def _sync_live_audio_volume_if_needed(self):
        if not self._active_audio_clip_uid:
            return
        if not pygame.mixer.get_init():
            return
        active_uid = self._active_audio_clip_uid
        active_clip = self.get_clip_by_id(active_uid)
        if not isinstance(active_clip, dict) or not self._is_clip_effectively_visible(active_clip):
            self._stop_timeline_audio()
            self.activated_during_play.discard(active_uid)
            return
        start_time = self._effective_clip_start(active_clip)
        end_time = start_time + self._effective_clip_duration(active_clip)
        if not (start_time - 1e-5 <= self.current_time_seconds < end_time - 1e-5):
            self._stop_timeline_audio()
            self.activated_during_play.discard(active_uid)
            return
        if pygame.mixer.music.get_busy() or self._audio_paused_by_timeline:
            try:
                pygame.mixer.music.set_volume(self._effective_audio_volume(active_clip))
            except pygame.error:
                pass

    def _reconcile_activated_clips_after_runtime_change(self) -> None:
        if not self.activated_during_play:
            return
        for entry in self._effective_clip_entries():
            uid = entry["clip_uid"]
            if uid not in self.activated_during_play or uid in self._completed_battle_uids:
                continue
            if not entry["is_visible"] or self.current_time_seconds < entry["start_time"] - 1e-5:
                self.activated_during_play.discard(uid)

    def set_dm_runtime_state(self, state: dict) -> None:
        normalized_state = self._normalize_dm_runtime_state(state if isinstance(state, dict) else {})
        if normalized_state == self._dm_runtime_state:
            return
        self._dm_runtime_state = normalized_state
        self._update_timeline_visuals()
        self.dmRuntimeChanged.emit()
        self._trigger_image_preview_at_current_time()
        self._sync_live_audio_volume_if_needed()
        self._reconcile_activated_clips_after_runtime_change()

    def get_dm_runtime_state(self) -> dict:
        return copy.deepcopy(self._dm_runtime_state)

    def reset_dm_runtime_state(self) -> None:
        empty_state = {"clip_overrides": {}, "skip_ranges": [], "meta": {}}
        if self._dm_runtime_state == empty_state:
            return
        self._dm_runtime_state = empty_state
        self._update_timeline_visuals()
        self.dmRuntimeChanged.emit()
        self._trigger_image_preview_at_current_time()
        self._sync_live_audio_volume_if_needed()
        self._reconcile_activated_clips_after_runtime_change()

    def has_dm_runtime_overrides(self) -> bool:
        return bool(self._dm_runtime_state["clip_overrides"] or self._dm_runtime_state["skip_ranges"])

    def _iter_promotable_clip_changes(self):
        for clip in self.timeline_clips:
            override = self._get_clip_override(self._clip_uid(clip))
            if not override:
                continue

            track = clip.get("track")
            fields = {"start_time": float(clip.get("start_time", 0.0))}
            if track != "Battle":
                fields["duration"] = float(clip.get("duration", DEFAULT_CLIP_DURATION_SECONDS))
            if track == "Audio":
                fields["volume"] = self._clamp_unit_float(clip.get("volume", 1.0))
            if track == "Battle":
                fields["battle_music_volume"] = self._clamp_unit_float(clip.get("battle_music_volume", 1.0))
                fields["battle_music_loop"] = bool(clip.get("battle_music_loop", True))
            changes = {
                field: override[field]
                for field, authored_value in fields.items()
                if field in override and override[field] != authored_value
            }
            if "hidden" in override and override["hidden"] == bool(clip.get("enabled", True)):
                changes["enabled"] = not override["hidden"]
            if changes:
                yield clip, changes

    def summarize_dm_runtime_overrides(self) -> dict[str, Any]:
        changes = list(self._iter_promotable_clip_changes())
        return {
            "changed_clip_count": len(changes),
            "changed_field_count": sum(len(fields) for _, fields in changes),
            "skip_range_count": sum(
                1 for entry in self._dm_runtime_state["skip_ranges"]
                if entry["enabled"] and entry["end"] > entry["start"]
            ),
            "has_any_runtime_state": self.has_dm_runtime_overrides(),
        }

    def snapshot_authored_and_runtime_state(self) -> tuple[list[dict], dict]:
        return copy.deepcopy(self.get_timeline_data_for_save()), self.get_dm_runtime_state()

    def restore_authored_and_runtime_state(self, snapshot: tuple[list[dict], dict]) -> None:
        clips, runtime = copy.deepcopy(snapshot)
        for live_clip, authored_clip in zip(self.timeline_clips, clips, strict=True):
            widget = live_clip.get("widget")
            live_clip.clear()
            live_clip.update(authored_clip)
            if widget is not None:
                live_clip["widget"] = widget
        self._dm_runtime_state = runtime
        self._update_timeline_visuals()
        self.dmRuntimeChanged.emit()
        self._trigger_image_preview_at_current_time()
        self._sync_live_audio_volume_if_needed()

    def get_dm_clip_snapshot(self) -> list[dict]:
        snapshots: list[dict] = []
        for entry in self._effective_clip_entries():
            clip_data = entry["clip_data"]
            snapshots.append(
                {
                    "id": entry["clip_uid"],
                    "name": clip_data.get("name", "Unnamed"),
                    "track": clip_data.get("track"),
                    "path": clip_data.get("path"),
                    "battle_music_path": clip_data.get("battle_music_path"),
                    "enabled": bool(clip_data.get("enabled", True)),
                    "start_time": float(clip_data.get("start_time", 0.0)),
                    "duration": float(
                        clip_data.get("duration", DEFAULT_CLIP_DURATION_SECONDS)
                        if clip_data.get("track") != "Battle"
                        else 0.0
                    ),
                    "volume": self._clamp_unit_float(clip_data.get("volume", 1.0)),
                    "battle_music_volume": self._clamp_unit_float(clip_data.get("battle_music_volume", 1.0)),
                    "battle_music_loop": bool(clip_data.get("battle_music_loop", True)),
                    "effective_start_time": entry["start_time"],
                    "effective_duration": entry["duration"],
                    "effective_visible": entry["is_visible"],
                    "effective_volume": entry["audio_volume"],
                    "effective_battle_music_volume": entry["battle_music_volume"],
                    "effective_battle_music_loop": entry["battle_music_loop"],
                }
            )
        return snapshots

    def apply_dm_runtime_to_timeline(self) -> dict:
        changes = list(self._iter_promotable_clip_changes())
        for clip, fields in changes:
            clip.update(fields)

        self._dm_runtime_state["clip_overrides"] = {}
        self._update_timeline_visuals()
        self.dmRuntimeChanged.emit()
        self._trigger_image_preview_at_current_time()
        self._sync_live_audio_volume_if_needed()
        if changes:
            self.timelineModified.emit()
        return {
            "clips_updated": len(changes),
            "fields_updated": sum(len(fields) for _, fields in changes),
        }

    def get_clip_by_id(self, clip_uid: str) -> Union[dict, None]:
        for clip_data in self.timeline_clips:
            if self._clip_uid(clip_data) == clip_uid:
                return clip_data
        return None

    def get_effective_battle_music_volume_for_clip(self, clip_uid: str) -> float:
        clip_data = self.get_clip_by_id(clip_uid)
        if not isinstance(clip_data, dict):
            return 1.0
        return self._effective_battle_music_volume(clip_data)

    # --- Start of methods that were previously unindented ---
    # Ensure these are all indented to be part of TimelineEditorWidget

    @pyqtSlot(int)
    def handle_horizontal_scroll(self, value: int):
        if self._horizontal_scroll_offset_pixels != value:
            self._horizontal_scroll_offset_pixels = value
            self.ruler_frame.update()
            self._update_all_clip_geometries()
            self.set_playhead_position(self.current_time_seconds)
            current_mouse_pos = QCursor.pos()
            widget_under_mouse = QApplication.widgetAt(current_mouse_pos)
            if widget_under_mouse == self.timeline_area_container or \
               (widget_under_mouse and self.timeline_area_container.isAncestorOf(widget_under_mouse)): # type: ignore
                fake_event_pos = self.timeline_area_container.mapFromGlobal(current_mouse_pos)
                self.handleContainerMouseMove(QMouseEvent(QEvent.Type.MouseMove, QPointF(fake_event_pos), Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))

    def _update_horizontal_scrollbar_range(self):
        if not hasattr(self, 'h_scrollbar'): return
        visible_content_width = self.timeline_area_container.width() - TRACK_LABEL_WIDTH
        if visible_content_width <= 0:
            self.h_scrollbar.setVisible(False)
            self.h_scrollbar.setMaximum(0)
            if self._horizontal_scroll_offset_pixels != 0: self._horizontal_scroll_offset_pixels = 0
            if self.h_scrollbar.value() !=0: self.h_scrollbar.setValue(0)
            return
        current_pps = self.effective_pixels_per_second()
        conceptual_timeline_width_pixels = max((
            int(self._effective_clip_start(clip) * current_pps) + clip["widget"].width()
            for clip in self.timeline_clips
        ), default=0)
        if conceptual_timeline_width_pixels > visible_content_width:
            self.h_scrollbar.setVisible(True)
            self.h_scrollbar.setMinimum(0)
            max_scroll_val = conceptual_timeline_width_pixels - visible_content_width
            self.h_scrollbar.setMaximum(max_scroll_val)
            self.h_scrollbar.setPageStep(int(visible_content_width * 0.9))
            current_val_before_clamp = self._horizontal_scroll_offset_pixels
            self._horizontal_scroll_offset_pixels = max(0, min(self._horizontal_scroll_offset_pixels, max_scroll_val))
            if self.h_scrollbar.value() != self._horizontal_scroll_offset_pixels:
                 self.h_scrollbar.setValue(self._horizontal_scroll_offset_pixels)
            elif current_val_before_clamp != self._horizontal_scroll_offset_pixels:
                self.ruler_frame.update()
                self._update_all_clip_geometries()
                self.set_playhead_position(self.current_time_seconds)
        else:
            self.h_scrollbar.setVisible(False)
            self.h_scrollbar.setMaximum(0)
            if self._horizontal_scroll_offset_pixels != 0:
                self._horizontal_scroll_offset_pixels = 0
                self.ruler_frame.update()
                self._update_all_clip_geometries()
                self.set_playhead_position(self.current_time_seconds)
            if self.h_scrollbar.value() != 0:
                self.h_scrollbar.setValue(0)

    def effective_pixels_per_second(self) -> float:
        return BASE_PIXELS_PER_SECOND * self._zoom_level

    def _update_timeline_visuals(self):
        self.ruler_frame.update()
        self._update_all_clip_geometries()
        self.set_playhead_position(self.current_time_seconds)
        self._update_horizontal_scrollbar_range()
        if self.selected_clip_widget:
            self.clip_selection_changed.emit(self.selected_clip_widget)

    def _update_single_clip_geometry(self, clip_widget: 'ClipLabel'):
        if not clip_widget: return
        clip_data = clip_widget.clip_data
        start_time = (
            clip_widget._drag_pending_start_time
            if clip_widget._is_dragging and clip_widget._drag_pending_start_time is not None
            else self._effective_clip_start(clip_data)
        )
        duration = (
            clip_widget._drag_pending_duration
            if clip_widget._is_dragging and clip_widget._drag_pending_duration is not None
            else self._effective_clip_duration(clip_data)
        )
        track_type = clip_data['track']
        current_pps = self.effective_pixels_per_second()
        conceptual_x_abs = int(round(start_time * current_pps))
        new_x_on_frame = conceptual_x_abs - self._horizontal_scroll_offset_pixels
        new_width = BATTLE_CLIP_WIDTH if track_type == "Battle" else \
                    max(MIN_CLIP_WIDTH_PX, int(round(duration * current_pps)))
        parent_frame = clip_widget.parentWidget()
        if not parent_frame: return
        clip_height = max(10, parent_frame.height() - (VERTICAL_MARGIN * 2)) if parent_frame.height() > VERTICAL_MARGIN * 2 else 30
        clip_widget.setFixedSize(new_width, clip_height)
        clip_widget.move(new_x_on_frame, clip_data.get('y', VERTICAL_MARGIN))
        clip_widget.set_runtime_hidden(not self._is_clip_effectively_visible(clip_data))

    def _update_all_clip_geometries(self):
        for lane in self.track_content_frames.values():
            lane.update()
        for clip_data in self.timeline_clips:
            widget = cast(Union['ClipLabel', None], clip_data.get("widget"))
            if widget: self._update_single_clip_geometry(widget)

    @staticmethod
    def format_time_to_mmss_hund(seconds_float: float) -> str:
        if not isinstance(seconds_float, (int, float)) or seconds_float < 0: return "0:00.00"
        minutes = int(seconds_float // 60); remaining_seconds = seconds_float % 60
        seconds_int = int(remaining_seconds); hundredths = int(round((remaining_seconds - seconds_int) * 100))
        if hundredths == 100 : seconds_int += 1; hundredths = 0
        if seconds_int == 60: minutes +=1; seconds_int = 0
        return f"{minutes}:{seconds_int:02}.{hundredths:02}"

    @staticmethod
    def parse_time_to_seconds(time_str: str) -> Union[float, None]:
        if not time_str: return None
        try:
            minutes = 0; sec_ms_part = ""
            colon_parts = time_str.split(':')
            if len(colon_parts) == 1: sec_ms_part = colon_parts[0]
            elif len(colon_parts) == 2:
                if colon_parts[0]: minutes = int(colon_parts[0])
                sec_ms_part = colon_parts[1]
            else: raise ValueError("Invalid time format: too many colons")
            seconds = 0; hundredths = 0
            if not sec_ms_part.strip():
                if minutes > 0: pass
                else: raise ValueError("Invalid seconds/hundredths part")
            dot_parts = sec_ms_part.split('.')
            if len(dot_parts) == 1:
                if sec_ms_part: seconds = int(sec_ms_part)
            elif len(dot_parts) == 2:
                seconds_str, hundredths_str = dot_parts[0], dot_parts[1]
                if seconds_str: seconds = int(seconds_str)
                if len(hundredths_str) == 1: hundredths = int(hundredths_str) * 10
                elif len(hundredths_str) >= 2: hundredths = int(hundredths_str[:2])
            else: raise ValueError("Invalid time format: too many dots")
            if not (0 <= minutes and 0 <= seconds < 60 and 0 <= hundredths < 100):
                raise ValueError("Time component out of valid range")
            return float(minutes * 60 + seconds + hundredths / 100.0)
        except ValueError as e: print(f"Error parsing time string '{time_str}': {e}"); return None
        except Exception as e: print(f"Unexpected error parsing time string '{time_str}': {e}"); traceback.print_exc(); return None

    def _reset_playback_seek_state(self):
        self._stop_timeline_audio(stop_if_busy_untracked=False)
        self.activated_during_play.clear()
        self.just_finished_battle_clip_uid = None
        self._completed_battle_time = None
        self._completed_battle_uids.clear()

    @pyqtSlot(object)
    def handle_clip_label_selected(self, clip_widget: Union['ClipLabel', None], *, scroll=True):
        if self.is_playing:
            return
        if self.selected_clip_widget is not clip_widget:
            if self.selected_clip_widget is not None:
                self.selected_clip_widget.set_selected(False)
            self.selected_clip_widget = clip_widget
            if clip_widget is not None:
                clip_widget.set_selected(True)
        if clip_widget is not None:
            self.current_time_seconds = self._effective_clip_start(clip_widget.clip_data)
            if scroll:
                self._ensure_time_visible(self.current_time_seconds)
            self.set_playhead_position(self.current_time_seconds)
            self.timeHovered.emit(self.format_time_precise(self.current_time_seconds))
            self._reset_playback_seek_state()
            self._trigger_image_preview_at_current_time()
        self.clip_selection_changed.emit(clip_widget)

    @pyqtSlot()
    def edit_selected_encounter(self):
        widget = self.selected_clip_widget
        if (widget is not None and widget.track_type == "Battle"
                and self.authored_editing_enabled and not self.is_playing):
            widget.battleClipDoubleClicked.emit(widget.clip_data)

    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            if self.timeline_clips and not self.is_playing:
                clips = sorted(self.timeline_clips, key=lambda clip: (
                    self._effective_clip_start(clip), tuple(LANE_ICONS).index(clip["track"])
                ))
                step = 1 if key == Qt.Key.Key_Right else -1
                widgets = [clip["widget"] for clip in clips]
                current = self.selected_clip_widget
                index = widgets.index(current) if current in widgets else (-1 if step == 1 else 0)
                self.handle_clip_label_selected(widgets[(index + step) % len(widgets)])
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.edit_selected_encounter()
        elif key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_selected_clip()
        else:
            super().keyPressEvent(event)
            return
        event.accept()

    def _ensure_time_visible(self, time_seconds: float):
        if not hasattr(self, 'h_scrollbar') or not self.h_scrollbar.isVisible(): return
        current_pps = self.effective_pixels_per_second()
        conceptual_x_abs = int(time_seconds * current_pps)
        visible_content_width = self.timeline_area_container.width() - TRACK_LABEL_WIDTH
        if visible_content_width <=0: return
        current_scroll = self._horizontal_scroll_offset_pixels
        new_scroll = current_scroll
        scroll_margin = int(visible_content_width * 0.1) 
        if scroll_margin < PLAYHEAD_WIDTH * 2 : scroll_margin = PLAYHEAD_WIDTH * 2
        if conceptual_x_abs < current_scroll + scroll_margin:
            new_scroll = conceptual_x_abs - scroll_margin
        elif conceptual_x_abs > current_scroll + visible_content_width - scroll_margin - PLAYHEAD_WIDTH:
            new_scroll = conceptual_x_abs - visible_content_width + scroll_margin + PLAYHEAD_WIDTH
        new_scroll = max(0, min(new_scroll, self.h_scrollbar.maximum()))
        if self.h_scrollbar.value() != new_scroll:
            self.h_scrollbar.setValue(new_scroll)

    def eventFilter(self, source: QObject, event: QEvent) -> bool:
        if source == self.timeline_area_container and isinstance(event, QMouseEvent):
            mouse_event = cast(QMouseEvent, event)
            if event.type() == QEvent.Type.MouseMove:
                if self._is_zoom_dragging: self.handleRulerZoomDrag(mouse_event); return True
                else: self.handleContainerMouseMove(mouse_event); return True
            elif event.type() == QEvent.Type.MouseButtonPress:
                if mouse_event.button() == Qt.MouseButton.LeftButton:
                    if self.ruler_frame.geometry().contains(mouse_event.pos()) and not self.is_playing:
                        self.startRulerZoomDrag(mouse_event) 
                    if not self._is_zoom_dragging: 
                        return self.handleContainerMousePress(mouse_event)
                    else: return True 
            elif event.type() == QEvent.Type.MouseButtonRelease:
                 if self._is_zoom_dragging and mouse_event.button() == Qt.MouseButton.LeftButton:
                     self.stopRulerZoomDrag(mouse_event); return True
            elif event.type() == QEvent.Type.Leave:
                self.timeHovered.emit("");
                if self._is_zoom_dragging: self.stopRulerZoomDrag(mouse_event)
                return True
        return super().eventFilter(source, event)

    def format_time_precise(self, total_seconds: float) -> str:
        return TimelineEditorWidget.format_time_to_mmss_hund(total_seconds)

    def handleContainerMouseMove(self, event: QMouseEvent):
        pos_x_on_widget = event.position().x()
        current_pps = self.effective_pixels_per_second()
        if current_pps <= 0: return
        if pos_x_on_widget >= TRACK_LABEL_WIDTH:
            conceptual_pos_x_in_content = (pos_x_on_widget - TRACK_LABEL_WIDTH) + self._horizontal_scroll_offset_pixels
            time_at_cursor = max(0.0, conceptual_pos_x_in_content / current_pps)
            self.timeHovered.emit(self.format_time_precise(time_at_cursor))
        else: self.timeHovered.emit("")

    def handleContainerMousePress(self, event: QMouseEvent) -> bool:
        if self.is_playing: return False
        pos_x_on_widget = event.position().x()
        current_pps = self.effective_pixels_per_second()
        if current_pps <= 0: return False
        is_on_ruler = self.ruler_frame.geometry().contains(event.pos())
        is_on_track_grid_content_area = pos_x_on_widget >= TRACK_LABEL_WIDTH and event.pos().y() > self.ruler_frame.height()
        if not (is_on_ruler or is_on_track_grid_content_area): return False
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        target = self.timeline_area_container.childAt(event.pos()) if is_on_track_grid_content_area else None
        if isinstance(target, ClipLabel):
            # Keep the viewport anchored under the pointer during selection and dragging.
            self.handle_clip_label_selected(target, scroll=False)
        else:
            if self.selected_clip_widget is not None:
                self.handle_clip_label_selected(None)
            self.current_time_seconds = max(
                0.0, (pos_x_on_widget - TRACK_LABEL_WIDTH + self._horizontal_scroll_offset_pixels) / current_pps
            )
            self._ensure_time_visible(self.current_time_seconds)
            self.set_playhead_position(self.current_time_seconds)
            self.timeHovered.emit(self.format_time_precise(self.current_time_seconds))
            self._reset_playback_seek_state()
            self._trigger_image_preview_at_current_time()
        return True

    def startRulerZoomDrag(self, event: QMouseEvent):
        if self.is_playing: return # Don't zoom during playback

        self._is_zoom_dragging = True
        self._zoom_drag_start_x = event.position().x() # X pos relative to timeline_area_container
        self._zoom_level_at_drag_start = self._zoom_level
        
        # Calculate and store the time under the cursor at the start of the zoom drag
        mouse_x_in_content_area = self._zoom_drag_start_x - TRACK_LABEL_WIDTH
        if mouse_x_in_content_area < 0: mouse_x_in_content_area = 0 # Clamp to content area start
            
        current_pps = self.effective_pixels_per_second()
        if current_pps > 1e-6:
            conceptual_mouse_x = mouse_x_in_content_area + self._horizontal_scroll_offset_pixels
            self._zoom_anchor_time_seconds = conceptual_mouse_x / current_pps
        else: # Should not happen if PPS is always positive
            self._zoom_anchor_time_seconds = self.current_time_seconds # Fallback

        self._zoom_anchor_mouse_x_on_screen = mouse_x_in_content_area # Store screen X relative to content start

        QApplication.setOverrideCursor(Qt.CursorShape.SizeHorCursor)

    def handleRulerZoomDrag(self, event: QMouseEvent):
        if not self._is_zoom_dragging: return

        # 1. Calculate new zoom level (as before)
        delta_x_from_drag_start_point = event.position().x() - self._zoom_drag_start_x # How far mouse moved from initial click
        new_zoom_level = self._zoom_level_at_drag_start * math.exp(delta_x_from_drag_start_point * ZOOM_SENSITIVITY)
        new_zoom_level = max(MIN_ZOOM_LEVEL, min(MAX_ZOOM_LEVEL, new_zoom_level))

        if abs(new_zoom_level - self._zoom_level) < 1e-5: # If zoom hasn't changed meaningfully
            return

        old_pps = self.effective_pixels_per_second() # PPS before zoom change

        # Update the zoom level
        self._zoom_level = new_zoom_level
        new_pps = self.effective_pixels_per_second() # PPS after zoom change

        if new_pps <= 1e-6 : return # Avoid division by zero if something went wrong

        # 2. Calculate the new conceptual X position of our anchor time
        new_conceptual_x_of_anchor_time = self._zoom_anchor_time_seconds * new_pps

        # 3. Calculate the new scroll offset to keep the anchor time at the same screen X
        # self._zoom_anchor_mouse_x_on_screen was mouse_x_in_content_area at drag start
        new_scroll_offset = new_conceptual_x_of_anchor_time - self._zoom_anchor_mouse_x_on_screen
        
        # Clamp the new scroll offset (important BEFORE assigning to self._horizontal_scroll_offset_pixels)
        # To clamp, we first need to know the new scrollbar maximum based on the new zoom
        # This creates a slight dependency: _update_horizontal_scrollbar_range uses _zoom_level
        # and then we use its result to clamp the scroll offset.
        
        # Temporarily set the new scroll offset to calculate the correct scrollbar range
        # (This is a bit of a dance, might need refinement if it causes issues)
        # Store old scroll offset to see if it actually needs to change due to anchoring
        # old_scroll_pixels_val = self._horizontal_scroll_offset_pixels
        
        self._horizontal_scroll_offset_pixels = int(round(new_scroll_offset))
        
        # Now, update the scrollbar range, which might further clamp _horizontal_scroll_offset_pixels
        # _update_horizontal_scrollbar_range will use the new self._zoom_level
        # and also clamp self._horizontal_scroll_offset_pixels if it's out of new bounds
        self._update_horizontal_scrollbar_range() 
        
        # The scrollbar valueChanged signal might fire here if setValue was called within _update_horizontal_scrollbar_range
        # and if that signal updates visuals, we might get a double update.
        # For now, let's proceed and call _update_timeline_visuals explicitly.
        # _update_timeline_visuals will use the (potentially clamped) self._horizontal_scroll_offset_pixels

        self._update_timeline_visuals() # Redraw everything with new zoom and new scroll
        
        # Update hover time display based on current actual mouse position
        self.handleContainerMouseMove(event)

    def stopRulerZoomDrag(self, event: QMouseEvent):
        if not self._is_zoom_dragging: return
        self._is_zoom_dragging = False; QApplication.restoreOverrideCursor()

    def reset_playhead(self):
        self.set_playhead_position(self.current_time_seconds)
        self.playhead.show(); self.playhead.raise_()

    def set_playhead_position(self, time_seconds: float):
        current_pps = self.effective_pixels_per_second()
        if current_pps <= 0: return
        conceptual_x_abs = int(time_seconds * current_pps)
        x_pos_on_container = TRACK_LABEL_WIDTH + conceptual_x_abs - self._horizontal_scroll_offset_pixels
        container_width = self.timeline_area_container.width()
        x_pos_on_container = max(TRACK_LABEL_WIDTH, min(x_pos_on_container, container_width - 1))
        container_height = self.timeline_area_container.height()
        top = self.ruler_frame.height() - 15
        self.playhead.setGeometry(x_pos_on_container - PLAYHEAD_WIDTH // 2, top,
                                  PLAYHEAD_WIDTH, max(0, container_height - top))
        self.playhead.raise_()

    def _create_track_widget(self, name: str) -> tuple[QWidget, 'TrackContentFrame']:
        track_widget = QWidget()
        track_layout = QHBoxLayout(track_widget)
        track_layout.setContentsMargins(0, 0, 0, 0)
        track_layout.setSpacing(0)
        track_layout.addWidget(_LaneHeader(name))
        content_frame = TrackContentFrame(timeline_ref=self, parent=track_widget)
        content_frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        track_layout.addWidget(content_frame)
        track_widget.setMinimumHeight(42)
        return track_widget, content_frame

    @pyqtSlot(str, QPointF)
    def handle_image_drop(self, asset_path: str, drop_pos_in_track: QPointF):
        if not self.authored_editing_enabled:
            return
        current_pps = self.effective_pixels_per_second()
        if current_pps <= 0: return
        conceptual_x_on_timeline = drop_pos_in_track.x() + self._horizontal_scroll_offset_pixels
        start_time = max(0.0, conceptual_x_on_timeline / current_pps)
        new_clip_data = {"path": asset_path, "track": "Image", "start_time": start_time}
        new_clip_obj = self.add_clip_from_data(new_clip_data)
        if new_clip_obj: QTimer.singleShot(0, partial(self.apply_snapping, new_clip_obj))

    @pyqtSlot(str, QPointF)
    def handle_audio_drop(self, asset_path: str, drop_pos_in_track: QPointF):
        if not self.authored_editing_enabled:
            return
        current_pps = self.effective_pixels_per_second()
        if current_pps <= 0: return
        conceptual_x_on_timeline = drop_pos_in_track.x() + self._horizontal_scroll_offset_pixels
        start_time = max(0.0, conceptual_x_on_timeline / current_pps)
        new_clip_data = {"path": asset_path, "track": "Audio", "start_time": start_time}
        new_clip_obj = self.add_clip_from_data(new_clip_data)
        if new_clip_obj: QTimer.singleShot(0, partial(self.apply_snapping, new_clip_obj))

    @pyqtSlot()
    def go_to_next_scene(self):
        if self.is_playing: return
        self._is_continuous_play_mode = False
        next_clip_start_time = float('inf')
        found_next = False
        for clip_entry in self._effective_clip_entries():
            if not clip_entry["is_visible"]:
                continue
            clip_start = clip_entry["start_time"]
            if clip_start > self.current_time_seconds + 1e-5:
                next_clip_start_time = clip_start
                found_next = True
                break
        if not found_next:
            return
        self.current_time_seconds = self._apply_skip_ranges_to_time(next_clip_start_time)
        self.set_playhead_position(self.current_time_seconds)
        self._ensure_time_visible(self.current_time_seconds)
        self.timeHovered.emit(self.format_time_precise(self.current_time_seconds))
        self._trigger_image_preview_at_current_time()
        self._reset_playback_seek_state()

    @pyqtSlot()
    def start_playback(self):
        if self.is_playing: return
        if self.is_paused:
            self.resume_playback()
            return
        self.is_playing = True; self.is_paused = False; self._is_continuous_play_mode = True
        self._audio_paused_by_timeline = False
        self.last_playback_update_time = time.monotonic()
        self.playback_timer.start()
        self.activated_during_play.clear()
        if self.just_finished_battle_clip_uid:
            print(f"Resuming after battle: {self.just_finished_battle_clip_uid}. Adding to activated_during_play temporarily.")
            if (self._completed_battle_time is None
                    or abs(self.current_time_seconds - self._completed_battle_time) > 1e-5):
                self._completed_battle_time = self.current_time_seconds
                self._completed_battle_uids.clear()
            self._completed_battle_uids.add(self.just_finished_battle_clip_uid)
            self.activated_during_play.update(self._completed_battle_uids)
            self.just_finished_battle_clip_uid = None
        else:
            self._completed_battle_time = None
            self._completed_battle_uids.clear()
        skip_ranges = self._merged_skip_ranges()
        effective_entries = self._effective_clip_entries()
        self.current_time_seconds = self._apply_skip_ranges_to_time(
            self.current_time_seconds,
            merged_ranges=skip_ranges,
        )
        self.playbackStarted.emit()
        self._ensure_time_visible(self.current_time_seconds)
        self.set_playhead_position(self.current_time_seconds)
        self._check_and_trigger_clips_at_current_time(
            effective_entries=effective_entries,
            skip_ranges=skip_ranges,
        )

    @pyqtSlot()
    def pause_playback(self):
        if not self.is_playing:
            return
        self.is_playing = False
        self.is_paused = True
        self.playback_timer.stop()
        self._audio_paused_by_timeline = False
        if (
            pygame.mixer.get_init()
            and self._active_audio_clip_uid
            and pygame.mixer.music.get_busy()
        ):
            try:
                pygame.mixer.music.pause()
                self._audio_paused_by_timeline = True
            except pygame.error:
                self._audio_paused_by_timeline = False
        self.timeHovered.emit(self.format_time_precise(self.current_time_seconds))
        self.playbackStopped.emit()

    @pyqtSlot()
    def resume_playback(self):
        if self.is_playing:
            return
        if not self.is_paused:
            self.start_playback()
            return
        self.is_playing = True
        self.is_paused = False
        self.last_playback_update_time = time.monotonic()
        self.playback_timer.start()
        previous_time = self.current_time_seconds
        skip_ranges = self._merged_skip_ranges()
        effective_entries = self._effective_clip_entries()
        self.current_time_seconds = self._apply_skip_ranges_to_time(
            previous_time,
            merged_ranges=skip_ranges,
        )
        skip_jumped = abs(self.current_time_seconds - previous_time) > 1e-5
        self.playbackStarted.emit()
        self._ensure_time_visible(self.current_time_seconds)
        self.set_playhead_position(self.current_time_seconds)
        if self._trigger_crossed_battle(
            effective_entries=effective_entries,
            skip_ranges=skip_ranges,
        ):
            return
        if self._audio_paused_by_timeline and self._active_audio_clip_uid:
            active_uid = self._active_audio_clip_uid
            active_entry = next(
                (entry for entry in effective_entries if entry["clip_uid"] == active_uid),
                None,
            )
            still_in_range = (
                active_entry is not None
                and active_entry["track_type"] == "Audio"
                and active_entry["is_visible"]
                and active_entry["start_time"] - 1e-5 <= self.current_time_seconds < active_entry["end_time"] - 1e-5
            )
            if still_in_range and not skip_jumped and pygame.mixer.get_init():
                try:
                    pygame.mixer.music.set_volume(active_entry["audio_volume"])
                    pygame.mixer.music.unpause()
                except pygame.error:
                    pass
                self._audio_paused_by_timeline = False
            else:
                self._stop_timeline_audio()
                if still_in_range and skip_jumped:
                    self.activated_during_play.discard(active_uid)
        else:
            self._audio_paused_by_timeline = False
        self._update_playback_media(effective_entries=effective_entries)

    # Both kwargs are intentionally used by MainWindow battle transitions:
    # paused-entry paths call stop_playback(reset_time=False, clear_activated_clips=False).
    @pyqtSlot(bool)
    def stop_playback(self, reset_time=True, clear_activated_clips=True):
        was_playing = self.is_playing
        was_paused = self.is_paused
        self.is_playing = False
        self.is_paused = False
        self.playback_timer.stop()
        self._stop_timeline_audio(stop_if_busy_untracked=True)
        self.imageClipEnded.emit()
        if reset_time:
            self.current_time_seconds = 0.0
            self.just_finished_battle_clip_uid = None
            self._completed_battle_time = None
            self._completed_battle_uids.clear()
        if clear_activated_clips:
            self.activated_during_play.clear()
        if reset_time and self._horizontal_scroll_offset_pixels != 0:
             self.h_scrollbar.setValue(0)
        else: self.set_playhead_position(self.current_time_seconds)
        self.timeHovered.emit(self.format_time_precise(self.current_time_seconds))
        if was_playing or was_paused or reset_time: self.playbackStopped.emit()

    @pyqtSlot()
    def handle_manual_stop(self):
        self._is_continuous_play_mode = False; self.stop_playback(reset_time=True)

    def _trigger_crossed_battle(
        self,
        previous_time: float | None = None,
        effective_entries: list[dict[str, Any]] | None = None,
        skip_ranges: list[dict[str, float]] | None = None,
    ) -> bool:
        if skip_ranges is None:
            skip_ranges = self._merged_skip_ranges()
        if effective_entries is None:
            effective_entries = self._effective_clip_entries()
        for entry in effective_entries:
            if (entry["track_type"] != "Battle" or not entry["is_visible"]
                    or entry["clip_uid"] in self.activated_during_play):
                continue
            start = entry["start_time"]
            crossed = (abs(start - self.current_time_seconds) <= 1e-5 if previous_time is None
                       else previous_time < start <= self.current_time_seconds + 1e-5)
            if not crossed or any(span["start"] <= start < span["end"] for span in skip_ranges):
                continue
            self.current_time_seconds = start
            self._ensure_time_visible(start)
            self.set_playhead_position(start)
            self.timeHovered.emit(self.format_time_precise(start))
            self.activated_during_play.add(entry["clip_uid"])
            self.battleEncounterTriggered.emit(entry["clip_data"])
            return True
        return False

    def _check_and_trigger_clips_at_current_time(
        self,
        effective_entries: list[dict[str, Any]] | None = None,
        skip_ranges: list[dict[str, float]] | None = None,
    ):
        if effective_entries is None:
            effective_entries = self._effective_clip_entries()
        if not self._trigger_crossed_battle(
            effective_entries=effective_entries,
            skip_ranges=skip_ranges,
        ):
            self._update_playback_media(effective_entries=effective_entries)

    def _update_playback_media(
        self,
        effective_entries: list[dict[str, Any]] | None = None,
        *,
        skip_jumped: bool = False,
    ):
        if effective_entries is None:
            effective_entries = self._effective_clip_entries()

        if self._active_audio_clip_uid is not None:
            active_uid = self._active_audio_clip_uid
            active_entry = next(
                (entry for entry in effective_entries if entry["clip_uid"] == active_uid),
                None,
            )
            still_active = (
                active_entry is not None
                and active_entry["track_type"] == "Audio"
                and active_entry["is_visible"]
                and active_entry["start_time"] - 1e-5 <= self.current_time_seconds < active_entry["end_time"] - 1e-5
            )
            if not still_active:
                self._stop_timeline_audio()
            elif skip_jumped:
                self._stop_timeline_audio()
                self.activated_during_play.discard(active_uid)

        for clip_entry in effective_entries:
            track = clip_entry["track_type"]
            if track not in ("Image", "Audio") or not clip_entry["is_visible"]:
                continue
            clip_start = clip_entry["start_time"]
            clip_duration = clip_entry["duration"]
            clip_uid = clip_entry["clip_uid"]
            if (not clip_start - 1e-5 <= self.current_time_seconds < clip_entry["end_time"] - 1e-5
                    or clip_uid in self.activated_during_play):
                continue
            self.activated_during_play.add(clip_uid)
            clip_path = clip_entry["clip_data"].get("path")
            if track == "Image" and clip_path:
                self.imageClipSelected.emit(clip_path)
            elif track == "Audio" and clip_path and pygame.mixer.get_init():
                try:
                    start_offset_in_song = max(0.0, self.current_time_seconds - clip_start)
                    if clip_duration > 0 and start_offset_in_song < clip_duration - 0.05:
                        if self._active_audio_clip_uid or self._audio_paused_by_timeline or pygame.mixer.music.get_busy():
                            pygame.mixer.music.stop()
                        self._audio_paused_by_timeline = False
                        with audio_mixer_lock():
                            pygame.mixer.music.load(clip_path)
                        pygame.mixer.music.set_volume(clip_entry["audio_volume"])
                        pygame.mixer.music.play(start=start_offset_in_song)
                        self._active_audio_clip_uid = clip_uid
                        self.audioClipSelected.emit(clip_path)
                except pygame.error as e:
                    print(f"Error playing audio {clip_path}: {e}")
                    traceback.print_exc()

    @pyqtSlot()
    def update_playback(self):
        if not self.is_playing:
            return

        current_monotonic_time = time.monotonic()
        delta_time = current_monotonic_time - self.last_playback_update_time
        self.last_playback_update_time = current_monotonic_time

        previous_time = self.current_time_seconds
        skip_ranges = self._merged_skip_ranges()
        effective_entries = self._effective_clip_entries()
        advanced_time = previous_time + delta_time
        self.current_time_seconds = self._apply_skip_ranges_to_time(
            advanced_time,
            merged_ranges=skip_ranges,
        )
        skip_jumped = abs(self.current_time_seconds - advanced_time) > 1e-5
        if (self._completed_battle_time is not None
                and abs(self.current_time_seconds - self._completed_battle_time) > 1e-5):
            self._completed_battle_time = None
            self._completed_battle_uids.clear()
        if self._trigger_crossed_battle(
            previous_time,
            effective_entries=effective_entries,
            skip_ranges=skip_ranges,
        ):
            return

        timeline_total_duration = self.get_timeline_end_time(effective_entries=effective_entries)
        if self.current_time_seconds >= timeline_total_duration - 1e-5:
            self._is_continuous_play_mode = False
            self.stop_playback(reset_time=True)
            return

        self._ensure_time_visible(self.current_time_seconds)
        self.set_playhead_position(self.current_time_seconds)
        self.timeHovered.emit(self.format_time_precise(self.current_time_seconds))
        self._update_playback_media(effective_entries=effective_entries, skip_jumped=skip_jumped)

    def clear_timeline(self):
        if self.is_playing or self.is_paused: self.stop_playback(reset_time=False)
        self.handle_clip_label_selected(None) 
        for clip_data in self.timeline_clips:
            widget = clip_data.pop("widget", None)
            if widget:
                widget.hide()
                widget.deleteLater()
        self.timeline_clips.clear()
        self._trigger_image_preview_at_current_time()
        self.current_time_seconds = 0.0; self.is_paused = False; self._is_continuous_play_mode = False; self.activated_during_play.clear()
        self.just_finished_battle_clip_uid = None; self._completed_battle_time = None; self._completed_battle_uids.clear()
        self._audio_paused_by_timeline = False
        self._active_audio_clip_uid = None
        self._dm_runtime_state = {"clip_overrides": {}, "skip_ranges": [], "meta": {}}
        self._zoom_level = 1.0; self._horizontal_scroll_offset_pixels = 0
        self._update_timeline_visuals()
        self.dmRuntimeChanged.emit()
        self.timeHovered.emit(self.format_time_precise(self.current_time_seconds)); self.timelineModified.emit()

    def add_clip_from_data(self, clip_data: dict) -> Union[dict, None]:
        track_type = clip_data.get("track"); start_time = clip_data.get("start_time", 0.0)
        if not isinstance(track_type, str):
            print(f"ERROR: Invalid track type {track_type!r}!")
            return None
        clip_data['start_time'] = start_time
        if 'id' not in clip_data: clip_data['id'] = f"{track_type}_{time.time_ns()}"
        clip_data["enabled"] = bool(clip_data.get("enabled", True))
        if track_type in ["Image", "Audio"] and clip_data.get("duration") is None:
            clip_data["duration"] = DEFAULT_CLIP_DURATION_SECONDS
        elif track_type == "Battle": clip_data["duration"] = 0.0 
        clip_data["y"] = VERTICAL_MARGIN
        parent_frame = self.track_content_frames.get(track_type)
        if not parent_frame: print(f"ERROR: Track frame for {track_type} not found!"); return None
        if track_type == "Battle":
            if clip_data.get("name") is None: clip_data["name"] = "New Battle"
            clip_data.setdefault("map_path", DEFAULT_MAP_PATH or ""); clip_data.setdefault("show_grid", DEFAULT_SHOW_GRID)
            clip_data.setdefault("grid_size", DEFAULT_GRID_SIZE); clip_data.setdefault("grid_offset_x", DEFAULT_GRID_OFFSET)
            clip_data.setdefault("grid_offset_y", DEFAULT_GRID_OFFSET); clip_data.setdefault("tokens", [])
            clip_data.setdefault("fog_squares", [])
            clip_data.setdefault("difficult_terrain_squares", [])
            clip_data.setdefault("active_tier_id", "tier_1")
            clip_data.setdefault("map_tiers", [])
            try:
                clip_data["battle_setup_revision"] = max(0, int(clip_data.get("battle_setup_revision", 0)))
            except (TypeError, ValueError):
                clip_data["battle_setup_revision"] = 0
            clip_data["battle_music_volume"] = self._clamp_unit_float(clip_data.get("battle_music_volume", 1.0))
            clip_data["battle_music_loop"] = bool(clip_data.get("battle_music_loop", True))
        elif track_type in ["Image", "Audio"]:
            asset_path = clip_data.get("path")
            if not isinstance(asset_path, str) or not asset_path or not os.path.exists(asset_path):
                QMessageBox.warning(self, "Asset Error", f"Invalid asset path for {track_type} clip:\n{asset_path}")
                return None
            clip_data["name"] = os.path.basename(asset_path)
            if track_type == "Audio":
                clip_data["volume"] = self._clamp_unit_float(clip_data.get("volume", 1.0))
        clip_label = ClipLabel(clip_data, track_type, timeline_ref=self, parent=parent_frame)
        clip_data["widget"] = clip_label
        clip_label.clipSelected.connect(self.handle_clip_label_selected)
        clip_label.dragFinished.connect(self.handle_clip_drag_finished)
        if track_type == "Battle": clip_label.battleClipDoubleClicked.connect(self._edit_battle_clip_settings)
        self.timeline_clips.append(clip_data)
        self._update_single_clip_geometry(clip_label)
        clip_label.show(); clip_label.raise_()
        self._update_horizontal_scrollbar_range()
        self.timelineModified.emit()
        return clip_data

    @pyqtSlot(dict)
    def handle_clip_drag_finished(self, clip_data: dict):
        self.apply_snapping(clip_data)
        self._update_horizontal_scrollbar_range()
        self.timelineModified.emit()
        if self.selected_clip_widget and self.selected_clip_widget.clip_data is clip_data:
            self.clip_selection_changed.emit(self.selected_clip_widget)

    @pyqtSlot(dict)
    def apply_snapping(self, source_clip_data: dict):
        source_widget = cast(Union['ClipLabel', None], source_clip_data.get("widget"))
        if not source_widget: return
        current_pps = self.effective_pixels_per_second(); scroll_offset = self._horizontal_scroll_offset_pixels
        if current_pps <= 0: return
        source_x_on_frame = source_widget.x(); source_width = source_widget.width(); source_end_x_on_frame = source_x_on_frame + source_width
        best_snap_x_on_frame = source_x_on_frame; min_delta = SNAP_THRESHOLD; snapped = False
        conceptual_playhead_x = self.current_time_seconds * current_pps
        playhead_x_on_frame = conceptual_playhead_x - scroll_offset
        candidates = [{'type': 'timeline_start_content', 'target_x_on_frame': -scroll_offset}]
        if not self.is_playing: candidates.append({'type': 'playhead_on_frame', 'target_x_on_frame': playhead_x_on_frame})
        for other_cd in self.timeline_clips:
            if other_cd is source_clip_data: continue
            other_w = cast(Union['ClipLabel', None], other_cd.get("widget"))
            if not other_w or other_w.parentWidget() != source_widget.parentWidget(): continue
            candidates.append({'target_x_on_frame': other_w.x()})
            candidates.append({'target_x_on_frame': other_w.x() + other_w.width()})
        for cand in candidates:
            delta_start = abs(cand['target_x_on_frame'] - source_x_on_frame)
            if delta_start < min_delta: min_delta = delta_start; best_snap_x_on_frame = cand['target_x_on_frame']; snapped = True
            delta_end = abs(cand['target_x_on_frame'] - source_end_x_on_frame)
            if delta_end < min_delta: min_delta = delta_end; best_snap_x_on_frame = cand['target_x_on_frame'] - source_width; snapped = True
        if snapped:
            min_conceptual_x_on_frame = -scroll_offset 
            final_x_on_frame = max(min_conceptual_x_on_frame, int(round(best_snap_x_on_frame)))
            if abs(final_x_on_frame - source_widget.x()) > 1e-3:
                source_widget.move(final_x_on_frame, source_clip_data['y'])
                source_clip_data['start_time'] = (final_x_on_frame + scroll_offset) / current_pps
                if self.selected_clip_widget and self.selected_clip_widget.clip_data is source_clip_data:
                    self.clip_selection_changed.emit(self.selected_clip_widget)
                self.timelineModified.emit()

    def get_timeline_end_time(self, effective_entries: list[dict[str, Any]] | None = None) -> float:
        max_end_time = 0.01
        if not self.timeline_clips:
            return max_end_time
        if effective_entries is None:
            effective_entries = self._effective_clip_entries()
        for clip_entry in effective_entries:
            if not clip_entry["is_visible"]:
                continue
            max_end_time = max(max_end_time, clip_entry["end_time"])
        return max(max_end_time, 0.01)

    def add_encounter_clip(self, name: str, time_seconds: float):
        clip_data = {"name": name, "track": "Battle", "start_time": time_seconds, "map_path": DEFAULT_MAP_PATH or "", "show_grid": DEFAULT_SHOW_GRID, "grid_size": DEFAULT_GRID_SIZE, "grid_offset_x": DEFAULT_GRID_OFFSET, "grid_offset_y": DEFAULT_GRID_OFFSET, "tokens": [], "fog_squares": [], "difficult_terrain_squares": []}
        self.add_clip_from_data(clip_data)

    @pyqtSlot(dict)
    def _edit_battle_clip_settings(self, clip_data: dict):
        if EncounterSetupDialog is None: QMessageBox.warning(self, "Error", "Encounter Setup Dialog unavailable."); return
        if self.token_profiles is None: self.token_profiles = {} # Should ideally not happen if __init__ is robust
        
        available_tokens = []
        if self._asset_bin_ref and hasattr(self._asset_bin_ref, 'get_token_asset_paths'):
            available_tokens = self._asset_bin_ref.get_token_asset_paths()
        # else:
            # Consider logging if self._asset_bin_ref is None or lacks the method, as it's expected
            # print(f"Warning: TimelineEditorWidget._edit_battle_clip_settings - _asset_bin_ref not valid or missing get_token_asset_paths.")

        # --- ADD DEBUG PRINT 3 HERE ---
        print(f"DEBUG TimelineEditorWidget._edit_battle_clip_settings: self._asset_bin_ref is: {self._asset_bin_ref} (type: {type(self._asset_bin_ref)})")
        # --- END DEBUG PRINT 3 ---
        
        try:
            # Ensure you are passing asset_bin_ref to the dialog constructor
            dialog = EncounterSetupDialog(
                available_token_paths=available_tokens,
                asset_bin_ref=self._asset_bin_ref, # Pass the reference
                token_profiles_ref=self.token_profiles,
                initial_settings=clip_data,
                parent=self
            )
            try:
                dialog.tokenProfileModified.connect(self.tokenProfileModified)
                updated_settings = dialog.get_settings() if dialog.exec() else None
            finally:
                dialog.deleteLater()
            if updated_settings is not None:
                before_authored_settings = {
                    "map_path": clip_data.get("map_path"),
                    "battle_music_path": clip_data.get("battle_music_path"),
                    "battle_music_volume": clip_data.get("battle_music_volume"),
                    "battle_music_loop": clip_data.get("battle_music_loop", True),
                    "show_grid": clip_data.get("show_grid"),
                    "grid_size": clip_data.get("grid_size"),
                    "grid_offset_x": clip_data.get("grid_offset_x"),
                    "grid_offset_y": clip_data.get("grid_offset_y"),
                    "tokens": copy.deepcopy(clip_data.get("tokens", [])),
                    "fog_squares": copy.deepcopy(clip_data.get("fog_squares", [])),
                    "difficult_terrain_squares": copy.deepcopy(clip_data.get("difficult_terrain_squares", [])),
                    "active_tier_id": clip_data.get("active_tier_id"),
                    "map_tiers": copy.deepcopy(clip_data.get("map_tiers", [])),
                }
                clip_data.update(updated_settings)
                after_authored_settings = {
                    "map_path": clip_data.get("map_path"),
                    "battle_music_path": clip_data.get("battle_music_path"),
                    "battle_music_volume": clip_data.get("battle_music_volume"),
                    "battle_music_loop": clip_data.get("battle_music_loop", True),
                    "show_grid": clip_data.get("show_grid"),
                    "grid_size": clip_data.get("grid_size"),
                    "grid_offset_x": clip_data.get("grid_offset_x"),
                    "grid_offset_y": clip_data.get("grid_offset_y"),
                    "tokens": copy.deepcopy(clip_data.get("tokens", [])),
                    "fog_squares": copy.deepcopy(clip_data.get("fog_squares", [])),
                    "difficult_terrain_squares": copy.deepcopy(clip_data.get("difficult_terrain_squares", [])),
                    "active_tier_id": clip_data.get("active_tier_id"),
                    "map_tiers": copy.deepcopy(clip_data.get("map_tiers", [])),
                }
                if before_authored_settings != after_authored_settings:
                    try:
                        current_revision = max(0, int(clip_data.get("battle_setup_revision", 0)))
                    except (TypeError, ValueError):
                        current_revision = 0
                    clip_data["battle_setup_revision"] = current_revision + 1
                widget = cast(Union['ClipLabel', None], clip_data.get("widget"))
                if widget and widget.track_type == "Battle":
                    widget.refresh_caption()
                self.timelineModified.emit()
                if self.selected_clip_widget and self.selected_clip_widget.clip_data is clip_data:
                    self.clip_selection_changed.emit(self.selected_clip_widget)
        except Exception as e: 
            print(f"Error in encounter setup dialog instantiation or execution: {e}")
            traceback.print_exc()
            QMessageBox.critical(self, "Setup Error", f"Error during encounter setup: {e}")

    def get_timeline_data_for_save(self) -> list[dict]:
        save_data = []
        for cd_orig in self.timeline_clips:
            cd_copy = {k: v for k, v in cd_orig.items() if k != 'widget'}
            save_data.append(cd_copy)
        return save_data

    def load_timeline_from_data(self, timeline_data: list[dict]):
        self.clear_timeline()
        for loaded_data in timeline_data:
            loaded_data.pop("widget", None) 
            if "path_or_name" in loaded_data:
                track = loaded_data.get("track")
                val = loaded_data.pop("path_or_name")
                if track == "Battle": loaded_data["name"] = val
                elif track in ["Image", "Audio"]: loaded_data["path"] = val
            if not self.add_clip_from_data(loaded_data):
                print(f"Warning: Failed to load clip: {loaded_data}")
        self._update_timeline_visuals() 

    def is_continuous_play_active(self) -> bool: return self._is_continuous_play_mode
    def get_selected_clip_data(self) -> Union[dict, None]: return self.selected_clip_widget.clip_data if self.selected_clip_widget else None

    def delete_selected_clip(self):
        widget = self.selected_clip_widget
        if self.is_playing or not self.authored_editing_enabled or widget is None:
            return
        clip = widget.clip_data
        clip_uid = self._clip_uid(clip)
        self.timeline_clips.remove(clip)
        clip.pop("widget", None)
        removed_override = self._dm_runtime_state["clip_overrides"].pop(clip_uid, None)
        self.handle_clip_label_selected(None)
        widget.hide()
        widget.deleteLater()
        self._update_horizontal_scrollbar_range()
        if clip["track"] == "Image":
            self._trigger_image_preview_at_current_time()
        if removed_override is not None:
            self.dmRuntimeChanged.emit()
        self.timelineModified.emit()

    def update_selected_clip_times_from_external(
        self, start_time_str: str | None, duration_str: str | None
    ) -> bool:
        if self.is_playing or not self.authored_editing_enabled or self.selected_clip_widget is None:
            return False
        clip = self.selected_clip_widget.clip_data
        start = clip["start_time"] if start_time_str is None else self.parse_time_to_seconds(start_time_str)
        if start is None:
            return False
        duration = clip["duration"]
        if clip["track"] != "Battle" and duration_str is not None:
            parsed_duration = self.parse_time_to_seconds(duration_str)
            if parsed_duration is None:
                return False
            duration = max(0.01, parsed_duration)
        if (start, duration) == (clip["start_time"], clip["duration"]):
            return False
        clip["start_time"] = start
        clip["duration"] = duration
        self._update_single_clip_geometry(self.selected_clip_widget)
        self._update_horizontal_scrollbar_range()
        if clip["track"] == "Image":
            self._trigger_image_preview_at_current_time()
        self.timelineModified.emit()
        return True

    def _trigger_image_preview_at_current_time(self):
        # Later scenes replace overlapping earlier scenes, which remain eligible as fallbacks.
        # While stopped, prefer the explicitly selected visible Image clip when it covers the playhead.
        selected_widget = self.selected_clip_widget
        selected_uid = (
            self._clip_uid(selected_widget.clip_data)
            if selected_widget is not None and not self.is_playing
            else None
        )
        eligible = [
            entry for entry in reversed(self._effective_clip_entries())
            if entry["is_visible"] and entry["track_type"] == "Image"
            and entry["start_time"] <= self.current_time_seconds < entry["end_time"]
            and entry["clip_data"].get("path")
        ]
        active_entry = next(
            (entry for entry in eligible if selected_uid and entry["clip_uid"] == selected_uid),
            eligible[0] if eligible else None,
        )
        if active_entry:
            self.imageClipSelected.emit(active_entry["clip_data"]["path"])
        else:
            self.imageClipEnded.emit()

    def focusInEvent(self, event):
        super().focusInEvent(event)
        if hasattr(self, "_focus_overlay"):
            self._focus_overlay.raise_()
            self._focus_overlay.update()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        if hasattr(self, "_focus_overlay"):
            self._focus_overlay.update()

    def resizeEvent(self, event: QResizeEvent):
        super().resizeEvent(event)
        if hasattr(self, "_focus_overlay"):
            self._focus_overlay.setGeometry(self.rect())
            self._focus_overlay.raise_()
        QTimer.singleShot(0, self._update_timeline_visuals)

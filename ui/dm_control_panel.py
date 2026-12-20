from __future__ import annotations

import copy
import math
import time
from typing import Any, Union

from PyQt6.QtCore import Qt, QEvent, QPointF, QRectF, QSize, pyqtSignal, pyqtSlot, QSignalBlocker, QItemSelectionModel
from PyQt6.QtGui import QBrush, QLinearGradient, QColor, QFontMetrics, QIcon, QKeySequence, QPainter, QPen, QMouseEvent, QPixmap, QRegion, QShortcut
from PyQt6.QtWidgets import (
    QBoxLayout,
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QWidget,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QLineEdit,
    QSlider,
    QFormLayout,
    QFrame,
    QMessageBox,
    QScrollArea,
    QComboBox,
    QColorDialog,
    QAbstractItemView,
    QSizePolicy,
    QSplitter, QSplitterHandle,
    QStyledItemDelegate,
    QStyle,
    QToolButton,
    QToolTip,
)

from core.audio_waveform import get_cached_waveform, request_waveform
from .timeline_editor import (
    TimelineEditorWidget, _paint_timeline_clip, _paint_timeline_playhead, _waveform_repaint,
    paint_audio_waveform,
)
from .manual_controls_dialog import MANUAL_CONTROL_FEATURES
from .window_geometry import restore_window_geometry, save_window_geometry
from .theme import (
    BrassCheckBox, BrassDivider, BrassToggleSwitch, EnamelButton, LeatherFrame,
    ParchmentCard, RivetedPlateCard, ScopeBadge, SegmentedToggleGroup, WalnutFrame, apply_v13_theme,
)
from .theme.campaign_title import CampaignTitle
from .theme.volume_dial import VolumeDial
from .theme.widgets import ForestBaizeTray, LedgerSheet, ManualLever
from .theme.tokens import display_font
from .theme.icons import svg_icon, svg_pixmap
from .theme.textures import reduced_decoration
from .theme.tokens import (
    AMBER_LABEL_FILL, BRASS_BRIGHT, BRASS_DARK, BRASS_MID, ENAMEL_RAMPS, FOCUS_ON_DARK, GUNMETAL_WELL,
    INK_MUTED_DARK, INK_MUTED_PARCHMENT, INK_ON_DARK, INK_ON_PARCHMENT,
    LEATHER_DEEP, LEATHER_RAISED, PARCHMENT_DIVIDER, heading_font, ui_font,
)


TRACK_ROWS = {"Image": 0, "Audio": 1, "Battle": 2}
TRACK_ICONS = {"Image": "image", "Audio": "volume", "Battle": "crossed-swords"}
FOG_MODE_HIDE_TOKEN = "hide_token"
FOG_MODE_ALL = "all"
FOG_MODE_LABELS = {FOG_MODE_HIDE_TOKEN: "Hide Token", FOG_MODE_ALL: "All"}
DEFAULT_FOG_MODE = FOG_MODE_HIDE_TOKEN
DEFAULT_FOG_COLOR = "#8f9297"
MAX_SESSION_TIMELINE_SECONDS = 86400.0


class MiniTimelinePreview(QWidget):
    clipSelected = pyqtSignal(str)
    clipDragged = pyqtSignal(str, float)
    hoverTimeChanged = pyqtSignal(float)
    skipRangeDrawn = pyqtSignal(float, float)

    def __init__(self, parent=None, *, compact=False):
        super().__init__(parent)
        self._compact = compact
        self._waveform_ready = _waveform_repaint(self)
        self._clip_snapshots: list[dict[str, Any]] = []
        self._skip_ranges: list[dict[str, Any]] = []
        self._playhead_time = 0.0
        self._selected_clip_id: Union[str, None] = None
        self._clip_rects: list[tuple[QRectF, str]] = []
        self._dragging_clip_id: Union[str, None] = None
        self._drag_timeline_end: float | None = None
        self._drag_seconds_per_pixel = 0.0
        self._drag_start_x = 0.0
        self._drag_start_time = 0.0
        self._interaction_mode = "move_clips"
        self._hover_active = False
        self._hover_x = 0.0
        self._hover_time = 0.0
        self._drawing_skip_range = False
        self._draw_start_seconds = 0.0
        self._draw_current_seconds = 0.0
        if compact:
            self.setFixedHeight(83)
            self.setMinimumWidth(210)
            self.setFont(ui_font(9))
        else:
            self.setFixedHeight(132)
            self.setFont(ui_font(11))
        self.setMouseTracking(True)

    def set_data(
        self,
        clip_snapshots: list[dict[str, Any]],
        skip_ranges: list[dict[str, Any]],
        playhead_time: float,
        selected_clip_id: Union[str, None],
    ):
        self._clip_snapshots = clip_snapshots
        self._skip_ranges = skip_ranges
        self._playhead_time = max(0.0, playhead_time)
        self._selected_clip_id = selected_clip_id
        for clip in clip_snapshots:
            if str(clip.get("track", "")) == "Audio" and clip.get("effective_visible", True):
                request_waveform(
                    clip.get("path"),
                    fallback_key=str(clip.get("name", "")).strip(),
                    on_ready=self._waveform_ready,
                )
        self.update()

    def set_playhead_time(self, playhead_time: float):
        clamped = max(0.0, float(playhead_time))
        if abs(clamped - self._playhead_time) < 1e-6:
            return
        self._playhead_time = clamped
        self.update()

    def set_interaction_mode(self, mode: str):
        if mode not in {"move_clips", "draw_skip_range"}:
            mode = "move_clips"
        self._interaction_mode = mode
        self._finish_clip_drag()
        self._drawing_skip_range = False
        self.update()

    def _timeline_end(self) -> float:
        if self._drag_timeline_end is not None:
            return self._drag_timeline_end
        end_time = max(30.0, min(MAX_SESSION_TIMELINE_SECONDS, self._playhead_time + 1.0))
        for clip in self._clip_snapshots:
            start_time = max(0.0, min(MAX_SESSION_TIMELINE_SECONDS, float(clip.get("effective_start_time", clip.get("start_time", 0.0)))))
            duration = max(0.1, min(MAX_SESSION_TIMELINE_SECONDS, float(clip.get("effective_duration", clip.get("duration", 0.1)))))
            end_time = max(end_time, min(MAX_SESSION_TIMELINE_SECONDS, start_time + duration + 1.0))
        for _, end in self._active_skip_ranges():
            end_time = max(end_time, min(MAX_SESSION_TIMELINE_SECONDS, end + 1.0))
        return max(30.0, min(MAX_SESSION_TIMELINE_SECONDS, end_time))

    def _active_skip_ranges(self):
        for skip_range in self._skip_ranges:
            if not skip_range.get("enabled", True):
                continue
            try:
                start = float(skip_range["start"])
                end = float(skip_range["end"])
            except (KeyError, TypeError, ValueError):
                continue
            if (
                math.isfinite(start)
                and math.isfinite(end)
                and 0.0 <= start < end <= MAX_SESSION_TIMELINE_SECONDS
            ):
                yield start, end

    def _timeline_width(self) -> float:
        left_padding = 53.0 if self._compact else 95.0
        return max(1.0, self.width() - left_padding - 10.0)

    def _seconds_to_x(self, seconds: float, timeline_end: float) -> float:
        left_padding = 53.0 if self._compact else 95.0
        width = self._timeline_width()
        return left_padding + (max(0.0, seconds) / max(0.1, timeline_end)) * width

    def _x_to_seconds(self, x_pos: float, timeline_end: float) -> float:
        left_padding = 53.0 if self._compact else 95.0
        right_padding = 10.0
        width = self._timeline_width()
        clamped_x = max(left_padding, min(x_pos, self.width() - right_padding))
        ratio = (clamped_x - left_padding) / width
        return max(0.0, ratio * max(0.1, timeline_end))

    def _set_hover_from_x(self, x_pos: float):
        timeline_end = self._timeline_end()
        self._hover_active = True
        self._hover_x = x_pos
        self._hover_time = self._x_to_seconds(x_pos, timeline_end)
        self.hoverTimeChanged.emit(self._hover_time)
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor("#191c1b"))

        timeline_end = self._timeline_end()
        row_top = 15.0 if self._compact else 28.0
        row_height = max(20.0, (self.height() - row_top - 5.0) / 3.0)
        track_left = self._seconds_to_x(0.0, timeline_end)
        self._clip_rects = []

        if not self._compact:
            painter.save()
            painter.setFont(ui_font(9, tabular=True))
            painter.setPen(QColor(INK_MUTED_DARK))
            painter.drawText(QRectF(6, 0, track_left - 10, 13), Qt.AlignmentFlag.AlignCenter, "Playhead")
            painter.setPen(QColor(BRASS_BRIGHT))
            playhead_str = TimelineEditorWidget.format_time_to_mmss_hund(self._playhead_time)
            painter.drawText(QRectF(6, 12, track_left - 10, 14), Qt.AlignmentFlag.AlignCenter, playhead_str)
            painter.restore()

        timeline_width = self._timeline_width()
        lane_bottom = row_top + 3 * row_height - 2
        skip_ranges = [
            (self._seconds_to_x(start, timeline_end), self._seconds_to_x(end, timeline_end), start, end)
            for start, end in self._active_skip_ranges()
        ]
        caption_font = ui_font(8 if self._compact else 9)
        captions = self._skip_range_captions(skip_ranges, QFontMetrics(caption_font, self), track_left, row_top)
        tick_count = max(2, int(timeline_width) // (74 if self._compact else 85))
        painter.setPen(QColor(INK_ON_DARK))
        for tick in range(tick_count + 1):
            ratio = tick / tick_count
            seconds = timeline_end * ratio
            x = track_left + timeline_width * ratio
            text = TimelineEditorWidget.format_time_to_mmss_hund(seconds).split(".")[0]
            text_width = painter.fontMetrics().horizontalAdvance(text)
            label_x = max(0, min(self.width() - text_width - 3, int(x) - text_width // 2))
            tick_rect = QRectF(label_x - 2, 0, text_width + 4, row_top)
            if not any(tick_rect.intersects(rect) for rect, _ in captions):
                painter.drawText(label_x, 11 if self._compact else 15, text)
            if not self._compact:
                painter.drawLine(int(x), 19, int(x), 24)

        for track_name, row_index in TRACK_ROWS.items():
            top_y = row_top + row_index * row_height
            track_rect = QRectF(track_left, top_y, timeline_width, row_height - 2)
            painter.setBrush(QColor("#111413"))
            painter.setPen(QColor("#524434" if not self._compact else BRASS_DARK))
            painter.drawRoundedRect(track_rect, 3, 3)
            label_x = 8
            if not self._compact:
                glyph = svg_pixmap(TRACK_ICONS[track_name], size=18, color=INK_ON_DARK,
                                   dpr=self.devicePixelRatioF())
                painter.drawPixmap(QPointF(9, top_y + (row_height - 18) / 2), glyph)
                label_x = 34
            painter.setPen(QColor(INK_ON_DARK))
            painter.drawText(QRectF(label_x, top_y, track_left - label_x - 3, row_height - 2),
                             Qt.AlignmentFlag.AlignVCenter, track_name)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        skip_bounds = [(start_x, end_x) for start_x, end_x, _, _ in skip_ranges]
        if self._drawing_skip_range:
            start_x = self._seconds_to_x(self._draw_start_seconds, timeline_end)
            end_x = self._seconds_to_x(self._draw_current_seconds, timeline_end)
            left_x, right_x = sorted((start_x, end_x))
            if right_x - left_x >= 2.0:
                skip_bounds.append((left_x, right_x))

        for start_x, end_x in skip_bounds:
            self._paint_skip_range_wash(painter, QRectF(start_x, row_top, end_x - start_x, lane_bottom - row_top))

        # Keep range boundaries continuous through clip fills and clear of their lettering.
        boundary_region = QRegion(self.rect())
        show_waveforms = not reduced_decoration(self)
        for clip in self._clip_snapshots:
            track_name = str(clip.get("track", "Image"))
            if track_name not in TRACK_ROWS:
                continue
            clip_id = str(clip.get("id", ""))
            start_time = max(0.0, float(clip.get("effective_start_time", clip.get("start_time", 0.0))))
            duration = max(0.1, float(clip.get("effective_duration", clip.get("duration", 0.1))))
            row_index = TRACK_ROWS[track_name]
            y_pos = row_top + row_index * row_height + 2.0
            height = row_height - 6.0
            x_pos = self._seconds_to_x(start_time, timeline_end)
            width = max(6.0, self._seconds_to_x(start_time + duration, timeline_end) - x_pos)
            rect = QRectF(x_pos, y_pos, width, height)
            self._clip_rects.append((rect, clip_id))

            visible = clip.get("effective_visible", True)
            selected = clip_id == self._selected_clip_id
            _paint_timeline_clip(painter, rect, track_name, not visible, selected, radius=3)

            clip_name = str(clip.get("name", "")).strip()
            elided = ""
            text_rect = rect.adjusted(3.0, 0, -3.0, 0)
            metrics = painter.fontMetrics()
            if clip_name and rect.width() >= 34.0:
                elided = metrics.elidedText(
                    clip_name,
                    Qt.TextElideMode.ElideRight,
                    int(text_rect.width()),
                )
            if track_name == "Audio" and visible and show_waveforms and rect.width() >= 28.0:
                waveform = get_cached_waveform(clip.get("path"), fallback_key=clip_name)
                text_end_x = text_rect.left() + metrics.horizontalAdvance(elided) if elided else 0.0
                paint_audio_waveform(painter, rect, waveform, clip_duration=duration,
                                     text_end_x=text_end_x, selected=selected, compact=self._compact)
            if elided:
                painter.setPen(QColor(INK_ON_DARK))
                painter.drawText(text_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided)
                if skip_bounds:
                    label_height = min(text_rect.height(), metrics.height() + 2)
                    label_rect = QRectF(text_rect.left() - 1, text_rect.center().y() - label_height / 2,
                                        metrics.horizontalAdvance(elided) + 2, label_height)
                    boundary_region = boundary_region.subtracted(QRegion(label_rect.toAlignedRect()))

        if skip_bounds:
            painter.save()
            painter.setClipRegion(boundary_region)
            painter.setPen(QPen(QColor(BRASS_BRIGHT), 1))
            for start_x, end_x in skip_bounds:
                for x in (start_x, end_x):
                    snapped_x = round(x) + 0.5
                    painter.drawLine(QPointF(snapped_x, row_top), QPointF(snapped_x, lane_bottom))
            painter.restore()

        playhead_x = self._seconds_to_x(self._playhead_time, timeline_end)
        _paint_timeline_playhead(painter, playhead_x, row_top + 2, lane_bottom)

        painter.save()
        painter.setFont(caption_font)
        for rect, caption in captions:
            painter.setBrush(QColor(LEATHER_RAISED))
            painter.setPen(QColor(BRASS_MID))
            painter.drawRoundedRect(rect, 4, 4)
            painter.setPen(QColor(INK_ON_DARK))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, caption)
        painter.restore()

        if self._hover_active:
            painter.setPen(QPen(QColor(170, 170, 170, 210), 1))
            painter.drawLine(int(self._hover_x), 8, int(self._hover_x), self.height() - 8)
            hover_text = TimelineEditorWidget.format_time_to_mmss_hund(self._hover_time)
            text_width = painter.fontMetrics().horizontalAdvance(hover_text) + 8
            text_height = painter.fontMetrics().height() + 4
            label_x = max(4.0, min(self._hover_x - (text_width / 2.0), self.width() - text_width - 4.0))
            label_rect = QRectF(label_x, 2.0, text_width, text_height)
            painter.fillRect(label_rect, QColor(45, 45, 45, 225))
            painter.setPen(QColor("#e4e4e4"))
            painter.drawText(label_rect, Qt.AlignmentFlag.AlignCenter, hover_text)

    def _skip_range_captions(self, skip_ranges, metrics, track_left, row_top):
        captions = []
        for start_x, end_x, start, end in skip_ranges:
            start_text = TimelineEditorWidget.format_time_to_mmss_hund(start).split(".")[0]
            end_text = TimelineEditorWidget.format_time_to_mmss_hund(end).split(".")[0]
            caption = f"Skip Range {start_text} → {end_text}"
            width = metrics.horizontalAdvance(caption) + 12
            right_limit = self.width() - width - 4
            if right_limit < track_left:
                continue
            left = max(track_left, min((start_x + end_x - width) / 2, right_limit))
            rect = QRectF(left, 1, width, min(row_top - 2, metrics.height() + 4))
            if not any(rect.adjusted(-3, 0, 3, 0).intersects(other) for other, _ in captions):
                captions.append((rect, caption))
        return captions

    @staticmethod
    def _paint_skip_range_wash(painter, rect):
        tint = QColor(AMBER_LABEL_FILL)
        tint.setAlpha(28)
        painter.fillRect(rect, tint)
        painter.fillRect(rect, QBrush(tint, Qt.BrushStyle.BDiagPattern))

    def _find_clip_at_position(self, point_x: float, point_y: float) -> Union[str, None]:
        for rect, clip_id in reversed(self._clip_rects):
            if rect.contains(point_x, point_y):
                return clip_id
        return None

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)
        self._set_hover_from_x(event.position().x())
        timeline_end = self._timeline_end()
        cursor_seconds = self._x_to_seconds(event.position().x(), timeline_end)
        if self._interaction_mode == "draw_skip_range":
            self._drawing_skip_range = True
            self._draw_start_seconds = cursor_seconds
            self._draw_current_seconds = cursor_seconds
            self.update()
            return
        clip_id = self._find_clip_at_position(event.position().x(), event.position().y())
        if not clip_id:
            return
        self._dragging_clip_id = clip_id
        self._drag_timeline_end = timeline_end
        self._drag_seconds_per_pixel = timeline_end / self._timeline_width()
        self._drag_start_x = event.position().x()
        for rect, rect_clip_id in reversed(self._clip_rects):
            if rect_clip_id == clip_id and rect.contains(event.position()):
                self._drag_start_time = self._x_to_seconds(rect.left(), timeline_end)
                break
        self._selected_clip_id = clip_id
        self.clipSelected.emit(clip_id)
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent):
        self._set_hover_from_x(event.position().x())
        if self._interaction_mode == "draw_skip_range":
            if self._drawing_skip_range and (event.buttons() & Qt.MouseButton.LeftButton):
                timeline_end = self._timeline_end()
                self._draw_current_seconds = self._x_to_seconds(event.position().x(), timeline_end)
                self.update()
            return super().mouseMoveEvent(event)
        if not self._dragging_clip_id or not (event.buttons() & Qt.MouseButton.LeftButton):
            return super().mouseMoveEvent(event)
        delta_x = event.position().x() - self._drag_start_x
        new_start = self._drag_start_time + delta_x * self._drag_seconds_per_pixel
        self.clipDragged.emit(self._dragging_clip_id, max(0.0, new_start))

    def mouseReleaseEvent(self, event: QMouseEvent):
        if self._interaction_mode == "draw_skip_range" and self._drawing_skip_range:
            timeline_end = self._timeline_end()
            self._draw_current_seconds = self._x_to_seconds(event.position().x(), timeline_end)
            start_time = min(self._draw_start_seconds, self._draw_current_seconds)
            end_time = max(self._draw_start_seconds, self._draw_current_seconds)
            self._drawing_skip_range = False
            if end_time - start_time >= 0.05:
                self.skipRangeDrawn.emit(start_time, end_time)
            self.update()
            return super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            self._finish_clip_drag()
        return super().mouseReleaseEvent(event)

    def _finish_clip_drag(self) -> None:
        self._dragging_clip_id = None
        self._drag_timeline_end = None
        self.update()

    def event(self, event):
        if event.type() in (QEvent.Type.Hide, QEvent.Type.UngrabMouse) and self._dragging_clip_id is not None:
            self._finish_clip_drag()
        return super().event(event)

    def leaveEvent(self, event):
        self._hover_active = False
        self.hoverTimeChanged.emit(-1.0)
        self.update()
        return super().leaveEvent(event)


class BattleTokenListWidget(QListWidget):
    tokenSelectionCommitted = pyqtSignal(str, list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.last_clicked_token_id: Union[str, None] = None
        self._tracked_selected_token_ids: set[str] = set()

    def set_tracked_selection(self, token_ids: set[str], reset_shift_mode: bool = True) -> None:
        self._tracked_selected_token_ids = set(token_ids)
        self._apply_tracked_selection_to_items()

    def reflect_selection(self, primary: str | None, token_ids: set[str]) -> None:
        with QSignalBlocker(self):
            self.set_tracked_selection(token_ids)
            for row in range(self.count()):
                if self.item(row).data(Qt.ItemDataRole.UserRole) == primary:
                    self.setCurrentRow(row, QItemSelectionModel.SelectionFlag.NoUpdate)
                    break
            else:
                self.setCurrentRow(-1, QItemSelectionModel.SelectionFlag.NoUpdate)

    def keyPressEvent(self, event):
        super().keyPressEvent(event)
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Home, Qt.Key.Key_End, Qt.Key.Key_Space):
            self._tracked_selected_token_ids = {
                item.data(Qt.ItemDataRole.UserRole) for item in self.selectedItems()
            }
            item = self.currentItem()
            self.tokenSelectionCommitted.emit(
                item.data(Qt.ItemDataRole.UserRole) if item else "", self._ordered_tracked_token_ids()
            )

    def _apply_tracked_selection_to_items(self) -> None:
        blocker = QSignalBlocker(self)
        try:
            for row in range(self.count()):
                item = self.item(row)
                if item is None:
                    continue
                token_id = item.data(Qt.ItemDataRole.UserRole)
                item.setSelected(isinstance(token_id, str) and token_id in self._tracked_selected_token_ids)
        finally:
            del blocker

    def mousePressEvent(self, event: QMouseEvent):
        try:
            if event.button() != Qt.MouseButton.LeftButton:
                return super().mousePressEvent(event)
            item = self.itemAt(event.position().toPoint())
            if item is None:
                self.last_clicked_token_id = None
                self._tracked_selected_token_ids = set()
                self._apply_tracked_selection_to_items()
                self.tokenSelectionCommitted.emit("", [])
                event.accept()
                return
            token_id = item.data(Qt.ItemDataRole.UserRole)
            self.last_clicked_token_id = token_id if isinstance(token_id, str) and token_id else None
            if not self.last_clicked_token_id:
                event.accept()
                return
            if event.modifiers() & (Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier):
                if self.last_clicked_token_id in self._tracked_selected_token_ids:
                    self._tracked_selected_token_ids.remove(self.last_clicked_token_id)
                else:
                    self._tracked_selected_token_ids.add(self.last_clicked_token_id)
                self._apply_tracked_selection_to_items()
                ordered_ids = self._ordered_tracked_token_ids()
                selected_id = self.last_clicked_token_id if self.last_clicked_token_id in ordered_ids else (ordered_ids[-1] if ordered_ids else "")
                self.tokenSelectionCommitted.emit(
                    selected_id,
                    ordered_ids,
                )
                event.accept()
                return
            self._tracked_selected_token_ids = {self.last_clicked_token_id}
            self._apply_tracked_selection_to_items()
            self.tokenSelectionCommitted.emit(self.last_clicked_token_id, [self.last_clicked_token_id])
            event.accept()
        except Exception as exc:
            print(f"Warning: token list selection click failed: {exc}")
            event.accept()
            return

    def mouseMoveEvent(self, event: QMouseEvent):
        if event.buttons() & Qt.MouseButton.LeftButton:
            event.accept()
            return
        return super().mouseMoveEvent(event)

    def _ordered_tracked_token_ids(self) -> list[str]:
        ordered_token_ids: list[str] = []
        for row in range(self.count()):
            item = self.item(row)
            if item is None:
                continue
            token_id = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(token_id, str) and token_id in self._tracked_selected_token_ids:
                ordered_token_ids.append(token_id)
        return ordered_token_ids


class _SessionHelpButton(QToolButton):
    def __init__(self, title: str, message: str, *, dark: bool = True, parent=None):
        super().__init__(parent)
        self.setText("i")
        self.setAccessibleName(f"{title} help")
        self.setAccessibleDescription(message)
        self.setToolTip(f"<qt><b>{title}</b><br>{message}</qt>")
        self.setFixedSize(21, 21)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        ring = "#e0bd79" if dark else "#644326"
        self.setStyleSheet(
            "QToolButton { color: #ffe4a8; background: #23372b; font: bold 14px serif;"
            f"border: 1px solid {ring}; border-radius: 10px; padding: 0; }}"
            "QToolButton:hover, QToolButton:focus { background: #684422; border: 2px solid #efb84e; }"
        )
        self.clicked.connect(self._show_help)

    def _show_help(self):
        QToolTip.showText(self.mapToGlobal(self.rect().bottomLeft()), self.toolTip(), self)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        if event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason):
            self._show_help()

    def focusOutEvent(self, event):
        QToolTip.hideText()
        super().focusOutEvent(event)


class _SessionTokenDelegate(QStyledItemDelegate):
    """Paints Encounter Tokens rows on the parchment sheet matching the v1.3 folio study."""

    def sizeHint(self, option, index):
        return QSize(220, 32)

    def paint(self, painter, option, index):
        token = index.data(Qt.ItemDataRole.UserRole + 1)
        if not isinstance(token, dict):
            return super().paint(painter, option, index)
        rect = option.rect.adjusted(4, 1, -4, -1)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if selected:
            painter.fillRect(option.rect.adjusted(1, 1, -1, -1), QColor(124, 134, 84, 72))
            painter.setPen(QPen(QColor("#b88d42"), 1.5))
            painter.drawRoundedRect(QRectF(option.rect).adjusted(1.5, 1.5, -1.5, -1.5), 3, 3)
        painter.setPen(QColor(PARCHMENT_DIVIDER))
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())

        icon = index.data(Qt.ItemDataRole.DecorationRole)
        icon_size = 24
        if isinstance(icon, QIcon) and not icon.isNull():
            icon.paint(painter, rect.left() + 2, rect.top() + (rect.height() - icon_size) // 2, icon_size, icon_size)
        else:
            fallback = svg_pixmap("default-token", size=18, color=INK_MUTED_PARCHMENT, dpr=painter.device().devicePixelRatioF())
            painter.drawPixmap(rect.left() + 5, rect.top() + (rect.height() - 18) // 2, fallback)

        init_w = 32
        hp_w = 54
        loc_w = 60
        right = rect.right() - 2
        init_rect = QRectF(right - init_w, rect.top(), init_w, rect.height())
        hp_rect = QRectF(init_rect.left() - hp_w - 4, rect.top(), hp_w, rect.height())
        loc_rect = QRectF(hp_rect.left() - loc_w - 4, rect.top(), loc_w, rect.height())
        name_left = rect.left() + icon_size + 7
        name_w = max(40, loc_rect.left() - name_left - 4)

        painter.setFont(ui_font(11, tabular=True))
        painter.setPen(QColor(INK_ON_PARCHMENT))
        name = str(token.get("name", "Token"))
        hidden = str(token.get("player_visibility", "visible")).strip().lower() == "hidden"
        reserve = str(token.get("combat_participation", "active")).strip().lower() == "reserve"
        flags = []
        if hidden:
            flags.append("H")
        if reserve:
            flags.append("R")
        if flags:
            name = f"{name} [{','.join(flags)}]"
        elided_name = painter.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, int(name_w))
        painter.drawText(QRectF(name_left, rect.top(), name_w, rect.height()),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided_name)

        loc = str(token.get("grid_location") or "—").strip() or "—"
        painter.setPen(QColor(INK_MUTED_PARCHMENT))
        painter.drawText(loc_rect, Qt.AlignmentFlag.AlignCenter, loc)

        hp, max_hp = token.get("hp"), token.get("max_hp")
        hp_text = f"{hp} / {max_hp}" if hp is not None and max_hp is not None else "—"
        painter.setPen(QColor(INK_ON_PARCHMENT))
        painter.drawText(hp_rect, Qt.AlignmentFlag.AlignCenter, hp_text)

        init_val = token.get("initiative")
        init_text = str(init_val) if init_val is not None else "—"
        painter.drawText(init_rect, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, init_text)
        painter.restore()


class DMControlPanelDialog(QDialog):
    battleTokensReflected = pyqtSignal()
    sessionControlsReflected = pyqtSignal()
    playheadTimeReflected = pyqtSignal(float)

    runtimeStateChanged = pyqtSignal(dict)
    applyClipChangesRequested = pyqtSignal()
    skipRangeCreated = pyqtSignal()
    playPauseRequested = pyqtSignal()
    endEncounterRequested = pyqtSignal()
    openTokenProfileManagerRequested = pyqtSignal()
    battleTokenSelectionChanged = pyqtSignal(str)
    initiativeManagerRequested = pyqtSignal()
    movementCountModeChanged = pyqtSignal(str)
    fogToolSettingsChanged = pyqtSignal(bool, str, str)
    difficultTerrainToolToggled = pyqtSignal(bool)
    battleTokenParticipationChanged = pyqtSignal(list, str)
    battleTokenVisibilityChanged = pyqtSignal(list, str)
    battleTokenMoveStageRequested = pyqtSignal(list)
    fullManualModeToggled = pyqtSignal(bool)
    manualControlToggled = pyqtSignal(str, bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("DM Session Controls")
        self.setModal(False)
        self.setWindowFlag(Qt.WindowType.Tool, True)
        self.resize(1140, 790)
        restore_window_geometry(self, "dm_control_panel")

        self._runtime_state: dict[str, Any] = {"clip_overrides": {}, "skip_ranges": [], "meta": {}}
        self._clip_snapshots: list[dict[str, Any]] = []
        self._selected_clip_id: Union[str, None] = None
        self._playhead_time = 0.0
        self._is_refreshing_ui = False
        self._is_timeline_playing = False
        self._in_battle_mode = False
        self._battle_tokens: list[dict[str, Any]] = []
        self._selected_battle_token_id: Union[str, None] = None
        self._selected_battle_token_ids: set[str] = set()
        self._is_refreshing_battle_tokens_ui = False
        self._is_refreshing_movement_mode_ui = False
        self._fog_color = DEFAULT_FOG_COLOR
        self._is_refreshing_manual_controls_ui = False
        self._full_manual_enabled = False
        self._manual_control_states: dict[str, bool] = {}
        self._clip_volume_restore: dict[str, int] = {}

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        shell = LeatherFrame(self, green=True)
        main_layout.addWidget(shell)
        shell_layout = QVBoxLayout(shell)
        shell_layout.setContentsMargins(6, 5, 6, 6)
        shell_layout.setSpacing(6)

        # Top banner matching approved DM Session Controls folio
        banner = LeatherFrame(show_corners=False, green=True)
        banner.setContentsMargins(8, 4, 8, 4)
        banner_row = QHBoxLayout(banner)
        banner_row.setContentsMargins(0, 0, 0, 0)
        banner_row.setSpacing(8)
        title = CampaignTitle(show_dice=False)
        title.setText("DM Session Controls")
        title.setMinimumWidth(140)
        title.setMaximumWidth(560)
        self.banner_title = title
        banner_row.addWidget(title, 1)
        banner_row.addStretch(0)
        self.session_context_label = QLabel("Session Ready")
        self.session_context_label.setFont(ui_font(11))
        self.session_context_label.setStyleSheet(f"color: {INK_ON_DARK}; background: transparent;")
        banner_row.addWidget(self.session_context_label)
        self.play_pause_button = EnamelButton("Play", variant="primary", compact=True)
        self.end_encounter_button = EnamelButton("End Encounter", variant="destructive", compact=True)
        banner_row.addWidget(self.play_pause_button)
        banner_row.addWidget(self.end_encounter_button)
        shell_layout.addWidget(banner)

        # Scrollable two-column (responsive to stacked at narrow widths) body
        self.controls_scroll = QScrollArea(shell)
        self.controls_scroll.setWidgetResizable(True)
        self.controls_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.controls_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.controls_scroll.setStyleSheet(
            "QScrollArea, #sessionControlsContent { background: transparent; }"
        )
        controls_container = QWidget()
        controls_container.setObjectName("sessionControlsContent")
        self.controls_scroll.setWidget(controls_container)
        shell_layout.addWidget(self.controls_scroll, 1)

        self._columns_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight, controls_container)
        self._columns_layout.setContentsMargins(0, 0, 2, 0)
        self._columns_layout.setSpacing(8)

        # ---- LEFT COLUMN: Timeline, Selected Clip (Walnut), Movement Rule (Felt), Pending Summary ----
        left_column = QWidget(controls_container)
        left_layout = QVBoxLayout(left_column)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(7)

        timeline_card = QFrame(left_column)
        timeline_card.setObjectName("sessionTimelineCard")
        timeline_card.setStyleSheet(
            "#sessionTimelineCard { background: #191c1b; border: 1px solid #85623b; border-radius: 6px; }"
        )
        timeline_layout = QVBoxLayout(timeline_card)
        timeline_layout.setContentsMargins(8, 7, 8, 7)
        timeline_layout.setSpacing(5)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(6)
        self.skip_mode = SegmentedToggleGroup(("Select / Move", "Draw Skip"), surface="dark")
        self.move_clips_mode_button, self.draw_skip_mode_button = self.skip_mode.buttons
        for button in self.skip_mode.buttons:
            button.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        mode_row.addWidget(self.skip_mode)
        mode_row.addWidget(_SessionHelpButton(
            "Session Timeline",
            "Drag clips directly to adjust timing for this session, or switch to Draw Skip and drag across the lanes to skip a range. Skip ranges are temporary for this session.",
            dark=True,
        ))
        self.timeline_hover_label = QLabel("Cursor: --")
        self.timeline_hover_label.setFont(ui_font(10, tabular=True))
        self.timeline_hover_label.setStyleSheet(f"color: {INK_MUTED_DARK}; background: transparent;")
        mode_row.addWidget(self.timeline_hover_label)
        mode_row.addStretch(1)
        self.add_skip_from_playhead_button = EnamelButton("Skip 5 s", compact=True)
        self.add_skip_from_playhead_button.setToolTip("Add a five-second skip range starting at the playhead")
        mode_row.addWidget(self.add_skip_from_playhead_button)
        timeline_layout.addLayout(mode_row)

        self.mini_timeline = MiniTimelinePreview()
        timeline_layout.addWidget(self.mini_timeline)

        skip_inputs = QHBoxLayout()
        skip_inputs.setSpacing(4)
        self.skip_start_input = QLineEdit()
        self.skip_end_input = QLineEdit()
        for title_text, control in (("Start:", self.skip_start_input), ("End:", self.skip_end_input)):
            control.setFixedWidth(72)
            control.setPlaceholderText("M:SS.hh")
            label = QLabel(title_text)
            label.setFont(ui_font(10))
            label.setStyleSheet(f"color: {INK_MUTED_DARK}; background: transparent;")
            label.setBuddy(control)
            skip_inputs.addWidget(label)
            skip_inputs.addWidget(control)
        self.add_skip_range_button = EnamelButton("Add Range", compact=True)
        self.remove_skip_range_button = EnamelButton("Remove", compact=True)
        for button in (self.add_skip_range_button, self.remove_skip_range_button):
            button.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
            skip_inputs.addWidget(button)
        skip_inputs.addStretch(1)
        timeline_layout.addLayout(skip_inputs)

        self.skip_range_list = QListWidget()
        self.skip_range_list.setAccessibleName("Temporary skip ranges")
        self.skip_range_list.setFixedHeight(50)
        self.skip_range_list.setStyleSheet(
            f"QListWidget {{ background: #111413; color: {INK_ON_DARK}; "
            f"border: 1px solid {BRASS_DARK}; border-radius: 4px; }}"
            f"QListWidget:focus {{ border-color: {FOCUS_ON_DARK}; }}"
            f"QListWidget::item:selected {{ background: {ENAMEL_RAMPS['primary'].default[1]}; "
            f"color: {INK_ON_DARK}; }}"
            f"QListWidget::item:selected:focus {{ border-color: {FOCUS_ON_DARK}; }}"
        )
        timeline_layout.addWidget(self.skip_range_list)
        left_layout.addWidget(timeline_card)

        # Selected Clip walnut card
        clip_card = WalnutFrame(left_column, oiled=True)
        clip_card.setContentsMargins(10, 9, 10, 10)
        clip_layout = QVBoxLayout(clip_card)
        clip_layout.setContentsMargins(0, 0, 0, 0)
        clip_layout.setSpacing(7)

        selector_row = QHBoxLayout()
        selector_row.setSpacing(6)
        selector_label = QLabel("Selected Clip")
        selector_label.setFont(display_font(12))
        selector_label.setStyleSheet(f"color: {INK_ON_DARK}; background: transparent;")
        self.clip_selector = QComboBox()
        self.clip_selector.setPlaceholderText("Select a clip")
        self.clip_selector.setMinimumContentsLength(8)
        self.clip_selector.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.clip_selector.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        selector_label.setBuddy(self.clip_selector)
        self.hide_clip_button = EnamelButton("Hide Clip", compact=True)
        self.revert_clip_button = EnamelButton("Revert Clip", compact=True)
        self.revert_clip_button.setToolTip("Discard session overrides for the selected clip")
        selector_row.addWidget(selector_label)
        selector_row.addWidget(self.clip_selector, 1)
        selector_row.addWidget(self.hide_clip_button)
        selector_row.addWidget(self.revert_clip_button)
        clip_layout.addLayout(selector_row)
        clip_layout.addWidget(BrassDivider())

        clip_body = self._clip_body_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        clip_body.setSpacing(10)

        # Left side of walnut card: Start Time, nudges, neighbor placement, Duration
        timing_col = QVBoxLayout()
        timing_col.setSpacing(5)
        start_heading = QLabel("Start Time")
        start_heading.setFont(display_font(12))
        start_heading.setStyleSheet(f"color: {INK_ON_DARK}; background: transparent;")
        timing_col.addWidget(start_heading)

        nudge_row = QHBoxLayout()
        nudge_row.setSpacing(5)
        self.move_earlier_button = EnamelButton("−1 s", compact=True)
        self.start_time_input = QLineEdit()
        self.start_time_input.setPlaceholderText("M:SS.hh")
        self.start_time_input.setFixedWidth(78)
        self.start_time_input.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.move_later_button = EnamelButton("+1 s", compact=True)
        nudge_row.addWidget(self.move_earlier_button)
        nudge_row.addWidget(self.start_time_input)
        nudge_row.addWidget(self.move_later_button)
        nudge_row.addStretch(1)
        timing_col.addLayout(nudge_row)

        neighbor_row = QHBoxLayout()
        neighbor_row.setSpacing(5)
        self.place_before_button = EnamelButton("← Before Prev", compact=True)
        self.place_after_button = EnamelButton("After Next →", compact=True)
        neighbor_row.addWidget(self.place_before_button)
        neighbor_row.addWidget(self.place_after_button)
        neighbor_row.addStretch(1)
        timing_col.addLayout(neighbor_row)

        duration_row = QHBoxLayout()
        duration_row.setSpacing(6)
        duration_label = QLabel("Duration:")
        duration_label.setFont(ui_font(11))
        duration_label.setStyleSheet(f"color: {INK_MUTED_DARK}; background: transparent;")
        self.duration_input = QLineEdit()
        self.duration_input.setPlaceholderText("S.hh")
        self.duration_input.setFixedWidth(78)
        self.duration_input.setAlignment(Qt.AlignmentFlag.AlignCenter)
        duration_label.setBuddy(self.duration_input)
        duration_row.addWidget(duration_label)
        duration_row.addWidget(self.duration_input)
        duration_row.addStretch(1)
        timing_col.addLayout(duration_row)
        timing_col.addStretch(1)
        clip_body.addLayout(timing_col, 1)

        self._clip_vline = QFrame(clip_card)
        self._clip_vline.setFrameShape(QFrame.Shape.VLine)
        self._clip_vline.setFixedWidth(1)
        self._clip_vline.setStyleSheet(f"background: {BRASS_DARK}; border: none;")
        clip_body.addWidget(self._clip_vline)

        # Right side of walnut card: Battle Music / Audio Volume with Blender VolumeDial
        audio_col = QHBoxLayout()
        audio_col.setSpacing(8)
        audio_meta = QVBoxLayout()
        audio_meta.setSpacing(6)
        audio_header = QHBoxLayout()
        audio_header.setSpacing(5)
        self.audio_section_label = QLabel("Battle Music")
        self.audio_section_label.setFont(display_font(12))
        self.audio_section_label.setStyleSheet(f"color: {INK_ON_DARK}; background: transparent;")
        audio_header.addWidget(self.audio_section_label)
        audio_header.addWidget(_SessionHelpButton("Clip Volume", VolumeDial.HELP, dark=True))
        audio_header.addStretch(1)
        audio_meta.addLayout(audio_header)
        self.battle_music_loop_checkbox = BrassCheckBox("Replay when finished", surface="dark")
        self.battle_music_loop_checkbox.setFont(ui_font(11))
        audio_meta.addWidget(self.battle_music_loop_checkbox)
        audio_meta.addStretch(1)
        audio_col.addLayout(audio_meta, 1)

        dial_col = QVBoxLayout()
        dial_col.setSpacing(2)
        dial_col.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter)
        self.volume_slider = VolumeDial()
        self.volume_slider.setFixedSize(88, 88)
        self.volume_slider.setAccessibleName("Selected clip volume")
        self.volume_label = QLabel("100%")
        self.volume_label.setFont(ui_font(12, tabular=True))
        self.volume_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.volume_label.setStyleSheet(f"color: {BRASS_BRIGHT}; background: transparent;")
        dial_col.addWidget(self.volume_slider, alignment=Qt.AlignmentFlag.AlignCenter)
        dial_col.addWidget(self.volume_label, alignment=Qt.AlignmentFlag.AlignCenter)
        audio_col.addLayout(dial_col)
        clip_body.addLayout(audio_col, 1)
        clip_layout.addLayout(clip_body)
        left_layout.addWidget(clip_card)

        # Movement Count Rule felt bar
        movement_card = ForestBaizeTray(left_column, lined=True)
        movement_card.setContentsMargins(10, 7, 10, 7)
        movement_row = QHBoxLayout(movement_card)
        movement_row.setContentsMargins(0, 0, 0, 0)
        movement_row.setSpacing(8)
        movement_title = QLabel("Movement Count Rule")
        movement_title.setFont(display_font(12))
        movement_title.setStyleSheet(f"color: {INK_ON_DARK}; background: transparent;")
        movement_row.addWidget(movement_title)
        movement_row.addWidget(_SessionHelpButton(
            "Movement Count Rule",
            "Choose how diagonal movement distance is calculated on the battle grid. Stored as a device preference.",
            dark=True,
        ))
        self.movement_count_mode_combo = QComboBox()
        self.movement_count_mode_combo.setMinimumContentsLength(8)
        self.movement_count_mode_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.movement_count_mode_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.movement_count_mode_combo.setAccessibleName("Movement Count Rule")
        self.movement_count_mode_combo.addItem("5e Simple Diagonals", "5e_simple")
        self.movement_count_mode_combo.addItem("Orthogonal", "orthogonal")
        self.movement_count_mode_combo.addItem("DMG Alternating", "dmg_alternating")
        movement_row.addWidget(self.movement_count_mode_combo, 1)
        left_layout.addWidget(movement_card)

        # Pending overrides summary line
        summary_row = QHBoxLayout()
        summary_row.setSpacing(6)
        summary_row.addStretch(1)
        self.pending_summary_label = QLabel("0 modified clips · 0 session skips")
        self.pending_summary_label.setFont(ui_font(11, tabular=True))
        self.pending_summary_label.setStyleSheet(f"color: {INK_ON_DARK}; background: transparent;")
        summary_row.addWidget(self.pending_summary_label)
        summary_row.addWidget(_SessionHelpButton(
            "Session Overrides",
            "Clip overrides remain session-only until you click Apply Clip Changes to Campaign. Skip ranges are always temporary for this session.",
            dark=True,
        ))
        summary_row.addStretch(1)
        left_layout.addLayout(summary_row)
        left_layout.addStretch(1)
        self._columns_layout.addWidget(left_column, 3)

        # ---- RIGHT COLUMN: Full Manual (Charcoal/Obsidian), Fog & Terrain (Felt), Encounter Tokens (Parchment) ----
        self.battle_tools = QWidget(controls_container)
        battle_layout = QVBoxLayout(self.battle_tools)
        battle_layout.setContentsMargins(0, 0, 0, 0)
        battle_layout.setSpacing(6)

        self.manual_controls_group = QFrame(self.battle_tools)
        self.manual_controls_group.setObjectName("sessionManualCard")
        self.manual_controls_group.setStyleSheet(
            "#sessionManualCard { background: #191c1b; border: 1px solid #85623b; border-radius: 6px; }"
        )
        manual_controls_layout = QVBoxLayout(self.manual_controls_group)
        manual_controls_layout.setContentsMargins(10, 5, 10, 6)
        manual_controls_layout.setSpacing(3)
        manual_header = QHBoxLayout()
        manual_header.setSpacing(6)
        manual_header.addStretch(1)
        manual_title = QLabel("Full Manual")
        manual_title.setFont(display_font(14))
        manual_title.setStyleSheet(f"color: {INK_ON_DARK}; background: transparent;")
        manual_header.addWidget(manual_title)
        manual_header.addWidget(_SessionHelpButton(
            "Full Manual",
            "Flip the lever ON to override all five combat automation rules immediately during an active encounter.",
            dark=True,
        ))
        manual_header.addStretch(1)
        manual_controls_layout.addLayout(manual_header)

        self.full_manual_checkbox = ManualLever()
        self.full_manual_checkbox.setToolTip("Handle every listed combat rule manually for this encounter.")
        manual_controls_layout.addWidget(self.full_manual_checkbox, alignment=Qt.AlignmentFlag.AlignCenter)

        manual_grid = QGridLayout()
        manual_grid.setHorizontalSpacing(8)
        manual_grid.setVerticalSpacing(2)
        self._manual_control_checkboxes: dict[str, BrassCheckBox] = {}
        for index, (control_id, label, description) in enumerate(MANUAL_CONTROL_FEATURES):
            checkbox = BrassCheckBox(label, surface="dark")
            checkbox.setFont(ui_font(10))
            checkbox.setFixedHeight(21)
            checkbox.setToolTip(description)
            checkbox.toggled.connect(
                lambda enabled, feature_id=control_id: self._handle_manual_control_toggled(feature_id, enabled)
            )
            manual_grid.addWidget(checkbox, index % 3, index // 3)
            self._manual_control_checkboxes[control_id] = checkbox
        self.manual_controls_status_label = QLabel()
        self.manual_controls_status_label.setWordWrap(True)
        self.manual_controls_status_label.setFont(ui_font(10))
        self.manual_controls_status_label.setStyleSheet(f"color: {BRASS_BRIGHT}; background: transparent;")
        manual_grid.addWidget(self.manual_controls_status_label, 2, 1)
        manual_controls_layout.addLayout(manual_grid)
        battle_layout.addWidget(self.manual_controls_group)

        # Fog & Terrain felt card
        fog_card = ForestBaizeTray(self.battle_tools, lined=True)
        fog_card.setContentsMargins(10, 5, 10, 6)
        fog_card_layout = QVBoxLayout(fog_card)
        fog_card_layout.setContentsMargins(0, 0, 0, 0)
        fog_card_layout.setSpacing(4)
        fog_title = QLabel("Fog & Terrain")
        fog_title.setFont(display_font(13))
        fog_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        fog_title.setStyleSheet(f"color: {INK_ON_DARK}; background: transparent;")
        fog_card_layout.addWidget(fog_title)

        fog_checks = QHBoxLayout()
        fog_checks.setSpacing(10)
        self.add_fog_checkbox = BrassCheckBox("Add Fog", surface="dark")
        self.add_difficult_terrain_checkbox = BrassCheckBox("Difficult Terrain", surface="dark")
        self.add_fog_checkbox.setFont(ui_font(11))
        self.add_difficult_terrain_checkbox.setFont(ui_font(11))
        self.add_fog_checkbox.setFixedHeight(22)
        self.add_difficult_terrain_checkbox.setFixedHeight(22)
        fog_checks.addWidget(self.add_fog_checkbox)
        fog_checks.addWidget(self.add_difficult_terrain_checkbox)
        fog_checks.addStretch(1)
        fog_card_layout.addLayout(fog_checks)

        fog_mode_row = QHBoxLayout()
        fog_mode_row.setSpacing(6)
        self.fog_mode_combo = QComboBox()
        self.fog_mode_combo.setAccessibleName("Fog Type")
        self.fog_mode_combo.addItem(FOG_MODE_LABELS[FOG_MODE_HIDE_TOKEN], FOG_MODE_HIDE_TOKEN)
        self.fog_mode_combo.addItem(FOG_MODE_LABELS[FOG_MODE_ALL], FOG_MODE_ALL)
        self.fog_color_swatch = QFrame(fog_card)
        self.fog_color_swatch.setFixedSize(24, 24)
        self.fog_color_button = EnamelButton("Choose Color", compact=True)
        fog_mode_row.addWidget(self.fog_mode_combo, 1)
        fog_mode_row.addWidget(self.fog_color_swatch)
        fog_mode_row.addWidget(self.fog_color_button)
        fog_card_layout.addLayout(fog_mode_row)
        battle_layout.addWidget(fog_card)

        # Encounter Tokens parchment ledger card
        token_card = LedgerSheet()
        token_layout = QVBoxLayout(token_card)
        token_layout.setContentsMargins(12, 7, 12, 8)
        token_layout.setSpacing(4)
        token_title = QLabel("Encounter Tokens")
        token_title.setObjectName("ledgerHeading")
        token_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        token_layout.addWidget(token_title)

        token_headers = QHBoxLayout()
        token_headers.setContentsMargins(6, 0, 6, 0)
        token_headers.setSpacing(4)
        for caption, width, align in (
            ("Token", 0, Qt.AlignmentFlag.AlignLeft),
            ("Location", 60, Qt.AlignmentFlag.AlignCenter),
            ("HP", 54, Qt.AlignmentFlag.AlignCenter),
            ("Init", 32, Qt.AlignmentFlag.AlignRight),
        ):
            lbl = QLabel(caption)
            lbl.setFont(ui_font(10))
            lbl.setStyleSheet(f"color: {INK_MUTED_PARCHMENT}; background: transparent;")
            lbl.setAlignment(align | Qt.AlignmentFlag.AlignVCenter)
            if width:
                lbl.setFixedWidth(width)
                token_headers.addWidget(lbl)
            else:
                token_headers.addWidget(lbl, 1)
        token_layout.addLayout(token_headers)

        self.battle_token_list = BattleTokenListWidget()
        self.battle_token_list.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        self.battle_token_list.setItemDelegate(_SessionTokenDelegate(self.battle_token_list))
        self.battle_token_list.setUniformItemSizes(True)
        self.battle_token_list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.battle_token_list.setObjectName("sessionEncounterTokens")
        self.battle_token_list.setStyleSheet("#sessionEncounterTokens { border: none; background: transparent; }")
        self.battle_token_list.viewport().setAutoFillBackground(False)
        token_layout.addWidget(self.battle_token_list, 1)

        self.selected_token_location_label = QLabel("No token selected")
        self.selected_token_location_label.setTextFormat(Qt.TextFormat.PlainText)
        self.selected_token_location_label.setFont(ui_font(10))
        self.selected_token_location_label.setStyleSheet(f"color: {INK_MUTED_PARCHMENT}; background: transparent;")
        token_layout.addWidget(self.selected_token_location_label)

        token_actions = QGridLayout()
        token_actions.setHorizontalSpacing(6)
        token_actions.setVerticalSpacing(4)
        self.toggle_visibility_button = EnamelButton("Set Hidden", compact=True)
        self.toggle_participation_button = EnamelButton("Set Reserve", compact=True)
        self.move_stage_button = EnamelButton("Move to Stage...", compact=True)
        self.edit_token_profile_button = EnamelButton("Edit Profile...", compact=True)
        for button in (self.toggle_visibility_button, self.toggle_participation_button,
                       self.move_stage_button, self.edit_token_profile_button):
            button.setFixedHeight(28)
        token_actions.addWidget(self.toggle_visibility_button, 0, 0)
        token_actions.addWidget(self.toggle_participation_button, 0, 1)
        token_actions.addWidget(self.move_stage_button, 1, 0)
        token_actions.addWidget(self.edit_token_profile_button, 1, 1)
        token_layout.addLayout(token_actions)

        self.manage_initiative_button = EnamelButton("Manage Initiative...", variant="accent", compact=True)
        self.manage_initiative_button.setFixedHeight(30)
        token_layout.addWidget(self.manage_initiative_button)
        battle_layout.addWidget(token_card, 1)
        self._columns_layout.addWidget(self.battle_tools, 2)

        # Persistent bottom footer (always pinned outside scroll area)
        shell_layout.addWidget(BrassDivider())
        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        self.reset_overrides_button = EnamelButton("Reset Session Overrides", compact=True)
        self.apply_to_campaign_button = EnamelButton("Apply Clip Changes to Campaign", variant="primary", compact=True)
        action_row.addWidget(self.reset_overrides_button)
        action_row.addStretch(1)
        action_row.addWidget(self.apply_to_campaign_button)
        shell_layout.addLayout(action_row)
        self.setMinimumSize(600, 320)

        self.clip_selector.currentIndexChanged.connect(self._handle_clip_selection_changed)
        self.mini_timeline.clipSelected.connect(self._set_selected_clip_id)
        self.mini_timeline.clipDragged.connect(self._handle_mini_timeline_clip_dragged)
        self.mini_timeline.hoverTimeChanged.connect(self._handle_timeline_hover_time_changed)
        self.mini_timeline.skipRangeDrawn.connect(self._handle_skip_range_drawn)

        self.hide_clip_button.clicked.connect(self._toggle_selected_clip_hidden)
        self.revert_clip_button.clicked.connect(self._revert_selected_clip_overrides)
        self.move_earlier_button.clicked.connect(lambda: self._nudge_selected_clip(-1.0))
        self.move_later_button.clicked.connect(lambda: self._nudge_selected_clip(1.0))
        self.place_before_button.clicked.connect(self._place_selected_before_previous)
        self.place_after_button.clicked.connect(self._place_selected_after_next)

        self.start_time_input.editingFinished.connect(self._apply_start_time_input_change)
        self.duration_input.editingFinished.connect(self._apply_duration_input_change)
        self.volume_slider.valueChanged.connect(self._handle_volume_slider_changed)
        self.battle_music_loop_checkbox.stateChanged.connect(self._handle_battle_music_loop_changed)

        self.add_skip_range_button.clicked.connect(self._add_skip_range_from_inputs)
        self.add_skip_from_playhead_button.clicked.connect(self._add_skip_range_from_playhead)
        self.remove_skip_range_button.clicked.connect(self._remove_selected_skip_range)
        self.skip_mode.currentChanged.connect(self._handle_skip_mode_changed)

        self.reset_overrides_button.clicked.connect(self._reset_session_overrides)
        self.apply_to_campaign_button.clicked.connect(self.applyClipChangesRequested.emit)
        self.play_pause_button.clicked.connect(self.playPauseRequested.emit)
        self.end_encounter_button.clicked.connect(self.endEncounterRequested.emit)
        self.add_fog_checkbox.stateChanged.connect(self._handle_fog_tool_settings_changed)
        self.add_difficult_terrain_checkbox.stateChanged.connect(self._handle_difficult_terrain_tool_changed)
        self.fog_mode_combo.currentIndexChanged.connect(self._handle_fog_tool_settings_changed)
        self.fog_color_button.clicked.connect(self._choose_fog_color)
        self.full_manual_checkbox.toggled.connect(self._handle_full_manual_toggled)
        self.battle_token_list.tokenSelectionCommitted.connect(self._handle_battle_token_selection_committed)
        self.movement_count_mode_combo.currentIndexChanged.connect(self._handle_movement_count_mode_changed)
        self.manage_initiative_button.clicked.connect(self.initiativeManagerRequested.emit)
        self.toggle_participation_button.clicked.connect(self._handle_toggle_participation_clicked)
        self.toggle_visibility_button.clicked.connect(self._handle_toggle_visibility_clicked)
        self.move_stage_button.clicked.connect(self._handle_move_stage_clicked)
        self.edit_token_profile_button.clicked.connect(self._handle_edit_token_profile_clicked)
        self.set_session_controls_state(False, False)
        self._refresh_fog_color_button()
        self._refresh_battle_token_controls()
        self._refresh_manual_controls()
        self._set_mini_timeline_mode("move_clips")
        self._refresh_selected_clip_controls()
        self._refresh_override_summary()
        apply_v13_theme(self, "mixed")
        self._update_responsive_columns(self.width())

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._update_responsive_columns(self.width())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_responsive_columns(event.size().width())

    def _available_columns_width(self, dialog_width: int) -> int:
        shell_item = self.layout().itemAt(0) if self.layout() is not None else None
        shell = shell_item.widget() if shell_item is not None else None
        chrome = 36
        if shell is not None:
            shell_margins = shell.contentsMargins()
            chrome = shell_margins.left() + shell_margins.right()
            if shell.layout() is not None:
                layout_margins = shell.layout().contentsMargins()
                chrome += layout_margins.left() + layout_margins.right()
        scrollbar = self.controls_scroll.verticalScrollBar()
        sb_width = max(scrollbar.width(), scrollbar.sizeHint().width(), 16)
        estimated = max(0, dialog_width - chrome - sb_width)
        viewport_w = self.controls_scroll.viewport().width()
        if self.isVisible() and viewport_w > 0:
            if not scrollbar.isVisible():
                return min(estimated, max(0, viewport_w - sb_width))
            return min(estimated, viewport_w)
        return estimated

    def _update_responsive_columns(self, width: int) -> None:
        self.banner_title.setText("Session" if width < 860 else "DM Session Controls")
        clip_dir = (
            QBoxLayout.Direction.LeftToRight
            if width >= 660
            else QBoxLayout.Direction.TopToBottom
        )
        if self._clip_body_layout.direction() != clip_dir:
            self._clip_body_layout.setDirection(clip_dir)
            self._clip_vline.setVisible(clip_dir == QBoxLayout.Direction.LeftToRight)
            self._clip_body_layout.invalidate()

        left_item = self._columns_layout.itemAt(0)
        right_item = self._columns_layout.itemAt(1)
        left_widget = left_item.widget() if left_item else None
        right_widget = right_item.widget() if right_item else None
        if left_widget is not None and left_widget.layout() is not None:
            left_widget.layout().invalidate()
        left_min = left_widget.minimumSizeHint().width() if left_widget is not None else 570
        right_min = right_widget.minimumSizeHint().width() if right_widget is not None else 356
        margins = self._columns_layout.contentsMargins()
        spacing = max(0, self._columns_layout.spacing())
        two_col_min = left_min + right_min + spacing + margins.left() + margins.right()

        direction = (
            QBoxLayout.Direction.LeftToRight
            if self._available_columns_width(width) >= two_col_min
            else QBoxLayout.Direction.TopToBottom
        )
        if self._columns_layout.direction() != direction:
            self._columns_layout.setDirection(direction)

    def closeEvent(self, event) -> None:
        save_window_geometry(self, "dm_control_panel")
        super().closeEvent(event)

    def _revert_selected_clip_overrides(self) -> None:
        if not self._selected_clip_id:
            return
        clip_overrides = self._runtime_state.get("clip_overrides")
        if isinstance(clip_overrides, dict) and self._selected_clip_id in clip_overrides:
            clip_overrides.pop(self._selected_clip_id, None)
            self._emit_runtime_state_changed()

    def _refresh_override_summary(self) -> None:
        overrides = self._runtime_state.get("clip_overrides", {})
        modified_clips = sum(1 for v in overrides.values() if isinstance(v, dict) and v) if isinstance(overrides, dict) else 0
        skips = self._runtime_state.get("skip_ranges", [])
        skip_count = sum(1 for r in skips if isinstance(r, dict) and r.get("enabled", True)) if isinstance(skips, list) else 0
        clip_word = "clip" if modified_clips == 1 else "clips"
        skip_word = "skip" if skip_count == 1 else "skips"
        self.pending_summary_label.setText(f"{modified_clips} modified {clip_word} · {skip_count} session {skip_word}")
        self.draw_skip_mode_button.setText(f"Draw Skip · {skip_count}" if skip_count else "Draw Skip")
        has_clip_override = bool(
            self._selected_clip_id
            and isinstance(overrides, dict)
            and bool(overrides.get(self._selected_clip_id))
        )
        self.revert_clip_button.setEnabled(has_clip_override)
        self.skip_range_list.setVisible(
            self.skip_range_list.count() > 0 or self.draw_skip_mode_button.isChecked()
        )

    def set_playhead_time(self, time_seconds: float):
        clamped = max(0.0, float(time_seconds))
        if abs(clamped - self._playhead_time) < 1e-6:
            return
        self._playhead_time = clamped
        self.mini_timeline.set_playhead_time(clamped)
        self.playheadTimeReflected.emit(clamped)

    def set_clip_snapshot(self, clip_snapshots: list[dict[str, Any]]):
        self._clip_snapshots = list(clip_snapshots)
        self._refresh_clip_selector()
        self._refresh_selected_clip_controls()
        self._refresh_mini_timeline()

    def set_runtime_state(self, runtime_state: dict[str, Any]):
        self._runtime_state = self._normalize_runtime_state(runtime_state)
        self._refresh_skip_range_list()
        self._refresh_selected_clip_controls()
        self._refresh_mini_timeline()

    def set_selected_clip_id(self, clip_id: Union[str, None]):
        self._set_selected_clip_id(clip_id)

    def get_selected_clip_id(self) -> Union[str, None]:
        return self._selected_clip_id

    def set_session_controls_state(self, is_timeline_playing: bool, in_battle_mode: bool) -> None:
        self._is_timeline_playing = bool(is_timeline_playing)
        self._in_battle_mode = bool(in_battle_mode)
        if self._in_battle_mode:
            self.play_pause_button.setText("Play")
            self.play_pause_button.setEnabled(False)
            self.session_context_label.setText("Encounter Active")
        else:
            self.play_pause_button.setText("Pause" if self._is_timeline_playing else "Play")
            self.play_pause_button.setEnabled(True)
            self.session_context_label.setText("Playing" if self._is_timeline_playing else "Session Ready")
        self.end_encounter_button.setEnabled(self._in_battle_mode)
        self.add_fog_checkbox.setEnabled(self._in_battle_mode)
        self.add_difficult_terrain_checkbox.setEnabled(self._in_battle_mode)
        self.fog_mode_combo.setEnabled(self._in_battle_mode)
        self.fog_color_button.setEnabled(self._in_battle_mode)
        if not self._in_battle_mode and self.add_fog_checkbox.isChecked():
            self.add_fog_checkbox.setChecked(False)
        if not self._in_battle_mode and self.add_difficult_terrain_checkbox.isChecked():
            self.add_difficult_terrain_checkbox.setChecked(False)
        self._refresh_battle_token_controls()
        self._refresh_manual_controls()
        self.sessionControlsReflected.emit()

    def set_manual_controls_state(
        self,
        full_manual_enabled: bool,
        feature_states: dict[str, bool],
    ) -> None:
        self._full_manual_enabled = bool(full_manual_enabled)
        self._manual_control_states = {
            feature_id: bool(feature_states.get(feature_id, False))
            for feature_id, _, _ in MANUAL_CONTROL_FEATURES
        }
        self._refresh_manual_controls()

    def _refresh_manual_controls(self) -> None:
        if not hasattr(self, "full_manual_checkbox"):
            return
        self._is_refreshing_manual_controls_ui = True
        try:
            if self.full_manual_checkbox.isChecked() != self._full_manual_enabled:
                with QSignalBlocker(self.full_manual_checkbox):
                    self.full_manual_checkbox.setChecked(self._full_manual_enabled)
            self.full_manual_checkbox.setEnabled(self._in_battle_mode)
            for feature_id, checkbox in self._manual_control_checkboxes.items():
                target_checked = bool(self._manual_control_states.get(feature_id, False))
                if checkbox.isChecked() != target_checked:
                    with QSignalBlocker(checkbox):
                        checkbox.setChecked(target_checked)
                checkbox.setEnabled(self._in_battle_mode and not self._full_manual_enabled)
        finally:
            self._is_refreshing_manual_controls_ui = False

        if not self._in_battle_mode:
            self.manual_controls_status_label.setText("Open an encounter to edit")
        elif self._full_manual_enabled:
            self.manual_controls_status_label.setText("All rules manual")
        else:
            enabled_count = sum(1 for enabled in self._manual_control_states.values() if enabled)
            self.manual_controls_status_label.setText(
                "All rules automatic"
                if not enabled_count
                else f"{enabled_count} rule group(s) manual"
            )

    def _handle_full_manual_toggled(self, enabled: bool) -> None:
        if self._is_refreshing_manual_controls_ui or not self._in_battle_mode:
            return
        self._full_manual_enabled = bool(enabled)
        self._refresh_manual_controls()
        self.fullManualModeToggled.emit(bool(enabled))

    def _handle_manual_control_toggled(self, feature_id: str, enabled: bool) -> None:
        if self._is_refreshing_manual_controls_ui or not self._in_battle_mode:
            return
        self._manual_control_states[feature_id] = bool(enabled)
        self._refresh_manual_controls()
        self.manualControlToggled.emit(feature_id, bool(enabled))

    def set_paint_tool_state(self, fog: bool, terrain: bool, mode: str, color: str) -> None:
        with QSignalBlocker(self.add_fog_checkbox), QSignalBlocker(self.add_difficult_terrain_checkbox), QSignalBlocker(self.fog_mode_combo):
            self.add_fog_checkbox.setChecked(fog)
            self.add_difficult_terrain_checkbox.setChecked(terrain)
            self.fog_mode_combo.setCurrentIndex(self.fog_mode_combo.findData(mode))
        self._fog_color = color
        self._refresh_fog_color_button()

    def set_battle_token_state(
        self,
        tokens: list[dict[str, Any]],
        selected_token_id: Union[str, None],
    ) -> None:
        normalized_tokens: list[dict[str, Any]] = []
        for token in tokens:
            if not isinstance(token, dict):
                continue
            token_id = token.get("id")
            if not isinstance(token_id, str) or not token_id:
                continue
            normalized_tokens.append(
                {
                    "id": token_id,
                    "name": str(token.get("name", "Token")),
                    "hp": token.get("hp"),
                    "max_hp": token.get("max_hp"),
                    "initiative": token.get("initiative"),
                    "combat_participation": str(token.get("combat_participation", "active")),
                    "player_visibility": str(token.get("player_visibility", "visible")),
                    "grid_location": str(token.get("grid_location", "")),
                    "grid_x": token.get("grid_x"),
                    "grid_y": token.get("grid_y"),
                    "tier_id": str(token.get("tier_id", "")),
                    "tier_name": str(token.get("tier_name", "")),
                    "status": str(token.get("status", "alive")),
                    "portrait_path": str(token.get("skin_path") or token.get("path") or ""),
                }
            )
        self._battle_tokens = normalized_tokens
        valid_token_ids = {str(token.get("id", "")) for token in self._battle_tokens if str(token.get("id", ""))}
        if self._selected_battle_token_id not in valid_token_ids:
            self._selected_battle_token_id = selected_token_id if selected_token_id in valid_token_ids else None
        self._selected_battle_token_ids.intersection_update(valid_token_ids)
        if self._selected_battle_token_id:
            self._selected_battle_token_ids.add(self._selected_battle_token_id)
        elif self._selected_battle_token_ids:
            self._selected_battle_token_id = self._ordered_selected_battle_token_ids()[0]
        self._refresh_battle_token_controls()

    def reflect_map_token_selection(self, token_id: str) -> None:
        if len(self._selected_battle_token_ids) > 1 or not token_id or token_id == self._selected_battle_token_id:
            return
        if token_id not in {token["id"] for token in self._battle_tokens}:
            return
        self._selected_battle_token_id = token_id
        if token_id not in self._selected_battle_token_ids:
            self._selected_battle_token_ids = {token_id}
        self._refresh_battle_token_controls()

    def set_movement_count_mode(self, mode: str) -> None:
        valid_modes = {"5e_simple", "orthogonal", "dmg_alternating"}
        normalized_mode = mode if mode in valid_modes else "5e_simple"
        index = self.movement_count_mode_combo.findData(normalized_mode)
        if index < 0:
            index = 0
        self._is_refreshing_movement_mode_ui = True
        self.movement_count_mode_combo.setCurrentIndex(index)
        self._is_refreshing_movement_mode_ui = False

    def _refresh_fog_color_button(self) -> None:
        color = QColor(self._fog_color)
        if not color.isValid():
            color = QColor(DEFAULT_FOG_COLOR)
            self._fog_color = color.name()
        self.fog_color_button.setText(color.name().upper())
        self.fog_color_swatch.setStyleSheet(
            f"background-color: {color.name()}; border: 1px solid {BRASS_MID}; border-radius: 3px;"
        )
        self.fog_color_swatch.setToolTip(f"Fog color {color.name().upper()}")
        self.fog_color_button.setToolTip(f"Choose Fog Color ({color.name().upper()})")

    def _current_fog_mode(self) -> str:
        mode = self.fog_mode_combo.currentData()
        return mode if isinstance(mode, str) and mode in {FOG_MODE_HIDE_TOKEN, FOG_MODE_ALL} else DEFAULT_FOG_MODE

    @pyqtSlot()
    def _choose_fog_color(self) -> None:
        initial_color = QColor(self._fog_color)
        if not initial_color.isValid():
            initial_color = QColor(DEFAULT_FOG_COLOR)
        chosen = QColorDialog.getColor(initial_color, self, "Choose Fog Color")
        if not chosen.isValid():
            return
        self._fog_color = chosen.name()
        self._refresh_fog_color_button()
        self._handle_fog_tool_settings_changed()

    def _handle_fog_tool_settings_changed(self) -> None:
        if self.add_fog_checkbox.isChecked() and self.add_difficult_terrain_checkbox.isChecked():
            with QSignalBlocker(self.add_difficult_terrain_checkbox):
                self.add_difficult_terrain_checkbox.setChecked(False)
        self.fogToolSettingsChanged.emit(
            bool(self.add_fog_checkbox.isChecked() and self._in_battle_mode),
            self._current_fog_mode(),
            self._fog_color,
        )

    def _handle_difficult_terrain_tool_changed(self) -> None:
        if self.add_difficult_terrain_checkbox.isChecked() and self.add_fog_checkbox.isChecked():
            with QSignalBlocker(self.add_fog_checkbox):
                self.add_fog_checkbox.setChecked(False)
        self.difficultTerrainToolToggled.emit(
            bool(self.add_difficult_terrain_checkbox.isChecked() and self._in_battle_mode)
        )

    def _normalize_runtime_state(self, runtime_state: dict[str, Any]) -> dict[str, Any]:
        normalized = {"clip_overrides": {}, "skip_ranges": [], "meta": {}}
        if not isinstance(runtime_state, dict):
            return normalized
        clip_overrides = runtime_state.get("clip_overrides", {})
        if isinstance(clip_overrides, dict):
            for key, value in clip_overrides.items():
                if isinstance(key, str) and key and isinstance(value, dict):
                    normalized["clip_overrides"][key] = dict(value)
        skip_ranges = runtime_state.get("skip_ranges", [])
        if isinstance(skip_ranges, list):
            normalized["skip_ranges"] = [dict(value) for value in skip_ranges if isinstance(value, dict)]
        meta = runtime_state.get("meta", {})
        if isinstance(meta, dict):
            normalized["meta"] = dict(meta)
        return normalized

    def _emit_runtime_state_changed(self):
        self.runtimeStateChanged.emit(copy.deepcopy(self._runtime_state))

    def _get_selected_clip(self) -> Union[dict[str, Any], None]:
        if not self._selected_clip_id:
            return None
        for clip in self._clip_snapshots:
            if str(clip.get("id")) == self._selected_clip_id:
                return clip
        return None

    def _get_clip_override(self, clip_id: str) -> dict[str, Any]:
        clip_overrides = self._runtime_state.setdefault("clip_overrides", {})
        override = clip_overrides.get(clip_id)
        if not isinstance(override, dict):
            override = {}
            clip_overrides[clip_id] = override
        return override

    def _cleanup_override_for_clip(self, clip_id: str):
        clip = None
        for clip_entry in self._clip_snapshots:
            if str(clip_entry.get("id")) == clip_id:
                clip = clip_entry
                break
        if not clip:
            return
        clip_overrides = self._runtime_state.get("clip_overrides", {})
        if not isinstance(clip_overrides, dict):
            return
        override = clip_overrides.get(clip_id)
        if not isinstance(override, dict):
            return

        if "hidden" in override and override["hidden"] != bool(clip.get("enabled", True)):
            override.pop("hidden", None)
        if "start_time" in override:
            authored_start = float(clip.get("start_time", 0.0))
            if abs(float(override["start_time"]) - authored_start) < 1e-5:
                override.pop("start_time", None)
        if "duration" in override and clip.get("track") != "Battle":
            authored_duration = float(clip.get("duration", 0.0))
            if abs(float(override["duration"]) - authored_duration) < 1e-5:
                override.pop("duration", None)
        if "volume" in override and clip.get("track") == "Audio":
            authored_volume = float(clip.get("volume", 1.0))
            if abs(float(override["volume"]) - authored_volume) < 1e-5:
                override.pop("volume", None)
        if "battle_music_volume" in override and clip.get("track") == "Battle":
            authored_volume = float(clip.get("battle_music_volume", 1.0))
            if abs(float(override["battle_music_volume"]) - authored_volume) < 1e-5:
                override.pop("battle_music_volume", None)
        if "battle_music_loop" in override and clip.get("track") == "Battle":
            authored_loop = bool(clip.get("battle_music_loop", True))
            if bool(override["battle_music_loop"]) == authored_loop:
                override.pop("battle_music_loop", None)

        if not override:
            clip_overrides.pop(clip_id, None)

    def _refresh_clip_selector(self):
        with QSignalBlocker(self.clip_selector):
            self.clip_selector.clear()
            for clip in self._clip_snapshots:
                clip_id = str(clip.get("id"))
                name = str(clip.get("name", "Unnamed"))
                track = str(clip.get("track", "?"))
                marker = " [Hidden]" if not clip.get("effective_visible", True) else ""
                self.clip_selector.addItem(f"{name} ({track}){marker}", clip_id)
            self.clip_selector.setCurrentIndex(self.clip_selector.findData(self._selected_clip_id))

    def _refresh_skip_range_list(self):
        previous_item = self.skip_range_list.currentItem()
        previous_id = previous_item.data(Qt.ItemDataRole.UserRole) if previous_item else None
        self.skip_range_list.clear()
        skip_ranges = self._runtime_state.get("skip_ranges", [])
        if not isinstance(skip_ranges, list):
            return
        for skip_range in skip_ranges:
            if not isinstance(skip_range, dict):
                continue
            try:
                start_time = float(skip_range.get("start", 0.0))
                end_time = float(skip_range.get("end", 0.0))
            except (TypeError, ValueError):
                continue
            range_id = str(skip_range.get("id", ""))
            enabled = bool(skip_range.get("enabled", True))
            prefix = "" if enabled else "[OFF] "
            text = (
                f"{prefix}{TimelineEditorWidget.format_time_to_mmss_hund(start_time)} → "
                f"{TimelineEditorWidget.format_time_to_mmss_hund(end_time)}"
            )
            item = QListWidgetItem(svg_icon("notes-scroll", size=14, color=BRASS_BRIGHT), text)
            item.setData(Qt.ItemDataRole.UserRole, range_id)
            self.skip_range_list.addItem(item)
            if range_id == previous_id:
                self.skip_range_list.setCurrentItem(item)
        self._refresh_override_summary()

    def _refresh_mini_timeline(self):
        self.mini_timeline.set_data(
            self._clip_snapshots,
            self._runtime_state.get("skip_ranges", []),
            self._playhead_time,
            self._selected_clip_id,
        )
        self.sessionControlsReflected.emit()

    def _refresh_selected_clip_controls(self):
        clip = self._get_selected_clip()
        self._is_refreshing_ui = True
        self.start_time_input.setEnabled(clip is not None)
        if not clip:
            self.hide_clip_button.setText("Hide Clip")
            self.audio_section_label.setText("Clip Audio")
            self.volume_label.setText("100%")
            self.start_time_input.clear()
            self.duration_input.clear()
            self.duration_input.setEnabled(False)
            self.volume_slider.set_value_with_restore(100, 100)
            self.volume_slider.setEnabled(False)
            self.battle_music_loop_checkbox.setChecked(True)
            self.battle_music_loop_checkbox.setEnabled(False)
            self.hide_clip_button.setEnabled(False)
            self.move_earlier_button.setEnabled(False)
            self.move_later_button.setEnabled(False)
            self.place_before_button.setEnabled(False)
            self.place_after_button.setEnabled(False)
            self._is_refreshing_ui = False
            self._refresh_override_summary()
            return

        self.hide_clip_button.setEnabled(True)
        self.move_earlier_button.setEnabled(True)
        self.move_later_button.setEnabled(True)
        self.place_before_button.setEnabled(True)
        self.place_after_button.setEnabled(True)

        effective_start = float(clip.get("effective_start_time", clip.get("start_time", 0.0)))
        self._displayed_start_text = TimelineEditorWidget.format_time_to_mmss_hund(effective_start)
        self.start_time_input.setText(self._displayed_start_text)

        clip_track = str(clip.get("track", ""))
        if clip_track == "Battle":
            self._displayed_duration_text = "N/A"
            self.duration_input.setText("N/A")
            self.duration_input.setEnabled(False)
        else:
            effective_duration = float(clip.get("effective_duration", clip.get("duration", 5.0)))
            self._displayed_duration_text = TimelineEditorWidget.format_time_to_mmss_hund(effective_duration)
            self.duration_input.setText(self._displayed_duration_text)
            self.duration_input.setEnabled(True)

        authored_volume = 1.0
        if clip_track == "Audio":
            self.audio_section_label.setText("Audio Volume")
            effective_volume = float(clip.get("effective_volume", 1.0))
            authored_volume = float(clip.get("volume", 1.0))
            self.volume_slider.setEnabled(True)
        elif clip_track == "Battle" and isinstance(clip.get("battle_music_path"), str) and clip.get("battle_music_path"):
            self.audio_section_label.setText("Battle Music")
            effective_volume = float(clip.get("effective_battle_music_volume", 1.0))
            authored_volume = float(clip.get("battle_music_volume", 1.0))
            self.volume_slider.setEnabled(True)
        else:
            self.audio_section_label.setText("Battle Music" if clip_track == "Battle" else "Clip Audio")
            effective_volume = 1.0
            self.volume_slider.setEnabled(False)
        volume_pct = int(round(max(0.0, min(1.0, effective_volume)) * 100.0))
        clip_id = str(clip.get("id", ""))
        if self.volume_slider.isEnabled() and clip_id:
            if volume_pct > 0:
                self._clip_volume_restore[clip_id] = volume_pct
                restore_pct = volume_pct
            else:
                authored_pct = int(round(max(0.0, min(1.0, authored_volume)) * 100.0))
                restore_pct = self._clip_volume_restore.get(
                    clip_id,
                    authored_pct if authored_pct > 0 else VolumeDial.DEFAULT_RESTORE,
                )
        else:
            restore_pct = 100
        self.volume_slider.set_value_with_restore(volume_pct, restore_pct)
        self.volume_label.setText(f"{self.volume_slider.value()}%")
        self.battle_music_loop_checkbox.setChecked(bool(clip.get("effective_battle_music_loop", True)))
        self.battle_music_loop_checkbox.setEnabled(clip_track == "Battle")

        if bool(clip.get("effective_visible", True)):
            self.hide_clip_button.setText("Hide Clip")
        else:
            self.hide_clip_button.setText("Show Clip")
        self._is_refreshing_ui = False
        self._refresh_override_summary()

    def _set_selected_clip_id(self, clip_id: Union[str, None]):
        if clip_id == self._selected_clip_id:
            return
        self._selected_clip_id = clip_id
        with QSignalBlocker(self.clip_selector):
            self.clip_selector.setCurrentIndex(self.clip_selector.findData(clip_id))
        self._refresh_selected_clip_controls()
        self._refresh_mini_timeline()

    def _handle_clip_selection_changed(self):
        self._set_selected_clip_id(self.clip_selector.currentData())

    def _handle_mini_timeline_clip_dragged(self, clip_id: str, new_start_time: float):
        override = self._get_clip_override(clip_id)
        override["start_time"] = max(0.0, new_start_time)
        self._cleanup_override_for_clip(clip_id)
        self._emit_runtime_state_changed()

    def _handle_timeline_hover_time_changed(self, time_seconds: float):
        if time_seconds < 0.0:
            self.timeline_hover_label.setText("Cursor: --")
            return
        self.timeline_hover_label.setText(
            f"Cursor: {TimelineEditorWidget.format_time_to_mmss_hund(time_seconds)} ({time_seconds:.2f}s)"
        )

    def _handle_skip_range_drawn(self, start_time: float, end_time: float):
        self.skip_start_input.setText(self._format_skip_seconds(start_time))
        self.skip_end_input.setText(self._format_skip_seconds(end_time))

    def _handle_skip_mode_changed(self, index: int):
        self._set_mini_timeline_mode("draw_skip_range" if index == 1 else "move_clips")
        self._refresh_override_summary()

    def _set_mini_timeline_mode(self, mode: str):
        self.mini_timeline.set_interaction_mode(mode)

    @staticmethod
    def _format_skip_seconds(value: float) -> str:
        return f"{max(0.0, float(value)):.2f}"

    @staticmethod
    def _parse_skip_seconds(value_text: str) -> Union[float, None]:
        raw_text = value_text.strip()
        if not raw_text:
            return None
        try:
            seconds = float(raw_text)
        except ValueError:
            seconds = TimelineEditorWidget.parse_time_to_seconds(raw_text)
        if seconds is None or not math.isfinite(seconds) or seconds < 0.0 or seconds > MAX_SESSION_TIMELINE_SECONDS:
            return None
        return float(seconds)

    def _toggle_selected_clip_hidden(self):
        clip = self._get_selected_clip()
        if not clip or not self._selected_clip_id:
            return
        override = self._get_clip_override(self._selected_clip_id)
        currently_visible = bool(clip.get("effective_visible", True))
        override["hidden"] = currently_visible
        self._cleanup_override_for_clip(self._selected_clip_id)
        self._emit_runtime_state_changed()

    def _nudge_selected_clip(self, delta_seconds: float):
        clip = self._get_selected_clip()
        if not clip or not self._selected_clip_id:
            return
        current_start = float(clip.get("effective_start_time", clip.get("start_time", 0.0)))
        override = self._get_clip_override(self._selected_clip_id)
        override["start_time"] = max(0.0, current_start + delta_seconds)
        self._cleanup_override_for_clip(self._selected_clip_id)
        self._emit_runtime_state_changed()

    def _neighbor_clip(self, direction: int) -> Union[dict[str, Any], None]:
        clip = self._get_selected_clip()
        if not clip:
            return None
        clip_track = str(clip.get("track", ""))
        ordered_track_clips = sorted(
            [entry for entry in self._clip_snapshots if str(entry.get("track", "")) == clip_track],
            key=lambda entry: float(entry.get("effective_start_time", 0.0)),
        )
        for index, entry in enumerate(ordered_track_clips):
            if str(entry.get("id")) != self._selected_clip_id:
                continue
            target_index = index + direction
            if 0 <= target_index < len(ordered_track_clips):
                return ordered_track_clips[target_index]
            return None
        return None

    def _place_selected_before_previous(self):
        clip = self._get_selected_clip()
        previous_clip = self._neighbor_clip(-1)
        if not clip or not previous_clip or not self._selected_clip_id:
            return
        selected_duration = max(0.1, float(clip.get("effective_duration", clip.get("duration", 0.1))))
        new_start = max(0.0, float(previous_clip.get("effective_start_time", 0.0)) - selected_duration)
        override = self._get_clip_override(self._selected_clip_id)
        override["start_time"] = new_start
        self._cleanup_override_for_clip(self._selected_clip_id)
        self._emit_runtime_state_changed()

    def _place_selected_after_next(self):
        next_clip = self._neighbor_clip(1)
        if not next_clip or not self._selected_clip_id:
            return
        new_start = float(next_clip.get("effective_start_time", 0.0)) + max(
            0.1, float(next_clip.get("effective_duration", next_clip.get("duration", 0.1)))
        )
        override = self._get_clip_override(self._selected_clip_id)
        override["start_time"] = max(0.0, new_start)
        self._cleanup_override_for_clip(self._selected_clip_id)
        self._emit_runtime_state_changed()

    def _apply_start_time_input_change(self):
        if self._is_refreshing_ui or not self._selected_clip_id:
            return
        clip = self._get_selected_clip()
        if not clip:
            return
        raw_text = self.start_time_input.text().strip()
        if raw_text == getattr(self, "_displayed_start_text", None):
            return
        new_start = TimelineEditorWidget.parse_time_to_seconds(raw_text)
        if new_start is None or not math.isfinite(new_start) or new_start > MAX_SESSION_TIMELINE_SECONDS:
            self._refresh_selected_clip_controls()
            return
        override = self._get_clip_override(self._selected_clip_id)
        override["start_time"] = max(0.0, new_start)
        self._cleanup_override_for_clip(self._selected_clip_id)
        self._emit_runtime_state_changed()

    def _apply_duration_input_change(self):
        if self._is_refreshing_ui or not self._selected_clip_id:
            return
        clip = self._get_selected_clip()
        if not clip or str(clip.get("track", "")) == "Battle":
            return
        raw_text = self.duration_input.text().strip()
        if raw_text == getattr(self, "_displayed_duration_text", None):
            return
        new_duration = TimelineEditorWidget.parse_time_to_seconds(raw_text)
        if new_duration is None or not math.isfinite(new_duration) or new_duration > MAX_SESSION_TIMELINE_SECONDS:
            self._refresh_selected_clip_controls()
            return
        override = self._get_clip_override(self._selected_clip_id)
        override["duration"] = max(0.01, new_duration)
        self._cleanup_override_for_clip(self._selected_clip_id)
        self._emit_runtime_state_changed()

    def _apply_time_input_changes(self):
        self._apply_start_time_input_change()
        self._apply_duration_input_change()

    def _handle_volume_slider_changed(self, value: int):
        if self._is_refreshing_ui or not self._selected_clip_id:
            return
        clip = self._get_selected_clip()
        if not clip:
            return
        volume_value = max(0.0, min(1.0, value / 100.0))
        if value > 0:
            self._clip_volume_restore[self._selected_clip_id] = int(value)
        self.volume_label.setText(f"{value}%")
        override = self._get_clip_override(self._selected_clip_id)
        clip_track = str(clip.get("track", ""))
        if clip_track == "Audio":
            override["volume"] = volume_value
        elif clip_track == "Battle":
            override["battle_music_volume"] = volume_value
        else:
            return
        self._cleanup_override_for_clip(self._selected_clip_id)
        self._emit_runtime_state_changed()

    def _handle_battle_music_loop_changed(self):
        if self._is_refreshing_ui or not self._selected_clip_id:
            return
        clip = self._get_selected_clip()
        if not clip or str(clip.get("track", "")) != "Battle":
            return
        override = self._get_clip_override(self._selected_clip_id)
        override["battle_music_loop"] = self.battle_music_loop_checkbox.isChecked()
        self._cleanup_override_for_clip(self._selected_clip_id)
        self._emit_runtime_state_changed()

    def _add_skip_range(self, start_time: float, end_time: float):
        if (
            not math.isfinite(start_time)
            or not math.isfinite(end_time)
            or start_time < 0.0
            or end_time > MAX_SESSION_TIMELINE_SECONDS
            or end_time <= start_time
        ):
            QMessageBox.warning(
                self,
                "Invalid Range",
                "Skip range end time must be after start time and within the supported timeline range.",
            )
            return
        skip_ranges = self._runtime_state.setdefault("skip_ranges", [])
        if not isinstance(skip_ranges, list):
            skip_ranges = []
            self._runtime_state["skip_ranges"] = skip_ranges
        skip_ranges.append(
            {"id": f"range_{time.time_ns()}", "start": max(0.0, start_time), "end": max(0.0, end_time), "enabled": True}
        )
        self._emit_runtime_state_changed()
        self.skipRangeCreated.emit()

    def _add_skip_range_from_inputs(self):
        start_time = self._parse_skip_seconds(self.skip_start_input.text())
        end_time = self._parse_skip_seconds(self.skip_end_input.text())
        if start_time is None or end_time is None:
            QMessageBox.warning(self, "Invalid Time", "Enter start/end seconds or M:SS.hh values.")
            return
        self.skip_start_input.setText(self._format_skip_seconds(start_time))
        self.skip_end_input.setText(self._format_skip_seconds(end_time))
        self._add_skip_range(start_time, end_time)

    def _add_skip_range_from_playhead(self):
        start_time = self._playhead_time
        self.skip_start_input.setText(self._format_skip_seconds(start_time))
        self.skip_end_input.setText(self._format_skip_seconds(start_time + 5.0))
        self._add_skip_range(start_time, start_time + 5.0)

    def _remove_selected_skip_range(self):
        current_item = self.skip_range_list.currentItem()
        if not current_item:
            return
        range_id = str(current_item.data(Qt.ItemDataRole.UserRole) or "")
        skip_ranges = self._runtime_state.get("skip_ranges", [])
        if not isinstance(skip_ranges, list):
            return
        self._runtime_state["skip_ranges"] = [
            skip_range
            for skip_range in skip_ranges
            if not (isinstance(skip_range, dict) and str(skip_range.get("id", "")) == range_id)
        ]
        self._emit_runtime_state_changed()

    def _reset_session_overrides(self):
        self._runtime_state["clip_overrides"] = {}
        self._runtime_state["skip_ranges"] = []
        self._emit_runtime_state_changed()

    def _refresh_battle_token_controls(self) -> None:
        self._is_refreshing_battle_tokens_ui = True
        blocker = QSignalBlocker(self.battle_token_list)
        self.battle_token_list.clear()
        visible_tokens = self._battle_tokens if self._in_battle_mode else []
        should_enable_list = bool(visible_tokens)
        for token in visible_tokens:
            token_id = str(token.get("id", ""))
            if not token_id:
                continue
            token_name = str(token.get("name", "Token"))
            hp = token.get("hp")
            max_hp = token.get("max_hp")
            initiative = token.get("initiative")
            initiative_text = str(initiative) if initiative is not None else "N/A"
            status_text = str(token.get("status", "alive")).capitalize()
            tier_name = str(token.get("tier_name") or "Stage")
            participation = str(token.get("combat_participation", "active")).strip().lower()
            participation_text = "Reserve" if participation == "reserve" else "Active"
            visibility = str(token.get("player_visibility", "visible")).strip().lower()
            visibility_text = "Hidden" if visibility == "hidden" else "Visible"
            location_text = str(token.get("grid_location") or "").strip()
            location_segment = f" | {location_text}" if location_text else ""
            item = QListWidgetItem(
                f"{token_name}{location_segment} | {visibility_text} | {tier_name} | {participation_text} | HP {hp}/{max_hp} | Init {initiative_text} | {status_text}"
            )
            portrait_path = str(token.get("portrait_path") or "")
            if portrait_path:
                item.setIcon(QIcon(portrait_path))
            item.setData(Qt.ItemDataRole.UserRole, token_id)
            item.setData(Qt.ItemDataRole.UserRole + 1, token)
            item.setToolTip(f"{token_name} · {tier_name} · {location_text}")
            self.battle_token_list.addItem(item)
            if token_id in self._selected_battle_token_ids or token_id == self._selected_battle_token_id:
                item.setSelected(True)

        if self._selected_battle_token_id is None and self.battle_token_list.count() > 0:
            first_item = self.battle_token_list.item(0)
            if first_item is not None:
                first_id = first_item.data(Qt.ItemDataRole.UserRole)
                self._selected_battle_token_id = str(first_id) if isinstance(first_id, str) and first_id else None
                self._selected_battle_token_ids = {self._selected_battle_token_id} if self._selected_battle_token_id else set()

        self.battle_token_list.reflect_selection(self._selected_battle_token_id, self._selected_battle_token_ids)
        del blocker
        self._resize_battle_token_list_to_visible_rows()
        self.battle_token_list.setEnabled(should_enable_list)
        self.manage_initiative_button.setEnabled(self._in_battle_mode)
        self._refresh_battle_token_action_controls()
        self._refresh_selected_token_location()
        self._is_refreshing_battle_tokens_ui = False
        self.battleTokensReflected.emit()

    def _resize_battle_token_list_to_visible_rows(self) -> None:
        token_count = self.battle_token_list.count()
        visible_rows = min(max(token_count, 3), 4)
        row_height = self.battle_token_list.sizeHintForRow(0)
        if row_height <= 0:
            row_height = 32
        frame_width = self.battle_token_list.frameWidth() * 2
        height = (row_height * visible_rows) + frame_width
        self.battle_token_list.setMinimumHeight(height)
        self.battle_token_list.setMaximumHeight(max(height, 132))
        self.battle_token_list.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded if token_count > 4 else Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.battle_token_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.battle_token_list.updateGeometry()

    def _refresh_battle_token_action_controls(self) -> None:
        has_selected_token = bool(self._selected_battle_token_ids or self._selected_battle_token_id)
        self.toggle_participation_button.setEnabled(self._in_battle_mode and has_selected_token)
        self.toggle_visibility_button.setEnabled(self._in_battle_mode and has_selected_token)
        self.move_stage_button.setEnabled(self._in_battle_mode and has_selected_token)
        selected_count = len(self._selected_battle_token_ids)
        self.move_stage_button.setText(
            f"Move {selected_count} to Stage..." if selected_count > 1 else "Move to Stage..."
        )
        selected_ids = self._ordered_selected_battle_token_ids()
        selected_tokens = [
            token
            for token in self._battle_tokens
            if str(token.get("id", "")) in selected_ids
        ]
        all_selected_reserve = bool(selected_tokens) and all(
            str(token.get("combat_participation", "active")).strip().lower() == "reserve"
            for token in selected_tokens
        )
        self.toggle_participation_button.setText("Set Active" if all_selected_reserve else "Set Reserve")
        hidden_count = sum(
            1
            for token in selected_tokens
            if str(token.get("player_visibility", "visible")).strip().lower() == "hidden"
        )
        if not selected_tokens:
            self.toggle_visibility_button.setText("Set Hidden")
            self.toggle_visibility_button.set_variant("secondary")
        elif hidden_count == len(selected_tokens):
            self.toggle_visibility_button.setText("Set Visible")
            self.toggle_visibility_button.set_variant("destructive")
        elif hidden_count == 0:
            self.toggle_visibility_button.setText("Set Hidden")
            self.toggle_visibility_button.set_variant("secondary")
        else:
            self.toggle_visibility_button.setText("Set Hidden (Mixed)")
            self.toggle_visibility_button.set_variant("accent")
        self.edit_token_profile_button.setEnabled(True)
        self._refresh_selected_token_location()

    def _selected_battle_token_records(self) -> list[dict[str, Any]]:
        selected_ids = self._ordered_selected_battle_token_ids()
        return [
            token
            for token in self._battle_tokens
            if str(token.get("id", "")) in selected_ids
        ]

    def _refresh_selected_token_location(self) -> None:
        selected_tokens = self._selected_battle_token_records()
        if len(selected_tokens) == 1:
            token = selected_tokens[0]
            token_name = str(token.get("name", "Token"))
            visibility = str(token.get("player_visibility", "visible")).strip().lower()
            visibility_text = "Hidden" if visibility == "hidden" else "Visible"
            # Leave room for visibility even when a token has a long custom name.
            metrics = self.selected_token_location_label.fontMetrics()
            name = metrics.elidedText(token_name, Qt.TextElideMode.ElideRight, 24 * metrics.averageCharWidth())
            self.selected_token_location_label.setText(f"{name} · {visibility_text}")
        elif len(selected_tokens) > 1:
            self.selected_token_location_label.setText(f"{len(selected_tokens)} tokens selected")
        else:
            self.selected_token_location_label.setText("No token selected")

    def _handle_battle_token_selection_committed(self, selected_id: str, selected_ids: list) -> None:
        if self._is_refreshing_battle_tokens_ui:
            return
        valid = {token["id"] for token in self._battle_tokens}
        ordered_ids = [token_id for token_id in selected_ids if token_id in valid]
        primary = selected_id if selected_id in ordered_ids else (ordered_ids[-1] if ordered_ids else None)
        self._selected_battle_token_id = primary
        self._selected_battle_token_ids = set(ordered_ids)
        self.battle_token_list.reflect_selection(primary, self._selected_battle_token_ids)
        if primary:
            self.battleTokenSelectionChanged.emit(primary)
        self._refresh_battle_token_action_controls()
        self.battleTokensReflected.emit()

    def _handle_toggle_participation_clicked(self) -> None:
        selected_ids = self._ordered_selected_battle_token_ids()
        if not selected_ids:
            return
        selected_tokens = [
            token
            for token in self._battle_tokens
            if str(token.get("id", "")) in selected_ids
        ]
        all_selected_reserve = bool(selected_tokens) and all(
            str(token.get("combat_participation", "active")).strip().lower() == "reserve"
            for token in selected_tokens
        )
        self.battleTokenParticipationChanged.emit(
            selected_ids,
            "active" if all_selected_reserve else "reserve",
        )

    def _handle_toggle_visibility_clicked(self) -> None:
        selected_ids = self._ordered_selected_battle_token_ids()
        if not selected_ids:
            return
        selected_tokens = [
            token
            for token in self._battle_tokens
            if str(token.get("id", "")) in selected_ids
        ]
        all_selected_hidden = bool(selected_tokens) and all(
            str(token.get("player_visibility", "visible")).strip().lower() == "hidden"
            for token in selected_tokens
        )
        self.battleTokenVisibilityChanged.emit(
            selected_ids,
            "visible" if all_selected_hidden else "hidden",
        )

    def _handle_move_stage_clicked(self) -> None:
        selected_ids = self._ordered_selected_battle_token_ids()
        if selected_ids:
            self.battleTokenMoveStageRequested.emit(selected_ids)

    def _ordered_selected_battle_token_ids(self) -> list[str]:
        selected_ids = [
            str(token.get("id"))
            for token in self._battle_tokens
            if str(token.get("id", "")) in self._selected_battle_token_ids
        ]
        if not selected_ids and self._selected_battle_token_id:
            selected_ids = [self._selected_battle_token_id]
        return selected_ids

    def _handle_movement_count_mode_changed(self) -> None:
        if self._is_refreshing_movement_mode_ui:
            return
        mode = self.movement_count_mode_combo.currentData()
        if not isinstance(mode, str):
            mode = "5e_simple"
        self.movementCountModeChanged.emit(mode)

    def _handle_edit_token_profile_clicked(self) -> None:
        self.openTokenProfileManagerRequested.emit()


class _LedgerGrip(QSplitterHandle):
    def paintEvent(self, event):
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            x, y = self.width() / 2, self.height() / 2
            painter.setPen(QColor("#78532f"))
            painter.drawLine(QPointF(0, y), QPointF(self.width(), y))
            gold = QLinearGradient(0, 0, 0, self.height())
            gold.setColorAt(0, QColor("#ffe4a7"))
            gold.setColorAt(.55, QColor("#efbf69" if self.underMouse() else "#d4a05a"))
            gold.setColorAt(1, QColor("#754222"))
            painter.setBrush(gold)
            painter.drawRoundedRect(QRectF(x - 28, 1, 56, self.height() - 2), 5, 5)
            painter.setBrush(QColor("#502f1f"))
            for dx in (-8, 0, 8):
                painter.drawEllipse(QPointF(x + dx, y), 1.5, 1.5)


class _LedgerSplitter(QSplitter):
    def createHandle(self):
        return _LedgerGrip(self.orientation(), self)


class _LiveTokenDelegate(QStyledItemDelegate):
    def sizeHint(self, option, index):
        return QSize(250, 46)

    def paint(self, painter, option, index):
        token = index.data(Qt.ItemDataRole.UserRole + 1)
        rect = option.rect.adjusted(5, 0, -5, 0)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        painter.save()
        active = token["id"] == self.parent().property("turnId")
        if active:
            painter.fillRect(option.rect, QColor("#164335"))
        if selected:
            painter.fillRect(option.rect, QColor(214, 149, 45, 45))
            painter.setPen(QPen(QColor("#cf892f"), 2))
            painter.drawRect(option.rect.adjusted(1, 1, -2, -2))
        painter.setPen(QColor(BRASS_MID))
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())
        icon = index.data(Qt.ItemDataRole.DecorationRole)
        if icon:
            icon.paint(painter, rect.left(), rect.top() + 6, 34, 34)
        name_left = rect.left() + 40
        stats_left = rect.right() - 112
        hp, max_hp, initiative = token["hp"], token["max_hp"], token["initiative"]
        painter.setFont(ui_font(12))
        painter.setPen(QColor(INK_ON_DARK if active else "#392418"))
        alignment = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight
        painter.drawText(QRectF(stats_left, rect.top(), 68, 32), alignment,
                         f"{hp}/{max_hp}" if hp is not None and max_hp is not None else "—")
        painter.drawText(QRectF(stats_left + 77, rect.top(), 35, rect.height()), alignment,
                         str(initiative) if initiative is not None else "—")
        if hp is not None and max_hp and max_hp > 0:
            ratio = max(0, min(1, hp / max_hp))
            bar = QRectF(stats_left + 8, rect.top() + 32, 60, 5)
            painter.fillRect(bar, QColor("#40291d"))
            bar.setWidth(60 * ratio)
            painter.fillRect(bar, QColor("#469956" if ratio > .5 else "#d08b24" if ratio > .25 else "#b73526"))
        width = max(0, stats_left - name_left)
        painter.drawText(QRectF(name_left, rect.top() + 3, width, 21),
                         Qt.AlignmentFlag.AlignVCenter, painter.fontMetrics().elidedText(
                             token["name"], Qt.TextElideMode.ElideRight, width))
        painter.setFont(ui_font(10))
        painter.setPen(QColor("#eed0a0" if active else "#684028"))
        detail = " · ".join(token[key].title() for key in ("status", "combat_participation", "player_visibility"))
        painter.drawText(QRectF(name_left, rect.top() + 23, width, 19),
                         Qt.AlignmentFlag.AlignVCenter, painter.fontMetrics().elidedText(
                             detail, Qt.TextElideMode.ElideRight, width))
        painter.restore()


class _PlayerMiniature(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.frame = QPixmap()
        self.status = "Presentation inactive"
        self.setMinimumHeight(64)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName("Player View preview")

    def show_frame(self, frame: QPixmap | None, status: str = "") -> None:
        self.frame = QPixmap(frame) if frame is not None else QPixmap()
        self.status = status
        self.setAccessibleDescription(status)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.black)
        if self.frame.isNull():
            painter.setPen(QColor("#dddddd"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.status)
            return
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        size = self.frame.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        destination = QRectF((self.width() - size.width()) / 2, (self.height() - size.height()) / 2,
                             size.width(), size.height())
        painter.drawPixmap(destination, self.frame, QRectF(self.frame.rect()))


class LiveBattleWorkspace(QWidget):
    """DM surfaces over the existing map and session controllers."""

    def __init__(self, battle, grid_coords_action, linkage_actions, open_panel, parent=None):
        super().__init__(parent)
        self.battle = battle
        self._panel = None
        self._displayed_tokens = []
        battle.set_docked(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(5, 5, 5, 5)
        layout.setSpacing(5)
        hud, row = self._leather_strip()
        title = CampaignTitle(show_dice=False)
        title.setText("Live Battle")
        title.setMinimumWidth(215)
        title.setMaximumWidth(310)
        row.addWidget(title, 2)
        self.stage_combo = QComboBox()
        self.stage_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.stage_combo.setMinimumContentsLength(14)
        self.stage_combo.setMaximumWidth(370)
        self.stage_combo.setAccessibleName("Encounter Stage")
        self.stage_combo.currentIndexChanged.connect(self._change_stage)
        row.addWidget(self.stage_combo, 1)
        self.combat_status = ScopeBadge("Combat Idle", kind="encounter")
        row.addStretch(1)
        row.addWidget(self.combat_status)
        self.start_combat_button = self._button("Start Combat", battle._request_start_combat, "primary")
        self.next_turn_button = self._button("Next Turn (N)", battle.advance_turn, "accent")
        self.end_combat_button = self._button("End Combat", battle._request_end_combat)
        for button in (self.start_combat_button, self.next_turn_button, self.end_combat_button):
            row.addWidget(button)

        self.end_encounter_button = self._button("End Encounter (Esc)", battle.request_escape, "destructive")
        row.addWidget(self.end_encounter_button)
        layout.addWidget(hud)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        map_panel = QWidget()
        map_panel.setMinimumWidth(535)
        map_layout = QVBoxLayout(map_panel)
        map_layout.setContentsMargins(0, 0, 0, 0)
        map_layout.setSpacing(4)
        toolbar = self._build_map_toolbar(grid_coords_action)
        tray = ForestBaizeTray(lined=True)
        tray.setContentsMargins(7, 5, 7, 7)
        stage = QVBoxLayout(tray)
        stage.setContentsMargins(0, 0, 0, 0)
        stage.addWidget(toolbar)
        bezel = WalnutFrame(oiled=True)
        bezel.setContentsMargins(8, 8, 8, 8)
        inner = QVBoxLayout(bezel)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.addWidget(battle)
        stage.addWidget(bezel, 1)
        map_layout.addWidget(tray, 1)
        map_layout.addLayout(self._build_lower_controls(linkage_actions))
        map_panel.setMinimumWidth(map_layout.minimumSize().width())
        self.splitter.addWidget(map_panel)
        self.splitter.addWidget(self._build_sidebar())
        self.splitter.setSizes([780, 390])
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 1)
        layout.addWidget(self.splitter, 1)
        layout.addWidget(self._build_session_strip(open_panel))

        for key in (Qt.Key.Key_N, Qt.Key.Key_BracketLeft, Qt.Key.Key_BracketRight, Qt.Key.Key_Escape):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(lambda key=key: self._battle_key(key))

        battle.stageChanged.connect(self.refresh_stages)
        battle.gridDisplayChanged.connect(self._reflect_grid)
        battle.gridCoordinatesChanged.connect(grid_coords_action.setChecked)
        battle.logMessageGenerated.connect(self.refresh_combat)
        battle.tokenDataModified.connect(self.refresh_combat)
        battle.fullManualModeChanged.connect(self.refresh_manual)
        battle.manualControlsChanged.connect(self.refresh_manual)
        battle.paintToolsChanged.connect(self.refresh_paint_tools)
        self.refresh_stages()
        self.refresh_combat()
        self.refresh_manual()
        self.refresh_paint_tools()

    @staticmethod
    def _button(text, slot, variant="secondary"):
        button = EnamelButton(text, variant=variant, compact=True)
        button.setFont(ui_font(11))
        if slot is not None:
            button.clicked.connect(slot)
        return button

    @staticmethod
    def _leather_strip():
        frame = LeatherFrame(show_corners=False, green=True)
        frame.setContentsMargins(8, 5, 8, 5)
        row = QHBoxLayout(frame)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        return frame, row

    @staticmethod
    def _link_action(checkbox, action):
        checkbox.setChecked(action.isChecked())
        checkbox.toggled.connect(action.setChecked)

        def reflect(checked):
            with QSignalBlocker(checkbox):
                checkbox.setChecked(checked)

        action.toggled.connect(reflect)

    def _build_map_toolbar(self, coords_action):
        toolbar = QWidget()
        row = QHBoxLayout(toolbar)
        row.setContentsMargins(2, 0, 2, 0)
        self.grid_checkbox = BrassCheckBox("Grid", surface="dark")
        self.grid_checkbox.setToolTip("Show grid lines on the DM map")
        self.grid_checkbox.toggled.connect(self.battle.set_dm_grid_visible)
        row.addWidget(self.grid_checkbox)
        self.coords_checkbox = BrassCheckBox("Coords", surface="dark")
        self._link_action(self.coords_checkbox, coords_action)
        row.addWidget(self.coords_checkbox)
        row.addWidget(self._button("Fit View", self.battle.fit_view_to_map))
        self.fog_checkbox = BrassCheckBox("Add Fog", surface="dark")
        self.terrain_checkbox = BrassCheckBox("Difficult Terrain", surface="dark")
        self.fog_mode_combo = QComboBox()
        self.fog_mode_combo.setAccessibleName("Fog Mode")
        self.fog_mode_combo.addItem("Fog: Hide Token", FOG_MODE_HIDE_TOKEN)
        self.fog_mode_combo.addItem("Fog: Hide All", FOG_MODE_ALL)
        self.fog_color_button = QPushButton()
        self.fog_color_button.setAccessibleName("Fog Color")
        self.fog_color_button.setFixedSize(26, 23)
        self.fog_color_button.clicked.connect(self._choose_fog_color)
        self.fog_checkbox.toggled.connect(self._set_fog_tool)
        self.fog_mode_combo.currentIndexChanged.connect(self._set_fog_tool)
        self.terrain_checkbox.toggled.connect(self.battle.set_difficult_terrain_tool_enabled)
        for widget in (self.fog_checkbox, self.terrain_checkbox, self.fog_mode_combo, self.fog_color_button):
            row.addWidget(widget)
        row.addStretch(1)
        for checkbox in (self.grid_checkbox, self.coords_checkbox, self.fog_checkbox, self.terrain_checkbox):
            checkbox.setFont(ui_font(11))
        row.addWidget(ScopeBadge("DM ONLY", kind="encounter"))
        self._reflect_grid()
        return toolbar

    def _build_sidebar(self):
        sidebar = QScrollArea()
        sidebar.setFrameShape(QScrollArea.Shape.NoFrame)
        sidebar.setWidgetResizable(True)
        sidebar.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sidebar.setMinimumWidth(349)
        sheet = LedgerSheet()
        sidebar.setWidget(sheet)
        sheet.setAutoFillBackground(False)
        layout = QVBoxLayout(sheet)
        layout.setContentsMargins(15, 13, 15, 15)
        split = self.ledger = _LedgerSplitter(Qt.Orientation.Vertical)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(14)
        layout.addWidget(split)
        self._expanded = None
        self._expand_buttons = []
        self.manage_initiative_button = self._button("Manage", None)
        self.manage_initiative_button.setToolTip("Manage Initiative")
        self.latest = self._button("Latest", self._scroll_to_latest)
        self.latest.hide()
        for index, (title, action) in enumerate((("Initiative Order", self.manage_initiative_button),
                                                  ("Battle Log", self.latest))):
            pane = QWidget()
            split.addWidget(pane)
            column = QVBoxLayout(pane)
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(3)
            row = QHBoxLayout()
            row.addWidget(action)
            label = QLabel(title)
            label.setObjectName("ledgerHeading")
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            row.addWidget(label, 1)
            expand = self._button("Expand", lambda _, i=index: self._expand(i))
            expand.setAccessibleName("Expand " + title)
            self._expand_buttons.append(expand)
            for button in (action, expand):
                button.setFont(ui_font(9))
                button.setFixedSize(65, 25)
            row.addWidget(expand)
            column.addLayout(row)
            if index == 0:
                order = column
            else:
                log = self.battle._log_text_edit
                column.addWidget(log, 1)
                log.setPlaceholderText("Combat events will appear here.")
                log.setStyleSheet("#battleLogText {background: transparent; color: #392418; border: none; font: 12pt Spectral;}")
                log.viewport().setAutoFillBackground(False)
                log.show()
                scroll = log.verticalScrollBar()
                scroll.valueChanged.connect(self._update_latest)
                scroll.rangeChanged.connect(self._update_latest)
        split.setSizes([360, 280])
        split.splitterMoved.connect(self._clear_expansion)
        header_row = QHBoxLayout()
        header_row.setContentsMargins(5, 0, 6, 0)
        header_row.addWidget(QLabel("Combatant"), 1)
        for caption, width in (("HP", 68), ("Init", 40)):
            heading = QLabel(caption)
            heading.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            heading.setFixedWidth(width)
            header_row.addWidget(heading)
        order.addLayout(header_row)
        self.token_list = BattleTokenListWidget()
        self.token_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.token_list.setItemDelegate(_LiveTokenDelegate(self.token_list))
        self.token_list.setUniformItemSizes(True)
        self.token_list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.token_list.setObjectName("liveEncounterTokens")
        self.token_list.setStyleSheet("#liveEncounterTokens {border: none; background: transparent;}")
        self.token_list.viewport().setAutoFillBackground(False)
        self.token_list.setMinimumHeight(86)
        self.token_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        order.addWidget(self.token_list, 1)
        self.token_actions = WalnutFrame(self.battle, oiled=True)
        self.token_actions.hide()
        self.token_actions.setContentsMargins(6, 6, 6, 6)
        self.battle.tokenClicked.connect(self._show_actions)
        self.battle.installEventFilter(self)
        self.visibility_button = self._button("Set Hidden", None)
        self.participation_button = self._button("Set Reserve", None)
        self.move_stage_button = self._button("Move Stage…", None)
        self.edit_profile_button = self._button("Edit Profile…", self._edit_token_profile)
        actions = QGridLayout(self.token_actions)
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(3)
        for index, button in enumerate((self.visibility_button, self.participation_button,
                                        self.move_stage_button, self.edit_profile_button)):
            button.setFixedHeight(28)
            actions.addWidget(button, index // 2, index % 2)
        return sidebar

    def _update_latest(self):
        scroll = self.battle._log_text_edit.verticalScrollBar()
        self.latest.setVisible(scroll.maximum() - scroll.value() > 2)

    def _scroll_to_latest(self):
        scroll = self.battle._log_text_edit.verticalScrollBar()
        scroll.setValue(scroll.maximum())

    def _clear_expansion(self):
        self._expanded = None
        for button in self._expand_buttons:
            button.setText("Expand")
            button.setAccessibleName(button.accessibleName().replace("Restore", "Expand"))

    def _expand(self, index):
        if self._expanded == index:
            self.ledger.setSizes(self._manual_sizes)
            self._clear_expansion()
            return
        if self._expanded is None:
            self._manual_sizes = self.ledger.sizes()
        self._clear_expansion()
        self._expanded = index
        button = self._expand_buttons[index]
        button.setText("Restore")
        button.setAccessibleName(button.accessibleName().replace("Expand", "Restore"))
        self.ledger.setSizes([720, 280] if index == 0 else [300, 700])

    def _battle_key(self, key):
        if (key == Qt.Key.Key_Escape and self.token_actions.isVisible()
                and not self.battle._is_in_any_selection_mode()
                and not self.battle._generated_token_placement_request):
            self.token_actions.hide()
            self.battle.setFocus()
            return
        self.token_actions.hide()
        self.battle.handle_battle_key(key)

    def eventFilter(self, obj, event):
        if obj is self.battle and self.token_actions.isVisible():
            if event.type() == QEvent.Type.MouseMove and event.buttons():
                self.token_actions.hide()
            elif event.type() == QEvent.Type.Paint:
                self._position_actions()
            elif event.type() in (QEvent.Type.Wheel, QEvent.Type.MouseButtonPress):
                self.token_actions.hide()
        return super().eventFilter(obj, event)

    def _position_actions(self):
        box = self.token_actions
        width, height = self.battle.width(), self.battle.height()
        x, y = width - box.width() - 6, 6
        for token in self.battle.tokens_on_map:
            if token["id"] == self._panel._selected_battle_token_id:
                rect = token["rect_on_map"]
                left = self.battle._map_to_widget_pos(rect.topLeft())
                right = self.battle._map_to_widget_pos(rect.bottomRight())
                x = right.x() + 7 if right.x() + 7 <= x else left.x() - box.width() - 7
                y = (left.y() + right.y() - box.height()) / 2
                break
        box.move(max(0, min(round(x), width - box.width())), max(0, min(round(y), height - box.height())))

    def _build_lower_controls(self, linkage_actions):
        row = QHBoxLayout()
        row.setSpacing(5)
        manual = WalnutFrame(oiled=True)
        manual.setContentsMargins(8, 6, 8, 6)
        controls = QGridLayout(manual)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setVerticalSpacing(0)
        self.full_manual_switch = ManualLever()
        self.full_manual_switch.setToolTip("Full Manual overrides all five rules immediately.")
        self.full_manual_switch.toggled.connect(self.battle.set_full_manual_mode)
        controls.addWidget(self.full_manual_switch, 1, 0)
        options = QGridLayout()
        options.setHorizontalSpacing(6)
        options.setVerticalSpacing(1)
        self.manual_checkboxes = {}
        for index, (control_id, label, hint) in enumerate(MANUAL_CONTROL_FEATURES):
            checkbox = BrassCheckBox(label, surface="dark")
            checkbox.setToolTip(hint)
            checkbox.setFont(ui_font(10))
            checkbox.setFixedHeight(23)
            checkbox.toggled.connect(lambda checked, key=control_id: self.battle.set_manual_control_enabled(key, checked))
            options.addWidget(checkbox, index % 3, index // 3)
            self.manual_checkboxes[control_id] = checkbox
        controls.addLayout(options, 1, 1)
        row.addWidget(manual, 3)
        player = ForestBaizeTray(lined=True)
        player.setContentsMargins(8, 6, 8, 6)
        links = QGridLayout(player)
        links.setContentsMargins(0, 0, 0, 0)
        links.setVerticalSpacing(0)
        self.miniature = _PlayerMiniature()
        links.addWidget(self.miniature, 0, 0, 5, 1)
        links.setColumnStretch(0, 1)
        for grid, col, title in ((controls, 0, "Full Manual"), (controls, 1, "Manual Controls"), (links, 1, "Player View")):
            label = QLabel(title)
            label.setFont(display_font(13))
            if col == 0:
                label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            grid.addWidget(label, 0, col)
        self.linkage_checkboxes = {}
        for index, (label, action) in enumerate(linkage_actions.items()):
            checkbox = BrassCheckBox(label, surface="dark")
            checkbox.setFont(ui_font(10))
            checkbox.setFixedHeight(20)
            self._link_action(checkbox, action)
            links.addWidget(checkbox, index + 1, 1)
            self.linkage_checkboxes[label] = checkbox
        row.addWidget(player, 2)
        return row

    def _build_session_strip(self, open_panel):
        strip = QWidget()
        strip.setObjectName("battlePlayback")
        strip.setStyleSheet("#battlePlayback {background: #191c1b; border: 1px solid #85623b;}")
        row = QHBoxLayout(strip)
        row.setContentsMargins(8, 5, 8, 5)
        self.mini_timeline = MiniTimelinePreview(compact=True)
        row.addWidget(self.mini_timeline, 1)
        controls = QGridLayout()
        controls.setSpacing(4)
        self.play_button = self._button("Play", None, "primary")
        self.play_button.setToolTip("Timeline playback resumes after the encounter")
        self.hide_clip_button = self._button("Hide Clip", None)
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setObjectName("battleVolumeSlider")
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setAccessibleName("Clip Volume")
        self.volume_slider.setFixedWidth(92)
        self.volume_slider.setStyleSheet(
            f"QSlider#battleVolumeSlider {{ min-height: 24px; background: transparent; border: 2px solid transparent; border-radius: 4px; }}"
            f"QSlider#battleVolumeSlider:focus {{ border-color: {FOCUS_ON_DARK}; }}"
            f"QSlider#battleVolumeSlider::groove:horizontal {{ height: 5px; background: {GUNMETAL_WELL}; border: 1px solid {BRASS_DARK}; border-radius: 3px; }}"
            f"QSlider#battleVolumeSlider::sub-page:horizontal {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {BRASS_MID}, stop:1 {BRASS_BRIGHT}); border: 1px solid {BRASS_DARK}; border-radius: 3px; }}"
            f"QSlider#battleVolumeSlider::add-page:horizontal {{ background: {GUNMETAL_WELL}; border: 1px solid {BRASS_DARK}; border-radius: 3px; }}"
            f"QSlider#battleVolumeSlider::handle:horizontal {{ width: 13px; height: 13px; margin: -5px 0; border-radius: 7px; "
            f"background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {FOCUS_ON_DARK}, stop:0.55 {BRASS_BRIGHT}, stop:1 {BRASS_DARK}); "
            f"border: 1px solid {BRASS_BRIGHT}; }}"
            f"QSlider#battleVolumeSlider::handle:horizontal:hover {{ background: {FOCUS_ON_DARK}; border-color: {FOCUS_ON_DARK}; }}"
            f"QSlider#battleVolumeSlider::handle:horizontal:pressed {{ background: {BRASS_MID}; border-color: {BRASS_BRIGHT}; }}"
            f"QSlider#battleVolumeSlider::groove:horizontal:disabled, QSlider#battleVolumeSlider::add-page:horizontal:disabled {{ background: {GUNMETAL_WELL}; border-color: #4a3a26; }}"
            f"QSlider#battleVolumeSlider::sub-page:horizontal:disabled {{ background: {BRASS_DARK}; border-color: #4a3a26; }}"
            f"QSlider#battleVolumeSlider::handle:horizontal:disabled {{ background: #5a4834; border-color: {BRASS_DARK}; }}"
        )
        self.volume_label = QLabel("Volume 100%")
        self.volume_label.setFont(ui_font(11, tabular=True))
        self.volume_label.setStyleSheet(f"color: {INK_ON_DARK}; background: transparent;")
        volume = QHBoxLayout()
        volume.addWidget(self.volume_label)
        volume.addWidget(self.volume_slider)
        self.open_dm_panel_button = self._button("DM Panel…", open_panel)
        self.reset_button = self._button("Reset", None, "destructive")
        self.apply_button = self._button("Apply Clip Changes", None, "primary")
        controls.addWidget(self.play_button, 0, 0)
        controls.addWidget(self.hide_clip_button, 0, 1)
        controls.addLayout(volume, 0, 2, 1, 2)
        controls.addWidget(self.open_dm_panel_button, 1, 0)
        controls.addWidget(self.reset_button, 1, 1)
        controls.addWidget(self.apply_button, 1, 2, 1, 2)
        row.addLayout(controls)
        return strip

    def bind_panel(self, panel) -> None:
        self._panel = panel
        panel.battleTokensReflected.connect(self.refresh_tokens)
        panel.sessionControlsReflected.connect(self.refresh_session)
        panel.playheadTimeReflected.connect(self.mini_timeline.set_playhead_time)
        self.token_list.tokenSelectionCommitted.connect(panel._handle_battle_token_selection_committed)
        self.token_list.tokenSelectionCommitted.connect(self._show_actions)
        self.battle.tokenSelectionChanged.connect(panel.reflect_map_token_selection)
        self.mini_timeline.clipSelected.connect(panel.set_selected_clip_id)
        self.mini_timeline.clipDragged.connect(panel._handle_mini_timeline_clip_dragged)
        self.volume_slider.valueChanged.connect(panel.volume_slider.setValue)
        for surface, source in (
            (self.visibility_button, panel.toggle_visibility_button),
            (self.participation_button, panel.toggle_participation_button),
            (self.move_stage_button, panel.move_stage_button),
            (self.manage_initiative_button, panel.manage_initiative_button),
            (self.play_button, panel.play_pause_button),
            (self.hide_clip_button, panel.hide_clip_button),
            (self.reset_button, panel.reset_overrides_button),
            (self.apply_button, panel.apply_to_campaign_button),
        ):
            surface.clicked.connect(source.click)
        self.refresh_tokens()
        self.refresh_session()

    def refresh_stages(self):
        options = self.battle.get_map_tier_options()
        with QSignalBlocker(self.stage_combo):
            self.stage_combo.clear()
            for index, stage in enumerate(options, 1):
                name = stage["name"]
                label = name if name == f"Stage {index}" else f"Stage {index} • {name}"
                self.stage_combo.addItem(label, stage["id"])
            self.stage_combo.setCurrentIndex(self.stage_combo.findData(self.battle.get_current_tier_id()))
            self.stage_combo.setEnabled(len(options) > 1)
        self.refresh_combat()

    def _change_stage(self, index):
        tier_id = self.stage_combo.itemData(index)
        if tier_id and not self.battle.is_animating_move:
            self.battle.switch_to_tier(tier_id)
        else:
            self.refresh_stages()

    def refresh_combat(self):
        active, round_number, actor = self.battle.get_combat_status()
        text = f"Round {round_number} • Active: {actor or '—'}" if active else "Combat Idle"
        self.combat_status.setText(self.combat_status.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, 280))
        self.combat_status.setToolTip(text)
        self.start_combat_button.setVisible(not active)
        self.next_turn_button.setVisible(active)
        self.end_combat_button.setVisible(active)
        turn = self.battle._current_turn_index
        order = self.battle.initiative_order
        token_id = order[turn].get("id") if active and 0 <= turn < len(order) else None
        if token_id != self.token_list.property("turnId"):
            self.token_actions.hide()
            self.token_list.setProperty("turnId", token_id)
            self.token_list.viewport().update()

    def _reflect_grid(self):
        with QSignalBlocker(self.grid_checkbox):
            self.grid_checkbox.setChecked(self.battle.dm_grid_visible)

    def refresh_paint_tools(self):
        fog, terrain, mode, color = self.battle.get_paint_tool_state()
        with QSignalBlocker(self.fog_checkbox), QSignalBlocker(self.terrain_checkbox), QSignalBlocker(self.fog_mode_combo):
            self.fog_checkbox.setChecked(fog)
            self.terrain_checkbox.setChecked(terrain)
            self.fog_mode_combo.setCurrentIndex(self.fog_mode_combo.findData(mode))
        self.fog_color_button.setStyleSheet(
            f"background-color: {color}; border: 1px solid {BRASS_MID}; border-radius: 3px;"
        )
        self.fog_color_button.setToolTip(f"Fog color {color.upper()}")

    def _set_fog_tool(self):
        self.battle.set_fog_tool_settings(self.fog_checkbox.isChecked(), self.fog_mode_combo.currentData())

    def _choose_fog_color(self):
        fog, _, mode, color = self.battle.get_paint_tool_state()
        chosen = QColorDialog.getColor(QColor(color), self, "Choose Fog Color")
        if chosen.isValid():
            self.battle.set_fog_tool_settings(fog, mode, chosen.name())

    def refresh_manual(self, *_):
        full = self.battle.is_full_manual_mode_enabled()
        values = self.battle.get_manual_control_overrides()
        if self.full_manual_switch.isChecked() != full:
            with QSignalBlocker(self.full_manual_switch):
                self.full_manual_switch.setChecked(full)
        for key, checkbox in self.manual_checkboxes.items():
            target_checked = bool(values[key])
            if checkbox.isChecked() != target_checked:
                with QSignalBlocker(checkbox):
                    checkbox.setChecked(target_checked)
            checkbox.setEnabled(not full)

    def refresh_tokens(self):
        panel = self._panel
        tokens = panel._battle_tokens if panel._in_battle_mode else []
        if self.battle.initiative_order:
            rank = {token["id"]: index for index, token in enumerate(self.battle.initiative_order)}
            tokens = sorted(tokens, key=lambda token: rank.get(token["id"], len(rank)))
        if tokens != self._displayed_tokens:
            scroll = self.token_list.verticalScrollBar().value()
            self.token_list.clear()
            for token in tokens:
                item = QListWidgetItem(QIcon(token["portrait_path"]), token["name"])
                item.setData(Qt.ItemDataRole.UserRole, token["id"])
                item.setData(Qt.ItemDataRole.UserRole + 1, token)
                item.setToolTip(f"{token['name']} · {token['tier_name']} · {token['grid_location']}")
                self.token_list.addItem(item)
            self.token_list.verticalScrollBar().setValue(scroll)
            self._displayed_tokens = tokens
        self.token_list.reflect_selection(panel._selected_battle_token_id, panel._selected_battle_token_ids)
        self.visibility_button.setText("Set Visible" if panel.toggle_visibility_button.text() == "Set Visible" else "Set Hidden")
        self.participation_button.setText(panel.toggle_participation_button.text())
        self.visibility_button.setEnabled(panel.toggle_visibility_button.isEnabled())
        self.participation_button.setEnabled(panel.toggle_participation_button.isEnabled())
        self.move_stage_button.setEnabled(panel.move_stage_button.isEnabled())
        self.edit_profile_button.setEnabled(bool(panel._selected_battle_token_id and tokens))
        if not tokens or not panel._selected_battle_token_ids:
            self.token_actions.hide()

    def _show_actions(self):
        if self._panel and self._panel._selected_battle_token_ids:
            self.token_actions.adjustSize()
            self._position_actions()
            self.token_actions.show()
            self.token_actions.raise_()

    def _edit_token_profile(self):
        if self._panel and self._panel._selected_battle_token_id:
            self.battle.edit_token_profile_by_id(self._panel._selected_battle_token_id)

    def refresh_session(self):
        panel = self._panel
        self.mini_timeline.set_data(panel._clip_snapshots, panel._runtime_state.get("skip_ranges", []),
                                    panel._playhead_time, panel.get_selected_clip_id())
        self.play_button.setText(panel.play_pause_button.text())
        self.play_button.setEnabled(panel.play_pause_button.isEnabled())
        self.hide_clip_button.setText(panel.hide_clip_button.text())
        self.hide_clip_button.setEnabled(panel.hide_clip_button.isEnabled())
        self.volume_label.setText(f"Volume {panel.volume_slider.value()}%")
        with QSignalBlocker(self.volume_slider):
            self.volume_slider.setValue(panel.volume_slider.value())
            self.volume_slider.setEnabled(panel.volume_slider.isEnabled())

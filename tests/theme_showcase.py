"""Interactive v1.3 component gallery and native/offscreen screenshot runner."""

import argparse
from pathlib import Path
import sys

from PyQt6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QIntValidator, QKeySequence, QPainter, QPen
from PyQt6.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QFormLayout, QGridLayout, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QProgressBar, QSlider, QSpinBox,
    QStyledItemDelegate, QTabWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ui.theme import (
    BrassCheckBox, BrassDivider, BrassToggleSwitch, EnamelButton, LeatherFrame,
    ParchmentCard, ScopeBadge, SegmentedToggleGroup, StyledMenu, ThemedMiniTimeline,
    apply_v13_theme, build_themed_input_dialog, build_themed_message_box, clear_render_caches,
    set_reduced_decoration,
)
from ui.theme import tokens as t
from ui.theme.icons import SVG_ICONS, svg_icon, svg_pixmap
from ui.theme.textures import DPR_CHANGE_EVENTS


def heading(text, size=14):
    label = QLabel(text)
    label.setFont(t.heading_font(size))
    return label


def caption(text):
    label = QLabel(text)
    label.setFont(t.ui_font(11))
    label.setProperty("themeMuted", True)
    return label


def column(parent):
    layout = QVBoxLayout(parent)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(t.CONTROL_GAP)
    return layout


def row(parent=None):
    layout = QHBoxLayout(parent)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(t.CONTROL_GAP)
    return layout


class IconSample(QWidget):
    def __init__(self, name, size=20, color=t.INK_ON_DARK, parent=None):
        super().__init__(parent)
        self.name = name
        self.glyph_size = size
        self.color = color
        self.setFixedSize(size, size)

    def event(self, event):
        if event.type() in DPR_CHANGE_EVENTS:
            self.update()
        return super().event(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.drawPixmap(QPointF(0, 0), svg_pixmap(self.name, self.glyph_size, self.color,
                                                   self.devicePixelRatioF()))


class InitiativeRollDelegate(QStyledItemDelegate):
    def createEditor(self, parent, option, index):
        editor = QLineEdit(parent)
        editor.setProperty("themeRoll", True)
        editor.setAlignment(Qt.AlignmentFlag.AlignCenter)
        editor.setFont(t.ui_font(tabular=True))
        editor.setValidator(QIntValidator(-100, 100, editor))
        editor.setPlaceholderText("—")
        editor.setAccessibleName("Initiative roll, −100 through 100")
        editor.textChanged.connect(lambda text: self._show_validity(editor, text))
        return editor

    def _show_validity(self, editor, text):
        invalid = bool(text) and not editor.hasAcceptableInput()
        if editor.property("themeInvalid") != invalid:
            editor.setProperty("themeInvalid", invalid)
            editor.style().unpolish(editor)
            editor.style().polish(editor)
        editor.setToolTip("Enter a whole number from −100 to 100." if invalid else "")

    def setModelData(self, editor, model, index):
        if editor.hasAcceptableInput() or not editor.text():
            model.setData(index, editor.text(), Qt.ItemDataRole.EditRole)

    def eventFilter(self, editor, event):
        if isinstance(editor, QLineEdit) and event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Enter, Qt.Key.Key_Return):
                # A blank roll is valid even though the validator reports Intermediate.
                if editor.hasAcceptableInput() or not editor.text():
                    self.commitData.emit(editor)
                    self.closeEditor.emit(editor)
                return True
        return super().eventFilter(editor, event)


class AudiencePreview(QWidget):
    """Render an independent audience mock frame with a fixed black surround."""

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(135)
        self.setAccessibleName("Audience-safe preview of an empty dungeon room")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.black)
        w = min(self.width() - 20, (self.height() - 18) * 2)
        h = self.height() - 18
        frame = QRectF((self.width() - w) / 2, 9, w, h)
        painter.setClipRect(frame)
        painter.fillRect(frame, QColor("#111719"))
        room = frame.adjusted(w * .18, h * .14, -w * .18, -h * .14)
        painter.fillRect(room, QColor("#594C3B"))
        painter.setClipRect(room)
        painter.setPen(QPen(QColor("#77664C"), 1))
        for x in range(int(room.left()), int(room.right()), 17):
            painter.drawLine(QPointF(x, room.top()), QPointF(x, room.bottom()))
        for y in range(int(room.top()), int(room.bottom()), 17):
            painter.drawLine(QPointF(room.left(), y), QPointF(room.right(), y))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor("#2B2520"), 3))
        for position in (.2, .78):
            x = room.left() + position * room.width()
            painter.drawEllipse(QPointF(x, room.center().y()), 10, 10)
            painter.drawLine(QPointF(x - 6, room.center().y()), QPointF(x + 6, room.center().y()))
        painter.setPen(QPen(QColor("#A19D91"), 1))
        painter.setBrush(QColor("#3B5750"))
        painter.drawEllipse(room.center(), 8, 8)


class ThemeShowcase(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("D&D Campaign Presenter · Component Showcase")
        self.resize(1200, 850)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        header = LeatherFrame()
        header_layout = QVBoxLayout(header)
        header_layout.setSpacing(5)
        title_row = row()
        title_row.addWidget(heading("Component Showcase", 19), 1)
        self.reduced = BrassToggleSwitch("Reduced Decoration")
        self.density = SegmentedToggleGroup(["Standard", "Compact"])
        self.density.setAccessibleName("Control density")
        title_row.addWidget(self.reduced)
        title_row.addWidget(self.density)
        header_layout.addLayout(title_row)

        tools = row()
        self.status = caption("Stitched leather & cloisonné enamel brass")
        tools.addWidget(self.status, 1)
        self.menu_button = EnamelButton("Themed Menu", variant="accent", icon_name="chevron-down")
        confirm = EnamelButton("Confirm Dialog", icon_name="check")
        prompt = EnamelButton("Input Dialog", icon_name="sliders-manual")
        self.menu_button.clicked.connect(lambda: self.open_menu(self.menu_button))
        confirm.clicked.connect(self.confirm)
        prompt.clicked.connect(self.prompt)
        for button in (self.menu_button, confirm, prompt):
            tools.addWidget(button)
        header_layout.addLayout(tools)
        layout.addWidget(header)

        self.tabs = QTabWidget()
        self.tabs.tabBar().setElideMode(Qt.TextElideMode.ElideNone)
        self.tabs.addTab(self.controls_tab(), "Surfaces, Buttons && Controls")
        self.tabs.addTab(self.tables_tab(), "Tables, Timeline && Cards")
        self.tabs.addTab(self.icons_tab(), "Full Icon Pool")
        layout.addWidget(self.tabs, 1)

        self.reduced.toggled.connect(lambda enabled: set_reduced_decoration(enabled, self))
        self.density.currentChanged.connect(self.set_density)
        self.menu = self.build_menu()
        apply_v13_theme(self, "mixed")

    def set_density(self, index):
        for button in self.findChildren(EnamelButton):
            if not button.property("fixedDensity"):
                button.set_compact(index == 1)
        self.initiative.verticalHeader().setDefaultSectionSize(29 if index else 35)

    def button_matrix(self, parent_layout, light):
        matrix = QGridLayout()
        matrix.setHorizontalSpacing(4)
        matrix.setVerticalSpacing(2)
        for col, (variant, text, icon) in enumerate((
            ("primary", "Apply", "check"), ("destructive", "Remove", "trash"),
            ("accent", "Import", "upload-import"), ("secondary", "Cancel", "close")
        ), start=1):
            matrix.addWidget(caption(variant.title()), 0, col, Qt.AlignmentFlag.AlignHCenter)
            matrix.setColumnStretch(col, 1)
            for row_index, state in enumerate(("Default", "Hover", "Pressed", "Disabled", "Compact", "Icon"), 1):
                if col == 1:
                    matrix.addWidget(caption(state), row_index, 0)
                button = EnamelButton(text, variant=variant, compact=state == "Compact",
                                      icon_name=icon if state == "Icon" else None,
                                      surface="light" if light else "dark")
                if state == "Hover":
                    button.setProperty("showcaseHover", True)
                if state == "Pressed":
                    button.setProperty("showcasePressed", True)
                elif state == "Disabled":
                    button.setEnabled(False)
                elif state == "Compact":
                    button.setProperty("fixedDensity", True)
                button.clicked.connect(lambda checked, label=variant.title():
                                       self.status.setText(f"{label} enamel action triggered"))
                matrix.addWidget(button, row_index, col)
        parent_layout.addLayout(matrix)

    def controls_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(t.CONTROL_GAP)
        matrices = row()
        leather = LeatherFrame()
        leather_layout = QVBoxLayout(leather)
        leather_layout.setContentsMargins(1, 1, 1, 1)
        leather_layout.setSpacing(4)
        leather_layout.addWidget(heading("Leather"))
        self.button_matrix(leather_layout, False)
        paper = ParchmentCard("Parchment")
        self.button_matrix(paper.content_layout, True)
        matrices.addWidget(leather, 1)
        matrices.addWidget(paper, 1)
        layout.addLayout(matrices)

        controls = row()
        manual = BrassToggleSwitch("Full Manual", checked=True)
        group = ParchmentCard("Encounter Controls", header_widget=manual)
        overrides = QLabel("Full Manual active · Saved automatic rules are temporarily overridden")
        overrides.setProperty("themeOverride", True)
        rules = BrassCheckBox("Automatic concentration checks", surface="light")
        rules.setChecked(True)
        rules.setEnabled(False)

        def show_override(on):
            overrides.setVisible(on)
            rules.setEnabled(not on)

        manual.toggled.connect(show_override)
        group.content_layout.addWidget(overrides)
        group.content_layout.addWidget(rules)
        group.content_layout.addWidget(BrassDivider())
        segments = SegmentedToggleGroup(["Attack", "Effect", "Log Only"])
        segments.setAccessibleName("Encounter action type")
        group.content_layout.addWidget(segments)
        badges = QGridLayout()
        badges.setHorizontalSpacing(5)
        badges.setVerticalSpacing(5)
        for i, (kind, text) in enumerate((
            ("authored", "Authored Campaign"), ("encounter", "This Encounter Only"),
            ("session", "Session Only"), ("dm_only", "DM ONLY"),
            ("warning", "Warning"), ("error", "Error"), ("success", "Ready")
        )):
            badges.addWidget(ScopeBadge(text, kind=kind), i // 4, i % 4)
        group.content_layout.addLayout(badges)
        group.content_layout.addWidget(BrassDivider())
        light_form = QFormLayout()
        author = QLineEdit("Citadel approach")
        author.setReadOnly(True)
        author.setAccessibleDescription("Read only")
        light_form.addRow("Authored scene (read only)", author)
        expiry = QSpinBox()
        expiry.setPrefix("Rounds  ")
        expiry.setEnabled(False)
        light_form.addRow("Condition duration", expiry)
        group.content_layout.addLayout(light_form)
        group.content_layout.addStretch()

        fields = LeatherFrame()
        field_layout = QVBoxLayout(fields)
        field_layout.setContentsMargins(1, 1, 1, 1)
        field_layout.setSpacing(6)
        field_layout.addWidget(heading("Inputs & Feedback"))
        form = QFormLayout()
        form.setVerticalSpacing(7)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        name = QLineEdit("Citadel approach")
        name.setClearButtonEnabled(True)
        form.addRow("&Scene", name)
        number = QSpinBox()
        number.setRange(-100, 100)
        number.setValue(14)
        number.setFont(t.ui_font(tabular=True))
        stage = QComboBox()
        stage.addItems(("Stage 1 · Citadel", "Stage 2 · Gatehouse", "Stage 3 · Watchtower"))
        linked = row()
        linked.addWidget(number, 1)
        linked.addWidget(stage, 3)
        number.setAccessibleName("Roll")
        stage.setAccessibleName("Stage")
        form.addRow("Roll / Stage", linked)
        volume = QSlider(Qt.Orientation.Horizontal)
        volume.setValue(62)
        progress = QProgressBar()
        progress.setValue(volume.value())
        volume.valueChanged.connect(progress.setValue)
        form.addRow("&Volume", volume)
        form.addRow("Progress", progress)
        field_layout.addLayout(form)
        error = QLabel("⚠  Shortcut conflict with Next Scene")
        error.setProperty("themeError", True)
        field_layout.addWidget(error)
        action = EnamelButton("Encounter Menu", icon_name="chevron-down", compact=True)
        action.clicked.connect(lambda: self.open_menu(action))
        field_layout.addWidget(action, alignment=Qt.AlignmentFlag.AlignRight)
        field_layout.addStretch()
        controls.addWidget(group, 1)
        controls.addWidget(fields, 1)
        layout.addLayout(controls, 1)
        return tab

    def tables_tab(self):
        tab = QWidget()
        layout = QGridLayout(tab)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(t.CONTROL_GAP)
        layout.setColumnStretch(0, 1)
        layout.setColumnStretch(1, 1)
        layout.setRowStretch(1, 1)
        initiative = ParchmentCard("Initiative", header_widget=ScopeBadge("This Encounter Only", kind="encounter"))
        table = self.initiative = QTableWidget(5, 4)
        table.setHorizontalHeaderLabels(("Combatant", "Team", "Bonus", "Roll"))
        table.setItemDelegateForColumn(3, InitiativeRollDelegate(table))
        table.setAlternatingRowColors(True)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        table.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked |
                              QAbstractItemView.EditTrigger.EditKeyPressed |
                              QAbstractItemView.EditTrigger.AnyKeyPressed)
        table.setFont(t.ui_font(tabular=True))
        table.verticalHeader().hide()
        table.verticalHeader().setDefaultSectionSize(35)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col, width in enumerate((110, 67, 75), 1):
            table.setColumnWidth(col, width)
        for row_index, data in enumerate((
            ("Mira Ashcroft", "Party", "+3", "18"), ("Citadel Warden", "Hostile", "+2", "14"),
            ("Vale", "Party", "+1", ""), ("Gate Sentinel", "Hostile", "+2", "11"),
            ("Brass Golem", "Reserve", "−1", "")
        )):
            for col, value in enumerate(data):
                item = QTableWidgetItem(value)
                if col != 3:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                else:
                    item.setBackground(QColor(t.AMBER_OVERRIDE.hover[0]))
                    item.setForeground(QColor(t.INK_ON_PARCHMENT))
                if col > 1:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                table.setItem(row_index, col, item)
        table.setCurrentCell(0, 3)
        table.setMinimumHeight(219)
        initiative.content_layout.addWidget(table)
        initiative.content_layout.addWidget(caption("Double-click a roll to edit it. A blank roll is unset."))
        layout.addWidget(initiative, 0, 0)

        tokens = LeatherFrame()
        tokens_layout = QVBoxLayout(tokens)
        tokens_layout.setContentsMargins(0, 0, 0, 0)
        tokens_layout.setSpacing(5)
        tokens_layout.addWidget(heading("Encounter Tokens"))
        for name, icon, color, status, kind in (
            ("Mira Ashcroft", "active-turn", t.ICON_EMERALD_ON_DARK, "Active Turn", "success"),
            ("Citadel Warden", "eye-visible", t.INK_ON_DARK, "Visible", "encounter"),
            ("Gate Sentinel", "eye-hidden", t.ICON_CRIMSON_ON_DARK, "Hidden", "dm_only"),
            ("Brass Golem", "hourglass-reserve", t.FOCUS_ON_DARK, "Reserve", "session"),
        ):
            item = row()
            item.addWidget(IconSample(icon, color=color))
            item.addWidget(QLabel(name), 1)
            item.addWidget(ScopeBadge(status, kind=kind))
            tokens_layout.addLayout(item)
        tokens_layout.addWidget(BrassDivider())
        art = row()
        for title, text, icon, kind in (
            ("Missing Art", "Warden portrait needs relinking", "missing-asset", "error"),
            ("Default Art", "Built-in token silhouette", "default-token", "authored")
        ):
            card = ParchmentCard(title)
            line = row()
            line.addWidget(IconSample(icon, 25, t.BADGE_COLORS[kind][0]))
            description = caption(text)
            description.setWordWrap(True)
            line.addWidget(description, 1)
            card.content_layout.addLayout(line)
            if kind == "error":
                relink = EnamelButton("Relink", variant="accent", icon_name="relink", compact=True)
                relink.clicked.connect(lambda: self.status.setText("Relink requested for the Warden portrait"))
                card.content_layout.addWidget(relink)
            art.addWidget(card, 1)
        tokens_layout.addLayout(art)
        layout.addWidget(tokens, 0, 1)

        timeline = LeatherFrame()
        timeline_layout = QVBoxLayout(timeline)
        timeline_layout.setContentsMargins(0, 0, 0, 0)
        timeline_layout.addWidget(heading("Campaign Timeline"))
        demo = ThemedMiniTimeline()
        demo.seekRequested.connect(lambda value: self.status.setText(f"Timeline position · {value:.0%}"))
        timeline_layout.addWidget(demo)
        timeline_layout.addStretch()
        layout.addWidget(timeline, 1, 0)
        audience = LeatherFrame()
        audience_layout = QVBoxLayout(audience)
        audience_layout.setContentsMargins(0, 0, 0, 0)
        audience_layout.addWidget(heading("Audience-Safe Preview"))
        audience_layout.addWidget(AudiencePreview(), 1)
        layout.addWidget(audience, 1, 1)
        return tab

    def icons_tab(self):
        leather = LeatherFrame()
        layout = QVBoxLayout(leather)
        layout.setContentsMargins(2, 2, 2, 2)
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(7)
        for i, name in enumerate(SVG_ICONS):
            tile = QWidget()
            tile_layout = column(tile)
            tile_layout.setSpacing(4)
            chips = row()
            chips.addStretch()
            chips.addWidget(IconSample(name, 23))
            light = QWidget()
            light.setProperty("surface", "light")
            light.setStyleSheet(f"QWidget {{ background: {t.PARCHMENT_BASE}; border-radius: 4px; }}")
            chip = row(light)
            chip.setContentsMargins(5, 3, 5, 3)
            chip.addWidget(IconSample(name, 23, t.INK_ON_PARCHMENT))
            chips.addWidget(light)
            chips.addStretch()
            tile_layout.addLayout(chips)
            label = caption(name)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            tile_layout.addWidget(label)
            grid.addWidget(tile, i // 7, i % 7)
        layout.addLayout(grid, 1)
        return leather

    def build_menu(self):
        menu = StyledMenu("Encounter", self)
        menu.add_header("Encounter Actions")
        actions = (
            ("Save Campaign", "save", QKeySequence.StandardKey.Save),
            ("Refresh Token List", "refresh", QKeySequence.StandardKey.Refresh),
        )
        for label, icon, standard in actions:
            action = menu.addAction(svg_icon(icon, dpr=self.devicePixelRatioF()), label)
            action.setShortcut(QKeySequence(standard))
            action.triggered.connect(lambda checked, text=label: self.status.setText(text))
        menu.addSeparator()
        nested = menu.addMenu("Token Visibility")
        nested.add_header("Audience visibility")
        visible = nested.addAction("Show Token")
        visible.setCheckable(True)
        visible.setChecked(True)
        hidden = nested.addAction("Hide Token")
        visible.triggered.connect(lambda: self.status.setText("Token visible"))
        hidden.triggered.connect(lambda: self.status.setText("Token hidden"))
        menu.addAction("Relink Portrait").setEnabled(False)
        return menu

    def open_menu(self, button):
        self.menu.popup(button.mapToGlobal(QPoint(0, button.height())))

    def confirm(self):
        dialog = self.confirm_dialog()
        if dialog.exec() == dialog.StandardButton.Yes.value:
            self.status.setText("Discard overrides confirmed")
        dialog.deleteLater()

    def confirm_dialog(self):
        return build_themed_message_box(self, "Discard Overrides?",
                                        "Discard the temporary overrides for this encounter?")

    def prompt(self):
        dialog = self.input_dialog()
        if dialog.exec() == dialog.DialogCode.Accepted:
            self.status.setText(f"Token count · {dialog.intValue()}")
        dialog.deleteLater()

    def input_dialog(self):
        return build_themed_input_dialog(self, "Generate Tokens", "How many tokens?", value=3)


def capture(window, output):
    output.mkdir(parents=True, exist_ok=True)

    def save(widget, name):
        QApplication.processEvents()
        if not widget.grab().save(str(output / f"{name}.png")):
            raise RuntimeError(f"Could not capture {name}")
    for index, name in enumerate(("01-surfaces-controls", "02-tables-timeline", "03-icon-pool")):
        window.tabs.setCurrentIndex(index)
        save(window, name)
    window.tabs.setCurrentIndex(0)
    window.open_menu(window.menu_button)
    submenu_action = next(action for action in window.menu.actions() if action.menu() is not None)
    window.menu.setActiveAction(submenu_action)
    save(window.menu, "04-themed-menu")
    submenu = submenu_action.menu()
    submenu.popup(window.menu.mapToGlobal(QPoint(window.menu.width(), 30)))
    submenu.setActiveAction(submenu.actions()[1])
    save(submenu, "05-themed-submenu")
    submenu.close()
    window.menu.close()
    for name, dialog in (("06-confirm-dialog", window.confirm_dialog()),
                         ("07-input-dialog", window.input_dialog())):
        dialog.show()
        save(dialog, name)
        dialog.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, metavar="OUT_DIR")
    args = parser.parse_args()
    app = QApplication([sys.argv[0]])
    window = ThemeShowcase()
    window.show()
    try:
        if args.capture:
            capture(window, args.capture)
            print(f"{app.platformName()} captures: {args.capture.resolve()}")
            return 0
        return app.exec()
    finally:
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        clear_render_caches()


if __name__ == "__main__":
    raise SystemExit(main())

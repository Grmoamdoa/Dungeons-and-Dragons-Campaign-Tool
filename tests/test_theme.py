"""Offscreen coverage for the v1.3 theme primitives and their Qt boundaries."""

import os
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QCoreApplication, QEvent, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QImage
from PyQt6.QtTest import QSignalSpy, QTest
from PyQt6.QtWidgets import (
    QApplication, QComboBox, QDialog, QFileDialog, QHeaderView, QLabel, QLineEdit, QMenu, QMessageBox,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget, QWidgetAction,
)

from ui.theme import (
    BrassCheckBox, BrassToggleSwitch, EnamelButton, ForestBaizeTray, FramedBrassPanel, LeatherFrame,
    ParchmentCard, ParchmentNoteEdit, RivetedBrassHeaderBar, RivetedPlateCard, SegmentedToggleGroup, StyledMenu,
    ThemedMiniTimeline, WalnutCard, WalnutFrame, apply_v13_theme,
    build_themed_input_dialog, build_themed_message_box, clear_render_caches, set_reduced_decoration,
)
from ui.theme import tokens as t
from ui.theme.icons import SVG_ICONS, svg_icon, svg_pixmap
from ui.theme.stylesheet import StockControlGlyphs
from ui.theme.textures import (
    bake_open_book_spread, bake_parchment_sheet, brushed_brass_gradient, forest_baize_tile,
    gunmetal_plate_tile, leather_pebble_tile, parchment_grain_tile, reduced_decoration, walnut_wood_tile,
)


class ContrastTests(unittest.TestCase):
    def assert_contrast(self, foreground, background, minimum):
        with self.subTest(foreground=foreground, background=background, minimum=minimum):
            self.assertGreaterEqual(t.contrast_ratio(foreground, background), minimum)

    def test_wcag_reference_colors(self):
        self.assertAlmostEqual(t.contrast_ratio("#ffffff", "#000000"), 21)
        self.assertAlmostEqual(t.contrast_ratio("#123456", "#123456"), 1)
        self.assertAlmostEqual(t.contrast_ratio("#777777", "#ffffff"), 4.478089, places=5)

    def test_text_and_status_pairings(self):
        leather = (t.LEATHER_DEEP, t.LEATHER_BASE, t.LEATHER_RAISED)
        parchment = (t.PARCHMENT_BASE, t.PARCHMENT_HEADER, t.PARCHMENT_ALT_ROW, t.PARCHMENT_INPUT)
        for foreground in (t.INK_ON_DARK, t.INK_MUTED_DARK):
            for background in leather:
                self.assert_contrast(foreground, background, 4.5)
        for foreground in (t.INK_ON_PARCHMENT, t.INK_MUTED_PARCHMENT):
            for background in parchment:
                self.assert_contrast(foreground, background, 4.5)
        for foreground, background in (
            (t.DISABLED_DARK_FG, t.DISABLED_DARK_BG), (t.DISABLED_LIGHT_FG, t.DISABLED_LIGHT_BG),
            (t.ERROR_FG, t.ERROR_BG), (t.INK_ON_PARCHMENT, t.BRASS_BRIGHT),
            (t.INK_ON_DARK, t.BRASS_DARK), (t.FOCUS_ON_DARK, t.LEATHER_BASE),
            *t.BADGE_COLORS.values(),
        ):
            self.assert_contrast(foreground, background, 4.5)

    def test_enamel_states_and_amber_label_backing(self):
        for name, ramp in t.ENAMEL_RAMPS.items():
            for state in ("default", "hover", "pressed"):
                with self.subTest(variant=name, state=state):
                    for color in getattr(ramp, state):
                        self.assert_contrast(ramp.foreground, color, 4.5)
        amber = t.AMBER_OVERRIDE
        for fill in (*amber.default, *amber.hover, amber.pressed[0], t.AMBER_LABEL_FILL):
            self.assert_contrast(amber.foreground, fill, 4.5)
        # Preserve the verified hex while preventing raw text on this ramp endpoint.
        self.assertEqual(amber.pressed[1], "#A8772B")
        self.assertAlmostEqual(t.contrast_ratio(amber.foreground, amber.pressed[1]), 4.2500066)

    def test_timeline_edge_focus_and_icon_pairings(self):
        for background in t.TIMELINE_CLIP_FILLS.values():
            self.assert_contrast(t.INK_ON_DARK, background, 6.5)
        self.assert_contrast(t.INK_ON_DARK, t.TIMELINE_HIDDEN_FILL, 7.0)
        for background in (*t.TIMELINE_CLIP_FILLS.values(), t.TIMELINE_HIDDEN_FILL):
            self.assert_contrast(t.FOCUS_ON_DARK, background, 3.0)
            self.assert_contrast(t.TIMELINE_PLAYHEAD, background, 3.0)
        for background in (t.LEATHER_DEEP, t.LEATHER_BASE, t.LEATHER_RAISED):
            for foreground in (t.FOCUS_ON_DARK, t.BRASS_MID, t.BRASS_BRIGHT,
                               t.ICON_EMERALD_ON_DARK, t.ICON_CRIMSON_ON_DARK):
                self.assert_contrast(foreground, background, 3.0)
        for background in (t.PARCHMENT_BASE, t.PARCHMENT_HEADER, t.PARCHMENT_ALT_ROW, t.PARCHMENT_INPUT):
            for foreground in (t.FOCUS_ON_LIGHT, t.PARCHMENT_CONTROL_EDGE):
                self.assert_contrast(foreground, background, 3.0)
        for state in ("default", "hover", "pressed"):
            for endpoint in getattr(t.ENAMEL_RAMPS["accent"], state):
                self.assert_contrast(t.FOCUS_ON_LIGHT, endpoint, 3.0)

    def test_scroll_thumb_edges_contrast_with_channels(self):
        self.assert_contrast(t.BRASS_MID, t.LEATHER_DEEP, 3.0)
        self.assert_contrast(t.PARCHMENT_CONTROL_EDGE, t.PARCHMENT_ALT_ROW, 3.0)


class ThemeQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = QWidget()
        self.layout = QVBoxLayout(self.root)

    def tearDown(self):
        self.root.close()
        self.root.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_typography(self):
        self.assertEqual(t.display_font().family(), "IM FELL English SC")
        self.assertEqual(t.heading_font().family(), "Spectral")
        self.assertEqual(t.ui_font().family(), "Spectral")
        self.assertEqual(t.ui_font(13, tabular=True).featureValue(QFont.Tag(b"tnum")), 1)
        self.assertEqual(t.mono_font().family(), QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont).family())

    def test_riveted_brass_panels_render_with_reduced_decoration(self):
        header = RivetedBrassHeaderBar("WORKBENCH", centered=True)
        self.layout.addWidget(header)
        self.assertEqual(header.property("surface"), "light")
        widgets = [header]
        for material, surface in (("leather", "dark"), ("parchment", "light")):
            panel = FramedBrassPanel(material.upper(), body_surface=material)
            self.layout.addWidget(panel, 1)
            self.assertEqual(panel._body_surface, material)
            self.assertEqual(panel.property("surface"), surface)
            self.assertEqual(panel.body.property("surface"), surface)
            self.assertIs(panel.content_layout.parentWidget(), panel.body)
            self.assertIsInstance(panel.header_bar, RivetedBrassHeaderBar)
            self.assertEqual(panel.header_bar.text(), material.upper())
            self.assertEqual(panel.header_bar.font().family(), "IM FELL English SC")
            widgets.append(panel)

        self.root.resize(340, 360)
        set_reduced_decoration(False, self.root)
        self.root.show()
        QApplication.processEvents()
        decorated = [widget.grab().toImage() for widget in widgets]
        set_reduced_decoration(True, self.root)
        for widget, image in zip(widgets, decorated):
            with self.subTest(widget=widget):
                self.assertTrue(reduced_decoration(widget))
                minimal = widget.grab().toImage()
                self.assertFalse(image.isNull())
                self.assertFalse(minimal.isNull())
                self.assertNotEqual(image, minimal)

    def test_texture_cache_and_dpr(self):
        for tile in (leather_pebble_tile, parchment_grain_tile, forest_baize_tile,
                     gunmetal_plate_tile, walnut_wood_tile):
            keys = set()
            for dpr in (1.0, 1.5, 2.0, 1.333):
                with self.subTest(tile=tile.__name__, dpr=dpr):
                    pixmap = tile(dpr=dpr)
                    self.assertEqual(pixmap.devicePixelRatio(), dpr)
                    self.assertEqual(pixmap.width(), round(96 * dpr))
                    self.assertEqual(pixmap.height(), pixmap.width())
                    if dpr != 1.333:
                        self.assertEqual(pixmap.cacheKey(), tile(dpr=dpr).cacheKey())
                        keys.add(pixmap.cacheKey())
            self.assertEqual(len(keys), 3)
            self.assertEqual(tile(seed=5).toImage(), tile(seed=5).toImage())
            self.assertNotEqual(tile(seed=5).toImage(), tile(seed=6).toImage())
        gradient = brushed_brass_gradient(QRectF(0, 0, 40, 18), vertical=False)
        self.assertEqual(gradient.finalStop().x(), 40)
        self.assertGreater(len(gradient.stops()), 3)

        spread = bake_open_book_spread(420, 300, 195, 2.0, 7331, False)
        self.assertEqual(spread.devicePixelRatio(), 2.0)
        self.assertEqual(spread.width(), 840)
        self.assertEqual(spread.pixelColor(0, 0).alpha(), 0)
        self.assertEqual(spread.cacheKey(), bake_open_book_spread(420, 300, 195, 2.0, 7331, False).cacheKey())
        self.assertNotEqual(spread, bake_open_book_spread(420, 300, 195, 2.0, 7331, True))
        clear_render_caches()
        self.assertNotEqual(spread.cacheKey(), bake_open_book_spread(420, 300, 195, 2.0, 7331, False).cacheKey())

    def test_composited_textures_preserve_contrast(self):
        palettes = (
            (leather_pebble_tile, (t.INK_ON_DARK, t.INK_MUTED_DARK),
             (t.FOCUS_ON_DARK, t.BRASS_MID, t.ICON_EMERALD_ON_DARK, t.ICON_CRIMSON_ON_DARK)),
            (parchment_grain_tile, (t.INK_ON_PARCHMENT, t.INK_MUTED_PARCHMENT),
             (t.FOCUS_ON_LIGHT, t.PARCHMENT_CONTROL_EDGE)),
            *((tile, (t.INK_ON_DARK, t.INK_MUTED_DARK), (t.FOCUS_ON_DARK, t.BRASS_BRIGHT))
              for tile in (forest_baize_tile, gunmetal_plate_tile, walnut_wood_tile)),
        )
        for tile, inks, edges in palettes:
            image = tile(dpr=2).toImage()
            colors = {image.pixelColor(x, y).name() for x in range(image.width()) for y in range(image.height())}
            self.assertGreater(len(colors), 1)
            for foreground in inks + edges:
                minimum = 4.5 if foreground in inks else 3
                with self.subTest(tile=tile.__name__, foreground=foreground):
                    self.assertGreaterEqual(min(t.contrast_ratio(foreground, bg) for bg in colors), minimum)

    def test_leather_shell_and_inset_have_distinct_borders(self):
        shell = LeatherFrame(show_corners=True)
        inset = LeatherFrame(show_corners=False)
        for frame in (shell, inset):
            self.layout.addWidget(frame)
            frame.setFixedSize(180, 100)
        self.root.show()
        QApplication.processEvents()

        for reduced in (False, True):
            with self.subTest(reduced=reduced):
                set_reduced_decoration(reduced, self.root)
                shell_image, inset_image = (frame.grab().toImage() for frame in (shell, inset))
                dpr = shell_image.devicePixelRatio()
                def sample(coordinate):
                    return round(coordinate * dpr)

                self.assertEqual(shell_image.pixelColor(sample(90), sample(50)),
                                 inset_image.pixelColor(sample(90), sample(50)))

                def top_edge_colors(image):
                    return {
                        image.pixelColor(x, y).name()
                        for x in range(sample(24), sample(156))
                        for y in range(sample(8))
                    }

                shell_colors = top_edge_colors(shell_image)
                inset_colors = top_edge_colors(inset_image)
                self.assertIn(t.LEATHER_STITCH.lower(), shell_colors)
                self.assertIn(t.INSET_EDGE.lower(), inset_colors)
                self.assertTrue(inset_colors.isdisjoint(
                    {t.BRASS_DARK.lower(), t.BRASS_MID.lower(), t.LEATHER_STITCH.lower()}
                ))

    def test_dark_material_widgets_render_and_support_reduced_decoration(self):
        materials = (RivetedPlateCard("Rules"), WalnutCard("Stages"), WalnutFrame(), ForestBaizeTray())
        for widget in materials:
            self.layout.addWidget(widget, 1)
            self.assertEqual(widget.property("surface"), "dark")
            self.assertIs(widget.property("_v13_themed"), True)

        for card in materials[:2]:
            badge = QLabel("Header accessory")
            card.set_header_widget(badge)
            self.assertIs(badge.parentWidget(), card.header)
            self.assertEqual(card.header.property("surface"), "dark")
            self.assertEqual(card.body.property("surface"), "dark")

        self.root.resize(340, 480)
        set_reduced_decoration(False, self.root)
        self.root.show()
        QApplication.processEvents()
        decorated = [widget.grab().toImage() for widget in materials]
        set_reduced_decoration(True, self.root)
        for widget, image in zip(materials, decorated):
            with self.subTest(widget=type(widget).__name__):
                minimal = widget.grab().toImage()
                self.assertFalse(image.isNull())
                self.assertFalse(minimal.isNull())
                self.assertNotEqual(image, minimal)

    def test_every_svg_renders_visible_pixels_at_1x_and_2x(self):
        expected = (
            "play stop next-scene clock skip-range music volume image crossed-swords "
            "upload-import folder-open save trash plus minus edit-pencil refresh check close relink move-up move-down "
            "layers-stage stage-transfer grid coordinates fit-view fog-cloud terrain-hatch move-arrows zoom-in zoom-out "
            "active-turn eye-visible eye-hidden hourglass-reserve shield-ac heart-hp users-teams sliders-manual "
            "condition-ring concentration reaction notes-scroll skull-death death-save-pass death-save-fail "
            "missing-asset default-token warning-triangle panel-dock keyboard-hotkey book-manual feedback-bug "
            "download-update chevron-down chevron-right"
        )
        self.assertEqual(set(SVG_ICONS), set(expected.split()))
        for name, svg in SVG_ICONS.items():
            self.assertIn('viewBox="0 0 24 24"', svg)
            self.assertIn('stroke-width="1.75"', svg)
            for dpr in (1, 2):
                with self.subTest(name=name, dpr=dpr):
                    image = svg_pixmap(name, size=18, dpr=dpr)
                    self.assertFalse(image.isNull())
                    self.assertEqual(image.width(), 18 * dpr)
                    self.assertEqual(image.devicePixelRatio(), dpr)
                    pixels = image.toImage()
                    self.assertTrue(any(pixels.pixelColor(x, y).alpha() for x in range(pixels.width())
                                        for y in range(pixels.height())))
        self.assertFalse(svg_icon("save", disabled_color=t.DISABLED_DARK_FG).isNull())

    def test_buttons_frames_and_card_header(self):
        frame = LeatherFrame()
        self.layout.addWidget(frame)
        self.assertGreaterEqual(frame.contentsMargins().left(), 12)
        frame_layout = QVBoxLayout(frame)
        badge = QLabel("Session Only")
        card = ParchmentCard("Initiative", header_widget=badge)
        frame_layout.addWidget(card)
        self.assertEqual(badge.parentWidget(), card.header)
        self.assertEqual(card.property("surface"), "light")
        self.assertTrue(card.property("_v13_themed"))
        button = EnamelButton("Apply", variant="primary", icon_name="check", surface="light")
        card.content_layout.addWidget(button)
        regular_height = button.sizeHint().height()
        self.assertGreaterEqual(regular_height, 32)
        self.assertGreater(button.sizeHint().width(), EnamelButton("Apply").sizeHint().width())
        button.set_compact(True)
        self.assertLess(button.sizeHint().height(), regular_height)
        self.assertGreaterEqual(button.sizeHint().height(), 28)
        with self.assertRaises(ValueError):
            button.set_variant("unknown")
        apply_v13_theme(self.root)
        self.root.show()
        QApplication.processEvents()
        decorated = frame.grab().toImage()
        set_reduced_decoration(True, self.root)
        self.assertNotEqual(decorated, frame.grab().toImage())
        self.assertFalse(card.grab().isNull())
        self.assertFalse(button.grab().isNull())
        clicked = QSignalSpy(button.clicked)
        QTest.keyClick(button, Qt.Key.Key_Space)
        self.assertEqual(len(clicked), 1)
        button.setEnabled(False)
        QTest.keyClick(button, Qt.Key.Key_Space)
        self.assertEqual(len(clicked), 1)

    def test_deckled_card_cache_and_notebook_rules(self):
        card = ParchmentCard("Notebook", ruled=True, seed=21)
        editor = ParchmentNoteEdit()
        card.content_layout.addWidget(editor)
        self.layout.addWidget(card)
        self.root.resize(360, 260)
        self.root.show()
        QApplication.processEvents()

        self.assertEqual(card.header.property("surface"), "dark")
        self.assertEqual(card.body.property("surface"), "light")
        self.assertIs(editor.parentWidget(), card.body)
        dpr = card.body.devicePixelRatioF()
        args = (card.body.width(), card.body.height(), dpr, 21)
        # The editor paints document-aligned lines over the unruled backing.
        sheet = bake_parchment_sheet(*args)
        key = sheet.cacheKey()
        card.grab()
        self.assertEqual(bake_parchment_sheet(*args).cacheKey(), key)
        self.assertEqual(sheet.pixelColor(0, 0).alpha(), 0)
        self.assertNotEqual(sheet, bake_parchment_sheet(*args, ruled=True))
        clear_render_caches()
        self.assertNotEqual(bake_parchment_sheet(*args).cacheKey(), key)

        decorated = card.body.grab().toImage()
        # Compare the live rules against a clean portion of the same backing.
        offset = editor.viewport().mapTo(card.body, editor.viewport().rect().topLeft())
        margin_x = round((offset.x() + 10) * dpr)
        viewport_top = round(offset.y() * dpr)
        self.assertTrue(any(
            decorated.pixelColor(margin_x, y) != sheet.pixelColor(margin_x, y)
            for y in range(viewport_top + round(6 * dpr), viewport_top + round(14 * dpr))
        ))
        sample_x = round((offset.x() + 35) * dpr)
        self.assertTrue(any(
            all(decorated.pixelColor(x, y) != sheet.pixelColor(x, y)
                for x in range(sample_x, sample_x + round(8 * dpr)))
            for y in range(viewport_top + round(25 * dpr), viewport_top + round(70 * dpr))
        ))
        set_reduced_decoration(True, self.root)
        flat = card.body.grab().toImage()
        self.assertEqual(flat.pixelColor(margin_x, viewport_top + round(10 * dpr)),
                         QColor(t.PARCHMENT_BASE))
        self.assertEqual(flat.pixelColor(0, flat.height() // 2), QColor(t.BRASS_MID))
        self.assertEqual(flat.pixelColor(flat.width() // 2, flat.height() - round(7 * dpr)),
                         QColor(t.PARCHMENT_BASE))

        # Check both regular and muted ink on the actual paper through the
        # content area, including the sepia rulings under the text.
        for scale in (1, 2):
            image = bake_parchment_sheet(176, 140, scale, 21, ruled=True)
            colors = {image.pixelColor(x, y).name()
                      for x in range(38 * scale, 150 * scale)
                      for y in range(16 * scale, 116 * scale)}
            for ink in (t.INK_ON_PARCHMENT, t.INK_MUTED_PARCHMENT):
                self.assertGreaterEqual(min(t.contrast_ratio(ink, bg) for bg in colors), 4.5)

    def test_toggles_and_segment_keyboard_navigation(self):
        switch = BrassToggleSwitch("Full Manual")
        checkbox = BrassCheckBox("Visible")
        group = SegmentedToggleGroup(["Attack", "Effect", "Log Only"])
        for widget in (switch, checkbox, group):
            self.layout.addWidget(widget)
        self.root.show()
        QApplication.processEvents()
        QTest.keyClick(switch, Qt.Key.Key_Space)
        self.assertTrue(switch.isChecked())
        QTest.keyClick(switch, Qt.Key.Key_Return)
        self.assertFalse(switch.isChecked())
        QTest.keyClick(checkbox, Qt.Key.Key_Space)
        self.assertTrue(checkbox.isChecked())
        self.assertEqual(group.currentIndex(), 0)
        changed = QSignalSpy(group.currentChanged)
        group.buttons[1].setEnabled(False)
        QTest.keyClick(group.buttons[0], Qt.Key.Key_Right)
        self.assertEqual(group.currentIndex(), 2)
        self.assertEqual(changed[0], [2])
        self.assertEqual([button.isChecked() for button in group.buttons], [False, False, True])
        QTest.keyClick(group.buttons[2], Qt.Key.Key_Home)
        self.assertEqual(group.currentIndex(), 0)

    def test_menu_headers_and_recursive_popup_ownership(self):
        apply_v13_theme(self.root, "mixed")
        menu = StyledMenu("Actions", self.root)
        header = menu.add_header("Encounter & initiative")
        self.assertIsInstance(header, QWidgetAction)
        self.assertFalse(header.isEnabled())
        label = header.defaultWidget()
        self.assertEqual(label.textFormat(), Qt.TextFormat.PlainText)
        self.assertTrue(label.font().bold())
        self.assertEqual(label.text(), "Encounter & initiative")
        branch = menu.addMenu("Visibility")
        self.assertIsInstance(branch, StyledMenu)
        existing = QMenu("Existing")
        nested = existing.addMenu("Nested")
        nested.addAction("Reveal")
        menu.addMenu(existing)
        late = existing.addMenu("Late submenu")
        late.addAction("Hide")
        for popup in (menu, branch, existing, nested, late):
            self.assertIs(popup.property("_v13_themed"), True)
            self.assertNotIn("<b>", popup.title())
        action = branch.addAction("Show Token")
        action.setCheckable(True)
        action.setChecked(True)
        branch.show()
        branch.setActiveAction(action)
        image = branch.grab().toImage()
        dpr = max(1.0, float(image.devicePixelRatio()))
        sample_x = int(round(9 * dpr))
        sample_y = int(round(branch.actionGeometry(action).center().y() * dpr))
        self.assertEqual(image.pixelColor(sample_x, sample_y), QColor(t.BRASS_BRIGHT))
        branch.close()

        # External submenu owned by a custom-styled dialog under a themed root is NOT hijacked.
        custom_dialog = QDialog(self.root)
        custom_dialog.setStyleSheet("QDialog { background: #222222; }")
        shared_sub = QMenu("Shared Custom", custom_dialog)
        shared_sub.addAction("Stay Custom")
        menu.addMenu(shared_sub)
        self.assertIsNot(shared_sub.property("_v13_themed"), True)
        self.assertFalse(hasattr(shared_sub, "_v13_menu_painter"))

    def test_svg_icon_engine_renders_native_2x_physical_pixels(self):
        icon = svg_icon("save", 16, t.INK_ON_DARK)
        pix_2x = icon.pixmap(QSize(16, 16), 2.0)
        self.assertEqual((pix_2x.width(), pix_2x.height()), (32, 32))
        self.assertAlmostEqual(pix_2x.devicePixelRatio(), 2.0)

    def test_header_viewport_replacement_recreates_glyph_overlay(self):
        table = QTableWidget(1, 2)
        table.setHorizontalHeaderLabels(["A", "B"])
        table.setItem(0, 0, QTableWidgetItem("1"))
        self.layout.addWidget(table)
        apply_v13_theme(self.root, "mixed")
        self.root.show()
        QApplication.processEvents()
        header = table.horizontalHeader()
        self.assertIsInstance(header, QHeaderView)
        # Replacing a visible header's viewport must immediately recreate the overlay without hide/show.
        header.setViewport(QWidget())
        QApplication.processEvents()
        overlays = header.viewport().findChildren(StockControlGlyphs)
        self.assertEqual(len(overlays), 1)

    def test_owned_table_construction_does_not_prepare_header_during_child_added(self):
        from PyQt6 import sip
        from PyQt6.QtCore import QChildEvent, QObject

        apply_v13_theme(self.root, "dark")
        set_reduced_decoration(True, self.root)
        helper = self.root._v13_popup_theme

        dialog = QDialog(self.root)
        self.addCleanup(lambda: (not sip.isdeleted(dialog)) and dialog.close())
        table = QTableWidget(4, 4, dialog)
        header = table.horizontalHeader()

        # Synthetic ChildAdded for non-widget children (like QItemSelectionModel) or
        # unpolished headers must never call prepare() or schedule viewport reattachment.
        dummy_child = QObject()
        with patch.object(helper, "prepare") as mock_prepare, patch.object(
            helper, "_schedule_header_prepare"
        ) as mock_schedule:
            helper.eventFilter(header, QChildEvent(QEvent.Type.ChildAdded, dummy_child))
            mock_prepare.assert_not_called()
            mock_schedule.assert_not_called()

        apply_v13_theme(dialog, "dark")
        dialog.show()
        QApplication.processEvents()
        self.assertEqual(len(header.viewport().findChildren(StockControlGlyphs)), 1)

        # Repeated show or viewport replacement must not redundantly call setStyle(),
        # while viewport replacement still recreates the StockControlGlyphs overlay.
        with patch.object(header, "setStyle", wraps=header.setStyle) as spy_style:
            dialog.hide()
            dialog.show()
            header.setViewport(QWidget())
            QApplication.processEvents()
            spy_style.assert_not_called()
        self.assertEqual(len(header.viewport().findChildren(StockControlGlyphs)), 1)

    def test_enamel_composited_label_and_icon_contrast(self):
        states = {
            "normal": (False, False, False), "hover": (True, False, False),
            "pressed": (True, True, False), "checked": (False, False, True),
            "checked+hover": (True, False, True),
        }

        class ScaledButton(EnamelButton):
            def devicePixelRatioF(self):
                return float(self.scale)

        minima = {}
        for scale in (1, 2):
            for reduced in (False, True):
                for variant, ramp in t.ENAMEL_RAMPS.items():
                    for state, (hovered, pressed, checked) in states.items():
                        for label, glyph, compact in (
                            ("Start Presentation", "play", False),
                            ("Edit Encounter", "crossed-swords", True),
                            ("", "trash", True),
                        ):
                            with self.subTest(scale=scale, reduced=reduced, variant=variant,
                                              state=state, label=label):
                                button = ScaledButton(label, variant=variant, icon_name=glyph, compact=compact)
                                button.scale = scale
                                button.resize(button.sizeHint() if label else button.minimumSizeHint())
                                button.setCheckable(True)
                                button.setChecked(checked)
                                button.setDown(pressed)
                                button.setProperty("showcaseHover", hovered)
                                set_reduced_decoration(reduced, button)

                                def render():
                                    image = QImage(button.size() * scale, QImage.Format.Format_RGB32)
                                    image.setDevicePixelRatio(scale)
                                    image.fill(QColor(t.LEATHER_BASE))
                                    button.render(image)
                                    return image

                                inked = render()
                                with patch.object(button, "_paint_content"):
                                    background = render()
                                # Every changed pixel is in the text/icon footprint, including
                                # antialiased edges. Compare the intended ink to its local backing.
                                samples = {
                                    background.pixel(x, y)
                                    for y in range(inked.height()) for x in range(inked.width())
                                    if inked.pixel(x, y) != background.pixel(x, y)
                                }
                                self.assertTrue(samples)
                                contrast = min(t.contrast_ratio(ramp.foreground, QColor(rgb).name())
                                               for rgb in samples)
                                self.assertGreaterEqual(contrast, 4.5)
                                key = (scale, reduced, variant)
                                minima[key] = min(contrast, minima.get(key, float("inf")))
        for (scale, reduced, variant), contrast in minima.items():
            print(f"Enamel contrast {scale}x reduced={reduced} {variant}: {contrast:.3f}:1")

    def test_enamel_checked_state_remains_visible_on_hover_and_reduced_decoration(self):
        button = EnamelButton("Edit Encounter", variant="accent", icon_name="crossed-swords")
        button.resize(button.sizeHint())
        button.setCheckable(True)
        for reduced in (False, True):
            set_reduced_decoration(reduced, button)
            for hovered in (False, True):
                with self.subTest(reduced=reduced, hovered=hovered):
                    button.setProperty("showcaseHover", hovered)
                    button.setChecked(False)
                    unchecked = button.grab().toImage()
                    button.setChecked(True)
                    self.assertNotEqual(unchecked, button.grab().toImage())

    def test_enamel_cache_hits_evicts_and_clears(self):
        from ui.theme.widgets import _enamel_background

        clear_render_caches()
        button = EnamelButton("Play", variant="primary", icon_name="play")
        button.resize(100, 32)
        button.grab()
        info = _enamel_background.cache_info()
        self.assertEqual((info.hits, info.misses), (0, 1))
        button.grab()
        self.assertEqual(_enamel_background.cache_info().hits, 1)
        for i in range(info.maxsize):
            button.resize(101 + i, 32)
            button.grab()
        self.assertEqual(_enamel_background.cache_info().currsize, info.maxsize)
        button.resize(100, 32)
        button.grab()
        self.assertEqual(_enamel_background.cache_info().misses, info.maxsize + 2)
        clear_render_caches()
        self.assertEqual(_enamel_background.cache_info().currsize, 0)

    def test_standalone_cache_clears_on_app_quit_without_theme_install(self):
        clear_render_caches()
        self.assertFalse(leather_pebble_tile(96, 13, 1.0).isNull())
        self.assertFalse(svg_pixmap("save", 16, t.INK_ON_DARK, 1.0).isNull())
        button = EnamelButton("Play")
        button.resize(button.sizeHint())
        button.grab()
        QApplication.instance().aboutToQuit.emit()
        from ui.theme import icons as theme_icons, textures as theme_textures
        self.assertEqual(theme_textures._tile.cache_info().currsize, 0)
        self.assertEqual(theme_icons._svg_pixmap.cache_info().currsize, 0)
        from ui.theme.widgets import _enamel_background
        self.assertEqual(_enamel_background.cache_info().currsize, 0)

    def test_dialog_helpers_and_owned_combo_popup(self):
        combo = QComboBox()
        combo.addItems(["Citadel", "Gate"])
        self.layout.addWidget(combo)
        self.root.show()
        baseline_app_stylesheet = QApplication.instance().styleSheet()
        apply_v13_theme(self.root)
        combo.showPopup()
        QApplication.processEvents()
        self.assertIs(combo.view().window().property("_v13_themed"), True)
        combo.hidePopup()
        message = build_themed_message_box(self.root, "Reset?", "Clear the rolls?")
        self.assertIs(message.property("_v13_themed"), True)
        self.assertEqual(message.defaultButton(), message.button(QMessageBox.StandardButton.No))
        numeric = build_themed_input_dialog(self.root, "Count", "Tokens", minimum=2, maximum=9, value=3)
        self.assertIs(numeric.property("_v13_themed"), True)
        self.assertEqual((numeric.intMinimum(), numeric.intMaximum(), numeric.intValue()), (2, 9, 3))
        numeric.show()
        QApplication.processEvents()
        self.assertEqual(len(numeric.findChildren(StockControlGlyphs)), 1)
        self.assertTrue(numeric.findChild(StockControlGlyphs).isVisible())
        numeric.close()
        owned = QDialog(self.root)
        owned.show()
        outside = QDialog()
        outside.show()
        native = QFileDialog(self.root)
        QApplication.processEvents()
        self.assertIs(owned.property("_v13_themed"), True)
        self.assertIsNone(outside.property("_v13_themed"))
        self.assertIsNone(native.property("_v13_themed"))
        self.assertEqual(QApplication.instance().styleSheet(), baseline_app_stylesheet)

    def test_showcase_roll_editor_commits_valid_and_blank_values(self):
        showcase = Path(__file__).resolve().parent / "theme_showcase.py"
        delegate = runpy.run_path(str(showcase))["InitiativeRollDelegate"]
        table = QTableWidget(1, 1)
        table.setItemDelegate(delegate(table))
        row = QTableWidgetItem("18")
        table.setItem(0, 0, row)
        self.layout.addWidget(table)
        self.root.show()
        for value, expected in (("29", "29"), ("101", "29"), ("", ""), ("-100", "-100")):
            with self.subTest(value=value):
                table.editItem(row)
                QApplication.processEvents()
                editor = next(widget for widget in table.findChildren(QLineEdit) if widget.isVisible())
                editor.setText(value)
                QTest.keyClick(editor, Qt.Key.Key_Return)
                self.assertEqual(row.text(), expected)
                if value == "101":
                    self.assertTrue(editor.property("themeInvalid"))
                    self.assertTrue(editor.isVisible())
                    QTest.keyClick(editor, Qt.Key.Key_Escape)

    def test_timeline_seek_and_hidden_render(self):
        timeline = ThemedMiniTimeline()
        self.layout.addWidget(timeline)
        self.root.show()
        QApplication.processEvents()
        visible = timeline.grab().toImage()
        timeline.set_lane_hidden("Audio", True)
        self.assertNotEqual(visible, timeline.grab().toImage())
        seek = QSignalSpy(timeline.seekRequested)
        QTest.keyClick(timeline, Qt.Key.Key_Right)
        self.assertAlmostEqual(seek[0][0], .595)
        timeline.set_playhead(2)
        self.assertEqual(timeline.playhead, 1)

    def test_hidden_session_clip_keeps_text_contrast_inside_skip_range(self):
        from ui.dm_control_panel import MiniTimelinePreview

        preview = MiniTimelinePreview()
        preview.setFixedWidth(500)
        self.layout.addWidget(preview)
        preview.set_data(
            [{"id": "hidden", "track": "Image", "start_time": 3.0, "duration": 4.0,
              "effective_visible": False}],
            [{"start": 2.0, "end": 8.0}],
            playhead_time=20.0,
            selected_clip_id=None,
        )
        self.root.show()
        QApplication.processEvents()
        image = preview.grab().toImage()
        clip_rect, _ = preview._clip_rects[0]
        dpr = image.devicePixelRatio()
        colors = {
            image.pixelColor(x, y).name()
            for x in range(round((clip_rect.left() + 5) * dpr), round((clip_rect.right() - 5) * dpr))
            for y in range(round((clip_rect.top() + 5) * dpr), round((clip_rect.bottom() - 5) * dpr))
        }
        self.assertIn(t.TIMELINE_HIDDEN_FILL.lower(), colors)
        self.assertGreater(len(colors), 1)
        self.assertGreaterEqual(min(t.contrast_ratio(t.INK_ON_DARK, color) for color in colors), 7.0)


if __name__ == "__main__":
    unittest.main()

"""Offscreen tests for AssetBinWidget native layout preferences."""

import os
from pathlib import Path
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QCoreApplication, QEvent, QSettings, Qt
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtTest import QSignalSpy, QTest
from PyQt6.QtWidgets import QApplication, QListWidget, QMenu

from ui.asset_bin import ASSET_PATH_MIME_TYPE, AssetBinWidget, FAVORITE_ROLE

LAYOUT_LABELS = ("Large Cards", "Gallery", "Compact List")
CATEGORY_LABELS = ("Images", "Audio", "Tokens")


def _menu_label(text: str) -> str:
    return text.replace("&", "").strip()


def _find_submenu(parent_menu: QMenu, title: str) -> QMenu:
    available = []
    for action in parent_menu.actions():
        submenu = action.menu()
        if submenu is not None:
            label = _menu_label(action.text())
            available.append(label)
            if label == title:
                return submenu
    raise AssertionError(f"Submenu {title!r} not found in menu (available: {available})")


def _find_action(menu: QMenu, title: str):
    available = []
    for action in menu.actions():
        if action.menu() is None and not action.isSeparator():
            label = _menu_label(action.text())
            available.append(label)
            if label == title:
                return action
    raise AssertionError(f"Action {title!r} not found in menu (available: {available})")


def _checked_labels(menu: QMenu) -> list[str]:
    return [
        _menu_label(action.text())
        for action in menu.actions()
        if action.menu() is None and action.isCheckable() and action.isChecked()
    ]


class AssetBinLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.tmp_path = Path(self._tmpdir.name)
        self.ini_path = self.tmp_path / "asset_bin_layouts.ini"
        self.sample_assets = self._create_sample_assets()

    def _create_sample_assets(self) -> dict[str, list[str]]:
        images = []
        for idx, color in enumerate(("#7A2E2E", "#2E5A7A", "#3F6B3F"), start=1):
            path = self.tmp_path / f"scene_{idx}.png"
            image = QImage(64, 48, QImage.Format.Format_ARGB32)
            image.fill(QColor(color))
            self.assertTrue(image.save(str(path)))
            images.append(str(path))

        tokens = []
        for name, color in (("goblin", "#4B7A3B"), ("orc", "#7A4B2E"), ("dragon", "#7A1F2B")):
            path = self.tmp_path / f"{name}_(token).png"
            image = QImage(48, 48, QImage.Format.Format_ARGB32)
            image.fill(QColor(color))
            self.assertTrue(image.save(str(path)))
            tokens.append(str(path))

        audio = []
        for idx in range(1, 4):
            path = self.tmp_path / f"ambience_{idx}.wav"
            path.write_bytes(b"RIFF\x24\x00\x00\x00WAVEfmt ")
            audio.append(str(path))

        return {"images": images, "audio": audio, "tokens": tokens}

    def _make_widget(self, ini_path: Path | None = None) -> tuple[AssetBinWidget, QMenu, QSettings]:
        settings_path = ini_path or self.ini_path
        settings = QSettings(str(settings_path), QSettings.Format.IniFormat)
        widget = AssetBinWidget()
        view_menu = QMenu("View")

        def _cleanup():
            widget.close()
            widget.deleteLater()
            view_menu.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

        self.addCleanup(_cleanup)
        widget.install_layout_menu(view_menu, settings)
        return widget, view_menu, settings

    def _populate(self, widget: AssetBinWidget):
        widget.load_assets_from_data(self.sample_assets)
        self.assertEqual(widget.image_list_widget.count(), 3)
        self.assertEqual(widget.audio_list_widget.count(), 3)
        self.assertEqual(widget.token_list_widget.count(), 3)

    def _category_widget(self, widget: AssetBinWidget, category_label: str) -> QListWidget:
        return {
            "Images": widget.image_list_widget,
            "Audio": widget.audio_list_widget,
            "Tokens": widget.token_list_widget,
        }[category_label]

    def _category_submenu(self, view_menu: QMenu, category_label: str) -> QMenu:
        layout_menu = _find_submenu(view_menu, "Asset Bin Layout")
        return _find_submenu(layout_menu, category_label)

    def _show_category(self, widget: AssetBinWidget, category_label: str) -> QListWidget:
        list_widget = self._category_widget(widget, category_label)
        widget.resize(420, 560)
        widget.tab_widget.setCurrentWidget(list_widget)
        widget.show()
        QApplication.processEvents()
        return list_widget

    def test_filter_and_sort_preserve_campaign_and_drag_identity(self):
        widget, _, _ = self._make_widget()
        self._populate(widget)
        view = self._show_category(widget, "Images")
        changes = QSignalSpy(widget.assetsModified)
        view.selectAll()
        widget.search.setText(" SCENE_2 ")
        self.assertEqual(widget._selected_asset_paths("images"), self.sample_assets["images"][1:2])
        widget.sort_box.setCurrentText("Recent")
        self.assertEqual(view.item(0).text(), "scene_3.png")
        widget.search.clear()
        self.assertEqual(len(view.selectedItems()), 1)
        widget.categories.button(2).click()
        tokens = widget.token_list_widget
        self.assertIs(widget.tab_widget.currentWidget(), tokens)
        widget.sort_box.setCurrentText("Name")
        first = tokens.item(0)
        self.assertEqual(first.text(), "dragon_(token).png")
        payload = tokens.mimeData([first]).data(ASSET_PATH_MIME_TYPE)
        self.assertEqual(bytes(payload), os.fsencode(self.sample_assets["tokens"][2]))
        widget.sort_box.setCurrentText("Size")
        sizes = [os.path.getsize(tokens.item(n).data(Qt.ItemDataRole.UserRole)) for n in range(3)]
        self.assertEqual(sizes, sorted(sizes, reverse=True))
        self.assertEqual(widget.get_assets_data_for_save(), self.sample_assets)
        self.assertEqual(len(changes), 0)

    def test_stars_in_each_layout_and_reset_on_campaign_change(self):
        widget, _, _ = self._make_widget()
        self._populate(widget)
        for category in CATEGORY_LABELS:
            view = self._show_category(widget, category)
            for mode in ("compact", "gallery", "large"):
                view.set_asset_layout(mode)
                QApplication.processEvents()
                item = view.item(0)
                box = view.visualItemRect(item)
                point = box.topRight()
                point.setX(point.x() - 16)
                point.setY(point.y() + 15)
                QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=point)
                self.assertTrue(item.data(FAVORITE_ROLE))
                widget.starred.click()
                self.assertFalse(item.isHidden())
                self.assertTrue(view.item(1).isHidden())
                view.setCurrentItem(item)
                QTest.keyClick(view, Qt.Key.Key_F)
                self.assertTrue(widget.empty_results.isVisible())
                self.assertFalse(view.selectedItems())
                widget.starred.click()
                self.assertFalse(widget.empty_results.isVisible())
        view.toggle_favorites([view.item(0)])
        widget.search.setText("nothing")
        widget.starred.click()
        widget.load_assets_from_data(self.sample_assets)
        self.assertFalse(widget.starred.isChecked())
        self.assertFalse(widget.search.text())
        self.assertFalse(view.item(0).data(FAVORITE_ROLE))

    def _assert_single_column(self, list_widget: QListWidget):
        QApplication.processEvents()
        rects = [list_widget.visualItemRect(list_widget.item(i)) for i in range(3)]
        for idx, rect in enumerate(rects):
            self.assertFalse(rect.isEmpty(), f"Item {idx} visual rect should not be empty")
            self.assertGreater(rect.width(), 0)
            self.assertGreater(rect.height(), 0)
        self.assertEqual(rects[0].left(), rects[1].left())
        self.assertEqual(rects[1].left(), rects[2].left())
        self.assertLess(rects[0].top(), rects[1].top())
        self.assertLess(rects[1].top(), rects[2].top())

    def _assert_two_columns(self, list_widget: QListWidget):
        QApplication.processEvents()
        rects = [list_widget.visualItemRect(list_widget.item(i)) for i in range(3)]
        for idx, rect in enumerate(rects):
            self.assertFalse(rect.isEmpty(), f"Item {idx} visual rect should not be empty")
            self.assertGreater(rect.width(), 0)
            self.assertGreater(rect.height(), 0)
        self.assertEqual(rects[0].top(), rects[1].top())
        self.assertGreater(rects[1].left(), rects[0].left())
        self.assertGreater(rects[2].top(), rects[0].top())
        self.assertEqual(rects[2].left(), rects[0].left())

    def test_install_layout_menu_structure_and_defaults(self):
        widget, view_menu, _settings = self._make_widget()
        self._populate(widget)

        layout_menu = _find_submenu(view_menu, "Asset Bin Layout")
        for category in CATEGORY_LABELS:
            submenu = _find_submenu(layout_menu, category)
            for label in LAYOUT_LABELS:
                action = _find_action(submenu, label)
                self.assertTrue(action.isCheckable(), f"{category} > {label} should be checkable")

        self.assertEqual(_checked_labels(self._category_submenu(view_menu, "Images")), ["Gallery"])
        self.assertEqual(_checked_labels(self._category_submenu(view_menu, "Tokens")), ["Gallery"])
        self.assertEqual(_checked_labels(self._category_submenu(view_menu, "Audio")), ["Compact List"])

        self.assertEqual(widget.image_list_widget.viewMode(), QListWidget.ViewMode.IconMode)
        self.assertEqual(widget.token_list_widget.viewMode(), QListWidget.ViewMode.IconMode)
        self.assertEqual(widget.audio_list_widget.viewMode(), QListWidget.ViewMode.ListMode)

        self._assert_two_columns(self._show_category(widget, "Images"))
        self._assert_two_columns(self._show_category(widget, "Tokens"))
        self._assert_single_column(self._show_category(widget, "Audio"))

    def test_triggering_layout_actions_updates_modes_and_columns_when_visible(self):
        widget, view_menu, _settings = self._make_widget()
        self._populate(widget)

        for category in CATEGORY_LABELS:
            with self.subTest(category=category):
                submenu = self._category_submenu(view_menu, category)
                list_widget = self._show_category(widget, category)

                _find_action(submenu, "Gallery").trigger()
                QApplication.processEvents()
                self.assertEqual(_checked_labels(submenu), ["Gallery"])
                self.assertEqual(list_widget.viewMode(), QListWidget.ViewMode.IconMode)
                self._assert_two_columns(list_widget)
                gallery_width = list_widget.visualItemRect(list_widget.item(0)).width()

                _find_action(submenu, "Large Cards").trigger()
                QApplication.processEvents()
                self.assertEqual(_checked_labels(submenu), ["Large Cards"])
                self.assertEqual(list_widget.viewMode(), QListWidget.ViewMode.IconMode)
                self._assert_single_column(list_widget)
                large_width = list_widget.visualItemRect(list_widget.item(0)).width()
                self.assertGreater(large_width, gallery_width)

                _find_action(submenu, "Compact List").trigger()
                QApplication.processEvents()
                self.assertEqual(_checked_labels(submenu), ["Compact List"])
                self.assertEqual(list_widget.viewMode(), QListWidget.ViewMode.ListMode)
                self._assert_single_column(list_widget)

                _find_action(submenu, "Gallery").trigger()
                QApplication.processEvents()
                self.assertEqual(_checked_labels(submenu), ["Gallery"])
                self.assertEqual(list_widget.viewMode(), QListWidget.ViewMode.IconMode)
                self._assert_two_columns(list_widget)

    def test_independent_persistence_on_fresh_widget(self):
        widget1, view_menu1, settings1 = self._make_widget()
        _find_action(self._category_submenu(view_menu1, "Images"), "Large Cards").trigger()
        _find_action(self._category_submenu(view_menu1, "Audio"), "Gallery").trigger()
        _find_action(self._category_submenu(view_menu1, "Tokens"), "Compact List").trigger()
        settings1.sync()

        self.assertEqual(_checked_labels(self._category_submenu(view_menu1, "Images")), ["Large Cards"])
        self.assertEqual(_checked_labels(self._category_submenu(view_menu1, "Audio")), ["Gallery"])
        self.assertEqual(_checked_labels(self._category_submenu(view_menu1, "Tokens")), ["Compact List"])

        widget2, view_menu2, settings2 = self._make_widget()
        self._populate(widget2)

        self.assertEqual(_checked_labels(self._category_submenu(view_menu2, "Images")), ["Large Cards"])
        self.assertEqual(_checked_labels(self._category_submenu(view_menu2, "Audio")), ["Gallery"])
        self.assertEqual(_checked_labels(self._category_submenu(view_menu2, "Tokens")), ["Compact List"])

        self.assertEqual(widget2.image_list_widget.viewMode(), QListWidget.ViewMode.IconMode)
        self.assertEqual(widget2.audio_list_widget.viewMode(), QListWidget.ViewMode.IconMode)
        self.assertEqual(widget2.token_list_widget.viewMode(), QListWidget.ViewMode.ListMode)

        self._assert_single_column(self._show_category(widget2, "Images"))
        self._assert_two_columns(self._show_category(widget2, "Audio"))
        self._assert_single_column(self._show_category(widget2, "Tokens"))

        _find_action(self._category_submenu(view_menu2, "Audio"), "Large Cards").trigger()
        settings2.sync()

        widget3, view_menu3, _settings3 = self._make_widget()
        self.assertEqual(_checked_labels(self._category_submenu(view_menu3, "Images")), ["Large Cards"])
        self.assertEqual(_checked_labels(self._category_submenu(view_menu3, "Audio")), ["Large Cards"])
        self.assertEqual(_checked_labels(self._category_submenu(view_menu3, "Tokens")), ["Compact List"])
        self.assertEqual(widget3.audio_list_widget.viewMode(), QListWidget.ViewMode.IconMode)

    def test_selection_and_drag_remain_enabled_across_all_layouts(self):
        widget, view_menu, _settings = self._make_widget()
        self._populate(widget)

        for category in CATEGORY_LABELS:
            submenu = self._category_submenu(view_menu, category)
            list_widget = self._show_category(widget, category)
            for layout_label in LAYOUT_LABELS:
                with self.subTest(category=category, layout=layout_label):
                    _find_action(submenu, layout_label).trigger()
                    QApplication.processEvents()

                    self.assertTrue(list_widget.dragEnabled())
                    self.assertEqual(
                        list_widget.selectionMode(),
                        QListWidget.SelectionMode.ExtendedSelection,
                    )

                    list_widget.clearSelection()
                    first = list_widget.item(0)
                    second = list_widget.item(1)
                    first.setSelected(True)
                    second.setSelected(True)
                    self.assertEqual(len(list_widget.selectedItems()), 2)

                    mime = list_widget.mimeData([first])
                    self.assertTrue(mime.hasFormat(ASSET_PATH_MIME_TYPE))
                    expected_path = first.data(Qt.ItemDataRole.UserRole)
                    self.assertEqual(
                        bytes(mime.data(ASSET_PATH_MIME_TYPE)).decode("utf-8"),
                        expected_path,
                    )


if __name__ == "__main__":
    unittest.main()

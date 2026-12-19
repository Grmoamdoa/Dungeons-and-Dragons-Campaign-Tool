import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QScrollBar, QStyle, QStyleOptionSlider, QWidget

from ui.theme import apply_v13_theme


class EmberwoodTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_native_grip_bounds_and_drag(self):
        root = QWidget()
        self.addCleanup(root.deleteLater)
        root.resize(450, 450)
        for vertical in (False, True):
            bar = QScrollBar(Qt.Orientation.Vertical if vertical else Qt.Orientation.Horizontal, root)
            if vertical:
                bar.move(420, 0)
            apply_v13_theme(root)
            root.show()
            bar.show()
            for length, maximum, expected in ((400, 1, 132), (400, 9999, 92), (100, 1000, 65)):
                bar.resize(14, length) if vertical else bar.resize(length, 14)
                bar.setRange(0, maximum)
                bar.setValue(0)
                self.app.processEvents()
                option = QStyleOptionSlider()
                bar.initStyleOption(option)
                rect = bar.style().subControlRect(QStyle.ComplexControl.CC_ScrollBar, option,
                                                   QStyle.SubControl.SC_ScrollBarSlider, bar)
                self.assertEqual(rect.height() if vertical else rect.width(), expected)
                end = QPoint(7, length-1) if vertical else QPoint(length-1, 7)
                QTest.mousePress(bar, Qt.MouseButton.LeftButton, pos=rect.center())
                QTest.mouseMove(bar, end)
                QTest.mouseRelease(bar, Qt.MouseButton.LeftButton, pos=end)
                self.assertEqual(bar.value(), maximum)

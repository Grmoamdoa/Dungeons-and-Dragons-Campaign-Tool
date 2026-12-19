"""In-app User Manual dialog."""

from PyQt6.QtGui import QTextCursor
from PyQt6.QtWidgets import QDialog, QHBoxLayout, QTextBrowser, QVBoxLayout

from .theme import EnamelButton, LeatherFrame, ParchmentCard, apply_v13_theme
from .theme.tokens import CONTROL_GAP
from .user_manual_content import USER_MANUAL_MARKDOWN
from .window_geometry import install_dialog_geometry_persistence


_QUICK_JUMPS = (
    ("Quick Start", "2) Quick Start Workflow"),
    ("Live Combat", "9) DM Live Control Panel (Presentation-Time Runtime Controls)"),
    ("Shortcuts", "8) Hotkey Settings"),
    ("Troubleshooting", "14) Common Troubleshooting"),
)


class UserManualDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("User Manual")
        self.setMinimumSize(700, 520)
        self.resize(900, 700)
        install_dialog_geometry_persistence(self, "user_manual")

        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        shell = LeatherFrame(self)
        outer_layout.addWidget(shell)
        layout = QVBoxLayout(shell)
        layout.setSpacing(CONTROL_GAP)
        card = ParchmentCard("User Manual", shell)
        layout.addWidget(card, 1)

        jumps = QHBoxLayout()
        jumps.setSpacing(CONTROL_GAP)
        for label, heading in _QUICK_JUMPS:
            button = EnamelButton(label, compact=True, variant="secondary")
            button.clicked.connect(lambda checked=False, target=heading: self._jump_to_section(target))
            jumps.addWidget(button)
        jumps.addStretch(1)
        card.content_layout.addLayout(jumps)

        self.manual_browser = QTextBrowser(card)
        self.manual_browser.setAccessibleName("User Manual")
        self.manual_browser.setOpenExternalLinks(False)
        self.manual_browser.setReadOnly(True)
        self.manual_browser.setProperty("themeReadingPane", True)
        set_markdown = getattr(self.manual_browser, "setMarkdown", None)
        if callable(set_markdown):
            set_markdown(USER_MANUAL_MARKDOWN)
        else:
            self.manual_browser.setPlainText(USER_MANUAL_MARKDOWN)
        self.manual_browser.document().setDocumentMargin(CONTROL_GAP)
        self.manual_browser.moveCursor(QTextCursor.MoveOperation.Start)
        card.content_layout.addWidget(self.manual_browser, 1)
        self.manual_browser.setFocus()

        footer = QHBoxLayout()
        footer.addStretch(1)
        close_button = EnamelButton("Close", variant="secondary")
        close_button.clicked.connect(self.reject)
        footer.addWidget(close_button)
        layout.addLayout(footer)
        apply_v13_theme(self, "mixed")

    def _jump_to_section(self, heading: str) -> None:
        browser = self.manual_browser
        block = browser.document().begin()
        while block.isValid():
            if block.text().lstrip("# ") == heading:
                cursor = QTextCursor(block)
                browser.setTextCursor(cursor)
                scroll = browser.verticalScrollBar()
                scroll.setValue(scroll.value() + browser.cursorRect(cursor).top())
                browser.setFocus()
                return
            block = block.next()

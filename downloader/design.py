"""Shared Apple + Linear shell, navigation and link controls."""

from PySide6.QtCore import QVariantAnimation, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QRadialGradient
from PySide6.QtWidgets import QHBoxLayout, QLayout, QScrollArea, QLabel, QPushButton, QVBoxLayout, QWidget

from downloader.icons import sidebar_icon

ACCENTS = {"YouTube": "#ff4959", "TikTok": "#25e5df", "Instagram": "#f15daf",
           "SoundCloud": "#ff792f", "Twitch": "#aa79ff", "Главная": "#8b5cf6"}

STYLE = """
QWidget#shell, QDialog#settingsDialog { background: #111113; }
QWidget#sidebar { background: #18181b; border-right: 1px solid #303034; }
QWidget#header { border-bottom: 1px solid #29292e; }
QLabel, QCheckBox { color: #fafafa; font-size: 13px; }
QLabel#brand { font-size: 18px; font-weight: 700; }
QLabel#section { color: #909098; font-size: 11px; font-weight: 600; padding-left: 11px; }
QLabel#previewTitle { font-size: 18px; font-weight: 600; }
QLabel#heading { font-size: 26px; font-weight: 700; }
QLabel#muted { color: #a1a1aa; }
QWidget#previewCard, QWidget#linkComposer, QWidget#libraryRow {
    background: #222225; border: 1px solid #35353b; border-radius: 16px;
}
QWidget#linkComposer { border-color: #44444c; }
QLabel#videoCover, QLabel#instagramImage { background: #111113; border-radius: 10px; }
QLabel#instagramImage:focus { border: 1px solid #f15daf; }
QLineEdit, QComboBox, QPlainTextEdit, QMenu, QComboBox QAbstractItemView {
    background: #222225; color: #fafafa; border: 1px solid #39393f;
    border-radius: 8px; padding: 8px; selection-background-color: #6542ae;
}
QLineEdit:focus, QComboBox:focus { border-color: #a78bfa; }
QLineEdit#linkInput { background: transparent; border: none; padding: 4px; min-height: 30px;
    font-size: 15px; placeholder-text-color: #a1a1aa; }
QPushButton { color: #ededf1; background: #303034; border: 1px solid #414147;
    font-size: 13px; border-radius: 9px; padding: 8px 11px; }
QPushButton:hover, QMenu::item:selected { background: #404047; }
QPushButton:disabled { color: #85858d; background: #29292d; }
QPushButton#navigation, QPushButton#utility {
    background: transparent; border: 1px solid transparent; padding: 9px; color: #d4d4db;
}
QPushButton#navigation { text-align: left; font-size: 14px; }
QPushButton#navigation:hover, QPushButton#utility:hover { background: #27272c; }
QPushButton#navigation:checked, QPushButton#utility:checked, QPushButton#qualityOption:checked {
    background: #33284d; color: #ede6ff; border-color: #514073;
}
QPushButton#qualityOption { background: #1b1b1e; padding: 6px 9px; }
QPushButton#qualityOption:hover, QPushButton:focus { border-color: #966dfa; }
QPushButton#primary { background: #8b5cf6; color: white; font-weight: 600; border: none; padding: 10px 16px; }
QPushButton#primary:hover { background: #9c74fb; }
QPushButton#primary:disabled { background: #50426a; }
QPushButton#carouselArrow { border-radius: 16px; padding: 0; min-width: 32px; min-height: 32px; font-size: 20px; }
QProgressBar { background: #252529; color: white; border: none; border-radius: 6px; min-height: 18px; text-align: center; }
QProgressBar::chunk { background: #7951db; border-radius: 6px; }
QPlainTextEdit { font-family: monospace; font-size: 12px; }
QScrollBar:vertical { width: 7px; background: transparent; }
QScrollBar::handle:vertical { background: #45454e; border-radius: 3px; min-height: 28px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollArea { background: transparent; border: none; }
"""


class Workspace(QWidget):
    def __init__(self):
        super().__init__()
        self.accent = QColor(ACCENTS["Главная"])
        self.animation = QVariantAnimation(self)
        self.animation.setDuration(320)
        self.animation.valueChanged.connect(self._tint)

    def set_accent(self, name):
        self.animation.stop()
        self.animation.setStartValue(self.accent)
        self.animation.setEndValue(QColor(ACCENTS.get(name, "#8b5cf6")))
        self.animation.start()

    def _tint(self, color):
        self.accent = color
        self.update()


    def paintEvent(self, event):
        painter = QPainter(self)
        glow = QRadialGradient(self.width() / 2, self.height() * .42, self.width() * .57)
        color = QColor(self.accent)
        color.setAlpha(38)
        glow.setColorAt(0, color)
        color.setAlpha(0)
        glow.setColorAt(1, color)
        painter.fillRect(self.rect(), glow)


def icon_button(name, hint):
    button = QPushButton()
    button.setObjectName("utility")
    button.setIcon(sidebar_icon(name))
    button.setIconSize(QSize(18, 18))
    button.setAccessibleName(hint)
    button.setToolTip(hint)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


def link_row(field, inspect):
    row = QHBoxLayout()
    icon = QLabel()
    icon.setPixmap(sidebar_icon("link").pixmap(20, 20))
    row.addWidget(icon)
    row.addWidget(field, 1)
    inspect.setAccessibleName("Предпросмотр")
    inspect.setToolTip("Предпросмотр")
    inspect.setText("")
    inspect.setIcon(sidebar_icon("arrow"))
    inspect.setIconSize(QSize(20, 20))
    inspect.setFixedSize(38, 38)
    inspect.setObjectName("primary")
    inspect.setStyleSheet("QPushButton#primary { padding: 0; border-radius: 12px; }")
    row.addWidget(inspect)
    return row


class Welcome(QWidget):
    def __init__(self, name, title, caption):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.addStretch()
        self.mark = QLabel()
        self.heading = QLabel()
        self.heading.setObjectName("heading")
        self.set_title(name, title)
        note = QLabel(caption)
        note.setObjectName("muted")
        note.setWordWrap(True)
        for label in (self.mark, self.heading, note):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(label)
        layout.addStretch()

    def set_title(self, name, title):
        self.mark.setPixmap(sidebar_icon(name).pixmap(64, 64))
        self.heading.setText(title)



def media_area(page):
    """Keep the link field pinned while tall previews can scroll."""
    outer = QVBoxLayout(page)
    outer.setContentsMargins(24, 0, 24, 20)
    outer.setSpacing(10)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    body = QWidget()
    layout = QVBoxLayout(body)
    layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
    layout.setContentsMargins(0, 14, 0, 8)
    layout.setSpacing(14)
    scroll.setWidget(body)
    body.setAutoFillBackground(False)
    outer.addWidget(scroll, 1)
    return layout

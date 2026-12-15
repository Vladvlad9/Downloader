"""Shared Apple + Linear shell, navigation and link controls."""

from string import Template
from typing import NamedTuple

from PySide6.QtCore import QVariantAnimation, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QRadialGradient
from PySide6.QtWidgets import QHBoxLayout, QLayout, QScrollArea, QLabel, QPushButton, QVBoxLayout, QWidget

from downloader.icons import sidebar_icon

ACCENTS = {"YouTube": "#ff4959", "TikTok": "#25e5df", "Instagram": "#f15daf",
           "SoundCloud": "#ff792f", "Twitch": "#aa79ff"}

class Theme(NamedTuple):
    base: str
    side: str
    line: str
    divider: str
    card: str
    border: str
    selected: str
    outline: str
    accent: str
    light: str
    deep: str
    text: str

    def stylesheet(self):
        return _STYLE.substitute(self._asdict(), hover=QColor(self.accent).lighter(112).name())


DEFAULT_THEME = "Purple"
THEMES = {
    "Graphite": Theme("#151618", "#1e2023", "#35383d", "#303338", "#282b30", "#51555c",
                      "#35393f", "#545a63", "#747e8c", "#dce1e8", "#606977", "#ffffff"),
    "Midnight": Theme("#070d1d", "#0e162a", "#222f4a", "#1c2842", "#141f37", "#31466e",
                      "#192f57", "#345797", "#387af7", "#8ac9ff", "#2551eb", "#e2efff"),
    "Ocean": Theme("#071a20", "#0d242b", "#193d45", "#14373e", "#123039", "#27535c",
                   "#124147", "#217079", "#069e99", "#65fbe1", "#00839c", "#d5fff9"),
    "Purple": Theme("#150e20", "#20162e", "#3d2c53", "#332543", "#2b1d3e", "#553972",
                    "#422865", "#70429a", "#9451ee", "#e6a3ff", "#7822de", "#f4eaff"),
}

_STYLE = Template("""
QWidget#shell, QDialog#settingsDialog { background: $base; }
QWidget#sidebar { background: $side; border-right: 1px solid $line; }
QWidget#header { border-bottom: 1px solid $divider; }
QLabel, QCheckBox { color: #fafafa; font-size: 13px; }
QLabel#brand { font-size: 18px; font-weight: 700; }
QLabel#section { color: #909098; font-size: 11px; font-weight: 600; padding-left: 11px; }
QLabel#previewTitle { font-size: 18px; font-weight: 600; }
QLabel#heading { font-size: 26px; font-weight: 700; }
QLabel#muted { color: #a1a1aa; }
QWidget#previewCard, QWidget#linkComposer, QWidget#libraryRow {
    background: $card; border: 1px solid #35353b; border-radius: 16px;
}
QWidget#linkComposer { border-color: $border; }
QLabel#videoCover, QLabel#instagramImage { background: $base; border-radius: 10px; }
QLabel#instagramImage:focus { border: 1px solid #f15daf; }
QLineEdit, QComboBox, QPlainTextEdit, QMenu, QComboBox QAbstractItemView {
    background: $card; color: #fafafa; border: 1px solid $line;
    border-radius: 8px; padding: 8px; selection-background-color: $outline;
}
QLineEdit:focus, QComboBox:focus { border-color: $light; }
QLineEdit#linkInput { background: transparent; border: none; padding: 4px; min-height: 30px;
    font-size: 15px; placeholder-text-color: #a1a1aa; }
QPushButton { color: #ededf1; background: $line; border: 1px solid $line;
    font-size: 13px; border-radius: 9px; padding: 8px 11px; }
QPushButton:hover, QMenu::item:selected { background: $selected; }
QPushButton:disabled { color: #85858d; background: $divider; }
QPushButton#navigation, QPushButton#utility {
    background: transparent; border: 1px solid transparent; padding: 9px; color: #d4d4db;
}
QPushButton#navigation { text-align: left; font-size: 14px; }
QPushButton#navigation:hover, QPushButton#utility:hover { background: $selected; }
QPushButton#navigation:checked, QPushButton#utility:checked, QPushButton#qualityOption:checked {
    background: $selected; color: $text; border-color: $outline;
}
QPushButton#qualityOption { background: $side; padding: 6px 9px; }
QPushButton#qualityOption:hover, QPushButton:focus { border-color: $light; }
QPushButton#primary { background: $accent; color: white; font-weight: 600; border: none; padding: 10px 16px; }
QPushButton#primary:hover { background: $hover; }
QPushButton#primary:disabled { background: $selected; }
QPushButton#carouselArrow { border-radius: 16px; padding: 0; min-width: 32px; min-height: 32px; font-size: 20px; }
QProgressBar { background: $divider; color: white; border: none; border-radius: 6px; min-height: 18px; text-align: center; }
QProgressBar::chunk { background: $accent; border-radius: 6px; }
QPlainTextEdit { font-family: monospace; font-size: 12px; }
QScrollBar:vertical { width: 7px; background: transparent; }
QScrollBar::handle:vertical { background: $border; border-radius: 3px; min-height: 28px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QWidget#photoStage { background: $side; border: 1px dashed $outline; border-radius: 16px; }
QScrollArea { background: transparent; border: none; }
""")


class Workspace(QWidget):
    def __init__(self):
        super().__init__()
        self.theme_accent = THEMES[DEFAULT_THEME].accent
        self.accent = QColor(self.theme_accent)
        self.animation = QVariantAnimation(self)
        self.animation.setDuration(320)
        self.animation.valueChanged.connect(self._tint)

    def set_accent(self, name):
        self.animation.stop()
        self.animation.setStartValue(self.accent)
        self.animation.setEndValue(QColor(ACCENTS.get(name, self.theme_accent)))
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

"""Small vector marks for the sidebar."""

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer


MARKS = {
    "TikTok": (
        '<path d="M14 4v11a4 4 0 1 1-4-4M14 4c0 3 2 5 5 5" '
        'fill="none" stroke="#25f4ee" stroke-width="3" stroke-linecap="round" transform="translate(-1 1)"/>'
        '<path d="M14 4v11a4 4 0 1 1-4-4M14 4c0 3 2 5 5 5" '
        'fill="none" stroke="#fe527a" stroke-width="3" stroke-linecap="round" transform="translate(1 1)"/>'
        '<path d="M14 4v11a4 4 0 1 1-4-4M14 4c0 3 2 5 5 5" '
        'fill="none" stroke="white" stroke-width="3" stroke-linecap="round"/>'
    ),
    "Twitch": '<path d="M4 3h17v12l-5 5h-4l-3 3v-3H4z" fill="#a970ff"/>'
              '<path d="M7 5h12v9l-4 4h-3l-2 2v-2H7z" fill="#211634"/>'
              '<path d="M11 8v5m4-5v5" stroke="white" stroke-width="2"/>',
    "SoundCloud": '<path d="M10 15a4.5 4.5 0 0 1 8-4 3.5 3.5 0 1 1 2 6.4H10z" fill="#ff7638"/>'
                  '<path d="M2 14v2m2-4v5m2-6v6m2-7v7" stroke="#ff7638" stroke-linecap="round"/>',
    "YouTube": '<rect x="1" y="4" width="22" height="16" rx="5" fill="#ff303f"/>'
               '<path d="M10 8v8l6-4z" fill="white"/>',
    "Instagram": '<defs><linearGradient id="ig" x2="1" y2="1">'
                 '<stop stop-color="#f9aa45"/><stop offset="1" stop-color="#a330cb"/>'
                 '</linearGradient></defs><rect x="2" y="2" width="20" height="20" rx="6" fill="url(#ig)"/>'
                 '<rect x="6" y="6" width="12" height="12" rx="3" fill="none" stroke="white" stroke-width="1.5"/>'
                 '<circle cx="12" cy="12" r="3" fill="none" stroke="white" stroke-width="1.5"/>'
                 '<circle cx="15.7" cy="8.5" r="1" fill="white"/>',
    "Настройки": '<circle cx="12" cy="12" r="7" fill="none" stroke="#c1b6ff" stroke-width="2" '
                 'stroke-dasharray="3 2"/><circle cx="12" cy="12" r="3" fill="none" stroke="#c1b6ff" stroke-width="2"/>',
}


for name, path in {
    "Главная": "M3 10L12 3 21 10V21H15V14H9V21H3Z",
    "История": "M3 10A9 9 0 1 1 4 17M3 4V10H9M12 7V12L16 14",
    "Избранное": "M12 21L3 12C-2 4 8 0 12 7C16 0 26 4 21 12Z",
    "AI Улучшение": "M10 4Q11 12 19 13Q11 14 10 22Q9 14 1 13Q9 12 10 4ZM19 2V8M16 5H22",
    "Удаление фона": "M3 8V3H8M16 3H21V8M21 16V21H16M8 21H3V16M7 17L11 7L17 17Z",
    "Конвертер": "M3 7H21L16 2M21 17H3L8 22",
    "Фоторедактор": "M3 3H21V21H3ZM3 17L9 11L13 15L16 12L21 17M15 7H16V8H15Z",
    "Видеоредактор": "M9 7a3 3 0 1 1-6 0a3 3 0 1 1 6 0M9 17a3 3 0 1 1-6 0a3 3 0 1 1 6 0M8 9L21 20M8 15L21 4",
    "panel": "M3 4H21V20H3ZM9 4V20",
    "link": "M10 14L14 10M8 10L5 13A4 4 0 0 0 11 19L14 16M10 8L13 5A4 4 0 0 1 19 11L16 14",
    "arrow": "M12 20V4M5 11L12 4L19 11",
}.items():
    MARKS[name] = (f'<path d="{path}" fill="none" stroke="#dedee7" stroke-width="1.8" '
                   'stroke-linecap="round" stroke-linejoin="round"/>')

MARKS["Downloader"] = (
    '<defs><linearGradient id="a" x2="1" y2="1"><stop stop-color="#bf9aff"/>'
    '<stop offset="1" stop-color="#6936e6"/></linearGradient></defs>'
    '<rect x="1" y="1" width="22" height="22" rx="7" fill="url(#a)"/>'
    '<path d="M12 5V15M7.5 10.5L12 15L16.5 10.5M7 18H17" fill="none" '
    'stroke="white" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
)


def sidebar_icon(name: str, *, gradient=None) -> QIcon:
    mark = MARKS[name]
    if gradient:
        light, deep = gradient
        mark = mark.replace("#bf9aff", light).replace("#6936e6", deep).replace("#c1b6ff", light)
    source = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{mark}</svg>'
    renderer = QSvgRenderer(QByteArray(source.encode()))
    pixmap = QPixmap(144, 144)
    pixmap.setDevicePixelRatio(6)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter, QRectF(0, 0, 24, 24))
    painter.end()
    return QIcon(pixmap)

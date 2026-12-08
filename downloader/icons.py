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


def sidebar_icon(name: str) -> QIcon:
    source = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{MARKS[name]}</svg>'
    renderer = QSvgRenderer(QByteArray(source.encode()))
    pixmap = QPixmap(48, 48)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter, QRectF(0, 0, 24, 24))
    painter.end()
    return QIcon(pixmap)

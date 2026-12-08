"""Interactive time range and playhead for the clip editor."""

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget


class TrimTimeline(QWidget):
    seek_requested = Signal(int)
    range_changed = Signal(int, int)

    def __init__(self):
        super().__init__()
        self.duration = self.start = self.end = self.position = 0
        self._drag = None
        self.setFixedHeight(58)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Шкала обрезки клипа")
        self.setToolTip("Перетащи края выделения. Щёлкни по шкале, чтобы перемотать видео.")

    def set_duration(self, duration):
        self.duration = max(0, duration)
        self.start, self.end = 0, self.duration
        self.set_position(self.position)
        self.range_changed.emit(self.start, self.end)

    def set_position(self, position):
        self.position = max(0, min(self.duration, position))
        self.update()

    def _x(self, timestamp):
        return 17 + max(1, self.width() - 34) * timestamp / max(1, self.duration)

    def _time(self, x):
        time = round((x - 17) / max(1, self.width() - 34) * self.duration)
        return max(0, min(self.duration, time))

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        left, right = self._x(0), self._x(self.duration)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#30263e"))
        painter.drawRoundedRect(QRectF(left - 8, 11, max(16, right - left + 16), 36), 7, 7)
        if not self.duration:
            return

        painter.setPen(QPen(QColor("#443751")))
        for index in range(1, 40):
            x = left + (right - left) * index / 40
            painter.drawLine(int(x), 14, int(x), 44)

        start, end = self._x(self.start), self._x(self.end)
        accent = QColor("#b38bec")
        painter.setPen(QPen(accent, 2))
        painter.setBrush(QColor(160, 105, 210, 45))
        painter.drawRoundedRect(QRectF(start, 11, max(1, end - start), 36), 4, 4)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(accent)
        painter.drawRoundedRect(QRectF(start - 12, 8, 13, 42), 4, 4)
        painter.drawRoundedRect(QRectF(end - 1, 8, 13, 42), 4, 4)
        painter.setPen(QPen(QColor("#462861"), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for x in (start - 6, end + 5):
            painter.drawLine(int(x), 24, int(x), 34)
        painter.setPen(QPen(QColor("#ffffff"), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        x = int(self._x(self.position))
        painter.drawLine(x, 4, x, 54)

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or not self.duration:
            return super().mousePressEvent(event)
        x = event.position().x()
        start, end = self._x(self.start), self._x(self.end)
        if start - 14 <= x < start + 3 and abs(x - start) <= abs(x - end):
            self._drag = "start"
            self._grab_offset = x - start
        elif end - 3 < x <= end + 14:
            self._drag = "end"
            self._grab_offset = x - end
        else:
            self._drag = "playhead"
            self._grab_offset = 0
            self._move_to(self._time(x))
        event.accept()

    def mouseMoveEvent(self, event):
        if self._drag is None:
            return super().mouseMoveEvent(event)
        self._move_to(self._time(event.position().x() - self._grab_offset))
        event.accept()

    def mouseReleaseEvent(self, event):
        if self._drag is not None and event.button() == Qt.MouseButton.LeftButton:
            self._move_to(self._time(event.position().x() - self._grab_offset))
            self._drag = None
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _move_to(self, timestamp):
        minimum = min(100, self.duration)
        if self._drag == "start":
            self.start = min(timestamp, self.end - minimum)
            timestamp = self.start
        elif self._drag == "end":
            self.end = max(timestamp, self.start + minimum)
            timestamp = self.end
        if self._drag != "playhead":
            self.range_changed.emit(self.start, self.end)
        self.set_position(timestamp)
        self.seek_requested.emit(timestamp)

    def keyPressEvent(self, event):
        if not self.duration or event.key() not in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            return super().keyPressEvent(event)
        delta = -100 if event.key() == Qt.Key.Key_Left else 100
        modifiers = event.modifiers()
        if modifiers & Qt.KeyboardModifier.ShiftModifier:
            self._drag, base = "start", self.start
        elif modifiers & Qt.KeyboardModifier.AltModifier:
            self._drag, base = "end", self.end
        else:
            self._drag, base = "playhead", self.position
        self._move_to(max(0, min(self.duration, base + delta)))
        self._drag = None
        event.accept()

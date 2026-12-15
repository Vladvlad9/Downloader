"""Photo comparison at fit or one output pixel per physical display pixel."""

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QDialog, QHBoxLayout, QPushButton, QVBoxLayout, QWidget


class Comparison(QWidget):
    def __init__(self):
        super().__init__()
        self.accent = "#8b5cf6"
        self.before = QImage()
        self.after = QImage()
        self.split = .5
        self.actual = False
        self.offset = QPointF()
        self.drag = None
        self.setMouseTracking(True)
        self.setMinimumHeight(110)

    def set_result(self, image):
        self.after = image
        self.offset = QPointF()
        self.split = .5
        self.update()

    def zoom(self, actual):
        self.actual = actual
        self.offset = QPointF()
        self.update()

    def bounds(self):
        image = self.before if self.after.isNull() else self.after
        size = QSizeF(image.size())
        if self.actual:
            size /= self.devicePixelRatioF()
        else:
            size.scale(QSizeF(self.size()), Qt.AspectRatioMode.KeepAspectRatio)
        dx = max(0, (size.width() - self.width()) / 2)
        dy = max(0, (size.height() - self.height()) / 2)
        self.offset = QPointF(max(-dx, min(dx, self.offset.x())), max(-dy, min(dy, self.offset.y())))
        rect = QRectF(QPointF(), size)
        rect.moveCenter(QRectF(self.rect()).center() + self.offset)
        return rect

    def divider(self, rect):
        visible = rect.intersected(QRectF(self.rect()))
        return visible.x() + self.split * visible.width()

    def paintEvent(self, event):
        rect = self.bounds()
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawImage(rect, self.before)
            if self.after.isNull():
                return
            x = self.divider(rect)
            painter.setClipRect(QRectF(x, 0, self.width(), self.height()))
            painter.fillRect(rect, QColor("#25232e"))
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, not self.actual)
            painter.drawImage(rect, self.after)
            painter.setClipping(False)
            painter.fillRect(QRectF(x - 1, rect.top(), 2, rect.height()), QColor("white"))
            painter.setBrush(QColor(self.accent))
            painter.setPen(Qt.GlobalColor.white)
            handle = QRectF(x - 17, self.height() / 2 - 12, 34, 24)
            painter.drawRoundedRect(handle, 12, 12)
            painter.drawText(handle, Qt.AlignmentFlag.AlignCenter, "‹ ›")

    def near_divider(self, pos):
        return not self.after.isNull() and abs(pos.x() - self.divider(self.bounds())) <= 18

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.anchor = event.position() - self.offset
            self.drag = "pan" if self.actual and not self.near_divider(event.position()) else "split"
            self.mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self.drag = None

    def mouseMoveEvent(self, event):
        pos = event.position()
        if self.drag == "pan":
            self.offset = pos - self.anchor
        elif self.drag == "split" and not self.after.isNull():
            visible = self.bounds().intersected(QRectF(self.rect()))
            self.split = max(0, min(1, (pos.x() - visible.x()) / max(1, visible.width())))
        self.setCursor(Qt.CursorShape.SplitHCursor if self.near_divider(pos) else
                       Qt.CursorShape.OpenHandCursor if self.actual else Qt.CursorShape.ArrowCursor)
        if self.drag:
            self.update()

    def fullscreen(self, zoom_button):
        dialog = QDialog(self.window())
        dialog.setObjectName("settingsDialog")
        dialog.setWindowTitle("Просмотр фото")
        layout = QVBoxLayout(dialog)
        view = Comparison()
        view.accent = self.accent
        view.before, view.after = self.before, self.after
        view.split, view.actual, view.offset = self.split, self.actual, self.offset
        layout.addWidget(view, 1)
        controls = QHBoxLayout()
        zoom = zoom_control(view)
        controls.addStretch()
        controls.addWidget(zoom)
        close = QPushButton("Закрыть · Esc")
        close.clicked.connect(dialog.accept)
        controls.addWidget(close)
        controls.addStretch()
        layout.addLayout(controls)
        dialog.setWindowState(Qt.WindowState.WindowFullScreen)
        dialog.exec()
        zoom_button.setChecked(view.actual)
        self.split, self.offset = view.split, view.offset
        self.update()
        dialog.deleteLater()


def zoom_control(view):
    zoom = QPushButton("100%")
    zoom.setCheckable(True)
    zoom.setObjectName("qualityOption")
    zoom.setChecked(view.actual)
    zoom.setToolTip("Масштаб результата 1:1. Перетаскивайте фото для перемещения.")
    zoom.toggled.connect(view.zoom)
    zoom.toggled.connect(lambda checked: zoom.setText("Вписать" if checked else "100%"))
    if view.actual:
        zoom.setText("Вписать")
    return zoom

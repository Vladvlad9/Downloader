"""Trim and reframe a downloaded clip without modifying its source."""

import tempfile
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QPointF, QProcess, QRectF, QSizeF, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QGraphicsVideoItem
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QFrame, QGraphicsItem, QGraphicsScene,
    QGraphicsView, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget,
)


from downloader.trim_timeline import TrimTimeline


@dataclass
class Layer:
    output_height: int
    zoom: int
    x: float = 0.5
    y: float = 0.5

    @property
    def aspect(self) -> float:
        return 720 / self.output_height

    def max_width(self, width, height):
        return min(width, height * self.aspect)

    def rect(self, width: int, height: int) -> tuple[int, int, int, int]:
        w = max(2, int(self.max_width(width, height) * self.zoom / 100) // 2 * 2)
        h = max(2, min(height, round(w / self.aspect)) // 2 * 2)
        return int((width - w) * self.x) // 2 * 2, int((height - h) * self.y) // 2 * 2, w, h


def crop_rect(width: int, height: int, anchor: int) -> tuple[int, int, int, int]:
    scale = min(width // 18, height // 32)
    crop_width, crop_height = 18 * scale, 32 * scale
    x = ((width - crop_width) * anchor // 100) // 2 * 2
    y = ((height - crop_height) * anchor // 100) // 2 * 2
    return x, y, crop_width, crop_height


def export_arguments(source, destination, start, end, crop, anchor, *, layers=None):
    if start < 0 or end <= start:
        raise ValueError("Конец отрывка должен быть позже начала.")
    arguments = [
        "-nostdin", "-hide_banner", "-loglevel", "error", "-n",
        "-ss", f"{start:.3f}", "-i", str(source), "-t", f"{end - start:.3f}",
    ]
    if layers:
        filters = ["[0:v]split=2[camera][game]"]
        for name, (x, y, width, height), output_height in layers:
            filters.append(
                f"[{name}]crop={width}:{height}:{x}:{y},scale=720:{output_height},setsar=1[{name}_out]"
            )
        filters.append("[camera_out][game_out]vstack=inputs=2[vertical]")
        arguments += ["-filter_complex_threads", "1", "-filter_complex", ";".join(filters),
                      "-map", "[vertical]"]
    else:
        arguments += ["-map", "0:v:0"]
    arguments += ["-map", "0:a:0?"]
    if crop and not layers:
        factor = anchor / 100
        arguments += [
            "-vf",
            "crop=w='18*floor(min(iw/18,ih/32))':h='32*floor(min(iw/18,ih/32))'"
            f":x='2*floor((iw-ow)*{factor:.2f}/2)':y='2*floor((ih-oh)*{factor:.2f}/2)',setsar=1",
        ]
    # Lossless H.264 keeps an exact trim possible without quantizing the edited frames.
    return arguments + ["-c:v", "libx264", "-crf", "0", "-c:a", "copy",
                        "-movflags", "+faststart", str(destination)]


class ClipPreview(QGraphicsView):
    crop_moved = Signal(int)
    layer_moved = Signal(int, float, float)
    layer_resized = Signal(int, int, float, float)
    layer_selected = Signal(int)

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(260)
        self.setBackgroundBrush(QColor("#111018"))
        self.canvas = QGraphicsScene(self)
        self.setScene(self.canvas)
        self.video = QGraphicsVideoItem()
        self.canvas.addItem(self.video)
        pen = QPen(QColor("#c79cff"), 2)
        pen.setCosmetic(True)
        self.guide = self.canvas.addRect(QRectF(), pen)
        self.guide.setZValue(1)
        self.guide.hide()
        self.video.nativeSizeChanged.connect(self._layout_frame)
        self._drag_origin = None
        self._anchor = 50
        self.layer_guides = []
        self.layer_handles = []
        self._layers = None
        self._layer_drag = None
        self._layer_resize = None
        self._active_layer = 0
        for color in ("#ffae79", "#75e1d6"):
            pen = QPen(QColor(color), 2)
            pen.setCosmetic(True)
            guide = self.canvas.addRect(QRectF(), pen)
            guide.hide()
            self.layer_guides.append(guide)
            handles = []
            for _ in range(4):
                handle = self.canvas.addRect(-4, -4, 8, 8, pen, QColor(color))
                handle.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
                handle.hide()
                handles.append(handle)
            self.layer_handles.append(handles)

    def _layout_frame(self, size):
        if size.isEmpty():
            return
        self.video.setSize(size)
        self.canvas.setSceneRect(QRectF(0, 0, size.width(), size.height()))
        self._fit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def _fit(self):
        if not self.canvas.sceneRect().isEmpty():
            self.fitInView(self.canvas.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def show_crop(self, enabled, anchor):
        self._anchor = anchor
        size = self.video.nativeSize()
        x, y, width, height = crop_rect(int(size.width()), int(size.height()), anchor)
        self.guide.setRect(x, y, width, height)
        self.guide.setVisible(enabled and width > 0)
        if self.guide.isVisible():
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self._drag_origin = None
            self.viewport().unsetCursor()

    def show_layers(self, layers, selected):
        self._layers = layers
        self._active_layer = selected
        size = self.video.nativeSize()
        for index, guide in enumerate(self.layer_guides):
            if layers and not size.isEmpty():
                guide.setRect(*layers[index].rect(int(size.width()), int(size.height())))
                guide.setZValue(3 if index == selected else 2)
                guide.show()
            else:
                guide.hide()
            for handle, corner in zip(self.layer_handles[index], self._corners(guide.rect())):
                handle.setPos(corner)
                handle.setZValue(5 if index == selected else 4)
                handle.setVisible(guide.isVisible())
        if layers:
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self._layer_drag = None
            self._layer_resize = None

    @staticmethod
    def _corners(frame):
        return frame.topLeft(), frame.topRight(), frame.bottomLeft(), frame.bottomRight()

    def _resize_from_corner(self, point):
        index, corner, opposite, offset = self._layer_resize
        point -= offset
        vx = 1 if corner in (1, 3) else -1
        vy = 1 if corner in (2, 3) else -1
        bounds = self.canvas.sceneRect()
        width, height = int(bounds.width()), int(bounds.height())
        layer = self._layers[index]
        ratio = layer.aspect
        maximum = layer.max_width(width, height)
        if maximum < 2:
            return
        room_x = width - opposite.x() if vx > 0 else opposite.x()
        room_y = height - opposite.y() if vy > 0 else opposite.y()
        wanted = ((point.x() - opposite.x()) * vx
                  + (point.y() - opposite.y()) * vy / ratio) / (1 + 1 / ratio**2)
        allowed = min(wanted, room_x, room_y * ratio, maximum)
        zoom = min(100, max(10, int(allowed * 100 / maximum)))
        _, _, w, h = Layer(layer.output_height, zoom).rect(width, height)
        x = (opposite.x() - w if vx < 0 else opposite.x()) / max(1, width - w)
        y = (opposite.y() - h if vy < 0 else opposite.y()) / max(1, height - h)
        self.layer_resized.emit(index, zoom, max(0, min(1, x)), max(0, min(1, y)))

    def mousePressEvent(self, event):
        point = self.mapToScene(event.position().toPoint())
        if event.button() == Qt.MouseButton.LeftButton:
            for index in (self._active_layer, 1 - self._active_layer):
                guide = self.layer_guides[index]
                if not guide.isVisible():
                    continue
                corners = self._corners(guide.rect())
                for corner, position in enumerate(corners):
                    if (self.mapFromScene(position) - event.position().toPoint()).manhattanLength() <= 11:
                        self.layer_selected.emit(index)
                        self._layer_resize = (index, corner, corners[3 - corner], point - position)
                        self.viewport().setCursor(self._corner_cursor(corner))
                        event.accept()
                        return
            for index in (self._active_layer, 1 - self._active_layer):
                guide = self.layer_guides[index]
                if guide.isVisible() and guide.rect().contains(point):
                    self.layer_selected.emit(index)
                    self._layer_drag = (index, point, guide.rect())
                    self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
                    event.accept()
                    return
        if (event.button() == Qt.MouseButton.LeftButton and self.guide.isVisible()
                and self.guide.rect().contains(point)):
            self._drag_origin = (point, self._anchor)
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._layer_resize is not None:
            self._resize_from_corner(QPointF(self.mapToScene(event.position().toPoint())))
            self.viewport().setCursor(self._corner_cursor(self._layer_resize[1]))
            event.accept()
            return
        if self._layer_drag is not None:
            index, origin, frame = self._layer_drag
            point = self.mapToScene(event.position().toPoint()) - origin
            bounds = self.canvas.sceneRect()
            x = (frame.x() + point.x()) / max(1, bounds.width() - frame.width())
            y = (frame.y() + point.y()) / max(1, bounds.height() - frame.height())
            self.layer_moved.emit(index, max(0, min(1, x)), max(0, min(1, y)))
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        if self._drag_origin is None:
            super().mouseMoveEvent(event)
            return
        origin, anchor = self._drag_origin
        delta = self.mapToScene(event.position().toPoint()) - origin
        bounds = self.canvas.sceneRect()
        frame = self.guide.rect()
        width = bounds.width() - frame.width()
        height = bounds.height() - frame.height()
        offset, distance = (delta.x(), width) if width >= height else (delta.y(), height)
        if distance > 0:
            self.crop_moved.emit(max(0, min(100, round(anchor + offset * 100 / distance))))
        self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
        event.accept()

    def mouseReleaseEvent(self, event):
        if self._layer_resize is not None and event.button() == Qt.MouseButton.LeftButton:
            self._layer_resize = None
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        if self._layer_drag is not None and event.button() == Qt.MouseButton.LeftButton:
            self._layer_drag = None
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        if self._drag_origin is not None and event.button() == Qt.MouseButton.LeftButton:
            self._drag_origin = None
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    @staticmethod
    def _corner_cursor(corner):
        return Qt.CursorShape.SizeFDiagCursor if corner in (0, 3) else Qt.CursorShape.SizeBDiagCursor


class OutputPreview(QWidget):
    """Paint the exported framing from the same decoded frame as the source."""

    divider_started = Signal()
    divider_moved = Signal(int)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(210, 300)
        self.image = QImage()
        self.regions = []
        self.native_size = QSizeF()
        self._divider_offset = None

    def set_frame(self, frame):
        if frame.isValid():
            self.image = frame.toImage()
            self.update()

    def set_regions(self, native_size, regions):
        self.native_size, self.regions = native_size, regions
        self.update()

    def _canvas_rect(self):
        ratio = 9 / 16 if self.regions else self.image.width() / max(1, self.image.height())
        width = min(self.width() - 12, (self.height() - 12) * ratio)
        height = width / ratio if ratio else 0
        return QRectF((self.width() - width) / 2, (self.height() - height) / 2, width, height)

    def _divider_rect(self):
        canvas = self._canvas_rect()
        y = canvas.top() + canvas.height() * self.regions[0][1]
        return QRectF(canvas.center().x() - 25, y - 10, 50, 20)

    def mousePressEvent(self, event):
        if (event.button() == Qt.MouseButton.LeftButton and len(self.regions) == 2
                and self._divider_rect().adjusted(-8, -6, 8, 6).contains(event.position())):
            self._divider_offset = event.position().y() - self._divider_rect().center().y()
            self.divider_started.emit()
            self.setCursor(Qt.CursorShape.SizeVerCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._divider_offset is not None:
            canvas = self._canvas_rect()
            if canvas.height() > 0:
                position = (event.position().y() - self._divider_offset - canvas.top()) / canvas.height()
                self.divider_moved.emit(max(160, min(1120, round(position * 640) * 2)))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._divider_offset is not None and event.button() == Qt.MouseButton.LeftButton:
            self._divider_offset = None
            self.unsetCursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.fillRect(self.rect(), QColor("#121019"))
        if self.image.isNull():
            painter.setPen(QColor("#b9afc5"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Загружаем кадр…")
            return

        regions = self.regions or [(QRectF(), 1, None)]
        canvas = self._canvas_rect()
        left, top, width, height = canvas.x(), canvas.y(), canvas.width(), canvas.height()
        for rect, share, color in regions:
            target = QRectF(left, top, width, height * share)
            source = QRectF(self.image.rect())
            if not rect.isEmpty() and not self.native_size.isEmpty():
                sx = self.image.width() / self.native_size.width()
                sy = self.image.height() / self.native_size.height()
                source = QRectF(rect.x() * sx, rect.y() * sy, rect.width() * sx, rect.height() * sy)
            painter.drawImage(target, self.image, source)
            if color:
                painter.setPen(QPen(QColor(color), 2))
                painter.drawRect(target.adjusted(1, 1, -1, -1))
            top += target.height()
        if len(self.regions) == 2:
            grip = self._divider_rect()
            painter.setPen(QPen(QColor("#302139"), 2))
            painter.setBrush(QColor("#eadbf3"))
            painter.drawRoundedRect(grip, 6, 6)
            painter.setPen(QPen(QColor("#786582"), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for shift in (-4, 0, 4):
                x = grip.center().x() + shift
                painter.drawLine(QPointF(x, grip.center().y() - 3), QPointF(x, grip.center().y() + 3))


class ClipEditor(QDialog):
    def __init__(self, source: Path, ffmpeg: str, parent):
        super().__init__(parent)
        self.source = source.resolve()
        self.ffmpeg = ffmpeg
        self.setObjectName("settingsDialog")
        self.setWindowTitle("Редактор клипа Twitch")
        self.resize(1080, 680)
        self.crop_anchor = 50
        self.layers = [Layer(400, 40, 0.12, 0.15), Layer(880, 90)]
        self.temp = None
        self.cancelled = False
        self._play_requested = False
        self.process = QProcess(self)
        self.process.finished.connect(self._finished)
        self.process.errorOccurred.connect(self._process_error)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        title = QLabel("Монтаж клипа")
        title.setObjectName("previewTitle")
        layout.addWidget(title)

        panels = QHBoxLayout()
        source_panel = QVBoxLayout()
        source_panel.addWidget(QLabel("Исходное видео"))
        self.preview = ClipPreview()
        source_panel.addWidget(self.preview, 1)
        panels.addLayout(source_panel, 3)

        result_panel = QVBoxLayout()
        result_panel.addWidget(QLabel("Результат"))
        self.output_preview = OutputPreview()
        self.output_preview.divider_started.connect(self._capture_split)
        self.output_preview.divider_moved.connect(self._move_split)
        result_panel.addWidget(self.output_preview, 1)
        self.mode = QComboBox()
        self.mode.addItems(["Исходный кадр", "Портрет 9:16", "Камера + игра · 9:16"])
        self.mode.currentIndexChanged.connect(self._update_crop)
        result_panel.addWidget(self.mode)
        self.layer_choice = QComboBox()
        self.layer_choice.addItems(["Камера сверху · оранжевая рамка", "Игра снизу · бирюзовая рамка"])
        self.layer_choice.currentIndexChanged.connect(self._select_layer)
        result_panel.addWidget(self.layer_choice)
        self.layer_size = QSlider(Qt.Orientation.Horizontal)
        self.layer_size.setAccessibleName("Размер рамки слоя")
        self.layer_size.setRange(10, 100)
        self.layer_size.setValue(self.layers[0].zoom)
        self.layer_size.valueChanged.connect(self._resize_layer)
        result_panel.addWidget(self.layer_size)
        panels.addLayout(result_panel, 1)
        layout.addLayout(panels, 1)

        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.preview.video)
        self.player.errorOccurred.connect(self._playback_error)
        self.preview.video.videoSink().videoFrameChanged.connect(self.output_preview.set_frame)
        self.preview.crop_moved.connect(self._move_portrait)
        self.preview.layer_selected.connect(self.layer_choice.setCurrentIndex)
        self.preview.layer_moved.connect(self._move_layer)
        self.preview.layer_resized.connect(self._resize_layer_from_preview)
        self.preview.video.nativeSizeChanged.connect(self._update_crop)

        transport = QFrame()
        transport.setObjectName("editorTransport")
        transport.setStyleSheet("QFrame#editorTransport { background: #282332; border-radius: 12px; }")
        transport_layout = QVBoxLayout(transport)
        self.timeline = TrimTimeline()
        self.timeline.seek_requested.connect(self._seek)
        self.player.positionChanged.connect(self.timeline.set_position)
        self.player.durationChanged.connect(self._set_duration)
        transport_layout.addWidget(self.timeline)
        self.range_label = QLabel()
        self.timeline.range_changed.connect(self._show_range)
        transport_layout.addWidget(self.range_label)
        self._show_range(0, 0)
        self.status = QLabel("Перетащи края выделения, чтобы обрезать клип.")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        transport_layout.addWidget(self.status)
        actions = QHBoxLayout()
        self.play_button = QPushButton()
        self.play_button.setFixedSize(44, 40)
        self.play_button.setStyleSheet("font-size: 19px; padding: 0;")
        self.play_button.clicked.connect(self._toggle_playback)
        self.player.playbackStateChanged.connect(self._update_play_button)
        self._update_play_button(self.player.playbackState())
        actions.addWidget(self.play_button)
        self.player.positionChanged.connect(self._loop_position)
        self.player.mediaStatusChanged.connect(self._loop_media_status)
        actions.addStretch()
        self.close_button = QPushButton("Закрыть")
        self.close_button.clicked.connect(self.reject)
        actions.addWidget(self.close_button)
        self.save = QPushButton("Сохранить MP4")
        self.save.setObjectName("primary")
        self.save.setEnabled(False)
        self.save.clicked.connect(self._export)
        actions.addWidget(self.save)
        transport_layout.addLayout(actions)
        layout.addWidget(transport)
        self._update_crop()
        self.player.setSource(QUrl.fromLocalFile(str(self.source)))

    def _seek(self, position):
        self._play_requested = False
        self.player.pause()
        self.player.setPosition(position)

    @staticmethod
    def _format_time(milliseconds):
        seconds, fraction = divmod(milliseconds, 1000)
        minutes, seconds = divmod(seconds, 60)
        return f"{minutes}:{seconds:02d}.{fraction:03d}"

    def _show_range(self, start, end):
        self.range_label.setText(
            f"{self._format_time(start)} — {self._format_time(end)}"
            f"   ·   {self._format_time(end - start)}"
        )

    def _set_duration(self, duration):
        self.timeline.set_duration(duration)
        self.save.setEnabled(duration > 0 and self.temp is None)

    def _toggle_playback(self):
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self._play_requested = False
            self.player.pause()
        else:
            self._play_requested = True
            if not self.timeline.start <= self.player.position() < self.timeline.end:
                self.player.setPosition(self.timeline.start)
            self.player.play()

    def _update_play_button(self, state):
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.play_button.setText("⏸" if playing else "▶")
        label = "Пауза" if playing else "Воспроизвести выделение"
        self.play_button.setAccessibleName(label)
        self.play_button.setToolTip(label)

    def _loop_position(self, position):
        if (self._play_requested and self.timeline.end > self.timeline.start
                and self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
                and not self.timeline.start <= position < self.timeline.end):
            self.player.setPosition(self.timeline.start)

    def _loop_media_status(self, status):
        if (self._play_requested and self.timeline.end == self.timeline.duration
                and self.timeline.end > self.timeline.start and status == QMediaPlayer.MediaStatus.EndOfMedia):
            self.player.setPosition(self.timeline.start)
            self.player.play()

    def _move_portrait(self, anchor):
        self.crop_anchor = anchor
        self._update_crop()

    def _select_layer(self, index):
        self.layer_size.blockSignals(True)
        self.layer_size.setValue(self.layers[index].zoom)
        self.layer_size.blockSignals(False)
        self._update_crop()

    def _resize_layer(self, zoom):
        self.layers[self.layer_choice.currentIndex()].zoom = zoom
        self._update_crop()

    def _move_layer(self, index, x, y):
        self.layers[index].x = x
        self.layers[index].y = y
        self._update_crop()

    def _resize_layer_from_preview(self, index, zoom, x, y):
        layer = self.layers[index]
        layer.zoom, layer.x, layer.y = zoom, x, y
        self._select_layer(index)

    def _capture_split(self):
        size = self.preview.video.nativeSize()
        width, height = int(size.width()), int(size.height())
        self._split_origin = (self.layers[0].output_height,
                              [layer.rect(width, height) for layer in self.layers])

    def _move_split(self, camera_height):
        size = self.preview.video.nativeSize()
        width, height = int(size.width()), int(size.height())
        if width < 18 or height < 22 or self.mode.currentIndex() != 2:
            return
        original_height, original_rects = self._split_origin
        for index, (layer, output_height, original) in enumerate(
            zip(self.layers, (camera_height, 1280 - camera_height), original_rects)
        ):
            left, top, old_width, old_height = original
            layer.output_height = output_height
            desired = old_width * (camera_height / original_height) ** 0.5 if index == 0 else old_width
            maximum = layer.max_width(width, height)
            if index == 0:
                desired = min(desired, left + old_width)
            layer.zoom = max(10, min(100, round(desired / maximum * 100)))
            _, _, new_width, new_height = layer.rect(width, height)
            new_left = left + old_width - new_width if index == 0 else left + (old_width - new_width) / 2
            new_top = top + (old_height - new_height) / 2
            layer.x = max(0, min(1, new_left / max(1, width - new_width)))
            layer.y = max(0, min(1, new_top / max(1, height - new_height)))
        self._select_layer(self.layer_choice.currentIndex())

    def _update_crop(self):
        portrait = self.mode.currentIndex() == 1
        split = self.mode.currentIndex() == 2
        self.preview.show_crop(portrait, self.crop_anchor)
        self.layer_choice.setVisible(split)
        self.layer_size.setVisible(split)
        self.preview.show_layers(self.layers if split else None, self.layer_choice.currentIndex())
        size = self.preview.video.nativeSize()
        width, height = int(size.width()), int(size.height())
        regions = []
        if not size.isEmpty():
            if portrait:
                rect = QRectF(*crop_rect(width, height, self.crop_anchor))
                if not rect.isEmpty():
                    regions = [(rect, 1, "#c79cff")]
            elif split and width >= 18 and height >= 22:
                regions = [
                    (QRectF(*layer.rect(width, height)), layer.output_height / 1280, color)
                    for layer, color in zip(self.layers, ("#ffae79", "#75e1d6"))
                ]
        self.output_preview.set_regions(size, regions)

    def _playback_error(self, _error, message):
        self.status.setText("Не удалось открыть клип: " + message)

    def _export(self):
        if self.timeline.end <= self.timeline.start:
            self.status.setText("Конец отрывка должен быть позже начала.")
            return
        layers = None
        if self.mode.currentIndex() == 2:
            size = self.preview.video.nativeSize()
            if size.width() < 18 or size.height() < 22:
                self.status.setText("Подожди, пока загрузится кадр видео.")
                return
            layers = [
                (name, layer.rect(int(size.width()), int(size.height())), layer.output_height)
                for name, layer in zip(("camera", "game"), self.layers)
            ]
        suggested = self.source.with_name(self.source.stem + " (монтаж).mp4")
        filename, _ = QFileDialog.getSaveFileName(self, "Сохранить клип", str(suggested), "Видео (*.mp4)")
        if not filename:
            return
        target = Path(filename).with_suffix(".mp4").resolve()
        if target == self.source or target.exists():
            self.status.setText("Выбери новое имя файла. Исходные и уже сохранённые клипы не перезаписываются.")
            return
        try:
            self.temp = tempfile.TemporaryDirectory(prefix=".downloader-edit-", dir=target.parent)
        except OSError as exc:
            self.status.setText(str(exc))
            return
        self.target = target
        self.staged = Path(self.temp.name) / "clip.mp4"
        self._play_requested = False
        self.player.pause()
        self.cancelled = False
        self.save.setEnabled(False)
        self.close_button.setText("Отменить экспорт")
        self.status.setText("Сохраняем клип…")
        self.process.start(self.ffmpeg, export_arguments(
            self.source, self.staged, self.timeline.start / 1000, self.timeline.end / 1000,
            self.mode.currentIndex() == 1, self.crop_anchor, layers=layers,
        ))

    def _process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self._finished(1, QProcess.ExitStatus.CrashExit)

    def _finished(self, code, exit_status):
        try:
            if self.cancelled:
                self.status.setText("Экспорт отменён.")
            elif code or exit_status != QProcess.ExitStatus.NormalExit or not self.staged.is_file():
                message = bytes(self.process.readAllStandardError()).decode("utf-8", errors="replace").strip()
                self.status.setText("Ошибка экспорта: " + (message or self.process.errorString()))
            else:
                # A hard link publishes the completed file atomically and refuses an existing target.
                self.target.hardlink_to(self.staged)
                self.status.setText(f"Сохранено: {self.target.name}")
        except OSError as exc:
            self.status.setText("Не удалось сохранить файл: " + str(exc))
        finally:
            self.temp.cleanup()
            self.temp = None
            self.close_button.setText("Закрыть")
            self.save.setEnabled(True)

    def reject(self):
        if self.temp is not None:
            self.cancelled = True
            self.process.kill()
            return
        self._play_requested = False
        self.player.stop()
        super().reject()

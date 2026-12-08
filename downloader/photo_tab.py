"""Instagram photo downloads and carousel preview."""

import json
from pathlib import Path

from PySide6.QtCore import QSize, QStandardPaths, QTimer, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton, QVBoxLayout, QWidget,
)

from downloader.controller import DownloadController
from downloader.photos import shortcode
from downloader.thumbnails import Thumbnails


class ClickablePhoto(QLabel):
    activated = Signal()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.activated.emit()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.activated.emit()
            return
        super().keyPressEvent(event)


class PhotoTab(QWidget):
    def __init__(self, queue, settings):
        super().__init__()
        self.setObjectName("instagramPage")
        self.queue = queue
        self.settings = settings
        self.controller = DownloadController(self)
        self.preview = DownloadController(self)
        self.preview.preview.connect(self._display_preview)
        self.preview.completed.connect(self._preview_finished)
        self.preview_timeout = QTimer(self)
        self.preview_timeout.setSingleShot(True)
        self.preview_timeout.setInterval(45_000)
        self.preview_timeout.timeout.connect(self.preview.cancel)
        self.thumbnails = Thumbnails(self)
        self._preview_key = None
        self._images = []
        self._selected = set()
        self._pixmaps = {}
        self._slide = 0
        self.controller.progress.connect(self._progress)
        self.controller.completed.connect(self._completed)
        self.queue.attach(self.controller)
        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.setInterval(45_000)
        self.timeout.timeout.connect(self._timed_out)
        self._did_time_out = False
        location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        self.default_folder = str(Path(location or Path.home()) / "Downloader" / "Instagram")
        self.saved_folder = None
        self.saved_photo = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(14)

        self.card = QWidget()
        self.card.setObjectName("previewCard")
        self.card.setFixedWidth(420)
        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(18, 16, 18, 16)
        card_layout.setSpacing(10)
        self.title = QLabel("Фото из Instagram")
        self.title.setObjectName("previewTitle")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout.addWidget(self.title)

        self.image = ClickablePhoto()
        self.image.setObjectName("instagramImage")
        self.image.setFixedSize(240, 240)
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.setAccessibleName("Увеличить фотографию")
        self.image.setToolTip("Нажми, чтобы увеличить фото")
        self.image.setCursor(Qt.CursorShape.PointingHandCursor)
        self.image.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.image.activated.connect(self._enlarge_photo)
        card_layout.addWidget(self.image, 0, Qt.AlignmentFlag.AlignHCenter)

        self.controls = QWidget()
        carousel = QHBoxLayout(self.controls)
        carousel.setContentsMargins(0, 0, 0, 0)
        self.previous = QPushButton("‹")
        self.previous.setObjectName("carouselArrow")
        self.previous.setAccessibleName("Предыдущая фотография")
        self.previous.clicked.connect(lambda: self._move_slide(-1))
        self.next = QPushButton("›")
        self.next.setObjectName("carouselArrow")
        self.next.setAccessibleName("Следующая фотография")
        self.next.clicked.connect(lambda: self._move_slide(1))
        self.counter = QLabel()
        self.counter.setAlignment(Qt.AlignmentFlag.AlignCenter)
        carousel.addWidget(self.previous)
        carousel.addWidget(self.counter, 1)
        carousel.addWidget(self.next)
        card_layout.addWidget(self.controls)

        self.keep_photo = QCheckBox("Скачать это фото")
        self.keep_photo.toggled.connect(self._toggle_photo)
        card_layout.addWidget(self.keep_photo, 0, Qt.AlignmentFlag.AlignHCenter)
        self.preview_note = QLabel()
        self.preview_note.setObjectName("muted")
        self.preview_note.setTextFormat(Qt.TextFormat.PlainText)
        self.preview_note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_note.setWordWrap(True)
        card_layout.addWidget(self.preview_note)
        layout.addWidget(self.card, 1, Qt.AlignmentFlag.AlignCenter)
        self.card.hide()
        self.spacer = QWidget()
        layout.addWidget(self.spacer, 1)

        self.activity = QWidget()
        activity_layout = QVBoxLayout(self.activity)
        activity_layout.setContentsMargins(0, 0, 0, 0)
        self.progress = QProgressBar()
        activity_layout.addWidget(self.progress)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        activity_layout.addWidget(self.status)
        actions = QHBoxLayout()
        self.cancel = QPushButton("Отменить")
        self.cancel.clicked.connect(self.controller.cancel)
        self.open_folder = QPushButton("Открыть папку")
        self.open_folder.clicked.connect(self._open_folder)
        actions.addWidget(self.cancel)
        actions.addWidget(self.open_folder)
        actions.addStretch()
        activity_layout.addLayout(actions)
        self.activity.hide()
        layout.addWidget(self.activity)

        composer = QWidget()
        composer.setObjectName("linkComposer")
        composer_layout = QVBoxLayout(composer)
        composer_layout.setContentsMargins(14, 12, 14, 12)
        composer_layout.setSpacing(10)
        self.url = QLineEdit()
        self.url.setObjectName("linkInput")
        self.url.setAccessibleName("Ссылка на публикацию Instagram")
        self.url.setPlaceholderText("Вставь ссылку на публикацию Instagram")
        self.url.setClearButtonEnabled(True)
        self.url.returnPressed.connect(self._start)
        self.url.textChanged.connect(self._invalidate_preview)
        composer_layout.addWidget(self.url)
        composer_actions = QHBoxLayout()
        composer_actions.addStretch()
        self.inspect_button = QPushButton("Предпросмотр")
        self.inspect_button.clicked.connect(self._request_preview)
        composer_actions.addWidget(self.inspect_button)
        self.download = QPushButton("Скачать фото ↓")
        self.download.setObjectName("primary")
        self.download.clicked.connect(self._start)
        self.download.hide()
        composer_actions.addWidget(self.download)
        composer_layout.addLayout(composer_actions)
        layout.addWidget(composer)
        self.queue.changed.connect(self._queue_changed)
        self._queue_changed()
        self.setStyleSheet("""
            QWidget#instagramPage { background: #19161e; }
            QWidget#previewCard {
                background: #24202b; border: 1px solid #684759; border-radius: 16px;
            }
            QWidget#linkComposer {
                background: #24202b; border: 1px solid #554258; border-radius: 16px;
            }
            QLabel#instagramImage { background: #15121a; border-radius: 9px; }
            QLabel#instagramImage:focus { border: 1px solid #bb75a4; }
            QLabel#previewTitle { color: #f8e9fa; }
            QPushButton#carouselArrow {
                background: #3a2b41; color: #f6def2; border: 1px solid #73506c;
                border-radius: 16px; padding: 0; min-width: 32px; min-height: 32px;
                font-size: 20px;
            }
            QPushButton#carouselArrow:hover { background: #56394e; }
            QPushButton#carouselArrow:disabled { color: #9c8298; }
            QPushButton#primary {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 #a93d77, stop:1 #7746a5);
                color: white; border: 1px solid #bb75a4;
            }
            QPushButton#primary:hover {
                background: #8d3e91;
            }
            QProgressBar::chunk { background: #a64c91; }
        """)

    def _queue_changed(self):
        self.download.setText("Фото в очередь" if self.queue.active else "Скачать фото ↓")

    def _invalidate_preview(self):
        self._preview_key = None
        self._images = []
        self._selected.clear()
        self._pixmaps.clear()
        self.saved_photo = None
        self.download.hide()
        self.image.clear()
        self.card.hide()
        self.spacer.show()
        self.preview.cancel()

    def _show_note(self, message):
        self.title.setText("Фото из Instagram")
        self.image.hide()
        self.controls.hide()
        self.keep_photo.hide()
        self.preview_note.setText(message)
        self.spacer.hide()
        self.card.show()

    def _request_preview(self):
        if self.preview.running:
            return
        try:
            code = shortcode(self.url.text())
        except ValueError as exc:
            self._show_note(str(exc))
            return
        self._invalidate_preview()
        self._preview_key = object()
        self._show_note("Открываем публикацию…")
        self.inspect_button.setEnabled(False)
        self.preview_timeout.start()
        self.preview.start(["--instagram-photos", f"https://www.instagram.com/p/{code}/"])

    def _display_preview(self, payload):
        if self._preview_key is None:
            return
        self._images = payload["images"]
        self._selected = {index for index, _ in self._images}
        self._slide = 0
        self.image.show()
        self.controls.show()
        self.keep_photo.show()
        self._show_slide()

    def _move_slide(self, step):
        self._slide = (self._slide + step) % len(self._images)
        self._show_slide()

    def _show_slide(self):
        index, source = self._images[self._slide]
        self.counter.setText(f"{self._slide + 1} из {len(self._images)}")
        for arrow in (self.previous, self.next):
            arrow.setEnabled(len(self._images) > 1)
        self.keep_photo.blockSignals(True)
        self.keep_photo.setChecked(index in self._selected)
        self.keep_photo.blockSignals(False)
        self._update_selection()
        if index in self._pixmaps:
            self.image.setPixmap(self._pixmaps[index])
            return
        self.image.setText("Загружаем фото…")
        key = self._preview_key

        def current_slide():
            return self._preview_key is key and self._images[self._slide][0] == index

        def show_thumbnail(pixmap):
            if self._preview_key is key:
                self._pixmaps[index] = pixmap
                if current_slide():
                    self.image.setPixmap(pixmap)

        def finish():
            if current_slide() and index not in self._pixmaps:
                self.image.setText("Миниатюра недоступна")

        self.thumbnails.load(source, self.image.size(), show_thumbnail, done=finish)

    def _toggle_photo(self, checked):
        index = self._images[self._slide][0]
        if checked:
            self._selected.add(index)
        else:
            self._selected.discard(index)
        self._update_selection()

    def _enlarge_photo(self):
        source = self._images[self._slide][1] if self._images else None
        local_path = self.saved_photo if source is None else None
        if not source and not local_path:
            return
        dialog = QDialog(self)
        dialog.setObjectName("settingsDialog")
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.setWindowTitle("Просмотр фото")
        available = self.screen().availableGeometry().size()
        size = QSize(min(900, int(available.width() * 0.85)), min(750, int(available.height() * 0.8)))
        dialog.resize(size)
        layout = QVBoxLayout(dialog)
        image = QLabel("Загружаем фото…")
        image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(image, 1)
        close = QPushButton("Закрыть")
        close.clicked.connect(dialog.reject)
        layout.addWidget(close, 0, Qt.AlignmentFlag.AlignHCenter)
        target = QSize(size.width() - 34, size.height() - 76)
        closed = False

        def mark_closed(_result):
            nonlocal closed
            closed = True

        def show_photo(pixmap):
            if not closed:
                image.setPixmap(pixmap)

        def finish():
            if not closed and image.pixmap().isNull():
                image.setText("Не удалось открыть фото.")

        dialog.finished.connect(mark_closed)
        dialog.open()
        if local_path:
            pixmap = QPixmap(str(local_path))
            if not pixmap.isNull():
                show_photo(pixmap.scaled(target, Qt.AspectRatioMode.KeepAspectRatio,
                                        Qt.TransformationMode.SmoothTransformation))
            finish()
        else:
            thumbnail = self.image.pixmap()
            if not thumbnail.isNull():
                show_photo(thumbnail)
            self.thumbnails.load(source, target, show_photo, done=finish)

    def _update_selection(self):
        self.preview_note.setText(f"Выбрано фото: {len(self._selected)} из {len(self._images)}")
        self.download.setEnabled(bool(self._selected))
        self.download.show()

    def _preview_finished(self, outcome, message):
        self.preview_timeout.stop()
        self.inspect_button.setEnabled(True)
        if outcome != "success" and self._preview_key is not None:
            self._show_note("Не удалось получить предпросмотр. " + message)

    def _start(self):
        if not self._images:
            self._request_preview()
            return
        if not self._selected:
            return
        try:
            code = shortcode(self.url.text())
            folder = Path(self.settings.value("photo_folder", self.default_folder, type=str)).expanduser().resolve()
        except (ValueError, OSError) as exc:
            self.preview_note.setText(str(exc))
            return
        arguments = [
            "--instagram-photos", f"https://www.instagram.com/p/{code}/", str(folder),
            json.dumps(sorted(self._selected)),
        ]
        self._invalidate_preview()
        self.queue.add("Instagram", self.controller, lambda: self._run(arguments))

    def _run(self, arguments):
        self.activity.show()
        self.open_folder.hide()
        self.progress.show()
        self.progress.setRange(0, 0)
        self.status.setText("Открываем публикацию…")
        self.cancel.show()
        self._did_time_out = False
        self.timeout.start()
        self.controller.start(arguments)

    def _progress(self, data):
        self.timeout.start()
        done, total = data["downloaded"], data["total"]
        self.progress.setRange(0, total)
        self.progress.setValue(done)
        self.status.setText(f"Сохранено фото: {done} из {total}")

    def _completed(self, outcome, message):
        self.timeout.stop()
        self.cancel.hide()
        self.progress.hide()
        if outcome == "success":
            self.saved_folder = Path(message).parent
            self.open_folder.show()
            if self._preview_key is None:
                self.saved_photo = Path(message)
                self._show_note(Path(message).name)
                self.title.setText("Фото сохранено")
                pixmap = QPixmap(message)
                if not pixmap.isNull():
                    self.image.setPixmap(pixmap.scaled(
                        self.image.size(), Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    ))
                    self.image.show()
        else:
            if self._did_time_out:
                message = "Instagram не ответил вовремя. Уже сохранённые фото остались в папке."
            self.status.setText(message)

    def _timed_out(self):
        if self.controller.running:
            self._did_time_out = True
            self.controller.cancel()

    def _open_folder(self):
        if self.saved_folder:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.saved_folder)))

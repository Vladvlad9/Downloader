"""Local photo selection, cloud enhancement and before/after comparison."""

from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QSaveFile, Qt, Signal
from PySide6.QtGui import QImage, QImageReader, QPainter, QTransform
from PySide6.QtWidgets import (
    QButtonGroup, QComboBox, QFileDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from downloader.design import Welcome
from downloader.image_view import Comparison, zoom_control
from downloader.upscale import Credits, Upscale, plan


COSTS = {"AI Улучшение": 20, "Удаление фона": 10}


def size_text(count):
    return f"{count:,}".replace(",", " ") + " Б"


def encode(image, fmt):
    if fmt == "JPG" and image.hasAlphaChannel():
        flat = QImage(image.size(), QImage.Format.Format_RGB32)
        flat.fill(Qt.GlobalColor.white)
        with QPainter(flat) as painter:
            painter.drawImage(0, 0, image)
        image = flat
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, fmt, -1 if fmt == "PNG" else 95):
        raise ValueError(f"Формат {fmt} недоступен в этой сборке.")
    return buffer.data()


class EnhanceTab(QWidget):
    saved = Signal(str)

    def __init__(self, settings, open_settings, tool="AI Улучшение"):
        super().__init__()
        self.settings = settings
        self.tool = tool
        self.cost = COSTS.get(tool, 0)
        self.balance_pending = False
        self.amount = None
        self.output = QImage()
        self.encoded = None
        self.can_run = False
        self.busy = False
        self.setAcceptDrops(True)
        self.job = Upscale(self)
        self.job.progress.connect(self._message)
        self.job.failed.connect(self.finish)
        self.job.ready.connect(self.ready)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 20)
        layout.setSpacing(8)
        self.credits = Credits(self)
        self.credits.updated.connect(self._balance_received)
        self.credits.failed.connect(self._balance_failed)
        balance_row = QHBoxLayout()
        self.balance = QLabel()
        self.balance.setObjectName("muted")
        balance_row.addWidget(self.balance)
        balance_row.addStretch()
        self.reload_balance = QPushButton("Обновить баланс")
        self.reload_balance.clicked.connect(self.refresh_balance)
        balance_row.addWidget(self.reload_balance)
        self.balance.setVisible(bool(self.cost))
        self.reload_balance.setVisible(bool(self.cost))
        layout.addLayout(balance_row)
        panel = QWidget()
        panel.setObjectName("photoStage")
        stage = QVBoxLayout(panel)
        self.empty = Welcome(tool, "Перетащите фото сюда", "JPG, PNG или WebP")
        stage.addWidget(self.empty, 1)
        self.compare = Comparison()
        self.compare.hide()
        stage.addWidget(self.compare, 1)
        self.pick = QPushButton("Выбрать фото")
        self.pick.clicked.connect(self.choose)
        bar = QHBoxLayout()
        bar.addStretch()
        bar.addWidget(self.pick)
        self.zoom = zoom_control(self.compare)
        self.full = QPushButton("На весь экран")
        self.full.clicked.connect(lambda: self.compare.fullscreen(self.zoom))
        for button in (self.zoom, self.full):
            button.hide()
            bar.addWidget(button)
        bar.addStretch()
        stage.addLayout(bar)
        layout.addWidget(panel, 1)
        self.sizes = QLabel()
        self.sizes.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.sizes.setObjectName("muted")
        self.sizes.hide()
        layout.addWidget(self.sizes)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.note)
        options = QHBoxLayout()
        self.modes = QButtonGroup(self)
        for label, edge in (("2K · 2560", 2560), ("4K · 3840", 3840)):
            button = QPushButton(label)
            button.setObjectName("qualityOption")
            button.setCheckable(True)
            button.setVisible(tool == "AI Улучшение")
            self.modes.addButton(button, edge)
            options.addWidget(button)
        self.modes.button(2560).setChecked(True)
        self.modes.idToggled.connect(lambda _, checked: self.refresh() if checked else None)
        if tool == "Фоторедактор":
            for title, action in (("Поворот", "rotate"), ("Отразить", "flip"), ("Сброс", "reset")):
                button = QPushButton(title)
                button.clicked.connect(lambda _, cmd=action: self.edit(cmd))
                options.addWidget(button)
        options.addStretch()
        self.key = QPushButton("API-ключ")
        self.key.setVisible(bool(self.cost))
        self.key.clicked.connect(open_settings)
        options.addWidget(self.key)
        self.action = "Удалить фон" if tool == "Удаление фона" else "Улучшить"
        self.run = QPushButton(self.action)
        self.run.setObjectName("primary")
        self.run.clicked.connect(self.start)
        options.addWidget(self.run)
        self.format = QComboBox()
        self.format.setAccessibleName("Формат сохранения")
        self.format.addItems(["PNG", "JPG", "WebP"])
        self.format.currentTextChanged.connect(self.prepare_export)
        options.addWidget(self.format)
        self.save = QPushButton("Сохранить")
        self.save.setObjectName("primary")
        self.save.clicked.connect(self.save_as)
        options.addWidget(self.save)
        layout.addLayout(options)
        privacy = QLabel(f"iLoveAPI · {self.cost} кредитов за фото. По нажатию «{self.action}» фото отправится в облако."
                         if self.cost else "Локальная обработка · Без отправки в облако и списания кредитов")
        privacy.setObjectName("muted")
        privacy.setWordWrap(True)
        layout.addWidget(privacy)
        self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh_balance()

    def refresh_balance(self):
        if not self.cost:
            return
        key = self.settings.value("ilove_public_key", "", type=str).strip()
        self.credits.cancel()
        self.balance_pending = bool(key)
        self.amount = None
        self.balance.setStyleSheet("")
        self.update_action()
        self.balance.setToolTip("")
        self.reload_balance.setEnabled(False)
        if not key:
            self.balance.setText("Для проверки баланса добавьте API-ключ")
            return
        self.balance.setText("Проверяем баланс iLoveAPI…")
        self.credits.authenticate(key)

    def _balance_received(self, amount):
        self.balance_pending = False
        self.amount = amount
        formatted = f"{amount:,}".replace(",", " ")
        if amount < self.cost:
            self.balance.setStyleSheet("color: #ffbb70")
            self.balance.setText(f"Недостаточно кредитов · Нужно {self.cost}, осталось {formatted}")
        else:
            self.balance.setStyleSheet("")
            self.balance.setText(f"Остаток кредитов iLoveAPI · {formatted}")
        self.update_action()
        self.reload_balance.setEnabled(True)

    def update_action(self):
        enough = self.amount is None or self.amount >= self.cost
        self.run.setEnabled(self.busy or (self.can_run and enough and not self.balance_pending))

    def _balance_failed(self, message):
        self.balance_pending = False
        self.update_action()
        self.balance.setText("Баланс iLoveAPI недоступен")
        self.balance.setToolTip(message)
        self.reload_balance.setEnabled(True)

    def dragEnterEvent(self, event):
        urls = event.mimeData().urls()
        if self.pick.isEnabled() and len(urls) == 1 and urls[0].isLocalFile():
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if self.pick.isEnabled() and len(urls) == 1 and urls[0].isLocalFile():
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
            self.load(Path(urls[0].toLocalFile()))

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "Выберите фото", "", "Фото (*.jpg *.jpeg *.png *.webp)")
        if path:
            self.load(Path(path))

    def load(self, path):
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        size = reader.size()
        if (bytes(reader.format()) not in (b"png", b"jpeg", b"webp")
                or (reader.supportsAnimation() and reader.imageCount() > 1) or size.isEmpty()):
            self._message("Выберите статичное изображение JPG, PNG или WebP.")
            return
        if self.tool == "AI Улучшение" and max(size.width(), size.height()) >= 3840:
            self._message("Фото уже достигает 4K. Выберите изображение меньшего размера.")
            return
        image = reader.read()
        if image.isNull():
            self._message("Не удалось прочитать фото.")
            return
        self.path = path
        self.original_size = reader.device().size()
        self.source = image
        self.zoom.setChecked(False)
        self.zoom.show()
        self.full.show()
        self.sizes.show()
        self.empty.hide()
        self.compare.before = image
        self.compare.show()
        self.pick.setText("Другое фото")
        longest = max(image.width(), image.height())
        if longest < 960:
            self.modes.button(2560).setChecked(True)
        elif longest >= 2560:
            self.modes.button(3840).setChecked(True)
        self.refresh()

    def _message(self, text):
        self.note.setText(text)

    def refresh(self):
        self.output = QImage()
        self.encoded = None
        self.format.hide()
        self.compare.set_result(QImage())
        self.save.hide()
        self.run.setVisible(bool(self.cost))
        self.can_run = False
        self.update_action()
        size = self.compare.before.size()
        if size.isEmpty():
            self._message("Выберите разрешение по длинной стороне фото" if self.tool == "AI Улучшение" else "")
            return
        self.sizes.setText(f"Оригинал · {size_text(self.original_size)}")
        if not self.cost:
            self.edit("reset")
            return
        if self.tool == "Удаление фона":
            self.can_run = True
            self.update_action()
            self._message(f"{size.width()} × {size.height()} · Для прозрачности сохраните в PNG или WebP")
            return
        try:
            _, target = plan(size, self.modes.checkedId())
        except ValueError as exc:
            self._message(str(exc))
            return
        self._message(f"{size.width()} × {size.height()}   →   {target.width()} × {target.height()}")
        self.can_run = True
        self.update_action()

    def start(self):
        if self.job.reply is not None:
            self.job.cancel()
            self.finish("Запрос отменён. Уже начатая обработка на сервере может продолжиться.")
            return
        key = self.settings.value("ilove_public_key", "", type=str).strip()
        if not key:
            self.key.click()
            self._message("После настройки ключа повторите операцию.")
            return
        for button in [self.pick, self.key, *self.modes.buttons()]:
            button.setEnabled(False)
        self.busy = True
        self.run.setText("Отменить")
        edge = self.modes.checkedId() if self.tool == "AI Улучшение" else None
        self.job.start(key, self.compare.before, edge)

    def finish(self, message):
        for button in [self.pick, self.key, *self.modes.buttons()]:
            button.setEnabled(True)
        self.busy = False
        self.update_action()
        self.run.setText(self.action)
        self._message(message)
        if self.isVisible():
            self.refresh_balance()

    def ready(self, image):
        self.output = image
        self.compare.set_result(image)
        self.run.hide()
        self.finish("")
        self.prepare_export()

    def edit(self, command):
        if not hasattr(self, "source"):
            self._message("Сначала выберите фото.")
            return
        if command == "rotate":
            self.output = self.output.transformed(QTransform().rotate(90))
        elif command == "flip":
            self.output = self.output.mirrored(True, False)
        else:
            self.output = self.source
        self.prepare_export()

    def prepare_export(self):
        if self.output.isNull():
            return
        self.format.show()
        self.save.show()
        fmt = self.format.currentText().upper()
        try:
            self.encoded = encode(self.output, fmt)
        except ValueError as exc:
            self.encoded = None
            self.save.setEnabled(False)
            self._message(str(exc))
            return
        self.save.setEnabled(True)
        preview = self.output if fmt == "PNG" else QImage.fromData(self.encoded)
        if self.cost:
            self.compare.after = preview
        else:
            self.compare.before = preview
        self.compare.update()
        self.sizes.setText(f"Оригинал · {size_text(self.original_size)}    →    {fmt} · {size_text(len(self.encoded))}")
        info = f"{self.output.width()} × {self.output.height()}"
        if self.cost:
            info += " · Слева оригинал, справа результат"
        if fmt == "JPG" and self.output.hasAlphaChannel():
            info += " · Прозрачность заменится белым"
        self._message(info)

    def save_as(self):
        tag = {"Удаление фона": "cutout", "Конвертер": "converted", "Фоторедактор": "edited"}.get(
            self.tool, "2K" if self.modes.checkedId() == 2560 else "4K")
        fmt = self.format.currentText()
        ext = "." + fmt.lower()
        proposed = self.path.with_name(f"{self.path.stem}-{tag}{ext}")
        name, _ = QFileDialog.getSaveFileName(self, "Сохранить копию", str(proposed), f"{fmt} (*{ext})")
        if not name:
            return
        path = Path(name)
        if path.suffix.lower() != ext:
            self._message(f"Укажите расширение {ext}")
            return
        if path.resolve() == self.path.resolve() or (path.exists() and self.path.exists() and path.samefile(self.path)):
            self._message("Выберите другое имя, чтобы сохранить оригинал.")
            return
        output = QSaveFile(name)
        if (not output.open(QIODevice.OpenModeFlag.WriteOnly)
                or output.write(self.encoded) != len(self.encoded) or not output.commit()):
            self._message("Не удалось сохранить файл. Проверьте папку и свободное место.")
            return
        self.saved.emit(name)
        self._message(f"Сохранено · {path.name}")

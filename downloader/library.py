"""Local download history. Removing an entry never removes the file."""

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from downloader.phone import PhoneDialog
from downloader.design import icon_button, Welcome


class Library(QScrollArea):
    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.setWidgetResizable(True)
        self.favorites_only = False
        self.history = settings.value("library/history", [], type=list)
        self.favorites = settings.value("library/favorites", [], type=list)

    def record(self, path):
        self.history = [path] + [item for item in self.history if item != path][:99]
        self.settings.setValue("library/history", self.history)
        if self.isVisible():
            self.refresh(self.favorites_only)

    def toggle(self, path):
        if path in self.favorites:
            self.favorites.remove(path)
        else:
            self.favorites.insert(0, path)
        self.settings.setValue("library/favorites", self.favorites)
        if self.favorites_only:
            self.refresh(True)

    def refresh(self, favorites_only):
        self.favorites_only = favorites_only
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(28, 20, 28, 20)
        layout.setSpacing(8)
        paths = self.favorites if favorites_only else self.history
        if not paths:
            layout.addWidget(Welcome("Избранное" if favorites_only else "История",
                                     "В избранном пока пусто" if favorites_only else "Загрузок пока нет",
                                     "Нажмите на сердце в истории загрузок." if favorites_only
                                     else "Здесь появятся последние скачанные файлы."))
        for path in paths:
            row = QWidget()
            row.setObjectName("libraryRow")
            line = QHBoxLayout(row)
            title = QLabel()
            title.setTextFormat(Qt.TextFormat.PlainText)
            title.setText(Path(path).name)
            title.setToolTip(path)
            title.setWordWrap(True)
            title.setMinimumWidth(0)
            line.addWidget(title, 1)
            heart = icon_button("Избранное", "Добавить в избранное или убрать из него")
            heart.setCheckable(True)
            heart.setChecked(path in self.favorites)
            heart.clicked.connect(lambda _, item=path: self.toggle(item))
            line.addWidget(heart)
            open_file = QPushButton("Открыть")
            if Path(path).is_file():
                share = QPushButton("На телефон")
                share.setToolTip("Показать QR-код для скачивания по Wi-Fi")
                share.clicked.connect(lambda _, item=path: self.share(item))
                line.addWidget(share)
                open_file.clicked.connect(lambda _, item=path: QDesktopServices.openUrl(QUrl.fromLocalFile(item)))
            else:
                open_file.setText("Файл не найден")
                open_file.setEnabled(False)
            line.addWidget(open_file)
            layout.addWidget(row)
        if paths:
            layout.addStretch()
            if not favorites_only:
                clear = QPushButton("Очистить историю")
                clear.clicked.connect(self.clear)
                layout.addWidget(clear, 0, Qt.AlignmentFlag.AlignRight)
        self.setWidget(body)
        body.setAutoFillBackground(False)

    def share(self, path):
        dialog = PhoneDialog(self, path)
        try:
            dialog.exec()
        finally:
            dialog.stop()
            dialog.deleteLater()

    def clear(self):
        self.history.clear()
        self.settings.remove("library/history")
        self.refresh(False)

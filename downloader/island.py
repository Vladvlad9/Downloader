"""Compact status and controls for the active download, independent of the current page."""

from PySide6.QtCore import QPropertyAnimation, Qt, QTimer
from PySide6.QtWidgets import QGraphicsOpacityEffect, QHBoxLayout, QLabel, QProgressBar, QPushButton, QSizePolicy, QWidget

from downloader.icons import sidebar_icon


class DownloadIsland(QWidget):
    def __init__(self, queue, controllers, parent):
        super().__init__(parent)
        self.queue = queue
        self.current = None
        self.setObjectName("island")
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        opacity = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(opacity)
        self.fade = QPropertyAnimation(opacity, b"opacity", self)
        self.fade.setDuration(190)
        self.fade.setStartValue(0.0)
        self.fade.setEndValue(1.0)
        self.setStyleSheet("""
            QWidget#island { background: #07070b; border: 1px solid #3b334e; border-radius: 18px; }
            QLabel { color: #eeeafc; font-size: 12px; }
            QProgressBar { background: #33313c; min-height: 5px; max-height: 5px; border-radius: 2px; }
            QProgressBar::chunk { background: #aa85ff; border-radius: 2px; }
            QPushButton { padding: 1px; border: none; border-radius: 11px; background: #282631; }
            QPushButton:hover { background: #70445a; }
        """)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 8, 10, 8)
        row.setSpacing(9)
        self.icon = QLabel()
        self.status = QLabel()
        self.meter = QProgressBar()
        self.meter.setTextVisible(False)
        self.meter.setFixedWidth(66)
        self.pending = QLabel()
        self.stop = QPushButton("×")
        self.stop.setFixedSize(22, 22)
        self.stop.setAccessibleName("Отменить текущую загрузку")
        self.stop.setToolTip(self.stop.accessibleName())
        self.stop.clicked.connect(self.cancel)
        for part in (self.icon, self.status, self.meter, self.pending, self.stop):
            row.addWidget(part)
        self.dismiss = QTimer(self)
        self.dismiss.setSingleShot(True)
        self.dismiss.timeout.connect(self.hide)
        queue.changed.connect(self.sync)
        for worker in controllers:
            worker.progress.connect(self.progress)
            worker.completed.connect(self.finished)
        self.hide()

    def cancel(self):
        if self.current and self.queue.active is self.current:
            self.stop.setEnabled(False)
            self.current[1].cancel()

    def sync(self):
        active = self.queue.active
        count = len(self.queue.pending)
        self.pending.setText(f"+{count}" if count else "")
        self.pending.setVisible(bool(count))
        self.pending.setToolTip(f"В очереди · {count}")
        if active and active is not self.current:
            self.dismiss.stop()
            self.current = active
            self.icon.setPixmap(sidebar_icon(active[0].split(" · ")[0]).pixmap(19, 19))
            self.status.setText("Подключение…")
            self.stop.setEnabled(True)
            self.stop.show()
            self.meter.show()
            self.meter.setRange(0, 0)
            self.show()
            self.fade.start()

    def progress(self, data):
        if not self.current or self.sender() is not self.current[1]:
            return
        total = data.get("total") or 0
        if data.get("status") == "finished" or not total:
            self.status.setText("Обработка…" if data.get("status") == "finished" else "Загрузка…")
            self.meter.setRange(0, 0)
            return
        percent = min(100, max(0, int(100 * (data.get("downloaded") or 0) / total)))
        speed = (data.get("speed") or 0) / 1048576
        self.status.setText(f"{percent}%" + (f" · {speed:.1f} МБ/с" if speed else ""))
        self.meter.setRange(0, 100)
        self.meter.setValue(percent)

    def finished(self, outcome, message):
        if self.current and self.sender() is self.current[1]:
            self.current = None
            self.meter.hide()
            self.stop.hide()
            self.status.setText({"success": "Скачано", "cancelled": "Отменено"}.get(outcome, "Ошибка загрузки"))
            self.dismiss.start(2500)

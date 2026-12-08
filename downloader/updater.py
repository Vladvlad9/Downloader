"""Update the download engine in the app's Python virtual environment."""

import sys
from importlib.metadata import PackageNotFoundError, version

from PySide6.QtCore import QProcess, QProcessEnvironment, Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout


def engine_version() -> str:
    try:
        return version("yt-dlp")
    except PackageNotFoundError:
        return "Не определена"


class UpdaterDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("settingsDialog")
        self.setWindowTitle("Обновление загрузчика")
        self.resize(550, 310)
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        environment = QProcessEnvironment.systemEnvironment()
        environment.insert("PYTHONIOENCODING", "utf-8")
        self.process.setProcessEnvironment(environment)
        self.process.readyReadStandardOutput.connect(self._read_output)
        self.process.finished.connect(self._finished)
        self.process.errorOccurred.connect(self._process_error)

        layout = QVBoxLayout(self)
        self.installed = QLabel()
        self.status = QLabel("Проверить и установить последнюю стабильную версию yt-dlp.")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.installed)
        layout.addWidget(self.status)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(300)
        self.log.hide()
        layout.addWidget(self.log, 1)
        layout.addStretch()

        actions = QHBoxLayout()
        self.update_button = QPushButton("Проверить и обновить")
        self.update_button.setObjectName("primary")
        self.update_button.clicked.connect(self._start)
        self.close_button = QPushButton("Закрыть")
        self.close_button.clicked.connect(self.reject)
        actions.addStretch()
        actions.addWidget(self.close_button)
        actions.addWidget(self.update_button)
        layout.addLayout(actions)
        self._refresh_version()

        if getattr(sys, "frozen", False):
            self.status.setText("В этой сборке загрузчик обновляется вместе с приложением.")
            self.update_button.setEnabled(False)
        elif sys.prefix == sys.base_prefix:
            self.status.setText("Запусти Downloader из виртуального окружения проекта, чтобы обновить yt-dlp.")
            self.update_button.setEnabled(False)

    def _refresh_version(self):
        self.installed.setText(f"Установлено: yt-dlp {engine_version()}")

    def _start(self):
        if not self.update_button.isEnabled() or self.process.state() != QProcess.ProcessState.NotRunning:
            return
        self._previous_version = engine_version()
        self.update_button.setEnabled(False)
        self.close_button.setEnabled(False)
        self.status.setText("Проверяем обновления…")
        self.log.clear()
        self.log.show()
        self.process.start(sys.executable, [
            "-m", "pip", "install", "--upgrade", "--no-input", "--disable-pip-version-check",
            "--retries", "1", "--timeout", "15", "yt-dlp[default,curl-cffi]",
        ])

    def _read_output(self):
        data = bytes(self.process.readAllStandardOutput()).decode("utf-8", errors="replace")
        if data:
            self.log.appendPlainText(data.rstrip())

    def _finished(self, code, exit_status):
        self._read_output()
        self._refresh_version()
        self.update_button.setEnabled(True)
        self.close_button.setEnabled(True)
        if code != 0 or exit_status != QProcess.ExitStatus.NormalExit:
            self.status.setText("Не удалось обновить загрузчик. Причина в журнале ниже.")
        elif engine_version() == self._previous_version:
            self.status.setText("Версия yt-dlp актуальна. Зависимости проверены.")
        else:
            self.status.setText("Загрузчик обновлён. Следующая загрузка использует новую версию.")

    def _process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.log.appendPlainText(self.process.errorString())
            self._finished(1, QProcess.ExitStatus.CrashExit)

    def reject(self):
        if self.process.state() == QProcess.ProcessState.NotRunning:
            super().reject()

"""Asynchronous worker lifecycle; Qt widgets never perform downloads themselves."""

import json
import sys
from contextlib import suppress
from pathlib import Path

import psutil
from PySide6.QtCore import QObject, QProcess, Signal

from downloader.download import FILE_PREFIX, PREVIEW_PREFIX, PROGRESS_PREFIX, TITLE_PREFIX


def kill_process_tree(pid: int) -> None:
    """Stop our worker and its FFmpeg/JavaScript children, including on Windows."""
    with suppress(psutil.NoSuchProcess):
        process = psutil.Process(pid)
        process.suspend()
        try:
            children = process.children(recursive=True)
            for child in reversed(children):
                with suppress(psutil.NoSuchProcess):
                    child.kill()
        finally:
            with suppress(psutil.NoSuchProcess):
                process.kill()


class DownloadController(QObject):
    progress = Signal(dict)
    preview = Signal(dict)
    title = Signal(str)
    log = Signal(str)
    completed = Signal(str, str)  # success | cancelled | error, message/path

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self._read_output)
        self.process.started.connect(self._started)
        self.process.finished.connect(self._finished)
        self.process.errorOccurred.connect(self._process_error)
        self._buffer = b""
        self._saved_file = ""
        self._last_error = ""
        self._cancelled = False
        self._active = False
        self._preview_data = None

    @property
    def running(self) -> bool:
        return self._active

    def start(self, arguments: list[str]) -> None:
        if self.running:
            raise RuntimeError("Загрузка уже запущена.")
        self._buffer = b""
        self._saved_file = self._last_error = ""
        self._preview_data = None
        self._cancelled = False
        self._active = True
        entrypoint = Path(__file__).resolve().parents[1] / "main.py"
        prefix = [] if getattr(sys, "frozen", False) else [str(entrypoint)]
        self.process.start(sys.executable, prefix + ["--worker"] + arguments)

    def cancel(self) -> None:
        if not self.running:
            return
        self._cancelled = True
        pid = self.process.processId()
        if pid:
            try:
                kill_process_tree(pid)
            except (psutil.Error, OSError) as exc:
                self.log.emit(f"Не удалось остановить дочерний процесс: {exc}")
                self.process.kill()
        else:
            self.process.kill()

    def _started(self) -> None:
        if self._cancelled:
            self.cancel()

    def _read_output(self) -> None:
        self._buffer += bytes(self.process.readAllStandardOutput())
        while b"\n" in self._buffer:
            line, self._buffer = self._buffer.split(b"\n", 1)
            self._handle_line(line.decode("utf-8", errors="replace").strip())

    def _handle_line(self, line: str) -> None:
        if not line:
            return
        try:
            if line.startswith(PREVIEW_PREFIX):
                self._preview_data = json.loads(line.removeprefix(PREVIEW_PREFIX))
                return
            if line.startswith(PROGRESS_PREFIX):
                self.progress.emit(json.loads(line.removeprefix(PROGRESS_PREFIX)))
                return
            if line.startswith(TITLE_PREFIX):
                self.title.emit(json.loads(line.removeprefix(TITLE_PREFIX)))
                return
            if line.startswith(FILE_PREFIX):
                self._saved_file = json.loads(line.removeprefix(FILE_PREFIX))
                return
        except (ValueError, TypeError):
            pass
        if line.startswith("ERROR:"):
            self._last_error = line.removeprefix("ERROR:").strip()
        self.log.emit(line)

    def _process_error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart and self._active:
            self._active = False
            if self._cancelled:
                self.completed.emit("cancelled", "Загрузка отменена.")
            else:
                self.completed.emit("error", "Не удалось запустить загрузчик: " + self.process.errorString())

    def _finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        self._read_output()
        if self._buffer:
            self._handle_line(self._buffer.decode("utf-8", errors="replace").strip())
            self._buffer = b""
        self._active = False
        if self._cancelled:
            self.completed.emit("cancelled", "Загрузка отменена. Её можно начать повторно.")
        elif exit_code == 0 and exit_status == QProcess.ExitStatus.NormalExit and isinstance(self._preview_data, dict):
            self.preview.emit(self._preview_data)
            self.completed.emit("success", "")
        elif exit_code == 0 and exit_status == QProcess.ExitStatus.NormalExit and self._saved_file:
            path = Path(self._saved_file)
            try:
                valid_file = path.is_file() and path.stat().st_size > 0
            except OSError:
                valid_file = False
            if valid_file:
                self.completed.emit("success", str(path))
            else:
                self.completed.emit("error", "Загрузчик завершился, но итоговый файл не найден.")
        else:
            self.completed.emit("error", self._last_error or "Видео не скачано. Подробности — в журнале.")

"""GitHub Releases checks and verified native bundle replacement."""

import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

import requests
from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

REPO = "Vladvlad9/Downloader"
RELEASES = f"https://github.com/{REPO}/releases"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
FROZEN = bool(getattr(sys, "frozen", False))
VERSION = (Path(sys._MEIPASS) / "version.txt").read_text().strip() if FROZEN else "0.1.0"


def version(value):
    if not isinstance(value, str) or not re.fullmatch(r"v?\d+\.\d+\.\d+", value):
        raise ValueError("Нужен тег версии в формате v1.2.3.")
    return tuple(map(int, value.lstrip("v").split(".")))


def target():
    machine = platform.machine().lower()
    if sys.platform == "darwin" and machine == "arm64":
        return "macOS-arm64"
    if sys.platform == "win32" and machine in ("amd64", "x86_64"):
        return "Windows-x64"
    return None


@dataclass(frozen=True)
class Release:
    tag: str
    url: str = ""
    digest: str = ""
    size: int = 0


def select_release(data, current, system):
    tag = data["tag_name"]
    if data.get("draft") or data.get("prerelease") or version(tag) <= version(current):
        return None
    name = f"Downloader-{system}.zip"
    url = f"{RELEASES}/download/{tag}/{name}"
    for item in data.get("assets", []):
        digest = item.get("digest") or ""
        if (system and item["name"] == name and item["browser_download_url"] == url
                and re.fullmatch("sha256:[a-f0-9]{64}", digest) and 0 < item["size"] <= 1_000_000_000):
            return Release(tag, url, digest[7:], item["size"])
    return Release(tag)


def installation():
    exe = Path(sys.executable).resolve()
    if FROZEN and target() == "macOS-arm64" and exe.parts[-4:] == ("Downloader.app", "Contents", "MacOS", "Downloader"):
        return exe.parents[2]
    if (FROZEN and target() == "Windows-x64" and exe.name == "Downloader.exe"
            and exe.parent.name == "Downloader" and (exe.parent / "_internal").is_dir()
            and all(item.name in ("Downloader.exe", "_internal") for item in exe.parent.iterdir())):
        return exe.parent
    raise ValueError("Обновите приложение вручную через GitHub Releases.")


def stage_update(release, installed, progress, cancelled):
    # Stage next to the app so the final rename stays on the same filesystem.
    work = Path(tempfile.mkdtemp(prefix=".downloader-update-", dir=installed.parent))
    try:
        archive = work / "release.zip"
        digest = hashlib.sha256()
        with requests.get(release.url, timeout=(10, 30), stream=True) as response:
            response.raise_for_status()
            with archive.open("xb") as dest:
                for chunk in response.iter_content(256 * 1024):
                    if cancelled() or dest.tell() + len(chunk) > release.size:
                        raise ValueError("Загрузка прервана.")
                    dest.write(chunk)
                    digest.update(chunk)
                    progress(f"Загрузка · {dest.tell() * 100 // release.size}%")
        if digest.hexdigest() != release.digest or archive.stat().st_size != release.size:
            raise ValueError("Архив не прошёл проверку SHA-256.")
        progress("Подготовка обновления…")
        mac = installed.name == "Downloader.app"
        root = "Downloader.app" if mac else "Downloader"
        with zipfile.ZipFile(archive) as bundle:
            if sum(member.file_size for member in bundle.infolist()) > 3_000_000_000:
                raise ValueError("Слишком большой архив.")
            for name in bundle.namelist():
                if (".." in name.split("/") or "\\" in name or ":" in name or
                        not name.startswith((root + "/", "__MACOSX/"))):
                    raise ValueError("Неизвестный формат архива.")
            if not mac:
                bundle.extractall(work)
        if mac:
            subprocess.run(["/usr/bin/ditto", "-x", "-k", str(archive), str(work)], check=True)
        executable = work / root / ("Contents/MacOS/Downloader" if mac else "Downloader.exe")
        if not executable.is_file():
            raise ValueError("Приложение отсутствует в архиве.")
        marker = work / root / ("Contents/Frameworks/version.txt" if mac else "_internal/version.txt")
        if not marker.is_file() or version(marker.read_text().strip()) != version(release.tag):
            raise ValueError("Версия сборки не совпадает с тегом GitHub.")
        archive.unlink()
        return executable.parents[2] if mac else executable.parent
    except Exception:
        shutil.rmtree(work, ignore_errors=True)
        raise


def restart_with(staged):
    installed = installation()
    backup = staged.parent / "previous" / installed.name
    backup.parent.mkdir()
    # Pass paths as arguments or environment values, never as executable text.
    if sys.platform == "darwin":
        script = """
        while kill -0 "$1" 2>/dev/null; do sleep 0.3; done
        mv "$2" "$4" || exit 1
        if ! mv "$3" "$2"; then mv "$4" "$2"; fi
        /usr/bin/open "$2"
        """
        args = ["/bin/sh", "-c", script, "update", str(os.getpid()), str(installed), str(staged), str(backup)]
        options = {"start_new_session": True}
    else:
        script = """
        Wait-Process -Id $env:DL_PID -ErrorAction SilentlyContinue
        $ErrorActionPreference = 'Stop'
        [IO.Directory]::Move($env:DL_APP, $env:DL_BACKUP)
        try { [IO.Directory]::Move($env:DL_NEW, $env:DL_APP) }
        catch { [IO.Directory]::Move($env:DL_BACKUP, $env:DL_APP) }
        Start-Process -FilePath (Join-Path $env:DL_APP 'Downloader.exe')
        """
        shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        args = [str(shell), "-NoProfile", "-NonInteractive", "-Command", script]
        options = {"creationflags": subprocess.CREATE_NO_WINDOW,
                   "env": dict(os.environ, DL_PID=str(os.getpid()), DL_APP=str(installed),
                               DL_BACKUP=str(backup), DL_NEW=str(staged))}
    subprocess.Popen(args, cwd=installed.parent, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, **options)


class ReleaseWorker(QThread):
    progress = Signal(str)

    def __init__(self, release, parent):
        super().__init__(parent)
        self.release = release
        self.staged = None
        self.error = ""

    def run(self):
        try:
            if self.release:
                self.staged = stage_update(self.release, installation(), self.progress.emit, self.isInterruptionRequested)
            else:
                with requests.get(API, timeout=(5, 10)) as response:
                    response.raise_for_status()
                    self.release = select_release(response.json(), VERSION, target())
        except requests.RequestException:
            self.error = "GitHub недоступен или нет публичного релиза."
        except ValueError as exc:
            self.error = str(exc)
        except (OSError, KeyError, TypeError, zipfile.BadZipFile, subprocess.SubprocessError):
            self.error = "Обновление не удалось. Проверьте релиз и доступ к папке приложения."


class Updates(QWidget):
    idle = Signal()
    available = Signal(str)
    exit_requested = Signal()

    def __init__(self, parent, busy):
        super().__init__(parent)
        self.busy = busy
        self.worker = None
        self.release = None
        self.staged = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.status = QLabel(f"Downloader {VERSION}")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status, 1)
        self.action = QPushButton("Проверить")
        self.action.clicked.connect(self.execute)
        layout.addWidget(self.action)

    def discard(self):
        if self.staged:
            shutil.rmtree(self.staged.parent, ignore_errors=True)
            self.staged = None

    def execute(self):
        if self.worker:
            return
        if self.release and not (FROZEN and self.release.url):
            QDesktopServices.openUrl(QUrl(f"{RELEASES}/tag/{self.release.tag}"))
            return
        if self.release and self.busy():
            self.status.setText("Дождитесь завершения активных задач.")
            return
        if self.staged:
            try:
                restart_with(self.staged)
            except (OSError, ValueError):
                self.status.setText("Не удалось запустить установку.")
                return
            self.staged = None
            self.exit_requested.emit()
            return
        self.action.setEnabled(False)
        self.status.setText("Подключаемся к GitHub…")
        self.worker = ReleaseWorker(self.release, self)
        self.worker.progress.connect(self.status.setText)
        self.worker.finished.connect(self.done)
        self.worker.start()

    def done(self):
        worker, self.worker = self.worker, None
        self.staged = worker.staged
        self.idle.emit()
        worker.deleteLater()
        self.action.setEnabled(True)
        if worker.error:
            self.status.setText(worker.error)
            return
        self.release, self.staged = worker.release, worker.staged
        if self.staged:
            self.status.setText(f"{self.release.tag} · SHA-256 проверена")
            self.action.setText("Установить и перезапустить")
        elif self.release:
            self.status.setText(f"Downloader {VERSION} → {self.release.tag}")
            self.action.setText("Скачать" if FROZEN and self.release.url else "Открыть релиз")
            self.available.emit(self.release.tag)
        else:
            self.status.setText(f"Downloader {VERSION} · актуальная версия")

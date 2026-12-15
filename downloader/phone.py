"""User-initiated, short-lived sharing of a single local file on a private IPv4 interface."""

import ipaddress
import os
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

import qrcode
from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtNetwork import QNetworkInterface
from PySide6.QtWidgets import QComboBox, QDialog, QLabel, QPushButton, QVBoxLayout


def addresses():
    private = [ipaddress.ip_network(cidr) for cidr in ("192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12")]
    for interface in QNetworkInterface.allInterfaces():
        if not interface.flags() & QNetworkInterface.InterfaceFlag.IsRunning:
            continue
        for entry in interface.addressEntries():
            ip = ipaddress.ip_address(entry.ip().toString().split("%")[0])
            if any(ip in block for block in private):
                yield interface.humanReadableName(), str(ip)


def qr_pixmap(url):
    qr = qrcode.QRCode(border=4)
    qr.add_data(url)
    matrix = qr.get_matrix()
    unit = 260 // len(matrix)
    pixmap = QPixmap(len(matrix) * unit, len(matrix) * unit)
    pixmap.fill(Qt.GlobalColor.white)
    with QPainter(pixmap) as painter:
        for y, row in enumerate(matrix):
            for x, black in enumerate(row):
                if black:
                    painter.fillRect(x * unit, y * unit, unit, unit, Qt.GlobalColor.black)
    return pixmap


class FileHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # The request URL contains the access token.

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def do_HEAD(self):
        self.serve(False)

    def do_GET(self):
        self.serve(True)

    def serve(self, send):
        share = self.server
        if self.path != share.route or share.closed.is_set() or time.monotonic() >= share.deadline:
            self.send_error(404)
            return
        try:
            file = share.path.open("rb")
        except OSError:
            self.send_error(410)
            return
        with file:
            if not os.path.samestat(share.original, os.fstat(file.fileno())):
                self.send_error(410)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(share.path.name))
            self.send_header("Content-Length", str(share.original.st_size))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if send:
                remaining = share.original.st_size
                try:
                    while remaining and not share.closed.is_set():
                        chunk = file.read(min(remaining, 256 * 1024))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
                except OSError:
                    pass


class Share(ThreadingHTTPServer):
    allow_reuse_address = False

    def __init__(self, ip, path):
        self.path = Path(path).resolve(strict=True)
        if not self.path.is_file():
            raise OSError("Not a regular file")
        self.original = self.path.stat()
        self.closed = threading.Event()
        self.deadline = time.monotonic() + 300
        self.route = "/" + secrets.token_urlsafe(24)
        super().__init__((ip, 0), FileHandler)
        self.url = f"http://{ip}:{self.server_port}{self.route}"
        threading.Thread(target=self.serve_forever, args=(.1,), daemon=True).start()

    def stop(self):
        self.closed.set()
        self.shutdown()
        self.server_close()


class PhoneDialog(QDialog):
    def __init__(self, parent, path):
        super().__init__(parent)
        self.path = Path(path)
        self.setWindowTitle("На телефон")
        self.setObjectName("settingsDialog")
        self.setFixedWidth(410)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(12)
        title = QLabel()
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setText(self.path.name)
        title.setWordWrap(True)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)
        self.network = QComboBox()
        for name, ip in addresses():
            self.network.addItem(f"{name} · {ip}", ip)
        layout.addWidget(self.network)
        self.qr = QLabel()
        layout.addWidget(self.qr, 0, Qt.AlignmentFlag.AlignCenter)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        hint = QLabel("Подключите телефон к той же сети Wi-Fi и отсканируйте код. "
                      "Ссылка доступна всем, у кого есть код. Используйте доверенную сеть — передача по HTTP. "
                      "Не закрывайте окно до конца скачивания.")
        hint.setWordWrap(True)
        hint.setObjectName("muted")
        layout.addWidget(hint)
        close = QPushButton("Завершить")
        close.setObjectName("primary")
        close.clicked.connect(self.reject)
        layout.addWidget(close)
        self.server = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.finished.connect(self.stop)
        self.network.currentIndexChanged.connect(self.start)
        self.start()

    def start(self):
        self.stop()
        ip = self.network.currentData()
        if not ip:
            self.status.setText("Нет локального IPv4-адреса. Подключитесь к Wi-Fi и повторите.")
            return
        try:
            self.server = Share(ip, self.path)
        except OSError:
            self.status.setText("Не удалось открыть файл или подключиться к выбранной сети.")
            return
        self.qr.setPixmap(qr_pixmap(self.server.url))
        self.timer.start(1000)
        self.tick()

    def tick(self):
        left = max(0, round(self.server.deadline - time.monotonic()))
        if left:
            self.status.setText(f"Ссылка действует ещё {left // 60}:{left % 60:02}")
        else:
            self.stop()
            self.status.setText("Срок действия ссылки истёк.")

    def stop(self):
        self.timer.stop()
        self.qr.clear()
        if self.server:
            self.server.stop()
            self.server = None

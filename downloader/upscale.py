"""One asynchronous iLoveAPI upscale task, authenticated with a public project key."""

import json
import re

from PySide6.QtCore import QBuffer, QIODevice, QObject, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QImage, QImageReader, QPainter
from PySide6.QtNetwork import QHttpMultiPart, QHttpPart, QNetworkAccessManager, QNetworkReply, QNetworkRequest


def plan(size, edge):
    longest = max(size.width(), size.height())
    if not size.isValid() or size.isEmpty():
        raise ValueError("Не удалось прочитать размеры фото.")
    if longest >= edge:
        raise ValueError("Фото уже достигло выбранного разрешения.")
    if longest * 4 < edge:
        raise ValueError(f"Для этого режима нужна длинная сторона от {edge // 4} пикселей.")
    return (2 if longest * 2 >= edge else 4), size.scaled(edge, edge, Qt.AspectRatioMode.KeepAspectRatio)


def png_pixels(image):
    # Render the oriented pixels into a new image, without location, filename or EXIF.
    clean = QImage(image.size(), QImage.Format.Format_ARGB32)
    clean.fill(Qt.GlobalColor.transparent)
    with QPainter(clean) as painter:
        painter.drawImage(0, 0, image)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not clean.save(buffer, "PNG"):
        raise ValueError("Не удалось подготовить фото.")
    return buffer.data()


def decode_result(data, target):
    buffer = QBuffer()
    buffer.setData(data)
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer)
    size = reader.size()
    if (bytes(reader.format()) not in (b"png", b"jpeg", b"webp")
            or size.width() < target.width() or size.height() < target.height()
            or size.width() * size.height() > 60_000_000
            or abs(size.width() / size.height() - target.width() / target.height()) > .01):
        raise ValueError("Сервис не вернул фото подходящего размера.")
    reader.setScaledSize(target)
    result = reader.read()
    if result.isNull():
        raise ValueError("Не удалось прочитать результат.")
    return result


class ApiClient(QObject):
    failed = Signal(str)
    base = "https://api.ilovepdf.com/v1/"

    def __init__(self, parent):
        super().__init__(parent)
        self.network = QNetworkAccessManager(self)
        self.reply = None
        self.token = ""

    def authenticate(self, key):
        if self.reply is not None:
            self.cancel()
        self.request(self.base + "auth", self.authorized, {"public_key": key})

    def cancel(self):
        reply, self.reply = self.reply, None
        self.token = ""
        if reply is not None:
            reply.abort()

    def request(self, url, callback, body=None, *, binary=False):
        request = QNetworkRequest(QUrl(url))
        request.setTransferTimeout(120000)
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        if self.token:
            request.setRawHeader(b"Authorization", b"Bearer " + self.token.encode("ascii"))
        if body is None:
            reply = self.network.get(request)
        elif isinstance(body, QHttpMultiPart):
            reply = self.network.post(request, body)
            body.setParent(reply)
        else:
            request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json")
            reply = self.network.post(request, json.dumps(body).encode())
        self.reply = reply
        limit = 100_000_000 if binary else 1_000_000
        reply.downloadProgress.connect(lambda n, total: reply.abort() if max(n, total) > limit else None)

        def finish():
            reply.deleteLater()
            if self.reply is not reply:
                return
            self.reply = None
            code = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            try:
                if reply.error() != QNetworkReply.NetworkError.NoError or code is None or not 200 <= code < 300:
                    errors = {401: "Проверьте Public Key в настройках.",
                              403: "Проверьте доступ проекта к iLoveAPI.",
                              402: "Недостаточно кредитов iLoveAPI.",
                              413: "Файл слишком большой для iLoveAPI.",
                              429: "Лимит запросов исчерпан. Попробуйте позже."}
                    raise ValueError(errors.get(code, f"Ошибка iLoveAPI (HTTP {code})." if code
                                                else "Нет ответа iLoveAPI. Проверьте подключение."))
                data = reply.readAll()
                if binary:
                    callback(data)
                else:
                    payload = json.loads(bytes(data))
                    if not isinstance(payload, dict) or payload.get("error"):
                        raise KeyError
                    callback(payload)
                return
            except (KeyError, TypeError, AttributeError, UnicodeError, json.JSONDecodeError):
                step = url.split("/v1/", 1)[1].split("/", 1)[0]
                message = f"Неожиданный ответ iLoveAPI на этапе «{step}» (HTTP {code})."
            except ValueError as exc:
                message = str(exc)
            self.cancel()
            self.failed.emit(message)

        reply.finished.connect(finish)

    def authorized(self, data):
        self.token = data["token"]
        if not re.fullmatch(r"[a-zA-Z0-9._-]+", self.token):
            raise KeyError
        self.fetch()

    def fetch(self):
        raise NotImplementedError


class Credits(ApiClient):
    updated = Signal(int)

    def fetch(self):
        self.request(self.base + "info", self.show_balance)

    def show_balance(self, data):
        self.token = ""
        amount = data["remaining_credits"]
        if type(amount) is not int or not 0 <= amount <= 2_147_483_647:
            raise ValueError("iLoveAPI вернул неверный баланс.")
        self.updated.emit(amount)


class Upscale(ApiClient):
    progress = Signal(str)
    ready = Signal(QImage)

    def start(self, key, image, edge):
        self.tool = "removebackgroundimage" if edge is None else "upscaleimage"
        if edge is None:
            self.target = image.size()
            self.options = {}
        else:
            multiplier, self.target = plan(image.size(), edge)
            self.options = {"multiplier": multiplier}
        self.progress.emit("Проверяем ключ…")
        self.authenticate(key)
        self.image = image

    def cancel(self):
        super().cancel()
        self.image = None

    def fetch(self):
        self.progress.emit("Создаём задачу…")
        self.request(self.base + "start/" + self.tool, self.upload)

    def upload(self, data):
        host, self.task = data["server"], data["task"]
        # Image tasks can be assigned to an iLoveIMG worker by the iLovePDF API.
        if not re.fullmatch(r"[a-z0-9-]+\.ilove(?:pdf|img)\.com", host):
            raise ValueError("iLoveAPI назначил неизвестный сервер. Фото не отправлено.")
        if not re.fullmatch(r"[\w-]+", self.task):
            raise ValueError("iLoveAPI вернул неверный идентификатор задачи.")
        self.server = f"https://{host}/v1/"
        self.progress.emit("Отправляем фото…")
        form = QHttpMultiPart(QHttpMultiPart.ContentType.FormDataType)
        task = QHttpPart()
        task.setRawHeader(b"Content-Disposition", b'form-data; name="task"')
        task.setBody(self.task.encode())
        form.append(task)
        photo = QHttpPart()
        photo.setRawHeader(b"Content-Disposition", b'form-data; name="file"; filename="photo.png"')
        photo.setRawHeader(b"Content-Type", b"image/png")
        photo.setBody(png_pixels(self.image))
        self.image = None
        form.append(photo)
        self.request(self.server + "upload", self.process, form)

    def process(self, data):
        self.progress.emit("iLoveAPI обрабатывает фото…")
        self.request(self.server + "process", self.download, {
            "task": self.task, "tool": self.tool, **self.options,
            "files": [{"server_filename": data["server_filename"], "filename": "photo.png"}],
        })

    def download(self, data):
        if data.get("status") != "TaskSuccess":
            raise ValueError("iLoveAPI не смог обработать фото. Проверьте формат и баланс проекта.")
        self.progress.emit("Получаем результат…")
        self.request(self.server + "download/" + self.task, self.complete, binary=True)

    def complete(self, data):
        self.token = ""
        self.ready.emit(decode_result(data, self.target))

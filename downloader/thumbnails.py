"""Fetch preview images asynchronously and deliver scaled Qt pixmaps."""

from PySide6.QtCore import QObject, QSize, Qt, QUrl
from PySide6.QtGui import QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest


class Thumbnails(QObject):
    def __init__(self, parent):
        super().__init__(parent)
        self.network = QNetworkAccessManager(self)
        self.network.setTransferTimeout(10000)

    def load(self, source: str, size: QSize, callback, *, done=None) -> None:
        url = QUrl(source)
        if url.scheme() != "https" or not url.host():
            if done:
                done()
            return
        request = QNetworkRequest(url)
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.SameOriginRedirectPolicy)
        reply = self.network.get(request)

        def finish():
            try:
                if reply.error() == QNetworkReply.NetworkError.NoError:
                    pixmap = QPixmap()
                    if pixmap.loadFromData(bytes(reply.readAll())):
                        callback(pixmap.scaled(size, Qt.AspectRatioMode.KeepAspectRatio,
                                               Qt.TransformationMode.SmoothTransformation))
            finally:
                reply.deleteLater()
                if done:
                    done()

        reply.finished.connect(finish)

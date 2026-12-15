"""Offline regression checks for the release, sharing and queue UI."""

import hashlib
import io
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from downloader.controller import DownloadController
from downloader.island import DownloadIsland
from downloader.phone import qr_pixmap
from downloader.queue import DownloadQueue
from downloader.releases import RELEASES, Release, select_release, stage_update

APP = QApplication.instance() or QApplication([])


class DesktopTests(unittest.TestCase):
    def test_island_tracks_queue(self):
        queue = DownloadQueue(None)
        controller = DownloadController()
        queue.attach(controller)
        island = DownloadIsland(queue, [controller], None)
        self.addCleanup(island.close)
        queue.add("Instagram", controller, lambda: None)
        controller.progress.emit({"downloaded": 1, "total": 4})
        queue.add("YouTube", controller, lambda: None)
        self.assertEqual(island.meter.value(), 25)
        self.assertEqual(island.pending.text(), "+1")
        with patch.object(controller, "cancel") as cancel:
            island.stop.click()
            cancel.assert_called_once()
        queue.clear()
        controller.completed.emit("cancelled", "")
        self.assertEqual(island.status.text(), "Отменено")

    def test_qr(self):
        qr = qr_pixmap("http://192.168.1.1:50000/" + "a" * 32)
        self.assertFalse(qr.isNull())
        self.assertEqual(qr.height(), qr.width())

    def test_release_selection(self):
        name = "Downloader-macOS-arm64.zip"
        url = f"{RELEASES}/download/v0.10.0/{name}"
        data = {"tag_name": "v0.10.0", "assets": [
            {"name": name, "browser_download_url": url, "size": 20, "digest": "sha256:" + "a" * 64}]}
        self.assertEqual(select_release(data, "0.9.9", "macOS-arm64").url, url)
        self.assertFalse(select_release(data, "0.9.9", "Windows-x64").url)
        self.assertIsNone(select_release(data, "0.10.0", "macOS-arm64"))
        data["assets"][0]["digest"] = None
        self.assertFalse(select_release(data, "0.9.9", "macOS-arm64").url)
        data["prerelease"] = True
        self.assertIsNone(select_release(data, "0.9.9", "macOS-arm64"))

    def test_verified_staging(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            archive.writestr("Downloader/Downloader.exe", b"fixture")
            archive.writestr("Downloader/_internal/version.txt", b"1.0.0")
        data = buf.getvalue()
        with tempfile.TemporaryDirectory() as temp, patch("downloader.releases.requests.get") as get:
            get.return_value.__enter__.return_value.iter_content.return_value = [data]
            app = Path(temp) / "Downloader"
            release = Release("v1.0.0", "https://example.org", hashlib.sha256(data).hexdigest(), len(data))
            result = stage_update(release, app, lambda _: None, lambda: False)
            self.assertEqual((result / "Downloader.exe").read_bytes(), b"fixture")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                stage_update(Release("v1.0.0", release.url, "0" * 64, len(data)), app, lambda _: None, lambda: False)
            self.assertFalse(app.exists())

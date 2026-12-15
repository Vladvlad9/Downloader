"""Offline checks for the photo tool. No credentials or external requests."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QByteArray, QObject, QSettings, QSize, Signal
from PySide6.QtGui import QImage
from PySide6.QtNetwork import QHttpMultiPart, QNetworkReply
from PySide6.QtWidgets import QApplication, QFileDialog

from downloader.enhance_tab import EnhanceTab
from downloader.upscale import plan, png_pixels

APP = QApplication.instance() or QApplication([])


class Reply(QObject):
    finished = Signal()
    downloadProgress = Signal(int, int)

    def send(self, data, code=200):
        self.code = code
        self.data = data if isinstance(data, QByteArray) else QByteArray(json.dumps(data).encode())
        self.finished.emit()

    def abort(self):
        self.finished.emit()

    def attribute(self, key):
        return self.code

    def error(self):
        return QNetworkReply.NetworkError.NoError

    def readAll(self):
        return self.data


class EnhancementTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "тест.png"
        image = QImage(800, 640, QImage.Format.Format_RGB32)
        image.fill(0xffcc5555)
        image.setText("location", "private")
        self.assertTrue(image.save(str(self.path)))
        settings = QSettings(str(self.path.with_suffix(".ini")), QSettings.Format.IniFormat)
        settings.setValue("ilove_public_key", "test")
        self.tab = EnhanceTab(settings, lambda: None)
        self.addCleanup(self.tab.deleteLater)
        self.calls = []
        network = patch.object(self.tab.job, "network")
        self.network = network.start()
        self.addCleanup(network.stop)
        self.network.post.side_effect = self.network.get.side_effect = self.request
        self.tab.credits.network = self.network
        self.tab.load(self.path)
        self.assertFalse(self.calls)

    def request(self, request, body=None):
        self.calls.append((request, body))
        self.reply = Reply()
        return self.reply

    def test_balance_on_open_refresh_and_after_processing(self):
        self.tab.show()
        self.addCleanup(self.tab.close)
        for amount in (2480, 2460, 0):
            if amount == 2460:
                self.tab.finish("Готово")
            elif amount == 0:
                self.tab.reload_balance.click()
            self.assertFalse(self.tab.reload_balance.isEnabled())
            self.reply.send({"token": "token"})
            request, body = self.calls[-1]
            self.assertEqual(request.url().toString(), "https://api.ilovepdf.com/v1/info")
            self.assertIsNone(body)
            self.assertEqual(bytes(request.rawHeader("Authorization")), b"Bearer token")
            self.reply.send({"remaining_credits": amount})
            self.assertTrue(self.tab.balance.text().replace(" ", "").endswith(str(amount)))
            self.assertTrue(self.tab.reload_balance.isEnabled())
        self.assertEqual(self.tab.note.text(), "Готово")
        self.assertEqual(len(self.calls), 6)

    def test_balance_missing_key_and_invalid_response(self):
        self.tab.refresh_balance()
        self.reply.send({"token": "token"})
        self.reply.send({})
        self.assertIn("недоступен", self.tab.balance.text())
        self.assertTrue(self.tab.run.isEnabled())
        self.tab.settings.remove("ilove_public_key")
        self.tab.refresh_balance()
        self.assertFalse(self.tab.reload_balance.isEnabled())
        self.assertEqual(len(self.calls), 2)

    def test_credit_threshold_and_cancel(self):
        self.tab._balance_received(19)
        self.assertIn("Недостаточно", self.tab.balance.text())
        self.tab.run.click()
        self.assertFalse(self.calls)
        self.tab._balance_received(20)
        self.tab.run.click()
        self.tab._balance_received(0)
        self.assertTrue(self.tab.run.isEnabled())
        self.tab.run.click()
        self.assertFalse(self.tab.run.isEnabled())

    def test_zoom_uses_output_pixels(self):
        self.tab.ready(self.tab.source.scaled(1600, 1280))
        self.tab.zoom.click()
        view = self.tab.compare
        self.assertAlmostEqual(view.bounds().width() * view.devicePixelRatioF(), 1600)
        self.tab.zoom.click()
        self.assertLessEqual(view.bounds().width(), view.width())

    def test_export_matches_file_and_keeps_source(self):
        tab = EnhanceTab(self.tab.settings, lambda: None, "Конвертер")
        self.addCleanup(tab.deleteLater)
        original = self.path.read_bytes()
        tab.load(self.path)
        for fmt in ("PNG", "JPG", "WebP"):
            tab.format.setCurrentText(fmt)
            dest = self.path.with_name("export." + fmt.lower())
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(dest), "")):
                tab.save.click()
            self.assertEqual(dest.read_bytes(), bytes(tab.encoded))
            self.assertIn(str(dest.stat().st_size), tab.sizes.text().replace(" ", ""))
            self.assertEqual(QImage(str(dest)).size(), QSize(800, 640))
        self.assertEqual(original, self.path.read_bytes())
        self.assertIsNone(tab.job.reply)
        self.assertIsNone(tab.credits.reply)

    def test_background_removal_uses_separate_price_and_tool(self):
        tab = EnhanceTab(self.tab.settings, lambda: None, "Удаление фона")
        self.addCleanup(tab.deleteLater)
        tab.job.network = self.network
        tab.load(self.path)
        tab._balance_received(9)
        self.assertFalse(tab.run.isEnabled())
        tab._balance_received(10)
        tab.run.click()
        self.reply.send({"token": "token"})
        self.reply.send({"server": "api11.iloveimg.com", "task": "abc"})
        self.reply.send({"server_filename": "abc.png"})
        payload = json.loads(bytes(self.calls[-1][1]))
        self.assertEqual(payload["tool"], "removebackgroundimage")
        self.assertNotIn("multiplier", payload)
        tab.job.cancel()

    def test_sizes(self):
        self.assertEqual(plan(QSize(1080, 1350), 2560), (2, QSize(2048, 2560)))
        self.assertEqual(plan(QSize(1080, 1350), 3840), (4, QSize(3072, 3840)))
        for edge in (500, 3000):
            with self.assertRaises(ValueError):
                plan(QSize(edge, edge), 2560)

    def test_full_workflow_and_save(self):
        original = self.path.read_bytes()
        self.assertFalse(QImage.fromData(png_pixels(self.tab.compare.before)).text("location"))
        self.tab.run.click()
        self.reply.send({"token": "token"})
        self.reply.send({"server": "api11.ilovepdf.com", "task": "abc"})
        self.assertIsInstance(self.calls[-1][1], QHttpMultiPart)
        self.reply.send({"server_filename": "abc.png"})
        self.assertEqual(json.loads(bytes(self.calls[-1][1]))["multiplier"], 4)
        self.reply.send({"status": "TaskSuccess"})
        self.assertTrue(self.calls[-1][0].url().path().endswith("download/abc"))
        result = QImage(3200, 2560, QImage.Format.Format_RGB32)
        result.fill(0xff5533aa)
        self.reply.send(png_pixels(result))
        self.assertEqual(self.tab.compare.after.size(), QSize(2560, 2048))
        copy = self.path.with_name("copy.png")
        for path in (self.path, copy):
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
                self.tab.save.click()
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(QImage(str(copy)).size(), QSize(2560, 2048))

    def test_cancel_and_invalid_key(self):
        self.tab.run.click()
        self.tab.run.click()
        self.assertTrue(self.tab.pick.isEnabled())
        self.assertIsNone(self.tab.job.reply)
        self.tab.run.click()
        self.reply.send({}, 401)
        self.assertIn("Public Key", self.tab.note.text())
        self.assertTrue(self.tab.pick.isEnabled())

    def test_image_worker_receives_upload_and_followup_requests(self):
        self.tab.run.click()
        self.reply.send({"token": "token"})
        self.reply.send({"server": "api34g.iloveimg.com", "task": "abc"})
        self.reply.send({"server_filename": "abc.png"})
        self.reply.send({"status": "TaskSuccess"})
        self.assertEqual([request.url().toString() for request, _ in self.calls[2:]], [
            "https://api34g.iloveimg.com/v1/upload",
            "https://api34g.iloveimg.com/v1/process",
            "https://api34g.iloveimg.com/v1/download/abc",
        ])
        self.tab.job.cancel()

    def test_unexpected_response_identifies_stage(self):
        self.tab.run.click()
        self.reply.send({"token": "token"})
        self.reply.send({})
        self.assertIn("start", self.tab.note.text())
        self.assertNotIn("баланс", self.tab.note.text())

    def test_untrusted_host_is_rejected(self):
        self.tab.run.click()
        self.reply.send({"token": "token"})
        self.reply.send({"server": "api.ilovepdf.com.invalid", "task": "xyz"})
        self.assertEqual(len(self.calls), 2)
        self.assertTrue(self.tab.pick.isEnabled())

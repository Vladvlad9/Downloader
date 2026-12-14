"""Offline integration checks: real worker, byte transfer, cancellation and GUI."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import psutil
from PySide6.QtCore import QEventLoop, QSettings, QTimer
from PySide6.QtWidgets import QApplication

from downloader.controller import DownloadController, kill_process_tree
from downloader.download import build_arguments, validate_url
from downloader.library import Library
from downloader.window import MainWindow


APP = QApplication.instance() or QApplication([])


class UrlTests(unittest.TestCase):
    def test_video_links(self):
        for url in (
            "https://www.youtube.com/watch?v=abc&list=some-list",
            "https://youtube.com/shorts/abc",
            "https://youtu.be/abc",
            "https://www.tiktok.com/@creator/video/12345",
            "https://vm.tiktok.com/AbC123/",
        ):
            with self.subTest(url=url):
                self.assertEqual(validate_url(url), url)
        self.assertEqual(validate_url(" youtu.be/abc#fragment "), "https://youtu.be/abc")

    def test_rejects_non_video_and_misleading_links(self):
        for url in (
            "", "https://youtube.com.evil.example/watch?v=abc",
            "https://youtube.com@evil.example/watch?v=abc", "https://youtube.com/playlist?list=x",
            "https://www.instagram.com/reel/AbC_123/",
            "https://www.instagram.com/p/AbC_123/",
            "https://www.instagram.com/some-profile/", "file:///tmp/video.mp4",
            "https://youtube.com:bad/watch?v=x", "https://[broken/watch?v=x",
            "https://youtu.be/a b", "https://user@youtube.com/watch?v=abc",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                validate_url(url)


class WorkerTests(unittest.TestCase):
    def _run(self, controller, arguments, cancel_after=None):
        results, logs, progress = [], [], []
        loop = QEventLoop()
        controller.completed.connect(lambda *args: (results.append(args), loop.quit()))
        controller.log.connect(logs.append)
        controller.progress.connect(progress.append)
        timeout = QTimer()
        timeout.setSingleShot(True)
        timeout.timeout.connect(loop.quit)
        timeout.start(15000)
        controller.start(arguments)
        cancel_timer = QTimer()
        if cancel_after is not None:
            cancel_timer.setSingleShot(True)
            cancel_timer.timeout.connect(controller.cancel)
            cancel_timer.start(cancel_after)
        loop.exec()
        timeout.stop()
        cancel_timer.stop()
        if controller.running:
            controller.cancel()
            controller.process.waitForFinished(3000)
            self.fail("Worker did not complete in 15 seconds")
        self.assertEqual(len(results), 1, logs)
        return results[0], logs, progress

    def _fixture(self, folder):
        # A controlled binary payload tests transport, not codec/playback behavior.
        source = folder / "source.bin"
        source.write_bytes(b"offline download fixture\n" * 5000)
        info = folder / "info.json"
        info.write_text(json.dumps({
            "id": "fixture", "title": "Проверка загрузки", "ext": "mp4",
            "url": source.as_uri(), "extractor": "generic",
            "webpage_url": "https://youtu.be/fixture",
        }), encoding="utf-8")
        arguments = build_arguments("https://youtu.be/fixture", folder / "result", None, {})
        # Only the test enables file://. The app always accepts platform URLs only.
        arguments = arguments[:-2] + ["--enable-file-urls", "--load-info-json", str(info)]
        return source, arguments

    def test_real_worker_download_progress_and_existing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            source, arguments = self._fixture(Path(directory))
            for attempt in range(2):
                controller = DownloadController()
                result, logs, progress = self._run(controller, arguments)
                self.assertEqual(result[0], "success", logs)
                output = Path(result[1])
                self.assertEqual(output.read_bytes(), source.read_bytes())
                if attempt == 0:
                    self.assertTrue(progress, logs)
                    modified = output.stat().st_mtime_ns
                else:
                    self.assertEqual(output.stat().st_mtime_ns, modified)

    def test_cancellation(self):
        with tempfile.TemporaryDirectory() as directory:
            _, arguments = self._fixture(Path(directory))
            result, _, _ = self._run(DownloadController(), arguments + ["--limit-rate", "1K"], 800)
            self.assertEqual(result[0], "cancelled")

    def test_cancel_before_worker_has_started(self):
        with tempfile.TemporaryDirectory() as directory:
            _, arguments = self._fixture(Path(directory))
            result, _, _ = self._run(DownloadController(), arguments + ["--limit-rate", "1K"], 0)
            self.assertEqual(result[0], "cancelled")

    def test_worker_failure_is_reported(self):
        result, _, _ = self._run(DownloadController(), ["--ignore-config", "--this-option-does-not-exist"])
        self.assertEqual(result[0], "error")

    def test_process_tree_cancellation(self):
        with tempfile.TemporaryDirectory() as directory:
            pidfile = Path(directory) / "child.pid"
            script = (
                "import subprocess, sys, time; from pathlib import Path; "
                "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
                "Path(sys.argv[1]).write_text(str(p.pid)); time.sleep(60)"
            )
            parent = subprocess.Popen([sys.executable, "-c", script, str(pidfile)])
            child = None
            try:
                deadline = time.monotonic() + 5
                while not pidfile.exists() and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertTrue(pidfile.exists())
                child = psutil.Process(int(pidfile.read_text()))
                kill_process_tree(parent.pid)
                parent.wait(timeout=5)
                deadline = time.monotonic() + 3
                while child.is_running() and child.status() != psutil.STATUS_ZOMBIE and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertTrue(not child.is_running() or child.status() == psutil.STATUS_ZOMBIE)
            finally:
                if parent.poll() is None:
                    parent.kill()
                    parent.wait(timeout=5)
                if child and child.is_running():
                    try:
                        child.kill()
                    except psutil.NoSuchProcess:
                        pass


class WindowTests(unittest.TestCase):
    def test_home_routes_supported_links(self):
        window = MainWindow()
        self.addCleanup(window.close)
        for platform, url in (
            ("YouTube", "youtu.be/abc"),
            ("TikTok", "vm.tiktok.com/AbC123/"),
            ("Instagram", "www.instagram.com/p/AbC_123/"),
            ("Twitch", "clips.twitch.tv/Abc"),
            ("SoundCloud", "soundcloud.com/artist/track"),
        ):
            with self.subTest(platform=platform):
                window.home_button.click()
                target = window.photos if platform == "Instagram" else window
                with patch.object(target.preview, "start") as start:
                    window.home_url.setText(url)
                    window._submit_home()
                    start.assert_called_once()
                self.assertEqual(window.heading.text(), platform)
                self.assertEqual(target.url.text(), "https://" + url)
        window.home_button.click()
        window.home_url.setText("example.com")
        window._submit_home()
        self.assertTrue(window.home_note.text())
        self.assertIs(window.pages.currentWidget(), window.home)

    def test_history_and_favorites_are_independent(self):
        with tempfile.TemporaryDirectory() as folder:
            settings = QSettings(str(Path(folder) / "library.ini"), QSettings.Format.IniFormat)
            library = Library(settings)
            path = str(Path(folder) / "тест.mp4")
            library.record(path)
            library.record(path)
            library.toggle(path)
            self.assertEqual(Library(settings).history, [path])
            library.clear()
            restored = Library(settings)
            self.assertEqual(restored.history, [])
            self.assertEqual(restored.favorites, [path])

    def test_invalid_input_never_starts_worker(self):
        window = MainWindow()
        try:
            window.url.setText("https://example.com/video")
            with patch.object(window.controller, "start") as start:
                window.download_button.click()
                start.assert_not_called()
            self.assertIn("отдельное видео", window.status.text())
            self.assertTrue(window.download_button.isEnabled())
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()

"""Exercise theme selection without changing the user's settings."""

import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication, QPushButton

from downloader.design import DEFAULT_THEME, THEMES
from downloader.window import MainWindow

APP = QApplication.instance() or QApplication([])


class ThemeTests(unittest.TestCase):
    def test_preview_cancel_and_restore(self):
        with tempfile.TemporaryDirectory() as folder:
            settings = QSettings(folder + "/test.ini", QSettings.Format.IniFormat)
            settings.setValue("appearance/theme", "unknown")
            with patch("downloader.window.QSettings", return_value=settings):
                window = MainWindow()
                self.addCleanup(window.close)
                self.assertEqual(window.theme_name, DEFAULT_THEME)
                previews = []

                def choose(names, action):
                    dialog = APP.activeModalWidget()
                    buttons = {b.text(): b for b in dialog.findChildren(QPushButton)}
                    try:
                        for name in names:
                            buttons[name].click()
                            previews.append(window.styleSheet())
                        buttons[action].click()
                    finally:
                        if dialog.isVisible():
                            dialog.reject()

                QTimer.singleShot(0, lambda: choose([*THEMES, "Graphite"], "Отмена"))
                window._show_settings()
                self.assertEqual(previews[:4], [theme.stylesheet() for theme in THEMES.values()])
                self.assertEqual(window.theme_name, DEFAULT_THEME)
                QTimer.singleShot(0, lambda: choose(["Ocean"], "Сохранить"))
                window._show_settings()
                restored = MainWindow()
                self.addCleanup(restored.close)
                self.assertEqual(restored.theme_name, "Ocean")

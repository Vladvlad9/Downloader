"""The first screen: one link, one download, clear progress and errors."""

import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QEvent, QProcess, QSettings, QSize, QStandardPaths, QTimer, Qt, QUrl
from PySide6.QtGui import QCloseEvent, QDesktopServices
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QBoxLayout, QButtonGroup, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QMenu, QPlainTextEdit, QProgressBar, QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)

from downloader.clip_editor import ClipEditor
from downloader.controller import DownloadController
from downloader.download import build_arguments, find_tools, preview_arguments, validate_url, video_platform
from downloader.photo_tab import PhotoTab
from downloader.photos import shortcode
from downloader.icons import sidebar_icon
from downloader.queue import DownloadQueue
from downloader.size_estimate import estimate_bytes, size_label
from downloader.thumbnails import Thumbnails
from downloader.track_player import TrackPlayer
from downloader.updater import UpdaterDialog, engine_version


PLATFORMS = ("TikTok", "YouTube", "Instagram", "Twitch", "SoundCloud")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Downloader")
        self.resize(940, 630)
        self.setMinimumSize(780, 530)
        self._close_when_finished = False
        self.settings = QSettings("Downloader", "Downloader")
        self._video_platform = "YouTube"
        self._session_videos: dict[str, str] = {}
        self.controller = DownloadController(self)
        self.preview = DownloadController(self)
        self.preview_timeout = QTimer(self)
        self.preview_timeout.setSingleShot(True)
        self.preview_timeout.setInterval(45_000)
        self.preview_timeout.timeout.connect(self.preview.cancel)
        self.preview.preview.connect(self._display_preview)
        self.preview.completed.connect(self._preview_finished)
        self.thumbnails = Thumbnails(self)
        self.queue = DownloadQueue(self)
        self._preview_key = None
        self._preview_data = None
        self._extra_height = None
        self.controller.progress.connect(self._show_progress)
        self.controller.title.connect(self._show_title)
        self.controller.log.connect(self._log)
        self.controller.completed.connect(self._completed)

        shell = QWidget()
        shell.setObjectName("shell")
        self.setCentralWidget(shell)
        frame = QHBoxLayout(shell)
        frame.setContentsMargins(0, 0, 0, 0)
        frame.setSpacing(0)

        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(190)
        navigation = QVBoxLayout(sidebar)
        navigation.setContentsMargins(16, 24, 16, 20)
        navigation.setSpacing(8)
        brand = QLabel("Downloader")
        brand.setObjectName("brand")
        navigation.addWidget(brand)
        navigation.addSpacing(15)
        frame.addWidget(sidebar)

        pages = QStackedWidget()
        frame.addWidget(pages, 1)
        content = QWidget()
        self.video_page = content
        pages.addWidget(content)
        self.photos = PhotoTab(self.queue, self.settings)
        pages.addWidget(self.photos)

        group = QButtonGroup(sidebar)
        self.platform_buttons = group
        for index, title in enumerate(PLATFORMS):
            button = QPushButton("Instagram · Фото" if title == "Instagram" else title)
            button.setIcon(sidebar_icon(title))
            button.setIconSize(QSize(20, 20))
            button.setObjectName("navigation")
            button.setCheckable(True)
            group.addButton(button, index)
            navigation.addWidget(button)
        group.button(1).setChecked(True)
        group.idClicked.connect(lambda index: self._select_platform(pages, index))
        navigation.addStretch()
        self.queue_status = QLabel()
        self.queue_status.setTextFormat(Qt.TextFormat.PlainText)
        self.queue_status.setWordWrap(True)
        self.queue_status.setObjectName("muted")
        navigation.addWidget(self.queue_status)
        self.clear_queue = QPushButton("Очистить очередь")
        self.clear_queue.clicked.connect(self.queue.clear)
        navigation.addWidget(self.clear_queue)
        self.queue.changed.connect(self._show_queue)
        self._show_queue()
        settings_button = QPushButton("Настройки")
        settings_button.setIcon(sidebar_icon("Настройки"))
        settings_button.setIconSize(QSize(20, 20))
        settings_button.setObjectName("navigation")
        settings_button.clicked.connect(self._show_settings)
        navigation.addWidget(settings_button)

        self.photos.controller.completed.connect(self._finish_close)
        self.photos.preview.completed.connect(self._finish_close)
        self.queue.attach(self.controller)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(14)
        composer = QWidget()
        self.link_composer = composer
        self._compact_link = False
        composer.setObjectName("linkComposer")
        composer_layout = QVBoxLayout(composer)
        composer_layout.setContentsMargins(14, 12, 14, 12)
        composer_layout.setSpacing(10)
        self.url = QLineEdit()
        self.url.setObjectName("linkInput")
        self.url.setAccessibleName("Ссылка на видео")
        self.url.setPlaceholderText("Вставь ссылку на видео YouTube")
        self.url.setClearButtonEnabled(True)
        self.url.returnPressed.connect(self._start)
        self.url.textChanged.connect(self._invalidate_preview)
        composer_layout.addWidget(self.url)

        self.output_modes = QWidget()
        mode_layout = QHBoxLayout(self.output_modes)
        mode_layout.setContentsMargins(0, 0, 0, 0)
        mode_layout.setSpacing(4)
        self.output_options = QButtonGroup(self.output_modes)
        for index, label in enumerate(("Видео", "Только аудио · MP3")):
            button = QPushButton(label)
            button.setObjectName("qualityOption")
            button.setCheckable(True)
            self.output_options.addButton(button, index)
            mode_layout.addWidget(button)
        self.output_options.button(0).setChecked(True)
        self.output_options.idClicked.connect(self._update_output_mode)
        self.orientations = QWidget()
        orientation_layout = QHBoxLayout(self.orientations)
        orientation_layout.setContentsMargins(8, 0, 0, 0)
        self.orientation_options = QButtonGroup(self.orientations)
        for index, label in enumerate(("Альбомная", "Портретная")):
            button = QPushButton(label)
            button.setObjectName("qualityOption")
            button.setCheckable(True)
            self.orientation_options.addButton(button, index)
            orientation_layout.addWidget(button)
        self.orientation_options.idClicked.connect(self._change_orientation)
        self.orientations.hide()
        mode_layout.addWidget(self.orientations)
        mode_layout.addStretch()
        self.output_modes.hide()
        composer_layout.addWidget(self.output_modes)

        self.link_actions = QWidget()
        composer_actions = QHBoxLayout(self.link_actions)
        composer_actions.setContentsMargins(0, 0, 0, 0)
        self.quality_options = QButtonGroup(composer)
        self.quality_options.idClicked.connect(self._select_quality)
        self.format_buttons = QWidget()
        self.formats_layout = QHBoxLayout(self.format_buttons)
        self.formats_layout.setContentsMargins(0, 0, 0, 0)
        self.formats_layout.setSpacing(4)
        self._add_quality_button(0)
        composer_actions.addWidget(self.format_buttons)
        self.extra_quality = QPushButton("Ещё")
        self.extra_quality.setObjectName("qualityOption")
        self.extra_quality.setCheckable(True)
        self.extra_quality.hide()
        self.extra_quality_menu = QMenu(self.extra_quality)
        self.extra_quality.setMenu(self.extra_quality_menu)
        composer_actions.addWidget(self.extra_quality)
        composer_actions.addStretch()
        self.inspect_button = QPushButton("Предпросмотр")
        self.inspect_button.clicked.connect(self._request_preview)
        composer_actions.addWidget(self.inspect_button)
        self.download_button = QPushButton("Скачать видео ↓")
        self.download_button.setObjectName("primary")
        self.download_button.clicked.connect(self._start)
        self.download_button.hide()
        composer_actions.addWidget(self.download_button)
        composer_layout.addWidget(self.link_actions)
        composer.installEventFilter(self)
        self.url.installEventFilter(self)

        download_location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        self.default_video_folder = str(Path(download_location or Path.home()) / "Downloader")

        self.preview_card = QWidget()
        self.preview_card.setObjectName("previewCard")
        self.preview_card.setFixedWidth(420)
        card_layout = QVBoxLayout(self.preview_card)
        card_layout.setContentsMargins(18, 16, 18, 16)
        card_layout.setSpacing(10)
        self.preview_title = QLabel()
        self.preview_title.setObjectName("previewTitle")
        self.preview_title.setTextFormat(Qt.TextFormat.PlainText)
        self.preview_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_title.setWordWrap(True)
        self.preview_title.hide()
        card_layout.addWidget(self.preview_title)
        self.cover = QLabel()
        self.cover.setObjectName("videoCover")
        self.cover.setFixedSize(384, 216)
        self.cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cover.hide()
        card_layout.addWidget(self.cover, 0, Qt.AlignmentFlag.AlignHCenter)
        self.preview_text = QLabel()
        self.preview_text.setTextFormat(Qt.TextFormat.PlainText)
        self.preview_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_text.setWordWrap(True)
        card_layout.addWidget(self.preview_text)
        layout.addWidget(self.preview_card, 1, Qt.AlignmentFlag.AlignCenter)
        self.preview_card.hide()

        self.result = QWidget()
        self.result.setObjectName("videoResult")
        result_layout = QVBoxLayout(self.result)
        result_layout.setContentsMargins(0, 0, 0, 0)
        self.standard_result = QWidget()
        standard_layout = QVBoxLayout(self.standard_result)
        standard_layout.setContentsMargins(0, 0, 0, 0)
        result_layout.addWidget(self.standard_result, 1)
        self.result_title = QLabel()
        self.result_title.setTextFormat(Qt.TextFormat.PlainText)
        self.result_title.setWordWrap(True)
        standard_layout.addWidget(self.result_title)
        self.result_body = QBoxLayout(QBoxLayout.Direction.TopToBottom)
        self.result_body.setSpacing(12)
        standard_layout.addLayout(self.result_body, 1)
        self.video = QVideoWidget()
        self.video.setMinimumHeight(160)
        self.result_body.addWidget(self.video, 1)
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.video)
        self.player.errorOccurred.connect(self._playback_error)
        result_actions = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.result_actions = result_actions
        self.play_button = QPushButton("Воспроизвести")
        self.play_button.clicked.connect(self._toggle_playback)
        self.player.playbackStateChanged.connect(self._playback_state_changed)
        result_actions.addWidget(self.play_button)
        external = QPushButton("Открыть в плеере")
        external.clicked.connect(lambda: QDesktopServices.openUrl(self.player.source()))
        result_actions.addWidget(external)
        reveal = QPushButton("Открыть в папке")
        reveal.clicked.connect(self._reveal_video)
        result_actions.addWidget(reveal)
        self.edit_clip = QPushButton("Редактировать клип")
        self.edit_clip.clicked.connect(self._edit_current_clip)
        self.edit_clip.hide()
        result_actions.addWidget(self.edit_clip)
        self.result_body.addLayout(result_actions)
        self.track_player = TrackPlayer(self.player, self.audio, self._reveal_video)
        self.track_player.hide()
        result_layout.addWidget(self.track_player, 1, Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.result, 1)
        self.result.hide()
        self.result_spacer = QWidget()
        layout.addWidget(self.result_spacer, 1)

        self.activity = QWidget()
        activity_layout = QVBoxLayout(self.activity)
        activity_layout.setContentsMargins(0, 0, 0, 0)
        actions = QHBoxLayout()
        self.cancel_button = QPushButton("Отменить")
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self._cancel)
        actions.addWidget(self.cancel_button)
        actions.addStretch()
        activity_layout.addLayout(actions)

        self.video_title = QLabel("Готово к загрузке")
        self.video_title.setWordWrap(True)
        self.video_title.setTextFormat(Qt.TextFormat.PlainText)
        activity_layout.addWidget(self.video_title)
        self.progress = QProgressBar()
        self.progress.setValue(0)
        activity_layout.addWidget(self.progress)
        self.status = QLabel("Вставь ссылку и выбери, куда сохранить файл.")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        activity_layout.addWidget(self.status)
        self.logs = QPlainTextEdit()
        self.logs.setReadOnly(True)
        self.logs.setMaximumBlockCount(300)
        self.logs.setFixedHeight(64)
        self.logs.setPlaceholderText("Здесь появятся подробности загрузки.")
        activity_layout.addWidget(self.logs)
        layout.addWidget(self.activity)
        self.activity.hide()
        layout.addWidget(composer)
        self.setStyleSheet("""
            QWidget#shell { background: #191b22; }
            QWidget#sidebar { background: #22252f; border-right: 1px solid #343844; }
            QWidget#previewCard { background: #22252f; border: 1px solid #414655; border-radius: 12px; }
            QWidget#linkComposer { background: #242733; border: 1px solid #45495c; border-radius: 16px; }
            QLabel { color: #eef0f7; font-size: 13px; }
            QLabel#brand { color: #c1b6ff; font-size: 18px; font-weight: 700; }
            QCheckBox { color: #eef0f7; }
            QLabel#previewTitle { font-size: 19px; font-weight: 650; }
            QLabel#heading { font-size: 26px; font-weight: 600; }
            QLabel#muted { color: #a7adbd; }
            QLineEdit, QComboBox, QPlainTextEdit {
                background: #22252f; color: #eef0f7; border: 1px solid #414655;
                border-radius: 8px; padding: 8px; selection-background-color: #51488b;
            }
            QComboBox QAbstractItemView { background: #272a35; color: #eef0f7; }
            QLineEdit:focus, QComboBox:focus { border-color: #a499f3; }
            QLineEdit#linkInput {
                background: transparent; border: 0; padding: 6px 4px;
                min-height: 34px; font-size: 15px;
            }
            QPushButton {
                color: #eef0f7; background: #303443; border: 1px solid #414655;
                border-radius: 8px; padding: 9px 14px;
            }
            QDialog#settingsDialog { background: #191b22; }
            QMenu { background: #272a35; color: #eef0f7; }
            QMenu::item:selected { background: #494064; }
            QPushButton:hover { background: #3a4053; }
            QPushButton:disabled { color: #999eac; background: #282b35; }
            QPushButton#navigation { text-align: left; background: transparent; border: 0; }
            QPushButton#navigation:hover { background: #303443; }
            QPushButton#navigation:checked { background: #3f385d; color: #eee8ff; }
            QPushButton#qualityOption { background: #22252f; padding: 6px 10px; }
            QPushButton#qualityOption:hover { border-color: #a499f3; }
            QPushButton#qualityOption:checked { background: #494064; color: #f0e9ff; border-color: #a499f3; }
            QPushButton#primary { background: #b8a8ff; color: #201a36; font-weight: 700; }
            QPushButton#primary:hover { background: #d0c4ff; }
            QPushButton#primary:disabled { background: #555065; color: #eeebf7; }
            QProgressBar {
                background: #252834; color: #ffffff; border: 1px solid #414655;
                border-radius: 6px; min-height: 18px; text-align: center;
            }
            QProgressBar::chunk { background: #6558a8; border-radius: 5px; }
            QPlainTextEdit { font-family: monospace; font-size: 12px; }
        """)
        self._style_video_page(portrait=False)
        self.link_timer = QTimer(self)
        self.link_timer.setSingleShot(True)
        self.link_timer.setInterval(350)
        self.link_timer.timeout.connect(self._preview_edited_link)
        for field in (self.url, self.photos.url):
            field.textEdited.connect(lambda text, editor=field: self._schedule_link_preview(editor, text))
            field.returnPressed.connect(self.link_timer.stop)
        self.inspect_button.clicked.connect(self.link_timer.stop)
        self.photos.inspect_button.clicked.connect(self.link_timer.stop)
        self.url.setFocus()

    def _select_platform(self, pages: QStackedWidget, index: int) -> None:
        platform = PLATFORMS[index]
        if platform == "Instagram":
            self.player.pause()
            pages.setCurrentWidget(self.photos)
            return
        pages.setCurrentIndex(0)
        self._video_platform = platform
        self._invalidate_preview()
        self._style_video_page(platform == "TikTok")
        media = {"Twitch": "клип", "SoundCloud": "трек"}.get(platform, "видео")
        self.url.setPlaceholderText(f"Вставь ссылку на {media} {platform}")
        self._clear_result()
        if not self.controller.running:
            self.activity.hide()
            self._show_result()

    def _style_video_page(self, portrait: bool) -> None:
        self.preview_card.setFixedWidth(252 if portrait else 420)
        self.cover.setFixedSize(QSize(153, 272) if portrait else QSize(384, 216))
        self.video.setMaximumWidth(220 if portrait else 16777215)
        direction = QBoxLayout.Direction
        self.result_body.setDirection(direction.LeftToRight if portrait else direction.TopToBottom)
        self.result_actions.setDirection(direction.TopToBottom if portrait else direction.LeftToRight)
        self.result.setMaximumWidth(430 if portrait else 16777215)
        alignment = Qt.AlignmentFlag.AlignHCenter if portrait else Qt.Alignment()
        self.video_page.layout().setAlignment(self.result, alignment)
        self.video_page.setObjectName("shortVideoPage" if portrait else "youtubePage")
        self.video_page.setStyleSheet("""
            QWidget#shortVideoPage { background: #101117; }
            QWidget#previewCard, QWidget#linkComposer {
                background: #191b24; border: 1px solid #3b4651; border-radius: 16px;
            }
            QLabel#videoCover { background: #0b0c11; border-radius: 10px; }
            QLabel#previewTitle, QWidget#videoResult QLabel { color: #f5f7fa; }
            QPushButton#primary {
                background: #65ddd0; color: #102324; border: 1px solid #65ddd0;
            }
            QPushButton#primary:hover { background: #a0f1e8; }
            QPushButton#qualityOption:checked {
                background: #203d41; color: #a0f1e8; border-color: #52b7ae;
            }
            QProgressBar::chunk { background: #248b86; }
        """ if portrait else """
            QWidget#youtubePage { background: #171719; }
            QWidget#previewCard, QWidget#linkComposer {
                background: #222224; border: 1px solid #424247; border-radius: 14px;
            }
            QLabel#videoCover { background: #101012; border-radius: 8px; }
            QLabel#previewTitle, QWidget#videoResult QLabel { color: #fafafa; }
            QPushButton#primary {
                background: #e33745; color: white; border: 1px solid #e33745;
            }
            QPushButton#primary:hover { background: #bd2835; }
            QPushButton#qualityOption:checked {
                background: #4a282f; color: #ffd6da; border-color: #e36772;
            }
            QProgressBar::chunk { background: #bc303c; }
        """)
        if self._video_platform == "Twitch":
            self.video_page.setStyleSheet("""
                QWidget#youtubePage { background: #17141e; }
                QWidget#previewCard, QWidget#linkComposer {
                    background: #241e31; border: 1px solid #554268; border-radius: 14px;
                }
                QPushButton#primary { background: #9e6aff; color: #160c28; }
                QPushButton#primary:hover { background: #bc97ff; }
                QPushButton#qualityOption:checked { background: #4a3167; border-color: #9e6aff; }
                QProgressBar::chunk { background: #8650e5; }
            """)


    def _schedule_link_preview(self, field: QLineEdit, text: str) -> None:
        self._edited_link = (field, text, self.platform_buttons.checkedId())
        self.link_timer.start()

    def _preview_edited_link(self) -> None:
        edited_field, text, original_platform = self._edited_link
        if edited_field.text() != text or self.platform_buttons.checkedId() != original_platform:
            return

        try:
            code = shortcode(text)
        except ValueError:
            try:
                url = validate_url(text)
            except ValueError:
                return
            platform = PLATFORMS.index(video_platform(url))
            field, preview, request = self.url, self.preview, self._request_preview
        else:
            url = f"https://www.instagram.com/p/{code}/"
            platform = PLATFORMS.index("Instagram")
            field, preview, request = self.photos.url, self.photos.preview, self.photos._request_preview

        if original_platform != platform:
            self.platform_buttons.button(platform).click()
        field.setText(url)
        field.setFocus()
        if not preview.running:
            request()
        else:
            def preview_latest(*_):
                if (not self._close_when_finished and field.text() == url
                        and self.platform_buttons.checkedId() == platform):
                    request()

            preview.completed.connect(preview_latest, Qt.ConnectionType.SingleShotConnection)

    def _show_settings(self) -> None:
        dialog = QDialog(self)
        dialog.setObjectName("settingsDialog")
        dialog.setWindowTitle("Настройки")
        dialog.setMinimumWidth(520)
        form = QFormLayout(dialog)
        folders = {}
        for label, key, default in (
            ("Папка для видео", "video_folder", self.default_video_folder),
            ("Папка для фото", "photo_folder", self.photos.default_folder),
        ):
            path = QLineEdit(self.settings.value(key, default, type=str))
            folders[key] = (path, default)
            browse = QPushButton("Выбрать…")
            browse.clicked.connect(lambda checked=False, editor=path: self._pick_setting_folder(dialog, editor))
            row = QHBoxLayout()
            row.addWidget(path, 1)
            row.addWidget(browse)
            form.addRow(label, row)

        version_label = QLabel(engine_version())
        update_button = QPushButton("Обновление…")
        update_row = QHBoxLayout()
        update_row.addWidget(version_label, 1)
        update_row.addWidget(update_button)
        form.addRow("Версия yt-dlp", update_row)

        busy = self._workers_running() or self.queue.active or self.queue.pending
        if busy:
            update_button.setEnabled(False)
            notice = QLabel("Обновление доступно, когда очередь и предпросмотр завершатся.")
            notice.setWordWrap(True)
            form.addRow(notice)

        def open_updater():
            if self._workers_running() or self.queue.active or self.queue.pending:
                return
            updater = UpdaterDialog(dialog)
            updater.exec()
            version_label.setText(engine_version())
            updater.deleteLater()

        update_button.clicked.connect(open_updater)
        save = QPushButton("Сохранить")
        save.setObjectName("primary")
        save.clicked.connect(dialog.accept)
        form.addRow(save)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            for key, (path, default) in folders.items():
                self.settings.setValue(key, path.text().strip() or default)

    @staticmethod
    def _pick_setting_folder(dialog: QDialog, editor: QLineEdit) -> None:
        folder = QFileDialog.getExistingDirectory(dialog, "Папка для загрузок", editor.text())
        if folder:
            editor.setText(folder)

    def _clear_result(self) -> None:
        self.result.hide()
        self.result_spacer.show()
        self.player.stop()
        self.player.setSource(QUrl())

    def _show_result(self) -> None:
        path = self._session_videos.get(self._video_platform)
        if path and Path(path).is_file():
            track = self._video_platform == "SoundCloud"
            self.standard_result.setVisible(not track)
            self.track_player.setVisible(track)
            if track:
                self.track_player.load(Path(path))
            self.result_title.setText(Path(path).name)
            is_video = Path(path).suffix.lower() != ".mp3"
            self.video.setVisible(is_video)
            self.edit_clip.setVisible(is_video and self._video_platform == "Twitch" and bool(find_tools()["ffmpeg"]))
            self.play_button.setEnabled(True)
            self.result_spacer.hide()
            self.result.show()
            self.player.setSource(QUrl.fromLocalFile(path))
            if self._preview_key is None and not self.link_timer.isActive():
                self._compact_link = True
                self._set_link_expanded(False)

    def _set_link_expanded(self, expanded: bool) -> None:
        self.link_actions.setVisible(expanded)
        margin = 12 if expanded else 4
        self.link_composer.layout().setContentsMargins(14, margin, 14, margin)

    def eventFilter(self, watched, event):
        if self._compact_link:
            if watched is self.link_composer:
                if event.type() == QEvent.Type.Enter:
                    self._set_link_expanded(True)
                elif event.type() == QEvent.Type.Leave:
                    self._set_link_expanded(False)
            elif watched is self.url and event.type() == QEvent.Type.FocusIn:
                if event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason):
                    self._set_link_expanded(True)
        return super().eventFilter(watched, event)

    def _edit_current_clip(self) -> None:
        source = self.player.source().toLocalFile()
        ffmpeg = find_tools()["ffmpeg"]
        if not source or not ffmpeg or not Path(source).is_file():
            return
        self.player.pause()
        editor = ClipEditor(Path(source), ffmpeg, self)
        editor.exec()
        editor.deleteLater()

    def _toggle_playback(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _reveal_video(self) -> None:
        source = self.player.source().toLocalFile()
        if not source:
            return
        path = Path(source)
        if path.is_file():
            if sys.platform == "darwin" and QProcess.startDetached("/usr/bin/open", ["-R", str(path)])[0]:
                return
            if sys.platform == "win32" and QProcess.startDetached("explorer.exe", ["/select,", str(path)])[0]:
                return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))

    def _playback_state_changed(self, state: QMediaPlayer.PlaybackState) -> None:
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.play_button.setText("Пауза" if playing else "Воспроизвести")

    def _playback_error(self, error: QMediaPlayer.Error, message: str) -> None:
        if error != QMediaPlayer.Error.NoError:
            if self._video_platform == "SoundCloud":
                self.track_player.show_error(message)
            self.play_button.setEnabled(False)
            self.result_title.setText("Открой видео в системном плеере: " + message)

    def _show_queue(self) -> None:
        count = len(self.queue.pending)
        active = self.queue.active
        self.queue_status.setVisible(bool(active or count))
        self.queue_status.setText(f"Скачивается: {active[0]}\nВ очереди: {count}" if active else f"В очереди: {count}")
        self.clear_queue.setVisible(count > 0)
        if hasattr(self, "download_button"):
            self._update_output_mode()

    def _audio_only(self) -> bool:
        return self._video_platform == "SoundCloud" or self.output_options.checkedId() == 1

    def _update_output_mode(self) -> None:
        audio_only = self._audio_only()
        self.format_buttons.setVisible(not audio_only)
        self.orientations.setVisible(not audio_only and self._twitch_orientation() is not None)
        self.extra_quality.setVisible(not audio_only and bool(self._preview_data) and
                                      bool(self.extra_quality_menu.actions()))
        if self.queue.active:
            self.download_button.setText("Аудио в очередь" if audio_only else "В очередь")
        else:
            self.download_button.setText("Скачать MP3 ↓" if audio_only else "Скачать видео ↓")
        self._refresh_size_estimate()

    def _selected_height(self) -> int | None:
        return self._extra_height or self.quality_options.checkedId() or None

    def _refresh_size_estimate(self) -> None:
        data = self._preview_data
        if data is None:
            return
        duration = int(data.get("duration") or 0)
        minutes, seconds = divmod(duration, 60)
        prefix = f"{minutes}:{seconds:02d} · " if duration else ""
        result = estimate_bytes(
            {**data, "formats": self._selected_formats()}, self._selected_height(), self._preview_can_merge,
            audio_only=self._audio_only(),
        )
        artist = data.get("artist") if self._video_platform == "SoundCloud" else None
        self.preview_text.setText((f"{artist}\n" if artist else "") + prefix + size_label(result))
        self.preview_text.show()

    def _video_url(self) -> str:
        url = validate_url(self.url.text())
        platform = video_platform(url)
        if platform != self._video_platform:
            raise ValueError(f"Эта ссылка из {platform}. Выбери {platform} в боковом меню.")
        return url

    def _add_quality_button(self, height: int) -> None:
        button = QPushButton(f"{height}p" if height else "Авто")
        button.setObjectName("qualityOption")
        button.setCheckable(True)
        self.quality_options.addButton(button, height)
        self.formats_layout.addWidget(button)
        if height == 0:
            button.setChecked(True)

    def _invalidate_preview(self) -> None:
        self._compact_link = False
        self._set_link_expanded(True)
        self._preview_key = None
        self._preview_data = None
        self.preview_card.hide()
        self.preview_title.hide()
        self.cover.hide()
        self.cover.clear()
        self.download_button.hide()
        self.output_modes.hide()
        self.output_options.button(0).setChecked(True)
        self._reset_quality()
        self._update_output_mode()
        self.result_spacer.setVisible(self.result.isHidden())
        self.preview.cancel()

    def _reset_quality(self) -> None:
        self._extra_height = None
        self.extra_quality.setChecked(False)
        self.extra_quality.hide()
        for button in self.quality_options.buttons():
            if self.quality_options.id(button) != 0:
                self.quality_options.removeButton(button)
                self.formats_layout.removeWidget(button)
                button.hide()
                button.deleteLater()
        self.quality_options.button(0).setChecked(True)
        self.extra_quality_menu.clear()

    def _twitch_orientation(self) -> str | None:
        if self._video_platform != "Twitch" or not self._preview_data or not self._preview_data["formats"]:
            return None
        index = self.orientation_options.checkedId()
        return ("landscape", "portrait")[index] if index in (0, 1) else None

    def _selected_formats(self) -> list:
        formats = self._preview_data["formats"]
        orientation = self._twitch_orientation()
        if orientation is None:
            return formats
        return [fmt for fmt in formats if
                str(fmt.get("format_id") or "").startswith("portrait") == (orientation == "portrait")]

    def _select_quality(self, _index: int) -> None:
        self._extra_height = None
        self.extra_quality.setText("Ещё")
        self.extra_quality.setChecked(False)
        self._refresh_size_estimate()

    def _select_extra_height(self, height: int) -> None:
        self._extra_height = height
        self.extra_quality.setText(f"{height}p")
        self.extra_quality.setChecked(True)
        self.quality_options.setExclusive(False)
        for button in self.quality_options.buttons():
            button.setChecked(False)
        self.quality_options.setExclusive(True)
        self._refresh_size_estimate()

    def _request_preview(self) -> None:
        if self.preview.running:
            return
        try:
            url = self._video_url()
        except ValueError as exc:
            self.preview_text.show()
            self.preview_text.setText(str(exc))
            self.preview_card.show()
            return
        self._invalidate_preview()
        self._clear_result()
        self.result_spacer.hide()
        self._preview_key = url
        self.preview_text.show()
        self.preview_text.setText("Получаем информацию о видео…")
        self.preview_card.show()
        self.inspect_button.setEnabled(False)
        self.preview_timeout.start()
        self.preview.start(preview_arguments(url, find_tools()))

    def _display_preview(self, data: dict) -> None:
        key = self._preview_key
        if key is None:
            return
        formats = data.get("formats") or []
        if self._video_platform == "Twitch":
            # Twitch exposes MP4 clip files without explicit codec metadata.
            formats = [dict(fmt, vcodec=fmt.get("vcodec") or "unknown",
                            acodec=fmt.get("acodec") or "unknown") for fmt in formats]
        self._preview_data = {**data, "formats": formats}
        self._preview_can_merge = bool(find_tools()["ffmpeg"])
        if self._video_platform == "Twitch" and formats:
            portrait = [str(fmt.get("format_id") or "").startswith("portrait") for fmt in formats]
            self.orientation_options.button(0).setVisible(not all(portrait))
            self.orientation_options.button(1).setVisible(any(portrait))
            self.orientation_options.button(int(all(portrait))).setChecked(True)
        self._rebuild_quality()
        self.preview_title.setText(data.get("title") or "Видео")
        self.preview_title.show()
        self._refresh_size_estimate()
        self._show_preview_cover()

    def _change_orientation(self) -> None:
        self._rebuild_quality()
        self._show_preview_cover()

    def _show_preview_cover(self) -> None:
        data = self._preview_data
        if data is None:
            return
        orientation = self._twitch_orientation()
        cover_url = data.get("thumbnail")
        if self._video_platform == "SoundCloud":
            self.preview_card.setFixedWidth(310)
            self.cover.setFixedSize(250, 250)
        if orientation is not None:
            portrait = orientation == "portrait"
            self.preview_card.setFixedWidth(252 if portrait else 420)
            self.cover.setFixedSize(QSize(153, 272) if portrait else QSize(384, 216))
            wanted = "portrait" if portrait else "default"
            cover_url = next(
                (item.get("url") for item in (data.get("thumbnails") or []) if item.get("id") == wanted),
                None if portrait else cover_url,
            )

        self.cover.clear()
        self.cover.hide()

        def current():
            return self._preview_data is data and self._twitch_orientation() == orientation

        def ready():
            if current():
                self.output_modes.setVisible(self._video_platform != "SoundCloud")
                self.download_button.show()

        def show_cover(pixmap):
            if current():
                self.cover.setPixmap(pixmap)
                self.cover.show()

        if isinstance(cover_url, str):
            self.thumbnails.load(cover_url, self.cover.size(), show_cover, done=ready)
        else:
            ready()

    def _rebuild_quality(self) -> None:
        if self._preview_data is None:
            return
        self._reset_quality()
        formats = self._selected_formats()
        can_merge = self._preview_can_merge and any(f.get("acodec") not in ("none", None) for f in formats)
        heights = {
            f["height"] for f in formats
            if isinstance(f.get("height"), int) and f.get("vcodec") not in ("none", None)
            and (can_merge or f.get("acodec") not in ("none", None))
        }
        offered = sorted((height for height in heights if height > 0), reverse=True)
        for height in offered[:3]:
            self._add_quality_button(height)
        self.extra_quality_menu.clear()
        self.extra_quality.setText("Ещё")
        for height in offered[3:]:
            action = self.extra_quality_menu.addAction(f"{height}p")
            action.triggered.connect(lambda checked=False, value=height: self._select_extra_height(value))
        self.extra_quality.setVisible(len(offered) > 3)
        self._update_output_mode()

    def _preview_finished(self, outcome, message):
        self.preview_timeout.stop()
        self.inspect_button.setEnabled(True)
        if outcome != "success" and self._preview_key is not None:
            self.preview_text.setText("Не удалось получить предпросмотр. " + message)
        self._finish_close()

    def _start(self) -> None:
        try:
            folder = Path(self.settings.value("video_folder", self.default_video_folder, type=str)).expanduser().resolve()
            tools = find_tools()
            url = self._video_url()
            platform = self._video_platform
            if self._preview_key != url or self._preview_data is None:
                self._request_preview()
                return
            if self.download_button.isHidden():
                return
            audio_only = self._audio_only()
            height = None if audio_only else self._selected_height()
            arguments = build_arguments(
                url, folder, height, tools, exact_height=True, audio_only=audio_only,
                twitch_orientation=self._twitch_orientation(),
            )
            folder.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryFile(dir=folder):
                pass  # Verify write access before starting a network request.
        except (ValueError, OSError) as exc:
            self.preview_text.show()
            self.preview_text.setText(str(exc))
            self.preview_card.show()
            if not self.controller.running:
                self._show_error(str(exc))
            return
        self._invalidate_preview()
        label = f"{platform} · MP3" if audio_only else platform
        self.queue.add(label, self.controller, lambda: self._run_video(platform, arguments, tools))

    def _run_video(self, platform, arguments, tools):
        self._compact_link = False
        self._set_link_expanded(True)
        self._clear_result()
        self._download_platform = platform
        self.activity.show()
        for widget in (self.video_title, self.progress, self.status, self.logs, self.cancel_button):
            widget.show()
        self.logs.clear()
        self.video_title.setText("Получаем информацию о видео…")
        self.status.setText("Подключение к сайту…")
        self.progress.setRange(0, 0)
        self._set_busy(True)
        if not tools["ffmpeg"]:
            self._log("FFmpeg не найден: доступны только форматы с готовой звуковой дорожкой.")
        if platform == "YouTube" and not (tools["deno"] or tools["node"]):
            self._log("Для YouTube установи Deno или Node.js 22+ и перезапусти приложение.")
        self.controller.start(arguments)

    def _set_busy(self, busy: bool) -> None:
        self._update_output_mode()
        self.cancel_button.setEnabled(busy)

    def _show_title(self, title: str) -> None:
        self.video_title.setText(title)

    def _show_progress(self, data: dict) -> None:
        if data.get("status") == "finished":
            self.progress.setRange(0, 0)
            self.status.setText("Дорожка загружена. Подготавливаем итоговый файл…")
            return
        total = float(data.get("total") or 0)
        downloaded = float(data.get("downloaded") or 0)
        if total > 0:
            self.progress.setRange(0, 100)
            self.progress.setValue(min(99, int(downloaded * 100 / total)))
        else:
            self.progress.setRange(0, 0)
        speed = float(data.get("speed") or 0) / (1024 * 1024)
        self.status.setText(f"Загружено {downloaded / (1024 * 1024):.1f} МБ · {speed:.1f} МБ/с")

    def _log(self, line: str) -> None:
        self.logs.appendPlainText(line)

    def _cancel(self) -> None:
        self.cancel_button.setEnabled(False)
        self.status.setText("Останавливаем загрузку…")
        self.controller.cancel()

    def _show_error(self, message: str) -> None:
        for widget in (self.video_title, self.progress, self.logs, self.cancel_button):
            widget.hide()
        self.activity.show()
        self.status.show()
        self.status.setText(message)

    def _completed(self, outcome: str, message: str) -> None:
        self._set_busy(False)
        if outcome == "success":
            self.activity.hide()
            self._session_videos[self._download_platform] = message
            self._show_result()
        else:
            self._show_error(message)
            if outcome == "error" and self.logs.toPlainText():
                self.logs.show()
        self._finish_close()

    def _workers_running(self) -> bool:
        return any(worker.running for worker in (
            self.controller, self.preview, self.photos.controller, self.photos.preview,
        ))

    def _finish_close(self) -> None:
        if self._close_when_finished and not self._workers_running():
            self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        self.link_timer.stop()
        if self._workers_running():
            self._close_when_finished = True
            event.ignore()
            self.queue.stop()
            self.preview.cancel()
            self.photos.preview.cancel()
        else:
            self.queue.stop()
            event.accept()

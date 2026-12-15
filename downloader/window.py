"""The first screen: one link, one download, clear progress and errors."""

import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QEvent, QProcess, QSettings, QSize, QStandardPaths, QTimer, Qt, QUrl
from PySide6.QtGui import QCloseEvent, QDesktopServices
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QBoxLayout, QButtonGroup, QCheckBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QMenu, QScrollArea, QPlainTextEdit, QProgressBar, QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)

from downloader.clip_editor import ClipEditor
from downloader.controller import DownloadController
from downloader.download import build_arguments, find_tools, preview_arguments, validate_url, video_platform
from downloader.enhance_tab import EnhanceTab
from downloader.photo_tab import PhotoTab
from downloader.photos import shortcode
from downloader.design import DEFAULT_THEME, THEMES, Welcome, Workspace, icon_button, link_row, media_area
from downloader.island import DownloadIsland
from downloader.releases import FROZEN, Updates
from downloader.library import Library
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
        self.resize(1080, 740)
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

        self.sidebar = QWidget()
        self.sidebar.setObjectName("sidebar")
        outer = QVBoxLayout(self.sidebar)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        nav_body = QWidget()
        scroll.setWidget(nav_body)
        nav_body.setAutoFillBackground(False)
        outer.addWidget(scroll)
        navigation = QVBoxLayout(nav_body)
        navigation.setContentsMargins(10, 14, 10, 8)
        navigation.setSpacing(2)
        brand = QHBoxLayout()
        self.logo = QLabel()
        self.brand = QLabel("Downloader")
        self.brand.setObjectName("brand")
        brand.addWidget(self.logo)
        brand.addWidget(self.brand)
        brand.setAlignment(Qt.AlignmentFlag.AlignCenter)
        navigation.addLayout(brand)
        navigation.addSpacing(10)
        frame.addWidget(self.sidebar)
        self.workspace = Workspace()
        frame.addWidget(self.workspace, 1)
        column = QVBoxLayout(self.workspace)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        header = QWidget()
        header.setObjectName("header")
        bar = QHBoxLayout(header)
        bar.setContentsMargins(14, 10, 18, 10)
        toggle = icon_button("panel", "Свернуть или развернуть меню")
        toggle.setCheckable(True)
        toggle.toggled.connect(self._collapse_menu)
        bar.addWidget(toggle)
        self.heading = QLabel()
        self.heading.setObjectName("previewTitle")
        bar.addWidget(self.heading)
        bar.addStretch()
        self.header_status = QLabel()
        self.header_status.setObjectName("muted")
        bar.addWidget(self.header_status)
        self.release_button = QPushButton()
        self.release_button.hide()
        self.release_button.clicked.connect(self._show_settings)
        bar.addWidget(self.release_button)
        self.updates = Updates(self, self._update_busy)
        self.updates.hide()
        self.updates.available.connect(self._release_available)
        self.updates.exit_requested.connect(self._restart)
        self.updates.idle.connect(self._finish_close)
        if ("--check-build" not in sys.argv
                and self.settings.value("check_releases", FROZEN, type=bool)):
            QTimer.singleShot(0, self.updates.execute)
        column.addWidget(header)
        self.pages = pages = QStackedWidget()
        column.addWidget(pages, 1)
        self.video_page = content = QWidget()
        pages.addWidget(content)
        self.photos = PhotoTab(self.queue, self.settings)
        pages.addWidget(self.photos)
        self.island = DownloadIsland(self.queue, (self.controller, self.photos.controller), header)
        bar.insertWidget(3, self.island)
        bar.insertStretch(4)
        self.library = Library(self.settings)
        pages.addWidget(self.library)
        self.photo_tools = {}
        for name in ("AI Улучшение", "Удаление фона", "Конвертер", "Фоторедактор"):
            tool = EnhanceTab(self.settings, self._show_settings, name)
            tool.saved.connect(self.library.record)
            pages.addWidget(tool)
            self.photo_tools[name] = tool
        self.enhance = self.photo_tools["AI Улучшение"]
        self.home = QWidget()
        pages.addWidget(self.home)
        home = QVBoxLayout(self.home)
        home.setContentsMargins(28, 24, 28, 24)
        home.addStretch(3)
        self.welcome = Welcome("Downloader", "Что скачать?", "Вставьте ссылку на видео, фото, клип или трек")
        home.addWidget(self.welcome)
        box = QWidget()
        box.setObjectName("linkComposer")
        box.setMaximumWidth(640)
        box_layout = QVBoxLayout(box)
        box_layout.setContentsMargins(16, 11, 11, 11)
        self.home_url = QLineEdit()
        self.home_url.setObjectName("linkInput")
        self.home_url.setPlaceholderText("Вставьте ссылку")
        self.home_url.setAccessibleName("Ссылка на медиа")
        self.home_url.setClearButtonEnabled(True)
        go = QPushButton()
        go.clicked.connect(self._submit_home)
        self.home_url.returnPressed.connect(self._submit_home)
        box_layout.addLayout(link_row(self.home_url, go))
        center = QHBoxLayout()
        center.addStretch(1)
        center.addWidget(box, 8)
        center.addStretch(1)
        home.addLayout(center)
        self.home_note = QLabel()
        self.home_note.setObjectName("muted")
        self.home_note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.home_url.textChanged.connect(self.home_note.clear)
        home.addWidget(self.home_note)
        home.addStretch(4)

        self.platform_buttons = group = QButtonGroup(self.sidebar)
        self.menu_buttons = []
        self.sections = []

        def item(title, index=None):
            button = QPushButton()
            button.setIcon(sidebar_icon(title))
            button.setIconSize(QSize(20, 20))
            button.setAccessibleName(title)
            button.setToolTip(title)
            if index is not None:
                button.setCheckable(True)
                group.addButton(button, index)
            self.menu_buttons.append(button)
            navigation.addWidget(button)
            return button

        def section(title):
            navigation.addSpacing(12)
            label = QLabel(title)
            label.setObjectName("section")
            self.sections.append(label)
            navigation.addWidget(label)

        self.home_button = item("Главная", len(PLATFORMS))
        item("История", len(PLATFORMS) + 1)
        item("Избранное", len(PLATFORMS) + 2)
        section("ПЛАТФОРМЫ")
        for title in ("YouTube", "TikTok", "Instagram", "Twitch", "SoundCloud"):
            item(title, PLATFORMS.index(title))
        group.idClicked.connect(lambda index: self._select_platform(pages, index))
        section("ИНСТРУМЕНТЫ")
        item("Видеоредактор").clicked.connect(self._open_editor)
        for index, name in enumerate(self.photo_tools, len(PLATFORMS) + 3):
            item(name, index)
        navigation.addStretch()
        self.clear_queue = QPushButton("Очистить очередь")
        self.clear_queue.clicked.connect(self.queue.clear)
        navigation.addWidget(self.clear_queue)
        self.queue.changed.connect(self._show_queue)
        self._show_queue()
        self.settings_button = settings_button = item("Настройки")
        settings_button.clicked.connect(self._show_settings)
        footer = QHBoxLayout()
        footer.setContentsMargins(10, 4, 10, 10)
        footer.addWidget(settings_button)
        outer.addLayout(footer)
        self._collapse_menu(False)
        self.photos.controller.completed.connect(self._record_photo)
        self.photos.controller.completed.connect(self._finish_close)
        self.photos.preview.completed.connect(self._finish_close)
        self.queue.attach(self.controller)
        layout = media_area(content)
        self.media_layout = layout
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
        self.url.setPlaceholderText("Вставьте ссылку на видео YouTube")
        self.url.setClearButtonEnabled(True)
        self.url.returnPressed.connect(self._start)
        self.url.textChanged.connect(self._invalidate_preview)
        self.inspect_button = QPushButton()
        self.inspect_button.clicked.connect(self._request_preview)
        composer_layout.addLayout(link_row(self.url, self.inspect_button))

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
        self.loading = QProgressBar()
        self.loading.setRange(0, 0)
        self.loading.setTextVisible(False)
        self.loading.setStyleSheet("QProgressBar { min-height: 6px; max-height: 6px; border-radius: 3px; }")
        self.loading.hide()
        card_layout.addWidget(self.loading)
        self.preview_title = QLabel()
        self.preview_title.setObjectName("previewTitle")
        self.preview_title.setTextFormat(Qt.TextFormat.PlainText)
        self.preview_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_title.setWordWrap(True)
        self.preview_title.hide()
        self.cover = QLabel()
        self.cover.setObjectName("videoCover")
        self.cover.setFixedSize(384, 216)
        self.cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cover.hide()
        card_layout.addWidget(self.cover, 0, Qt.AlignmentFlag.AlignHCenter)
        card_layout.addWidget(self.preview_title)
        self.preview_text = QLabel()
        self.preview_text.setObjectName("muted")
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
        self.music = QMediaPlayer(self)
        self.music_audio = QAudioOutput(self)
        self.music.setAudioOutput(self.music_audio)
        self.track_player = TrackPlayer(
            self.music, self.music_audio, lambda: self._reveal_path(self.music.source().toLocalFile())
        )
        self.music.errorOccurred.connect(lambda _, message: self.track_player.show_error(message))
        self.mini = QWidget()
        self.mini.setObjectName("libraryRow")
        mini_layout = QHBoxLayout(self.mini)
        self.mini_play = QPushButton("▶")
        self.mini_play.clicked.connect(self.track_player.play.click)
        mini_layout.addWidget(self.mini_play)
        self.mini_title = QLabel()
        self.mini_title.setTextFormat(Qt.TextFormat.PlainText)
        self.mini_title.setMinimumWidth(0)
        mini_layout.addWidget(self.mini_title, 1)
        close_track = QPushButton("×")
        close_track.setAccessibleName("Закрыть мини-плеер")
        close_track.clicked.connect(self.music.stop)
        mini_layout.addWidget(close_track)
        self.mini.hide()
        column.addWidget(self.mini)
        self.music.playbackStateChanged.connect(self._sync_music)
        self.pages.currentChanged.connect(self._sync_music)
        self.track_player.hide()
        result_layout.addWidget(self.track_player, 1, Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.result, 1)
        self.result.hide()
        self.result_spacer = Welcome("YouTube", "YouTube", "Вставьте ссылку в поле ниже")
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
        self.status = QLabel("Вставьте ссылку и выбери, куда сохранить файл.")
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
        content.layout().addWidget(composer)
        self._apply_theme(self.settings.value("appearance/theme", DEFAULT_THEME, type=str))
        self.link_actions.hide()
        self._style_video_page(portrait=False)
        self.link_timer = QTimer(self)
        self.link_timer.setSingleShot(True)
        self.link_timer.setInterval(350)
        self.link_timer.timeout.connect(self._preview_edited_link)
        for field in (self.url, self.photos.url, self.home_url):
            field.textEdited.connect(lambda text, editor=field: self._schedule_link_preview(editor, text))
            field.returnPressed.connect(self.link_timer.stop)
        self.inspect_button.clicked.connect(self.link_timer.stop)
        self.photos.inspect_button.clicked.connect(self.link_timer.stop)
        self.home_button.click()

    def _collapse_menu(self, collapsed):
        self.sidebar.setFixedWidth(68 if collapsed else 208)
        self.brand.setVisible(not collapsed)
        for label in self.sections:
            label.setVisible(not collapsed)
        for button in self.menu_buttons:
            button.setText("" if collapsed else "  " + button.accessibleName())
            button.setObjectName("utility" if collapsed else "navigation")
            button.style().unpolish(button)
            button.style().polish(button)
        self.clear_queue.setText("×" if collapsed else "Очистить очередь")
        self.clear_queue.setToolTip("Очистить очередь")
        self._show_queue()

    def _record_photo(self, outcome, message):
        if outcome == "success":
            self.library.record(message)

    def _open_editor(self):
        path, _ = QFileDialog.getOpenFileName(self, "Выберите видео", "", "Видео (*.mp4 *.mov *.mkv *.webm)")
        if path:
            self._edit_file(path)

    def _submit_home(self):
        self.link_timer.stop()
        self.home_note.setText("Проверьте ссылку и выберите поддерживаемую платформу.")
        self._edited_link = (self.home_url, self.home_url.text(), self.platform_buttons.checkedId())
        self._preview_edited_link()

    def _select_platform(self, pages: QStackedWidget, index: int) -> None:
        platform = (PLATFORMS + ("Главная", "История", "Избранное", *self.photo_tools))[index]
        self.heading.setText(platform)
        self.workspace.set_accent(platform)
        self.player.pause()
        if platform in self.photo_tools:
            pages.setCurrentWidget(self.photo_tools[platform])
            return
        if platform == "Главная":
            pages.setCurrentWidget(self.home)
            self.home_url.setFocus()
            return
        if platform in ("История", "Избранное"):
            self.library.refresh(platform == "Избранное")
            pages.setCurrentWidget(self.library)
            return
        if platform == "Instagram":
            pages.setCurrentWidget(self.photos)
            return
        pages.setCurrentIndex(0)
        if platform != self._video_platform:
            self.url.clear()
        self._video_platform = platform
        self._invalidate_preview()
        self._style_video_page(platform == "TikTok")
        media = {"Twitch": "клип", "SoundCloud": "трек"}.get(platform, "видео")
        self.url.setPlaceholderText(f"Вставьте ссылку на {media} {platform}")
        self._clear_result()
        if not self.controller.running:
            self.activity.hide()
            self._show_result()
        else:
            self.result_spacer.hide()

    def _style_video_page(self, portrait: bool) -> None:
        self.preview_card.setFixedWidth(252 if portrait else 420)
        self.cover.setFixedSize(QSize(153, 272) if portrait else QSize(384, 216))
        self.video.setMaximumWidth(220 if portrait else 16777215)
        direction = QBoxLayout.Direction
        self.result_body.setDirection(direction.LeftToRight if portrait else direction.TopToBottom)
        self.result_actions.setDirection(direction.TopToBottom if portrait else direction.LeftToRight)
        self.result.setMaximumWidth(430 if portrait else 16777215)
        alignment = Qt.AlignmentFlag.AlignHCenter if portrait else Qt.Alignment()
        self.media_layout.setAlignment(self.result, alignment)
        self.result_spacer.set_title(self._video_platform, self._video_platform)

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

        if edited_field is self.home_url:
            self.home_url.clear()
            self.home_note.clear()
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

    def _update_busy(self):
        return bool(self._workers_running() or self.queue.active or self.queue.pending
                    or any(tool.busy for tool in self.photo_tools.values()))

    def _release_available(self, tag):
        self.release_button.setText(f"↑ {tag}")
        self.release_button.show()

    def _restart(self):
        self.settings_dialog.reject()
        QTimer.singleShot(0, self.close)

    def _apply_theme(self, name):
        self.theme_name = name if name in THEMES else DEFAULT_THEME
        theme = THEMES[self.theme_name]
        self.setStyleSheet(theme.stylesheet())
        colors = (theme.light, theme.deep)
        icon = sidebar_icon("Downloader", gradient=colors)
        self.logo.setPixmap(icon.pixmap(32, 32))
        self.welcome.mark.setPixmap(icon.pixmap(64, 64))
        self.settings_button.setIcon(sidebar_icon("Настройки", gradient=colors))
        self.workspace.theme_accent = theme.accent
        self.workspace.set_accent(self.heading.text())
        self.island.meter.setStyleSheet(f"QProgressBar::chunk {{ background: {theme.light}; }}")
        for tool in self.photo_tools.values():
            tool.compare.accent = theme.accent
            tool.compare.update()

    def _show_settings(self) -> None:
        dialog = QDialog(self)
        self.settings_dialog = dialog
        dialog.setObjectName("settingsDialog")
        dialog.setWindowTitle("Настройки")
        dialog.setMinimumWidth(520)
        form = QFormLayout(dialog)
        previous_theme = self.theme_name
        choices = QButtonGroup(dialog)
        themes = QHBoxLayout()
        for name, theme in THEMES.items():
            choice = QPushButton(name)
            choice.setIcon(sidebar_icon("Downloader", gradient=(theme.light, theme.deep)))
            choice.setObjectName("qualityOption")
            choice.setCheckable(True)
            choice.setChecked(name == previous_theme)
            choices.addButton(choice)
            themes.addWidget(choice)
        choices.buttonClicked.connect(lambda button: self._apply_theme(button.text()))
        form.addRow("Тема", themes)
        form.addRow("Приложение", self.updates)
        self.updates.show()
        auto_check = QCheckBox("Проверять GitHub Releases при запуске")
        auto_check.setChecked(self.settings.value("check_releases", FROZEN, type=bool))
        form.addRow(auto_check)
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

        public_key = QLineEdit(self.settings.value("ilove_public_key", "", type=str))
        public_key.setPlaceholderText("Public Key проекта iLoveAPI")
        public_key.setEchoMode(QLineEdit.EchoMode.Password)
        public_key.setClearButtonEnabled(True)
        projects = QPushButton("Получить ключ")
        projects.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://www.iloveapi.com/user/projects")))
        key_row = QHBoxLayout()
        key_row.addWidget(public_key, 1)
        key_row.addWidget(projects)
        form.addRow("AI Улучшение", key_row)
        hint = QLabel("Только Public Key. Ключ хранится в локальных настройках.")
        hint.setObjectName("muted")
        form.addRow(hint)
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
        def validate_key():
            if public_key.text().strip().lower().startswith("secret"):
                hint.setText("Введите Public Key. Secret Key здесь не используется.")
                public_key.clear()
                return
            dialog.accept()

        save.clicked.connect(validate_key)
        cancel = QPushButton("Отмена")
        cancel.clicked.connect(dialog.reject)
        actions = QHBoxLayout()
        actions.addWidget(cancel)
        actions.addWidget(save, 1)
        form.addRow(actions)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        self.updates.hide()
        self.updates.setParent(self)
        dialog.deleteLater()
        if not accepted:
            self._apply_theme(previous_theme)
            return
        self.settings.setValue("appearance/theme", self.theme_name)
        self.settings.setValue("check_releases", auto_check.isChecked())
        self.settings.setValue("ilove_public_key", public_key.text().strip())
        for tool in self.photo_tools.values():
            if tool.isVisible():
                tool.refresh_balance()
        for key, (path, default) in folders.items():
            self.settings.setValue(key, path.text().strip() or default)
    @staticmethod
    def _pick_setting_folder(dialog: QDialog, editor: QLineEdit) -> None:
        folder = QFileDialog.getExistingDirectory(dialog, "Папка для загрузок", editor.text())
        if folder:
            editor.setText(folder)

    def _sync_music(self, *_):
        state = self.music.playbackState()
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        if playing:
            self.player.pause()
        self.mini_play.setText("Ⅱ" if playing else "▶")
        self.mini_play.setAccessibleName("Пауза" if playing else "Воспроизвести")
        self.mini_title.setText(self.track_player.title.text())
        full_player = (self.pages.currentWidget() is self.video_page
                       and not self.result.isHidden() and not self.track_player.isHidden())
        self.mini.setVisible(state != QMediaPlayer.PlaybackState.StoppedState and not full_player)

    def _clear_result(self) -> None:
        self.result.hide()
        self.result_spacer.show()
        self.player.stop()
        self.player.setSource(QUrl())
        self._sync_music()

    def _show_result(self) -> None:
        path = self._session_videos.get(self._video_platform)
        if path and Path(path).is_file():
            track = self._video_platform == "SoundCloud"
            self.standard_result.setVisible(not track)
            self.track_player.setVisible(track)
            source = QUrl.fromLocalFile(path)
            if track and source != self.music.source():
                self.track_player.load(Path(path))
                self.music.setSource(source)
            self.result_title.setText(Path(path).name)
            is_video = Path(path).suffix.lower() != ".mp3"
            self.video.setVisible(is_video)
            self.edit_clip.setVisible(is_video and self._video_platform == "Twitch" and bool(find_tools()["ffmpeg"]))
            self.play_button.setEnabled(True)
            self.result_spacer.hide()
            self.result.show()
            if not track:
                self.player.setSource(source)
            self._sync_music()
            if self._preview_key is None and not self.link_timer.isActive():
                self._compact_link = True
                self._set_link_expanded(False)

    def _set_link_expanded(self, expanded: bool) -> None:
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
        self._edit_file(self.player.source().toLocalFile())

    def _edit_file(self, source):
        ffmpeg = find_tools()["ffmpeg"]
        if not ffmpeg:
            self.header_status.setText("Для редактирования нужен FFmpeg")
            return
        if not source or not Path(source).is_file():
            return
        self.player.pause()
        self.music.pause()
        editor = ClipEditor(Path(source), ffmpeg, self)
        editor.setWindowState(Qt.WindowState.WindowFullScreen)
        editor.exec()
        editor.deleteLater()

    def _toggle_playback(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.music.pause()
            self.player.play()

    def _reveal_video(self) -> None:
        self._reveal_path(self.player.source().toLocalFile())

    @staticmethod
    def _reveal_path(source):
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
            self.play_button.setEnabled(False)
            self.result_title.setText("Открой видео в системном плеере: " + message)

    def _show_queue(self) -> None:
        count = len(self.queue.pending)
        self.header_status.clear()
        self.clear_queue.setVisible(count > 0)
        if hasattr(self, "download_button"):
            self._update_output_mode()

    def _audio_only(self) -> bool:
        return self._video_platform == "SoundCloud" or self.output_options.checkedId() == 1

    def _update_output_mode(self) -> None:
        audio_only = self._audio_only()
        self.format_buttons.setVisible(bool(self._preview_data) and not audio_only)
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
        self.link_actions.hide()
        self.preview_card.hide()
        self.loading.hide()
        self.preview_title.hide()
        self.cover.hide()
        self.cover.clear()
        self.download_button.hide()
        self.output_modes.hide()
        self.output_options.button(0).setChecked(True)
        self._reset_quality()
        self._update_output_mode()
        self.result_spacer.setVisible(self.result.isHidden() and self.activity.isHidden())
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
            self.result_spacer.hide()
            self.preview_text.show()
            self.preview_text.setText(str(exc))
            self.preview_card.show()
            return
        self._invalidate_preview()
        self._clear_result()
        if not self.controller.running:
            self.activity.hide()
        self.result_spacer.hide()
        self._preview_key = url
        self.preview_text.show()
        self.loading.show()
        self.preview_text.setText("Получаем информацию…")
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
                self.link_actions.show()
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
        self.loading.hide()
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
            self.result_spacer.hide()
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
        self.result_spacer.hide()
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
            self.library.record(message)
            self._session_videos[self._download_platform] = message
            if self._preview_key is None:
                self._show_result()
                self.result_spacer.setVisible(self.result.isHidden())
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
        if self._close_when_finished and not self.updates.worker and not self._workers_running():
            self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        self.link_timer.stop()
        for tool in self.photo_tools.values():
            tool.job.cancel()
            tool.credits.cancel()
        if self.updates.worker:
            self.updates.worker.requestInterruption()
        if self._workers_running() or self.updates.worker:
            self._close_when_finished = True
            event.ignore()
            self.queue.stop()
            self.preview.cancel()
            self.photos.preview.cancel()
        else:
            self.queue.stop()
            self.updates.discard()
            event.accept()

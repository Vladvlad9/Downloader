"""SoundCloud playback card for a downloaded MP3."""

from pathlib import Path

from mutagen import MutagenError
from mutagen.id3 import ID3
from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QColor, QDesktopServices, QPixmap
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget


def _time_label(milliseconds):
    minutes, seconds = divmod(max(0, milliseconds) // 1000, 60)
    return f"{minutes}:{seconds:02d}"


class TrackPlayer(QWidget):
    def __init__(self, player, audio, reveal):
        super().__init__()
        self.player = player
        self.setObjectName("trackPlayer")
        self.setMaximumWidth(640)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 16, 26, 16)
        layout.setSpacing(6)

        self.cover = QLabel("♪")
        self.cover.setObjectName("trackCover")
        self.cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cover.setFixedSize(168, 168)
        layout.addWidget(self.cover, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(6)

        self.title = QLabel()
        self.title.setObjectName("trackTitle")
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setWordWrap(True)
        self.artist = QLabel()
        self.artist.setObjectName("trackMuted")
        self.artist.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.title)
        layout.addWidget(self.artist)

        self.position = QSlider(Qt.Orientation.Horizontal)
        self.position.setObjectName("trackPosition")
        self.position.setAccessibleName("Перемотка трека")
        self.position.setRange(0, 0)
        self.position.valueChanged.connect(player.setPosition)
        self.position.sliderMoved.connect(self._show_time)
        layout.addWidget(self.position)
        clocks = QHBoxLayout()
        self.time = QLabel()
        self.remaining = QLabel()
        for clock in (self.time, self.remaining):
            clock.setObjectName("trackMuted")
        clocks.addWidget(self.time)
        clocks.addStretch()
        clocks.addWidget(self.remaining)
        layout.addLayout(clocks)

        transport = QHBoxLayout()
        transport.setSpacing(14)
        transport.addStretch()
        back = self._icon_button("↶ 10", "На 10 секунд назад", lambda: self._skip(-10000))
        self.play = self._icon_button("▶", "Воспроизвести", self._toggle)
        self.play.setObjectName("trackPlay")
        forward = self._icon_button("10 ↷", "На 10 секунд вперёд", lambda: self._skip(10000))
        repeat = self._icon_button("↻", "Повтор трека", self._set_repeat)
        repeat.setCheckable(True)
        for button in (back, self.play, forward, repeat):
            transport.addWidget(button)
        transport.addStretch()
        layout.addLayout(transport)

        files = QHBoxLayout()
        volume = QSlider(Qt.Orientation.Horizontal)
        volume.setAccessibleName("Громкость")
        volume.setToolTip("Громкость")
        volume.setRange(0, 100)
        volume.setValue(round(audio.volume() * 100))
        volume.setMaximumWidth(95)
        volume.valueChanged.connect(lambda value: audio.setVolume(value / 100))
        audio.volumeChanged.connect(lambda value: volume.setValue(round(value * 100)))
        files.addWidget(QLabel("Громкость"))
        files.addWidget(volume)
        files.addStretch()
        for label, action in (
            ("Открыть файл", lambda: QDesktopServices.openUrl(player.source())),
            ("Показать в папке", reveal),
        ):
            button = QPushButton(label)
            button.setObjectName("trackFile")
            button.clicked.connect(action)
            files.addWidget(button)
        layout.addLayout(files)
        self.error = QLabel()
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setWordWrap(True)
        self.error.hide()
        layout.addWidget(self.error)
        player.positionChanged.connect(self._update_position)
        player.durationChanged.connect(self._update_duration)
        player.playbackStateChanged.connect(self._update_button)
        player.seekableChanged.connect(self.position.setEnabled)
        self._update_button(player.playbackState())

        self._set_theme(QColor("#433039"))

    @staticmethod
    def _icon_button(icon, label, action):
        button = QPushButton(icon)
        button.setObjectName("trackControl")
        button.setAccessibleName(label)
        button.setToolTip(label)
        button.clicked.connect(action)
        return button

    def _set_theme(self, tint):
        base = tint.darker(165).name()
        accent = tint.lighter(115).name()
        self.setStyleSheet("""
            QWidget#trackPlayer {
                background: qlineargradient(x1:0, y1:0, x2:0.7, y2:1, stop:0 TINT, stop:1 #221e2a);
                border: 1px solid #625468; border-radius: 20px;
            }
            QLabel#trackCover { background: BASE; color: #f0c4d2; font-size: 44px; border-radius: 13px; }
            QLabel#trackTitle { color: #fbf3f8; font-size: 19px; font-weight: 650; }
            QLabel#trackMuted { color: #d7c8d3; }
            QPushButton#trackControl, QPushButton#trackFile {
                background: transparent; color: #f6e8f4; border: 0; border-radius: 9px; padding: 5px 8px;
            }
            QPushButton#trackControl { font-size: 16px; }
            QPushButton#trackControl:hover, QPushButton#trackFile:hover { background: BASE; }
            QPushButton#trackControl:checked { background: BASE; color: #ffb8d2; }
            QPushButton#trackPlay {
                background: #eabbd0; color: #321d31; border-radius: 16px; padding: 4px 12px;
                min-width: 40px; min-height: 28px; font-size: 18px; border: 0;
            }
            QPushButton#trackPlay:hover { background: #ffd5e7; }
            QSlider#trackPosition::groove:horizontal { height: 5px; background: BASE; border-radius: 2px; }
            QSlider#trackPosition::sub-page:horizontal { background: #f0bfda; border-radius: 2px; }
            QSlider#trackPosition::add-page:horizontal { background: ACCENT; border-radius: 2px; }
            QSlider#trackPosition::handle:horizontal {
                background: #fff1fa; width: 10px; margin: -3px 0; border-radius: 5px;
            }
        """.replace("TINT", tint.name()).replace("BASE", base).replace("ACCENT", accent))

    def _skip(self, delta):
        if self.player.isSeekable():
            self.player.setPosition(max(0, min(self.player.duration(), self.player.position() + delta)))

    def _set_repeat(self, checked):
        self.player.setLoops(QMediaPlayer.Loops.Infinite if checked else QMediaPlayer.Loops.Once)

    def load(self, path: Path):
        self._set_theme(QColor("#433039"))
        self.title.setText(path.stem)
        self.artist.hide()
        self.cover.setText("♪")
        self.error.hide()
        self.play.setEnabled(True)
        self._update_duration(0)
        try:
            tags = ID3(path)
        except (MutagenError, OSError):
            return
        if tags.get("TIT2"):
            self.title.setText(str(tags["TIT2"]))
        if tags.get("TPE1"):
            self.artist.setText(str(tags["TPE1"]))
            self.artist.show()
        covers = tags.getall("APIC")
        if covers:
            pixmap = QPixmap()
            if pixmap.loadFromData(covers[0].data):
                sample = pixmap.toImage().scaled(1, 1, Qt.AspectRatioMode.IgnoreAspectRatio,
                                                Qt.TransformationMode.SmoothTransformation).pixelColor(0, 0)
                tint = QColor.fromHsv(max(sample.hsvHue(), 0), min(145, sample.hsvSaturation()), 100)
                self._set_theme(tint)
                self.cover.setPixmap(pixmap.scaled(
                    self.cover.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation,
                ))

    def show_error(self, message):
        self.error.setText("Не удалось воспроизвести трек: " + message)
        self.error.show()
        self.play.setEnabled(False)

    def _toggle(self):
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _update_button(self, state):
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.play.setText("⏸" if playing else "▶")
        label = "Пауза" if playing else "Воспроизвести"
        self.play.setToolTip(label)
        self.play.setAccessibleName(label)

    def _update_duration(self, duration):
        with QSignalBlocker(self.position):
            self.position.setMaximum(duration)
        self._update_position(self.player.position())

    def _update_position(self, position):
        if self.position.isSliderDown():
            return
        with QSignalBlocker(self.position):
            self.position.setValue(position)
        self._show_time(position)

    def _show_time(self, position):
        self.time.setText(_time_label(position))
        self.remaining.setText("−" + _time_label(self.position.maximum() - position))

# Downloader

Downloader is a desktop app for saving public videos, music, and Instagram photos.
Paste a link to preview the media, choose what to save, and add it to the download
queue. Twitch clips can also be edited locally after downloading.

[Download a release](https://github.com/Vladvlad9/Downloader/releases) ·
[Build from source](#run-from-source) · [Screenshots](#screenshots)

## Supported platforms

| Platform | What you can do |
| --- | --- |
| **YouTube** | Save individual videos or Shorts. Choose from available resolutions or extract the audio as MP3. |
| **TikTok** | Save individual videos, including supported short share links. Export video or MP3. |
| **Twitch** | Save clips in landscape or portrait when the platform offers those versions. Trim and reframe a downloaded clip in the built-in editor. |
| **SoundCloud** | Save a single track from its direct URL as MP3. Listen to it in the built-in player. |
| **Instagram** | Save individual photos or selected photos from a carousel. Each post has its own output folder. |

## Using Downloader

1. Paste a supported link into the bottom input field. Downloader opens the matching section and starts the preview. Use **Preview** to try again if needed.
2. Choose a video resolution, MP3, or the photos you want to keep. Video previews show the title, cover, duration, and an estimated file size when enough data is available.
3. Start the download. Video, music, and photo jobs share a queue and run one at a time. The sidebar shows the active job and the number waiting.
4. Play the downloaded media, open it in your system player, or show it in its folder. Choose default video and photo folders in **Settings**.

Resolution options come from the source. **Auto** lets Downloader choose, and
available output formats can include MP4, WebM, and MKV. MP3 export embeds the
title, artist or uploader, and artwork when the source provides them. The
SoundCloud player includes seeking, volume, 10-second skips, and repeat.

### Editing a Twitch clip

Open **Edit clip** after downloading a Twitch video.

- **Trim** by dragging the left and right handles on the timeline. Playback loops the selected range.
- **Portrait 9:16** puts a movable crop frame directly on the source video.
- **Camera + game** uses two independently movable and resizable frames. Drag the divider in the output preview to give more space to the camera or the game.
- **Save MP4** writes a separate file. The editor uses lossless H.264 encoding and copies the audio stream. Cropping and scaling can still change the image, and lossless exports can be large.

## Screenshots

Screenshots show the current Russian-language interface with sample media and
illustrative links.

### Video preview

![YouTube preview with title, artwork, estimated size, and resolution buttons](docs/screenshots/youtube-preview.png)

### Instagram and SoundCloud

| Instagram photo carousel | SoundCloud player |
| --- | --- |
| ![Instagram carousel with photo selection](docs/screenshots/instagram-carousel.png) | ![SoundCloud player with centred artwork and playback controls](docs/screenshots/soundcloud-player.png) |

### Twitch clip editor

![Twitch editor with source crop frames, a vertical output preview, and trim handles](docs/screenshots/twitch-editor.png)

## Install a packaged build

Download the ZIP for your computer from [GitHub Releases](https://github.com/Vladvlad9/Downloader/releases).
Release assets depend on what has been published for that version.

| System | Archive | How to launch |
| --- | --- | --- |
| **macOS on Apple Silicon** | `Downloader-macOS-arm64.zip` | Extract the archive and open `Downloader.app`. You can move it to Applications. |
| **Windows x64** | `Downloader-Windows-x64.zip` | Extract the entire archive and open `Downloader.exe` inside the `Downloader` folder. Keep its bundled files beside it. |

Packaged builds include Python, FFmpeg, ffprobe, and Deno. macOS packages made
with the repository's build script are not notarized. macOS compatibility also
depends on the Qt version used to build the app.

## Run from source

Use Python 3.11 or later. Run the following commands from the repository root.

**macOS**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python main.py
```

If using Homebrew, install the external tools with `brew install ffmpeg deno`.

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

Install [FFmpeg](https://ffmpeg.org/download.html) and
[Deno](https://docs.deno.com/runtime/getting_started/installation/) and add their
binary directories to `PATH`. Restart the terminal or IDE after changing
`PATH`. Downloader can use Node.js 22+ for YouTube when Deno is unavailable.

FFmpeg is required for MP3 extraction, merging separate video and audio tracks,
and exporting edits. Without it, you can still save a video if the source
supplies a suitable format that already contains both tracks. For PyCharm,
select the interpreter from `.venv` and run `main.py`.

## Transfer to a phone

In **History** or **Favorites**, click **На телефон** next to a file. Connect
both devices to the same trusted Wi-Fi and scan the QR code. If there are several
network adapters, select the local one. The temporary HTTP link gives access to
that file to anyone who has the link, without encryption. Keep the dialog open
until the transfer completes. Closing it or reaching five minutes stops sharing.
Guest networks may block connections between devices.

The floating progress panel shows the current download across tabs, including
speed where available, pending jobs and a cancel button.

## Application updates

Packaged builds check the latest public GitHub release at startup. Change this
in **Settings** or click **Проверить** to check manually. Download the update
and choose **Установить и перезапустить** after active jobs finish. The app
checks GitHub's SHA-256 digest and the embedded version before replacing the
bundle. The previous installation remains in a sibling
`.downloader-update-*/previous` folder. This requires a writable installation
directory. On Windows, keep the executable and `_internal` together in a
dedicated `Downloader` directory. When running from source or when there is no
verified archive, the update action opens the release page.

## Build release archives

Run the build on the target operating system. The script downloads and verifies
the bundled command-line tools, packages the app with PyInstaller, and runs an
offline smoke test of the window, download worker, and MP3 conversion.

```bash
# On an Apple Silicon Mac
.venv/bin/python -m pip install -r requirements-build.txt
.venv/bin/python packaging/build.py
```

```powershell
# On Windows x64, using 64-bit Python
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe packaging\build.py
```

Set `DOWNLOADER_VERSION` to the intended release tag (e.g. `v0.2.0`) before
building locally. The default development version is `0.1.0`.
Local archives go to `dist/`. To build both platforms from GitHub, open
[Actions](https://github.com/Vladvlad9/Downloader/actions), select **Build
Downloader**, and run the workflow with the target version. A push of a
`vX.Y.Z` tag also triggers a build with that version. Download the build
from the completed run's **Artifacts** section, then attach the platform ZIP to
the matching public release as a binary asset. Extract the Actions wrapper first.
Keep the names `Downloader-macOS-arm64.zip` and `Downloader-Windows-x64.zip`.
The workflow builds artifacts only. Publishing remains a separate step.

## Troubleshooting

| Issue | What to check |
| --- | --- |
| A link cannot be previewed | Use an individual public video, clip, track, or photo post. SoundCloud requires a direct track URL. Private media, playlists, profiles, and Twitch live streams are outside the current download scope. |
| A site suddenly stops working | In a virtual environment, open **Settings → Update** to update yt-dlp. Packaged builds update yt-dlp with the app release. Site restrictions can still make individual posts unavailable. |
| YouTube shows fewer formats than expected | Check that Deno or a supported Node.js version is available and that yt-dlp is up to date. |
| The file is bigger than estimated | The preview uses the size or bitrate information returned by the source. Merging streams or adding artwork can change the final size. |
| A Twitch edit takes time or produces a large file | The editor encodes the exported video on the CPU and uses lossless output. |

## Project layout and tests

| Path | Purpose |
| --- | --- |
| `main.py` | Desktop entry point and background worker entry point |
| `downloader/window.py` | Main window, platform routing, previews, and download controls |
| `downloader/download.py` | Link validation and yt-dlp arguments |
| `downloader/controller.py`, `downloader/queue.py` | Worker processes, progress, cancellation, and sequencing |
| `downloader/photos.py`, `downloader/photo_tab.py` | Instagram photo downloads and carousel UI |
| `downloader/clip_editor.py`, `downloader/trim_timeline.py` | Twitch editing and export |
| `downloader/track_player.py` | SoundCloud playback UI and MP3 metadata |
| `packaging/build.py` | Native packaging and offline smoke checks |

Run the offline test suite on macOS:

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -v
```

On Windows PowerShell:

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
Remove-Item Env:QT_QPA_PLATFORM
```

Downloader uses [PySide6](https://doc.qt.io/qtforpython-6/),
[yt-dlp](https://github.com/yt-dlp/yt-dlp),
[Instaloader](https://instaloader.github.io/),
[FFmpeg](https://ffmpeg.org/), and
[PyInstaller](https://pyinstaller.org/). See
[third-party notices](packaging/THIRD-PARTY.txt) for bundled components.

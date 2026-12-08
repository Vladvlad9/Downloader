"""Platform-independent input validation and yt-dlp command construction."""

import re
import shutil
import sys
from pathlib import Path
from urllib.parse import SplitResult, parse_qs, urlsplit, urlunsplit


QUALITIES = {"Лучшее доступное": None, "До 1080p": 1080, "До 720p": 720}
PREVIEW_PREFIX = "@@preview@@"
MP3_BITRATE_KBPS = 192
PROGRESS_PREFIX = "@@progress@@"
FILE_PREFIX = "@@file@@"
TITLE_PREFIX = "@@title@@"


def parse_media_url(value: str) -> SplitResult:
    value = value.strip()
    if not value:
        raise ValueError("Вставь ссылку на видео.")
    if "://" not in value:
        value = "https://" + value
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError as exc:
        raise ValueError("Проверь адрес видео.") from exc
    if (
        parts.scheme not in {"http", "https"}
        or parts.username is not None
        or parts.password is not None
        or port is not None
        or any(char.isspace() for char in value)
    ):
        raise ValueError("Нужна обычная ссылка HTTP или HTTPS на видео.")

    return parts


def validate_url(value: str) -> str:
    parts = parse_media_url(value)
    host = parts.hostname or ""
    path = parts.path
    supported = False
    if host in {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}:
        supported = bool(
            (path == "/watch" and parse_qs(parts.query).get("v"))
            or re.fullmatch(r"/(shorts|live)/[\w-]+/?", path)
        )
    elif host in {"youtu.be", "www.youtu.be"}:
        supported = bool(re.fullmatch(r"/[\w-]+/?", path))
    elif host in {"tiktok.com", "www.tiktok.com", "m.tiktok.com"}:
        supported = bool(re.fullmatch(r"/@[^/]+/video/\d+/?|/t/[\w-]+/?", path))
    elif host in {"vm.tiktok.com", "vt.tiktok.com"}:
        supported = bool(re.fullmatch(r"/[\w-]+/?", path))
    elif host == "clips.twitch.tv":
        supported = path.rstrip("/") != "/embed" and bool(
            re.fullmatch(r"/(?:[a-zA-Z0-9_]+/)?[a-zA-Z0-9_-]+/?", path)
        )
    elif host in {"twitch.tv", "www.twitch.tv", "m.twitch.tv", "go.twitch.tv"}:
        supported = bool(re.fullmatch(r"/(?:[a-zA-Z0-9_]+/)?clip/[a-zA-Z0-9_-]+/?", path))
    elif host in {"soundcloud.com", "www.soundcloud.com", "m.soundcloud.com"}:
        track = re.fullmatch(r"/[a-zA-Z0-9_-]+/([a-zA-Z0-9_-]+)/?", path)
        supported = bool(track and track[1] not in {"tracks", "sets", "albums", "reposts", "likes", "popular-tracks"})
    if not supported:
        raise ValueError("Нужна ссылка на отдельное видео YouTube или TikTok, клип Twitch либо трек SoundCloud.")
    return urlunsplit((parts.scheme, parts.netloc, path, parts.query, ""))


def video_platform(url: str) -> str:
    """Identify a URL already accepted by validate_url."""
    host = urlsplit(url).hostname or ""
    if host.endswith("tiktok.com"):
        return "TikTok"
    if host.endswith("twitch.tv"):
        return "Twitch"
    if host.endswith("soundcloud.com"):
        return "SoundCloud"
    return "YouTube"


def find_tools() -> dict[str, str | None]:
    if getattr(sys, "frozen", False):
        suffix = ".exe" if sys.platform == "win32" else ""
        directory = Path(sys._MEIPASS) / "tools"
        result = {}
        for name in ("ffmpeg", "ffprobe", "deno", "node"):
            bundled = directory / f"{name}{suffix}"
            result[name] = str(bundled) if bundled.is_file() else None
        return result
    return {name: shutil.which(name) for name in ("ffmpeg", "ffprobe", "deno", "node")}


def build_arguments(
    url: str, folder: Path, height: int | None, tools: dict, *, exact_height: bool = False,
    audio_only: bool = False, twitch_orientation: str | None = None,
) -> list[str]:
    url = validate_url(url)
    if audio_only and not tools.get("ffmpeg"):
        raise ValueError("Для сохранения MP3 установи FFmpeg и добавь его в PATH.")
    if height is not None and (not isinstance(height, int) or height < 1):
        raise ValueError("Неизвестное ограничение качества.")
    condition = "=" if exact_height else "<="
    limit = f"[height{condition}{height}]" if height else ""
    # Prefer H.264 + AAC so the saved video plays with sound in native players.
    compatible = f"b[ext=mp4][vcodec^=avc1][acodec^=mp4a]{limit}"
    combined = f"{compatible}/b{limit}"
    if tools.get("ffmpeg"):
        compatible_pair = f"bv[ext=mp4][vcodec^=avc1]{limit}+ba[ext=m4a][acodec^=mp4a]"
        format_selector = f"{compatible_pair}/{compatible}/bv{limit}+ba/b{limit}"
    else:
        format_selector = combined
    if audio_only:
        format_selector = "ba/b"
    suffix = " (mp3)" if audio_only else " (audio)"
    if twitch_orientation and not audio_only:
        operator = {"landscape": "!^=", "portrait": "^="}[twitch_orientation]
        format_selector = f"b[format_id{operator}portrait]{limit}"
        suffix = f" ({twitch_orientation})"
    # Machine-readable output is separate from human-readable diagnostic lines.
    progress = (
        'download:' + PROGRESS_PREFIX + '{"status":%(progress.status)j,'
        '"downloaded":%(progress.downloaded_bytes|0)j,'
        '"total":%(progress.total_bytes,progress.total_bytes_estimate|0)j,'
        '"speed":%(progress.speed|0)j,"eta":%(progress.eta|0)j}'
    )
    arguments = [
        "--ignore-config", "--no-plugin-dirs", "--no-playlist", "--playlist-items", "1",
        "--no-simulate", "--newline", "--progress", "--progress-delta", "0.3",
        "--no-color", "--encoding", "utf-8", "--no-overwrites", "--windows-filenames",
        "--socket-timeout", "20", "--retries", "3", "--fragment-retries", "3",
        "--match-filter", "!is_live", "--format", format_selector,
        "--paths", str(folder), "--output", f"%(title).140B [%(id)s]{suffix}.%(ext)s",
        "--progress-template", progress,
        "--print", f"before_dl:{TITLE_PREFIX}%(title)j",
        "--print", f"after_move:{FILE_PREFIX}%(filepath)j",
    ]
    if audio_only:
        arguments += [
            "--extract-audio", "--audio-format", "mp3",
            "--audio-quality", f"{MP3_BITRATE_KBPS}K", "--embed-metadata", "--embed-thumbnail",
        ]
    if tools.get("ffmpeg"):
        arguments += ["--ffmpeg-location", tools["ffmpeg"]]
    for runtime in ("deno", "node"):
        if tools.get(runtime):
            arguments += ["--js-runtimes", f"{runtime}:{tools[runtime]}"]
            break
    return arguments + ["--", url]


def preview_arguments(url: str, tools: dict) -> list[str]:
    url = validate_url(url)
    arguments = [
        "--ignore-config", "--no-plugin-dirs", "--no-playlist", "--playlist-items", "1",
        "--simulate", "--no-color", "--encoding", "utf-8", "--socket-timeout", "15",
        "--retries", "0", "--match-filter", "!is_live",
        "--print", PREVIEW_PREFIX + '{"title":%(title)j,"duration":%(duration|0)j,'
        '"artist":%(artist,creator,uploader|null)j,"thumbnail":%(thumbnail|null)j,"thumbnails":%(thumbnails.:.{id,url})j,'
        '"formats":%(formats.:.{format_id,height,ext,vcodec,acodec,filesize,filesize_approx,tbr,abr})j}',
    ]
    if video_platform(url) == "SoundCloud":
        arguments += ["--format", "ba"]
    for runtime in ("deno", "node"):
        if tools.get(runtime):
            arguments += ["--js-runtimes", f"{runtime}:{tools[runtime]}"]
            break
    return arguments + ["--", url]

"""Estimate output size from the formats reported by yt-dlp."""

import math

from downloader.download import MP3_BITRATE_KBPS


def _positive_number(value):
    return value if isinstance(value, (int, float)) and math.isfinite(value) and value > 0 else None


def _estimated_formats(formats, height, can_merge):
    # yt-dlp prints formats in ascending preference order. Mirror its download fallbacks.
    ordered = list(reversed(formats))
    video = [f for f in ordered if f.get("vcodec") not in (None, "none")
             and (height is None or f.get("height") == height)]
    combined = [f for f in video if f.get("acodec") not in (None, "none")]
    video_only = [f for f in video if f.get("acodec") == "none"]
    audio_only = [f for f in ordered if f.get("vcodec") == "none" and f.get("acodec") not in (None, "none")]

    def compatible_video(f):
        return f.get("ext") == "mp4" and (f.get("vcodec") or "").startswith("avc1")

    def compatible_audio(f):
        return (f.get("acodec") or "").startswith("mp4a")

    compatible_pair = next((f for f in video_only if compatible_video(f)), None)
    aac = next((f for f in audio_only if f.get("ext") == "m4a" and compatible_audio(f)), None)
    if can_merge and compatible_pair and aac:
        return [compatible_pair, aac]
    compatible = next((f for f in combined if compatible_video(f) and compatible_audio(f)), None)
    if compatible:
        return [compatible]
    if can_merge and video_only and audio_only:
        return [video_only[0], audio_only[0]]
    return combined[:1]


def estimate_bytes(data: dict, height: int | None, can_merge: bool, *, audio_only: bool) -> float | None:
    duration = _positive_number(data.get("duration"))
    if audio_only:
        return duration * MP3_BITRATE_KBPS * 1000 / 8 if duration else None

    selected = _estimated_formats(data.get("formats") or [], height, can_merge)
    if not selected:
        return None
    total = 0
    for fmt in selected:
        size = _positive_number(fmt.get("filesize")) or _positive_number(fmt.get("filesize_approx"))
        if size is None:
            rate = _positive_number(fmt.get("tbr"))
            if rate is None and fmt.get("vcodec") == "none":
                rate = _positive_number(fmt.get("abr"))
            if not rate or not duration:
                return None
            size = duration * rate * 1000 / 8
        total += size
    return total


def size_label(size: float | None) -> str:
    if size is None:
        return "Размер неизвестен"
    for unit, divisor in (("ГБ", 1024**3), ("МБ", 1024**2), ("КБ", 1024)):
        if size >= divisor or unit == "КБ":
            value = f"{size / divisor:.1f}".replace(".", ",")
            return f"Примерно {value} {unit}"

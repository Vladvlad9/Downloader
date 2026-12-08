"""Download the photos from one Instagram publication."""

import json
import re
from pathlib import Path

from downloader.download import FILE_PREFIX, PREVIEW_PREFIX, PROGRESS_PREFIX, parse_media_url


def shortcode(url: str) -> str:
    parts = parse_media_url(url)
    match = re.fullmatch(r"/p/([a-zA-Z0-9_-]+)/?", parts.path)
    if parts.hostname not in {"instagram.com", "www.instagram.com", "m.instagram.com"} or not match:
        raise ValueError("Вставь ссылку на публикацию Instagram (/p/…).")
    return match[1]


def download_photos(url: str, folder: str = "", selection: str = "") -> None:
    import instaloader
    from instaloader.exceptions import InstaloaderException, LoginRequiredException

    try:
        code = shortcode(url)
        loader = instaloader.Instaloader(quiet=True, max_connection_attempts=1, request_timeout=20)
        post = instaloader.Post.from_shortcode(loader.context, code)
        if post.typename == "GraphSidecar":
            images = [(index, node.display_url) for index, node in
                      enumerate(post.get_sidecar_nodes(), 1) if not node.is_video]
        else:
            images = [] if post.is_video else [(1, post.url)]
        if not images:
            raise ValueError("В публикации нет фотографий.")
        if not folder:
            print(PREVIEW_PREFIX + json.dumps({"images": images}), flush=True)
            return
        if selection:
            selected = set(json.loads(selection))
            images = [(index, source) for index, source in images if index in selected]
            if not images:
                raise ValueError("Выбранные фотографии недоступны.")
        target = Path(folder) / f"instagram-{code}"
        target.mkdir(parents=True, exist_ok=True)
        for done, (index, image_url) in enumerate(images, 1):
            base = target / f"instagram-{code}-{index:02}"
            path = saved_image(base)
            if path is None:
                loader.download_pic(str(base), image_url, post.date_utc)
                path = saved_image(base)
            if path is None:
                raise ValueError("Не удалось сохранить фотографию.")
            print("\n" + PROGRESS_PREFIX + json.dumps({"downloaded": done, "total": len(images)}), flush=True)
        print(FILE_PREFIX + json.dumps(str(path)), flush=True)
    except LoginRequiredException:
        print("ERROR: Instagram требует вход для этой публикации.", flush=True)
        raise SystemExit(1)
    except (InstaloaderException, ValueError, OSError) as exc:
        print(f"ERROR: {exc}", flush=True)
        raise SystemExit(1)


def saved_image(base: Path) -> Path | None:
    for extension in (".jpg", ".jpeg", ".png", ".webp", ".avif"):
        path = base.with_suffix(extension)
        if path.is_file() and path.stat().st_size:
            return path
    return None

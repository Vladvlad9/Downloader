"""Build and smoke-test the native Downloader package on macOS ARM64 or Windows x64."""

import gzip
import hashlib
import json
import os
import platform
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import wave
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen

import certifi

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
FFMPEG = "https://github.com/eugeneware/ffmpeg-static/releases/download/b6.1.1"
DENO = "https://github.com/denoland/deno/releases/download/v2.9.8"
ASSETS = {
    "macOS-arm64": (
        "darwin-arm64", "aarch64-apple-darwin",
        ("8923876afa8db5585022d7860ec7e589af192f441c56793971276d450ed3bbfa",
         "d986a8ec7b030899fe66a8a288ed809a3543338705a3ce178cfb85869c5d80be",
         "9f0bf660393da2eaff044cdc7444cb08c73f235849b61d224d825a194ce7c98e",
         "cb48bf09a11f5fb576cddb0431c8f5ed0a60157a9ec942adffc13907cbe083f2"),
    ),
    "Windows-x64": (
        "win32-x64", "x86_64-pc-windows-msvc",
        ("8883a3dffbd0a16cf4ef95206ea05283f78908dbfb118f73c83f4951dcc06d77",
         "f309e6223ad89d2fe54bccd420a7709b66fd27540674e92309578ed491a43c8d",
         "cba84b26e0df5ae7f74fc66b86a95b866872a86292ebd84fa1e959927edd93bf",
         "8ceb4b9ee5adedde47b31e975c1d90c73ad27b6b165a1dcd80c7c545eb65b903"),
    ),
}


def verified_download(url, checksum, directory):
    path = directory / url.rsplit("/", 1)[1]
    if not path.exists():
        print(f"Downloading {path.name}", flush=True)
        request = Request(url, headers={"User-Agent": "Downloader-build"})
        with urlopen(request, timeout=90, context=ssl.create_default_context(cafile=certifi.where())) as response:
            with tempfile.NamedTemporaryFile(dir=directory, delete=False) as temporary:
                try:
                    shutil.copyfileobj(response, temporary)
                finally:
                    staged = Path(temporary.name)
            with staged.open("rb") as binary:
                matches = hashlib.file_digest(binary, "sha256").hexdigest() == checksum
            if not matches:
                staged.unlink()
                raise RuntimeError(f"Unexpected checksum for {url}")
            staged.replace(path)
    with path.open("rb") as binary:
        if hashlib.file_digest(binary, "sha256").hexdigest() != checksum:
            raise RuntimeError(f"Checksum mismatch: {path}")
    return path


def prepare_tools(target, cache, tools):
    ffmpeg_arch, deno_arch, hashes = ASSETS[target]
    suffix = ".exe" if target.startswith("Windows") else ""
    tools.mkdir()
    for name, checksum in zip(("ffmpeg", "ffprobe"), hashes[:2]):
        archive = verified_download(f"{FFMPEG}/{name}-{ffmpeg_arch}.gz", checksum, cache)
        destination = tools / f"{name}{suffix}"
        with gzip.open(archive, "rb") as source, destination.open("wb") as output:
            shutil.copyfileobj(source, output)
        destination.chmod(0o755)
    archive = verified_download(f"{DENO}/deno-{deno_arch}.zip", hashes[2], cache)
    destination = tools / f"deno{suffix}"
    with zipfile.ZipFile(archive) as bundle, bundle.open(destination.name) as source, destination.open("wb") as output:
        shutil.copyfileobj(source, output)
    destination.chmod(0o755)
    license_file = verified_download(f"{FFMPEG}/{ffmpeg_arch}.LICENSE", hashes[3], cache)
    shutil.copyfile(license_file, tools / "FFmpeg-LICENSE.txt")


def smoke_test(executable, work):
    environment = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    result = subprocess.run([str(executable), "--check-build"], check=True, capture_output=True,
                            text=True, encoding="utf-8", timeout=60, env=environment)
    report = json.loads(result.stdout)
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    test_audio = work / "test.wav"
    with wave.open(str(test_audio), "wb") as sound:
        sound.setparams((1, 2, 44100, 0, "NONE", "not compressed"))
        sound.writeframes(b"\x00\x00" * 44100)
    info = work / "test.json"
    info.write_text(json.dumps({
        "id": "test", "title": "Build smoke test", "uploader": "Downloader",
        "formats": [{"format_id": "test", "url": test_audio.as_uri(), "ext": "wav",
                     "vcodec": "none", "acodec": "pcm_s16le"}],
    }), encoding="utf-8")
    result = subprocess.run([
        str(executable), "--worker", "--ignore-config", "--enable-file-urls", "--load-info-json", str(info),
        "--ffmpeg-location", report["ffmpeg"], "--extract-audio", "--audio-format", "mp3",
        "--embed-metadata", "--output", str(work / "smoke.%(ext)s"),
    ], check=True, capture_output=True, timeout=60, env=environment)
    if not (work / "smoke.mp3").is_file() or not result.stdout:
        raise RuntimeError("The bundled download worker failed its MP3 smoke test.")
    print("Bundled GUI, worker and MP3 conversion passed.", flush=True)


def main():
    key = (sys.platform, platform.machine().lower())
    if key == ("darwin", "arm64"):
        target, options = "macOS-arm64", ["--windowed", "--target-architecture", "arm64"]
    elif key in {("win32", "amd64"), ("win32", "x86_64")}:
        target, options = "Windows-x64", ["--hide-console", "hide-early"]
    else:
        raise SystemExit("Build on macOS Apple Silicon or Windows x64 using native Python.")

    cache = ROOT / "build" / "tool-cache"
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="downloader-build-") as directory:
        work = Path(directory)
        tools = work / "tools"
        prepare_tools(target, cache, tools)
        version = os.environ.get("DOWNLOADER_VERSION") or "0.1.0"
        if not re.fullmatch(r"v?\d+\.\d+\.\d+", version):
            raise SystemExit("DOWNLOADER_VERSION must be vX.Y.Z")
        version_file = work / "version.txt"
        version_file.write_text(version.lstrip("v"), encoding="ascii")
        command = [
            sys.executable, "-m", "PyInstaller", "--noconfirm", "--onedir", "--name", "Downloader",
            "--distpath", str(DIST), "--workpath", str(work / "pyinstaller"), "--specpath", str(work),
            "--add-data", f"{version_file}:.",
            "--collect-all", "yt_dlp", "--collect-all", "yt_dlp_ejs", "--collect-all", "curl_cffi",
            "--copy-metadata", "yt-dlp", "--copy-metadata", "yt-dlp-ejs",
            "--add-data", f"{tools / 'FFmpeg-LICENSE.txt'}:licenses",
            "--add-data", f"{ROOT / 'packaging' / 'THIRD-PARTY.txt'}:licenses",
            *options,
        ]
        for tool in tools.iterdir():
            if tool.name != "FFmpeg-LICENSE.txt":
                command += ["--add-binary", f"{tool}:tools"]
        subprocess.run([*command, str(ROOT / "main.py")], check=True, cwd=ROOT)
        mac = sys.platform == "darwin"
        app = DIST / ("Downloader.app" if mac else "Downloader")
        executable = app / ("Contents/MacOS/Downloader" if mac else "Downloader.exe")
        smoke_test(executable, work)
        name = f"Downloader-{target}"
        if mac:
            archive = work / f"{name}.zip"
            subprocess.run(["/usr/bin/ditto", "-c", "-k", "--keepParent", str(app), str(archive)], check=True)
        else:
            archive = Path(shutil.make_archive(str(work / name), "zip", str(DIST), app.name))
        output = DIST / archive.name
        shutil.move(str(archive), output)
        print(f"Package: {output}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        if error.stdout:
            print(error.stdout, file=sys.stderr)
        if error.stderr:
            print(error.stderr, file=sys.stderr)
        raise

"""Offline smoke checks for the packaged app and its bundled tools."""

import json
import subprocess
import sys
from importlib.metadata import version
from importlib.resources import files

from downloader.download import find_tools


def check_bundle():
    if not getattr(sys, "frozen", False):
        raise RuntimeError("Run the build check with the packaged Downloader.")
    tools = find_tools()
    report = {"yt-dlp": version("yt-dlp")}
    if not files("yt_dlp_ejs").joinpath("yt").is_dir():
        raise RuntimeError("The package is missing yt-dlp EJS scripts.")
    for name in ("ffmpeg", "ffprobe", "deno"):
        binary = tools[name]
        if not binary:
            raise RuntimeError(f"Missing bundled {name}")
        flag = "--version" if name == "deno" else "-version"
        output = subprocess.check_output([binary, flag], text=True, encoding="utf-8", timeout=15)
        report[name] = binary
        report[f"{name}_version"] = output.splitlines()[0]
    print(json.dumps(report), flush=True)

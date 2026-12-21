"""Open an explicitly selected browser without interpolating a shell command."""

import os
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path
from typing import Literal

Browser = Literal["default", "chrome", "brave", "edge", "firefox"]
WINDOWS = {
    "chrome": "Google/Chrome/Application/chrome.exe",
    "brave": "BraveSoftware/Brave-Browser/Application/brave.exe",
    "edge": "Microsoft/Edge/Application/msedge.exe",
    "firefox": "Mozilla Firefox/firefox.exe",
}
MAC = {
    "chrome": "Google Chrome",
    "brave": "Brave Browser",
    "edge": "Microsoft Edge",
    "firefox": "Firefox",
}
LINUX = {
    "chrome": "google-chrome",
    "brave": "brave-browser",
    "edge": "microsoft-edge",
    "firefox": "firefox",
}


def launch(browser: Browser, url: str):
    if browser == "default":
        return webbrowser.open_new(url)
    if sys.platform == "darwin":
        return (
            subprocess.run(
                ["open", "-a", MAC[browser], url], check=False, capture_output=True
            ).returncode
            == 0
        )
    if sys.platform == "win32":
        paths = [
            Path(os.environ[k]) / WINDOWS[browser]
            for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")
            if k in os.environ
        ]
        exe = next((p for p in paths if p.is_file()), None)
    else:
        exe = shutil.which(LINUX[browser])
    if not exe:
        return False
    subprocess.Popen(
        [str(exe), url],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return True

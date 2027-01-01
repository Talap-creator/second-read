"""Desktop launcher: what the installed app runs when a journalist double-clicks "Second Read".

- keeps models and downloads in the user's own folder (%LOCALAPPDATA%\\SecondRead on Windows), never in the
  install folder, which is read-only;
- on first start copies the models that ship with the installer there, so the app works offline;
- if Second Read is already running, just opens the page again instead of starting a second copy;
- otherwise starts the local server on 127.0.0.1 and opens the browser.
Closing the small window stops it.
"""
from __future__ import annotations

import os
import shutil
import socket
import sys
import urllib.request
import webbrowser
from pathlib import Path

PORTS = range(8765, 8775)


def _data_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "SecondRead"


def _bundled_models() -> Path | None:
    root = Path(getattr(sys, "_MEIPASS", "")) if getattr(sys, "frozen", False) else None
    return root / "bundled-cache" if root and (root / "bundled-cache").is_dir() else None


def _prepare_cache() -> Path:
    cache = Path(os.environ.get("SECONDREAD_CACHE") or _data_dir() / "cache")
    cache.mkdir(parents=True, exist_ok=True)
    src = _bundled_models()
    if src:
        for item in src.iterdir():
            dest = cache / item.name
            if not dest.exists():
                print(f"First start: setting up {item.name}...")
                shutil.copytree(item, dest) if item.is_dir() else shutil.copy2(item, dest)
    os.environ["SECONDREAD_CACHE"] = str(cache)
    return cache


def _running_here(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=1.5) as r:
            return b"Second Read" in r.read(4000)
    except OSError:
        return False


def _free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def main() -> int:
    for port in PORTS:
        if _running_here(port):
            print(f"Second Read is already running: opening http://127.0.0.1:{port}/")
            if not os.environ.get("SECONDREAD_NO_BROWSER"):
                webbrowser.open(f"http://127.0.0.1:{port}/")
            return 0
    port = next((p for p in PORTS if _free(p)), None)
    if port is None:
        print("No free port between 8765 and 8774. Close other programs using them and try again.")
        input("Press Enter to close.")
        return 1
    _prepare_cache()
    print("Second Read\n-----------\nThe page opens in your browser. Drafts and sources stay on this computer.")
    print("Keep this window open while you work; close it to stop Second Read.\n")
    from .web import serve

    serve(port, open_browser=not os.environ.get("SECONDREAD_NO_BROWSER"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

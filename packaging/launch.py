"""Entry point for the packaged desktop app (PyInstaller)."""
import multiprocessing

from secondread.app import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())

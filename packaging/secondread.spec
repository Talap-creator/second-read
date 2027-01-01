# PyInstaller spec for the Second Read desktop app.
# Build:  pyinstaller packaging/secondread.spec --noconfirm   (from the repository root, in the venv)
# Set SECONDREAD_BUNDLE_CACHE to a folder holding models/ (the meaning-search model) to ship it offline.
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules, copy_metadata

ROOT = Path(SPECPATH).parent
datas, binaries, hidden = [], [], []

for pkg in ("secondread", "trafilatura", "justext", "courlan", "htmldate", "dateparser", "tldextract", "docx",
            "faster_whisper", "fastembed", "en_core_web_sm"):
    try:
        datas += collect_data_files(pkg)
    except Exception:
        pass
for pkg in ("spacy", "thinc", "en_core_web_sm", "fastembed", "tokenizers", "huggingface_hub", "tldextract",
            "second-read", "requests", "tqdm", "filelock", "numpy"):
    try:
        datas += copy_metadata(pkg)
    except Exception:
        pass
for pkg in ("spacy", "thinc", "ctranslate2", "en_core_web_sm"):
    d, b, h = collect_all(pkg)
    datas, binaries, hidden = datas + d, binaries + b, hidden + h
hidden += collect_submodules("uvicorn") + collect_submodules("sourcecheck") + collect_submodules("dns")
hidden += ["secondread.web", "secondread.semantic", "multipart", "python_multipart"]

bundle = os.environ.get("SECONDREAD_BUNDLE_CACHE")
if bundle and (Path(bundle) / "models").is_dir():
    datas.append((str(Path(bundle) / "models"), "bundled-cache/models"))

a = Analysis(
    [str(ROOT / "packaging" / "launch.py")],
    pathex=[str(ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden,
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "torch", "tensorflow"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="SecondRead", console=True,
          icon=None, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="SecondRead", upx=False)

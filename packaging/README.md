# Building the desktop app and the Windows installer

The GitHub workflow `.github/workflows/installer.yml` does all of this on a Windows runner. To do it by hand:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[nlp,audio,build]"
.venv\Scripts\python -m spacy download en_core_web_sm
# download the meaning-search model once, into a folder that will ship inside the app
$env:SECONDREAD_CACHE = "$PWD\bundle-cache"
.venv\Scripts\python -c "from secondread.semantic import _model, DEFAULT_MODEL; _model(DEFAULT_MODEL)"
$env:SECONDREAD_BUNDLE_CACHE = "$PWD\bundle-cache"
.venv\Scripts\pyinstaller packaging\secondread.spec --noconfirm
# -> dist\SecondRead\SecondRead.exe ; then, with Inno Setup installed:
ISCC packaging\installer.iss
# -> dist\SecondRead-Setup-0.1.0.exe
```

What the app does when started (`src/secondread/app.py`): keeps models in `%LOCALAPPDATA%\SecondRead`
(copying the bundled ones there on first start), reuses a copy that is already running, otherwise starts the
local server on 127.0.0.1 (port 8765, or the next free one up to 8774) and opens the browser.

"""Local web page. Binds to 127.0.0.1 only: drafts and interviews stay on this computer.

The only outbound requests are ones the user asks for: fetching a source URL,
and the one-time download of the small embedding model.
"""
from __future__ import annotations

import threading
import webbrowser
from importlib import resources
from urllib.parse import urlparse

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, PlainTextResponse, Response
from starlette.concurrency import run_in_threadpool

from . import report
from .match import check
from .sources import from_bytes, from_text, from_url

app = FastAPI(title="Second Read", docs_url=None, redoc_url=None)
STATIC = resources.files("secondread") / "static"
LOCAL_HOSTS = {"127.0.0.1", "localhost"}
MAX_UPLOAD_BYTES = 300 * 1024 * 1024  # an hour of audio fits; a runaway upload does not


def _hostname(value: str) -> str | None:
    try:
        return urlparse("//" + value).hostname
    except ValueError:
        return None


@app.middleware("http")
async def local_only(request: Request, call_next):
    """Only this computer's browser, on this page, may use the API.
    - Host must be 127.0.0.1/localhost: blocks DNS-rebinding pages from reading answers.
    - POSTs from another site's page are refused (Origin / Sec-Fetch-Site): blocks a web page you visit
      from making Second Read fetch addresses on your network."""
    if _hostname(request.headers.get("host", "")) not in LOCAL_HOSTS:
        return PlainTextResponse("Second Read only answers on 127.0.0.1", status_code=403)
    if request.method not in ("GET", "HEAD"):
        origin = request.headers.get("origin")
        if origin and (origin == "null" or urlparse(origin).hostname not in LOCAL_HOSTS):
            return PlainTextResponse("cross-site request refused", status_code=403)
        site = request.headers.get("sec-fetch-site")
        if site and site not in ("same-origin", "none"):
            return PlainTextResponse("cross-site request refused", status_code=403)
    return await call_next(request)


@app.get("/", response_class=HTMLResponse)
def index():
    return (STATIC / "index.html").read_text(encoding="utf-8")


@app.get("/static/{name}")
def static(name: str):
    if name not in ("style.css", "render.js", "app.js", "example.json"):
        raise HTTPException(404)
    mt = {"css": "text/css", "js": "application/javascript", "json": "application/json"}[name.rsplit(".", 1)[1]]
    return Response((STATIC / name).read_text(encoding="utf-8"), media_type=mt)


@app.post("/api/check")
async def api_check(
    draft: str = Form(...),
    source_text: str = Form(""),
    urls: str = Form(""),
    semantic: bool = Form(True),
    files: list[UploadFile] = File(default=[]),
):
    docs, errors = [], []
    if source_text.strip():
        docs.append(from_text(source_text, "pasted source"))
    for f in files:
        if not f.filename:
            continue
        try:
            data = await f.read(MAX_UPLOAD_BYTES + 1)
            if len(data) > MAX_UPLOAD_BYTES:
                raise ValueError(f"file is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB")
            docs.append(await run_in_threadpool(from_bytes, data, f.filename))
        except Exception as e:
            errors.append(f"{f.filename}: {e}")
    for u in [u.strip() for u in urls.splitlines() if u.strip()]:
        try:
            docs.append(await run_in_threadpool(from_url, u, public_only=True))
        except Exception as e:
            errors.append(f"{u}: {e}")
    if not docs:
        raise HTTPException(400, "Add at least one source. " + " ".join(errors))
    rep = await run_in_threadpool(check, draft, docs, semantic=semantic)
    rep["draft"] = draft
    rep["errors"] = errors
    return rep


@app.get("/source-check", response_class=HTMLResponse)
def source_check_page():
    return (STATIC / "source-check.html").read_text(encoding="utf-8")


@app.post("/api/source-check")
def api_source_check(name: str = Form(...), org: str = Form(""), email: str = Form(""), org_url: str = Form(""),
                     staff_url: str = Form("")):
    from sourcecheck import build_card

    if not name.split():
        raise HTTPException(400, "Enter the person's name.")
    card = build_card(name, org or None, email or None, org_url or None, staff_url or None, public_only=True)
    return card.to_dict()


@app.post("/api/report.html")
async def api_report(payload: dict):
    return HTMLResponse(report.to_html(payload), headers={"Content-Disposition": 'attachment; filename="second-read-report.html"'})


def serve(port: int = 8765, open_browser: bool = True):
    import uvicorn

    url = f"http://127.0.0.1:{port}/"
    if open_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    print(f"Second Read running at {url}  (Ctrl+C to stop)")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")

"""Loading source material: plain text, .docx, PDF, web pages, audio (optional).

Every loader returns a SourceDoc whose `text` is what we search, plus anchors
(page breaks) so a match can be reported as "page 3, line 12" or with the
nearest transcript timestamp / speaker label.
"""
from __future__ import annotations

import bisect
import io
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

TIMESTAMP_RE = re.compile(r"\[?\(?\b(\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d+)?)\b\)?\]?")
SPEAKER_RE = re.compile(r"^\s*(?:\[[^\]]*\]\s*)?([A-Z][\w.'’ -]{0,40}?)\s*:\s", re.MULTILINE)
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".mp4", ".webm", ".aac"}


@dataclass
class SourceDoc:
    name: str
    text: str
    kind: str = "text"
    page_starts: list[int] = field(default_factory=list)  # char offsets where pages begin (PDF)

    def __post_init__(self):
        self._line_starts = [0] + [m.end() for m in re.finditer(r"\n", self.text)]
        self._speakers = [(m.start(), m.group(1).strip()) for m in SPEAKER_RE.finditer(self.text)]

    def locate(self, offset: int) -> str:
        parts = []
        if self.page_starts:
            parts.append(f"page {bisect.bisect_right(self.page_starts, offset)}")
        parts.append(f"line {bisect.bisect_right(self._line_starts, offset)}")
        ts = self.timestamp_at(offset)
        if ts:
            parts.append(f"~{ts}")
        return ", ".join(parts)

    def timestamp_at(self, offset: int) -> str | None:
        window = self.text[max(0, offset - 600) : offset + 1]
        hits = TIMESTAMP_RE.findall(window)
        return hits[-1] if hits else None

    def speaker_at(self, offset: int) -> str | None:
        """Speaker label of a transcript line ('JANE DOE: ...') covering offset."""
        if not self._speakers:
            return None
        i = bisect.bisect_right([s for s, _ in self._speakers], offset) - 1
        return self._speakers[i][1] if i >= 0 else None


def from_text(text: str, name: str = "pasted text") -> SourceDoc:
    return SourceDoc(name=name, text=text.replace("\r\n", "\n"))


def from_docx(data: bytes, name: str) -> SourceDoc:
    import docx  # python-docx

    d = docx.Document(io.BytesIO(data))
    paras = [p.text for p in d.paragraphs]
    for table in d.tables:
        for row in table.rows:
            paras.append(" | ".join(c.text for c in row.cells))
    return SourceDoc(name=name, text="\n".join(paras), kind="docx")


def from_pdf(data: bytes, name: str) -> SourceDoc:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    chunks, starts, pos = [], [], 0
    for page in reader.pages:
        t = page.extract_text() or ""
        starts.append(pos)
        chunks.append(t)
        pos += len(t) + 2
    text = "\n\n".join(chunks)
    # join words split across lines ("løs-\nning", "govern-\nment"); only before a lowercase letter,
    # so real hyphenated names and ranges are left alone
    text = re.sub(r"(\w)-[ \t]*\n[ \t]*(?=[a-zà-öø-ÿ])", r"\1", text)
    if not text.strip():
        raise ValueError(f"{name}: PDF has no extractable text (scanned image?). OCR is not supported yet.")
    return SourceDoc(name=name, text=text, kind="pdf", page_starts=starts)


def from_html(html: str, name: str) -> SourceDoc:
    import trafilatura

    text = trafilatura.extract(html, include_comments=False, include_tables=True, favor_recall=True)
    if not text:
        # fall back to crude tag stripping
        text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S | re.I)
        text = re.sub(r"<[^>]+>", " ", text)
    return SourceDoc(name=name, text=text, kind="web")


def from_url(url: str, timeout: float = 20.0) -> SourceDoc:
    import httpx

    headers = {"User-Agent": "Mozilla/5.0 (compatible; second-read/0.1; open-source fact-check tool)"}
    r = httpx.get(url, headers=headers, timeout=timeout, follow_redirects=True)
    r.raise_for_status()
    ctype = r.headers.get("content-type", "")
    if "pdf" in ctype or url.lower().endswith(".pdf"):
        return from_pdf(r.content, url)
    if "text/plain" in ctype:
        return from_text(r.text, url)
    return from_html(r.text, url)


def from_audio(path: Path, model_size: str | None = None) -> SourceDoc:
    """Transcribe locally with faster-whisper. Audio never leaves the machine."""
    try:
        from faster_whisper import WhisperModel
    except ImportError as e:  # pragma: no cover - optional extra
        raise RuntimeError("Audio needs the optional extra: pip install 'second-read[audio]'") from e
    size = model_size or os.environ.get("SECONDREAD_WHISPER", "base")
    model = WhisperModel(size, device="cpu", compute_type="int8", download_root=str(cache_dir() / "whisper"))
    lang = os.environ.get("SECONDREAD_LANG", "en") or None  # "" = auto-detect
    segments, _info = model.transcribe(str(path), vad_filter=True, language=lang)
    lines = []
    for s in segments:
        m, sec = divmod(int(s.start), 60)
        h, m = divmod(m, 60)
        lines.append(f"[{h:02d}:{m:02d}:{sec:02d}] {s.text.strip()}")
    return SourceDoc(name=path.name, text="\n".join(lines), kind="audio")


def from_bytes(data: bytes, filename: str) -> SourceDoc:
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        return from_pdf(data, filename)
    if ext == ".docx":
        return from_docx(data, filename)
    if ext in (".html", ".htm"):
        return from_html(data.decode("utf-8", "replace"), filename)
    if ext in AUDIO_EXT:
        import tempfile

        with tempfile.NamedTemporaryFile(suffix=ext, delete=False, dir=cache_dir()) as f:
            f.write(data)
            tmp = Path(f.name)
        try:
            doc = from_audio(tmp)
            doc.name = filename
            return doc
        finally:
            tmp.unlink(missing_ok=True)
    return from_text(data.decode("utf-8", "replace"), filename)


def load(path_or_url: str) -> SourceDoc:
    if re.match(r"https?://", path_or_url):
        return from_url(path_or_url)
    p = Path(path_or_url)
    if p.suffix.lower() in AUDIO_EXT:
        return from_audio(p)
    return from_bytes(p.read_bytes(), p.name)


def cache_dir() -> Path:
    """Where models and downloads go. Override with SECONDREAD_CACHE."""
    d = Path(os.environ.get("SECONDREAD_CACHE") or Path.cwd() / ".secondread-cache")
    d.mkdir(parents=True, exist_ok=True)
    return d

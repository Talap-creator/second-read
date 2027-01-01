"""Loading source material: plain text, .docx, PDF, web pages, audio (optional).

Every loader returns a SourceDoc whose `text` is what we search, plus anchors
(page breaks) so a match can be reported as "page 3, line 12" or with the
nearest transcript timestamp / speaker label.
"""
from __future__ import annotations

import bisect
import io
from collections import Counter, OrderedDict
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

# a timestamp opens a line or sits in brackets ("[00:01:20]", "(12:05)"); "at 10:30" in prose is not one
TIMESTAMP_RE = re.compile(r"(?:^[ \t]*|[\[(])(\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d+)?)\b", re.MULTILINE)
SPEAKER_RE = re.compile(r"^\s*(?:\[[^\]]*\]\s*)?([A-Z][\w.'’ -]{0,40}?)\s*:\s", re.MULTILINE)
# labels that never name the person quoted: Q/A transcripts, numbered speakers, editorial notes
NOT_A_SPEAKER = re.compile(r"^(?:Q|A|Question|Answer|Speaker\s*\d+|Unknown|Update|Updated|Correction|Clarification|"
                           r"Note|Editor'?s note|Editor’s note|Source|Sources|Photo|Image|Video|Related|Read more)$",
                           re.IGNORECASE)
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".mp4", ".webm", ".aac"}
MAX_FETCH_BYTES = 25 * 1024 * 1024


@dataclass
class SourceDoc:
    name: str
    text: str
    kind: str = "text"
    page_starts: list[int] = field(default_factory=list)  # char offsets where pages begin (PDF)

    def __post_init__(self):
        self._line_starts = [0] + [m.end() for m in re.finditer(r"\n", self.text)]
        cands = [(m.start(), m.group(1).strip()) for m in SPEAKER_RE.finditer(self.text)
                 if not NOT_A_SPEAKER.match(m.group(1).strip())]
        counts = Counter(label for _, label in cands)
        # a speaker label recurs ("Jane Doe:" ... "Jane Doe:") or is written in capitals ("JANE DOE:");
        # editorial lines ("UPDATE:", "Correction:") and Q/A labels were dropped above
        self._speakers = [(s, label) for s, label in cands
                          if counts[label] >= 2 or (label.upper() == label and any(ch.isalpha() for ch in label))]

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
        a = self.text.rfind("\n", 0, max(0, offset - 600)) + 1  # start on a line boundary
        window = self.text[a : offset + 1]
        hits = TIMESTAMP_RE.findall(window)
        return hits[-1] if hits else None

    def speaker_at(self, offset: int) -> str | None:
        """Speaker label of a transcript line ('JANE DOE: ...') covering offset."""
        if not self._speakers:
            return None
        i = bisect.bisect_right([s for s, _ in self._speakers], offset) - 1
        if i < 0:
            return None
        start, label = self._speakers[i]
        if re.search(r"\n[ \t]*\n", self.text[start:offset]):
            return None  # a blank line ends a speaker's turn
        return label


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
        # join words split across lines ("løs-\nning", "govern-\nment"); only before a lowercase letter,
        # so real hyphenated names and ranges are left alone. Done per page so page offsets stay right.
        t = re.sub(r"(\w)-[ \t]*\n[ \t]*(?=[a-zà-öø-ÿ])", r"\1", t)
        starts.append(pos)
        chunks.append(t)
        pos += len(t) + 2
    text = "\n\n".join(chunks)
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


def ensure_public(url: str) -> None:
    """Refuse URLs that point at this computer or the local network (used by the web page, so that
    another site cannot make Second Read fetch your router or intranet)."""
    import ipaddress
    import socket
    from urllib.parse import urlparse

    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ValueError("only http:// and https:// addresses can be fetched")
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80))
    except socket.gaierror as e:
        raise ValueError(f"cannot resolve {p.hostname}") from e
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if not ip.is_global:
            raise ValueError(f"{p.hostname} is a local or private address ({ip}); "
                             "save the page and add it as a file instead")


def fetch(url: str, timeout: float = 20.0, public_only: bool = False, headers: dict | None = None,
          max_bytes: int = MAX_FETCH_BYTES):
    """GET with redirects followed by hand (each hop re-checked when public_only) and a size cap."""
    import httpx

    with httpx.Client(timeout=timeout, follow_redirects=False) as client:
        for _ in range(6):
            if public_only:
                ensure_public(url)
            with client.stream("GET", url, headers=headers) as r:
                if r.is_redirect and "location" in r.headers:
                    url = str(r.url.join(r.headers["location"]))
                    continue
                r.raise_for_status()
                body = bytearray()
                for chunk in r.iter_bytes():
                    body += chunk
                    if len(body) > max_bytes:
                        raise ValueError(f"{url}: larger than {max_bytes // (1024 * 1024)} MB")
                return r.headers.get("content-type", ""), bytes(body), r.encoding or "utf-8", url
    raise ValueError(f"{url}: too many redirects")


def from_url(url: str, timeout: float = 20.0, public_only: bool = False) -> SourceDoc:
    headers = {"User-Agent": "Mozilla/5.0 (compatible; second-read/0.1; open-source fact-check tool)"}
    ctype, body, enc, final = fetch(url, timeout, public_only, headers)
    if "pdf" in ctype or final.lower().endswith(".pdf") or url.lower().endswith(".pdf"):
        return from_pdf(body, url)
    text = body.decode(enc, "replace")
    if "text/plain" in ctype:
        return from_text(text, url)
    return from_html(text, url)


_WHISPER: dict = {}


def from_audio(path: Path, model_size: str | None = None) -> SourceDoc:
    """Transcribe locally with faster-whisper. Audio never leaves the machine."""
    try:
        from faster_whisper import WhisperModel
    except ImportError as e:  # pragma: no cover - optional extra
        raise RuntimeError("Audio needs the optional extra: pip install 'second-read[audio]'") from e
    size = model_size or os.environ.get("SECONDREAD_WHISPER", "base")
    key = (size, str(cache_dir()))
    if key not in _WHISPER:  # loading takes seconds: once per process
        _WHISPER[key] = WhisperModel(size, device="cpu", compute_type="int8", download_root=str(cache_dir() / "whisper"))
    model = _WHISPER[key]
    lang = os.environ.get("SECONDREAD_LANG", "en") or None  # "" = auto-detect
    segments, _info = model.transcribe(str(path), vad_filter=True, language=lang)
    lines = []
    for s in segments:
        m, sec = divmod(int(s.start), 60)
        h, m = divmod(m, 60)
        lines.append(f"[{h:02d}:{m:02d}:{sec:02d}] {s.text.strip()}")
    return SourceDoc(name=path.name, text="\n".join(lines), kind="audio")


_AUDIO_CACHE: "OrderedDict[str, str]" = OrderedDict()  # sha256 -> transcript, in memory only, for re-checks
_AUDIO_CACHE_SIZE = 4


def from_bytes(data: bytes, filename: str) -> SourceDoc:
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        return from_pdf(data, filename)
    if ext == ".docx":
        return from_docx(data, filename)
    if ext in (".html", ".htm"):
        return from_html(data.decode("utf-8", "replace"), filename)
    if ext in AUDIO_EXT:
        import hashlib
        import tempfile

        key = hashlib.sha256(data).hexdigest()
        if key in _AUDIO_CACHE:  # the same recording again (the reporter re-checks an edited draft)
            _AUDIO_CACHE.move_to_end(key)
            return SourceDoc(name=filename, text=_AUDIO_CACHE[key], kind="audio")
        with tempfile.NamedTemporaryFile(suffix=ext, delete=False, dir=cache_dir()) as f:
            f.write(data)
            tmp = Path(f.name)
        try:
            doc = from_audio(tmp)
            doc.name = filename
            _AUDIO_CACHE[key] = doc.text
            while len(_AUDIO_CACHE) > _AUDIO_CACHE_SIZE:
                _AUDIO_CACHE.popitem(last=False)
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

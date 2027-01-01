"""Optional meaning-level search with a small local embedding model (fastembed / ONNX, CPU).

Used only as the last step for quotes that were not found verbatim or nearly
verbatim. A semantic hit is reported as DIFFERS ("possible paraphrase"),
never as FOUND.
"""
from __future__ import annotations

import os
import re
import sys
import threading

from .sources import SourceDoc, cache_dir

DEFAULT_MODEL = os.environ.get("SECONDREAD_EMBED_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
SENT_RE = re.compile(r"[^.!?\n]+(?:[.!?]+|\n|$)")
_MODELS: dict = {}  # loading the model takes seconds on a slow PC: load once per process
_LOCK = threading.Lock()


def _model(name: str):
    from fastembed import TextEmbedding

    with _LOCK:
        if name not in _MODELS:
            _MODELS[name] = TextEmbedding(model_name=name, cache_dir=str(cache_dir() / "models"))
        return _MODELS[name]


class SemanticIndex:
    differs_threshold = 0.70
    hint_threshold = 0.50

    def __init__(self, docs: list[SourceDoc], model: str | None = None):
        import numpy as np

        self.np = np
        self.model = _model(model or DEFAULT_MODEL)
        self.spans: list[tuple[int, int, int]] = []  # (doc, start, end)
        texts = []
        for di, d in enumerate(docs):
            sents = [(m.start(), m.end()) for m in SENT_RE.finditer(d.text) if len(m.group().split()) >= 3]
            for k, (s, e) in enumerate(sents):
                self.spans.append((di, s, e))
                texts.append(d.text[s:e])
                if k + 1 < len(sents):  # two-sentence windows catch quotes that span a boundary
                    e2 = sents[k + 1][1]
                    self.spans.append((di, s, e2))
                    texts.append(d.text[s:e2])
        self.matrix = self._embed(texts) if texts else None

    def _embed(self, texts: list[str]):
        v = self.np.array(list(self.model.embed(texts, batch_size=32)), dtype="float32")
        return v / (self.np.linalg.norm(v, axis=1, keepdims=True) + 1e-9)

    @classmethod
    def maybe(cls, docs: list[SourceDoc], model: str | None = None) -> "SemanticIndex | None":
        try:
            return cls(docs, model)
        except ImportError:
            print("second-read: fastembed not installed, semantic step skipped", file=sys.stderr)
        except Exception as e:  # model download failed, offline, etc.
            print(f"second-read: semantic step unavailable ({e})", file=sys.stderr)
        return None

    def nearest(self, text: str):
        if self.matrix is None:
            return None
        q = self._embed([text])[0]
        sims = self.matrix @ q
        i = int(sims.argmax())
        di, s, e = self.spans[i]
        return float(sims[i]), di, s, e

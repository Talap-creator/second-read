"""Match each claim from the draft against the source material.

Order of evidence, strongest first:
  1. exact   - the same words appear in a source (after case/punctuation/filler normalization)
  2. fuzzy   - close wording; we show a word-level diff
  3. semantic- similar meaning only (local embedding model); never counts as "found"

Design rule: only exact evidence yields FOUND. Anything weaker is DIFFERS
(with the evidence shown) or NOT FOUND. A false "all good" is the worst error
this tool can make, so it is tuned to prefer "check this" over "fine".
"""
from __future__ import annotations

import bisect
import re
from dataclasses import asdict, dataclass, field
from difflib import SequenceMatcher

from rapidfuzz import fuzz, process

from .extract import Claim, extract_all, extract_numbers
from .sources import SourceDoc
from .text import Joined, content_words, fold, snippet, tokenize

FOUND, DIFFERS, NOT_FOUND = "found", "differs", "not_found"
ELLIPSIS_RE = re.compile(r"\s*(?:\.\s?\.\s?\.|…|\[[^\]]*\])\s*")
FUZZY_DIFFERS = 0.5  # word-level Dice similarity needed to call wording "close"


@dataclass
class Result:
    claim: Claim
    status: str
    method: str = "none"
    score: float = 0.0
    source: str | None = None
    location: str | None = None
    source_text: str | None = None
    snippet: str | None = None
    diff: list | None = None
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["claim"] = asdict(self.claim)
        return d


class Index:
    """Pre-processed source material."""

    def __init__(self, docs: list[SourceDoc], semantic: bool = True, model: str | None = None):
        self.docs = docs
        self.toks = [tokenize(d.text, drop_fillers=True) for d in docs]
        self.joined = [Joined(t) for t in self.toks]
        self.tok_starts = [[t.start for t in ts] for ts in self.toks]
        self.numbers = [extract_numbers(d.text) for d in docs]
        caps = {}
        for di, d in enumerate(docs):
            for m in re.finditer(r"\b[A-Z][\w'’-]{2,}", d.text):
                caps.setdefault(fold(m.group()), (di, m.start(), m.group()))
        self.caps = caps
        self.semantic = None
        if semantic:
            from .semantic import SemanticIndex

            self.semantic = SemanticIndex.maybe(docs, model)

    def span(self, di: int, ti: int, tj: int) -> tuple[int, int]:
        ts = self.toks[di]
        return ts[ti].start, ts[max(ti, tj - 1)].end

    def evidence(self, r: Result, di: int, s: int, e: int):
        d = self.docs[di]
        r.source = d.name
        r.location = d.locate(s)
        r.source_text = d.text[s:e]
        r.snippet = snippet(d.text, s, e)

    def context_tokens(self, di: int, offset: int, radius: int = 12) -> list[str]:
        i = bisect.bisect_left(self.tok_starts[di], offset)
        ts = self.toks[di][max(0, i - radius) : i + radius]
        return [t.norm for t in ts]


# ---------------------------------------------------------------- quotes
def _passage(text: str, idx: Index) -> Result:
    claim = Claim("quote", text, 0, 0)
    qt = tokenize(text, drop_fillers=True)
    qn = " ".join(t.norm for t in qt)
    if not qt:
        return Result(claim, NOT_FOUND)
    # 1. exact
    for di, j in enumerate(idx.joined):
        hits = j.find_exact(qn)
        if hits:
            r = Result(claim, FOUND, "exact", 1.0)
            s, e = idx.span(di, hits[0], hits[0] + len(qt))
            idx.evidence(r, di, s, e)
            r.extra_offset = (di, s)  # type: ignore[attr-defined]
            if len(hits) > 1:
                r.notes.append(f"appears {len(hits)} times in this source")
            return r
    # 2. fuzzy
    best = None
    qwords = [t.norm for t in qt]
    for di, j in enumerate(idx.joined):
        if not j.text:
            continue
        if len(qn) >= len(j.text):
            ti, tj = 0, len(j.tokens)
        else:
            al = fuzz.partial_ratio_alignment(qn, j.text, score_cutoff=40)
            if al is None:
                continue
            ti, tj = j.token_at(al.dest_start), j.token_at(max(al.dest_start, al.dest_end - 1)) + 1
        pad = max(3, len(qt) // 3)
        ti, tj = max(0, ti - pad), min(len(j.tokens), tj + pad)
        window = [t.norm for t in j.tokens[ti:tj]]
        sm = SequenceMatcher(None, qwords, window, autojunk=False)
        blocks = [b for b in sm.get_matching_blocks() if b.size]
        if not blocks:
            continue
        ws, we = blocks[0].b, blocks[-1].b + blocks[-1].size
        matched = sum(b.size for b in blocks)
        dice = 2 * matched / (len(qwords) + (we - ws))
        if best is None or dice > best[0]:
            best = (dice, di, ti + ws, ti + we)
    if best and best[0] >= FUZZY_DIFFERS:
        dice, di, a, b = best
        srcw = [t.norm for t in idx.toks[di][a:b]]
        r = Result(claim, DIFFERS, "fuzzy", round(dice, 3))
        s, e = idx.span(di, a, b)
        idx.evidence(r, di, s, e)
        r.diff = word_diff(qwords, srcw)
        r.extra_offset = (di, s)  # type: ignore[attr-defined]
        if srcw == qwords:  # identical words, only fillers/punctuation differ
            r.status, r.method = FOUND, "exact"
            r.diff = None
        else:
            r.notes.append("close wording in source, but not the same words")
        return r
    # 3. semantic
    if idx.semantic is not None:
        hit = idx.semantic.nearest(text)
        if hit:
            score, di, s, e = hit
            if score >= idx.semantic.differs_threshold:
                r = Result(claim, DIFFERS, "semantic", round(score, 3))
                idx.evidence(r, di, s, e)
                r.notes.append("similar meaning but different words: possible paraphrase presented as a quote")
                return r
            r = Result(claim, NOT_FOUND, "none", round(score, 3))
            if score >= idx.semantic.hint_threshold:
                idx.evidence(r, di, s, e)
                r.notes.append("not found; closest passage shown is only loosely related")
            return r
    r = Result(claim, NOT_FOUND)
    if best:
        r.score = round(best[0], 3)
    return r


def word_diff(a: list[str], b: list[str]) -> list[dict]:
    out = []
    for op, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        out.append({"op": op, "draft": " ".join(a[i1:i2]), "source": " ".join(b[j1:j2])})
    return out


def check_quote(c: Claim, idx: Index) -> Result:
    parts = [p for p in ELLIPSIS_RE.split(c.text) if len(tokenize(p)) >= 2]
    if len(parts) <= 1:
        r = _passage(c.text if not parts else parts[0], idx)
        r.claim = c
    else:
        subs = [_passage(p, idx) for p in parts]
        rank = {FOUND: 0, DIFFERS: 1, NOT_FOUND: 2}
        worst = max(subs, key=lambda x: rank[x.status])
        r = Result(c, worst.status, worst.method, min(s.score for s in subs), worst.source, worst.location,
                   worst.source_text, worst.snippet, worst.diff, list(worst.notes))
        r.extra_offset = getattr(worst, "extra_offset", None)  # type: ignore[attr-defined]
        r.notes.insert(0, f"quote has omissions (… or [ ]); checked {len(parts)} parts separately: "
                          + ", ".join(s.status for s in subs))
        offs = [getattr(s, "extra_offset", None) for s in subs]
        if r.status == FOUND and offs and all(offs):
            same_doc = len({o[0] for o in offs}) == 1
            ordered = all(offs[i][1] < offs[i + 1][1] for i in range(len(offs) - 1))
            spread = offs[-1][1] - offs[0][1]
            if not same_doc or not ordered or spread > 3000:
                r.status = DIFFERS
                r.notes.append("all parts exist, but far apart / out of order / in different sources: "
                               "check that the omission does not change the meaning")
    # speaker check against transcript labels
    off = getattr(r, "extra_offset", None)
    if off and c.speaker and c.speaker.lower() not in ("he", "she", "they", "it"):
        label = idx.docs[off[0]].speaker_at(off[1])
        if label and not _same_person(c.extra.get("speaker_full", c.speaker), label):
            r.notes.append(f"draft attributes this to {c.speaker!r}, but in the transcript the speaker label is {label!r}")
            if r.status == FOUND:
                r.status = DIFFERS
    return r


def _same_person(a: str, b: str) -> bool:
    fa, fb = set(fold(a).split()), set(fold(b).split())
    return bool(fa & fb)


# ---------------------------------------------------------------- numbers and dates
def _units_compatible(ua: str, ub: str) -> bool:
    """Same unit, or one side has no unit and the other is a currency ('94 million' vs '$94 million').
    Two different currencies ($ vs £) or a percentage vs a plain number are not compatible."""
    if ua == ub:
        return True
    return {ua[:3], ub[:3]} == {"cur", ""}


def _num_equal(a: tuple, b: tuple) -> bool:
    (va, ua), (vb, ub) = a, b
    return _units_compatible(ua, ub) and abs(va - vb) <= 1e-9 * max(1.0, abs(va))


def _num_close(a: tuple, b: tuple) -> bool:
    (va, ua), (vb, ub) = a, b
    return _units_compatible(ua, ub) and vb != 0 and abs(va - vb) / abs(vb) <= 0.05


def _date_cmp(a: tuple, b: tuple) -> str:
    """'equal' if every component given in the draft (a) matches b; 'related' if partially; else ''."""
    comps = [(x, y) for x, y in zip(a, b) if x is not None and y is not None]
    if not comps:
        return ""
    if all(x == y for x, y in comps) and all(y is not None for x, y in zip(a, b) if x is not None):
        return "equal"
    return "related" if any(x == y for x, y in comps) else ""


def check_number(c: Claim, idx: Index) -> Result:
    dctx = content_words(tokenize(c.context))
    need = 1 if len(dctx) <= 3 else 2
    best_eq, best_diff, best_close, best_same = None, None, None, None
    for di, nums in enumerate(idx.numbers):
        for n in nums:
            if (n.kind == "number") != (c.kind == "number"):
                continue
            sctx = content_words(idx.context_tokens(di, n.start))
            shared = len(dctx & sctx)
            cand = (shared, di, n)
            if c.kind == "number":
                rel = "equal" if _num_equal(c.value, n.value) else ("close" if _num_close(c.value, n.value) else "diff")
                both_cur = c.value[1].startswith("cur") and n.value[1].startswith("cur")
                if rel == "diff" and not both_cur and not _units_compatible(c.value[1], n.value[1]):
                    continue  # a percentage is not evidence against a count, etc.
            else:
                rel = _date_cmp(c.value, n.value) or "diff"
                rel = {"related": "diff"}.get(rel, rel)
                if rel == "diff" and not _date_cmp(c.value, n.value):
                    continue  # unrelated dates are not evidence of anything
            if rel == "diff" and c.kind == "number" and n.value[0] == c.value[0]:
                rel = "same"  # same amount, different currency/unit
            slot = {"equal": "eq", "close": "close", "diff": "diff", "same": "same"}[rel]
            cur = {"eq": best_eq, "close": best_close, "diff": best_diff, "same": best_same}[slot]
            if cur is None or shared > cur[0]:
                if slot == "eq":
                    best_eq = cand
                elif slot == "close":
                    best_close = cand
                elif slot == "same":
                    best_same = cand
                else:
                    best_diff = cand

    def res(status, cand, method, note=None):
        shared, di, n = cand
        r = Result(c, status, method, float(shared))
        idx.evidence(r, di, n.start, n.end)
        if status != FOUND:
            r.diff = [{"op": "replace", "draft": c.text, "source": n.text}] if n.text != c.text else None
        if note:
            r.notes.append(note)
        return r

    eq_s = best_eq[0] if best_eq else -1
    if best_eq and eq_s >= need and eq_s >= max(best_diff[0] if best_diff else -1, best_close[0] if best_close else -1) - 1:
        return res(FOUND, best_eq, "value")
    if best_close and best_close[0] >= need:
        return res(DIFFERS, best_close, "value", "source has a close but not identical figure (rounding?)")
    if best_same and best_same[0] >= 1:  # same amount in another currency is a strong signal on its own
        return res(DIFFERS, best_same, "value", "same amount, different currency or unit")
    if best_diff and best_diff[0] >= max(need, 2):
        return res(DIFFERS, best_diff, "value", "a different figure appears in the source in a similar context")
    if best_eq:
        return res(NOT_FOUND, best_eq, "value",
                   "the same figure appears in the source, but not next to the same words: check it is the same fact")
    return Result(c, NOT_FOUND, notes=["figure not in the sources"])


# ---------------------------------------------------------------- names and titles
def check_name(c: Claim, idx: Index) -> Result:
    nt = tokenize(c.text)
    qn = " ".join(t.norm for t in nt)
    for di, j in enumerate(idx.joined):
        hits = j.find_exact(qn)
        if hits:
            r = Result(c, FOUND, "exact", 1.0)
            idx.evidence(r, di, *idx.span(di, hits[0], hits[0] + len(nt)))
            return r
    surname = nt[-1].norm if nt else ""
    first = nt[0].norm if len(nt) > 1 else None
    for di, j in enumerate(idx.joined):
        for h in j.find_exact(surname):
            prev = idx.toks[di][h - 1] if h > 0 else None
            prev_raw = idx.docs[di].text[prev.start : prev.end] if prev else ""
            if first and prev and prev_raw[:1].isupper() and prev.norm != first and prev.norm not in _HONORIFICS:
                r = Result(c, DIFFERS, "exact", 0.5)
                idx.evidence(r, di, prev.start, idx.toks[di][h].end)
                r.diff = [{"op": "replace", "draft": c.text, "source": idx.docs[di].text[prev.start:idx.toks[di][h].end]}]
                r.notes.append("same surname, different first name in the source")
                return r
            r = Result(c, FOUND, "surname", 0.8)
            idx.evidence(r, di, *idx.span(di, h, h + 1))
            r.notes.append("only the surname appears in the source")
            return r
    # spelling variants
    for t in nt:
        if len(t.norm) < 4 or any(j.find_exact(t.norm) for j in idx.joined):
            continue
        m = process.extractOne(t.norm, list(idx.caps), scorer=fuzz.ratio, score_cutoff=80)
        if m:
            di, off, raw = idx.caps[m[0]]
            r = Result(c, DIFFERS, "fuzzy", m[1] / 100)
            idx.evidence(r, di, off, off + len(raw))
            r.diff = [{"op": "replace", "draft": c.text[t.start:t.end], "source": raw}]
            r.notes.append("similar spelling in the source: possible misspelling")
            return r
    return Result(c, NOT_FOUND, notes=["name not in the sources"])


_HONORIFICS = {"mr", "mrs", "ms", "dr", "prof", "professor", "sen", "senator", "rep", "gov", "mayor", "judge",
               "president", "minister", "chief", "director", "officer", "detective", "sgt", "lt", "capt"}


def check_title(c: Claim, idx: Index) -> Result:
    tw = content_words(tokenize(c.text))
    if not tw:
        return Result(c, NOT_FOUND)
    surname = fold(c.person.split()[-1]) if c.person else ""
    best = None
    for di, j in enumerate(idx.joined):
        for h in j.find_exact(surname):
            near = content_words(idx.toks[di][max(0, h - 40) : h + 40])
            frac = len(tw & near) / len(tw)
            if best is None or frac > best[0]:
                best = (frac, di, h)
    if best and best[0] >= 0.6:
        frac, di, h = best
        r = Result(c, FOUND if frac == 1 else DIFFERS, "near-name", round(frac, 2))
        a, b = max(0, h - 15), min(len(idx.toks[di]), h + 15)
        idx.evidence(r, di, *idx.span(di, a, b))
        if frac < 1:
            r.notes.append(f"only some of the title's words appear near {c.person}")
        return r
    if best and best[0] > 0:
        frac, di, h = best
        r = Result(c, DIFFERS, "near-name", round(frac, 2))
        idx.evidence(r, di, *idx.span(di, max(0, h - 15), min(len(idx.toks[di]), h + 15)))
        r.notes.append(f"the source describes {c.person} differently: compare")
        return r
    note = f"{c.person} is not in the sources" if not best else "title not found near the name"
    return Result(c, NOT_FOUND, notes=[note])


# ---------------------------------------------------------------- top level
CHECKERS = {"quote": check_quote, "number": check_number, "date": check_number, "name": check_name, "title": check_title}


def check(draft: str, docs: list[SourceDoc], semantic: bool = True, model: str | None = None,
          kinds: set[str] | None = None, min_quote_words: int = 3) -> dict:
    if not docs:
        raise ValueError("no sources given")
    idx = Index(docs, semantic=semantic, model=model)
    claims = [c for c in extract_all(draft, min_quote_words) if not kinds or c.kind in kinds]
    results = [CHECKERS[c.kind](c, idx) for c in claims]
    summary = {s: sum(r.status == s for r in results) for s in (FOUND, DIFFERS, NOT_FOUND)}
    summary["total"] = len(results)
    return {
        "summary": summary,
        "semantic": bool(idx.semantic),
        "sources": [{"name": d.name, "kind": d.kind, "chars": len(d.text)} for d in docs],
        "results": [r.to_dict() for r in results],
    }

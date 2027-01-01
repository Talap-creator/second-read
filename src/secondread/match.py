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

from .extract import TITLE_WORDS, Claim, extract_all, extract_numbers
from .sources import SourceDoc
from .text import Joined, content_words, fold, snippet, tokenize

FOUND, DIFFERS, CONTEXT, NOT_FOUND = "found", "differs", "context", "not_found"
STATUSES = (FOUND, DIFFERS, CONTEXT, NOT_FOUND)
ELLIPSIS_RE = re.compile(r"\s*(?:\.\s?\.\s?\.|…|\[[^\]]*\])\s*")
# why an item got its status, and what the reporter should do next (shown on every card)
REASONS = {
    "exact": "Look at the passage shown: the same words are there.",
    "quote_wording": "Compare word by word: the source says it differently. Quote the source, or drop the quote marks.",
    "quote_paraphrase": "Only the meaning is similar. Either find the exact words in the recording, or paraphrase without quote marks.",
    "quote_omission": "Read the full source passage: check the cut or the added words do not change what was said.",
    "bracket_insert": "Check the words in brackets match what the speaker meant.",
    "speaker_mismatch": "Check who said it: the transcript gives another speaker.",
    "figure_context": "The figure is in the source, but next to other words. Read the source sentence: is it the same fact?",
    "figure_rounded": "Check the exact figure in the source, or say it is rounded.",
    "figure_unit": "Check the unit, currency or sign: the amount matches but it is not the same.",
    "figure_different": "The source gives another figure for what looks like the same thing. Check which is right.",
    "name_first": "Check the first name: the source has another one with this surname.",
    "name_surname_only": "Confirm the first name from another source (the source has only the surname).",
    "name_spelling": "Check the spelling against the source.",
    "title_not_attached": "Check the title: the words are near the name, but the source does not give this title.",
    "title_other": "The source describes this person differently. Check the current title.",
    "title_person_missing": "This person is not in the sources: confirm the title elsewhere.",
    "not_in_sources": "Find where this came from, or add the source that has it. Not found is not a verdict that it is false.",
}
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
    reason: str = ""  # machine-readable why (see REASONS); the UI turns it into a next step

    source_speaker: str | None = None  # transcript speaker label at the passage, when there is one

    def to_dict(self) -> dict:
        d = asdict(self)
        d["claim"] = asdict(self.claim)
        d["next"] = REASONS.get(self.reason, "")
        return d


class Index:
    """Pre-processed source material."""

    def __init__(self, docs: list[SourceDoc], semantic: bool = True, model: str | None = None):
        self.docs = docs
        self.toks = [tokenize(d.text, drop_fillers=True) for d in docs]
        self.joined = [Joined(t) for t in self.toks]
        self.tok_starts = [[t.start for t in ts] for ts in self.toks]
        self.numbers = [extract_numbers(d.text, words=True) for d in docs]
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

    def beside(self, di: int, start: int, end: int, window: int = 6) -> tuple[list, list]:
        """Tokens just before (nearest first) and just after the span start..end."""
        i = bisect.bisect_left(self.tok_starts[di], start)
        j = bisect.bisect_left(self.tok_starts[di], end)
        ts = self.toks[di]
        return list(reversed(ts[max(0, i - window) : i])), ts[j : j + window]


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
            r = Result(claim, FOUND, "exact", 1.0, reason="exact")
            s, e = idx.span(di, hits[0], hits[0] + len(qt))
            idx.evidence(r, di, s, e)
            r.extra_offset = (di, s, e)  # type: ignore[attr-defined]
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
        r = Result(claim, DIFFERS, "fuzzy", round(dice, 3), reason="quote_wording")
        s, e = idx.span(di, a, b)
        idx.evidence(r, di, s, e)
        r.diff = word_diff(qwords, srcw)
        r.extra_offset = (di, s, e)  # type: ignore[attr-defined]
        if srcw == qwords:  # identical words, only fillers/punctuation differ
            r.status, r.method, r.reason = FOUND, "exact", "exact"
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
                r = Result(claim, DIFFERS, "semantic", round(score, 3), reason="quote_paraphrase")
                idx.evidence(r, di, s, e)
                r.notes.append("similar meaning but different words: possible paraphrase presented as a quote")
                return r
            r = Result(claim, NOT_FOUND, "none", round(score, 3), reason="not_in_sources")
            if score >= idx.semantic.hint_threshold:
                idx.evidence(r, di, s, e)
                r.notes.append("not found; closest passage shown is only loosely related")
            return r
    r = Result(claim, NOT_FOUND, reason="not_in_sources")
    if best:
        r.score = round(best[0], 3)
    return r


def word_diff(a: list[str], b: list[str]) -> list[dict]:
    out = []
    for op, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        out.append({"op": op, "draft": " ".join(a[i1:i2]), "source": " ".join(b[j1:j2])})
    return out


BRACKET_RE = re.compile(r"\[[^\]]*\]")
MAX_OMISSION_GAP = 400  # characters of source text an ellipsis may skip before we ask for a human look


def check_quote(c: Claim, idx: Index) -> Result:
    raw_parts = [p for p in ELLIPSIS_RE.split(c.text) if tokenize(p)]
    parts = [p for p in raw_parts if len(tokenize(p)) >= 2]
    too_short = [p.strip() for p in raw_parts if len(tokenize(p)) < 2]
    brackets = BRACKET_RE.findall(c.text)
    if len(parts) <= 1:
        r = _passage(c.text if not parts else parts[0], idx)
        r.claim = c
        subs = [r]
    else:
        subs = [_passage(p, idx) for p in parts]
        rank = {FOUND: 0, DIFFERS: 1, CONTEXT: 2, NOT_FOUND: 3}
        worst = max(subs, key=lambda x: rank[x.status])
        r = Result(c, worst.status, worst.method, min(s.score for s in subs), worst.source, worst.location,
                   worst.source_text, worst.snippet, worst.diff, list(worst.notes), worst.reason)
        r.extra_offset = getattr(worst, "extra_offset", None)  # type: ignore[attr-defined]
        r.notes.insert(0, f"quote has omissions (… or [ ]); checked {len(parts)} parts separately: "
                          + ", ".join(s.status for s in subs))
        offs = [getattr(s, "extra_offset", None) for s in subs]
        if r.status == FOUND and offs and all(offs):
            same_doc = len({o[0] for o in offs}) == 1
            ordered = all(offs[i][1] < offs[i + 1][1] for i in range(len(offs) - 1))
            gaps = [offs[i + 1][1] - offs[i][2] for i in range(len(offs) - 1)]
            skipped = " ".join(idx.docs[offs[i][0]].text[offs[i][2]:offs[i + 1][1]] for i in range(len(offs) - 1)) \
                if same_doc and ordered else ""
            negation = re.search(r"\b(?:not|never|no|nor|cannot)\b|n['’]t\b", skipped, re.I)
            if not same_doc or not ordered or max(gaps) > MAX_OMISSION_GAP:
                r.status, r.reason = DIFFERS, "quote_omission"
                r.notes.append("all parts exist, but far apart / out of order / in different sources: "
                               "check that the omission does not change the meaning")
            elif negation:
                r.status, r.reason = DIFFERS, "quote_omission"
                r.notes.append(f"the words left out at the ellipsis include {negation.group()!r}: "
                               "the omission may reverse the meaning")
            else:
                labels = {idx.docs[o[0]].speaker_at(o[1]) for o in offs}
                if len(labels) > 1:
                    r.status, r.reason = DIFFERS, "speaker_mismatch"
                    r.notes.append("the parts come from different speakers in the transcript: "
                                   + ", ".join(sorted(str(x) for x in labels)))
    # editorial changes the source cannot confirm: never let them pass as an exact match
    if too_short and r.status == FOUND:
        r.status, r.reason = DIFFERS, "quote_omission"
    if too_short:
        r.notes.append("part(s) too short to check on their own: " + ", ".join(repr(p) for p in too_short))
    if brackets:
        if r.status == FOUND:
            r.status, r.reason = DIFFERS, "bracket_insert"
        r.notes.append(f"words added in brackets {', '.join(brackets)} are not in the source: "
                       "check they do not change the meaning")
    first_off = next((getattr(s, "extra_offset", None) for s in subs if getattr(s, "extra_offset", None)), None)
    if first_off:
        r.source_speaker = idx.docs[first_off[0]].speaker_at(first_off[1])
    if r.source_speaker and (not c.speaker or c.speaker.lower() in ("he", "she", "they", "it")):
        r.notes.append("the draft does not name the speaker here, so who said it was not checked: "
                       f"the transcript gives {r.source_speaker!r}")
    # speaker check against transcript labels, for every part
    if c.speaker and c.speaker.lower() not in ("he", "she", "they", "it"):
        who = c.extra.get("speaker_full", c.speaker)
        for s in subs:
            off = getattr(s, "extra_offset", None)
            if not off:
                continue
            label = idx.docs[off[0]].speaker_at(off[1])
            if label and not _same_person(who, label):
                r.notes.append(f"draft attributes this to {c.speaker!r}, but in the transcript the speaker label is {label!r}")
                if r.status in (FOUND, DIFFERS):
                    r.status, r.reason = DIFFERS, "speaker_mismatch"
                break
    return r


def _person_tokens(s: str) -> list[str]:
    """Name words without leading honorifics or job titles: 'COUNCILWOMAN JANE DOE' -> ['jane', 'doe'].
    Apostrophes and hyphens stay inside a name ("O'Neil", "Smith-Jones")."""
    words = [w.strip("'-") for w in re.findall(r"\w[\w'-]*", fold(s).replace(".", " "))]
    words = [w for w in words if w]
    while words and (words[0] in _HONORIFICS or words[0] in TITLE_WORDS or words[0] in _TITLE_QUALIFIERS):
        words.pop(0)
    return words


def _same_person(a: str, b: str) -> bool:
    """Draft name vs transcript label. Full names must share the surname; a one-word name or label
    ('JANE:', 'Smith') must appear in the other side."""
    ta, tb = _person_tokens(a), _person_tokens(b)
    if not ta or not tb:
        return True  # nothing to compare (label was only a title like 'Mayor')
    if len(ta) == 1 or len(tb) == 1:
        return bool(set(ta) & set(tb))
    if ta[-1] != tb[-1]:
        return False
    fa, fb = ta[0], tb[0]  # same surname: the first names must agree too (an initial is enough)
    return fa == fb or (len(fa) == 1 and fb.startswith(fa)) or (len(fb) == 1 and fa.startswith(fb))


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


def _family(u: str) -> str:
    return "cur" if u.startswith("cur") else ("pct" if u in ("pct", "pp") else u)


def _plain(cl: Claim) -> float | None:
    """A unitless count, or a bare year: '2000 workers' (read as a year) vs '2,000 workers'."""
    if cl.kind == "number" and cl.value[1] == "":
        return cl.value[0]
    if cl.kind == "date" and cl.value[1] is None and cl.value[2] is None and cl.value[0] is not None:
        return float(cl.value[0])
    return None


# words that come with the figure itself and say nothing about which fact it is
_FIGURE_WORDS = content_words("thousand million billion trillion percent percentage point points dollars dollar "
                              "pounds pound euros euro".split())


# direction and comparison words change what a figure means ("up 5%" vs "down 5%"), so they count as anchors
_DIRECTION = {"up", "down", "more", "fewer", "less", "over", "under", "above", "below", "not", "no", "least", "most"}


def _anchor_words(tokens) -> list[str]:
    """Content and direction words, in order, without the words that belong to the figure itself."""
    out = []
    for t in tokens:
        w = t.norm if hasattr(t, "norm") else t
        if w in _DIRECTION:
            out.append(w)
        else:
            out.extend(content_words([w]) - _FIGURE_WORDS)
    return out


def _anchors(c: Claim) -> tuple[set[str], set[str]]:
    """The nearest anchor word before and after the figure in the draft ('killed' 12 'people'),
    looking at most three words away."""
    toks = tokenize(c.context)
    at = c.extra.get("at", c.context.find(c.text))
    if at < 0:
        return set(), set()
    before = _anchor_words(reversed([t for t in toks if t.end <= at][-3:]))
    after = _anchor_words([t for t in toks if t.start >= at + len(c.text)][:3])
    return set(before[:1]), set(after[:1])


def check_number(c: Claim, idx: Index) -> Result:
    dctx = content_words(tokenize(c.context))
    need = 1 if len(dctx) <= 3 else 2
    left, right = _anchors(c) if c.kind == "number" else (set(), set())
    eqs, best_diff, best_close, best_same = [], None, None, None
    for di, nums in enumerate(idx.numbers):
        for n in nums:
            sctx = content_words(idx.context_tokens(di, n.start))
            shared = len(dctx & sctx)
            cand = (shared, di, n)
            if (n.kind == "number") != (c.kind == "number"):
                pa, pb = _plain(c), _plain(n)
                if pa is None or pa != pb:
                    continue
                rel = "equal"
            elif c.kind == "number":
                (va, ua), (vb, ub) = c.value, n.value
                rel = "equal" if _num_equal(c.value, n.value) else ("close" if _num_close(c.value, n.value) else "diff")
                if rel == "diff" and abs(va) == abs(vb) and _family(ua) == _family(ub):
                    rel = "same"  # same amount, other currency / % vs points / opposite sign
                elif rel == "diff" and _family(ua) != _family(ub) and not _units_compatible(ua, ub):
                    continue  # a percentage is not evidence against a count, etc.
            else:
                rel = _date_cmp(c.value, n.value) or "diff"
                rel = {"related": "diff"}.get(rel, rel)
                if rel == "diff" and not _date_cmp(c.value, n.value):
                    continue  # unrelated dates are not evidence of anything
            if rel == "equal":
                eqs.append(cand)
                continue
            slot = {"close": "close", "diff": "diff", "same": "same"}[rel]
            cur = {"close": best_close, "diff": best_diff, "same": best_same}[slot]
            if cur is None or shared > cur[0]:
                if slot == "close":
                    best_close = cand
                elif slot == "same":
                    best_same = cand
                else:
                    best_diff = cand

    def anchored(cand) -> bool:
        """The same figure counts only if the words right next to it in the draft are also next to it in
        the source: 'killed 12 people' is not confirmed by 'injured 12 people; nobody was killed'."""
        _, di, n = cand
        before, after = idx.beside(di, n.start, n.end)
        # the two nearest anchor words on each side of the source figure, so word order may change
        # ("a $4.5 million budget" ~ "a budget of $4.5 million") but a word further away does not count
        near = set(_anchor_words(before)[:2]) | set(_anchor_words(after)[:2])
        # a direction word right before the source figure must be matched by the draft ("down 5%" vs "up 5%")
        src_dir = {w for w in _anchor_words(before[:3]) if w in _DIRECTION}
        if src_dir and not (src_dir & left):
            return False
        return (not left or bool(left & near)) and (not right or bool(right & near))

    def res(status, cand, method, note=None, reason=""):
        shared, di, n = cand
        r = Result(c, status, method, float(shared), reason=reason)
        idx.evidence(r, di, n.start, n.end)
        if status != FOUND:
            r.diff = [{"op": "replace", "draft": c.text, "source": n.text}] if n.text != c.text else None
        if note:
            r.notes.append(note)
        return r

    best_eq = max(eqs, key=lambda x: x[0]) if eqs else None
    ok = [x for x in eqs if anchored(x)]
    best_ok = max(ok, key=lambda x: x[0]) if ok else None
    # a different figure is a rival to an exact one only if it, too, sits next to the draft's words: another
    # number in the same passage ("30,000 samples from six racetracks") is not evidence against the first
    rivals = [x for x in (best_diff, best_close) if x is not None and (not best_ok or anchored(x))]
    rival = max((x[0] for x in rivals), default=-1)
    if best_ok and best_ok[0] >= need and best_ok[0] >= rival - 1:
        return res(FOUND, best_ok, "value", reason="exact")
    if best_eq and best_eq[0] >= need and best_eq[0] >= rival - 1:
        return res(CONTEXT, best_eq, "value",
                   "the same figure is in the source in a similar passage, but the words right next to it differ: "
                   "check it is the same fact", "figure_context")
    if best_close and best_close[0] >= need:
        return res(DIFFERS, best_close, "value", "source has a close but not identical figure (rounding?)",
                   "figure_rounded")
    if best_same and best_same[0] >= 1:  # same amount in another currency is a strong signal on its own
        sign = c.value[0] == -best_same[2].value[0] and c.value[0] != 0
        return res(DIFFERS, best_same, "value",
                   "same amount, opposite sign" if sign else "same amount, different currency or unit", "figure_unit")
    if best_diff and best_diff[0] >= max(need, 2):
        return res(DIFFERS, best_diff, "value", "a different figure appears in the source in a similar context",
                   "figure_different")
    if best_eq:
        return res(CONTEXT, best_eq, "value",
                   "the same figure appears in the source, but not next to the same words: check it is the same fact",
                   "figure_context")
    return Result(c, NOT_FOUND, notes=["figure not in the sources"], reason="not_in_sources")


# ---------------------------------------------------------------- names and titles
def check_name(c: Claim, idx: Index) -> Result:
    nt = tokenize(c.text)
    qn = " ".join(t.norm for t in nt)
    poss = qn + "'s"  # "Marcia Alvar's interview" names Marcia Alvar
    for di, j in enumerate(idx.joined):
        for h in j.find_exact(qn) + (j.find_exact(poss) if poss != qn else []):
            s, e = idx.span(di, h, h + len(nt))
            if not _no_break(idx.docs[di].text, s, e):
                continue  # "We spoke to Jane. Smith was absent." is not "Jane Smith"
            r = Result(c, FOUND, "exact", 1.0, reason="exact")
            idx.evidence(r, di, s, e)
            return r
    surname = nt[-1].norm if nt else ""
    first = nt[0].norm if len(nt) > 1 else None
    surname_only = None
    for di, j in enumerate(idx.joined):  # look at every mention before deciding
        text = idx.docs[di].text
        for h in j.find_exact(surname):
            prev = idx.toks[di][h - 1] if h > 0 else None
            prev_raw = text[prev.start : prev.end] if prev else ""
            sentence_start = prev is not None and re.search(r"(^|[.!?:;\"“”]\s*|\n\s*)$", text[: prev.start]) is not None
            adjacent = prev is not None and not text[prev.end : idx.toks[di][h].start].strip()  # "York: Scribner" is not a name
            if (first and prev and adjacent and prev_raw[:1].isupper() and prev.norm != first
                    and prev.norm not in _HONORIFICS and not sentence_start):
                r = Result(c, DIFFERS, "exact", 0.5, reason="name_first")
                idx.evidence(r, di, prev.start, idx.toks[di][h].end)
                r.diff = [{"op": "replace", "draft": c.text, "source": text[prev.start:idx.toks[di][h].end]}]
                r.notes.append("same surname, different first name in the source")
                return r
            if surname_only is None:
                surname_only = (di, h)
    if surname_only:
        di, h = surname_only
        # a full name is confirmed only by the full name; a lone surname is a lead, not a match
        r = Result(c, DIFFERS, "surname", 0.8, reason="name_surname_only")
        idx.evidence(r, di, *idx.span(di, h, h + 1))
        r.notes.append("only the surname appears in the source: the first name is not confirmed")
        return r
    # spelling variants
    for t in nt:
        if len(t.norm) < 4 or any(j.find_exact(t.norm) for j in idx.joined):
            continue
        m = process.extractOne(t.norm, list(idx.caps), scorer=fuzz.ratio, score_cutoff=80)
        if m:
            di, off, raw = idx.caps[m[0]]
            r = Result(c, DIFFERS, "fuzzy", m[1] / 100, reason="name_spelling")
            idx.evidence(r, di, off, off + len(raw))
            r.diff = [{"op": "replace", "draft": c.text[t.start:t.end], "source": raw}]
            r.notes.append("similar spelling in the source: possible misspelling")
            return r
    return Result(c, NOT_FOUND, notes=["name not in the sources"], reason="not_in_sources")


_HONORIFICS = {"mr", "mrs", "ms", "dr", "prof", "professor", "sen", "senator", "rep", "gov", "mayor", "judge",
               "president", "minister", "chief", "director", "officer", "detective", "sgt", "lt", "capt"}


# words that may sit between a name and its title: "Smith, the director", "Smith, who is now director"
_TITLE_GLUE = {"the", "a", "an", "is", "who", "as", "now", "currently"}
# a title right after one of these words is not the title the draft gives ("former director", "acting director")
_TITLE_QUALIFIERS = {"former", "ex", "acting", "deputy", "then", "late", "interim", "outgoing", "retired", "assistant",
                     "associate", "vice", "previous", "past", "onetime", "future", "incoming"}
_BREAK_RE = re.compile(r"[.;!?\n]")


def _no_break(text: str, a: int, b: int) -> bool:
    """No sentence break between offsets a and b (initials such as 'J.' do not count)."""
    return not _BREAK_RE.search(re.sub(r"\b\w\.", "", text[a:b]))


def check_title(c: Claim, idx: Index) -> Result:
    tt = tokenize(c.text)
    tw = content_words(tt)
    if not tw:
        return Result(c, NOT_FOUND, reason="not_in_sources")
    ptoks = tokenize(c.person) if c.person else []
    surname = ptoks[-1].norm if ptoks else ""
    first = ptoks[0].norm if len(ptoks) > 1 else None
    tn = " ".join(t.norm for t in tt)
    # 1. FOUND only for the exact title phrase directly attached to the name
    for di, j in enumerate(idx.joined):
        sur = set(j.find_exact(surname))
        if not sur:
            continue
        toks = idx.toks[di]
        text = idx.docs[di].text
        for h in j.find_exact(tn):
            e = h + len(tt)
            if h > 0 and toks[h - 1].norm in _TITLE_QUALIFIERS:
                continue  # "former museum director"
            span = None
            for k in range(1, 6):  # "Smith, the director of the museum"
                if (h - k in sur and all(toks[x].norm in _TITLE_GLUE for x in range(h - k + 1, h))
                        and _no_break(text, toks[h - k].end, toks[h].start)):
                    span = (h - k, e)
                    break
            if span is None:  # "museum director Jane Smith"
                ns = e + 1 if first and e < len(toks) and toks[e].norm == first else e
                if ns in sur and _no_break(text, toks[e - 1].end, toks[ns].start):
                    span = (h, ns + 1)
            if span:
                r = Result(c, FOUND, "exact", 1.0, reason="exact")
                idx.evidence(r, di, *idx.span(di, *span))
                return r
    # 2. otherwise compare the words used near the name: never better than DIFFERS
    best = None
    for di, j in enumerate(idx.joined):
        for h in j.find_exact(surname):
            near = content_words(idx.toks[di][max(0, h - 40) : h + 40])
            frac = len(tw & near) / len(tw)
            if best is None or frac > best[0]:
                best = (frac, di, h)
    if best and best[0] > 0:
        frac, di, h = best
        r = Result(c, DIFFERS, "near-name", round(frac, 2), reason="title_not_attached" if frac >= 0.6 else "title_other")
        idx.evidence(r, di, *idx.span(di, max(0, h - 15), min(len(idx.toks[di]), h + 15)))
        r.notes.append(f"the title's words appear near {c.person}, but not as this title attached to the name: compare"
                       if frac >= 0.6 else f"the source describes {c.person} differently: compare")
        return r
    note = f"{c.person} is not in the sources" if not best else "title not found near the name"
    return Result(c, NOT_FOUND, notes=[note], reason="title_person_missing" if not best else "not_in_sources")


# ---------------------------------------------------------------- top level
CHECKERS = {"quote": check_quote, "number": check_number, "date": check_number, "name": check_name, "title": check_title}


def check(draft: str, docs: list[SourceDoc], semantic: bool = True, model: str | None = None,
          kinds: set[str] | None = None, min_quote_words: int = 3) -> dict:
    if not docs:
        raise ValueError("no sources given")
    idx = Index(docs, semantic=semantic, model=model)
    claims = [c for c in extract_all(draft, min_quote_words) if not kinds or c.kind in kinds]
    results = [CHECKERS[c.kind](c, idx) for c in claims]
    summary = {s: sum(r.status == s for r in results) for s in STATUSES}
    summary["total"] = len(results)
    return {
        "summary": summary,
        "semantic": bool(idx.semantic),
        "sources": [{"name": d.name, "kind": d.kind, "chars": len(d.text)} for d in docs],
        "results": [r.to_dict() for r in results],
    }

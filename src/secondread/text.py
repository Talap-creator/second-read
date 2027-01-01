"""Tokenization and normalization shared by extraction and matching.

Everything works on word tokens that remember their character span in the
original text, so any match can be shown back to the user verbatim.
"""
from __future__ import annotations

import bisect
import re
import unicodedata
from dataclasses import dataclass

# Currency and percent signs are tokens too, so "£94 million" never matches "$94 million" exactly.
CURRENCY_SIGNS = "$£€¥₸₹₽₩₺₴₦₱¢"
# A number keeps its sign and decimal point ("-5", "3.5"), so "3.5" is not "3-5" and "-5%" is not "5%".
NUMBER_TOKEN = r"(?:(?<!\w)[-−+])?\d+(?:[.,]\d+)*(?!\w)"
WORD_RE = re.compile(rf"{NUMBER_TOKEN}|[\w]+(?:['’][\w]+)*|[{re.escape(CURRENCY_SIGNS)}%]", re.UNICODE)
NUMERIC_RE = re.compile(r"[-−+]?\d")
SYMBOL_NORM = {"%": "percent"}

# Spoken fillers that reporters routinely (and legitimately) drop from quotes.
FILLERS = frozenset({"um", "uh", "uhm", "umm", "er", "erm", "ah", "hmm", "mm", "mhm"})

STOPWORDS = frozenset(
    """a an the and or but if then than so of to in on at by for with from as is are was were be been
    being it its this that these those there here he she they we you i me my our your his her their them
    us him not no do does did done have has had having will would can could should may might must shall
    about into over after before up down out off again further once all any both each few more most other
    some such only own same too very just also said says say told tell according which who whom whose what
    when where why how one per cent percent""".split()
)


def fold(s: str) -> str:
    """Lowercase, strip accents, unify apostrophes."""
    s = s.replace("’", "'").replace("‘", "'")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s.lower()


@dataclass(frozen=True)
class Token:
    norm: str
    start: int
    end: int


def tokenize(text: str, drop_fillers: bool = False) -> list[Token]:
    out = []
    for m in WORD_RE.finditer(text):
        n = fold(m.group()).replace("−", "-")
        n = SYMBOL_NORM.get(n, n)
        if drop_fillers and n in FILLERS:
            continue
        if n == "cent" and out and out[-1].norm == "per":  # "per cent" == "percent" == "%"
            out[-1] = Token("percent", out[-1].start, m.end())
            continue
        out.append(Token(n, m.start(), m.end()))
    return out


class Joined:
    """Tokens joined by single spaces, with a map back to token indices.

    Lets us use fast string search / rapidfuzz on normalized text and still
    recover the original character span.
    """

    def __init__(self, tokens: list[Token]):
        self.tokens = tokens
        parts, starts, pos = [], [], 0
        for t in tokens:
            starts.append(pos)
            parts.append(t.norm)
            pos += len(t.norm) + 1
        self.text = " ".join(parts)
        self.starts = starts

    def token_at(self, char_pos: int) -> int:
        """Index of the token containing (or just before) char_pos."""
        i = bisect.bisect_right(self.starts, char_pos) - 1
        return max(0, min(i, len(self.tokens) - 1))

    def find_exact(self, needle: str) -> list[int]:
        """Token indices where the normalized needle starts (whole words only)."""
        hay = " " + self.text + " "
        pat = " " + needle + " "
        hits, i = [], hay.find(pat)
        while i != -1:
            hits.append(self.token_at(i))  # i is the char before the token in `hay`
            i = hay.find(pat, i + 1)
        return hits


def content_words(tokens: list[Token] | list[str]) -> set[str]:
    words = [t.norm if isinstance(t, Token) else t for t in tokens]
    return {stem(w) for w in words if w not in STOPWORDS and not NUMERIC_RE.match(w) and len(w) > 2}


def stem(w: str) -> str:
    """Very small English suffix stripper: enough to match 'cuts'~'cut', 'rising'~'rise', 'approved'~'approve'."""
    for suf in ("ing", "ed", "es", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            w = w[: -len(suf)]
            break
    if len(w) > 4 and w.endswith("e"):
        w = w[:-1]
    return w


def snippet(text: str, start: int, end: int, pad: int = 120) -> str:
    a = max(0, start - pad)
    b = min(len(text), end + pad)
    # extend to word boundaries
    while a > 0 and not text[a - 1].isspace():
        a -= 1
    while b < len(text) and not text[b].isspace():
        b += 1
    s = text[a:b].strip()
    return ("… " if a > 0 else "") + re.sub(r"\s+", " ", s) + (" …" if b < len(text) else "")

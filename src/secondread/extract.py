"""Find checkable claims in a draft: quotes, people's names, titles, numbers, dates.

Extraction is deliberately simple and transparent (regular expressions plus a
small spaCy model for person names). It never edits the draft.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from .text import fold

MONTHS = {m: i for i, m in enumerate(
    "january february march april may june july august september october november december".split(), 1)}
MONTHS.update({m[:3]: i for m, i in list(MONTHS.items())})
MONTHS["sept"] = 9
MONTH_RE = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?"
DATE_RE = re.compile(
    rf"\b(?P<month>{MONTH_RE})\s+(?P<day>\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(?P<year>(?:19|20)\d\d))?\b"
    rf"|\b(?P<day2>\d{{1,2}})\s+(?P<month2>{MONTH_RE})(?:,?\s+(?P<year2>(?:19|20)\d\d))?\b"
)
SCALE = {"thousand": 1e3, "k": 1e3, "million": 1e6, "m": 1e6, "mn": 1e6, "billion": 1e9, "bn": 1e9, "b": 1e9,
         "trillion": 1e12, "tn": 1e12}
CUR_SYMBOLS = "$£€¥₸₹₽₩₺₴₦₱"
# currency words after a figure; "pounds of" is weight ("4.6 million pounds of uranium"), not money
CUR_WORDS = {"dollar": "$", "dollars": "$", "pound": "£", "pounds": "£", "sterling": "£", "euro": "€", "euros": "€",
             "yen": "¥", "tenge": "₸", "rupee": "₹", "rupees": "₹", "roubles": "₽", "rubles": "₽"}
NUM_RE = re.compile(
    rf"(?<![\w.,:])(?P<sign>[-−](?=(?:[A-Z]{{1,2}})?[{CUR_SYMBOLS}]?\d))?"
    rf"(?:(?P<cur>(?:US|AU|NZ|HK|CA|[ACSR])?[{CUR_SYMBOLS}])\s?)?"
    r"(?P<int>\d{1,3}(?:,\d{3})+|\d+)(?:\.(?P<dec>\d+))?(?![:\d])"
    r"(?:\s?(?P<pp>percentage points?\b|pp\b)|\s?(?P<pct>%|percent\b|per\s?cent\b))?"
    # a bare one-letter scale must touch the digits ("£94m", "5k"); "100 m race" is metres, not millions
    r"(?:\s?(?P<scale>thousand|million|billion|trillion|mn|bn|tn)\b|(?P<scale1>[kmbKMB])\b)?"
    r"(?:\s?(?P<pct2>%|percent\b|per\s?cent\b))?"
    rf"(?:\s(?P<curw>{'|'.join(CUR_WORDS)})\b(?!\s+of\b))?",
    re.IGNORECASE,
)
WORD_NUMS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
             "ten": 10, "eleven": 11, "twelve": 12, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
             "dozen": 12}
NUMBER_WORDS = set(WORD_NUMS) | {"thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen",
                                 "sixty", "seventy", "eighty", "ninety", "hundred", "thousand", "million", "billion",
                                 "trillion", "and"}
# a number word counts only when it stands alone: not "twenty-five", "two million", "three thousand"
WORD_NUM_RE = re.compile(
    rf"(?<![-‐–\w])(?P<w>{'|'.join(WORD_NUMS)})\b"
    r"(?![-‐–]\w)(?!\s+(?:hundred|thousand|million|billion|trillion|dozen)\b)(?=\s+[a-z]{3,})",
    re.IGNORECASE,
)
COUNTED_RE = re.compile(r"\s+[a-z]{3,}")  # "7 people": a small number followed by a word is a count, not noise
QUOTE_RES = [re.compile(r"“([^”]{2,2000})”"), re.compile(r'"([^"\n]{2,2000})"')]
NAME_TOKEN = r"[A-Z][\w'’.-]+"
WHO = rf"(?P<who>{NAME_TOKEN}(?:\s+{NAME_TOKEN}){{0,3}}|he|she|they|it)"
VERBS = r"(?:said|says|told|tells|added|adds|wrote|writes|explained|noted|argued|recalled|stated|posted|claimed)"
ATTR_AFTER = [re.compile(rf"^\s*[,.]?\s*{VERBS}\s+{WHO}"), re.compile(rf"^\s*[,.]?\s*{WHO}\s+{VERBS}")]
ATTR_BEFORE = re.compile(rf"{WHO}\s+{VERBS}(?:\s+\w+){{0,3}}\s*[:,]?\s*$")
TITLE_WORDS = set("""president vice director executive chief officer ceo cfo cto founder co-founder chair chairman
chairwoman chairperson professor lecturer researcher scientist fellow analyst economist editor reporter journalist
spokesperson spokesman spokeswoman minister secretary senator representative governor mayor commissioner
manager head lead partner attorney lawyer judge doctor physician nurse superintendent principal teacher dean
maintainer developer engineer author historian consultant adviser advisor councilmember councilwoman councilman
sheriff chief deputy officer coordinator administrator treasurer clerk spokesperson""".split())


@dataclass
class Claim:
    kind: str                 # quote | name | title | number | date
    text: str                 # as written in the draft
    start: int
    end: int
    context: str = ""         # surrounding sentence
    speaker: str | None = None  # for quotes: who the draft says said it
    person: str | None = None   # for titles: whom the title belongs to
    value: tuple | None = None  # for numbers/dates: normalized value
    extra: dict = field(default_factory=dict)


@lru_cache(maxsize=1)
def _nlp():
    try:
        import spacy

        return spacy.load("en_core_web_sm", disable=["lemmatizer"])
    except Exception:  # spaCy or model missing: fall back to regex names
        return None


def sentence_around(text: str, start: int, end: int) -> str:
    a = max(text.rfind(". ", 0, start), text.rfind("\n", 0, start))
    b_candidates = [i for i in (text.find(". ", end), text.find("\n", end)) if i != -1]
    b = min(b_candidates) if b_candidates else len(text)
    return text[a + 1 : b + 1].strip()


def offset_in_sentence(text: str, start: int) -> int:
    """Where `start` falls inside sentence_around(text, start, ...)."""
    a = max(text.rfind(". ", 0, start), text.rfind("\n", 0, start)) + 1
    raw = text[a:start]
    return len(raw) - (len(raw) - len(raw.lstrip()))


def extract_quotes(text: str, min_words: int = 3) -> list[Claim]:
    seen, out = set(), []
    for rx in QUOTE_RES:
        for m in rx.finditer(text):
            if any(m.start() >= s and m.end() <= e for s, e in seen):
                continue
            q = m.group(1).strip().rstrip(",")
            if len(re.findall(r"\w+", q)) < min_words:
                continue
            seen.add((m.start(), m.end()))
            out.append(Claim("quote", q, m.start(1), m.end(1),
                             context=sentence_around(text, m.start(), m.end()),
                             speaker=_attribution(text, m.start(), m.end())))
    return sorted(out, key=lambda c: c.start)


def _attribution(text: str, qs: int, qe: int) -> str | None:
    who = None
    after = text[qe : qe + 80]
    for rx in ATTR_AFTER:
        m = rx.match(after)
        if m:
            who = m.group("who")
            break
    if who is None:
        m = ATTR_BEFORE.search(text[max(0, qs - 100) : qs])
        who = m.group("who") if m else None
    who = who.rstrip(".,") if who else None
    if who and who.lower() in ("he", "she", "they", "it", "i", "we"):
        return None  # pronoun: we do not guess who it refers to
    return who


def extract_people(text: str) -> list[Claim]:
    nlp = _nlp()
    spans: list[tuple[int, int, str]] = []
    if nlp is not None:
        doc = nlp(text)
        spans = [(e.start_char, e.end_char, e.text) for e in doc.ents if e.label_ == "PERSON"]
    else:
        for m in re.finditer(rf"(?<![.!?]\s)\b({NAME_TOKEN}\s+{NAME_TOKEN}(?:\s+{NAME_TOKEN})?)", text):
            spans.append((m.start(1), m.end(1), m.group(1)))
    out, full_names = [], []
    for s, e, name in spans:
        name = re.sub(r"['’]s$", "", name.strip())
        e = s + len(name)
        parts = name.split()
        if not parts or not parts[0][:1].isupper():
            continue
        # a lone surname after the full name was already seen is not a new claim
        if len(parts) == 1 and any(fn.split()[-1] == parts[0] for fn in full_names):
            continue
        if name in full_names:
            continue
        full_names.append(name)
        out.append(Claim("name", name, s, e, context=sentence_around(text, s, e)))
    return out


def extract_titles(text: str, people: list[Claim]) -> list[Claim]:
    out = []
    for p in people:
        for m in re.finditer(re.escape(p.text), text):
            tail = text[m.end() : m.end() + 160]
            t = re.match(r",\s+(?:who is\s+)?(?:the\s+|a\s+|an\s+)?(?P<title>[^,.;:“\"()]{3,100}?)(?=,|\.|;|\s+said|\s+says|\s+told|\n)", tail)
            if t:
                title = t.group("title").strip()
                words = re.findall(r"[\w-]+", title.lower())
                if 1 <= len(words) <= 14 and (TITLE_WORDS & set(words)):
                    s = m.end() + t.start("title")
                    out.append(Claim("title", title, s, s + len(title), person=p.text,
                                     context=sentence_around(text, m.start(), s + len(title))))
                    break
    return out


def parse_number(m: re.Match) -> tuple:
    raw = m.group("int").replace(",", "")
    val = float(raw + ("." + m.group("dec") if m.group("dec") else ""))
    scale = (m.group("scale") or "").lower()
    s1 = m.group("scale1")
    # "£94m", "5k", "1.2m viewers" are scales; "100m race" is metres
    if s1 and (m.group("cur") or m.group("curw") or s1.lower() == "k" or m.group("dec")):
        scale = s1.lower()
    if scale:
        val *= SCALE[scale]
    if m.group("sign"):
        val = -val
    cur = m.group("cur")
    if cur:
        cur = cur.upper()
        cur = cur[2:] if cur.startswith("US") else cur  # US$ is the plain dollar sign in US copy
    elif m.group("curw"):
        cur = CUR_WORDS[m.group("curw").lower()]
    if m.group("pp"):
        unit = "pp"
    elif m.group("pct") or m.group("pct2"):
        unit = "pct"
    else:
        unit = ("cur" + cur) if cur else ""
    return (val, unit)


def extract_numbers(text: str, skip: list[tuple[int, int]] = (), words: bool = False) -> list[Claim]:
    """Numbers and dates. `words=True` (used for sources) also reads small number words ('seven people')."""
    out, taken = [], list(skip)

    def free(s, e):
        return not any(s < te and e > ts for ts, te in taken)

    for m in DATE_RE.finditer(text):
        month = (m.group("month") or m.group("month2")).lower().rstrip(".")
        day = int(m.group("day") or m.group("day2"))
        year = m.group("year") or m.group("year2")
        if not (1 <= day <= 31) or not free(m.start(), m.end()):
            continue
        val = (int(year) if year else None, MONTHS.get(month, MONTHS.get(month[:3])), day)
        out.append(Claim("date", m.group().strip(), m.start(), m.end(), context=sentence_around(text, m.start(), m.end()), value=val))
        taken.append((m.start(), m.end()))
    for m in NUM_RE.finditer(text):
        s, e = m.start(), m.end()
        token = m.group().strip()
        if not free(s, e) or not token:
            continue
        val, unit = parse_number(m)
        is_year = (unit == "" and m.group("dec") is None and "," not in m.group("int") and 1900 <= val <= 2099
                   and not m.group("scale") and not m.group("sign"))
        if unit == "" and abs(val) < 10 and not m.group("dec") and not m.group("scale") \
                and not COUNTED_RE.match(text, m.end()):
            continue  # a lone single digit is mostly noise (list numbers, page refs); "7 people" is kept
        kind = "date" if is_year else "number"
        value = (int(val), None, None) if is_year else (val, unit)
        out.append(Claim(kind, token, s, s + len(m.group().rstrip()), context=sentence_around(text, s, e), value=value,
                         extra={"at": offset_in_sentence(text, s)}))
        taken.append((s, e))
    if words:
        for m in WORD_NUM_RE.finditer(text):
            before = re.findall(r"\w+", text[max(0, m.start() - 40) : m.start()].lower())[-2:]
            if before and (before[-1] in NUMBER_WORDS - {"and"}
                           or before[-1] == "and" and len(before) == 2 and before[0] in ("hundred", "thousand")):
                continue  # "thirty two", "two hundred and five": part of a bigger number
            if free(m.start(), m.end()):
                out.append(Claim("number", m.group(), m.start(), m.end(), context=sentence_around(text, m.start(), m.end()),
                                 value=(float(WORD_NUMS[m.group("w").lower()]), "")))
    return sorted(out, key=lambda c: c.start)


def extract_all(text: str, min_quote_words: int = 3) -> list[Claim]:
    quotes = extract_quotes(text, min_quote_words)
    people = extract_people(text)
    titles = extract_titles(text, people)
    numbers = extract_numbers(text, skip=[(q.start, q.end) for q in quotes])
    # attach full names to quote speakers given only by surname
    for q in quotes:
        if q.speaker:
            for p in people:
                if q.speaker != p.text and fold(p.text.split()[-1]) == fold(q.speaker.split()[-1]):
                    q.extra["speaker_full"] = p.text
    return sorted(quotes + people + titles + numbers, key=lambda c: (c.start, c.kind))

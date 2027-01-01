"""Seeded-error test: SYNTHETIC drafts made from the English eval sources, with errors put in on purpose.

This is not a test on real published errors (run_eval.py is). It answers a narrower question with a bigger
sample: when a draft copies a passage correctly, does Second Read confirm it, and when one word, a figure or
a first name is changed, does it ask for a look?

For each English source (already downloaded by run_eval.py into eval/.cache) it picks, with a fixed seed:
  quotes  - a sentence from the source put in quote marks (control), and three edits of it:
            one word swapped for another word of the source, "not" inserted, one word dropped
  numbers - a sentence with a figure, copied as is (control), and the same sentence with the figure changed
  names   - a two-word person name as in the source (control), the first name swapped for another first
            name from the same source, and two letters of the surname swapped
Every edit is checked to be absent from the source. No source text is saved in the results, only counts.

  python eval/seeded.py              # seed 2027: the sample the fixes were tuned on
  python eval/seeded.py --seed 1     # a fresh sample, looked at only after the fixes (held out)
The meaning step is off: it can never turn a result into "found", so the found / not-found split is the
same with it on.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "src"))
sys.path.insert(0, str(ROOT))

from run_eval import SOURCE_HASHES, fetch, run_info  # noqa: E402
from secondread.extract import extract_numbers, extract_people  # noqa: E402
from secondread.match import check  # noqa: E402
from secondread.text import content_words, tokenize  # noqa: E402

SEED = 2027
PER_DOC = {"quote": 5, "number": 5, "name": 3}
SENT_RE = re.compile(r"[A-Z](?:[^.!?\n]|[.](?=\S)){40,240}[.!?](?=\s|$)")  # "4.6" does not end a sentence
AUX_RE = re.compile(r"\b(is|was|are|were|will|can|could|would|has|have|had|does|did|should|must)\b")
WORD_RE = re.compile(r"\b[a-z]{5,}\b")


def english(text: str) -> bool:
    words = re.findall(r"[a-z]+", text[:20000].lower())
    return bool(words) and sum(w in ("the", "and", "of", "to") for w in words) / len(words) > 0.06


def sentences(text: str) -> list[str]:
    out = []
    for m in SENT_RE.finditer(text):
        s = " ".join(m.group().split())
        if any(ch in s for ch in '"“”[]…|') or "..." in s or len(s.split()) < 8:
            continue
        out.append(s)
    return out


def absent(s: str, text: str) -> bool:
    return " ".join(s.split()).lower() not in text.lower()


def quote_items(sents: list[str], text: str, rng: random.Random) -> list[dict]:
    items = []
    pool = [w for s in sents for w in WORD_RE.findall(s)]
    for s in rng.sample(sents, min(len(sents), PER_DOC["quote"] * 3)):
        if sum(i["expected"] == "correct" for i in items) >= PER_DOC["quote"]:
            break
        words = WORD_RE.findall(s)
        if len(words) < 3 or any(ch.isdigit() for ch in s):
            continue
        body = s.rstrip(".!?")
        items.append({"type": "quote", "edit": "none", "expected": "correct", "line": f'"{body}," the source said.'})
        w = rng.choice(words[1:])
        other = rng.choice([p for p in pool if p != w] or ["something"])
        swapped = re.sub(rf"\b{w}\b", other, body, count=1)
        if absent(swapped, text):
            items.append({"type": "quote", "edit": "word_swap", "expected": "error", "line": f'"{swapped}," the source said.'})
        m = AUX_RE.search(body)
        if m:
            neg = body[: m.end()] + " not" + body[m.end():]
            if absent(neg, text):
                items.append({"type": "quote", "edit": "negation", "expected": "error", "line": f'"{neg}," the source said.'})
        dropped = re.sub(rf"\s\b{rng.choice(words[1:])}\b", "", body, count=1)
        if dropped != body and absent(dropped, text):
            items.append({"type": "quote", "edit": "word_drop", "expected": "error", "line": f'"{dropped}," the source said.'})
    return items


def _bump(num: str) -> str:
    """'1,500' -> '1,950'; '4.6' -> '5.6'; keeps the way the number is written."""
    if "." in num:
        head, tail = num.split(".", 1)
        return f"{int(head.replace(',', '')) + 1:,}.{tail}" if "," in head else f"{int(head) + 1}.{tail}"
    n = int(num.replace(",", ""))
    m = n + max(1, round(n * 0.3))
    return f"{m:,}" if "," in num else str(m)


def number_items(sents: list[str], text: str, rng: random.Random) -> list[dict]:
    items = []
    for s in rng.sample(sents, len(sents)):
        if sum(i["expected"] == "correct" for i in items) >= PER_DOC["number"]:
            break
        nums = [c for c in extract_numbers(s) if c.kind == "number" and abs(c.value[0]) >= 10]
        if not nums:
            continue
        c = rng.choice(nums)
        digits = re.search(r"\d[\d,]*(?:\.\d+)?", c.text)
        if not digits:
            continue
        new_claim = c.text.replace(digits.group(), _bump(digits.group()), 1)
        changed = s[: c.start] + new_claim + s[c.end:]
        if not absent(new_claim, text):
            continue
        items.append({"type": "number", "edit": "none", "expected": "correct", "line": s, "match": c.text})
        items.append({"type": "number", "edit": "figure_change", "expected": "error", "line": changed, "match": new_claim})
    return items


def name_items(text: str, rng: random.Random) -> list[dict]:
    people = {p.text for p in extract_people(text[:60000]) if re.fullmatch(r"[A-Z][a-z]+ [A-Z][a-z]{3,}", p.text)}
    people = sorted(people)
    firsts = sorted({p.split()[0] for p in people})
    items = []
    for name in rng.sample(people, min(len(people), PER_DOC["name"])):
        first, last = name.split()
        items.append({"type": "name", "edit": "none", "expected": "correct", "line": f"{name} was mentioned.", "match": name})
        other = [f for f in firsts if f != first and absent(f"{f} {last}", text)]
        if other:
            n2 = f"{rng.choice(other)} {last}"
            items.append({"type": "name", "edit": "first_name_swap", "expected": "error", "line": f"{n2} was mentioned.", "match": n2})
        i = rng.randrange(1, len(last) - 2)
        typo = last[:i] + last[i + 1] + last[i] + last[i + 2:]
        if typo != last and absent(typo, text):
            n3 = f"{first} {typo}"
            items.append({"type": "name", "edit": "surname_letters", "expected": "error", "line": f"{n3} was mentioned.", "match": n3})
    return items


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=SEED)
    seed = ap.parse_args().seed
    rng = random.Random(seed)
    cases = [yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "cases").glob("*.yaml"))]
    rows = []
    for case in cases:
        for src in case["sources"]:
            try:
                doc = fetch(src["url"])
            except Exception as e:  # noqa: BLE001
                print(f"skip {src['url']}: {e}", file=sys.stderr)
                continue
            if not english(doc.text):
                continue
            sents = sentences(doc.text)
            items = quote_items(sents, doc.text, rng) + number_items(sents, doc.text, rng) + name_items(doc.text, rng)
            if not items:
                continue
            spans, pos, lines = [], 0, []
            for it in items:
                spans.append((pos, pos + len(it["line"])))
                lines.append(it["line"])
                pos += len(it["line"]) + 1
            rep = check("\n".join(lines), [doc], semantic=False)
            for it, (a, b) in zip(items, spans):
                cand = [r for r in rep["results"] if r["claim"]["kind"] == it["type"] and a <= r["claim"]["start"] < b]
                if it.get("match"):
                    cand = [r for r in cand if r["claim"]["text"] == it["match"]] or \
                           [r for r in cand if it["match"] in r["claim"]["text"] or r["claim"]["text"] in it["match"]]
                r = cand[0] if cand else None
                rows.append({"source": src["url"], "type": it["type"], "edit": it["edit"], "expected": it["expected"],
                             "status": r["status"] if r else "not_extracted", "reason": r["reason"] if r else None})
    summary = {}
    for (t, e) in sorted({(r["type"], r["edit"]) for r in rows}):
        g = [r for r in rows if r["type"] == t and r["edit"] == e]
        summary[f"{t}/{e}"] = {"items": len(g), **Counter(r["status"] for r in g)}
    err = [r for r in rows if r["expected"] == "error" and r["status"] != "not_extracted"]
    ok = [r for r in rows if r["expected"] == "correct" and r["status"] != "not_extracted"]
    totals = {"sources": len({r["source"] for r in rows}), "error_items_checked": len(err),
              "errors_marked_found": sum(r["status"] == "found" for r in err),
              "control_items_checked": len(ok), "controls_found": sum(r["status"] == "found" for r in ok),
              "not_extracted": sum(r["status"] == "not_extracted" for r in rows)}
    out = {"note": "SYNTHETIC: errors inserted by rule into sentences copied from the eval sources",
           "run": run_info() | {"seed": seed, "semantic": False, "source_sha256": dict(sorted(SOURCE_HASHES.items()))},
           "totals": totals, "by_edit": summary, "items": rows}
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / f"seeded-seed{seed}.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps({"totals": totals, "by_edit": summary}, indent=2))


if __name__ == "__main__":
    main()

"""Run Second Read on the public cases in eval/cases/*.yaml and report honest metrics.

Each case lists short published fragments (errors and correct controls) and the
public URL(s) of the original source. Sources are downloaded at run time into
eval/.cache (not committed), so the repository does not republish anyone's work.

  python eval/run_eval.py              # semantic step on (default product setting)
  python eval/run_eval.py --no-semantic

Metrics (own measurement, small sample):
  caught       = error items NOT marked "found"  (the tool asked a human to look)
  false OK     = error items marked "found"      (the dangerous failure)
  false alarm  = correct control items NOT marked "found"
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "src"))

from secondread.match import check  # noqa: E402
from secondread.sources import SourceDoc, from_html, from_pdf, from_text  # noqa: E402

CACHE = ROOT / ".cache"


def fetch(url: str) -> SourceDoc:
    import httpx

    CACHE.mkdir(exist_ok=True)
    key = hashlib.sha1(url.encode()).hexdigest()[:16]
    raw = CACHE / key
    if not raw.exists():
        r = httpx.get(url, headers={"User-Agent": "Mozilla/5.0 (compatible; second-read-eval/0.1; +https://github.com/Talap-creator/second-read)"},
                      timeout=30, follow_redirects=True)
        r.raise_for_status()
        raw.write_bytes(r.content)
        (CACHE / (key + ".type")).write_text(r.headers.get("content-type", ""), encoding="utf-8")
    ctype = (CACHE / (key + ".type")).read_text(encoding="utf-8") if (CACHE / (key + ".type")).exists() else ""
    data = raw.read_bytes()
    if "pdf" in ctype or url.lower().endswith(".pdf"):
        return from_pdf(data, url)
    if "text/plain" in ctype:
        return from_text(data.decode("utf-8", "replace"), url)
    return from_html(data.decode("utf-8", "replace"), url)


def draft_line(item: dict) -> str:
    t = item["published_text"].strip()
    if item["type"] == "quote":
        who = item.get("speaker") or "the source"
        return f'"{t}," {who} said.'
    if item["type"] == "work_title":
        return f'"{t}" by {item["speaker"]}.'
    return t if t.endswith(".") else t + "."


def run_case(case: dict, semantic: bool) -> dict:
    docs, errors = [], []
    for s in case["sources"]:
        try:
            docs.append(fetch(s["url"]))
        except Exception as e:
            errors.append(f"{s['url']}: {type(e).__name__}: {e}")
    if not docs:
        return {"id": case["id"], "skipped": "no source could be fetched", "errors": errors}
    items = case["items"]
    lines, spans, pos = [], [], 0
    for it in items:
        ln = draft_line(it)
        spans.append((pos, pos + len(ln)))
        lines.append(ln)
        pos += len(ln) + 1
    draft = "\n".join(lines)
    rep = check(draft, docs, semantic=semantic)
    out = []
    for it, (a, b) in zip(items, spans):
        kinds = {"quote": {"quote"}, "work_title": {"quote"}, "number": {"number", "date"}, "date": {"date", "number"},
                 "name": {"name"}, "place": {"name"}}[it["type"]]
        cand = [r for r in rep["results"] if r["claim"]["kind"] in kinds and a <= r["claim"]["start"] < b]
        if it.get("match_text"):
            cand = [r for r in cand if it["match_text"] in r["claim"]["text"]] or cand
        r = cand[0] if cand else None
        out.append({
            "type": it["type"], "expected": it["expected"], "published_text": it["published_text"],
            "status": r["status"] if r else "not_extracted", "method": r["method"] if r else None,
            "notes": r["notes"] if r else ["the extractor did not pick this item up"],
            "source_location": (r or {}).get("location"),  # snippets are not saved: sources are not republished
        })
    return {"id": case["id"], "outlet": case.get("outlet"), "firsthand": str(case.get("wording", "")).startswith("firsthand"),
            "items": out, "errors": errors}


IN_SCOPE = {"quote", "number", "date", "name"}  # what v0.1 claims to check; places and titles of works are not


def summarize(results: list[dict], firsthand_only: bool = False, scope: str = "in") -> dict:
    items = [i for r in results if "items" in r and (not firsthand_only or r.get("firsthand")) for i in r["items"]]
    items = [i for i in items if (i["type"] in IN_SCOPE) == (scope == "in")]
    err = [i for i in items if i["expected"] == "error"]
    ok = [i for i in items if i["expected"] == "correct"]
    return {
        "cases_run": sum("items" in r for r in results),
        "cases_skipped": sum("skipped" in r for r in results),
        "error_items": len(err),
        "caught": sum(i["status"] in ("differs", "not_found") for i in err),
        "false_ok": sum(i["status"] == "found" for i in err),
        "not_extracted_errors": sum(i["status"] == "not_extracted" for i in err),
        "control_items": len(ok),
        "control_found": sum(i["status"] == "found" for i in ok),
        "false_alarms": sum(i["status"] in ("differs", "not_found") for i in ok),
        "control_not_extracted": sum(i["status"] == "not_extracted" for i in ok),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-semantic", action="store_true")
    ap.add_argument("--out", default=str(ROOT / "results"))
    a = ap.parse_args()
    cases = [yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "cases").glob("*.yaml"))]
    results = [run_case(c, semantic=not a.no_semantic) for c in cases]
    summ = {"in_scope_all": summarize(results), "in_scope_firsthand_wording": summarize(results, firsthand_only=True),
            "out_of_scope_items": summarize(results, scope="out")}
    tag = "no-semantic" if a.no_semantic else "semantic"
    Path(a.out).mkdir(exist_ok=True)
    (Path(a.out) / f"results-{tag}.json").write_text(json.dumps({"summary": summ, "cases": results}, indent=2, ensure_ascii=False), encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(summ, indent=2))
    for r in results:
        if "skipped" in r:
            print(f"- {r['id']}: SKIPPED ({r['skipped']}) {r['errors']}")
            continue
        for i in r["items"]:
            print(f"- {r['id']:<28} {i['expected']:<8} {i['type']:<7} -> {i['status']:<13} {i['published_text'][:70]}")


if __name__ == "__main__":
    main()

"""Command line: second-read check DRAFT -s SOURCE [-s SOURCE ...]   |   second-read serve"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import report
from .match import check
from .sources import load


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="second-read", description="Check quotes, names and numbers in a draft against its sources. Never rewrites the draft.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="check a draft")
    c.add_argument("draft", help="draft file (.txt/.docx/.md) or - for stdin")
    c.add_argument("-s", "--source", action="append", required=True, help="source file, URL or audio; repeatable")
    c.add_argument("--format", choices=["text", "json", "html"], default="text")
    c.add_argument("-o", "--out", help="write report to this file")
    c.add_argument("--no-semantic", action="store_true", help="skip the embedding step (fully offline, faster)")
    c.add_argument("--model", help="fastembed model name for the semantic step")
    c.add_argument("--only", help="comma list of kinds: quote,name,title,number,date")
    c.add_argument("--hide-found", action="store_true", help="text format: list only items that need a look")
    c.add_argument("--min-quote-words", type=int, default=3)
    s = sub.add_parser("serve", help="start the local web page")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--no-browser", action="store_true")
    a = ap.parse_args(argv)

    if a.cmd == "serve":
        from .web import serve

        serve(a.port, open_browser=not a.no_browser)
        return 0

    if a.draft == "-":
        draft = sys.stdin.read()
    else:
        p = Path(a.draft)
        draft = load(str(p)).text if p.suffix.lower() in (".docx", ".pdf") else p.read_text(encoding="utf-8")
    docs = [load(src) for src in a.source]
    kinds = set(a.only.split(",")) if a.only else None
    rep = check(draft, docs, semantic=not a.no_semantic, model=a.model, kinds=kinds, min_quote_words=a.min_quote_words)
    rep["draft"] = draft
    out = {"text": lambda: report.to_text(rep, show_found=not a.hide_found), "json": lambda: report.to_json(rep),
           "html": lambda: report.to_html(rep)}[a.format]()
    if a.out:
        Path(a.out).write_text(out, encoding="utf-8")
        print(f"report written to {a.out}", file=sys.stderr)
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

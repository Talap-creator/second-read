"""source-check --name "Jane Doe" [--org ...] [--email ...] [--org-url ...]"""
from __future__ import annotations

import argparse
import json
import sys

from .checks import build_card, to_text


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="source-check", description="Evidence card about an expert or pitch author. Facts with links, never a verdict.")
    ap.add_argument("--name", required=True)
    ap.add_argument("--org", help="claimed organization")
    ap.add_argument("--email")
    ap.add_argument("--org-url", help="organization's website, e.g. https://example.edu")
    ap.add_argument("--staff-url", help="a specific staff/people page to check")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    a = ap.parse_args(argv)
    card = build_card(a.name, a.org, a.email, a.org_url, a.staff_url)
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(card.to_dict(), ensure_ascii=False, indent=2) if a.format == "json" else to_text(card))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

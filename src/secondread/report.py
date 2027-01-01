"""Render check results as terminal text, JSON or a self-contained HTML file."""
from __future__ import annotations

import html
import json
from importlib import resources

ICON = {"found": "OK  found    ", "differs": "!!  differs  ", "context": "~~  context  ", "not_found": "??  not found"}


def to_text(rep: dict, show_found: bool = True) -> str:
    s = rep["summary"]
    lines = [
        f"Second Read: {s['total']} items checked against {len(rep['sources'])} source(s)"
        + ("" if rep.get("semantic") else " (semantic step off)"),
        f"  found {s['found']}   differs {s['differs']}   check context {s.get('context', 0)}   not found {s['not_found']}",
        "  Only exact matches count as 'found'. Everything else needs a human look.",
        "",
    ]
    order = {"differs": 0, "context": 1, "not_found": 2, "found": 3}
    for r in sorted(rep["results"], key=lambda r: (order[r["status"]], r["claim"]["start"])):
        if r["status"] == "found" and not show_found:
            continue
        c = r["claim"]
        label = c["kind"] + (f" ({c['speaker']})" if c.get("speaker") else "") + (f" of {c['person']}" if c.get("person") else "")
        text = c["text"] if len(c["text"]) < 160 else c["text"][:157] + "..."
        lines.append(f"[{ICON[r['status']]}] {label}: {text}")
        if r.get("source"):
            lines.append(f"      source: {r['source']} ({r['location']}) via {r['method']}")
        if r.get("diff"):
            parts = []
            for d in r["diff"]:
                if d["op"] == "equal":
                    parts.append(d["draft"] if len(d["draft"].split()) < 6 else "…")
                else:
                    parts.append(f"[draft: {d['draft'] or '—'} | source: {d['source'] or '—'}]")
            lines.append("      diff:   " + " ".join(parts))
        elif r.get("snippet") and r["status"] != "found":
            lines.append(f"      nearby: {r['snippet'][:240]}")
        for n in r.get("notes", []):
            lines.append(f"      note:   {n}")
        if r.get("next") and r["status"] != "found":
            lines.append(f"      next:   {r['next']}")
    return "\n".join(lines)


def to_json(rep: dict) -> str:
    return json.dumps(rep, ensure_ascii=False, indent=2)


def to_html(rep: dict) -> str:
    static = resources.files("secondread") / "static"
    css = (static / "style.css").read_text(encoding="utf-8")
    js = (static / "render.js").read_text(encoding="utf-8")
    # inside <script> no "<" may survive: "</script>" or "<!--" in a draft would break the saved report
    data = json.dumps(rep, ensure_ascii=False).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Second Read report</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>{css}</style></head>
<body><main class="wrap"><header><h1>Second Read <span>report</span></h1>
<p class="lede">Generated locally. Only exact matches count as <b>found</b>; everything else needs a human look.
Sources: {html.escape(', '.join(s['name'] for s in rep['sources']))}</p></header>
<section id="out"></section></main>
<script>{js}</script>
<script>renderReport(document.getElementById('out'), {data});</script>
</body></html>"""

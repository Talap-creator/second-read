import io

import pytest

from secondread import DIFFERS, FOUND, NOT_FOUND, check, from_text
from secondread.extract import extract_numbers, extract_quotes

TRANSCRIPT = """[00:00:09] JANE DOE: I'm Jane Doe, director of research at the Springfield Water Authority.
[00:00:20] JANE DOE: We are going to fix, um, every pipe by next summer. The plan should cut costs by about 10 percent.
[00:01:02] JANE DOE: The board approved the budget last week, by a 5-2 vote.
[00:01:30] JANE DOE: We serve about 1.2 million residents. The authority was founded in 1987.
[00:02:10] JOHN SMITH: I think, frankly, we have waited far too long for this.
[00:03:00] JOHN SMITH: The pipes are old. Nobody wanted to pay for them. Now the bill has come due.
"""


def run(draft, src=TRANSCRIPT, **kw):
    kw.setdefault("semantic", False)
    return check(draft, [from_text(src, "t.txt")], **kw)["results"]


def one(draft, kind, **kw):
    rs = [r for r in run(draft, **kw) if r["claim"]["kind"] == kind]
    assert rs, f"no {kind} extracted from {draft!r}"
    return rs[0]


# ---------------- extraction
def test_extract_quotes_and_attribution():
    q = extract_quotes('“We will win this,” Doe said. Then "short" and "another full quote here" said Smith.')
    assert [x.text for x in q] == ["We will win this", "another full quote here"]
    assert q[0].speaker == "Doe" and q[1].speaker == "Smith"


def test_pronoun_attribution_is_not_guessed():
    q = extract_quotes('"We will win this one," she said.')
    assert q[0].speaker is None


def test_extract_numbers_values():
    ns = extract_numbers("Costs rose 12% to $1.2 million, or 1,200,000 dollars, on March 3, 2026, and in 1987.")
    vals = [(n.kind, n.value) for n in ns]
    assert ("number", (12.0, "pct")) in vals
    assert ("number", (1.2e6, "cur$")) in vals
    assert ("number", (1.2e6, "")) in vals
    assert ("date", (2026, 3, 3)) in vals
    assert ("date", (1987, None, None)) in vals


def test_timestamps_are_not_numbers():
    assert extract_numbers("[00:01:30] we spent 45 dollars") and all(n.text != "30" for n in extract_numbers("[00:01:30] x"))


# ---------------- quotes
def test_exact_quote_found_ignoring_fillers_and_case():
    r = one('"We are going to fix every pipe by next summer," Doe said.', "quote")
    assert r["status"] == FOUND and r["method"] == "exact"
    assert "00:00:20" in r["location"]


def test_added_word_is_differs_with_diff():
    r = one('"The board approved the budget unanimously last week," Doe said.', "quote")
    assert r["status"] == DIFFERS
    assert any(d["draft"] == "unanimously" for d in r["diff"])


def test_fabricated_quote_is_never_found():
    r = one('"Our pipes are the finest in the whole state and always will be," Doe said.', "quote")
    assert r["status"] in (DIFFERS, NOT_FOUND)


def test_ellipsis_parts_found():
    r = one('"The pipes are old ... Now the bill has come due," Smith said.', "quote")
    assert r["status"] == FOUND
    assert "omissions" in r["notes"][0]


def test_ellipsis_joining_distant_parts_is_flagged():
    src = TRANSCRIPT + ("filler sentence about nothing. " * 200) + "\nJOHN SMITH: we will raise taxes on everyone.\n"
    r = one('"The pipes are old ... we will raise taxes on everyone," Smith said.', "quote", src=src)
    assert r["status"] == DIFFERS


def test_speaker_mismatch_flagged():
    r = one('"I think, frankly, we have waited far too long for this," Jane Doe said.', "quote")
    assert r["status"] == DIFFERS
    assert any("speaker label" in n for n in r["notes"])


# ---------------- numbers
def test_number_found():
    assert one("The authority serves 1.2 million residents.", "number")["status"] == FOUND


def test_number_changed_is_differs():
    r = one("Doe said the plan would cut costs by 12%.", "number")
    assert r["status"] == DIFFERS and "10 percent" in r["diff"][0]["source"]


def test_number_absent_is_not_found():
    assert one("The project will employ 4,500 workers.", "number")["status"] == NOT_FOUND


def test_year_found_and_wrong_year():
    assert one("The authority was founded in 1987.", "date")["status"] == FOUND
    assert one("The authority was founded in 1978.", "date")["status"] != FOUND


# ---------------- names and titles
def test_name_found_and_misspelled():
    rs = {r["claim"]["text"]: r for r in run("Jane Doe met John Smyth.") if r["claim"]["kind"] == "name"}
    assert rs["Jane Doe"]["status"] == FOUND
    assert rs["John Smyth"]["status"] == DIFFERS


def test_wrong_first_name_differs():
    r = one("Officials including Mary Smith attended.", "name")
    assert r["status"] == DIFFERS


def test_title_found():
    r = one("Jane Doe, the director of research at the Springfield Water Authority, spoke.", "title")
    assert r["status"] == FOUND


# ---------------- sources
def test_docx_source(tmp_path):
    docx = pytest.importorskip("docx")
    d = docx.Document()
    d.add_paragraph("The council voted 7-2 to approve a budget of $4.5 million.")
    buf = io.BytesIO()
    d.save(buf)
    from secondread.sources import from_bytes

    doc = from_bytes(buf.getvalue(), "minutes.docx")
    res = check("The council approved a $4.5 million budget.", [doc], semantic=False)["results"]
    assert [r["status"] for r in res if r["claim"]["kind"] == "number"] == [FOUND]


def test_report_renderers():
    from secondread import report

    rep = check('"We are going to fix every pipe by next summer," Doe said.', [from_text(TRANSCRIPT)], semantic=False)
    rep["draft"] = "x"
    assert "found" in report.to_text(rep)
    assert "<script>" in report.to_html(rep) and "renderReport" in report.to_html(rep)


def test_requires_sources():
    with pytest.raises(ValueError):
        check("text", [])


@pytest.mark.slow
def test_semantic_paraphrase_is_differs_not_found():
    pytest.importorskip("fastembed")
    r = one('"Nobody was willing to fund the old pipes, and now we have to pay," Smith said.', "quote", semantic=True)
    assert r["status"] in (DIFFERS, NOT_FOUND)  # never FOUND


def test_currency_change_is_differs():
    src = "Officials broke ground on a $94 million veterinary laboratory in Pennsylvania."
    r = one("Pennsylvania invests £94M in a veterinary laboratory.", "number", src=src)
    assert r["status"] == DIFFERS and "currency" in r["notes"][0]
    assert one("Pennsylvania invests $94M in a veterinary laboratory.", "number", src=src)["status"] == FOUND

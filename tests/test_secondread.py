import io

import pytest

from secondread import CONTEXT, DIFFERS, FOUND, NOT_FOUND, check, from_text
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
    assert [v for k, v in vals if v == (1.2e6, "cur$")] == [(1.2e6, "cur$")] * 2  # "1,200,000 dollars" is money too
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
    # same figure, but the verb next to it ("invests") is not in the source: a human should look
    r = one("Pennsylvania invests $94M in a veterinary laboratory.", "number", src=src)
    assert r["status"] == CONTEXT and "same figure" in r["notes"][0]
    assert one("Officials broke ground on a $94M veterinary laboratory.", "number", src=src)["status"] == FOUND


# ---------------- review findings (each was a false "found" before)
def _src(text):
    return text


def test_currency_swap_inside_quote_is_differs():
    r = one('"The lab will cost £94 million," Smith said.', "quote", src="SMITH: The lab will cost $94 million.")
    assert r["status"] == DIFFERS


def test_percent_sign_matches_percent_word_in_quote():
    r = one('"Costs fell 10% last year," Doe said.', "quote", src="DOE: Costs fell 10 per cent last year.")
    assert r["status"] == FOUND


def test_bracket_insertion_is_differs():
    r = one('"We will [not] raise taxes this year," Smith said.', "quote", src="SMITH: We will raise taxes this year.")
    assert r["status"] == DIFFERS
    assert any("brackets" in n for n in r["notes"])


def test_one_word_part_of_ellipsis_quote_is_not_ignored():
    r = one('"Never ... would I support this bill," Smith said.', "quote",
            src="SMITH: Would I support this bill? Yes, gladly.")
    assert r["status"] == DIFFERS


def test_ellipsis_splice_across_speakers_is_differs():
    src = "SMITH: I support the new budget.\n" + "JONES: Some filler words here.\n" * 3 + "JONES: I oppose the death penalty.\n"
    r = one('"I support ... the death penalty," Smith said.', "quote", src=src)
    assert r["status"] == DIFFERS


def test_speaker_with_other_surname_is_differs():
    r = one('"I support this plan fully," John Smith said.', "quote", src="JOHN BROWN: I support this plan fully.")
    assert r["status"] == DIFFERS


def test_speaker_label_by_first_name_still_matches():
    r = one('"I support this plan fully," Jane Doe said.', "quote", src="JANE: I support this plan fully.\nJANE: Yes.")
    assert r["status"] == FOUND


def test_one_off_colon_line_is_not_a_speaker_label():
    src = "Correction: an earlier version misstated the date.\nThe mayor said she would back the plan in full."
    r = one('"she would back the plan in full," Mayor Lee said.', "quote", src=src)
    assert not any("speaker label" in n for n in r["notes"])


def test_title_negated_in_source_is_not_found():
    r = one("John Smith, director of the museum, spoke.", "title", src="John Smith is not the director of the museum.")
    assert r["status"] != FOUND


def test_title_of_another_person_nearby_is_not_found():
    r = one("John Smith, chief executive of Acme, spoke.", "title",
            src="Mary Jones, chief executive of Acme, met John Smith, a janitor.")
    assert r["status"] != FOUND


def test_title_attached_to_name_is_found():
    r = one("John Smith, chief executive of Acme, spoke.", "title", src="John Smith, the chief executive of Acme, spoke.")
    assert r["status"] == FOUND


def test_same_count_different_event_is_not_found():
    r = one("The storm killed 12 people in Springfield.", "number",
            src="The storm injured 12 people in Springfield; nobody was killed.")
    assert r["status"] != FOUND


def test_sign_and_percentage_points_differ():
    assert one("Sales rose 5% in Springfield last year.", "number",
               src="Sales fell -5% in Springfield last year.")["status"] != FOUND
    assert one("Turnout rose 5% in Springfield last year.", "number",
               src="Turnout rose 5 percentage points in Springfield last year.")["status"] == DIFFERS


def test_metres_are_not_millions():
    (n,) = [c for c in extract_numbers("She won the 100 m race.") if c.kind == "number"]
    assert n.value == (100.0, "")
    (n,) = extract_numbers("a £94m deal")
    assert n.value == (94e6, "cur£")


def test_surname_only_is_not_found():
    r = one("John Smith praised the plan.", "name", src="The report by Smith was praised. Later Mary Smith spoke.")
    assert r["status"] == DIFFERS
    r = one("John Smith praised the plan.", "name", src="The report by Smith was praised.")
    assert r["status"] == DIFFERS and "surname" in r["notes"][0]


def test_small_counts_are_checked():
    r = one("The fire killed 7 people.", "number", src="The fire killed 3 people.")
    assert r["status"] == DIFFERS
    r = one("The fire killed 7 people.", "number", src="The fire killed seven people.")
    assert r["status"] == FOUND


def test_year_shaped_count_matches_count():
    r = one("The plant employs 2000 workers.", "date", src="The plant employs 2,000 workers.")
    assert r["status"] == FOUND


def test_prose_time_is_not_a_timestamp():
    from secondread.sources import from_text as ft

    d = ft("The meeting began at 10:30 and the mayor spoke first.")
    assert d.timestamp_at(40) is None
    d = ft("[00:10:30] MAYOR: Hello.")
    assert d.timestamp_at(15) == "00:10:30"


def test_saved_report_escapes_script_breakers():
    from secondread import report

    rep = check('"<!--<script> hello world there," Smith said.', [from_text("x", "s")], semantic=False)
    rep["draft"] = "<!--<script></script>"
    html = report.to_html(rep)
    body = html.split("renderReport(document.getElementById('out'), ", 1)[1]
    assert "<" not in body.split(");</script>")[0]


def test_web_refuses_foreign_host_and_cross_site_post():
    from fastapi.testclient import TestClient

    from secondread.web import app

    c = TestClient(app, base_url="http://127.0.0.1:8765")
    assert c.get("/").status_code == 200
    assert c.get("/", headers={"host": "evil.example"}).status_code == 403
    r = c.post("/api/check", data={"draft": "x", "urls": "http://127.0.0.1/"}, headers={"origin": "https://evil.example"})
    assert r.status_code == 403
    r = c.post("/api/check", data={"draft": "x", "urls": "http://127.0.0.1:1/"})
    assert r.status_code == 400 and "local or private" in r.text


def test_pdf_page_numbers_survive_dehyphenation(tmp_path):
    pypdf = pytest.importorskip("pypdf")
    from secondread import sources

    class FakePage:
        def __init__(self, t):
            self.t = t

        def extract_text(self):
            return self.t

    page1 = "word gov-\nernment " * 300
    page2 = "Marker sentence on the second page."

    class FakeReader:
        def __init__(self, _):
            self.pages = [FakePage(page1), FakePage(page2)]

    orig = pypdf.PdfReader
    pypdf.PdfReader = FakeReader
    try:
        doc = sources.from_pdf(b"", "x.pdf")
    finally:
        pypdf.PdfReader = orig
    assert doc.locate(doc.text.index("Marker")).startswith("page 2")


# ---------------- second review round (each was still a false "found" after the first round)
@pytest.mark.parametrize("draft,src", [
    ("The fire killed 5 people.", "The fire killed twenty-five people."),
    ("Floods displaced 2 people.", "Floods displaced two million people."),
    ("About 3 workers left.", "About three thousand workers left."),
    ("Sales were up 5% last year.", "Sales were down 5% last year."),
    ("More than 500 homes were hit.", "Fewer than 500 homes were hit."),
    ("The blast killed 12 people.", "The blast injured 12 people; nobody was killed."),
    ("The lab will cost 94 million pounds.", "The lab will cost 94 million dollars."),
    ("The lab will cost 94 million euros.", "The lab will cost $94 million."),
    ("The deal is worth A$94 million.", "The deal is worth US$94 million."),
])
def test_figure_variants_are_not_found(draft, src):
    r = one(draft, "number", src=src)
    assert r["status"] != FOUND, r


@pytest.mark.parametrize("draft,src", [
    ("The plan cost 12 people their jobs.", "The plan cost 12 people their jobs."),
    ("The council approved a $4.5 million budget.", "The council voted to approve a budget of $4.5 million."),
    ("The blast killed 12 people.", "Twelve hours later, 12 people were killed by the blast."),
    ("The show drew 1.2m viewers.", "The show drew 1.2 million viewers."),
    ("The fire killed 7 people.", "The fire killed seven people."),
    ("The deal is worth US$94 million.", "The deal is worth $94 million."),
])
def test_figure_variants_still_found(draft, src):
    assert one(draft, "number", src=src)["status"] == FOUND


@pytest.mark.parametrize("draft,src", [
    ('"Profits changed by -5% this year," Smith said.', "SMITH: Profits changed by +5% this year."),
    ('"Costs will rise 3.5 percent," Smith said.', "SMITH: Costs will rise 3-5 percent."),
    ('"The bridge cost ₹94 crore in total," Smith said.', "SMITH: The bridge cost ₽94 crore in total."),
    ('"The budget is balanced now," Jane Smith said.', "JOHN SMITH: The budget is balanced now."),
    ('"I will ... resign tomorrow," Smith said.', "SMITH: I will not resign tomorrow."),
])
def test_quote_variants_are_not_found(draft, src):
    assert one(draft, "quote", src=src)["status"] != FOUND


def test_speaker_initial_matches_full_first_name():
    assert one('"The budget is balanced now," John Smith said.', "quote",
               src="J. SMITH: The budget is balanced now.")["status"] == FOUND


@pytest.mark.parametrize("src", [
    "Jane Smith was director of the museum until 2019.",
    "Former museum director Jane Smith spoke.",
    "Jane Smith, the deputy director of the museum, spoke.",
    "It was approved by the director of the museum. Smith objected.",
])
def test_title_variants_are_not_found(src):
    r = one("Jane Smith, director of the museum, spoke.", "title", src=src)
    assert r["status"] != FOUND


def test_title_before_name_found():
    r = one("Jane Smith, museum director, spoke.", "title", src="Museum director Jane Smith spoke.")
    assert r["status"] == FOUND


def test_full_name_across_sentence_break_is_not_found():
    assert one("Jane Smith spoke.", "name", src="We spoke to Jane. Smith was absent.")["status"] != FOUND
    assert one("John Smith spoke.", "name", src="Mr. J. Smith and John Smith spoke.")["status"] == FOUND


@pytest.mark.parametrize("src", [
    "UPDATE: This story was corrected.\nThe mayor said the plan is good for the city.",
    "Q: What about the plan?\nA: The plan is good for the city.",
])
def test_editorial_and_qa_labels_do_not_flag_quotes(src):
    r = one('"The plan is good for the city," Mayor Lee said.', "quote", src=src)
    assert r["status"] == FOUND, r["notes"]


def test_blank_line_ends_speaker_turn():
    src = "JOHN BROWN: Thanks.\n\nThe mayor said the plan is good for the city."
    r = one('"The plan is good for the city," Mayor Lee said.', "quote", src=src)
    assert r["status"] == FOUND, r["notes"]


def test_number_claim_offsets_have_no_leading_space():
    for n in extract_numbers("Prices ( 94 dollars ) rose. In  2012 too."):
        assert not n.text.startswith(" ")


def test_anchor_uses_the_right_occurrence():
    # the second "12" is the figure; its neighbours are "killed" / "people", not those of "2012"
    r = one("In 2012, the storm killed 12 people.", "number", src="In 2012, the storm injured 12 people.")
    assert r["status"] != FOUND


# ---------------- round 3: improvements review
@pytest.mark.parametrize("label", ["COUNCILWOMAN JANE DOE", "CHAIR JANE DOE", "COMMISSIONER DOE", "MAYOR JANE DOE"])
def test_title_in_speaker_label_is_not_a_mismatch(label):
    r = one('"I support this plan fully," Jane Doe said.', "quote", src=f"{label}: I support this plan fully.")
    assert r["status"] == FOUND, r["notes"]
    assert r["source_speaker"] == label


def test_apostrophe_names_match_speaker_label():
    r = one('"I support this plan fully," Robert O’Neil said.', "quote", src="ROBERT O'NEIL: I support this plan fully.")
    assert r["status"] == FOUND, r["notes"]


def test_title_label_with_other_first_name_is_still_a_mismatch():
    r = one('"I support this plan fully," Jane Doe said.', "quote", src="MAYOR JOHN DOE: I support this plan fully.")
    assert r["status"] == DIFFERS and r["reason"] == "speaker_mismatch"


def test_pronoun_attribution_shows_transcript_speaker():
    r = one('"I support this plan fully," she said.', "quote", src="JANE DOE: I support this plan fully.")
    assert r["status"] == FOUND
    assert any("was not checked" in n and "JANE DOE" in n for n in r["notes"])


def test_same_figure_other_words_is_check_context():
    src = "The budget for next year is $4.5 million, the council said."
    r = one("The council approved a $4.5 million budget for next year.", "number", src=src)
    assert r["status"] in (FOUND, CONTEXT)  # never NOT_FOUND when the figure is there
    r = one("The council cut 4.5 million jobs next year.", "number", src=src)
    assert r["status"] != FOUND


def test_every_result_has_reason_and_next_step():
    rep = check('"We will rebuild the library," Jane Doe said. It costs $2 million. John Roe, the mayor, agreed.',
                [from_text("JANE DOE: We will build a library. It costs $3 million. Mayor John Roe agreed.", "src")],
                semantic=False)
    assert rep["results"]
    for r in rep["results"]:
        assert r["reason"], r
        assert r["next"], r
    assert set(rep["summary"]) == {"found", "differs", "context", "not_found", "total"}


def test_desktop_launcher_uses_user_cache(tmp_path, monkeypatch):
    from secondread import app

    monkeypatch.setenv("SECONDREAD_CACHE", str(tmp_path / "c"))
    assert app._prepare_cache() == tmp_path / "c"
    assert (tmp_path / "c").is_dir()
    assert app._running_here(1) is False  # nothing listens on port 1

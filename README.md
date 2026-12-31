# Second Read

**Check every quote, name and number in a draft against its sources, before it is published.**

Second Read is a free, open-source tool for reporters and editors. Give it a draft (yours, or an AI-written
summary) and the source material: an interview transcript, a PDF, a web page, a Word file, or an audio recording.
For each quote, person's name, title, number and date in the draft it reports one of three things:

| | means |
|---|---|
| **Found** | the same words / figure are in a source. You get the passage and its location (page, line, transcript timestamp). |
| **Differs** | something close is in a source, but not the same: a changed word, a rounded number, a different first name, a paraphrase dressed as a quote, a quote attributed to the wrong speaker. You get a word-level diff. |
| **Not found** | nothing matching in the sources you gave. Not a verdict that it is false: it is a "check this". |

It **never rewrites your text** and it **runs on your computer**: interviews and drafts are not uploaded anywhere.

The design rule: *a false "all good" is the worst error this tool can make.* Only an exact match counts as
**found**. Close wording, meaning-level similarity and numbers that only roughly agree are always shown as
**differs**, for a human to decide.

Also in this repository: **[Source Check](#source-check)**, an evidence card about an expert or a pitch author.

![Second Read web page: the draft on the left with highlighted items, evidence cards on the right](docs/screenshot.jpg)

> Status: prototype (v0.1, January 2027), built for the RJI Professional Innovation Fellowship application.
> English-language drafts only for now.

## Why

AI tools now draft summaries, transcribe meetings and suggest quotes. Fabricated or "cleaned-up" quotes and
wrong figures have reached print: Press Gazette keeps a running list of AI-related journalism errors
([link](https://pressgazette.co.uk/publishers/digital-journalism/ai-journalism-mistakes/)), and a
reporter at Ars Technica lost their job over AI-fabricated quotes
([TheWrap](https://thewrap.com/media-platforms/journalism/ars-technica-fires-reporter-ai-quotes)).
Checking AI output by hand eats the time AI was supposed to save. Second Read does the mechanical part of
that check (is this quote really in the transcript? is this the number the report gave?) and leaves the
judgment to the journalist.

## Install

Requires Python 3.10+.

```bash
git clone https://github.com/Talap-creator/second-read
cd second-read
python -m venv .venv
.venv/Scripts/activate        # Windows;  source .venv/bin/activate on macOS/Linux
pip install -e ".[nlp]"       # core + name detection (spaCy) + meaning search (fastembed)
python -m spacy download en_core_web_sm
# optional: audio sources, transcribed locally with Whisper
pip install -e ".[audio]"
```

The meaning-level search downloads a small model (all-MiniLM-L6-v2, about 90 MB) once. Models are stored in
`./.secondread-cache` (or wherever `SECONDREAD_CACHE` points). Without the `nlp` extra the tool still works:
names are found with simpler rules and the meaning step is skipped.

## Use it

**Web page (no command line needed after install):**

```bash
second-read serve
```

Opens `http://127.0.0.1:8765` in your browser. Paste the draft, add sources (paste, upload files, or list URLs),
press **Check**. Click any highlighted passage to see the evidence. **Load example** shows a demo.
**Save report as HTML** gives you a single file you can send to an editor.

**Command line:**

```bash
second-read check draft.txt -s interview.txt -s report.pdf -s https://example.org/press-release
second-read check draft.docx -s interview.mp3 --format html -o report.html
second-read check draft.txt -s notes.txt --hide-found --no-semantic   # offline, show only what needs a look
```

Example output:

```
Second Read: 12 items checked against 1 source(s)
  found 7   differs 3   not found 2

[!!  differs  ] number: 12%
      source: source.txt (line 3, ~00:00:20) via value
      diff:   [draft: 12% | source: 10 percent]
[!!  differs  ] quote: the board approved the budget unanimously last week.
      diff:   the board approved the budget [draft: unanimously | source: —] last week
[!!  differs  ] name: John Smyth
      diff:   [draft: Smyth | source: SMITH]
[??  not found] quote: this is overdue.
```

## How it works

1. **Extract** checkable items from the draft: quotes (with who they are attributed to), person names
   (spaCy `en_core_web_sm`), titles written as "Name, the director of …", numbers with units
   (12%, $1.2 million, 1,200,000), dates and years. Plain regular expressions where possible, so behaviour is
   predictable.
2. **Load sources**: text, .docx, PDF (with page numbers), web pages (main text via trafilatura), audio
   (faster-whisper, locally, with timestamps). Transcript speaker labels (`JANE DOE:`) and timestamps are kept.
3. **Match**, strongest evidence first:
   - *exact*: same words after ignoring case, punctuation and spoken fillers (um, uh);
   - *fuzzy*: best-aligned passage (rapidfuzz), then a word-level diff;
   - *meaning*: nearest sentence by a small local embedding model. A meaning-only match is reported as
     **differs: possible paraphrase presented as a quote**, never as found.
   - Quotes with omissions (`…`, `[ ]`) are checked part by part; parts that are far apart or out of order are
     flagged. Quotes found in a transcript under a different speaker label are flagged.
   - Numbers are compared by value (`1.2 million` = `1,200,000`) and by the words around them, so a changed
     figure in the same context shows up as **differs**, and a figure that only appears in an unrelated place
     is not counted as found.
4. **Report**: terminal text, JSON, or a self-contained HTML file.

## Evaluation

See [`eval/RESULTS.md`](eval/RESULTS.md): Second Read run on public cases from Press Gazette's list of AI
journalism errors (own measurement, small sample, not an independent evaluation):

- Only 5 of the 36 listed cases had a public source to check against.
- On quotes, figures and names from four published documents, it flagged **13 of 14** errors, marked **0** of
  them as found, and confirmed **15 of 16** correct items.
- Book titles and place names are not checked yet, so it misses most of the fake books in the Sun-Times reading
  list.
- Three fixes were made after the first run on these same cases. Details, misses and every item are in the file.

To reproduce: `python eval/run_eval.py`.

## Related tools

Other open-source quote and number checkers appeared in late 2026. The closest is
[misquote](https://github.com/Paulneumanndev/misquote) (MIT), which checks quotes word for word. Others include
[ClaimTrace](https://github.com/mayamate26/claimtrace) (numbers) and
[transcript-quote-check](https://github.com/bde-labs/transcript-quote-check) (quotes vs .vtt transcripts). Second Read differs in four ways:
- it covers quotes, names, titles, numbers and dates in one tool;
- it accepts audio, PDF and web sources;
- its meaning-level step flags paraphrases presented as quotes;
- it has a web page for non-technical users and a public evaluation.

## Limits (read before relying on it)

- It checks the draft **against the sources you give it**. "Not found" may simply mean you did not include the
  right source. It cannot tell whether a source itself is true.
- English only for now. Numbers written as words ("three hundred") are mostly not extracted.
- Quotes must be in quotation marks to be checked; paraphrases without quotation marks are not checked yet.
- Name detection can miss names or pick up non-names. Titles are matched by their words appearing near the name.
- Scanned PDFs (images) need OCR first; not included.
- Audio: transcription quality depends on the Whisper model (`SECONDREAD_WHISPER`, default `base`). So far it has
  been tested only on a synthetic voice; a bad transcript means more "not found" results, not false "found" ones.
- It is a second pair of eyes, not a replacement for a fact-checker or an editor.

## Privacy

- Runs locally. The web page binds to `127.0.0.1` only.
- Network access happens only when you ask for it: fetching a source URL, and the one-time model download.
- There is no telemetry. Nothing is stored after the check unless you save a report.
- A cloud model is never used by default. (A future opt-in may allow one; it will always be explicit.)

---

## Source Check

An evidence card about an expert or the author of a pitch, built only from public, verifiable signals,
each with a link:

- does the email domain match the organization's website? is it a free webmail address?
- does the domain have mail servers (MX)? when was it registered (RDAP)?
- does the name appear on the organization's own pages (team / staff / about)?
- ORCID records and their institutions; OpenAlex author profiles (works, affiliations, active years);
  English Wikipedia;
- plus links for the checks it cannot do automatically (news bylines, Muck Rack, LinkedIn, Google Scholar,
  reverse image search).

```bash
source-check --name "Jane Doe" --org "Springfield University" --email jane@springfield.edu --org-url https://springfield.edu
```

or open **Source Check** in the web page.

**It gives facts, never a verdict.** It does not say "fake" or "real". A missing signal is normal for many real
people (no ORCID outside academia, staff pages that are out of date or rendered by JavaScript, personal email
for freelancers). Treating a missing signal as proof can wrongly harm someone. Every card says what it could
not check. Confirm identity by contacting the organization directly through its own published contact details.

Source Check sends the name/email only to: DNS, rdap.org, pub.orcid.org, api.openalex.org, en.wikipedia.org and
the organization website you give.

## Development

```bash
pip install -e ".[nlp,dev]"
pytest -q
```

## License

MIT. See [LICENSE](LICENSE).

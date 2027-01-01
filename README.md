# Second Read

**Check the quotes, names and numbers in a draft against its sources, before it is published.**

Second Read is a free, open-source tool for reporters and editors. Give it a draft (yours, or an AI-written
summary) and the source material: an interview transcript, a PDF, a web page, a Word file, or an audio recording.
For each quote, person's name, title, number and date it finds in the draft it reports one of four things:

| | means |
|---|---|
| **Found** | the same words / figure are in a source. You get the passage and its location (page, line, transcript timestamp). |
| **Differs** | something close is in a source, but not the same: a changed word, a rounded number, a different first name, a paraphrase dressed as a quote, a quote attributed to the wrong speaker. You get a word-level diff. |
| **Check context** | the same figure is in a source, but next to other words: read the source sentence and decide whether it is the same fact. |
| **Not found** | nothing matching in the sources you gave. Not a verdict that it is false: it is a "check this". |

Every item also gets a one-line **next step** ("Check the first name: the source has another one with this
surname"). What it does not check at all: quotes in single quote marks, numbers written as words in the draft,
place names and titles of works, titles written before a name ("Police Chief Ann Lee"), and who said a quote
when the draft says only "he" or "she" (the card then shows the transcript's speaker for you to compare).

It **never rewrites your text** and it **runs on your computer**: interviews and drafts are not uploaded anywhere.

The design rule: *a false "all good" is the worst error this tool can make.* **Found** needs exact evidence:
the same words for a quote, the same full name, the title attached to the name, the same figure with the same
words next to it. Anything weaker (close wording, meaning-level similarity, only a surname, a rounded figure,
words added in brackets, an omission that skips far) is shown as **differs**, **check context** or **not
found**, for a human to decide. These are word-level rules, not understanding: reviews of the code by a second
AI model found inputs that fooled earlier versions, each is now a test, and others surely remain. Read a **found** as "the evidence is here",
and look at it.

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

**Windows installer:** `SecondRead-Setup-<version>.exe` installs Second Read like any other program, for your
user only (no administrator rights), with a Start menu shortcut. Python is included, and so are the name
detector and the meaning-search model, so it works offline; audio needs a one-time 140 MB speech-model download
the first time you check a recording. Start it from the Start menu: a small window opens together with the page
in your browser; close the window to stop it. The installer is built by
[`.github/workflows/installer.yml`](.github/workflows/installer.yml); published releases carry it on the
GitHub **Releases** page (to build it yourself, see [`packaging/README.md`](packaging/README.md)). It is not code-signed yet, so Windows SmartScreen may warn the first time: **More info → Run anyway**.
About 480 MB installed.

**Without the installer (Windows):** install [Python 3.10 or newer](https://www.python.org/downloads/) (tick "Add python.exe to
PATH"), download this repository (green **Code** button → **Download ZIP**), unzip it, and double-click
**`start.bat`**. The first start sets everything up (a few minutes, needs internet once); later starts open the
page straight away. On macOS or Linux use `start.command` the same way.

**With git and a terminal:**

```bash
git clone https://github.com/Talap-creator/second-read
cd second-read
python -m venv .venv
.venv\Scripts\activate        # Windows cmd; PowerShell: .venv\Scripts\Activate.ps1; macOS/Linux: source .venv/bin/activate
pip install -e ".[nlp]"       # core + name detection (spaCy) + meaning search (fastembed)
python -m spacy download en_core_web_sm
# optional: audio sources, transcribed locally with Whisper
pip install -e ".[audio]"
```

The meaning-level search downloads a small model (all-MiniLM-L6-v2, about 90 MB) once. Models are stored in
`./.secondread-cache` (or wherever `SECONDREAD_CACHE` points). Without the `nlp` extra the tool still works:
names are found with simpler rules and the meaning step is skipped.

**If something goes wrong:**
- *PowerShell says running scripts is disabled:* use `start.bat`, or run
  `.venv\Scripts\python -m secondread.cli serve` without activating.
- *"address already in use":* another copy is running, or the port is taken. Use `second-read serve --port 8777`.
- *the model download is blocked* (office network): the tool still works; the meaning step is skipped and the page
  says so.

## Use it

**Web page (no command line needed after install; `start.bat` opens it):**

```bash
second-read serve
```

Opens `http://127.0.0.1:8765` in your browser. Paste the draft, add sources (paste, upload files, or list URLs),
press **Check**. Click any highlighted passage to see the evidence. **Load example** shows a demo.
**Save report as HTML** gives you a single file you can send to an editor.
To see one without installing anything, download [`docs/example-report.html`](docs/example-report.html)
(the demo draft checked against its demo transcript) and open it in a browser.

**Command line:**

```bash
second-read check draft.txt -s interview.txt -s report.pdf -s https://example.org/press-release
second-read check draft.docx -s interview.mp3 --format html -o report.html
second-read check draft.txt -s notes.txt --hide-found --no-semantic   # offline, show only what needs a look
```

Example output:

```
Second Read: 12 items checked against 1 source(s)
  found 7   differs 3   check context 0   not found 2

[!!  differs  ] number: 12%
      source: source.txt (line 3, ~00:00:20) via value
      diff:   [draft: 12% | source: 10 percent]
      next:   The source gives another figure for what looks like the same thing. Check which is right.
[!!  differs  ] quote: the board approved the budget unanimously last week.
      diff:   the board approved the budget [draft: unanimously | source: —] last week
      note:   the draft does not name the speaker here, so who said it was not checked: the transcript gives 'JANE DOE'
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
   - Quotes with omissions (`…`) are checked part by part; parts that are far apart, out of order or spoken by
     different people are flagged. Words added in brackets (`[not]`) and one-word fragments cannot be confirmed
     by a source, so such a quote is never better than **differs**. A quote found under a different speaker
     label in a transcript is flagged, and so is an ellipsis that leaves out a "not". Numbers keep their sign and
decimal point, and currency and percent signs are part of the words (`£94` is not `$94`, `3.5` is not `3-5`).
   - Numbers are compared by value (`1.2 million` = `1,200,000`), unit (`$` vs `£` vs "euros", `%` vs
     percentage points), sign, and the words around them. A figure is **found** only when the nearest words
     before and after it in the draft are among the nearest words around it in the source, and direction words
     agree: "killed 12 people" is not confirmed by "injured 12 people", "up 5%" not by "down 5%". The same figure
     next to other words is reported as **check context**.
   - Names: the full name must appear; a surname alone, or the surname with another first name, is **differs**.
     Transcript speaker labels are compared without job titles (`COUNCILWOMAN JANE DOE` = "Jane Doe").
   - Titles: **found** only when the title is written next to the name in the source; the same words nearby
     are at most **differs**.
4. **Report**: terminal text, JSON, or a self-contained HTML file.

## Evaluation

See [`eval/RESULTS.md`](eval/RESULTS.md): Second Read run on public cases from Press Gazette's list of AI
journalism errors (own measurement, small sample, not an independent evaluation):

- Only 5 of the 36 listed cases had a public source to check against.
- On quotes, figures and names from four published documents, it flagged **13 of 14** errors and marked none
  of those 14 as found. It confirmed **12 of 16** correct items; the other 4 were flagged for a human look
  (3 as *check context*).
- Baseline: searching each whole fragment as written would also have flagged all 14 errors, but would have
  confirmed only 8 of the 16 correct items. On these cases the tool's gain is fewer false alarms, the location
  and diff, and checking every item at once, not catching errors a search would miss.
- A synthetic test (sentences from the same sources with one word, figure or name changed by rule) gave
  **0 of 315** edited items marked found and 161 of 163 correct copies found, on a sample held out from tuning.
  Synthetic edits are easier than real errors; see the file.
- 6 of the 14 errors are in Danish. The tool is built for English; the Danish quotes were still compared word
  for word, but the Danish name was missed.
- Book titles and place names are not checked yet, so it misses most of the fake books in the Sun-Times reading
  list, and one wrong place name (out of scope) was marked found.
- Fixes were made after the first run on these same cases, and again after reviews of the code by a second AI
  model. The stricter number rule from that review turned 3 correct figures from found into *check context*.
  Details, misses and every item are in the file.

To reproduce: `python eval/run_eval.py` and `python eval/seeded.py --seed 1`.

## Related tools

Other open-source quote and number checkers appeared in late 2026. The closest is
[misquote](https://github.com/Paulneumanndev/misquote) (MIT), which checks quotes word for word. Others include
[ClaimTrace](https://github.com/mayamate26/claimtrace) (numbers) and
[transcript-quote-check](https://github.com/bde-labs/transcript-quote-check) (quotes vs .vtt transcripts). Second Read differs in four ways:
- it covers quotes, names, titles, numbers and dates in one tool;
- it accepts audio, PDF and web sources;
- it has a meaning-level step meant to flag paraphrases presented as quotes (our small evaluation has not yet
  shown it helping on English text);
- it has a web page for non-technical users and a public evaluation.

## Limits (read before relying on it)

- It checks the draft **against the sources you give it**. "Not found" may simply mean you did not include the
  right source. It cannot tell whether a source itself is true.
- English only for now. Small number words in sources are read ("seven people" = 7), but numbers written as
  words in the draft are not checked, and a lone single digit ("page 3", "item 2") is skipped.
- Quotes must be in quotation marks to be checked; paraphrases without quotation marks are not checked yet.
- Name detection can miss names or pick up non-names.
- The number rule is strict on purpose: a correct figure whose neighbouring words were paraphrased ("limited
  to" vs "a rate of") comes back as **check context**, and needs a quick look.
- Dates: for "3/3/2026" only the year is compared.
- PDF line breaks inside words are joined ("govern-\nment" = "government"); a real hyphenated word broken at a
  line end ("well-\nknown") becomes "wellknown" and may show as **differs**.
- Scanned PDFs (images) need OCR first; not included.
- Audio: transcription quality depends on the Whisper model (`SECONDREAD_WHISPER`, default `base`). So far it has
  been tested only on a synthetic voice; a bad transcript means more "not found" results, not false "found" ones.
- Developed and tested on Windows; the tests also run on Ubuntu in CI. macOS has not been tried.
- It is a second pair of eyes, not a replacement for a fact-checker or an editor.

## Privacy

- Runs locally. The web page binds to `127.0.0.1` only and refuses requests from other websites. From the web
  page it will not fetch addresses on your own computer or local network (use the command line or save the page
  as a file for that).
- Network access happens only when you ask for it: fetching a source URL, and the one-time model download.
- There is no telemetry. Nothing is written to disk after the check unless you save a report. While the web page
  runs, the transcripts of the last few audio files are kept in memory so that a re-check does not transcribe
  them again; closing the page's window (stopping the server) clears them.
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

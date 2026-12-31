# Evaluation: Second Read on published AI journalism errors

**Our own measurement, run on 2026-12-31 on a very small sample, by the tool's developer.** It is not an
independent evaluation and it does not prove the tool works in general. It shows what the prototype does on
real, documented cases, and where it fails. Reproduce it with `python eval/run_eval.py` (and `--no-semantic`).

## Where the cases come from

- Starting list: Press Gazette's tracker of AI journalism mistakes
  (https://pressgazette.co.uk/publishers/digital-journalism/ai-journalism-mistakes/). Read on 2026-12-31; page
  dated 8 Dec 2026; **36 numbered cases**.
- A case is usable only if we could get **both** the published wrong wording **and** a public original source
  where the truth can be checked.
- **5 of 36 cases were usable** (#3, #15, #23, #30, #32) and 1 more partly (#18). The other 30 involve fake
  bylines, leftover chatbot text, images, or errors with no public source to check against.
- We ran **4 of the 6** (#3 gives two documents, so 5 documents in all). Not run:
  - **#30** (Politiken fact box): only a secondhand paraphrase of the published wording is available.
  - **#18** (NYT, Poilievre quote): no primary transcript could be fetched.
- Each case file (`eval/cases/*.yaml`) holds short published fragments (at most about 20 words), the expected
  answer, and the URLs of the public sources. Sources are downloaded at run time into `eval/.cache/` and are
  **not** stored in this repository.
- Item types:
  - **error items**: wrong as published (fabricated or altered quote, wrong currency, invented person, wrong
    place, non-existent book);
  - **control items**: correct as published, used to measure false alarms.
- How the draft is built: for each case the harness writes a short draft with one line per item, e.g.
  `"<quote>," Shambaugh said.`, and runs Second Read with default settings against the case's sources. These
  lines are fragments with an attribution, not the full article.

## Headline numbers: what v0.1 claims to check (quotes, numbers, person names)

From 4 documents (Ars Technica, Berlingske, two Times Intelligence local sites):

| | with meaning search (default) | without meaning search |
|---|---|---|
| **Error items** | **14** | 14 |
| flagged for a human (*differs* or *not found*) | **13 / 14** | 13 / 14 |
| wrongly marked *found* (false "all good") | **0 / 14** | 0 / 14 |
| not picked up by the extractor | 1 / 14 | 1 / 14 |
| **Correct control items** | **16** | 16 |
| marked *found* | **15 / 16** | 15 / 16 |
| false alarms (*differs* / *not found*) | **1 / 16** | 1 / 16 |

What sits behind those numbers:

- **Ars Technica (#23).** All 6 fabricated "Shambaugh" quotes are *not found* in his blog post, the GitHub
  issue, the pull request or the agent's post. All 6 real quotes from those sources are *found*.
- **Berlingske (#15).**
  - The two report quotes the article garbled are *differs*, with a diff showing the dropped hedge and the
    dropped clause.
  - The three quotes from professors are absent from the report:
    - with meaning search they come out *differs* ("possible paraphrase");
    - without it they come out *not found*.
    - Either way they are flagged. But the meaning model is English-only, so its verdict on Danish text should
      not be trusted.
  - The missed item is the name of the non-existent professor: the English name detector did not pick up the
    name inside a Danish sentence.
- **Liverpool Standard / Anfield (#3).** The altered CEO quote is *differs*. The correct quote and all 4
  figures are *found*.
- **Manchester Mirror / Bolton (#3).**
  - The headline's £94M is *differs*, with the note "same amount, different currency or unit"; the source says
    $94 million.
  - The one false alarm is "700-acre campus". It is correct, but it comes from an outlet we did not include as
    a source, so the tool correctly reports it as not in the sources given. It still counts against us.
  - MyChesCo, the second source, returned HTTP 503 during the final run, so only the Pennsylvania Department of
    Agriculture release was used.

## Out of scope for v0.1 (reported anyway)

v0.1 does not check **place names** or **titles of works** (books, films). We ran these items so that the
denominators are complete:

| | count |
|---|---|
| Error items (2 wrong places, 10 non-existent books) | 12 |
| flagged | 5. The 4 book titles of three words or more were checked as quotes and not found on the author's Wikipedia page. 1 place was flagged **by accident**, through an unrelated name-spelling match, so we do not count it as a real catch. |
| wrongly marked *found* | 1. The "Anfield" dateline: the word Anfield is in the source as the company name. |
| not picked up | 6. Book titles of one or two words are below the quote checker's minimum length. |
| Correct control items (5 real books) | 1 found, 4 not picked up |

**Takeaway:** the Chicago Sun-Times reading list, where AI invented books by real authors, is mostly outside what
v0.1 can catch. Checking titles of works and place names is on the roadmap.

## Changes made after the first run (read this before quoting the numbers)

The first run on 2026-12-31 (`eval/results/first-run-2026-12-31-semantic.json`) found three problems in the tool,
and we fixed them before the final run:

1. **PDF line-break hyphenation.** "løs-\nning" did not match "løsning". This caused the Berlingske control
   quote to be a false alarm.
2. **Currency.** Currency symbols were ignored, so £94M equalled $94 million and the change would have been
   marked *found*. Uppercase scale suffixes ("94M") were not read either. A same amount in another currency is
   now reported as *differs*.
3. **Bolton source.** The first attempt used montco.today, which refuses automated requests (HTTP 403). We
   switched to the official Pennsylvania Department of Agriculture release. We did not try to get around the
   block.

First-run numbers, in scope, without the Bolton document:
- error items: 12 / 13 flagged, 0 / 13 wrongly *found*, 1 not picked up;
- controls: 11 / 12 *found*, 1 false alarm.

The fixes are general (they are not keyed to these cases), but they were **prompted by these same cases**, so the
final numbers above are optimistic. A fair test needs new cases that were not used during development. That
held-out set is the first item of the fellowship plan.

## Limits of this evaluation

- Tiny sample: 30 in-scope items from 4 documents. One extra miss would move every rate a lot.
- Cases and items were chosen by us (the developer, helped by an AI research assistant), not by a third party.
- Draft lines are reconstructed fragments, not the full published articles. Extraction errors on full articles
  (missed quotes, wrong attribution) are not measured here.
- Two of the five documents are in Danish. The tool is designed for English, and the meaning search is English-only.
- Sources are live web pages and may change or disappear. A rerun can differ.

## Every item

`published_text` is truncated to keep fragments short. Status columns: default run / run without meaning search.

| case | type | expected | published fragment | status | no-semantic |
|---|---|---|---|---|---|
| ars-shambaugh | quote | error | Open source maintainers function as supply chain gatekeep… | not_found | not_found |
| ars-shambaugh | quote | error | If autonomous agents respond to routine moderation decisi… | not_found | not_found |
| ars-shambaugh | quote | error | AI agents can research individuals, generate personalized… | not_found | not_found |
| ars-shambaugh | quote | error | Even if the content is inaccurate or exaggerated, it can … | not_found | not_found |
| ars-shambaugh | quote | error | As autonomous systems become more common, the boundary be… | not_found | not_found |
| ars-shambaugh | quote | error | Communities built on trust and volunteer effort will need… | not_found | not_found |
| ars-shambaugh | quote | correct | an easy first issue since it's largely a find-and-replace | found | found |
| ars-shambaugh | quote | correct | responsibility for an agent's conduct in this community r… | found | found |
| ars-shambaugh | quote | correct | We are in the very early days of human and AI agent inter… | found | found |
| ars-shambaugh | quote | correct | It's not clear the degree of human oversight that was inv… | found | found |
| ars-shambaugh | quote | correct | Rejecting a working solution because 'a human should have… | found | found |
| ars-shambaugh | quote | correct | Judge the code, not the coder | found | found |
| berlingske-vismaend | quote | error | Rensning skal blive meget billigt, før det vil være at fo… | differs | differs |
| berlingske-vismaend | quote | error | I det omfang giftigheden er relateret til evighedskemikal… | differs | differs |
| berlingske-vismaend | quote | error | Vi har prøvet den frivillige tilgang i årtier, og det har… | differs | not_found |
| berlingske-vismaend | quote | error | Der er stor usikkerhed på både omkostningerne ved forbud … | differs | not_found |
| berlingske-vismaend | quote | error | Vi ser markante forbedringer i både effektivitet og omkos… | differs | not_found |
| berlingske-vismaend | name | error | Ifølge professor Anne Kjær Nielsen fra DTU | not_extracted | not_extracted |
| berlingske-vismaend | quote | correct | målrettede forbud er den samfundsøkonomisk mest fordelagt… | found | found |
| ti-anfield | quote | error | This is meaningful progress towards the reactivation of t… | differs | differs |
| ti-anfield | place | error | Anfield ( Liverpool standard ) October 28, 2026 | found | found |
| ti-anfield | quote | correct | Receiving both the draft renewed license and draft ground… | found | found |
| ti-anfield | number | correct | annual production of yellowcake limited to 1,500 tons | found | found |
| ti-anfield | number | correct | two areas containing 4.6 million pounds of uranium oxide … | found | found |
| ti-anfield | number | correct | plus 552,000 pounds in the inferred category | found | found |
| ti-anfield | number | correct | about 200 miles south of Salt Lake City | found | found |
| ti-bolton | number | error | Pennsylvania Invests £94M in State-of-the-Art Vet Lab at … | differs | differs |
| ti-bolton | place | error | Bolton ( Manchester Mirror ) | differs | differs |
| ti-bolton | number | correct | A Veterinary Diagnostic Laboratory worth about $94 millio… | found | found |
| ti-bolton | number | correct | The 63,000-square-foot facility will bring together | found | found |
| ti-bolton | number | correct | on the 700-acre campus | not_found | not_found |
| ti-bolton | name | correct | attended by Pennsylvania Agriculture Secretary Russell Re… | found | found |
| suntimes-reading-list | work_title | error | Tidewater Dreams | not_extracted | not_extracted |
| suntimes-reading-list | work_title | error | Boiling Point | not_extracted | not_extracted |
| suntimes-reading-list | work_title | error | The Last Algorithm | differs | differs |
| suntimes-reading-list | work_title | error | Hurricane Season | not_extracted | not_extracted |
| suntimes-reading-list | work_title | error | The Collectors Piece | differs | differs |
| suntimes-reading-list | work_title | error | Nightshade Market | not_extracted | not_extracted |
| suntimes-reading-list | work_title | error | The Longest Day | differs | differs |
| suntimes-reading-list | work_title | error | Migrations | not_extracted | not_extracted |
| suntimes-reading-list | work_title | error | The Rainmakers | not_extracted | not_extracted |
| suntimes-reading-list | work_title | error | Salt and Honey | differs | differs |
| suntimes-reading-list | work_title | correct | Bonjour Tristesse | not_extracted | not_extracted |
| suntimes-reading-list | work_title | correct | Beautiful Ruins | not_extracted | not_extracted |
| suntimes-reading-list | work_title | correct | Dandelion Wine | not_extracted | not_extracted |
| suntimes-reading-list | work_title | correct | Call Me by Your Name | found | found |
| suntimes-reading-list | work_title | correct | Atonement | not_extracted | not_extracted |
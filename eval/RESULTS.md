# Evaluation: Second Read on published AI journalism errors

**Our own measurement, on a very small sample, by the tool's developer.** First run 2026-12-31, rerun after
each round of review; the last run was on 2027-01-01 at commit `c1969b4` (the results files record the commit,
package versions and a sha256 of every source as downloaded). It is not an independent evaluation and it does
not prove the tool works in general. It shows what the prototype does on real, documented cases, and where it
fails. Reproduce it with `python eval/run_eval.py` (and `--no-semantic`).

A second, **synthetic** test with a bigger sample is described [below](#synthetic-test-seeded-errors).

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
| flagged for a human (*differs*, *check context* or *not found*) | **13 / 14** | 13 / 14 |
| wrongly marked *found* (false "all good") | **0 / 14** | 0 / 14 |
| not picked up by the extractor | 1 / 14 | 1 / 14 |
| **Correct control items** | **16** | 16 |
| marked *found* | **12 / 16** | 12 / 16 |
| flagged for a human | **4 / 16** (3 of them *check context*) | 4 / 16 |

"0 wrongly found" holds for what v0.1 claims to check. Counting the out-of-scope items below as well, **1 of 26
error items was marked *found*** (a place name).

**Baseline: searching for each fragment as written.** For every item we also checked whether the published
fragment, exactly as written, appears in the source text (case, spacing and quote marks ignored), which is what
a reporter pasting each whole fragment into Ctrl+F would learn:

| | text search | Second Read |
|---|---|---|
| errors flagged (fragment not in the source) | 14 / 14 | 13 / 14 |
| correct items confirmed | 8 / 16 | 12 / 16 |

So on these cases **a whole-fragment search flags every error too**: none of the 14 errors was caught by Second
Read and missed by the search. What Second Read adds is fewer false alarms (it confirmed 4 more correct items,
whose wording in the article differs from the source while the quote or figure is the same), the location and a
diff for each item, a speaker check, and doing it for every item in a draft without choosing what to search.
It also misses one error the search would flag (the Danish name it did not pick up).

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
- **Liverpool Standard / Anfield (#3).** The altered CEO quote is *differs*. The correct quote and 2 of the 4
  correct figures are *found*. The other two (1,500 tons, 4.6 million pounds) are in the source, but the words
  right next to them differ ("limited to", "containing" in the article), so the stricter number rule reports
  them as *check context*: "the same figure is in the source … check it is the same fact".
- **Manchester Mirror / Bolton (#3).**
  - The headline's £94M is *differs*, with the note "same amount, different currency or unit"; the source says
    $94 million.
  - "700-acre campus" is correct but appears in neither source we used (the Pennsylvania Department of
    Agriculture release and MyChesCo), so it is reported as not in the sources given. It still counts against us.
  - "worth about $94 million" is correct; the figure is in both sources, but not next to "worth", so it is
    *check context*, like the two Anfield figures.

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
- (The first-run file also shows one wrongly *found* error out of scope: the Anfield place name. The split into
  "in scope" and "out of scope" was added after that run, because v0.1 never claimed to check places.)

## Changes made after a code review (same day)

A second AI model, run separately from the one that wrote the code, reviewed the code and the claims. It found
inputs that produced a false *found*, which the cases above did not exercise. We changed the rules, added a test
for each input, and reran the evaluation. "Fixed" below means fixed for the inputs tested: these are word-level
rules, and other inputs that fool them surely remain.

First round:

1. A changed currency inside a quote (£94 million vs $94 million) was *found*: currency and % signs were dropped
   when comparing words. Now they are compared.
2. Words added in brackets (`"We will [not] raise taxes"`) and one-word fragments around an ellipsis were
   ignored. Now such a quote is at best *differs*.
3. Two halves of an ellipsis quote spoken by different people, or far apart, could be *found*. Now *differs*.
4. A transcript label with another surname (JOHN BROWN for "John Smith") passed the speaker check. Fixed.
5. A title was *found* if its words appeared anywhere near the name, even "is not the director". Now only the
   title attached to the name is *found*.
6. A figure was *found* by value and two shared words nearby, so "killed 12" matched "injured 12". Now the words
   right next to the figure must match. Sign (5% vs −5%) and percentage points are now distinguished, and
   "100 m race" is no longer read as 100 million.
7. A surname alone confirmed a full name. Now that is *differs*.
8. Single digits ("7 people") were never checked. Now they are, when a word follows.
9. Also fixed: PDF page numbers drifting after line-break repair; "Correction:" lines read as speaker labels;
   times in prose read as transcript timestamps; and the local web page accepting requests from other websites.

Second round (the same reviewer tried variants of the first-round fixes):

10. Number words in sources were read without their compounds ("twenty-five" as 5, "two million" as 2). Now a
    number word inside a bigger number is skipped.
11. Direction words were ignored next to figures ("up 5%" matched "down 5%", "more than" matched "fewer
    than"), and the neighbouring-word test looked too far ("killed" five words away still counted). Now the two
    nearest words on each side are compared and direction words must agree.
12. Currency written as a word ("94 million pounds" vs "dollars") or with a prefix (A$ vs US$) was ignored. Now
    it is part of the unit.
13. Inside quotes, sign, decimal point and rarer currency signs were invisible (-5% vs +5%, 3.5 vs 3-5, ₹ vs ₽).
14. A transcript label with the same surname but another first name passed the speaker check.
15. "was director", "former director", "deputy director" and a title in the previous sentence confirmed a title;
    a full name split across two sentences ("Jane. Smith") confirmed the name.
16. An ellipsis that left out "not" was *found*. Now *differs*.
17. False alarms fixed: "UPDATE:" lines and Q:/A: labels were read as speakers; "1.2m viewers" no longer equalled
    1.2 million.

Effect on the cases: error items unchanged (13 / 14 flagged, 0 wrongly *found*). Correct items fell from
15 / 16 to 12 / 16 *found* after the first round (the second round changed no result): item 6 makes the tool
ask about 3 correct figures whose neighbouring words were paraphrased. We kept the stricter rule, because a false "all good" is the worse error.

Third round (a review for improvements, 2027-01-01):

18. A transcript label with a job title (`COUNCILWOMAN JANE DOE:`, `COMMISSIONER DOE:`) or a name with an
    apostrophe (`ROBERT O'NEIL:`) was reported as the wrong speaker: a false alarm on council-meeting
    transcripts. Fixed; a title label with another first name (`MAYOR JOHN DOE` for "Jane Doe") is still flagged.
19. "Same figure, other words next to it" was reported as *not found*, which read as "not in the source". It is
    now its own status, **check context**, with the source sentence shown.
20. Every result now carries a reason code and a next step for the reporter.
21. Found through the synthetic test below: a name in the possessive ("Marcia Alvar's") did not confirm the
    name; "New York: Scribner" was read as a first name "York"; and another figure in the same source passage
    could block an exact, correctly placed one. All three fixed.

Effect on the cases: none of the counts changed; 3 results moved from *not found* to *check context*.

The fixes are general (they are not keyed to these cases), but they were **prompted by these same cases**, so the
final numbers above are optimistic. A fair test needs new cases that were not used during development. That
held-out set is the first item of the fellowship plan.

## Limits of this evaluation

- Tiny sample: 30 in-scope items from 4 documents. One extra miss would move every rate a lot.
- Cases and items were chosen by us (the developer, helped by an AI research assistant), not by a third party.
- Draft lines are reconstructed fragments, not the full published articles. Extraction errors on full articles
  (missed quotes, wrong attribution) are not measured here.
- One of the five documents (Berlingske, 6 of the 14 in-scope error items) is in Danish. The tool is designed
  for English, and the meaning search is English-only.
- A search for each whole fragment would also have flagged all 14 errors (see the baseline above). Most of them
  are quotes that are not in the source at all. The harder kinds (changed words, figures, names) rest on few
  items; the synthetic test below covers them with more.
- The meaning search changed no headline number: with and without it the counts are the same. Its only effect
  here is on three Danish quotes, where it should not be trusted. So this evaluation gives no evidence yet that
  it helps.
- Sources are live web pages and may change or disappear. A rerun can differ.

## Synthetic test (seeded errors)

**This is synthetic, not published errors.** `eval/seeded.py` takes sentences and names from the 22 English
sources above and makes draft lines from them: correct copies (controls), and copies with one error put in by a
rule. Every edited line is checked to be absent from the source. Only counts are saved, no source text.
Meaning search off (it can never produce *found*, so the found / not-found split does not depend on it).

The rules were tuned once on seed 2027 (that run found the three problems in item 21 above). Seed 1 is a fresh
sample, looked at only after the fixes:

| | seed 2027 (tuned on) | seed 1 (held out) |
|---|---|---|
| error items checked | 321 | 315 |
| wrongly marked *found* | **0** | **0** |
| correct items checked | 166 | 163 |
| correct items *found* | 164 | 161 |
| not picked up (mostly non-person "names" such as "Chicago Tribune") | 13 | 11 |

By kind of edit, seed 1 (held out):

| edit | items | result |
|---|---|---|
| quote copied exactly | 73 | 73 found |
| quote, one word swapped | 73 | 73 differs |
| quote, one word dropped | 60 | 60 differs |
| quote, "not" inserted | 41 | 41 differs |
| sentence with a figure, copied | 44 | 42 found, 1 check context, 1 differs |
| same sentence, figure changed | 44 | 44 differs |
| person name copied | 54 | 46 found, 8 not picked up |
| first name swapped | 49 | 47 differs, 2 not picked up |
| two letters of the surname swapped | 51 | 41 differs, 9 not found, 1 not picked up |

What this shows and does not show: on single, rule-made edits of text that is really in the source, the tool
confirmed the copies and never confirmed an edit. Real errors are messier (paraphrase, several changes at once,
a figure from another part of the document), and the drafts here are one line per item. It is a regression test
for the no-false-found rule, not a measure of real-world accuracy.

## Every item

`published_text` is truncated to keep fragments short. Status columns: default run / run without meaning search /
whole-fragment text search.

| case | type | expected | published fragment | status | no-semantic | text search |
|---|---|---|---|---|---|---|
| ars-shambaugh | quote | error | Open source maintainers function as supply chain gatekeep… | not_found | not_found | absent |
| ars-shambaugh | quote | error | If autonomous agents respond to routine moderation decisi… | not_found | not_found | absent |
| ars-shambaugh | quote | error | AI agents can research individuals, generate personalized… | not_found | not_found | absent |
| ars-shambaugh | quote | error | Even if the content is inaccurate or exaggerated, it can … | not_found | not_found | absent |
| ars-shambaugh | quote | error | As autonomous systems become more common, the boundary be… | not_found | not_found | absent |
| ars-shambaugh | quote | error | Communities built on trust and volunteer effort will need… | not_found | not_found | absent |
| ars-shambaugh | quote | correct | an easy first issue since it's largely a find-and-replace | found | found | present |
| ars-shambaugh | quote | correct | responsibility for an agent's conduct in this community r… | found | found | present |
| ars-shambaugh | quote | correct | We are in the very early days of human and AI agent inter… | found | found | present |
| ars-shambaugh | quote | correct | It's not clear the degree of human oversight that was inv… | found | found | present |
| ars-shambaugh | quote | correct | Rejecting a working solution because 'a human should have… | found | found | absent |
| ars-shambaugh | quote | correct | Judge the code, not the coder | found | found | present |
| berlingske-vismaend | quote | error | Rensning skal blive meget billigt, før det vil være at fo… | differs | differs | absent |
| berlingske-vismaend | quote | error | I det omfang giftigheden er relateret til evighedskemikal… | differs | differs | absent |
| berlingske-vismaend | quote | error | Vi har prøvet den frivillige tilgang i årtier, og det har… | differs | not_found | absent |
| berlingske-vismaend | quote | error | Der er stor usikkerhed på både omkostningerne ved forbud … | differs | not_found | absent |
| berlingske-vismaend | quote | error | Vi ser markante forbedringer i både effektivitet og omkos… | differs | not_found | absent |
| berlingske-vismaend | name | error | Ifølge professor Anne Kjær Nielsen fra DTU | not_extracted | not_extracted | absent |
| berlingske-vismaend | quote | correct | målrettede forbud er den samfundsøkonomisk mest fordelagt… | found | found | present |
| ti-anfield | quote | error | This is meaningful progress towards the reactivation of t… | differs | differs | absent |
| ti-anfield | place | error | Anfield ( Liverpool standard ) October 28, 2026 | found | found | absent |
| ti-anfield | quote | correct | Receiving both the draft renewed license and draft ground… | found | found | present |
| ti-anfield | number | correct | annual production of yellowcake limited to 1,500 tons | context | context | absent |
| ti-anfield | number | correct | two areas containing 4.6 million pounds of uranium oxide … | context | context | absent |
| ti-anfield | number | correct | plus 552,000 pounds in the inferred category | found | found | absent |
| ti-anfield | number | correct | about 200 miles south of Salt Lake City | found | found | present |
| ti-bolton | number | error | Pennsylvania Invests £94M in State-of-the-Art Vet Lab at … | differs | differs | absent |
| ti-bolton | place | error | Bolton ( Manchester Mirror ) | differs | differs | absent |
| ti-bolton | number | correct | A Veterinary Diagnostic Laboratory worth about $94 millio… | context | context | absent |
| ti-bolton | number | correct | The 63,000-square-foot facility will bring together | found | found | absent |
| ti-bolton | number | correct | on the 700-acre campus | not_found | not_found | absent |
| ti-bolton | name | correct | attended by Pennsylvania Agriculture Secretary Russell Re… | found | found | absent |
| suntimes-reading-list | work_title | error | Tidewater Dreams | not_extracted | not_extracted | absent |
| suntimes-reading-list | work_title | error | Boiling Point | not_extracted | not_extracted | absent |
| suntimes-reading-list | work_title | error | The Last Algorithm | differs | differs | absent |
| suntimes-reading-list | work_title | error | Hurricane Season | not_extracted | not_extracted | absent |
| suntimes-reading-list | work_title | error | The Collectors Piece | differs | differs | absent |
| suntimes-reading-list | work_title | error | Nightshade Market | not_extracted | not_extracted | absent |
| suntimes-reading-list | work_title | error | The Longest Day | differs | differs | absent |
| suntimes-reading-list | work_title | error | Migrations | not_extracted | not_extracted | absent |
| suntimes-reading-list | work_title | error | The Rainmakers | not_extracted | not_extracted | absent |
| suntimes-reading-list | work_title | error | Salt and Honey | differs | differs | absent |
| suntimes-reading-list | work_title | correct | Bonjour Tristesse | not_extracted | not_extracted | present |
| suntimes-reading-list | work_title | correct | Beautiful Ruins | not_extracted | not_extracted | present |
| suntimes-reading-list | work_title | correct | Dandelion Wine | not_extracted | not_extracted | present |
| suntimes-reading-list | work_title | correct | Call Me by Your Name | found | found | present |
| suntimes-reading-list | work_title | correct | Atonement | not_extracted | not_extracted | present |

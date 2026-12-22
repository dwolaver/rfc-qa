# web-page Specification

## Purpose

Gives a visitor a page to ask the indexed RFCs a question and read the answer, its linked sources, a
declined answer or an error, through the HTTP API on the same origin.

## Requirements


### Requirement: Ask a question from the page

The page SHALL have a labelled question box and a button that sends its text to `POST /api/query` on
the page's own origin. It SHALL NOT send a question that is blank, or longer than the API's limit of
500 characters, and SHALL show how many characters are left as the limit nears.

#### Scenario: Question asked

- **WHEN** a visitor types "What does a 404 status code mean?" and presses the button
- **THEN** the page posts `{"question": "What does a 404 status code mean?"}` to `/api/query` on its own origin

#### Scenario: Blank question

- **WHEN** the question box is empty or holds only spaces
- **THEN** the button is disabled and nothing is sent

#### Scenario: Question over the limit

- **WHEN** the question box holds 501 characters
- **THEN** the button is disabled, the page says the question is too long, and nothing is sent

### Requirement: Offer example questions

The page SHALL offer four example questions: one the RFCs answer, one that names an obsolete RFC, one
the RFCs answer only in part, and one outside the corpus. Choosing an example SHALL put it in the
question box and ask it.

#### Scenario: Example chosen

- **WHEN** a visitor chooses an example question
- **THEN** the question box holds its text and the page asks it as if the visitor had typed it and pressed the button

### Requirement: Ask one question at a time

While a question is being answered, the page SHALL show that it is waiting, and SHALL NOT send
another question. When the answer or error arrives, it SHALL replace the previous result and be
announced to assistive technology.

#### Scenario: Waiting for an answer

- **WHEN** a question has been sent and no response has arrived
- **THEN** the page shows a waiting message, the button and the example questions are disabled, and the question box keeps its text

#### Scenario: Answer arrives

- **WHEN** the response arrives
- **THEN** the waiting message is replaced by the result, in a region that screen readers announce, and the button is enabled again

### Requirement: Show a found answer as text

For a response with `found` true, the page SHALL show the answer as plain text, keeping its paragraph
breaks. It SHALL NOT interpret the answer as HTML or markup.

#### Scenario: Answer with markup

- **WHEN** a found answer's text holds `<img src=x onerror=alert(1)>`
- **THEN** the page shows those characters as text, and no element is created from them

#### Scenario: Answer with paragraphs

- **WHEN** a found answer's text holds two paragraphs separated by a blank line
- **THEN** the page shows them as two paragraphs

### Requirement: Link each source

Below a found answer, the page SHALL list its citations in the order given, each as a link to its
`url` that opens in a new tab without giving the RFC's page access to this one. Each link SHALL name
the RFC number, the section and the section title.

#### Scenario: Numbered section

- **WHEN** a citation has RFC 9110, section `15.5.5`, title "404 Not Found" and its URL
- **THEN** the page shows a link reading "RFC 9110, section 15.5.5: 404 Not Found" to that URL, opening in a new tab with no opener and no referrer

#### Scenario: Unnumbered section

- **WHEN** a citation's section number is `abstract`
- **THEN** its link reads "RFC <number>, abstract", followed by the section title when the title isn't "Abstract"

### Requirement: Mark a source from an obsolete RFC

The page SHALL mark each citation whose `obsolete` is true, with text that says another RFC in the
corpus replaces it and that a question naming that RFC can rightly cite it. A citation whose
`obsolete` is false SHALL have no mark.

#### Scenario: Obsolete and current sources

- **WHEN** an answer cites RFC 7540, obsolete, and RFC 9113, current
- **THEN** the RFC 7540 source has the obsolete mark and its explanation, and the RFC 9113 source has none

### Requirement: Show a declined answer as an answer

For a response with `found` false, the page SHALL show its answer text as a normal result, styled
apart from an error, with no list of sources.

#### Scenario: Question outside the corpus

- **WHEN** the response has status 200, `found` false and the answer "The indexed RFCs don't answer this question."
- **THEN** the page shows that sentence as the result, with no sources and nothing that presents it as an error

### Requirement: Show an API error's message and ID

For an error response with the API's error body, the page SHALL show the body's fixed message and its
request ID, saying the ID can be quoted when reporting a problem. It SHALL NOT retry the question by
itself.

#### Scenario: Server busy

- **WHEN** the response has status 503 and the error body with code `BUSY`, the message "The server is busy. Try again in a moment." and an ID
- **THEN** the page shows that message and the ID, and sends nothing more until the visitor asks again

#### Scenario: Invalid configuration

- **WHEN** the response has status 500 and code `CONFIG_INVALID`
- **THEN** the page shows "The server isn't configured correctly." and the ID

### Requirement: Report a server it can't use

When the request fails without a response, or the response isn't an answer or the API's error body,
the page SHALL show one fixed message saying it couldn't get an answer from the server, and SHALL NOT
show the response's content.

#### Scenario: Server unreachable

- **WHEN** the request fails because the server can't be reached
- **THEN** the page shows the fixed message, with no request ID

#### Scenario: Response from something other than the API

- **WHEN** the response has status 502 and an HTML body, as a proxy might send
- **THEN** the page shows the fixed message and none of the HTML

### Requirement: Say that answers can be wrong

The page SHALL say, near the answers, that answers are written by a language model from the indexed
RFCs, can be wrong, and should be checked against their sources.

#### Scenario: Page opened

- **WHEN** a visitor opens the page
- **THEN** the notice is visible without asking a question

### Requirement: Load nothing from other origins

The page SHALL load its scripts, styles, fonts and images only from its own origin, and SHALL send
requests only to its own origin's API. Only following a link SHALL leave the origin: a source, an
RFC in the list, or the credit to DB-IP.

#### Scenario: Page loaded and question asked

- **WHEN** a visitor opens the page and asks a question
- **THEN** every request the browser makes is to the page's own origin

### Requirement: Offer the answer without the RFCs for a found answer

For an answer with `found` true and a `without_rfcs_url`, the page SHALL show a button labelled "Ask
the same model without the RFCs" after the sources. Pressing it SHALL post to that path on the page's
own origin with no body. The page SHALL show no button for an answer with `found` false, with
`without_rfcs_url` `null` or missing, or whose `without_rfcs_url` isn't `/api/query/<id>/without-rfcs`
for the answer's own `id`.

#### Scenario: Found answer with the path

- **WHEN** the answer has `found` true, `id` `abc123` and `without_rfcs_url` `/api/query/abc123/without-rfcs`
- **THEN** the button appears after the sources, and pressing it posts to `/api/query/abc123/without-rfcs` on the page's own origin with no body

#### Scenario: Server without answers without the RFCs

- **WHEN** the answer has `found` true and `without_rfcs_url` `null`
- **THEN** no button appears, and the answer and sources show as before

#### Scenario: Declined answer

- **WHEN** the answer has `found` false
- **THEN** no button appears

#### Scenario: Path elsewhere

- **WHEN** the answer's `id` is `abc123` and its `without_rfcs_url` is `https://example.com/x`, `/elsewhere` or `/api/query/other/without-rfcs`
- **THEN** no button appears and nothing is sent

### Requirement: Ask without the RFCs one request at a time

While the answer without the RFCs is being made, the page SHALL show that it is waiting, and SHALL
NOT send a question or another request for it. Asking a new question SHALL clear the answer without
the RFCs, its errors and its button along with the previous answer.

#### Scenario: Waiting for the answer without the RFCs

- **WHEN** the button has been pressed and no response has arrived
- **THEN** the page shows "Asking the same model without the RFCs…" below the sources, the button, the question button and the example questions are disabled, and the answer and its sources stay shown

#### Scenario: New question

- **WHEN** an answer without the RFCs is shown and the visitor asks another question
- **THEN** the answer without the RFCs disappears with the previous answer while the new question is answered

### Requirement: Label the answer without the RFCs as unchecked

The page SHALL show the answer without the RFCs under the heading "Without the RFCs", styled apart
from the found answer, with no list of sources. It SHALL say, next to it, that it is the same model's
answer from its memory alone, with no RFC passages and no sources, that it isn't checked and may be
wrong, and that it is shown only to compare. It SHALL NOT name the model or the provider.

#### Scenario: Answer without the RFCs shown

- **WHEN** the response has status 200 and an answer without the RFCs whose `query_id` is the shown answer's `id`
- **THEN** the page shows it under "Without the RFCs" with the notice, after the found answer's sources, and shows no sources for it

### Requirement: Show the answer without the RFCs as plain text

The page SHALL show the answer without the RFCs as plain text, keeping its line breaks. It SHALL NOT
interpret the text as HTML or Markdown: markup characters SHALL show as they are.

#### Scenario: Answer with markup

- **WHEN** the answer without the RFCs holds `<img src=x onerror=alert(1)>`
- **THEN** the page shows those characters as text, and no element is created from them

#### Scenario: Answer with Markdown

- **WHEN** the answer without the RFCs is `## Status codes` followed on the next lines by `A **404** means:` and `- not found`
- **THEN** the page shows those three lines as written, on three lines, with the `##`, `**` and `-` visible and no heading, bold text or list created

### Requirement: Mark a cut-off answer without the RFCs

When the answer without the RFCs has `cut_off` true, the page SHALL say "The model stopped at its
length limit." after its text.

#### Scenario: Cut-off answer

- **WHEN** the response has `cut_off` true
- **THEN** the note appears after the text, and the text is shown as far as it goes

#### Scenario: Whole answer

- **WHEN** the response has `cut_off` false
- **THEN** no note appears

### Requirement: Show the answer without the RFCs once

After an answer without the RFCs is shown, the page SHALL remove its button for that answer.

#### Scenario: After the answer

- **WHEN** the answer without the RFCs has been shown
- **THEN** the button no longer appears, and the found answer, its sources and the answer without the RFCs stay shown

### Requirement: Show an error for the answer without the RFCs beside it

For an error response with the API's error body, the page SHALL show the body's fixed message and its
request ID where the answer without the RFCs would appear, and SHALL keep the found answer, its
sources and the button. It SHALL NOT retry by itself.

#### Scenario: Limit used up

- **WHEN** the response has status 503 and code `MEMORY_LIMIT_REACHED`, with the message "The server has used up its answers without the RFCs." and an ID
- **THEN** the page shows that message and the ID below the sources, the found answer stays shown, and the button stays

#### Scenario: Answer no longer remembered

- **WHEN** the response has status 404 and code `ANSWER_NOT_AVAILABLE`
- **THEN** the page shows "There's no recent answer with that ID to compare." and the ID below the sources

#### Scenario: Server busy

- **WHEN** the response has status 503 and code `BUSY`
- **THEN** the page shows the busy message and the ID, sends nothing more until the visitor presses the button again, and the button stays

### Requirement: Report a server it can't use for the answer without the RFCs

When the request for the answer without the RFCs fails without a response, or the response is
neither an answer without the RFCs for the shown answer nor the API's error body, the page SHALL show
its fixed message for a server it can't use where that answer would appear, and SHALL NOT show the
response's content. The found answer, its sources and the button SHALL stay.

#### Scenario: Answer for another question

- **WHEN** the response has status 200 and an answer without the RFCs whose `query_id` isn't the shown answer's `id`
- **THEN** the page shows its fixed message for a server it can't use, and none of that answer

#### Scenario: Server unreachable

- **WHEN** the request fails because the server can't be reached
- **THEN** the page shows its fixed message for a server it can't use below the sources, with no request ID

### Requirement: Name the page

The page SHALL be titled "RFC Answer Service", in its main heading and in its document title, and
its introduction SHALL say that it answers questions from RFCs, with the sections the answer comes
from.

#### Scenario: Page opened

- **WHEN** a visitor opens the page
- **THEN** the main heading and the browser tab read "RFC Answer Service"

### Requirement: Say what the corpus covers

When the page opens, it SHALL request `GET /api/corpus` on its own origin once. When the list
arrives, the page SHALL show, before the question box, a summary naming how many RFCs there are and
their families, and a control, collapsed at first, that shows the RFCs grouped by family. Families
SHALL appear in alphabetical order, named in capital letters, and RFCs in ascending order of number
within each.

#### Scenario: Summary

- **WHEN** the corpus has 59 RFCs in the families `http`, `tcp` and `tls`
- **THEN** the page shows "Answers come from 59 RFCs on HTTP, TCP and TLS." before the question box

#### Scenario: One family

- **WHEN** the corpus has 3 RFCs, all in the family `http`
- **THEN** the summary reads "Answers come from 3 RFCs on HTTP."

#### Scenario: List collapsed at first

- **WHEN** the corpus arrives
- **THEN** a control labelled "Which RFCs?" is shown collapsed, and expanding it shows a heading for each family with that family's RFCs under it

### Requirement: Link each RFC in the corpus

Each RFC in the list SHALL show as "RFC <number>: <title>", linked to its `url` and opening in a new
tab without access to the page. An RFC with a non-empty `obsoleted_by` SHALL be marked obsolete in
words, naming the RFCs that replace it. The page SHALL show the titles as text, never as markup.

#### Scenario: Current RFC

- **WHEN** the list holds RFC 9110 "HTTP Semantics" with `obsoleted_by` `[]`
- **THEN** it shows "RFC 9110: HTTP Semantics" linked to RFC 9110's page, with no obsolete mark

#### Scenario: Obsolete RFC

- **WHEN** the list holds RFC 7230 with `obsoleted_by` `[9110, 9112]`
- **THEN** its entry says it's obsolete, replaced by RFC 9110 and RFC 9112

#### Scenario: Title with markup

- **WHEN** an RFC's title holds `<b>x</b>`
- **THEN** the page shows those characters as text, and no element is created from them

### Requirement: Leave out the corpus when it can't be fetched

When the corpus request fails, returns an error, or returns a body that isn't a corpus, the page
SHALL show neither the summary nor the list, SHALL show no error for it, and SHALL let the visitor ask
as before. It SHALL NOT retry by itself. Until the list arrives, the page SHALL show neither.

#### Scenario: Index unavailable

- **WHEN** the corpus request gets status 503 and code `INDEX_UNAVAILABLE`
- **THEN** the page shows no summary, no list and no error, and the question box and examples work

#### Scenario: Not a corpus

- **WHEN** the corpus request gets status 200 and a body without `rfcs`
- **THEN** the page shows no summary and no list

#### Scenario: Still loading

- **WHEN** the corpus request hasn't answered
- **THEN** the page shows no summary and no list, and a question can be asked

### Requirement: Serve the licences of bundled packages

The page's production build SHALL include `licenses.txt`, holding the name, version and licence
text of each package bundled into it, and the server SHALL serve it with the page.

#### Scenario: Licences requested

- **WHEN** `/licenses.txt` is requested from a server of the built page
- **THEN** it returns the licence texts of React, React DOM and every other bundled package

### Requirement: Credit the IETF as the RFCs' source

The page SHALL say, near the answers, that the passages behind its answers come from RFCs published
by the IETF, and that each RFC is under its own copyright notice, which the linked RFC carries.

#### Scenario: Page opened

- **WHEN** a visitor opens the page
- **THEN** the credit is visible without asking a question, beside the notice that answers can be wrong

### Requirement: Credit DB-IP for where visitors are placed

The page SHALL show, beside its credit to the IETF, the link "IP Geolocation by DB-IP" to
`https://db-ip.com`, opening in a new tab without giving that page access to this one, since the
server uses DB-IP's data to decide whether to answer a visitor.

#### Scenario: Page opened

- **WHEN** a visitor opens the page
- **THEN** the link "IP Geolocation by DB-IP" to `https://db-ip.com` is visible without asking a question, and opens in a new tab with no access to the page

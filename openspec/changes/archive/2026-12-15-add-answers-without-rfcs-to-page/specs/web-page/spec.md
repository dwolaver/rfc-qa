## ADDED Requirements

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

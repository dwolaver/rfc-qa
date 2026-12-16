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
requests only to its own origin's API. Only following a source link SHALL leave the origin.

#### Scenario: Page loaded and question asked

- **WHEN** a visitor opens the page and asks a question
- **THEN** every request the browser makes is to the page's own origin

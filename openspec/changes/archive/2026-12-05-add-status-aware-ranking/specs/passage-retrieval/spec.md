## ADDED Requirements

### Requirement: Rank obsolete RFCs below current ones

When status-aware ranking is on, passage retrieval SHALL take the first 20 results of the chosen
method and move every result from an obsolete RFC below every result from a current one, keeping the
method's order within each group. Results past the 20th SHALL follow in the method's order. An RFC is
obsolete when the index records another corpus RFC that obsoletes it.

#### Scenario: Obsolete passage moved down

- **WHEN** the method's first results come from RFCs 7540, 9113, 7540 and 9113, and RFC 7540 is obsolete
- **THEN** the results begin with the two RFC 9113 passages, in their order, followed by the two RFC 7540 passages, in their order

#### Scenario: Fewer than five current passages

- **WHEN** only three of the method's first 20 results come from current RFCs
- **THEN** the first 5 results are those three, followed by the two highest-ranked obsolete ones

#### Scenario: Results beyond the window

- **WHEN** a question is retrieved with a limit of 30
- **THEN** results 21 to 30 are the method's results 21 to 30, in its order

### Requirement: Keep the RFCs a question names

Status-aware ranking SHALL NOT move down a result from an RFC that the question names. A question
names an RFC by the word `RFC` or `RFCs`, in any case, followed by a number, with an optional space
or hyphen between them, and by each further number joined to it by a comma, `and`, `or`, `/` or `&`.
A number without the word `RFC` before it SHALL NOT name an RFC.

#### Scenario: One RFC named

- **WHEN** the question is "According to RFC 8446, what is the client's first message?" and RFC 8446 is obsolete
- **THEN** results from RFC 8446 keep their place among the current results, and results from other obsolete RFCs are moved down

#### Scenario: Several RFCs named

- **WHEN** the question is "Compare RFC 2616 and rfc7230"
- **THEN** results from RFC 2616 and RFC 7230 are not moved down

#### Scenario: A list after RFCs

- **WHEN** the question is "In RFCs 7231, 7232 or 7233, how is a range requested?"
- **THEN** results from RFC 7231, RFC 7232 and RFC 7233 are not moved down

#### Scenario: A number without RFC

- **WHEN** the question is "Is 2616 still in use?"
- **THEN** results from RFC 2616 are moved down when it is obsolete

### Requirement: Turn status-aware ranking on or off

Passage retrieval SHALL apply status-aware ranking after any method, `vector`, `keyword` or
`hybrid`, and SHALL let its caller turn it on or off. Without a choice it SHALL use its default
setting. The query entry point and answer scoring SHALL always use the default.

#### Scenario: Default setting

- **WHEN** a question is retrieved without choosing whether status-aware ranking is on
- **THEN** it is ranked with the default setting, which the recorded method name reflects

#### Scenario: Turned off

- **WHEN** a question is retrieved with status-aware ranking off
- **THEN** the results are exactly those of the chosen method

#### Scenario: Keyword with status

- **WHEN** a question is retrieved by the `keyword` method with status-aware ranking on while Ollama can't be reached
- **THEN** the keyword results are returned, with obsolete RFCs moved down

### Requirement: Reject an index without RFC status

An index that doesn't record which RFCs are obsolete, such as one built before status-aware ranking,
SHALL raise `IndexUnavailableError` when retrieved from with status-aware ranking on, naming the index
path and telling the user to run `rfc-ingest` again.

#### Scenario: Index from before status-aware ranking

- **WHEN** a question is retrieved with status-aware ranking on from an index built before this change
- **THEN** it raises `IndexUnavailableError` naming the index path and `rfc-ingest`, without calling Ollama

## MODIFIED Requirements

### Requirement: Extend a shallower retrieval when retrieving deeper

For the same index, question, method and status-aware setting, the first N results of a retrieval
with a larger limit SHALL be exactly the results of a retrieval with limit N, in the same order.

#### Scenario: Five within twenty

- **WHEN** a question is retrieved once with a limit of 5 and once with a limit of 20
- **THEN** the 5 results are the first 5 of the 20, in the same order

#### Scenario: Hybrid five within twenty

- **WHEN** a question is retrieved by hybrid search once with a limit of 5 and once with a limit of 20
- **THEN** the 5 results are the first 5 of the 20, in the same order

#### Scenario: Status-aware five within twenty

- **WHEN** a question is retrieved with status-aware ranking on, once with a limit of 5 and once with a limit of 20
- **THEN** the 5 results are the first 5 of the 20, in the same order

### Requirement: Name the ranking method

Passage retrieval SHALL give a short name for the method that ranks its results, such as `vector`,
so that a score or a saved run can record which method produced it. When status-aware ranking is on,
the name SHALL end in `+status`.

#### Scenario: Vector method

- **WHEN** the method's name is asked for, with status-aware ranking off
- **THEN** it is `vector`

#### Scenario: Vector with status

- **WHEN** the method's name is asked for, with the `vector` method and status-aware ranking on
- **THEN** it is `vector+status`

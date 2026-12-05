# passage-retrieval Specification

## Purpose

Finds the passages in the index that best answer a question. Queries and their evaluation use the
same retrieval, so the scores describe what a query does, and a change to the ranking method changes
both together.

## Requirements

### Requirement: Retrieve passages by similarity to the question

Passage retrieval SHALL return up to a requested number of chunks for a question, with their
metadata, ranked by the cosine similarity of their vectors to the question's, highest first, with
ties broken by chunk ID. Each result's score SHALL be that similarity. A blank question SHALL return
an empty result without calling Ollama. A missing or unreadable index SHALL raise
`IndexUnavailableError`, naming the index path and telling the user to run `rfc-ingest`.

#### Scenario: Ranked by similarity

- **WHEN** a question is retrieved with a limit of 20
- **THEN** the 20 chunks returned are those whose vectors are most similar to the question's, most similar first

#### Scenario: Question with no matching words

- **WHEN** a question shares no words with any chunk in the index
- **THEN** the most similar chunks are still returned, up to the limit

#### Scenario: Blank question

- **WHEN** a question made only of whitespace is retrieved
- **THEN** an empty result is returned, and Ollama isn't called

#### Scenario: Missing index

- **WHEN** a question is retrieved and the index doesn't exist
- **THEN** it raises `IndexUnavailableError` naming the index path, prints nothing, and doesn't create an index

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

### Requirement: Share retrieval between queries and their evaluation

The query entry point, retrieval scoring and answer scoring SHALL find passages only through passage
retrieval. A comparison of retrieval methods MAY call a method directly, because it measures methods
side by side rather than the one queries use.

#### Scenario: One ranking for all three

- **WHEN** passage retrieval's ranking changes
- **THEN** the passages a query sends the model, the ranks retrieval scoring reports, and the ranks answer scoring uses to attribute a miss all change with it

### Requirement: Embed the question as the index was built

Passage retrieval SHALL embed the question with the embedding model, the question prefix and the
model digest that the index records, through the Ollama address given to it. It SHALL NOT take the
model or the prefix from the query configuration, so a question and the chunks are always embedded
by the same model.

#### Scenario: Prefix from the index

- **WHEN** an index records the question prefix `search_query: ` and a question is retrieved
- **THEN** the text embedded is `search_query: ` followed by the question

#### Scenario: Model replaced in Ollama

- **WHEN** the model Ollama has under the index's model name has a different digest from the one the index records
- **THEN** retrieval raises `IndexUnavailableError`, naming both digests and telling the user to run `rfc-ingest` again

### Requirement: Reject an index without vectors

An index that has no vectors, such as one built before vector search, SHALL raise
`IndexUnavailableError`, naming the index path and telling the user to run `rfc-ingest` again.

#### Scenario: Index from before vector search

- **WHEN** a question is retrieved from an index built before this change
- **THEN** it raises `IndexUnavailableError` naming the index path and `rfc-ingest`, without calling Ollama

### Requirement: Report an unavailable embedding model

When Ollama can't be reached, doesn't have the index's embedding model, times out, or returns a
response that isn't a valid embedding, passage retrieval SHALL raise `ModelUnavailableError` with a
message saying how to fix it. A query SHALL report it with the `MODEL_UNAVAILABLE` error code.

#### Scenario: Ollama not running at query time

- **WHEN** `rfc-query` runs while Ollama can't be reached
- **THEN** it fails with `MODEL_UNAVAILABLE`, reporting the address it tried and saying to start Ollama

### Requirement: Retrieve passages by hybrid search

Hybrid search SHALL score the chunks found in the first 20 results of vector search and the first 20
results of keyword search for the same question by weighted reciprocal rank fusion. A chunk at rank r
in the vector results SHALL add w / (k + r) to its score, and a chunk at rank r in the keyword results
SHALL add 1 / (k + r), where k is the fusion constant and w the vector weight. A chunk absent from a
list SHALL add nothing for it.

#### Scenario: Found by both

- **WHEN** k is 60, w is 1, and a chunk ranks 1 in the vector results and 3 in the keyword results
- **THEN** its score is 1/61 + 1/63

#### Scenario: Found by one

- **WHEN** k is 60, w is 2, and a chunk ranks 2 in the vector results and isn't in the keyword results
- **THEN** its score is 2/62

### Requirement: Order the results of hybrid search

Hybrid search SHALL order its results by fused score, highest first, with ties broken by chunk ID, and
each result's score SHALL be its fused score. A blank question SHALL return an empty result without
calling Ollama. When keyword search finds nothing, the results SHALL be the vector results in their
own order.

#### Scenario: Equal scores

- **WHEN** two chunks have the same fused score
- **THEN** the one with the lower chunk ID ranks first

#### Scenario: No keyword matches

- **WHEN** a question has no words that keyword search can match
- **THEN** hybrid search returns the vector results, in the same order

#### Scenario: Blank question

- **WHEN** a question made only of whitespace is retrieved by hybrid search
- **THEN** an empty result is returned, and Ollama isn't called

#### Scenario: Fewer results than the limit

- **WHEN** hybrid search is asked for more results than the two lists hold between them
- **THEN** it returns every chunk in either list, and no others

### Requirement: Select a retrieval method by name

Passage retrieval SHALL rank by a method chosen by name: `vector`, `keyword` or `hybrid`. Without a
choice it SHALL use its default method. The query entry point and answer scoring SHALL always use the
default. The `keyword` method SHALL NOT call Ollama, and an unknown name SHALL be rejected, naming the
methods there are.

#### Scenario: Default method

- **WHEN** a question is retrieved without choosing a method
- **THEN** it is ranked by the default method, whose name is the one that scores and saved runs record

#### Scenario: Keyword without Ollama

- **WHEN** a question is retrieved with the `keyword` method while Ollama can't be reached
- **THEN** the keyword results are returned

#### Scenario: Unknown method

- **WHEN** a question is retrieved with the method `semantic`
- **THEN** it is rejected with a message naming `vector`, `keyword` and `hybrid`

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

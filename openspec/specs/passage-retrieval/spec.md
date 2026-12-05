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

For the same index, question and method, the first N results of a retrieval with a larger limit SHALL
be exactly the results of a retrieval with limit N, in the same order.

#### Scenario: Five within twenty

- **WHEN** a question is retrieved once with a limit of 5 and once with a limit of 20
- **THEN** the 5 results are the first 5 of the 20, in the same order

#### Scenario: Hybrid five within twenty

- **WHEN** a question is retrieved by hybrid search once with a limit of 5 and once with a limit of 20
- **THEN** the 5 results are the first 5 of the 20, in the same order

### Requirement: Name the ranking method

Passage retrieval SHALL give a short name for the method that ranks its results, such as `vector`,
so that a score or a saved run can record which method produced it.

#### Scenario: Vector method

- **WHEN** the method's name is asked for
- **THEN** it is `vector`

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

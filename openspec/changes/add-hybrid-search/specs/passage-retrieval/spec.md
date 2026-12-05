## ADDED Requirements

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

## MODIFIED Requirements

### Requirement: Extend a shallower retrieval when retrieving deeper

For the same index, question and method, the first N results of a retrieval with a larger limit SHALL
be exactly the results of a retrieval with limit N, in the same order.

#### Scenario: Five within twenty

- **WHEN** a question is retrieved once with a limit of 5 and once with a limit of 20
- **THEN** the 5 results are the first 5 of the 20, in the same order

#### Scenario: Hybrid five within twenty

- **WHEN** a question is retrieved by hybrid search once with a limit of 5 and once with a limit of 20
- **THEN** the 5 results are the first 5 of the 20, in the same order

# passage-retrieval Specification

## Purpose

Finds the passages in the index that best answer a question. Queries and their evaluation use the
same retrieval, so the scores describe what a query does, and a change to the ranking method changes
both together.

## Requirements

### Requirement: Retrieve passages for a question

Passage retrieval SHALL return up to a requested number of chunks for a question, with their
metadata, best first. It SHALL rank them by keyword search over the index, in the same order keyword
search gives. It SHALL return an empty result when no chunk matches, and SHALL accept any question
text without raising. An index that doesn't exist or can't be read SHALL raise
`IndexUnavailableError`, naming the index path and telling the user to run `rfc-ingest`.

#### Scenario: Same order as keyword search

- **WHEN** a question is retrieved with a limit of 20
- **THEN** the chunks returned are the ones keyword search returns for it with a limit of 20, in the same order

#### Scenario: No matches

- **WHEN** no chunk matches the question
- **THEN** an empty result is returned

#### Scenario: Missing index

- **WHEN** a question is retrieved and the index doesn't exist
- **THEN** it raises `IndexUnavailableError` naming the index path, prints nothing, and doesn't create an index

### Requirement: Extend a shallower retrieval when retrieving deeper

For the same index and question, the first N results of a retrieval with a larger limit SHALL be
exactly the results of a retrieval with limit N, in the same order.

#### Scenario: Five within twenty

- **WHEN** a question is retrieved once with a limit of 5 and once with a limit of 20
- **THEN** the 5 results are the first 5 of the 20, in the same order

### Requirement: Name the retrieval method

Passage retrieval SHALL give a short name for the method that ranks its results, such as `keyword`,
so that a score or a saved run can record which method produced it.

#### Scenario: Keyword method

- **WHEN** the method's name is asked for
- **THEN** it is `keyword`

### Requirement: Share retrieval between queries and their evaluation

The query entry point, retrieval scoring and answer scoring SHALL find passages only through passage
retrieval. A comparison of retrieval methods MAY call a method directly, because it measures methods
side by side rather than the one queries use.

#### Scenario: One ranking for all three

- **WHEN** passage retrieval's ranking changes
- **THEN** the passages a query sends the model, the ranks retrieval scoring reports, and the ranks answer scoring uses to attribute a miss all change with it

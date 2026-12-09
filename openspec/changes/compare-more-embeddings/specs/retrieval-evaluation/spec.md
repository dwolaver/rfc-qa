# Spec Delta

## ADDED Requirements

### Requirement: Compare embedding models with status-aware ranking on or off

The embedding comparison SHALL accept `--status-aware` and `--no-status-aware` flags. Without either,
it SHALL use passage retrieval's default setting. With status-aware ranking on, it SHALL apply it to
every ranking it reports, after any fusion, as retrieval scoring does, and each report SHALL name the
ranking with `+status`.

#### Scenario: Default setting matches retrieval scoring

- **WHEN** the comparison runs without either flag, with the model the index was built with
- **THEN** that model's ranks are the same as the ranks retrieval scoring reports for the default method and setting

#### Scenario: Turned off

- **WHEN** the comparison runs with `--no-status-aware`
- **THEN** every ranking is scored without status-aware ranking, and no report's name has `+status`

#### Scenario: Obsolete RFC named in the question

- **WHEN** status-aware ranking is on and a question names an obsolete RFC
- **THEN** that RFC's passages keep their place in every ranking, as in passage retrieval

### Requirement: Embed a chunk's heading as its variant says

Each variant of the embedding comparison SHALL say how a chunk's heading is embedded: as a line
before its text, not at all, or in the title field of the model's document prompt. A variant MAY also
add the RFC's title to the heading. The text embedded for each question SHALL NOT change with these
settings.

#### Scenario: Heading in the title field

- **WHEN** a variant puts the heading in the title field for the chunk of RFC 9113 section 5.1, "Stream States"
- **THEN** the text embedded begins `title: RFC 9113 section 5.1: Stream States | text: `, followed by the chunk's text, with no separate heading line

#### Scenario: RFC title added

- **WHEN** a variant adds the RFC's title for the same chunk, whose RFC title is "HTTP/2"
- **THEN** its heading is `RFC 9113 (HTTP/2) section 5.1: Stream States`

### Requirement: Report a fusion of two models

The embedding comparison SHALL score a fusion of two of its models when the variant table lists one:
each model's first 20 results fused by reciprocal rank fusion with k = 60 and equal weights. It SHALL
report the fusion's ranks and totals in the same form as a model's.

#### Scenario: Fused rank

- **WHEN** a chunk ranks 1 for one model and is missing from the other's first 20, and another chunk ranks 2 for both
- **THEN** the second chunk ranks above the first in the fusion

#### Scenario: Fusion of a model that failed

- **WHEN** one of the two models can't be scored
- **THEN** the fusion isn't scored either, and the comparison exits with status 1

### Requirement: Test candidates against the current model in a fixed order

Each variant SHALL have a role: current, tested or information. For each tested and information
variant, the comparison SHALL count the questions it finds in the first 5 and the current variant
doesn't (gained), and the reverse (lost), and report them with the one-sided exact sign-test p-value.
It SHALL test the tested variants in table order, each at p ≤ 0.05, stopping at the first failure.

#### Scenario: Four gained, none lost

- **WHEN** the first tested variant gains 4 questions and loses none
- **THEN** its p-value is 0.0625, it fails, and the tested variants after it are reported as not tested, each with its gained, lost and p-value marked for information

#### Scenario: Sequence passes, then stops

- **WHEN** three tested variants have p-values 0.01, 0.07 and 0.001, in table order
- **THEN** the first passes, the second fails, and the third is reported as not tested, with its gained, lost and p-value of 0.001 marked for information, and it doesn't pass

#### Scenario: No disagreements

- **WHEN** a tested variant finds exactly the same questions in the first 5 as the current variant
- **THEN** its gained and lost are 0, its p-value is 1, and it fails

#### Scenario: Information variant

- **WHEN** a variant's role is information
- **THEN** its gained, lost and p-value are reported for information, it neither passes nor fails, and it doesn't affect the sequence

### Requirement: Test only the tested candidates run without a gap

The embedding comparison SHALL enter into the sequence only the tested variants that come before the
first tested variant, in table order, that wasn't run. It SHALL report any later tested variant for
information, saying that an earlier tested variant wasn't run.

#### Scenario: An earlier tested variant wasn't run

- **WHEN** a run selects only the third tested variant, a fusion, which runs the current variant with it
- **THEN** the third tested variant isn't tested: its gained, lost and p-value are reported for information, saying an earlier tested variant wasn't run, even if its p-value is 0.05 or less

#### Scenario: First tested variant run alone

- **WHEN** a run selects the current variant and only the first tested variant
- **THEN** the first tested variant is tested, as the first in the sequence

### Requirement: Mark a passing candidate that lowers MRR or raises the trap rate

When a tested variant passes, the embedding comparison SHALL mark it review needed if its mean
reciprocal rank is lower than the current variant's or its trap rate is higher, and SHALL name each
such measure with both values.

#### Scenario: Pass with a higher trap rate

- **WHEN** a tested variant passes with a trap rate of 3/16 and the current variant's is 1/16
- **THEN** it is reported as passing, review needed, with trap rate 3/16 against 1/16

### Requirement: Report the time to embed a question

The embedding comparison SHALL report, for each model, the mean time to embed one question, measured
over every question it embeds, one question per call.

#### Scenario: Time reported

- **WHEN** the comparison scores a model
- **THEN** its report and the comparison table give the mean time to embed a question, in milliseconds

## MODIFIED Requirements

### Requirement: Record what was compared

The embedding comparison's output SHALL begin with what it measured: each model's name and digest,
the prefixes used, how each variant embeds a chunk's heading, each variant's role, whether
status-aware ranking is on, the index's chunk count and recorded settings, and the golden set's path
and SHA-256. Paths SHALL be recorded relative to the repository, or starting with `~`, as in a run
file.

#### Scenario: Header

- **WHEN** the comparison runs with `nomic-embed-text`
- **THEN** its output names `nomic-embed-text` with its digest, its role, how it embeds the heading, whether status-aware ranking is on, the chunk count and settings recorded in the index, and the golden set's SHA-256

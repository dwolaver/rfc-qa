## ADDED Requirements

### Requirement: Score with status-aware ranking on or off

Retrieval scoring SHALL accept `--status-aware` and `--no-status-aware` flags, which turn
status-aware ranking on or off for the run, with any method. Without either flag, it SHALL score
passage retrieval's default setting. Its report's first line SHALL name the method as passage
retrieval names it.

#### Scenario: Default setting scored

- **WHEN** retrieval scoring runs without either flag
- **THEN** it scores passage retrieval's default setting, as a query retrieves

#### Scenario: Turned on for hybrid

- **WHEN** retrieval scoring runs with `--method hybrid --status-aware`
- **THEN** it scores hybrid search with status-aware ranking, and its report's first line names `hybrid+status` and the fusion settings

#### Scenario: Turned off

- **WHEN** retrieval scoring runs with `--no-status-aware`
- **THEN** it scores the method alone, and its report's first line names the method without `+status`

### Requirement: Report the stale exposure

Retrieval scoring SHALL report the stale exposure: the share of `stale-trap` questions with a result
from an RFC that the index records as obsolete among their first 5 results. It SHALL show for each
`stale-trap` question whether it was exposed, and report the stale exposure beside the trap rate.

#### Scenario: Exposed to an obsolete RFC

- **WHEN** a `stale-trap` question's expected section ranks 1, and its 4th result comes from an obsolete RFC
- **THEN** that question counts towards the stale exposure, even though it doesn't count towards the trap rate

#### Scenario: Not exposed

- **WHEN** none of a `stale-trap` question's first 5 results comes from an obsolete RFC, and an obsolete result ranks 6
- **THEN** that question doesn't count towards the stale exposure

#### Scenario: Totals line

- **WHEN** 2 of 9 `stale-trap` questions are exposed
- **THEN** the totals show stale exposure 2/9 beside the trap rate

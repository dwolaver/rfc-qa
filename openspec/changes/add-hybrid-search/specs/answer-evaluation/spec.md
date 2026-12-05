## ADDED Requirements

### Requirement: Carry hand grades over to a new run

Writing a grading sheet SHALL accept an earlier, graded sheet to carry verdicts from. An entry SHALL
take the earlier sheet's verdict when the earlier sheet grades the same fact, with the same wording,
of the same question, and that question's answer is the same, word for word, as the answer the earlier
sheet graded. Every other entry SHALL be left ungraded.

#### Scenario: Unchanged answer

- **WHEN** a question's answer in the new run is the same, word for word, as its answer in the earlier sheet, and its facts haven't changed
- **THEN** each of its entries in the new sheet has the earlier verdict

#### Scenario: Changed answer

- **WHEN** a question's answer in the new run differs from its answer in the earlier sheet
- **THEN** each of its entries in the new sheet is left ungraded

#### Scenario: Question answered for the first time

- **WHEN** a question abstained in the earlier run and is answered in the new run
- **THEN** each of its entries in the new sheet is left ungraded

#### Scenario: Fact reworded

- **WHEN** a key fact's wording in the golden set differs from its wording in the earlier sheet
- **THEN** that fact's entry in the new sheet is left ungraded, and the other facts of the question keep their earlier verdicts

### Requirement: Report the grades carried over

A sheet written with grades carried over SHALL name both the run it was written for and the sheet its
verdicts came from, and the command SHALL report how many entries it carried over and how many are
left to grade. An earlier sheet with an ungraded or misspelled verdict SHALL be rejected, naming each
such entry, with no sheet written and exit status 1.

#### Scenario: Counts reported

- **WHEN** a sheet is written with 70 entries, 52 of them carried over
- **THEN** the command reports that it carried over 52 grades and that 18 entries are left to grade

#### Scenario: Earlier sheet not fully graded

- **WHEN** the earlier sheet has an entry whose verdict is empty
- **THEN** the command names that entry, writes no sheet, and exits with status 1

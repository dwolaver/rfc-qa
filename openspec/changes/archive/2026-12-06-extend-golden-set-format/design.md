# Design

## Context

See proposal.md for why. Today:

- `scripts/score_retrieval.py` reads and checks the golden set: the kinds in `KINDS`, the `Question`
  and `KeyFact` types, `MAX_KEY_FACTS = 3`, and the structure rules for each kind. The other scripts
  import them from there.
- `scripts/judge_answers.py` turns each question's `key_facts` into judge requests, sheet entries
  (identified by question ID and fact position, with the fact's wording), carried-over grades,
  reports from hand grades and comparisons. Its `JUDGE_SYSTEM_PROMPT` defines the three verdicts,
  and the judge's user message gives the fact and its RFC quote. `SHEET_HEADER` explains the verdicts
  to a person grading.
- `scripts/score_answers.py` marks a stale citation when a `stale-trap` answer cites a labelled
  obsolete section. `score_retrieval.py` already reads the index's obsolete RFCs, with
  `keyword_index.obsolete_rfcs`, for stale exposure.
- Every report lists its kinds from `KINDS`, so a new kind gets its own row wherever kinds are
  listed.

## Goals / Non-Goals

**Goals:**

- The golden set can hold up to five key facts per question and `partial` questions, and every
  script scores and grades them.
- Existing sheets and run files still work: no fact of an existing question changes position or
  wording.

**Non-Goals:**

- Writing new questions or revising existing ones. The next change does both.
- Checking the one-claim rule in code. It is a writing rule, checked when each question is reviewed.
- Changing the trap rate. It still compares labelled obsolete sections with expected sections, as
  its name and docs say.
- Changing status-aware ranking, which only recognizes RFC numbers in a question.

## Decisions

### 1. The gap is its own field, not a key fact

A `partial` question names its gap as `gap = "<phrase>"`, for example
`gap = "how QUIC resumes a session"`. The scripts make it a fact for grading, so the golden set never
holds a key fact without a section or quote.

*Alternative:* a key fact with `gap = true` and no section or quote. It would weaken every key-fact
rule with an exception, including the quote check against the index, for one kind.

### 2. Fixed wording for the gap fact, placed last

The gap fact's statement is always "The answer says the RFCs don't answer " followed by the gap, and
it comes after the key facts. One function on `Question` returns the facts to grade, key facts then
the gap fact, and `judge_answers.py` uses it wherever it uses `key_facts` today.

- Uniform wording means one set of verdict meanings covers every gap fact.
- Placing it last leaves every key fact's position unchanged, so sheet entries keep matching.
- Carried grades match by wording, as for key facts, so editing a gap phrase means grading that fact
  again, just as editing a key fact does.

*Alternative:* the author writes each gap statement. It would vary in wording, and the verdict
meanings would have to be read from each statement.

### 3. The gap verdicts go in the gap request, not the system prompt

For a gap fact, the judge's user message gives the question, the answer and the gap fact. Instead of
an RFC quote, it says what each verdict means for a gap. `JUDGE_SYSTEM_PROMPT` stays as it is, so
key facts are judged exactly as before and existing calibrations still describe them. `SHEET_HEADER`
gains a paragraph with the same gap verdicts for a person grading.

*Alternative:* add the gap meanings to the system prompt. It would change every key-fact request,
and any judge's calibration result would no longer describe what it is asked.

### 4. A gap answered from general knowledge is `contradicted`

`contradicted` means the answer answered the part the RFCs don't cover, whether or not what it says
is true. The system is meant to answer only from the passages, so an unsupported answer to the gap
is the failure this kind exists to catch. The question's outcome is then `wrong`, by the existing
outcome rule.

### 5. At most five facts, the gap included

`MAX_KEY_FACTS` becomes 5. A `partial` question may list at most four key facts, so with its gap it
has at most five facts to grade, like any other question.

### 6. `partial` is answerable everywhere

`partial` goes into `KINDS` before `out-of-corpus`. Every rule written for questions that aren't
`out-of-corpus` then covers it: retrieval scoring, citation outcomes, the cause of a miss, declining
as a miss, and `not attempted` when it isn't answered. It forbids obsolete sections and replacing
RFCs, like `direct` and `multi-section`.

### 7. Stale citations come from the index's obsolete RFCs

`score_answers.py` reads the index's obsolete RFCs once, as retrieval scoring does, and marks a
stale citation when a `stale-trap` answer cites any section of one of them. Labelled obsolete
sections are all in obsolete RFCs, so every stale citation counted today is still counted. A run file
records each question's stale citation when it is scored, so runs saved before this change keep the
values they recorded.

*Alternative:* label every obsolete section in the golden set. That's slow to write, easy to leave
incomplete, and doesn't scale to the larger set.

## Risks / Trade-offs

- [Stale-citation counts aren't comparable across this change] → The v0.4.0 baseline recorded 0/9
  under the labelled rule. The next change rescores v0.4.0 on the larger set under this rule, and
  that rescore is the reference for step 4.
- [A judge may grade gap facts differently from key facts] → No judge has passed calibration, so
  correctness comes from hand grades. The gap meanings are in the sheet header, and a later
  calibration can include gap facts.
- [Five facts make `correct` harder to reach] → The one-claim rule asks for facts a complete answer
  must contain, not supporting detail. The cap keeps the spread between questions bounded.

## Migration Plan

None. Nothing installed changes, and the golden set's existing questions are valid as they are.

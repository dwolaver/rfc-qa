# Proposal

## Why

Step 4 of the roadmap starts by growing the golden set from 40 questions to about 96, so that later
changes can be told apart from noise. Before the owner writes the new questions, the format has to
hold them. Three things in today's format stand in the way:

- **Three key facts at most.** Several facts pack two claims into one, such as "sends a SYN *with
  its initial sequence number*". They caused every disputed grade in the v0.4.0 baseline. Splitting
  them needs room that three facts don't leave.
- **No way to test a partly answerable question.** A user may ask a question that the RFCs answer
  only in part. Step 4's abstention and grounding change wants the answer to say which part it
  can't support, rather than decline everything or make that part up. No kind tests that today.
- **Stale citations count only labelled sections.** In the v0.4.0 baseline, `rfc5246-replaced`
  cited RFC 5246, which is obsolete, yet counted as no stale citation, because the question labels
  only RFC 8446 section 1.2. Labelling every obsolete section by hand doesn't scale to a set twice
  the size.

This change adjusts the format and the scripts. The next change, growing the set, writes the
questions.

## What Changes

- **Up to five key facts per question, one claim each.** An answerable question lists one to five
  key facts instead of one to three, and each fact states one claim that a complete answer must
  contain.
- **A new kind, `partial`.** The RFCs answer part of the question, and its `gap` names the part they
  don't. It has expected sections and key facts for the part they answer.
  - It is scored like any answerable question for retrieval and citations. Declining it entirely is
    a miss, as it is for any answerable question.
  - Its gap is graded as one more fact, after its key facts: `stated` when the answer says it can't
    answer that part from the RFCs, `missing` when it leaves the part out without saying so, and
    `contradicted` when it answers that part anyway. Its key facts and gap together are at most
    five.
  - Hand grading and judging both handle the gap fact. The grading sheet explains what each verdict
    means for it.
- **A stale citation is any citation of an obsolete RFC.** For a `stale-trap` question, answer
  scoring marks a stale citation when the answer cites any section of an RFC that the index records
  as obsolete, not only a labelled obsolete section. The trap rate still uses the labelled sections.
- **Docs:** how to write a question and its facts, including the one-claim rule and how to write a
  `partial` question, in `docs/evaluation.md` and the header of `eval/golden.toml`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `retrieval-evaluation`: the `partial` kind and its gap, one to five key facts with one claim
  each, and the structure checks that cover them.
- `answer-evaluation`: stale citations count any obsolete RFC; the gap fact is graded by hand and
  by the judge like a key fact, with its own meaning for each verdict.

## Impact

- **Code:** `scripts/score_retrieval.py` (the golden set's format and checks),
  `scripts/score_answers.py` (stale citations from the index's obsolete RFCs) and
  `scripts/judge_answers.py` (the gap fact on sheets, in hand grades and for the judge). Their
  tests.
- **Data:** `eval/golden.toml` changes only in its header. No question changes in this change.
- **Docs:** `docs/evaluation.md`, `ARCHITECTURE.md` (the golden set's fields and the scoring
  workflows) and `CHANGELOG.md`.
- **Scores:** retrieval scores are unchanged. Stale citations can rise for a run whose answers cite
  an unlabelled obsolete RFC: the v0.4.0 run would count 1/9 instead of 0/9. The v0.4.0 baseline
  stays as recorded, and the next change rescores v0.4.0 on the larger set.
- **Dependencies:** none.

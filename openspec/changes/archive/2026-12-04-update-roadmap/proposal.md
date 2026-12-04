# Proposal

## Why

The roadmap goes straight from retrieval (step 3) to the HTTP API (step 4). Several things need to
happen before the API exists:

- The golden set needs more questions. With about 8 per kind, a difference of one or two questions
  is noise.
- The embedding model choice has to be checked again on the larger set.
- Answers need to decline when the passages don't support them. The v0.3.0 model declined only 1 of
  the 7 out-of-corpus questions.
- How the LLM runs in the cloud is still listed as an open question, but the abstention work has to
  be tuned on that model.

The diagram also puts steps 4 to 8 on one line and makes deep evaluation a final step. In fact deep
evaluation should start once the golden set and the model are settled, and keep going from then on.

## What Changes

- **A new step 4**: a larger golden set, a repeat of the embeddings comparison, the choice of how the
  LLM runs in the cloud, and abstention and grounding, ending with a release and its baseline.
- **The later steps are renumbered**: 5 HTTP API, with a minimal slice of observability; 6 Docker;
  7 Cloud + CD; 8 Observability, the rest of it; 9 Kubernetes, marked optional.
- **Deep evaluation is no longer a numbered step.** It starts at the end of step 4 and runs alongside
  steps 5 to 9.
- **Each numbered step is on its own line** in the diagram in the README and in `docs/roadmap.md`.
- **`docs/roadmap.md`** gets a section for step 4 that explains the order of its changes. Its text on
  why deep evaluation comes last is replaced, and the cloud LLM question moves out of "Open
  questions" because step 4 now answers it. Chunk size stays an open question.
- **Step 3's change 2**, the shared retrieval entry point, is marked complete, as it has been since
  it merged.
- **`docs/evaluation.md`** names step 4, not step 6, as where the cloud model is chosen.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. The `documentation` spec requires the README to show the roadmap's steps but doesn't say what
they are, so no requirement changes. The change sets `skip_specs: true`.

## Impact

- **Documentation:** `README.md`, `docs/roadmap.md`, `docs/evaluation.md` and `CHANGELOG.md`.
- **Code, dependencies and CI:** none.
- **Step 3's plan is unchanged.** Its remaining changes still use `nomic-embed-text`. If the repeated
  comparison in step 4 picks a different model, switching to it is a later change.

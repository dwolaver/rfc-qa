# Tasks

## 1. Roadmap diagram

- [x] 1.1 Replace the diagram in `README.md` and in `docs/roadmap.md` with the same new one: steps 0
  to 3 as they are; 4 "Larger golden set, cloud LLM choice, abstention and grounding"; 5 "HTTP API,
  with minimal observability"; 6 "Docker"; 7 "Cloud + CD"; 8 "Observability"; 9 "Kubernetes
  (optional)". Put each numbered step on its own line, joined by `|`. Show deep evaluation as a
  bracket from the end of step 4 to step 9, not as a numbered step. Use plain ASCII only. Verify that
  `diff` of the two code blocks shows they are identical, and that no line holds two numbered steps.

## 2. Roadmap document

- [x] 2.1 In `docs/roadmap.md`, replace "Deep evaluation stays last because it is open-ended" with
  why it starts after step 4 and continues from then on: the larger golden set and the tuned model
  give it something stable to measure. Verify by reading the section under the diagram.
- [x] 2.2 Add a "Step 4" section after the step 3 section, listing its changes in order: grow the
  golden set (the owner writes the questions, with more out-of-corpus questions); repeat the
  embeddings comparison on the larger set; choose how the LLM runs in the cloud (a GPU node, a small
  CPU model or a hosted API); abstention and grounding, tuned on the chosen model; a release and its
  baseline. Give the reason for each change's position. Verify that each item names what it depends
  on.
- [x] 2.3 Remove the cloud LLM item from "Open questions" and keep the chunk size item. Verify that
  `grep -n "How the LLM runs" docs/roadmap.md` finds the text only in the step 4 section.
- [x] 2.4 Mark step 3's change 2, the shared retrieval entry point, as complete, since PR #37
  merged it. Verify that `grep -n "entry point\*\* (complete)" docs/roadmap.md` finds it.

## 3. Other references and changelog

- [x] 3.1 In `docs/evaluation.md`, change "the cloud model chosen for step 6" to step 4. Verify that
  `grep -rn "step 6" README.md docs/` returns nothing that refers to the cloud model.
- [x] 3.2 Add a `CHANGELOG.md` entry under [Unreleased] → Changed: the roadmap adds a step before the
  HTTP API for a larger golden set, a repeated embeddings comparison, the cloud model choice and
  abstention; deep evaluation runs from the end of that step onward; Kubernetes is optional. Verify
  that the entry sits under the existing Changed heading.
- [x] 3.3 Run the test suite and the docs checks (`pytest` and `pre-commit run --all-files`) and
  verify that they pass, including the documentation test that checks the README's links.

## Workflow follow-up

- After apply, the repository owner reviews the change and CI runs on the pull request. Any changes
  are made before archive, in this change.
- Archive the change on the same branch as the last step, which completes it.
- The repository owner then merges once CI passes, so that the docs and the archive land as one
  commit on `main`.

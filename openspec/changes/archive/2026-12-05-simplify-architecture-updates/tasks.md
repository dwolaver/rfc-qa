# Tasks

## 1. Remove the script

- [x] 1.1 Delete `scripts/update_architecture.py` and `tests/scripts/test_update_architecture.py`,
  and remove `tests/scripts/` support files only if nothing else uses them. Verify that the full test
  suite passes and that `grep -rn update_architecture --exclude-dir=.git --exclude-dir=archive .`
  finds only the documents that groups 3 to 5 update.

## 2. Turn the skill into the release check

- [x] 2.1 In `.claude/skills/update-architecture/SKILL.md`, remove the `model` field, the model check
  in step 1 and the model-switch mode, and update the description so it no longer mentions the script
  (design Decision 2). Keep `disable-model-invocation: true`. Verify that `grep -n
  "MODEL_MISMATCH\|claude-opus\|model switch\|update_architecture.py"` finds nothing in the file.
- [x] 2.2 Rewrite step 2: read the release from the check line, use its tag as the starting point
  when it exists, otherwise check every section and report that there was no starting point. Change
  the structure in section 4 and the write step in section 7 to end with `Checked against the code
  for release <release>.`, and drop the request for the current commit. Verify by reading the steps
  in order that they match "Check the file for drift at each release" and "Record the release the
  file was checked for" in the delta spec.
- [x] 2.3 Add a short note near the top that sections 4 and 5 also govern edits to `ARCHITECTURE.md`
  made in a change, including the rule that a Source link to an open change's design is repointed at
  archive. Verify that the key-decision rules in section 5 say "an edit" rather than "the generator"
  where they apply to both.

## 3. Ask for the update in every change

- [x] 3.1 Add the tasks rule to `openspec/config.yaml`, after the CHANGELOG rule: a tracked task that
  updates `ARCHITECTURE.md` when the change affects a workflow, a diagram step, a public or internal
  interface, a configuration field or a key decision, following the skill's sections 4 and 5, may add
  `New` rows and set `Review needed` but never `Current` or `Last reviewed`, states when the change has
  no effect on the file, and has the Workflow follow-up's archive step repoint Source links to the
  archived design. Verify that `openspec instructions tasks --change simplify-architecture-updates
  --json` shows the new rule.

## 4. Update ARCHITECTURE.md (this change's own update)

- [x] 4.1 Remove what describes the script: the mention in the Overview, the "Regenerating
  ARCHITECTURE.md" workflow, its command-line row in Public interfaces and its section in Internal
  interfaces. Verify that `update_architecture` appears in the file only in the key decision of 4.2.
- [x] 4.2 Set the key decision on `scripts/update_architecture.py` to `Superseded`, with a link to
  `openspec/changes/simplify-architecture-updates/design.md`, and keep the rest of the row unchanged.
  If this change makes a decision worth a row, such as updating the file in each change with a drift
  check at release, add it with status `New` and `-` for Last reviewed, linking the same design.
  Verify that `pytest tests/test_docs.py` passes.
- [x] 4.3 Replace the last line with `Checked against the code for release v0.3.0.` Verify that it is
  the last line, after the horizontal rule.

## 5. Documents

- [x] 5.1 Rewrite step 2 and the "Updating ARCHITECTURE.md" section of `docs/releasing.md` as the drift
  check: run `/update-architecture v0.4.0` in Claude Code on the release branch, review the diff and
  the report, and commit them. Say that the file is kept current in each change, so a large diff is a
  sign that a change missed its update. Rename the section to fit, and update the links to it from
  step 2 and the README. Verify that `pytest tests/test_docs.py` passes.
- [x] 5.2 Replace the README's "A pinned model for the architecture document" highlight with one about
  keeping the file current in each change, with a drift check at release. In
  `docs/how-it-was-built.md`, keep the account of the pin and add why it was reversed: model IDs change
  too often for a pin to last, and updating the file with the code keeps it closer to the code and
  reviewed alongside it. Verify that `pytest tests/test_docs.py` passes.
- [x] 5.3 Change the Purpose of `openspec/specs/architecture-docs/spec.md` so it no longer mentions a
  pinned model: the file describes the code, is kept current by each change, and is checked for drift
  at each release. Verify with `openspec validate --specs --strict`.
- [x] 5.4 Add `CHANGELOG.md` entries under [Unreleased], for contributors. Under Changed:
  `ARCHITECTURE.md` is updated in each change, and the release step checks it for drift with any
  model. Under Removed: `scripts/update_architecture.py` and the pinned model. Verify that the entries
  sit under the existing headings.

## 6. Final checks

- [x] 6.1 Run the full test suite, pre-commit and `openspec validate simplify-architecture-updates
  --strict`, and verify that they pass.

## Workflow follow-up

- Open a pull request from `simplify-architecture-updates`. The `test`, `quality` and `secrets`
  checks must pass, and `archive-check` is expected to fail until the archive.
- The repository owner reviews the code, and CI runs on the pull request. Any changes are made in
  this change, before the archive.
- Archive the change on the same branch as the last step, which completes it. In the same commit,
  repoint the Source links in `ARCHITECTURE.md` from `openspec/changes/simplify-architecture-updates/`
  to the archived path, and check that `pytest tests/test_docs.py` passes.
- The repository owner then merges once CI still passes, so that the code, the specs and the archive
  land as one commit on `main`.

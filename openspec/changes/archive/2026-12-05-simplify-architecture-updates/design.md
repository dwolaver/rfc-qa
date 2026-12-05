# Design

## Context

See proposal.md for why. Today:

- `scripts/update_architecture.py RELEASE` refuses to start if `ARCHITECTURE.md` is dirty. It runs
  the `update-architecture` skill in headless Claude Code, reads `modelUsage` from the result, and
  keeps the file only if `claude-opus-5-5` did the main work. Otherwise it restores the file.
  `tests/scripts/test_update_architecture.py` covers it.
- `.claude/skills/update-architecture/SKILL.md` has `model: claude-opus-5-5`. It stops with
  `MODEL_MISMATCH` on any other model, and has three modes: create, update from a starting point, and
  model switch, which regenerates everything except the key decisions. Its sections 4 (structure) and
  5 (key-decision rules) are the only written rules for the file's content.
- The file ends with `Generated from commit 1816e7e by claude-opus-5-5, for release v0.3.0.`
- Tags `v0.1.0` to `v0.3.0` exist.
- `tests/test_docs.py` checks every relative link in each root `*.md`, `ARCHITECTURE.md` included.
- `openspec/config.yaml` already has a `tasks` rule that adds a tracked CHANGELOG task to every
  change.

## Goals / Non-Goals

**Goals:**
- The file stays close to the code between releases, so that the release check finds little.
- The owner's review of key decisions is unchanged: only the owner sets `Current` and
  `Last reviewed`.
- One home for the rules on what the file contains, used by changes and by the release check.

**Non-Goals:**
- A CI check that the file changed when the code did. Most code changes don't affect the file, so it
  would need an exception label on most pull requests.
- Changing the file's structure or its existing content, other than the check line and the
  superseded decision.

## Decisions

### 1. Expect the update in every change, through a tasks rule

A rule in `openspec/config.yaml`, next to the CHANGELOG rule, adds a tracked task to every change:
update `ARCHITECTURE.md` when the change affects anything it describes, following the skill's
structure and key-decision rules, or state that it has no effect. The archive step in the Workflow
follow-up section repoints any Source link to the change's design.

The task is always present, so a reviewer can see that the question was asked. A task that could be
left out would look the same whether the change had no effect or the update was forgotten.

*Alternatives:* allow updates without asking for them, which leaves the release step doing most of
the work, as now. A CI check that fails when code changes without the file, which is noisy for the
reason in Non-Goals.

### 2. Keep the skill as the release check, without the pin

The skill keeps its name, its structure (section 4), its key-decision rules (section 5) and its
verification (section 6). It loses the `model` field, the model check in step 1 and the model-switch
mode. Step 2 becomes: read the release in the check line, and if its tag exists, use
`git diff --stat` and `git log --oneline` from it to decide what to look at first. Otherwise, check
every section with no starting point. The verification in section 6 runs every time, as now.

The check edits the file in place, and its diff in the release pull request is the drift report,
with the skill's reply listing what it corrected and the questions for the owner. A short note at the
top of the skill says that sections 4 and 5 also govern edits made in a change, so the rules have
one home. `disable-model-invocation: true` stays, so the skill runs only when invoked.

*Alternatives:* a report-only check that fails the release when it finds drift. It would need a
second pass to fix what it found, and the fix is usually small. Renaming the skill to
`check-architecture`, which reads better but changes links in the docs for little gain.

### 3. Record only the release in the check line

The last line becomes `Checked against the code for release v0.4.0.` A commit is wrong as soon as a
change edits the file, and a model no longer matters. The release tag is enough of a starting point.
This change rewrites the current line as `Checked against the code for release v0.3.0.`, which is
true, because v0.3.0's run checked the whole file.

*Alternative:* drop the line. That loses the starting point for the next check, and the record of
when the file was last checked.

### 4. Changes record their own key decisions, and the archive repoints the link

A change whose design makes a key decision adds the row in its own pull request, with status `New`,
`-` for Last reviewed, and a Source link to `openspec/changes/<name>/design.md`. The archive step,
which runs on the same branch before merge, rewrites that link to the archived path. If the step is
forgotten, `test_links_resolve` fails on the archive commit, so the broken link can't reach `main`.

*Alternative:* leave new decisions to the release check, which then reconstructs reasons from
archived designs weeks later.

### 5. Supersede the pinned-model decision, and keep the history

The key decision on `scripts/update_architecture.py` is set to `Superseded`, with a link to this
change. Following decision 4, the link points at this change's design and is repointed at archive.
`docs/how-it-was-built.md` keeps the account of the pin and adds why it was reversed. The README's
highlight about the pinned model is replaced with one about keeping the file current in each change,
with a release drift check.

## Risks / Trade-offs

- [A change states "no effect" when it has one] → The release check finds the drift. The owner's
  review of the task's statement is the first line of defence.
- [Different models write the file differently, so its style drifts] → The structure and rules in
  the skill constrain it, and every edit is reviewed in a pull request.
- [Two open changes edit the same section] → An ordinary merge conflict, resolved like one in any
  other document.
- [The main spec's Purpose still mentions a pinned model] → Purpose isn't changed by a delta, so a
  task edits `openspec/specs/architecture-docs/spec.md` directly.
- [`tests/test_docs.py` uses "Updating ARCHITECTURE.md" as an anchor example] → It tests only how
  a heading becomes an anchor, not that the section exists, so renaming the section doesn't break it.

## Migration Plan

Nothing to migrate for users. This change rewrites the check line, so the v0.4.0 release runs the new
check directly. Rolling back means restoring the script and its tests from git and the skill's pin.

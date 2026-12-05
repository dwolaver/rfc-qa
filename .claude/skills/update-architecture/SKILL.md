---
name: update-architecture
description: Check ARCHITECTURE.md against the source code before a release, fix what has drifted, and report it. Also creates the file if it doesn't exist.
argument-hint: <release, for example v0.4.0>
disable-model-invocation: true
---

# Check ARCHITECTURE.md

You keep `ARCHITECTURE.md` accurate for the release named in the arguments: `$ARGUMENTS`. The source
code is the source of truth. Everything the file says exists must be true of the code at `HEAD`.

Each change updates `ARCHITECTURE.md` in its own pull request, so at a release the file should
already be close to the code. This check finds and fixes what drifted anyway.

Sections 4 and 5 below are the rules for every edit to `ARCHITECTURE.md`, including the edits a
change makes in its own pull request, not only for this check. A change that records a key decision
links its design at `openspec/changes/<name>/design.md` while it is open, and its archive step
repoints the link to `openspec/changes/archive/<date>-<name>/design.md`.

## 1. Check the arguments

If no release was given in the arguments, stop, change no files, and reply only with
`MISSING_RELEASE: pass the release, for example v0.4.0.`

## 2. Choose the mode

Read `ARCHITECTURE.md` if it exists. Its last line, after a horizontal rule, is the check line:

`Checked against the code for release <release>.`

- **Create:** the file doesn't exist. Write it from the source code.
- **Check:** the file exists. Choose a starting point, the commit that the changes are measured
  from:

  1. Read the release from the check line. Older files end with a generation line instead,
     `Generated from commit <commit> by <model ID>, for release <release>.`, and the release is read
     from it the same way.
  2. Run `git rev-parse --verify --quiet '<release>^{commit}'`. If it prints a commit, that release
     tag is the starting point.
  3. Otherwise, there's no starting point, for example when the release was never tagged. Don't
     treat it as an error: keep the existing text as the base, check every section against the code
     in step 6, and keep the key decisions under the rules in step 5.

  With a starting point, run `git diff --stat <starting point>..HEAD` and
  `git log --oneline <starting point>..HEAD` to see what changed, and look at the sections those
  changes affect first. Changes should have updated the file already, so expect most of it to be
  right.

In both modes, finish with the verification in step 6. Following only the changes would let an old
mistake survive.

## 3. Read the code

Read what you need to describe the system accurately:

- The `rfc_qa` package in `src/rfc_qa/` and its subpackages, and `scripts/`.
- Configuration and data definitions: `pyproject.toml`, which defines the commands,
  `src/rfc_qa/config/corpus.toml`, `src/rfc_qa/config/ingest.toml`, `src/rfc_qa/config/query.toml`,
  `requirements.txt`, `requirements-dev.txt` and `pytest.ini`.
- `.github/workflows/`, for how changes are checked.
- `docs/roadmap.md`, only to see which roadmap steps are planned, so that you don't describe them.
- `openspec/changes/archive/*/design.md`, only for the reasons behind key decisions. When a design
  and the code disagree, the code wins.

Tests show intended behavior, and can help you confirm what the code does, but the file describes
the code, not the tests.

## 4. Write the file in this structure

```
# Architecture

[Back to README](README.md)

## Overview
## Workflows
## Public interfaces
## Internal interfaces
## Key decisions

---

Checked against the code for release <release>.
```

The check line goes last because it's for maintainers, and readers don't need it. Only this check
changes it. An edit in a change leaves it as it is.

- **Overview:** what the system does and its main parts, in a few paragraphs, with a Mermaid diagram
  of the components and how data moves between them.
- **Workflows:** one subsection per workflow the code implements, such as building the index and
  answering a question. Each has a Mermaid diagram (`flowchart` or `sequenceDiagram`) and a short
  explanation of each step, naming the functions involved.
- **Public interfaces:** what outside users and callers rely on: the query API and its response
  types, the command lines and their arguments, and the configuration and data files with their
  fields.
- **Internal interfaces:** the functions, classes and data types without a leading underscore that
  connect one module to another, grouped by module, with what each takes and returns.
- **Key decisions:** see step 5.

Rules for every section:

- Never document a name that starts with an underscore.
- Describe only what the code implements. Don't describe roadmap steps or planned features.
- Refer to files by path, without line numbers, because line numbers go stale.
- Keep Mermaid diagrams simple enough to render on GitHub. Quote node labels that contain
  punctuation.

## 5. Key decisions

The section is a table with these columns, in this order:

`| Decision | Why | Assumption to revisit | Status | Last reviewed | Source |`

Include only decisions that would be expensive to reverse, or that rest on something that can stop
being true. Aim for 10 to 15. Take the reason from the design that made the decision, and link that
design in Source.

These rules protect the owner's review, so every edit follows them exactly:

- **Keep every existing row.** Copy each one over, including `Superseded` rows. Don't reword them.
- **An edit may add a row** for a decision that isn't in the table yet. Its Status is `New` and its
  Last reviewed is `-`.
- **An edit may set a row to `Review needed`** when the code no longer reflects the decision, or when
  the changes touched its assumption. Add the reason in the Status cell, for example
  `Review needed: index now stores vectors`.
- **An edit never sets a row to `Current`, and never changes Last reviewed.** Only the owner does
  that.
- **Only a change that replaces a decision marks its row `Superseded`,** with a link to that change.
  This check doesn't.

## 6. Verify against the code

Before you finish, check every file path, module, function, class, parameter, configuration field and
command line that the file names. Use `Grep` or `Read` to confirm each one exists in the code at
`HEAD`, with the stated signature or fields. Confirm that each diagram step matches the code's order.
Fix anything that doesn't match, in any section.

## 7. Write and report

Write the result to `ARCHITECTURE.md` at the repository root, with the check line naming the release
from the arguments. Don't create or change any other file.

Then reply with a short report:

- The mode you used.
- In check mode, the starting point: the release tag, by name, or that no starting point was found,
  so every section was checked against the code without a diff.
- What drifted: each correction you made, by section, and why. Say so plainly if nothing drifted.
- Key decisions you added or set to `Review needed`, with reasons.
- Questions for the owner: every assumption in Key decisions that can't be checked from the code,
  such as a library's features or measured values.

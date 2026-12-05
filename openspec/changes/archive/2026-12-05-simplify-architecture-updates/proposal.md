# Proposal

## Why

`ARCHITECTURE.md` is changed only at release, by one pinned model, through a script that rejects
any other model's result. Model IDs change every few months, and each change of the pin forces a
full regeneration and a careful review. In practice the pin costs more than it protects. Because
the file is updated only at release, it is also out of date between releases, and its changes are
reviewed apart from the code that caused them.

## What Changes

- **ARCHITECTURE.md is updated in each change, like the other documents.** A change that affects
  anything the file describes, such as a workflow, a diagram step, an interface, a configuration
  field or a key decision, updates it in the same pull request. A new rule in
  `openspec/config.yaml` puts a tracked task for this in every change's tasks. When a change has no
  effect on the file, the task says so.
- **Key decisions are recorded by the change that makes them.** A change may add a decision with
  status `New` and set one to `Review needed`, linking its own design. The archive step repoints
  that link to the archived design. Only the repository owner sets `Current` or `Last reviewed`, as
  before.
- **The release step becomes a drift check.** The `update-architecture` skill still runs on the
  release branch. It checks every claim in the file against the code, fixes what has drifted, and
  reports it. A small diff means the file stayed current.
- **No pinned model.** The skill runs on whatever model the session uses. **Removed:**
  `scripts/update_architecture.py` and its tests, the skill's `model` field and model check, and its
  model-switch mode.
- **The generation line records only the release.** It no longer names a commit or a model, because
  people edit the file between releases. It reads `Checked against the code for release v0.4.0.`
- **The pinned-model key decision is superseded.** Its row stays in the table, marked
  `Superseded`, with a link to this change.
- **The documents follow:** the release procedure, the README's account of how the project was
  built, and the full account, which keeps the original reasoning and adds why it was reversed.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `architecture-docs`: the file is kept current by each change, and checked for drift at release.
  The requirements for the pinned model, the script and the model switch are removed. The generation
  line changes, and the key-decision rules apply to every edit, not only to the generator.
- `documentation`: the release procedure's first step checks `ARCHITECTURE.md` for drift instead of
  regenerating it.

## Impact

- **Removed code:**
  - `scripts/update_architecture.py`
  - `tests/scripts/test_update_architecture.py`
- **Changed:**
  - `.claude/skills/update-architecture/SKILL.md`
  - `openspec/config.yaml`, a new rule for tasks
  - `ARCHITECTURE.md`, the generation line and the superseded key decision
- **Dependencies:** none.
- **Users:** none. Contributors update `ARCHITECTURE.md` in their changes, and releases no longer
  need a particular model.
- **Documentation:**
  - `docs/releasing.md`
  - `README.md` and `docs/how-it-was-built.md`
  - `CHANGELOG.md`

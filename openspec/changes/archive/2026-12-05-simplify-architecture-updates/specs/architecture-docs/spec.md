## ADDED Requirements

### Requirement: Keep the file current in each change

A change that affects anything `ARCHITECTURE.md` describes, such as a workflow, a diagram step, a
public or internal interface, a configuration field or a key decision, SHALL update the file in the
same pull request. Every change's tasks SHALL include a tracked task for this, which states that the
change has no effect on the file when that is so.

#### Scenario: Change adds a command-line option

- **WHEN** a change adds an option to a command that the file documents
- **THEN** the same pull request updates the file's public interfaces to include it

#### Scenario: Change with no effect on the file

- **WHEN** a change touches nothing the file describes, such as a fix to a test
- **THEN** its tasks still include the task, stating that the file needs no update

### Requirement: Check the file for drift at each release

Before each release, the skill SHALL check every file, function, parameter, configuration field and
diagram step that `ARCHITECTURE.md` names against the code at `HEAD`, correct what doesn't match in
any section, and report what it corrected. It SHALL use the changes since the release named in the
check line, when that tag exists, to find what to look at first. Any model MAY run it.

#### Scenario: File stayed current

- **WHEN** every change since the last release updated the file
- **THEN** the check reports no drift, and the only change to the file is its check line

#### Scenario: Stale claim

- **WHEN** the file names a function that no longer exists
- **THEN** the check corrects that section and reports the correction

#### Scenario: Release tag missing

- **WHEN** the release named in the check line has no tag
- **THEN** the check verifies every section against the code and reports that no starting point was found

#### Scenario: Any model

- **WHEN** the session runs on a model other than the one that last checked the file
- **THEN** the check runs as usual, with no full regeneration

### Requirement: Record the release the file was checked for

The file SHALL end with a check line, after a horizontal rule, naming the release it was last checked
against the code for. The line SHALL NOT name a commit or a model. Nothing SHALL follow it.

#### Scenario: Check line after a release check

- **WHEN** the release check runs for v0.4.0
- **THEN** the file's last line reads `Checked against the code for release v0.4.0.`

#### Scenario: Edit in a change

- **WHEN** a change updates the file between releases
- **THEN** the check line is left unchanged

### Requirement: Point key decisions at the archived design

When a change adds or updates a key decision whose source is the change's own design, the Source link
SHALL point to the design at its active path while the change is open. The change's archive step SHALL
repoint the link to the archived design, so that no link in the file is broken after the archive.

#### Scenario: Change archived

- **WHEN** a change that added a key decision linking `openspec/changes/<name>/design.md` is archived
- **THEN** the link points to `openspec/changes/archive/<date>-<name>/design.md` in the same commit as the archive

## MODIFIED Requirements

### Requirement: Keep reviewed key decisions

The key decisions section SHALL give each decision its reason, the assumption that would change it,
its status, the release it was last reviewed at, and its source. Any edit, by a change or by the
release check, MAY add a decision with status `New`, or set an existing decision to `Review needed`
with a reason. Only the repository owner SHALL set a decision to `Current` or change when it was last
reviewed. Each release check SHALL list the assumptions it can't check from the code.

#### Scenario: Assumption touched by a release

- **WHEN** code changes since the last release affect what a `Current` decision assumes, and no change marked it
- **THEN** the release check sets it to `Review needed`, with the reason, and leaves `Last reviewed` unchanged

#### Scenario: Assumption touched by a change

- **WHEN** a change affects what a `Current` decision assumes
- **THEN** the change sets it to `Review needed`, with the reason, and leaves `Last reviewed` unchanged

#### Scenario: New decision

- **WHEN** a change or the release check records a decision that isn't in the section yet
- **THEN** it has status `New` and no `Last reviewed` value

#### Scenario: Assumption outside the code

- **WHEN** a decision rests on something outside the code, such as a library's features
- **THEN** the release check lists it as a question for the owner, without changing its status

### Requirement: Preserve key decisions across regeneration

Every edit to the file, including regenerating a section, SHALL keep the existing key decisions,
including their review notes and any `Superseded` rows. A decision overturned by a change SHALL stay
in the section as `Superseded`, with a link to the change that replaced it.

#### Scenario: Full regeneration

- **WHEN** the rest of the file is regenerated from scratch
- **THEN** every existing key decision row is carried over, with only status changes this requirement and the previous one allow

#### Scenario: Decision overturned

- **WHEN** a change replaces the approach a key decision describes
- **THEN** the change sets that row to `Superseded`, with a link to the change, and keeps the row

## REMOVED Requirements

### Requirement: Update the file from a starting point

**Reason**: The file is updated in each change, so the release step no longer rebuilds it from the
changes since a starting point.

**Migration**: Replaced by "Check the file for drift at each release", which still uses the previous
release tag to know where to look first and always checks the whole file.

### Requirement: Record what produced the file

**Reason**: People edit the file between releases, so a single commit and model no longer describe
what produced it.

**Migration**: Replaced by "Record the release the file was checked for". This change rewrites the
existing generation line as a check line for v0.3.0.

### Requirement: Pin the model by its full ID

**Reason**: Model IDs change every few months, and each change of the pin forced a full regeneration.
The pin cost more than it protected.

**Migration**: The skill has no `model` field and no model check. It runs on the session's model.

### Requirement: Accept only results from the pinned model

**Reason**: With no pinned model, there is nothing for a script to enforce.

**Migration**: Run the `update-architecture` skill directly on the release branch, and review its
diff and report in the release pull request.

### Requirement: Protect work outside the run

**Reason**: The protections belonged to the script, which is removed. The release check runs in an
ordinary session, where its edits are reviewed like any other.

**Migration**: None needed. Commit or stash edits to `ARCHITECTURE.md` before the check, as for any
edit.

### Requirement: Validate a model switch more thoroughly

**Reason**: Without a pinned model, a model switch is no longer an event that needs a separate mode.

**Migration**: Every release check verifies the whole file against the code, whichever model runs it.

### Requirement: Explain why the script exists

**Reason**: The script is removed.

**Migration**: The account of why the script existed, and why it was removed, is kept in
`docs/how-it-was-built.md`.

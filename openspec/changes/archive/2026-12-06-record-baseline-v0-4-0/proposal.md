# Proposal

## Why

Step 3 of the roadmap replaced keyword search with vector search and added status-aware ranking. Its
changes measured retrieval and citations as they went, but not answer correctness. The only
correctness score is still v0.3.0's: 4 of 33 answers state every key fact. This is step 3's last
change. It records the v0.4.0 baseline, so that step 4, which changes the golden set and the model,
has a fixed starting point, and so that the baseline shows what step 3 changed since v0.3.0.

Correctness comes from the repository owner's hand grades of all 88 key facts. No local judge passed
calibration. Few of the v0.3.0 hand grades can be carried over, because few answers are the same:
in the baseline run, 2 of the 33 answerable answers match the graded run's word for word, so
`sheet --from` carries 6 of the 88 facts. The repository owner chose to grade the other 82, rather
than leave correctness to step 4, which changes the model too.

The baseline runs on the `v0.4.0` tag, as v0.3.0's did, so that `git checkout v0.4.0` reproduces
it. The release itself follows [Releasing](../../../../docs/releasing.md) and isn't part of this change.

## What Changes

- **The baseline run:** an answer run and retrieval scores from a clean worktree of the `v0.4.0`
  tag, with the default retrieval (`vector+status`) and `llama3.2`. The run file is committed in
  `eval/baselines/v0.4.0/`.
- **The grading sheet:** a sheet for the baseline run, made with `sheet --from` the calibration
  grades, graded by hand by the repository owner and committed beside the run.
- **The baseline report:** a "v0.4.0" section in `docs/baselines.md`, above the v0.3.0 section,
  which stays unchanged. As well as what v0.3.0's section records, it:
  - names the retrieval method and the embedding model with its digest;
  - reports stale exposure beside the trap rate;
  - compares its totals with v0.3.0's in a short table, and says what step 3 changed.
- **Documentation:** `docs/roadmap.md` and the README show step 3 as complete, and `CHANGELOG.md`
  gets an entry.

Out of scope: any change to the code, the golden set or the model; a judge for correctness; and the
v0.4.0 release, which comes first, on its own branch.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `evaluation-baselines`: a baseline records its retrieval method and embedding model with its
  digest, and each baseline after the first compares its totals with the previous baseline's.

## Impact

- **Code:** none. The scripts already report everything the baseline needs, and the index records
  the embedding model and its digest.
- **Data:** a new `eval/baselines/v0.4.0/` with the run file and its grading sheet. Their recorded
  paths name no home directory.
- **Docs:** `docs/baselines.md`, `docs/roadmap.md`, `README.md` and `CHANGELOG.md`.
- **Dependencies:** none. Making the baseline needs Ollama with `llama3.2` (`a80c4f17acd5`) and
  `nomic-embed-text` (`0a109f422b47`) locally, and an index built at the tag. CI doesn't run it.
- **Prerequisite:** the `v0.4.0` tag. The release branch, its `ARCHITECTURE.md` drift check and its
  pull request come first, and this branch is rebased onto `main` after they merge.

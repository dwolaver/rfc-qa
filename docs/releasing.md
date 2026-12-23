# Releasing

[Back to README](../README.md)

A release upgrades the dependency lock, checks `ARCHITECTURE.md` for drift, updates the changelog,
sets the version, and goes through a pull request like any other change. The tag and the GitHub
release come after the merge. The steps below use `v0.2.0` as the example version.

## Steps

1. **Start a release branch** from an up-to-date `main`:

   ```
   git checkout main && git pull
   git checkout -b release/v0.2.0
   ```

2. **Upgrade the dependency lock** with [uv](https://docs.astral.sh/uv/), then install it and run
   the tests, in the virtual environment:

   ```
   uv pip compile pyproject.toml --extra api --universal --python-version 3.12 --no-annotate \
     --custom-compile-command "see CONTRIBUTING.md" -o requirements.txt --upgrade
   pip install -r requirements-dev.txt
   RFC_QA_INSTALL_TESTS=1 pytest
   ```

   If an upgrade breaks the tests, hold that package back, to upgrade in a change of its own: run
   the first command again with `--upgrade-package 'NAME==OLD_VERSION'` in place of `--upgrade`,
   then install and test again. Review the diff and commit the lock to the release branch.

3. **Check `ARCHITECTURE.md` for drift**, as described in [Checking
   ARCHITECTURE.md](#checking-architecturemd) below. In Claude Code, on the release branch, run:

   ```
   /update-architecture v0.2.0
   ```

   Review its report and the diff, and commit the result to the release branch. The update doesn't
   need a pull request of its own: it merges to `main` with the changelog and the version, in the
   release pull request.

4. **Turn `[Unreleased]` into the release** in [`CHANGELOG.md`](../CHANGELOG.md):
   - rename the `## [Unreleased]` heading to `## [0.2.0] - <today's date>`, in `YYYY-MM-DD` form;
   - add a new, empty `## [Unreleased]` above it;
   - at the bottom, point the `[Unreleased]` link at `v0.2.0...HEAD`, and add a `[0.2.0]` link
     comparing the previous tag with `v0.2.0`.

5. **Set the version** in `pyproject.toml`: `version = "0.2.0"`. The wheel name in
   [Installing](usage.md#installing) follows it.

6. **Open a pull request** from the release branch. It doesn't change an OpenSpec change, so
   `archive-check` passes, and the other checks have to pass as for any change. The owner reviews
   and merges it.

7. **Tag the merge on `main`**, after the merge:

   ```
   git checkout main && git pull
   git tag v0.2.0
   git push origin v0.2.0
   ```

   Pushing the tag starts the deploy to Cloud Run, which waits for the owner's approval in the
   `release` environment: open the run under the repository's **Actions** tab and approve it. Only
   the owner can push a `v*` tag, and only a tag on `main` is deployed. The deploy proves the image
   on the smoke service, checks the public service's new revision before it takes any traffic, and
   leaves the services as they were when any check fails, as [Cloud Run](cloud-run.md#a-release)
   describes. Then check the guards from your own address, as
   [Checking the guards](cloud-run.md#checking-the-guards-from-your-address) says.

   A release candidate tag, such as `v0.8.0-rc.1`, deploys the same way, to try a deploy before the
   release. It gets no GitHub release and no changelog section.

8. **Publish the GitHub release**, with the version's changelog section as its notes. v0.1.0 was
   published as a pre-release, and `--prerelease` keeps that while the version is below 1.0:

   ```
   awk '/^## \[0\.2\.0\]/{on=1; next} /^## \[/{on=0} on' CHANGELOG.md > notes.md
   gh release create v0.2.0 --title v0.2.0 --notes-file notes.md --prerelease
   rm notes.md
   ```

## Checking ARCHITECTURE.md

`ARCHITECTURE.md` describes the code, and each change keeps it current: a change that affects
anything the file describes updates it in the same pull request, like the other documents. Before a
release, the `update-architecture` skill checks the whole file against the code on the release
branch, fixes what has drifted, and ends the file with `Checked against the code for release
v0.2.0.` Any model can run it:

```
/update-architecture v0.2.0
```

[The skill](../.claude/skills/update-architecture/SKILL.md) starts from the changes since the
previous release's tag, then checks every file, function, parameter and diagram step the file names.
It reports what drifted, the key decisions it added or flagged for review, and the assumptions it
can't check from the code. A large diff is a sign that a change missed its update.

The skill also holds the rules for every edit to the file, including those in a change. Only the
repository owner marks a key decision as reviewed.

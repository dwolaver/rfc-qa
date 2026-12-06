# Tasks

## 1. Roadmap diagram

- [x] 1.1 Replace the diagram in `docs/roadmap.md` and in `README.md` with the same new one: steps 0
  to 5 as they are; 6 "Web UI"; 7 "Docker"; 8 "Cloud + CD"; 9 "Observability"; 10 "Kubernetes
  (optional)". Keep each numbered step on its own line, joined by `|`, and the deep-evaluation
  bracket from step 5 to step 10, with its label unchanged. Use plain ASCII only. Verify that `diff`
  of the two code blocks shows they are identical.

## 2. Roadmap document

- [x] 2.1 In `docs/roadmap.md`'s step 4 section, change change 3 to choose between a small CPU model
  and a hosted API, say a GPU node is ruled out by cost, and say the choice has to run on both cloud
  providers. Verify that `grep -n "GPU" docs/roadmap.md` finds only the sentence ruling it out.
- [x] 2.2 Add a section for the later steps, after step 4's, that says what each adds and why it
  sits where it does:
  - step 5, the HTTP API, with the web UI as its first client: a response a browser can render,
    citations it can link to, and abstaining as a normal answer;
  - step 6, the web UI: a single-page application in React with TypeScript, built with Vite, in
    `web/`, with its own lint, type-check and test jobs in CI, served by the HTTP API from the same
    origin;
  - step 7, Docker: one image, with Node building the page and the Python image serving it with the
    API;
  - step 8, Cloud + CD: two big-name providers, one public, with its link in the README, and one
    deployed to prove it works there;
  - steps 9 and 10, Observability and Kubernetes (optional), as before.

  Verify by reading the section against the proposal's What Changes.
- [x] 2.3 Rename "Open questions" to "Decisions for later". Give each entry the step it must be
  decided by. Keep chunk size, by step 4, and add each decision the proposal lists for steps 6, 8
  and 10. Say that the public link's guardrails are in place before the link goes in the README.
  Change the two mentions of "the open questions" in `README.md` to the decisions left for later.
  Verify that every deferred decision in the proposal appears, each with its step, and that
  `grep -rn "Open questions\|open questions" README.md docs/` finds no link or mention left
  pointing at the old name.
- [x] 2.4 Update the opening paragraph of `docs/roadmap.md` so it says the steps end in a public web
  page, deployed to two providers. Verify by reading it.

## 3. Changelog and checks

- [x] 3.1 Add a `CHANGELOG.md` entry under [Unreleased] → Changed: the roadmap adds a web UI step
  before Docker, deploys to two cloud providers with a public link in the README, rules out a GPU
  node for the cloud model, and lists the decisions left for later with the step each is due by.
  Verify that it sits under the existing Changed heading.
- [x] 3.2 Run `pytest` and `pre-commit run --all-files` with the venv on `PATH`, and
  `openspec validate add-web-ui-step --strict`. Verify that all pass, including the documentation
  test that checks the README's links.

## Workflow follow-up

- After apply, the repository owner reviews the change and CI runs on the pull request. Any changes
  are made before archive, in this change.
- Archive the change on the same branch as the last step, which completes it.
- The repository owner then merges once CI still passes, so that the docs and the archive land as
  one commit on `main`.

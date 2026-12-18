# Tasks

## 1. Roadmap

- [x] 1.1 In `docs/roadmap.md`, replace the section "Steps 8 to 10: deploying, then an MCP server",
  from its heading to the line before "## Decisions for later", with:

  ```
  ## Step 8: Cloud + CD

  Step 8 deploys step 7's image and puts a public link in this project's README. It was scoped on
  2026-12-17:

  - **Two providers.** Google Cloud Run serves the public link, at its `run.app` address. Azure
    Container Apps is a proof that the system runs there: CD deploys each release to it, asks one
    question and tears it down. It's never public, and its failure doesn't block the public deploy.
    There's no AWS, no Arm build, and no Bedrock or Vertex: answers come from Anthropic's own API,
    as measured.
  - **US only.** The app answers questions from visitors in the US, territories excluded, and
    refuses an address it can't place. The page and the list of RFCs are readable everywhere. The
    check is off by default, and the public deploy turns it on.
  - **The budget:** $5 a month for public questions, and about $17 in a bad month overall, besides
    a cap's lag and small uncapped items.
  - **The guardrails:** the public key's workspace has that $5 limit and 10 requests a minute; each
    visitor gets 5 questions a minute and 30 a day; Cloud Run has one instance and a $10 spend cap;
    the two test keys have $1 a month each; credit is prepaid $10 at a time, with no auto-reload.
    Answers without the RFCs stay off.
  - **Alerts and abuse:** before the link is public, the public key's workspace emails the owner at
    $2.50 and $4, and Cloud Run's cap at 50%, 80% and 100%. On abuse, the owner disables the public
    key, which stops answers and leaves the page up, or sets the service's ingress to internal, which
    takes it all offline. The runbook gives both.
  - **The server in public:** the SDK's wait between tries is capped, the request log keeps a
    question's length only, `/docs` is off, and health checks have paths that don't end in `z`.
    Cloud Run's 10 seconds to stop are accepted, and Azure is given 45.
  - **Terms:** all 59 RFCs stay, and the owner accepts the small risk of RFC 793, which carries no
    notice. Images go only to private registries. Until change 2 records this and reviews the
    notices of the modules compiled into Ollama, no image, index or RFC file is pushed or uploaded.
    A short terms page makes Gemma's use restrictions binding on visitors and links its terms and
    policy. It says that a language model writes the answers and that they must be checked, that
    questions are answered in the US only and what is logged, and that access may be limited or
    withdrawn for abuse. It credits the country data.
  - **CD:** a release tag deploys, through an approved environment, with OIDC and no stored cloud
    credential. The index comes from a private bucket, checked by hash. One build is copied by
    digest. A private smoke service answers a question before the public service changes.
  - **The end:** 2027-12-31, or earlier if Claude Haiku 5.5 is retired first, which can be from
    2027-10-07. The service then ends rather than moving to a model that hasn't been measured.

  Its changes are in this order, because each depends on the ones before it:

  1. **Harden the server:** the capped wait, the log, `/docs` and the health paths.
  2. **Settle the terms:** record the decision on the RFCs, review the Go modules' notices, and
     only then allow a push to a private registry.
  3. **The first private deploy,** by hand, to learn what the platform really does: the visitor's
     address, the paths, the CPU, the cold start and work after a timeout.
  4. **Guard the link:** the US check and the visitor limits, on the address change 3 found, and
     the alerts.
  5. **CD** to both providers, proven with a prerelease tag. It merges before it's archived, as a
     deploy can only be proven after merge.
  6. **Prepare to go public:** the terms page, a recorded demo that outlives the link, and the
     runbook for abuse and teardown.
  7. **A release,** v0.8.0, deployed by CD. Once its guardrails are proven there, public access is
     opened and the link goes in the README.

  ## Steps 9 and 10: observability, then an MCP server

  These steps watch the service, then open it to MCP clients:

  - **Step 9, Observability**, the rest of it, beyond step 5's minimal slice. Step 8's emails warn
    of spending, but `/readyz` still reports ready when the budget is spent or the key is disabled,
    so step 9's monitoring has to show that the service can't answer.
  - **Step 10, MCP server**, a Model Context Protocol server that uses the RFC QA service, so that
    AI assistants and other MCP clients can get cited answers from the RFCs.
  ```

  Verify that the section reads the same as design.md's decisions, that the diagram is unchanged
  and identical to the README's, and that `git grep "steps-8-to-10"` finds no link to the old
  heading outside archived changes and this one.
- [x] 1.2 In step 4's change 8, replace "Serving it through Bedrock or Vertex is left to step 8."
  with "[Step 8](#step-8-cloud--cd) decided not to serve it through Bedrock or Vertex.", wrapped to
  the document's width. Verify that `grep -n "left to step 8" docs/roadmap.md` finds nothing, also
  across the line break.
- [x] 1.3 In "Decisions for later", remove the 13 items that start "By step 8", which the new
  section decides, and replace the item "By step 10: where the MCP server runs" with:

  ```
  - **By step 10: where the MCP server runs,** on the user's machine or hosted. A hosted one can make
    the system call the model, as the public link can, so step 8's guardrails would apply to it too.
    It would also reach the API from its own address, whoever uses it, so step 8's US check and
    visitor limits wouldn't see the user: it would need its own.
  ```

  Verify that `grep -n "By step 8" docs/roadmap.md` finds nothing, that each removed item has its
  answer in the step 8 section, and that the other items are unchanged.

## 2. Documents that point at the decisions

- [x] 2.1 In `docs/docker.md`, replace "until the decision about the RFCs' terms that step 8 must
  make, in the [roadmap](roadmap.md#decisions-for-later)" with "until step 8's second change records
  the decision about the RFCs' terms, as the [roadmap](roadmap.md#step-8-cloud--cd) describes".
  Verify that the paragraph still says that no real-index image is pushed to any registry, private
  ones included, as `container-image`'s "Keep the image private" requires.
- [x] 2.2 In `docs/api.md`'s paragraph "The log records each visitor's question as they typed it",
  replace its last sentence, "Whether to keep it, and in what form, is in the roadmap's decisions
  for later.", with "The [roadmap](roadmap.md#step-8-cloud--cd) plans to log only its length,
  before the server is public." Verify that the paragraph still describes today's behavior first.
- [x] 2.3 `ARCHITECTURE.md` needs no update: the change implements nothing, and the file describes
  only what the code does. Its request-log decision holds until step 8's change 1 replaces it, and
  its image decision's assumption about stopping is checked by change 3. Verify that
  `git diff main -- ARCHITECTURE.md` is empty.

## 3. Changelog and checks

- [x] 3.1 Add this entry to `CHANGELOG.md` under [Unreleased], in a new Changed heading:

  ```
  - The [roadmap](docs/roadmap.md#step-8-cloud--cd) scopes step 8: a public service on Google Cloud
    Run that answers questions from the US only, with a monthly budget and an end date of 2027-12-31
    at the latest, and a deploy to Azure Container Apps that is tested and torn down at each release.
  ```

  Verify that the released versions' entries are unchanged.
- [x] 3.2 With the venv on `PATH`, run `RFC_QA_INSTALL_TESTS=1 pytest`, `pre-commit run --all-files`
  and `openspec validate scope-cloud-cd --strict`. Verify that all pass, including the documentation
  test of links and anchors.

## Workflow follow-up

- After apply, the repository owner reviews the change and CI runs on the pull request. Any changes
  are made before archive, in this change.
- Archive the change on the same branch as the last step, which completes it.
- The repository owner then merges as long as CI still passes, so that the docs and the archive land
  as one commit on `main`.
- This change follows the normal flow. Only step 8's later CD change merges before archive.

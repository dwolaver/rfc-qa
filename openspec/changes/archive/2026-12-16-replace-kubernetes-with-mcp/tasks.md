# Tasks

## 1. Roadmap diagram

- [x] 1.1 In `docs/roadmap.md` and `README.md`, replace the diagram's step 10 line with this one,
  leaving every other line as it is:

  ```
  [10] MCP server                                       --+
  ```

  Verify that `diff` of the two diagrams shows they are identical, and that the bracket's column
  hasn't moved.

## 2. Roadmap document

- [x] 2.1 Replace the opening paragraph's last two lines, from "sources. The steps below", with
  these, leaving its other lines as they are:

  ```
  sources. The steps below improve and measure it, deploy it to two cloud providers with a public
  link in this project's README, and end with an MCP server that uses it.
  ```

  Verify that the diff changes only those two lines of the paragraph.
- [x] 2.2 Replace the heading of the section on steps 7 to 10 and its first sentence with:

  ```
  ## Steps 7 to 10: deploying, then an MCP server

  These steps deploy the page and the API, watch them, then open the service to MCP clients:
  ```

  and its step 10 item with:

  ```
  - **Step 10, MCP server**, a Model Context Protocol server that uses the RFC QA service, so that
    AI assistants and other MCP clients can get cited answers from the RFCs.
  ```

  Verify that steps 7 to 9 are unchanged.
- [x] 2.3 In "Decisions for later", replace the Kubernetes item with:

  ```
  - **By step 10: how the MCP server reaches the service,** through the HTTP API, which keeps the
    index, the models and the key on the server, or by calling `query()` itself, which needs no
    server but needs all three where it runs.
  - **By step 10: where the MCP server runs,** on the user's machine or hosted. A hosted one can make
    the system call the model, as the public link can, so step 8's guardrails would apply to it too.
  - **By step 10: the MCP server's tools:** asking a question only, or also listing the corpus or
    searching the passages without calling the answer model.
  ```

  Verify that `grep -n -i kubernetes README.md docs/roadmap.md` finds nothing.

## 3. Changelog and checks

- [x] 3.1 Add this entry to `CHANGELOG.md` under [Unreleased], in a new Changed heading:

  ```
  - The [roadmap](docs/roadmap.md) replaces step 10, optional Kubernetes, with an MCP server that
    uses the RFC QA service, and lists the decisions that server needs.
  ```

  Verify that the released versions' entries are unchanged.
- [x] 3.2 `ARCHITECTURE.md` needs no update: the change affects no workflow, diagram step,
  interface, configuration field or key decision it describes. Verify that
  `grep -n -i "kubernetes\|step 10" ARCHITECTURE.md` finds nothing.
- [x] 3.3 With the venv on `PATH`, run `RFC_QA_INSTALL_TESTS=1 pytest`, `pre-commit run --all-files`
  and `openspec validate replace-kubernetes-with-mcp --strict`. Verify that all pass.

## Workflow follow-up

- After apply, the repository owner reviews the change and CI runs on the pull request. Any changes
  are made before archive, in this change.
- Archive the change on the same branch as the last step, which completes it.
- The repository owner then merges once CI still passes, so that the docs and the archive land as
  one commit on `main`.

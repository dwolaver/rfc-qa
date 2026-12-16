# Proposal

## Why

The roadmap ends with Kubernetes, which a project this small doesn't need: step 7 makes one image,
and step 8 deploys it. An MCP (Model Context Protocol) server is a better last step, because it lets
AI assistants and other MCP clients use the RFC QA service. The roadmap should say so before step 7
starts, so that Docker and deployment aren't planned around Kubernetes.

## What Changes

- **Step 10 becomes "MCP server"**, an MCP server that uses the RFC QA service, in place of
  "Kubernetes (optional)". It isn't marked optional. Steps 7 to 9 keep their numbers and scope, and
  the deep-evaluation bracket still ends at step 10.
- **The roadmap's opening paragraph and its section on steps 7 to 10** say that the steps end with
  the MCP server, since they no longer only deploy.
- **In "Decisions for later"**, "which provider runs Kubernetes" is removed, and three decisions are
  added, each due by step 10:
  - how the MCP server reaches the service: through the HTTP API, or by calling `query()` itself;
  - where it runs: on the user's machine, or hosted, where step 8's guardrails would apply to it;
  - which tools it offers.
- **The README's diagram** matches the roadmap's.

The MCP server itself is out of scope, and so are the three decisions. Earlier changelog entries and
archived changes still name Kubernetes, because they record what was planned then.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. The `documentation` spec requires the README to show the roadmap's steps but doesn't say what
they are, so no requirement changes. The change sets `skip_specs: true`. The MCP server's capability
is specified by the change in step 10 that builds it.

## Impact

- **Documentation:** `docs/roadmap.md`, `README.md` and `CHANGELOG.md`.
- **Code, dependencies and CI:** none.

"""The deploy workflow's guarantees, read from its text: what starts it, what it may do, and what it
never names or touches. Each rule is checked on the workflow as written, and on a copy broken in the
way the rule is there to catch."""

import re
from collections.abc import Callable
from pathlib import Path

import pytest

WORKFLOW = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "deploy.yml"
SECRETS = (
    "GCP_PROJECT_ID",
    "GCP_PROJECT_NUMBER",
    "GCP_WIF_PROVIDER",
    "GCP_DEPLOY_ACCOUNT",
    "GCP_INPUTS_BUCKET",
)


def code_lines(text: str) -> list[str]:
    """The workflow's lines with comments removed, keeping the pin comment's version out of the way."""
    return [re.sub(r"(^|\s)#.*$", "", line) for line in text.splitlines()]


def top_level(text: str, key: str) -> list[str]:
    """The non-blank lines of a top-level key's block, the key's own line included."""
    lines = code_lines(text)
    start = next(i for i, line in enumerate(lines) if line.startswith(f"{key}:"))
    block = [lines[start]]
    for line in lines[start + 1 :]:
        if line and not line[0].isspace():
            break
        if line.strip():
            block.append(line.rstrip())
    return block


def unpinned_actions(text: str) -> list[str]:
    problems = []
    for line in text.splitlines():
        match = re.search(r"uses:\s*(\S+)(.*)$", line)
        if match is None:
            continue
        action, rest = match.groups()
        if not re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", action) or not re.match(r"\s+# v\d", rest):
            problems.append(action)
    return problems


def other_triggers(text: str) -> list[str]:
    expected = ["on:", "  push:", '    tags: ["v*"]']
    block = top_level(text, "on")
    return [] if block == expected else block


def not_bound_to_release(text: str) -> list[str]:
    environments = re.findall(r"^\s+environment:\s*(\S+)\s*$", text, re.MULTILINE)
    return [] if environments == ["release"] else environments or ["no environment"]


def extra_permissions(text: str) -> list[str]:
    expected = ["permissions:", "  contents: read", "  id-token: write"]
    problems = [] if top_level(text, "permissions") == expected else ["top-level permissions"]
    if len(re.findall(r"^\s*permissions:", text, re.MULTILINE)) != 1:
        problems.append("a job's own permissions")
    return problems


def access_flags(text: str) -> list[str]:
    flags = ("--allow-unauthenticated", "--no-allow-unauthenticated", "--ingress")
    return [flag for line in code_lines(text) for flag in flags if flag in line]


def shutdown_check_late(text: str) -> list[str]:
    lines = code_lines(text)
    check = next((i for i, line in enumerate(lines) if "run.googleapis.com/ingress" in line), None)
    build = next((i for i, line in enumerate(lines) if "docker build" in line), None)
    download = next((i for i, line in enumerate(lines) if "gcloud storage cp" in line), None)
    if check is None or build is None or download is None:
        return ["missing the shutdown check, the download or the build"]
    problems = [] if check < download < build else ["the shutdown check comes after the download or build"]
    # In a condition or a pipe, a failed listing would read as "no public service" and skip the check.
    listings = [line.strip() for line in lines if "gcloud run services list" in line]
    if not listings or not all(
        re.fullmatch(r"\w+=\$\(gcloud run services list [^|]*\)", line) for line in listings
    ):
        problems.append("the services listing isn't a command of its own")
    return problems


def written_identifiers(text: str) -> list[str]:
    code = "\n".join(code_lines(text))
    problems = [name for name in SECRETS if f"secrets.{name}" not in code]
    patterns = {
        "a project number": r"(?<![0-9a-f])\d{9,}(?![0-9a-f])",
        "a federation provider": r"projects/\w|workloadIdentityPools/",
        "a bucket": r"gs://(?!\$)",
        "a registry path": r"docker\.pkg\.dev/(?!\$)",
        "an account's project": r"@(?!\$)[\w-]+\.iam\.gserviceaccount\.com",
        "a project flag": r"--project[= ](?!\"?\$)",
    }
    problems += [name for name, pattern in patterns.items() if re.search(pattern, code)]
    return problems


Rule = Callable[[str], list[str]]
RULES: dict[str, Rule] = {
    "unpinned": unpinned_actions,
    "triggers": other_triggers,
    "environment": not_bound_to_release,
    "permissions": extra_permissions,
    "access flags": access_flags,
    "shutdown check": shutdown_check_late,
    "identifiers": written_identifiers,
}


@pytest.fixture(scope="module")
def workflow() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


@pytest.mark.parametrize("rule", RULES)
def test_the_workflow_keeps_each_rule(workflow: str, rule: str) -> None:
    assert RULES[rule](workflow) == []


def swap(text: str, old: str, new: str) -> str:
    assert old in text, old
    return text.replace(old, new, 1)


BREAKS: list[tuple[str, Callable[[str], str]]] = [
    ("unpinned", lambda t: re.sub(r"(actions/checkout)@[0-9a-f]{40}", r"\1@v7", t, count=1)),
    ("unpinned", lambda t: re.sub(r"(uses: \S+)\s+# v[\d.]+", r"\1", t, count=1)),
    (
        "triggers",
        lambda t: swap(
            t, 'on:\n  push:\n    tags: ["v*"]', 'on:\n  push:\n    tags: ["v*"]\n  workflow_dispatch:'
        ),
    ),
    ("triggers", lambda t: swap(t, 'tags: ["v*"]', "branches: [main]")),
    ("environment", lambda t: swap(t, "environment: release", "environment: copilot")),
    ("environment", lambda t: swap(t, "    environment: release\n", "")),
    ("permissions", lambda t: swap(t, "  id-token: write\n", "  id-token: write\n  packages: write\n")),
    (
        "permissions",
        lambda t: swap(
            t, "    environment: release\n", "    environment: release\n    permissions: write-all\n"
        ),
    ),
    (
        "access flags",
        lambda t: swap(
            t, "--set-env-vars=RFC_QA_PUBLIC=1", "--set-env-vars=RFC_QA_PUBLIC=1 --allow-unauthenticated"
        ),
    ),
    (
        "access flags",
        lambda t: swap(
            t, "--set-env-vars=RFC_QA_PUBLIC=0", "--set-env-vars=RFC_QA_PUBLIC=0 --no-allow-unauthenticated"
        ),
    ),
    (
        "access flags",
        lambda t: swap(t, "--set-env-vars=RFC_QA_PUBLIC=1", "--set-env-vars=RFC_QA_PUBLIC=1 --ingress=all"),
    ),
    (
        "shutdown check",
        lambda t: (
            t.replace("run.googleapis.com/ingress", "run.googleapis.com/other")
            + "\n      - run: echo run.googleapis.com/ingress\n"
        ),
    ),
    (
        "shutdown check",
        lambda t: swap(
            t,
            'services=$(gcloud run services list --format="value(metadata.name)")\n'
            '          if grep -qx "$PUBLIC" <<< "$services"; then',
            'if gcloud run services list --format="value(metadata.name)" | grep -qx "$PUBLIC"; then',
        ),
    ),
    ("identifiers", lambda t: swap(t, "${{ secrets.GCP_PROJECT_ID }}", "rfc-qa-123456")),
    ("identifiers", lambda t: swap(t, "gs://$BUCKET", "gs://rfc-qa-inputs")),
    ("identifiers", lambda t: swap(t, "rfc-qa-run@$PROJECT_ID.iam", "rfc-qa-run@rfc-qa-123456.iam")),
    (
        "identifiers",
        lambda t: swap(t, "$REGION-docker.pkg.dev/$PROJECT_ID/", "$REGION-docker.pkg.dev/rfc-qa-123456/"),
    ),
    (
        "identifiers",
        lambda t: swap(t, "gcloud run services list ", "gcloud run services list --project=rfc-qa-123456 "),
    ),
    (
        "identifiers",
        lambda t: (
            t
            + "\n# projects/123456789012/locations/global/workloadIdentityPools/github\n".replace(
                "# ", "      - run: echo "
            )
        ),
    ),
]


@pytest.mark.parametrize(
    ("rule", "breaking"), BREAKS, ids=[f"{rule}-{i}" for i, (rule, _) in enumerate(BREAKS)]
)
def test_each_rule_catches_its_break(workflow: str, rule: str, breaking: Callable[[str], str]) -> None:
    broken = breaking(workflow)
    assert broken != workflow
    assert RULES[rule](broken) != []

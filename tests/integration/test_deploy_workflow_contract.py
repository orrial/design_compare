"""L2 contract and L3 rehearsal: the ``deploy-receiver`` workflow and its runbook (DC-50, DC-51).

The button cannot be pressed before the workflow is on ``main`` and the owner
has done the one-time Google Cloud setup, so everything that can be proven
first is proven here. :func:`check_workflow`, :func:`check_runbook` and
:func:`check_accounts` return the problems they find, and the mutation cases
prove that each rule fails when it is broken. The rehearsal runs the workflow's
own shell steps, with stand-ins for ``gh``, ``docker`` and ``gcloud``, against
the real receiver server. Traces to R1–R13 in
``.requirements/20261231T124306Z_one_button_deploy/REQUIREMENTS.md`` and to R4,
R5 and R8 in
``.requirements/20261231T220550Z_receiver_service_account/REQUIREMENTS.md``.
"""

from __future__ import annotations

import copy
import http.server
import json
import os
import re
import shlex
import subprocess
import sys
import textwrap
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml

_ROOT = Path(__file__).resolve().parents[2]
_WORKFLOW = _ROOT / ".github" / "workflows" / "deploy-receiver.yml"
_RUNBOOK = _ROOT / "app" / "DEPLOY.md"
_SECTION = "## Deploy with one button"

sys.path.insert(0, str(_ROOT / "app" / "receiver"))

_PROJECT = "design-compare-receiver"
_PROJECT_NUMBER = "810375498693"
_REGION = "europe-west1"
_SERVICE = "design-compare-receiver"
_HOST = f"{_REGION}-docker.pkg.dev"
_IMAGE = f"{_HOST}/{_PROJECT}/design-compare/{_SERVICE}:${{{{ github.sha }}}}"
_POOL = f"projects/{_PROJECT_NUMBER}/locations/global/workloadIdentityPools/github"
_PROVIDER = f"{_POOL}/providers/design-compare"
_DEPLOYER = f"github-deployer@{_PROJECT}.iam.gserviceaccount.com"
_RUNTIME = f"receiver-runtime@{_PROJECT}.iam.gserviceaccount.com"
_DEFAULT_ACCOUNT = f"{_PROJECT_NUMBER}-compute@developer.gserviceaccount.com"
_PINNED = re.compile(r"^[^@\s]+@[0-9a-f]{40}$")
_STEP_ORDER = ["checkout", "guard", "build", "auth", "setup-gcloud", "push", "deploy", "serving", "unsigned"]
_RUN = "gcloud run"
_AT = f"--project {_PROJECT} --region {_REGION}"
_DESCRIBE = f"{_RUN} services describe {_SERVICE} {_AT}"
_RUNS_URL = (
    "repos/$GITHUB_REPOSITORY/actions/workflows/ci.yml/runs?head_sha=$GITHUB_SHA&branch=main&event=push&per_page=100"
)

# Each shell step, line for line (continuations joined). Exact on purpose: a rule
# that only looked for a command would let ``|| true``, ``set +e`` or a second,
# printing command in beside it.
_SCRIPTS = {
    "guard": [
        'tip=$(gh api "repos/$GITHUB_REPOSITORY/git/ref/heads/main" --jq .object.sha)',
        f'gh api "{_RUNS_URL}" | python3 scripts/deploy_checks.py may-deploy '
        '--ref "$GITHUB_REF" --sha "$GITHUB_SHA" --tip "$tip"',
    ],
    "build": ['docker build --tag "$IMAGE" --file app/Dockerfile .'],
    "push": [f"gcloud auth configure-docker {_HOST} --quiet", 'docker push "$IMAGE"'],
    "deploy": [
        f'{_RUN} deploy {_SERVICE} {_AT} --image "$IMAGE" --service-account {_RUNTIME} --update-env-vars '
        '"DC_ENGINE_REPOSITORY=$GITHUB_REPOSITORY,DC_ENGINE_SHA=$GITHUB_SHA" --quiet',
        f"{_RUN} services update-traffic {_SERVICE} {_AT} --to-latest --quiet",
    ],
    "serving": [
        f'{_DESCRIBE} --format=json | python3 scripts/deploy_checks.py serving --image "$IMAGE" '
        '--repository "$GITHUB_REPOSITORY" --sha "$GITHUB_SHA"',
    ],
    "unsigned": [
        f"url=$({_DESCRIBE} --format='value(status.url)')",
        'python3 scripts/deploy_checks.py rejects-unsigned --url "$url/webhook"',
    ],
}
_WITH = {
    "checkout": {"persist-credentials": False},
    "auth": {"workload_identity_provider": _PROVIDER, "service_account": _DEPLOYER},
}
_ENV = {"guard": {"GH_TOKEN": "${{ github.token }}"}}

# The only roles the setup may grant: what, on which resource, to whom.
_GRANTS = {
    ("run services", _SERVICE, "roles/run.developer", f"serviceAccount:{_DEPLOYER}"),
    ("projects", _PROJECT, "roles/run.viewer", f"serviceAccount:{_DEPLOYER}"),
    ("iam service-accounts", _RUNTIME, "roles/iam.serviceAccountUser", f"serviceAccount:{_DEPLOYER}"),
    ("artifacts repositories", "design-compare", "roles/artifactregistry.writer", f"serviceAccount:{_DEPLOYER}"),
    (
        "iam service-accounts",
        _DEPLOYER,
        "roles/iam.workloadIdentityUser",
        f"principalSet://iam.googleapis.com/{_POOL}/attribute.repository_id/1489013109",
    ),
}
_FIRST_DEPLOY = "## Initial Cloud Run staging deploy (M7c)"
_SECRETS = ("dc-app-id", "dc-webhook-secret", "dc-private-key")
_ACCESSOR = "roles/secretmanager.secretAccessor"
_BUILDER = "roles/cloudbuild.builds.builder"

# The accounts (DC-51): what the first deployment grants, and what it then takes away.
_ACCOUNT_GRANTS = {("secrets", secret, _ACCESSOR, f"serviceAccount:{_RUNTIME}") for secret in _SECRETS} | {
    ("projects", _PROJECT, _BUILDER, f"serviceAccount:{_DEFAULT_ACCOUNT}"),
}
_ACCOUNT_REMOVALS = {
    ("projects", _PROJECT, "roles/editor", f"serviceAccount:{_DEFAULT_ACCOUNT}"),
    ("projects", _PROJECT, _ACCESSOR, f"serviceAccount:{_DEFAULT_ACCOUNT}"),
}
_APIS = {"iam.googleapis.com", "iamcredentials.googleapis.com", "sts.googleapis.com", "cloudresourcemanager.googleapis.com"}
_CLAIMS = ("repository_id", "repository_owner_id", "ref", "workflow_ref")
_CONDITION = {
    "assertion.repository_id == '1489013109'",
    "assertion.repository_owner_id == '334984977'",
    "assertion.ref == 'refs/heads/main'",
    "assertion.workflow_ref == 'orrial/design_compare/.github/workflows/deploy-receiver.yml@refs/heads/main'",
}


def _commands(script: str) -> list[list[str]]:
    """Split shell text into simple commands, each a list of unquoted words.

    Args:
        script: Shell text; continued lines are joined first.

    Returns:
        One word list per command; pipes, ``;`` and ``$( )`` separate commands.
    """
    found: list[list[str]] = []
    for line in script.replace("\\\n", " ").splitlines():
        lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        words: list[str] = []
        for word in lexer:
            if set(word) <= set("();<>|&"):
                found.append(words)
                words = []
            else:
                words.append(word)
        found.append(words)
    return [words for words in found if words]


def _options(words: list[str]) -> dict[str, str | None]:
    """Read a command's long options.

    Args:
        words: The command's words.

    Returns:
        Option names mapped to their value, or ``None`` for a bare flag.
    """
    options: dict[str, str | None] = {}
    for index, word in enumerate(words):
        if not word.startswith("--"):
            continue
        name, equals, value = word.partition("=")
        if equals:
            options[name] = value
        else:
            following = words[index + 1] if index + 1 < len(words) else "--"
            options[name] = None if following.startswith("--") else following
    return options


def _kind(step: dict[str, Any]) -> str:
    """Say which of the job's steps this is.

    Args:
        step: The step mapping.

    Returns:
        The step's role, or ``other``.
    """
    uses, run = str(step.get("uses", "")), str(step.get("run", ""))
    for prefix, kind in (
        ("actions/checkout@", "checkout"),
        ("google-github-actions/auth@", "auth"),
        ("google-github-actions/setup-gcloud@", "setup-gcloud"),
    ):
        if uses.startswith(prefix):
            return kind
    for text, kind in (
        ("may-deploy", "guard"),
        ("docker build", "build"),
        ("docker push", "push"),
        ("gcloud run deploy", "deploy"),
        ("deploy_checks.py serving", "serving"),
        ("rejects-unsigned", "unsigned"),
    ):
        if text in run:
            return kind
    return "other"


def check_workflow(workflow: dict[str, Any]) -> list[str]:
    """Find what is wrong with the deploy workflow.

    Args:
        workflow: The parsed workflow.

    Returns:
        A list of problems; empty when every rule holds.
    """
    problems: list[str] = []

    def expect(rule: str, actual: Any, wanted: Any) -> None:
        """Record a rule that does not hold.

        Args:
            rule: The rule's name.
            actual: What the file has.
            wanted: What it must have.
        """
        if actual != wanted:
            problems.append(f"{rule}: expected {wanted!r}, got {actual!r}")

    # Workflow-wide: started by hand with nothing to fill in, one at a time, no secrets, pipefail.
    expect("triggers", workflow.get("on"), {"workflow_dispatch": None})
    expect("concurrency", workflow.get("concurrency"), {"group": "deploy-receiver", "cancel-in-progress": False})
    expect("permissions", workflow.get("permissions"), {"contents": "read"})
    expect("shell", workflow.get("defaults"), {"run": {"shell": "bash"}})
    expect("secrets referenced", "secrets." in json.dumps(workflow, default=str), False)
    expect("jobs", list(workflow.get("jobs", {})), ["deploy"])
    job = workflow.get("jobs", {}).get("deploy", {})

    # The job: nothing that lets it be skipped or hang, exactly the rights it uses.
    expect("job keys", sorted(set(job) - {"runs-on", "timeout-minutes", "permissions", "env", "steps"}), [])
    expect("runs-on", job.get("runs-on"), "ubuntu-26.04")
    limit = job.get("timeout-minutes")
    expect("time limit set", isinstance(limit, int) and 0 < limit <= 30, True)
    expect("job permissions", job.get("permissions"), {"contents": "read", "actions": "read", "id-token": "write"})
    expect("job env", job.get("env"), {"IMAGE": _IMAGE})

    steps = job.get("steps", [])
    for step in steps:
        expect("step keys", sorted(set(step) - {"name", "uses", "with", "run", "env"}), [])
        if "uses" in step:
            expect(f"{step['uses']} pinned by commit", bool(_PINNED.match(step["uses"])), True)
    expect("step order", [_kind(step) for step in steps], _STEP_ORDER)
    for step in steps:
        kind = _kind(step)
        lines = str(step.get("run", "")).replace("\\\n", " ").splitlines()
        expect(f"{kind} script", [" ".join(line.split()) for line in lines if line.strip()], _SCRIPTS.get(kind, []))
        expect(f"{kind} inputs", step.get("with"), _WITH.get(kind))
        expect(f"{kind} env", step.get("env"), _ENV.get(kind))
    return problems


def _setup_commands(text: str, title: str = _SECTION) -> list[list[str]]:
    """Read the commands of one runbook section.

    Args:
        text: The whole runbook.
        title: The section's heading line.

    Returns:
        The commands of the section's code blocks, with its ``NAME=value`` lines substituted.
    """
    section = text.partition(f"\n{title}")[2].partition("\n## ")[0]
    code = "\n".join(
        textwrap.dedent(block) for block in re.findall(r"```[a-z]*\n(.*?)```", section, re.DOTALL)
    )
    # A ``<placeholder>`` would read as two redirections and cut its command apart.
    code = re.sub(r"<([A-Za-z0-9/ _-]+)>", r"\1", code)
    names: dict[str, str] = {}
    lines: list[str] = []
    for line in code.splitlines():
        for name, value in sorted(names.items(), key=lambda item: -len(item[0])):
            line = line.replace(f"${{{name}}}", value).replace(f"${name}", value)
        assignment = re.match(r"^([A-Z_]+)=(\S+)$", line)
        if assignment:
            names[assignment[1]] = assignment[2].strip("\"'")
        else:
            lines.append(line)
    return _commands("\n".join(lines))


def check_runbook(text: str) -> list[str]:
    """Find what is wrong with the one-time setup the runbook asks the owner to run.

    Args:
        text: The whole runbook.

    Returns:
        A list of problems; empty when the setup is complete and grants nothing more.
    """
    problems: list[str] = []
    commands = _setup_commands(text)

    def find(*prefix: str) -> list[list[str]]:
        """Select the commands starting with ``gcloud`` and these words."""
        return [words for words in commands if words[: len(prefix) + 1] == ["gcloud", *prefix]]

    def expect(rule: str, actual: Any, wanted: Any) -> None:
        """Record a rule that does not hold.

        Args:
            rule: The rule's name.
            actual: What the file has.
            wanted: What it must have.
        """
        if actual != wanted:
            problems.append(f"{rule}: expected {wanted!r}, got {actual!r}")

    for words in commands:
        if words[0] == "gcloud" and words[1] != "projects":
            expect(f"project named: {' '.join(words[:4])}", _options(words).get("--project"), _PROJECT)
    expect("hand bump of the engine version gone", "must be bumped by hand" in " ".join(text.split()), False)

    enabled = {word for words in find("services", "enable") for word in words}
    expect("APIs enabled", sorted(_APIS - enabled), [])
    pools = find("iam", "workload-identity-pools", "create")
    expect("pool", [words[4] for words in pools], ["github"])
    expect("deploy account", [words[4] for words in find("iam", "service-accounts", "create")], ["github-deployer"])

    providers = find("iam", "workload-identity-pools", "providers", "create-oidc")
    expect("provider", [words[5] for words in providers], ["design-compare"])
    if providers:
        options = _options(providers[0])
        expect("provider pool", options.get("--workload-identity-pool"), "github")
        expect("issuer", options.get("--issuer-uri"), "https://token.actions.githubusercontent.com")
        mapping = set(str(options.get("--attribute-mapping")).split(","))
        wanted = {"google.subject=assertion.sub"} | {f"attribute.{claim}=assertion.{claim}" for claim in _CLAIMS}
        expect("mapping", sorted(mapping), sorted(wanted))
        # Joined by && only: an || would let any one claim open the door.
        condition = str(options.get("--attribute-condition"))
        expect("condition", sorted(part.strip() for part in condition.split("&&")), sorted(_CONDITION))

    grants = []
    for words in commands:
        if "add-iam-policy-binding" not in words:
            continue
        at = words.index("add-iam-policy-binding")
        options = _options(words)
        grants.append((" ".join(words[1:at]), words[at + 1], options.get("--role"), options.get("--member")))
    expect("roles granted", sorted(grants, key=str), sorted(_GRANTS, key=str))
    expect("no policy replacement", [words for words in commands if "set-iam-policy" in words], [])
    rollback = [words for words in find("run", "services", "update-traffic") if "--to-revisions" in _options(words)]
    expect("rollback command given", bool(rollback), True)
    # A rollback holds the traffic, so a redeployed old image gets none until it is moved back.
    moved = [words for words in find("run", "services", "update-traffic") if "--to-latest" in _options(words)]
    expect("redeploy gets the traffic", bool(moved), True)
    # A revision made before DC-51 cannot start, so the list must say which account each one has.
    listed = [str(_options(words).get("--format")) for words in find("run", "revisions", "list")]
    expect("revision list shows the account", any("spec.serviceAccountName" in shown for shown in listed), True)
    warning = "Roll back only to a revision whose account is `receiver-runtime`"
    expect("rollback floor warned", warning in " ".join(text.split()), True)
    return problems


def check_accounts(text: str) -> list[str]:
    """Find what is wrong with the accounts the first deployment sets up (DC-51).

    Args:
        text: The whole runbook.

    Returns:
        A list of problems; empty when the service gets its three secrets and nothing else.
    """
    problems: list[str] = []
    commands = _setup_commands(text, _FIRST_DEPLOY)

    def expect(rule: str, actual: Any, wanted: Any) -> None:
        """Record a rule that does not hold.

        Args:
            rule: The rule's name.
            actual: What the file has.
            wanted: What it must have.
        """
        if actual != wanted:
            problems.append(f"{rule}: expected {wanted!r}, got {actual!r}")

    def places(*prefix: str) -> list[int]:
        """Say where the commands starting with ``gcloud`` and these words are.

        Args:
            *prefix: The words after ``gcloud``.

        Returns:
            Their positions, in the section's order.
        """
        return [at for at, words in enumerate(commands) if words[: len(prefix) + 1] == ["gcloud", *prefix]]

    grants: list[tuple[int, tuple[str, str, str | None, str | None]]] = []
    removals: list[tuple[int, tuple[str, str, str | None, str | None]]] = []
    for at, words in enumerate(commands):
        for verb, found in (("add-iam-policy-binding", grants), ("remove-iam-policy-binding", removals)):
            if verb in words:
                index, options = words.index(verb), _options(words)
                binding = (" ".join(words[1:index]), words[index + 1], options.get("--role"), options.get("--member"))
                found.append((at, binding))
                if binding[0] != "projects":
                    expect(f"project named: {verb} {binding[1]}", options.get("--project"), _PROJECT)

    creates, deploys, builds = places("iam", "service-accounts", "create"), places("run", "deploy"), places("builds")
    expect("accounts created", [commands[at][4] for at in creates], ["receiver-runtime"])
    expect("roles granted", sorted((b for _, b in grants), key=str), sorted(_ACCOUNT_GRANTS, key=str))
    expect("roles removed", sorted((b for _, b in removals), key=str), sorted(_ACCOUNT_REMOVALS, key=str))
    for at in creates + deploys:
        expect(f"project named: {' '.join(commands[at][1:4])}", _options(commands[at]).get("--project"), _PROJECT)
    # The older steps name no project, so the section fixes it for the whole shell.
    expect("project set first", commands[:1], [["export", f"CLOUDSDK_CORE_PROJECT={_PROJECT}"]])
    expect("no policy replacement", [words for words in commands if "set-iam-policy" in words], [])
    runtime = [at for at, binding in grants if binding[3] == f"serviceAccount:{_RUNTIME}"]
    expect("account made before its grants", bool(creates and runtime) and creates[0] < runtime[0], True)

    expect("one deploy", len(deploys), 1)
    if deploys:
        options = _options(commands[deploys[0]])
        expect("deploys as", options.get("--service-account"), _RUNTIME)
        named = [pair.partition("=")[2].partition(":")[0] for pair in str(options.get("--set-secrets")).split(",")]
        expect("every secret the service reads is granted", sorted(named), sorted(_SECRETS))
        # The old account reads the secrets until the service has moved off it.
        expect("rights removed after the deploy", all(at > deploys[0] for at, _ in removals), True)
        expect("grants made before the deploy", all(at < deploys[0] for at, _ in grants), True)
    # Manual builds run as the default account, so its build role comes before the first build.
    builder = [at for at, binding in grants if binding[2] == _BUILDER]
    expect("build role before the build", bool(builder and builds) and builder[0] < builds[0], True)

    # Anywhere in the file, prose included: the only mentions are the three grants and the removal.
    expect("secret access mentioned outside those commands", text.count("secretAccessor"), len(_SECRETS) + 1)
    return problems


def _real_workflow() -> dict[str, Any]:
    """Load the committed workflow.

    Returns:
        The parsed workflow.
    """
    return yaml.safe_load(_WORKFLOW.read_text(encoding="utf-8"))


def _step(workflow: dict[str, Any], kind: str) -> dict[str, Any]:
    """Find a step of the deploy job by its role.

    Args:
        workflow: The parsed workflow.
        kind: The role, as :func:`_kind` names it.

    Returns:
        The step mapping.
    """
    return next(step for step in workflow["jobs"]["deploy"]["steps"] if _kind(step) == kind)


def _rewrite(kind: str, old: str, new: str) -> Callable[[dict[str, Any]], None]:
    """Make a mutation that edits one step's shell text.

    Args:
        kind: The step's role.
        old: Text that must be there.
        new: Its replacement.

    Returns:
        The mutation.
    """

    def mutate(workflow: dict[str, Any]) -> None:
        """Apply the edit, failing loudly if the text is gone."""
        step = _step(workflow, kind)
        assert old in step["run"], old
        step["run"] = step["run"].replace(old, new)

    return mutate


def _workflow_mutations() -> dict[str, Callable[[dict[str, Any]], None]]:
    """List the ways the workflow can be broken.

    Returns:
        Case names mapped to a function that breaks a copy in place.
    """

    def job(workflow: dict[str, Any]) -> dict[str, Any]:
        """Find the deploy job.

        Args:
            workflow: The parsed workflow.

        Returns:
            The job mapping.
        """
        return workflow["jobs"]["deploy"]

    def swap_build_and_auth(workflow: dict[str, Any]) -> None:
        """Sign in before building.

        Args:
            workflow: The parsed workflow.
        """
        steps = job(workflow)["steps"]
        steps[2], steps[3] = steps[3], steps[2]

    return {
        "input-added": lambda w: w["on"].update(workflow_dispatch={"inputs": {"tag": {"required": True}}}),
        "push-trigger": lambda w: w["on"].update(push={"branches": ["main"]}),
        "cancels-a-running-deploy": lambda w: w["concurrency"].update({"cancel-in-progress": True}),
        "permissions-widened": lambda w: w["permissions"].update(contents="write"),
        "no-pipefail": lambda w: w.pop("defaults"),
        "secret-used": lambda w: _step(w, "auth")["with"].update(credentials_json="${{ secrets.GCP_KEY }}"),
        "second-job": lambda w: w["jobs"].update(other={"runs-on": "ubuntu-26.04", "steps": []}),
        "job-skippable": lambda w: job(w).update({"if": "github.actor == 'someone'"}),
        "other-runner": lambda w: job(w).update({"runs-on": "self-hosted"}),
        "no-time-limit": lambda w: job(w).pop("timeout-minutes"),
        "extra-job-permission": lambda w: job(w)["permissions"].update(packages="write"),
        "moving-image-tag": lambda w: job(w)["env"].update(IMAGE="registry/receiver:latest"),
        "image-overridden-in-a-step": lambda w: _step(w, "build").update(env={"IMAGE": "registry/receiver:latest"}),
        "check-skippable": lambda w: _step(w, "serving").update({"if": "always()"}),
        "check-may-fail": lambda w: _step(w, "unsigned").update({"continue-on-error": True}),
        "unpinned-action": lambda w: _step(w, "auth").update(uses="google-github-actions/auth@v3"),
        "no-guard": lambda w: job(w)["steps"].remove(_step(w, "guard")),
        "no-live-check": lambda w: job(w)["steps"].remove(_step(w, "unsigned")),
        "sign-in-before-build": swap_build_and_auth,
        "checkout-keeps-credentials": lambda w: _step(w, "checkout").pop("with"),
        "other-guard-token": lambda w: _step(w, "guard")["env"].update(GH_TOKEN="x"),
        "long-lived-key": lambda w: _step(w, "auth")["with"].update(credentials_json="key"),
        "any-ci-event": _rewrite("guard", "&event=push", ""),
        "tip-not-compared": _rewrite("guard", '--tip "$tip"', '--tip "$GITHUB_SHA"'),
        "tip-of-another-branch": _rewrite("guard", "git/ref/heads/main", "git/ref/heads/dev"),
        "other-dockerfile": _rewrite("build", "app/Dockerfile", "Dockerfile"),
        "other-image-pushed": _rewrite("push", 'docker push "$IMAGE"', "docker push other"),
        "set-env-vars": _rewrite("deploy", "--update-env-vars", "--set-env-vars"),
        "made-public-again": _rewrite("deploy", "--to-latest", "--to-latest --allow-unauthenticated"),
        "account-changed": _rewrite("deploy", _RUNTIME, _DEFAULT_ACCOUNT),
        "account-not-named": _rewrite("deploy", f"--service-account {_RUNTIME}", ""),
        "engine-pin-left": _rewrite("deploy", ",DC_ENGINE_SHA=$GITHUB_SHA", ""),
        "traffic-not-moved": _rewrite("deploy", "--to-latest", "--to-revisions=old=100"),
        "other-project": _rewrite("serving", "--project design-compare-receiver", "--project other"),
        "region-left-out": _rewrite("serving", "--region europe-west1", ""),
        "description-printed": _rewrite("serving", "| python3", "; python3"),
        "response-logged": _rewrite("serving", "--format=json", "--format=json --log-http"),
        "revision-printed": _rewrite("serving", "gcloud run services", "gcloud run revisions describe x\ngcloud run services"),
        "repository-not-checked": _rewrite("serving", '--repository "$GITHUB_REPOSITORY"', ""),
        "failure-ignored": _rewrite("unsigned", '"$url/webhook"', '"$url/webhook" || true'),
        "errexit-off": _rewrite("unsigned", "url=$(", "set +e\nurl=$("),
        "shell-traced": _rewrite("unsigned", "url=$(", "set -x\nurl=$("),
    }


def test_the_committed_workflow_has_no_problems() -> None:
    """The real workflow satisfies every rule."""
    assert check_workflow(_real_workflow()) == []


@pytest.mark.parametrize("name", sorted(_workflow_mutations()))
def test_each_workflow_rule_fails_when_it_is_broken(name: str) -> None:
    """A rule that nothing can break is not a rule."""
    workflow = copy.deepcopy(_real_workflow())
    _workflow_mutations()[name](workflow)
    assert check_workflow(workflow) != [], name


def test_the_committed_runbook_has_no_problems() -> None:
    """The setup the owner copies grants exactly what the workflow needs."""
    assert check_runbook(_RUNBOOK.read_text(encoding="utf-8")) == []


_RUNBOOK_MUTATIONS = {
    "api-missing": ("sts.googleapis.com", ""),
    "broader-role": ("roles/run.developer", "roles/run.admin"),
    "write-role-on-the-project": ("roles/run.viewer", "roles/run.developer"),
    "any-claim-opens": ("&& assertion.ref", "|| assertion.ref"),
    "branch-not-required": ("assertion.ref == 'refs/heads/main'", "assertion.ref != ''"),
    "claim-not-mapped": (",attribute.ref=assertion.ref", ""),
    "other-pool": ('create "github"', 'create "gh"'),
    "no-rollback": ("--to-revisions", "--to-latest"),
    "other-issuer": ("https://token.actions.githubusercontent.com", "https://example.com"),
    "other-provider": ('create-oidc "design-compare"', 'create-oidc "other"'),
    "provider-in-another-pool": ("--workload-identity-pool=github", "--workload-identity-pool=other"),
    "other-account": ("service-accounts create github-deployer", "service-accounts create someone"),
    "policy-replaced": ("gcloud services enable", "gcloud projects set-iam-policy p policy.json\ngcloud services enable"),
    "project-left-to-chance": ("--project $PROJECT", ""),
    "hand-bump-left": ("### One-time setup", "The SHA must be bumped by hand.\n\n### One-time setup"),
    "acts-as-the-default-account": (f"RUNTIME={_RUNTIME}", f"RUNTIME={_DEFAULT_ACCOUNT}"),
    "revision-list-hides-the-account": ("spec.serviceAccountName", "status"),
    "rollback-floor-not-warned": ("Roll back only to a revision", "Roll back to a revision"),
    "redeploy-left-without-traffic": ("--to-latest", ""),
}


@pytest.mark.parametrize("name", sorted(_RUNBOOK_MUTATIONS))
def test_each_runbook_rule_fails_when_it_is_broken(name: str) -> None:
    """The setup is checked, not merely present."""
    old, new = _RUNBOOK_MUTATIONS[name]
    head, marker, tail = _RUNBOOK.read_text(encoding="utf-8").partition(f"\n{_SECTION}")
    assert old in tail, old
    assert check_runbook(head + marker + tail.replace(old, new, 1)) != [], name


def test_the_committed_first_deployment_sets_up_the_accounts() -> None:
    """The service gets its three secrets and nothing else; the default account only builds."""
    assert check_accounts(_RUNBOOK.read_text(encoding="utf-8")) == []


# Each case replaces text in the first-deployment section, once unless it says all.
_ACCOUNT_MUTATIONS = {
    "account-not-created": ("service-accounts create receiver-runtime", "service-accounts create someone"),
    "secret-not-granted": ("secrets add-iam-policy-binding dc-private-key", "secrets describe dc-private-key"),
    "wider-secret-role": (f"--role={_ACCESSOR}", "--role=roles/secretmanager.admin"),
    "secret-granted-on-the-project": (
        "gcloud secrets add-iam-policy-binding dc-app-id",
        "gcloud projects add-iam-policy-binding design-compare-receiver",
    ),
    "editor-kept": ("--role=roles/editor", "--role=roles/viewer"),
    "secret-access-kept": (
        f'--role={_ACCESSOR} --member="serviceAccount:$DEFAULT"',
        '--role=roles/viewer --member="serviceAccount:$DEFAULT"',
    ),
    "no-build-role": (f"--role={_BUILDER}", "--role=roles/owner"),
    "build-before-its-role": ("gcloud secrets create dc-app-id", "gcloud builds submit .\ngcloud secrets create dc-app-id"),
    "deploys-as-the-default-account": ("--service-account $RUNTIME", f"--service-account {_DEFAULT_ACCOUNT}"),
    "deploys-without-an-account": ("--service-account $RUNTIME", ""),
    "secret-without-a-grant": ("DC_PRIVATE_KEY=dc-private-key:latest", "DC_PRIVATE_KEY=dc-private-key:latest,X=dc-new:1"),
    "project-left-to-chance": ("--project $PROJECT", ""),
    "grant-in-no-named-project": ("dc-app-id --project $PROJECT", "dc-app-id"),
    "shell-project-not-set": ("export CLOUDSDK_CORE_PROJECT=design-compare-receiver", ""),
    "policy-replaced": (
        "gcloud secrets create dc-app-id",
        "gcloud projects set-iam-policy p policy.json\ngcloud secrets create dc-app-id",
    ),
    "prose-grants-secret-access": ("### Steps", f"Grant {_ACCESSOR} on the project.\n\n### Steps"),
}


@pytest.mark.parametrize("name", sorted(_ACCOUNT_MUTATIONS))
def test_each_account_rule_fails_when_it_is_broken(name: str) -> None:
    """The accounts are checked, not merely described."""
    old, new = _ACCOUNT_MUTATIONS[name]
    head, marker, tail = _RUNBOOK.read_text(encoding="utf-8").partition(f"\n{_FIRST_DEPLOY}")
    assert old in tail, old
    assert check_accounts(head + marker + tail.replace(old, new, 1)) != [], name


def _grant(secret: str) -> str:
    """Spell the runbook's command that grants one secret.

    Args:
        secret: The secret's name.

    Returns:
        The command's two lines, as the runbook indents them.
    """
    return (
        f"   gcloud secrets add-iam-policy-binding {secret} --project $PROJECT \\\n"
        f'     --role={_ACCESSOR} --member="serviceAccount:$RUNTIME"\n'
    )


_REMOVE_EDITOR = (
    "   gcloud projects remove-iam-policy-binding $PROJECT \\\n"
    '     --role=roles/editor --member="serviceAccount:$DEFAULT" --condition=None\n'
)


@pytest.mark.parametrize(
    ("moved", "before", "rule"),
    [
        (
            "   gcloud iam service-accounts create receiver-runtime --project $PROJECT\n",
            "   gcloud projects add-iam-policy-binding $PROJECT",
            "account made before its grants",
        ),
        (_grant("dc-private-key"), _REMOVE_EDITOR, "grants made before the deploy"),
        (_REMOVE_EDITOR, "   gcloud run deploy design-compare-receiver", "rights removed after the deploy"),
    ],
    ids=["account-made-late", "granted-after-the-deploy", "removed-before-the-deploy"],
)
def test_each_order_rule_fails_alone_when_a_command_moves(moved: str, before: str, rule: str) -> None:
    """Nothing is missing or added here, so only the order rule can notice."""
    text = _RUNBOOK.read_text(encoding="utf-8")
    assert text.count(moved) == 1, moved
    rest = text.replace(moved, "")
    assert before in rest, before
    broken = rest.replace(before, moved + before, 1)
    assert [problem.partition(":")[0] for problem in check_accounts(broken)] == [rule]


# -- Rehearsal -----------------------------------------------------------------

_SHA = "a" * 40
_SECRET = "s3cr3t-value-that-must-never-be-printed"

_STAND_IN = """\
#!/usr/bin/env python3
import json, os, sys
tool, args = os.path.basename(sys.argv[0]), sys.argv[1:]
path = os.environ["FAKE_STATE"]
state = json.load(open(path))
state["calls"].append([tool, *args])
if tool == "gh":
    if "git/ref/heads/main" in args[1]:
        print(state["tip"])
    else:
        run = {"path": ".github/workflows/ci.yml",
               "head_sha": os.environ["GITHUB_SHA"], "head_branch": "main", "event": "push",
               "status": "completed", "conclusion": state["ci"], "run_number": 1}
        print(json.dumps({"workflow_runs": [run]}))
elif tool == "gcloud" and args[:2] == ["run", "deploy"]:
    state["image"] = args[args.index("--image") + 1]
    pairs = args[args.index("--update-env-vars") + 1].split(",")
    state["env"].update(pair.split("=", 1) for pair in pairs)
    state["latest"] = "rev-2"
elif tool == "gcloud" and args[:3] == ["run", "services", "update-traffic"]:
    if not state["traffic_stuck"]:
        state["serving"] = state["latest"]
elif tool == "gcloud" and args[:3] == ["run", "services", "describe"]:
    if "--format=json" in args:
        env = [{"name": k, "value": v} for k, v in state["env"].items()]
        print(json.dumps({
            "spec": {"template": {"spec": {"containers": [{"image": state["image"], "env": env}]}}},
            "status": {"latestCreatedRevisionName": state["latest"], "latestReadyRevisionName": state["latest"],
                       "traffic": [{"revisionName": state["serving"], "percent": 100}]}}))
    else:
        print(state["url"])
json.dump(state, open(path, "w"))
"""


@pytest.fixture
def receiver_url() -> Iterator[str]:
    """Run the real receiver server on a loopback port.

    Yields:
        Its base URL.
    """
    import main as receiver_main
    import settings

    config = settings.load(
        {
            "DC_APP_ID": "Iv1test",
            "DC_WEBHOOK_SECRET": "test-secret",
            "DC_PRIVATE_KEY": "unused: an unsigned delivery never mints a token",
            "DC_ENGINE_REPOSITORY": "orrial/design_compare",
            "DC_ENGINE_SHA": _SHA,
            "DC_APP_BOT_LOGIN": "app[bot]",
        }
    )
    edge = receiver_main.make_edge(receiver_main.build_receiver(config))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), edge)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


def _rehearse(folder: Path, url: str, **changes: Any) -> tuple[str | None, str, dict[str, Any]]:
    """Run the workflow's shell steps in order, stopping at the first failure.

    Args:
        folder: Scratch folder for the stand-ins and their state.
        url: The service URL ``gcloud`` reports.
        **changes: Starting state that differs from a healthy deploy.

    Returns:
        The role of the failed step or ``None``, everything printed, and the stand-ins' final state.
    """
    tools = folder / "bin"
    tools.mkdir()
    for name in ("gh", "docker", "gcloud"):
        (tools / name).write_text(_STAND_IN, encoding="utf-8")
        (tools / name).chmod(0o755)
    state_file = folder / "state.json"
    state = {
        "calls": [],
        "tip": _SHA,
        "ci": "success",
        "image": "old:v10",
        "env": {"DC_PRIVATE_KEY": _SECRET},
        "latest": "rev-1",
        "serving": "rev-1",
        "traffic_stuck": False,
        "url": url,
    }
    state.update(changes)
    state_file.write_text(json.dumps(state), encoding="utf-8")

    workflow = _real_workflow()
    job = workflow["jobs"]["deploy"]
    # The runner's own variables stay (its Python needs its library path); the stand-ins come first.
    environment = os.environ | {
        "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}",
        "FAKE_STATE": str(state_file),
        "GITHUB_REF": "refs/heads/main",
        "GITHUB_SHA": _SHA,
        "GITHUB_REPOSITORY": "orrial/design_compare",
        "IMAGE": job["env"]["IMAGE"].replace("${{ github.sha }}", _SHA),
    }
    printed, failed = "", None
    for step in job["steps"]:
        if "run" not in step:
            continue
        script = folder / "step.sh"
        script.write_text(step["run"], encoding="utf-8")
        # The command GitHub runs for ``shell: bash``.
        done = subprocess.run(
            ["bash", "--noprofile", "--norc", "-eo", "pipefail", str(script)],
            cwd=_ROOT,
            env=environment | {name: "token" for name in step.get("env", {})},
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        printed += done.stdout + done.stderr
        if done.returncode != 0:
            failed = _kind(step)
            break
    return failed, printed, json.loads(state_file.read_text(encoding="utf-8"))


def _did(state: dict[str, Any]) -> list[str]:
    """Summarise the calls that change something.

    Args:
        state: The stand-ins' final state.

    Returns:
        A short name per changing call, in order.
    """
    names = []
    for call in state["calls"]:
        for name, words in (
            ("build", ["docker", "build"]),
            ("push", ["docker", "push"]),
            ("deploy", ["gcloud", "run", "deploy"]),
            ("move-traffic", ["gcloud", "run", "services", "update-traffic"]),
        ):
            if call[: len(words)] == words:
                names.append(name)
    return names


_POSIX = pytest.mark.skipif(os.name == "nt", reason="the workflow's shell and the stand-ins' shebang are POSIX")


@_POSIX
def test_rehearsal_a_tested_tip_goes_live(tmp_path: Path, receiver_url: str) -> None:
    """Every step passes, in order, and no setting is printed (R5–R8, R12)."""
    failed, printed, state = _rehearse(tmp_path, receiver_url)
    assert failed is None, printed
    assert _did(state) == ["build", "push", "deploy", "move-traffic"]
    assert state["serving"] == "rev-2"
    assert state["env"]["DC_ENGINE_SHA"] == _SHA
    assert state["env"]["DC_ENGINE_REPOSITORY"] == "orrial/design_compare"
    assert state["image"].endswith(f":{_SHA}")
    assert _SECRET not in printed


@_POSIX
@pytest.mark.parametrize(
    ("changes", "reason"),
    [({"ci": "failure"}, "did not pass"), ({"tip": "b" * 40}, "latest commit")],
    ids=["tests-failed", "not-the-tip"],
)
def test_rehearsal_a_refused_commit_changes_nothing(
    tmp_path: Path, receiver_url: str, changes: dict[str, str], reason: str
) -> None:
    """The guard stops the run before anything is built (R2, R3)."""
    failed, printed, state = _rehearse(tmp_path, receiver_url, **changes)
    assert failed == "guard", printed
    assert reason in printed
    assert _did(state) == []


@_POSIX
def test_rehearsal_traffic_that_stays_put_turns_the_run_red(tmp_path: Path, receiver_url: str) -> None:
    """A deploy that looks done but serves the old revision fails (R7)."""
    failed, printed, _ = _rehearse(tmp_path, receiver_url, traffic_stuck=True)
    assert failed == "serving", printed
    assert "0%" in printed
    assert _SECRET not in printed

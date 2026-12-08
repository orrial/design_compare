"""L2 suite: the dev campaign's workflow keeps to its rules (DC-33, stage 1; R-15).

``.github/workflows/dev-campaign.yml`` runs the slow end-to-end campaign by hand. It executes
test code on a runner, so the rules that keep ``ci.yml`` safe apply to it as well: a pinned image,
every action pinned to a commit, a read-only token, a time limit, no retries. On top of those it
must run **serially** (two engine runs at once corrupt each other's output folder) and must not
run on pull requests (it would break the 15-minute cap). No ``push`` trigger may remain: the
temporary one existed only to obtain the first CI run before the merge (a dispatched workflow
must be on the default branch) and was removed by DC-33's last commit. Each rule has a test
that breaks it and watches the check report it. Requirement and acceptance traces:
``.requirements/20261206T151156Z_dc33_dev_test_campaign_stage1/REQUIREMENTS.md``.
"""

from __future__ import annotations

import copy
import importlib.util
import re
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "dev-campaign.yml"
JOB = "campaign"
IMAGE = "ubuntu-26.04"
TASK_BRANCH = "dc33-dev-test-campaign"
LONGEST_MINUTES = 60


def _ci_contract() -> Any:
    """Load the CI contract suite by path, to reuse its pin check and path reader.

    Returns:
        The loaded module.
    """
    path = ROOT / "tests" / "integration" / "test_e2e_design_compare_ci_contract.py"
    spec = importlib.util.spec_from_file_location("ci_contract_for_dev_campaign", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


CI = _ci_contract()


def _steps(workflow: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the campaign job's steps.

    Args:
        workflow: The parsed workflow.

    Returns:
        The steps, in order; none when the job is missing.
    """
    return list(workflow.get("jobs", {}).get(JOB, {}).get("steps", []))


def check_campaign_workflow(workflow: dict[str, Any], text: str) -> list[str]:
    """Find what is wrong with the campaign workflow.

    Args:
        workflow: The parsed workflow.
        text: The workflow file's text, for the rules that read comments.

    Returns:
        A list of problems; empty when the workflow is right.
    """
    problems: list[str] = []
    triggers = workflow.get("on", {})

    # Triggers: by hand only; never a pull request; the temporary push trigger must not come back.
    if "workflow_dispatch" not in triggers:
        problems.append("the workflow must be dispatchable by hand")
    if "pull_request" in triggers:
        problems.append("the workflow must not run on pull_request: it takes about 40 minutes")
    if "push" in triggers:
        problems.append("a push trigger must not remain: the temporary one existed only for the first CI run")

    # One job, on the pinned image, with a time limit.
    jobs = workflow.get("jobs", {})
    if set(jobs) != {JOB}:
        problems.append(f"the workflow must have exactly the job {JOB}")
        return problems
    job = jobs[JOB]
    if job.get("runs-on") != IMAGE or "ubuntu-latest" in text:
        problems.append(f"the job must run on {IMAGE}, never ubuntu-latest")
    limit = job.get("timeout-minutes")
    if not (isinstance(limit, int) and 0 < limit <= LONGEST_MINUTES):
        problems.append(f"the job needs a timeout-minutes of 1 to {LONGEST_MINUTES}")

    # Least privilege and no second run at once.
    if workflow.get("permissions") != {"contents": "read"} or "permissions" in job:
        problems.append("the token must be exactly contents: read, set once for the whole workflow")
    concurrency = workflow.get("concurrency", {})
    if not concurrency.get("group") or concurrency.get("cancel-in-progress") is not True:
        problems.append("a concurrency group that cancels an older run is required")

    # Every action by commit, with its version in a comment.
    problems += CI.check_pins(text)

    # The toolchain goes in before the suites, at the versions CI uses.
    steps = _steps(workflow)
    pytest_at = next((i for i, s in enumerate(steps) if "python -m pytest" in str(s.get("run", ""))), -1)
    for label, marker in (
        ("Node", ("uses", "actions/setup-node@")),
        ("npm ci", ("run", "npm ci")),
        ("the Chromium install", ("run", "npx playwright install --with-deps chromium")),
    ):
        kind, needle = marker
        at = next((i for i, s in enumerate(steps) if needle in str(s.get(kind, ""))), -1)
        if not -1 < at < pytest_at:
            problems.append(f"{label} must be installed before the pytest step")
    if [s.get("with", {}).get("node-version") for s in steps if "setup-node@" in str(s.get("uses", ""))] != ["24"]:
        problems.append("Node must be pinned to 24")
    if [s.get("with", {}).get("python-version") for s in steps if "setup-python@" in str(s.get("uses", ""))] != ["3.12"]:
        problems.append("Python must be pinned to 3.12")

    # The campaign step: all of tests/campaign, serial, toolchain required, no retries.
    if pytest_at < 0:
        problems.append("the workflow must run python -m pytest")
        return problems
    step = steps[pytest_at]
    command = str(step["run"])
    if "tests/campaign" not in command:
        problems.append("the pytest step must run tests/campaign")
    elif re.search(r"tests/campaign[/\\]", command):
        problems.append("the pytest step must run the whole tests/campaign folder, not a file inside it")
    if re.search(r"(?<![\w-])-n\b|--numprocesses|--dist\b|xdist", command):
        problems.append("the pytest step must run serially: engine runs share one output folder")
    if "--retries" in text or "--reruns" in command or "rerun" in command.lower():
        problems.append("the workflow must not retry")
    if step.get("env", {}).get("DC_REQUIRE_TOOLCHAIN") != "1":
        problems.append("the pytest step must set DC_REQUIRE_TOOLCHAIN to 1, so a missing toolchain fails")
    folder = step.get("env", {}).get("DC_ACTUAL_OUTPUT_DIR", "")
    uploads = [s for s in steps if str(s.get("uses", "")).startswith("actions/upload-artifact@")]
    if not folder or (("failure()", folder) not in [(s.get("if"), s.get("with", {}).get("path")) for s in uploads]):
        problems.append("the pytest step's DC_ACTUAL_OUTPUT_DIR must be uploaded, only on failure")
    if any(s.get("if") != "failure()" for s in uploads):
        problems.append("every upload must run only on failure")

    # Every path a run block names must exist, so a rename cannot strand a reference.
    for each in steps:
        for token in CI._run_path_tokens(str(each.get("run", ""))):
            if not (ROOT / token).exists():
                problems.append(f"a run step references a missing path: {token}")
    return problems


def _real() -> tuple[dict[str, Any], str]:
    """Load the real workflow.

    Returns:
        The parsed workflow and its text.
    """
    text = WORKFLOW.read_text(encoding="utf-8")
    return yaml.safe_load(text), text


def test_the_committed_workflow_has_no_problems() -> None:
    """R-15: the real workflow satisfies every rule."""
    assert check_campaign_workflow(*_real()) == []


def test_the_campaign_directory_has_a_test_for_every_stage_one_case() -> None:
    """R-15: the workflow runs the whole folder, so the folder must hold the case files this task lists."""
    expected = {
        "test_stage1_matching.py",
        "test_stage1_seeds.py",
        "test_stage1_refresh.py",
        "test_stage1_broken_inputs.py",
        "test_stage1_injected_failures.py",
        "test_stage1_port_taken.py",
        "test_stage1_browser_without_measurement.py",
        "test_stage1_outside_requests.py",
        "test_stage1_repeatability.py",
        "test_stage1_scale.py",
    }
    assert expected <= {path.name for path in (ROOT / "tests" / "campaign").glob("test_*.py")}


def _mutations() -> list[tuple[str, Any]]:
    """List the ways the workflow can be broken.

    Returns:
        ``(id, mutate)`` pairs; ``mutate`` takes the parsed workflow and its text and returns broken copies.
    """

    def on_job(change: Any) -> Any:
        """Build a mutation that changes the campaign job."""

        def mutate(workflow: dict, text: str) -> tuple[dict, str]:
            """Apply the change to the job."""
            change(workflow["jobs"][JOB])
            return workflow, text

        return mutate

    def on_workflow(change: Any) -> Any:
        """Build a mutation that changes the workflow's top level."""

        def mutate(workflow: dict, text: str) -> tuple[dict, str]:
            """Apply the change to the workflow."""
            change(workflow)
            return workflow, text

        return mutate

    def pytest_step(workflow: dict) -> dict:
        """Find the pytest step."""
        return next(s for s in workflow["jobs"][JOB]["steps"] if "python -m pytest" in str(s.get("run", "")))

    def text_only(old: str, new: str) -> Any:
        """Build a mutation that changes the file's text and parses it again."""

        def mutate(workflow: dict, text: str) -> tuple[dict, str]:
            """Replace the text."""
            changed = text.replace(old, new)
            return yaml.safe_load(changed), changed

        return mutate

    return [
        ("not-dispatchable", on_workflow(lambda w: w["on"].pop("workflow_dispatch"))),
        ("on-pull-request", on_workflow(lambda w: w["on"].update(pull_request=None))),
        ("push-trigger-remains", on_workflow(lambda w: w["on"].update(push={"branches": [TASK_BRANCH]}))),
        ("floating-image", on_job(lambda j: j.update({"runs-on": "ubuntu-latest"}))),
        ("no-time-limit", on_job(lambda j: j.pop("timeout-minutes"))),
        ("too-long-a-limit", on_job(lambda j: j.update({"timeout-minutes": 360}))),
        ("write-token", on_workflow(lambda w: w.update(permissions={"contents": "write"}))),
        ("no-concurrency", on_workflow(lambda w: w.pop("concurrency"))),
        ("concurrency-not-cancelling", on_workflow(lambda w: w["concurrency"].update({"cancel-in-progress": False}))),
        ("floating-action", text_only("actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1", "actions/checkout@v4")),
        ("no-version-comment", text_only(" # v7.0.1", "")),
        ("parallel-run", on_job(lambda j: pytest_step({"jobs": {JOB: j}}).update(run="python -m pytest -n 4 tests/campaign"))),
        ("retries", text_only("--durations=15", "--durations=15 --reruns 2")),
        ("toolchain-not-required", on_job(lambda j: pytest_step({"jobs": {JOB: j}})["env"].update(DC_REQUIRE_TOOLCHAIN="0"))),
        ("only-part-of-the-campaign", on_job(lambda j: pytest_step({"jobs": {JOB: j}}).update(run="python -m pytest -q tests/campaign/test_stage1_seeds.py"))),
        ("missing-script", on_job(lambda j: j["steps"].append({"run": "python scripts/does_not_exist.py"}))),
        ("upload-always", on_job(lambda j: [s.pop("if") for s in j["steps"] if str(s.get("uses", "")).startswith("actions/upload-artifact@")])),
        ("old-node", text_only('node-version: "24"', 'node-version: "20"')),
        ("old-python", text_only('python-version: "3.12"', 'python-version: "3.9"')),
    ]


@pytest.mark.parametrize(("name", "mutate"), _mutations(), ids=[name for name, _ in _mutations()])
def test_each_rule_fails_when_it_is_broken(name: str, mutate: Any) -> None:
    """R-15: every way of breaking the workflow is reported, so no rule is decoration."""
    workflow, text = _real()
    broken, broken_text = mutate(copy.deepcopy(workflow), text)
    assert check_campaign_workflow(broken, broken_text), f"breaking the workflow by {name} was not reported"

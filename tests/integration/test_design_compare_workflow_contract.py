"""Contract tests for the reusable workflow, its caller and the dry run (DC-21, M6b).

The files checked here are agreements between this repository and parties
that update on their own schedule: GitHub (which runs the workflow), a
project that installed the caller, and the receiver that reads the
correlation record. Each ``check_*`` function returns the list of broken
rules, so every rule is proven twice: the committed file has none, and a
copy broken in that one way has some. The correlation script is also
executed with known values, and the sample project proves the engine
command end to end on a real local app. Traces to G1-G3 and G5-G11 in
``.requirements/20261127T194324Z_m6b_reusable_workflow/REQUIREMENTS.md``,
and to F1-F3, F5 and F6 of the hand-over (DC-32) in
``.requirements/20261203T145014Z_m6b_workflow_uploads/REQUIREMENTS.md``.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

_ROOT = Path(__file__).resolve().parents[2]
_ENGINE = _ROOT / "engine"
_SAMPLES = _ENGINE / "samples"
_REUSABLE = _ROOT / ".github" / "workflows" / "design-compare.yml"
_CI = _ROOT / ".github" / "workflows" / "ci.yml"
_CALLER = _ROOT / "app" / "templates" / "design-compare.caller.yml"
_SKELETON = _ROOT / "app" / "templates" / "design-compare.json"

#: The inputs the receiver dispatches; ``project_path`` is the workflow's own fifth.
_DISPATCH_INPUTS = ("installation_id", "repository", "pull_request_number", "pull_request_head_sha")
_ALL_INPUTS = (*_DISPATCH_INPUTS, "project_path")
#: The one runner image every job runs on, named by release so a migration cannot change what is measured (DC-22, A-3).
_IMAGE = "ubuntu-26.04"
_PINNED_ACTION = re.compile(r"^[^@\s]+@[0-9a-f]{40}$")
_PINNED_CALL = re.compile(
    r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/\.github/workflows/design-compare\.yml@[0-9a-f]{40}$"
)
#: The runner reads context names ignoring case; dumping ``github`` includes its token.
_SECRET = re.compile(
    r"\bsecrets\b|\bgithub\s*\.\s*token\b|\bgithub\s*\[\s*'token'\s*\]|\btojson\s*\(\s*github\s*\)",
    re.IGNORECASE,
)
_READ_ONLY = {"contents": "read"}
_GROUP = "design-compare-pr-${{ inputs.pull_request_number }}"
_RECORD_PATH = "${{ runner.temp }}/design-compare/correlation.json"
_HEREDOC_OPEN = "python3 - <<'PY'\n"
_HEREDOC_CLOSE = "\nPY\n"
#: The fifteen steps by position, each with every key it may have: any other key could switch a protection off.
_STEP_KEYS = (
    ("record", ["env", "if", "name", "run"]),
    ("upload", ["if", "name", "uses", "with"]),
    ("engine checkout", ["name", "uses", "with"]),
    ("project checkout", ["name", "uses", "with"]),
    ("python", ["name", "uses", "with"]),
    ("node", ["name", "uses", "with"]),
    ("npm ci", ["name", "run", "working-directory"]),
    ("browser", ["name", "run", "working-directory"]),
    ("uv", ["name", "uses", "with"]),
    ("app user", ["name", "run"]),
    ("engine", ["env", "id", "name", "run", "working-directory"]),
    ("test-results upload", ["if", "name", "uses", "with"]),
    ("report upload", ["if", "name", "uses", "with"]),
    ("comment upload", ["if", "name", "uses", "with"]),
    ("fidelity upload", ["if", "name", "uses", "with"]),
)
#: The hand-over (DC-32): per upload step, the artifact its reader looks for and the one file in it.
_HAND_OVER = (
    ("report upload", "design-compare-report", "design-report.html"),
    ("comment upload", "design-compare-comment", "comment.md"),
    ("fidelity upload", "design-compare-fidelity", "fidelity.json"),
)
_OUT_DIR = "${{ runner.temp }}/design-compare/report"
#: Results are uploaded after a failed engine step too, never after a cancel.
_NOT_CANCELLED = "${{ !cancelled() }}"
#: A green engine step must leave all three files; a failed one adds no second error.
_MISSING_RULE = "${{ steps.engine.outcome == 'success' && 'error' || 'ignore' }}"
_RETENTION_DAYS = 14
#: The check job's steps by position, each with every key it may have (DC-32, F5).
_CHECK_STEP_KEYS = (
    ("check engine checkout", ["name", "uses", "with"]),
    ("check project checkout", ["name", "uses", "with"]),
    ("check python", ["name", "uses", "with"]),
    ("check node", ["name", "uses", "with"]),
    ("check npm ci", ["name", "run", "working-directory"]),
    ("check browser", ["name", "run", "working-directory"]),
    ("check uv", ["name", "uses", "with"]),
    ("check app user", ["name", "run"]),
    ("plain run", ["env", "name", "run", "working-directory"]),
    ("design-compare-report download", ["name", "uses", "with"]),
    ("design-compare-comment download", ["name", "uses", "with"]),
    ("design-compare-fidelity download", ["name", "uses", "with"]),
    ("compare", ["name", "run"]),
)
#: uv's settings in both workflows (DC-25): no cache, matching the cache-mode none rule.
_UV_SETTINGS = {"enable-cache": False}
_DOWNLOAD_ACTION = "actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333"
_PLAIN_COMMAND = (
    'python "$GITHUB_WORKSPACE/engine/run.py"'
    ' --measure-dir "$RUNNER_TEMP/plain/measure"'
    ' --out-dir "$RUNNER_TEMP/plain/report"'
)
_COMPARE_COMMAND = 'python scripts/compare_dry_run_outputs.py "$RUNNER_TEMP/plain/report" "$RUNNER_TEMP/uploaded"'
_RECORD_ENV = {
    **{f"DC_INPUT_{name.upper()}": f"${{{{ inputs.{name} }}}}" for name in _ALL_INPUTS},
    "DC_ENGINE_REPOSITORY": "${{ job.workflow_repository }}",
    "DC_ENGINE_SHA": "${{ job.workflow_sha }}",
    "DC_RUN_ID": "${{ github.run_id }}",
    "DC_RUN_ATTEMPT": "${{ github.run_attempt }}",
    "DC_CORRELATION_RECORD": _RECORD_PATH,
}
_ENGINE_COMMAND = (
    'python "$GITHUB_WORKSPACE/design-compare-engine/engine/run.py"'
    ' --measure-dir "$RUNNER_TEMP/design-compare/measure"'
    ' --out-dir "$RUNNER_TEMP/design-compare/report"'
)
#: The app's user (DC-34): created before the engine step, given the project
#: checkout, and no sudo rights — the engine keeps its own permissions and
#: the results folder stays private to it. The check job's run dirs live
#: under $RUNNER_TEMP/plain, engine-made 0700, so it needs no chmod.
_APP_USER_COMMAND = (
    "sudo useradd -m dcapp\n"
    'sudo chown -R dcapp:dcapp "$GITHUB_WORKSPACE/project"\n'
    'sudo chmod 700 "$RUNNER_TEMP/design-compare"\n'
    "# Allow dcapp to traverse the runner home and workspace so uv resolves\n"
    "# absolute paths inside project/ (DC-67). /home/runner is drwxr-x--- so\n"
    "# others cannot traverse it at all; o+x adds only execute, not read.\n"
    'sudo chmod o+x /home/runner "$GITHUB_WORKSPACE"\n'
)
_CHECK_APP_USER_COMMAND = (
    "sudo useradd -m dcapp\n"
    'sudo chown -R dcapp:dcapp "$GITHUB_WORKSPACE/project"\n'
)
#: The machine marker's values (DC-16, M4b), pinned literally: the comment
#: the receiver posts opens with them, so the mapping cannot drift from the
#: receiver's own lines.
_ENGINE_ENV = {
    "DC_VERDICT_INSTALLATION_ID": "${{ inputs.installation_id }}",
    "DC_VERDICT_REPOSITORY": "${{ inputs.repository }}",
    "DC_VERDICT_PULL_REQUEST_NUMBER": "${{ inputs.pull_request_number }}",
    "DC_VERDICT_RUN_URL": "${{ github.server_url }}/${{ github.repository }}/actions/runs/${{ github.run_id }}",
    "DC_APP_USER": "dcapp",
}
_DRY_RUN_WITH = {
    "installation_id": "ci-dry-run",
    "repository": "${{ github.repository }}",
    "pull_request_number": "${{ format('{0}', github.event.pull_request.number) }}",
    "pull_request_head_sha": "${{ github.event.pull_request.head.sha }}",
    "project_path": "engine/samples",
}

#: The committed sample's result, pinned so that two platforms cannot drift apart unnoticed:
#: the design digest is unchanged by the measurable bundle, the judge compares the
#: sample's one marked screen (DC-13), and the staleness line is the same on any day
#: because the sample keeps no refresh manifest (DC-15).
_SAMPLE_OUTPUT = (
    "sample-canvas design digest 0ebd5ff3f455a1c3052b28aacfcf71c2bf01da779819f200406b57c90a66bb9e\n"
    "judge: 1 projects, 1 screens compared, 8 findings, 0 errors; regions cover 10.1% to 10.1% of each screen\n"
    "sample-canvas: export age unknown: no refresh manifest at refresh-manifests/sample-canvas.json\n"
)
_SAMPLE_PORT = 8765
_WAIT_SECONDS = 20.0
#: Longest a child interpreter may take before the test fails instead of hanging.
_CHILD_SECONDS = 60.0
#: Longest one of the two back-to-back real runs may take: a loaded laptop has needed over a minute.
_REAL_RUN_SECONDS = 300.0

#: A mutation's name, a fragment of the message it must be reported with, and the change.
Mutation = tuple[str, str, Callable[[dict], None]]


def _load(name: str, path: Path) -> ModuleType:
    """Load a repo module by path, the way every suite in this repo does.

    Args:
        name: The module name to register in ``sys.modules``.
        path: The file to load.

    Returns:
        The loaded module.
    """
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _load_run() -> ModuleType:
    """Load ``engine/run.py``, whose bare imports need the engine folder on the path.

    Returns:
        The loaded module.
    """
    sys.path.insert(0, str(_ENGINE))
    try:
        return _load("run_for_workflow_contract", _ENGINE / "run.py")
    finally:
        sys.path.pop(0)


RUN = _load_run()
CFG = RUN.config


def _yaml(path: Path) -> dict:
    """Parse a workflow file.

    Args:
        path: The workflow file.

    Returns:
        The parsed document, with YAML's boolean reading of ``on`` undone.
    """
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    if True in document:
        document["on"] = document.pop(True)
    return document


def _secret_references(node: Any) -> list[str]:
    """Find every key or string in a parsed document that touches a secret or the job token.

    Args:
        node: A parsed YAML node.

    Returns:
        One problem per offending key or string.
    """
    if isinstance(node, dict):
        return [problem for pair in node.items() for item in pair for problem in _secret_references(item)]
    if isinstance(node, list):
        return [problem for item in node for problem in _secret_references(item)]
    if isinstance(node, str) and _SECRET.search(node):
        return [f"touches a secret or the job token: {node!r}"]
    return []


def _expect(problems: list[str], label: str, actual: Any, expected: Any) -> None:
    """Record a problem when a value differs from the contract.

    Args:
        problems: The list to append to.
        label: What is being checked.
        actual: The value found.
        expected: The value required.
    """
    if actual != expected or type(actual) is not type(expected):
        problems.append(f"{label} must be {expected!r}, found {actual!r}")


def check_reusable(workflow: dict) -> list[str]:
    """List the broken rules of the reusable workflow.

    Args:
        workflow: The parsed reusable workflow.

    Returns:
        One message per broken rule; empty when the contract holds.
    """
    problems = _secret_references(workflow)
    triggers = workflow.get("on") or {}
    _expect(problems, "the trigger set", sorted(triggers), ["workflow_call"])
    inputs = (triggers.get("workflow_call") or {}).get("inputs") or {}
    _expect(problems, "the input set", sorted(inputs), sorted(_ALL_INPUTS))
    for name, spec in inputs.items():
        _expect(problems, f"input {name} type", spec.get("type"), "string")
        _expect(problems, f"input {name} required", spec.get("required"), name in _DISPATCH_INPUTS)
    _expect(problems, "project_path default", (inputs.get("project_path") or {}).get("default"), ".")

    # Closed key sets: `defaults`, a job `if` or `continue-on-error` would disarm the rules below.
    _expect(problems, "workflow keys", sorted(workflow), ["cache-mode", "jobs", "name", "on", "permissions"])
    # Least privilege, no cache, and concurrency in the one place GitHub documents.
    _expect(problems, "top-level permissions", workflow.get("permissions"), _READ_ONLY)
    _expect(problems, "top-level cache-mode", workflow.get("cache-mode"), "none")
    jobs = workflow.get("jobs") or {}
    _expect(problems, "the job set", sorted(jobs), ["compare"])
    job = jobs.get("compare") or {}
    _expect(problems, "job keys", sorted(job), ["concurrency", "runs-on", "steps", "timeout-minutes"])
    _expect(problems, "runs-on", job.get("runs-on"), _IMAGE)
    _expect(problems, "timeout-minutes", job.get("timeout-minutes"), 30)
    _expect(problems, "job concurrency", job.get("concurrency"), {"group": _GROUP, "cancel-in-progress": True})

    steps = job.get("steps") or []
    for step in steps:
        if "uses" in step and not _PINNED_ACTION.match(step["uses"]):
            problems.append(f"action not pinned to a full commit SHA: {step['uses']}")
        if "${{" in step.get("run", ""):
            problems.append("no expression may be expanded inside a run block; pass it through env")
    if len(steps) != len(_STEP_KEYS):
        return [*problems, f"the job must have exactly fifteen steps, found {len(steps)}"]
    return [*problems, *_step_problems(steps)]


def _step_problems(steps: list[dict]) -> list[str]:
    """List the broken rules of the fifteen steps, which are pinned by position.

    Args:
        steps: The job's fifteen steps.

    Returns:
        One message per broken rule.
    """
    problems: list[str] = []
    for (label, keys), step in zip(_STEP_KEYS, steps, strict=True):
        _expect(problems, f"{label} step keys", sorted(step), keys)
    record, upload, engine_checkout, project_checkout, python, node, npm_ci, browser, uv, app_user, engine, test_results_upload, *results = steps

    # The correlation record is written and uploaded before anything is downloaded.
    _expect(problems, "record step condition", record.get("if"), "always()")
    _expect(problems, "record step env", record.get("env"), _RECORD_ENV)
    script = record.get("run", "")
    # One terminator only: a second one would let shell commands in between.
    one_heredoc = script.startswith(_HEREDOC_OPEN) and script.endswith(_HEREDOC_CLOSE)
    if not (one_heredoc and script.count(_HEREDOC_CLOSE) == 1):
        problems.append("the record step must be exactly one inline python3 heredoc")
    _expect(problems, "upload step condition", upload.get("if"), "always()")
    _expect(problems, "upload action", upload.get("uses", "").split("@")[0], "actions/upload-artifact")
    _expect(
        problems,
        "upload settings",
        upload.get("with"),
        {"name": "design-compare-correlation", "path": _RECORD_PATH, "if-no-files-found": "error", "overwrite": True},
    )

    # Engine first, then the project, in sibling folders, neither keeping credentials.
    for label, step, repository, ref, folder in (
        ("engine", engine_checkout, "job.workflow_repository", "job.workflow_sha", "design-compare-engine"),
        ("project", project_checkout, "inputs.repository", "inputs.pull_request_head_sha", "project"),
    ):
        _expect(problems, f"{label} checkout action", step.get("uses", "").split("@")[0], "actions/checkout")
        _expect(
            problems,
            f"{label} checkout settings",
            step.get("with"),
            {
                "repository": f"${{{{ {repository} }}}}",
                "ref": f"${{{{ {ref} }}}}",
                "path": folder,
                "persist-credentials": False,
            },
        )

    _expect(problems, "python action", python.get("uses", "").split("@")[0], "actions/setup-python")
    _expect(problems, "python settings", python.get("with"), {"python-version": "3.12"})
    # The measuring stage's toolchain (DC-13): Node and the browser the
    # collector drives, installed in the engine's own folder. No cache: the
    # workflow's cache-mode is none, so setup-node gets no cache input.
    _expect(problems, "node action", node.get("uses", "").split("@")[0], "actions/setup-node")
    _expect(problems, "node settings", node.get("with"), {"node-version": "24"})
    _expect(problems, "npm ci command", npm_ci.get("run"), "npm ci --no-audit --no-fund")
    _expect(problems, "npm ci directory", npm_ci.get("working-directory"), "design-compare-engine/engine")
    _expect(problems, "browser command", browser.get("run"), "npx playwright install --with-deps chromium")
    _expect(problems, "browser directory", browser.get("working-directory"), "design-compare-engine/engine")
    # uv is not pre-installed on the runner image (DC-25); projects may call `uv run …`.
    _expect(problems, "uv action", uv.get("uses", "").split("@")[0], "astral-sh/setup-uv")
    _expect(problems, "uv settings", uv.get("with"), _UV_SETTINGS)
    # The app's user exists, owns the project checkout, and cannot reach the results.
    _expect(problems, "app user command", app_user.get("run"), _APP_USER_COMMAND)
    _expect(problems, "engine command", engine.get("run"), _ENGINE_COMMAND)
    _expect(problems, "engine directory", engine.get("working-directory"), "project/${{ inputs.project_path }}")
    _expect(problems, "engine step env", engine.get("env"), _ENGINE_ENV)
    # The uploads read this id: without it a missing file would pass a green run.
    _expect(problems, "engine step id", engine.get("id"), "engine")

    # Debug upload: test-results on engine failure only, not on cancel.
    _expect(
        problems,
        "test-results upload condition",
        test_results_upload.get("if"),
        "${{ !cancelled() && steps.engine.outcome == 'failure' }}",
    )
    _expect(problems, "test-results upload action", test_results_upload.get("uses"), upload.get("uses"))

    # One named file per artifact: the pull request's app can write into the report folder.
    for (label, artifact, file), step in zip(_HAND_OVER, results, strict=True):
        _expect(problems, f"{label} condition", step.get("if"), _NOT_CANCELLED)
        _expect(problems, f"{label} action", step.get("uses"), upload.get("uses"))
        _expect(
            problems,
            f"{label} settings",
            step.get("with"),
            {
                "name": artifact,
                "path": f"{_OUT_DIR}/{file}",
                "if-no-files-found": _MISSING_RULE,
                "overwrite": True,
                "retention-days": _RETENTION_DAYS,
            },
        )
    return problems


def render_caller(text: str, *, engine_repository: str, engine_sha: str) -> str:
    """Fill the caller template's two placeholders, as the receiver does.

    Args:
        text: The template's text.
        engine_repository: The engine's ``owner/repo``.
        engine_sha: The engine commit to pin.

    Returns:
        The caller workflow an installer receives.
    """
    return text.replace("__ENGINE_REPOSITORY__", engine_repository).replace("__ENGINE_SHA__", engine_sha)


def check_caller(workflow: dict) -> list[str]:
    """List the broken rules of a rendered caller workflow.

    Args:
        workflow: The parsed caller workflow.

    Returns:
        One message per broken rule; empty when the contract holds.
    """
    problems = _secret_references(workflow)
    optional = {"cache-mode", "permissions"}
    _expect(problems, "workflow keys", sorted(set(workflow) - optional), ["jobs", "name", "on", "run-name"])
    triggers = workflow.get("on") or {}
    _expect(problems, "the trigger set", sorted(triggers), ["workflow_dispatch"])
    inputs = (triggers.get("workflow_dispatch") or {}).get("inputs") or {}
    _expect(problems, "the input set", sorted(inputs), sorted(_DISPATCH_INPUTS))
    for name, spec in inputs.items():
        _expect(problems, f"input {name} type", spec.get("type"), "string")
        _expect(problems, f"input {name} required", spec.get("required"), True)
    run_name = workflow.get("run-name") or ""
    for name in ("pull_request_number", "pull_request_head_sha"):
        if f"${{{{ inputs.{name} }}}}" not in run_name:
            problems.append(f"run-name must carry the {name} input")

    _expect(problems, "top-level permissions", workflow.get("permissions", _READ_ONLY), _READ_ONLY)
    _expect(problems, "top-level cache-mode", workflow.get("cache-mode", "none"), "none")
    jobs = workflow.get("jobs") or {}
    if len(jobs) != 1:
        return [*problems, f"the caller must have exactly one job, found {len(jobs)}"]
    job = next(iter(jobs.values()))
    # No concurrency (the called workflow owns the group), no condition, no tolerated failure.
    _expect(problems, "calling job keys", sorted(job), ["cache-mode", "permissions", "uses", "with"])
    _expect(problems, "calling job permissions", job.get("permissions"), _READ_ONLY)
    _expect(problems, "calling job cache-mode", job.get("cache-mode"), "none")
    if not _PINNED_CALL.match(job.get("uses", "")):
        problems.append(f"the engine call must be pinned to a full commit SHA: {job.get('uses')!r}")
    _expect(
        problems,
        "forwarded inputs",
        job.get("with"),
        {name: f"${{{{ inputs.{name} }}}}" for name in _DISPATCH_INPUTS},
    )
    return problems


def check_dry_run(ci: dict) -> list[str]:
    """List the broken rules of the CI job that calls the reusable workflow.

    Args:
        ci: The parsed CI workflow.

    Returns:
        One message per broken rule; empty when the contract holds.
    """
    job = (ci.get("jobs") or {}).get("design-compare-dry-run")
    if job is None:
        return ["ci.yml has no design-compare-dry-run job"]
    problems = _secret_references(job)
    _expect(problems, "dry run keys", sorted(job), ["cache-mode", "if", "needs", "permissions", "uses", "with"])
    _expect(problems, "dry run cache-mode", job.get("cache-mode"), "none")
    _expect(problems, "dry run condition", job.get("if"), "github.event_name == 'pull_request'")
    _expect(problems, "dry run permissions", job.get("permissions"), _READ_ONLY)
    _expect(problems, "dry run needs", job.get("needs"), ["unit-and-contract-tests"])
    _expect(problems, "dry run call", job.get("uses"), "$/.github/workflows/design-compare.yml")
    _expect(problems, "dry run inputs", job.get("with"), _DRY_RUN_WITH)
    return problems


def _plain_env() -> dict[str, str]:
    """Derive the run values the plain run needs from what the dry run hands the engine.

    Returns:
        The engine step's mapping with every workflow input replaced by the dry run's value.
    """
    values = {}
    for name, mapped in _ENGINE_ENV.items():
        match = re.fullmatch(r"\$\{\{ inputs\.(\w+) \}\}", mapped)
        values[name] = _DRY_RUN_WITH[match.group(1)] if match else mapped
    return values


def check_dry_run_check(ci: dict) -> list[str]:
    """List the broken rules of the CI job that proves the hand-over (DC-32, F5).

    The job runs the engine on its own, downloads what the dry run uploaded
    and compares the two. A job that can be skipped, that compares a folder
    with itself or that runs the engine with other values would pass while
    proving nothing, so every step is pinned.

    Args:
        ci: The parsed CI workflow.

    Returns:
        One message per broken rule; empty when the contract holds.
    """
    job = (ci.get("jobs") or {}).get("design-compare-dry-run-check")
    if job is None:
        return ["ci.yml has no design-compare-dry-run-check job"]
    problems = _secret_references(job)
    keys = ["cache-mode", "if", "needs", "permissions", "runs-on", "steps", "timeout-minutes"]
    _expect(problems, "check job keys", sorted(job), keys)
    _expect(problems, "check condition", job.get("if"), "github.event_name == 'pull_request'")
    _expect(problems, "check needs", job.get("needs"), ["design-compare-dry-run"])
    _expect(problems, "check permissions", job.get("permissions"), _READ_ONLY)
    _expect(problems, "check cache-mode", job.get("cache-mode"), "none")
    _expect(problems, "check runs-on", job.get("runs-on"), _IMAGE)
    _expect(problems, "check timeout-minutes", job.get("timeout-minutes"), 15)

    steps = job.get("steps") or []
    for step in steps:
        if "uses" in step and not _PINNED_ACTION.match(step["uses"]):
            problems.append(f"action not pinned to a full commit SHA: {step['uses']}")
        if "${{" in step.get("run", ""):
            problems.append("no expression may be expanded inside a run block; pass it through env")
    if len(steps) != len(_CHECK_STEP_KEYS):
        return [*problems, f"the check job must have exactly thirteen steps, found {len(steps)}"]
    for (label, step_keys), step in zip(_CHECK_STEP_KEYS, steps, strict=True):
        _expect(problems, f"{label} step keys", sorted(step), step_keys)
    engine, project, python, node, npm_ci, browser, uv, app_user, plain, *downloads, compare = steps

    # The same toolchain as the dry run, from the reusable workflow itself: two versions could disagree.
    used = _yaml(_REUSABLE)["jobs"]["compare"]["steps"]
    for label, step, original in (("check engine checkout", engine, used[2]), ("check project checkout", project, used[3])):
        _expect(problems, f"{label} action", step.get("uses"), original["uses"])
    for label, step, original in (("check python", python, used[4]), ("check node", node, used[5])):
        _expect(problems, f"{label} action", step.get("uses"), original["uses"])
        _expect(problems, f"{label} settings", step.get("with"), original["with"])
    for label, step, original in (("check npm ci", npm_ci, used[6]), ("check browser", browser, used[7])):
        _expect(problems, f"{label} command", step.get("run"), original["run"])
        _expect(problems, f"{label} directory", step.get("working-directory"), "engine")
    # uv comes from the reusable workflow itself, so the two cannot disagree (DC-25).
    _expect(problems, "check uv action", uv.get("uses"), used[8]["uses"])
    _expect(problems, "check uv settings", uv.get("with"), used[8]["with"])

    # The engine at the merge commit and the project at the head, as in the dry run.
    _expect(problems, "check engine checkout settings", engine.get("with"), {"persist-credentials": False})
    _expect(
        problems,
        "check project checkout settings",
        project.get("with"),
        {"ref": _DRY_RUN_WITH["pull_request_head_sha"], "path": "project", "persist-credentials": False},
    )

    _expect(problems, "plain run directory", plain.get("working-directory"), f"project/{_DRY_RUN_WITH['project_path']}")
    # The same user wall as the reusable workflow: the plain run must prove
    # the hardened path, not a same-uid shortcut.
    _expect(problems, "check app user command", app_user.get("run"), _CHECK_APP_USER_COMMAND)
    _expect(problems, "plain run command", plain.get("run"), _PLAIN_COMMAND)
    _expect(problems, "plain run values", plain.get("env"), _plain_env())

    # One folder per artifact, none of them the run's own: the plain run clears its out-dir.
    for (_, artifact, _), step in zip(_HAND_OVER, downloads, strict=True):
        _expect(problems, f"{artifact} download action", step.get("uses"), _DOWNLOAD_ACTION)
        _expect(
            problems,
            f"{artifact} download settings",
            step.get("with"),
            {"name": artifact, "path": f"${{{{ runner.temp }}}}/uploaded/{artifact}"},
        )
    _expect(problems, "compare command", compare.get("run"), _COMPARE_COMMAND)
    return problems


def check_correlation_record(record: dict) -> list[str]:
    """List how a record written for the known test run departs from what the receiver reads.

    Args:
        record: The record the committed script wrote with the ``_KNOWN_RUN`` values.

    Returns:
        One message per broken rule; empty when the contract holds.
    """
    problems: list[str] = []
    inputs = {name: _KNOWN_RUN[f"DC_INPUT_{name.upper()}"] for name in _ALL_INPUTS}
    fields = sorted([*_DISPATCH_INPUTS, "engine", "inputs", "run", "schema_version"])
    _expect(problems, "record fields", sorted(record), fields)
    _expect(problems, "record schema_version", record.get("schema_version"), 1)
    for name in _DISPATCH_INPUTS:
        _expect(problems, f"record {name}", record.get(name), inputs[name])
    _expect(problems, "record inputs", record.get("inputs"), inputs)
    engine = {"repository": _KNOWN_RUN["DC_ENGINE_REPOSITORY"], "sha": _KNOWN_RUN["DC_ENGINE_SHA"]}
    _expect(problems, "record engine", record.get("engine"), engine)
    # Numbers are checked one by one: inside a mapping, 2.0 would pass for 2.
    run = record.get("run") or {}
    _expect(problems, "record run fields", sorted(run), ["attempt", "id"])
    _expect(problems, "record run id", run.get("id"), int(_KNOWN_RUN["DC_RUN_ID"]))
    _expect(problems, "record run attempt", run.get("attempt"), int(_KNOWN_RUN["DC_RUN_ATTEMPT"]))
    return problems


def check_skeleton(skeleton: dict, sample: dict) -> list[str]:
    """List how the config skeleton departs from the shape of the sample config.

    Args:
        skeleton: The parsed skeleton.
        sample: The parsed sample project config.

    Returns:
        One message per difference.
    """

    def shape(value: Any) -> Any:
        """Reduce a JSON value to its keys and value types.

        Args:
            value: A parsed JSON value.

        Returns:
            The same structure with every scalar replaced by its type name.
        """
        if isinstance(value, dict):
            return {key: shape(item) for key, item in value.items()}
        if isinstance(value, list):
            return [shape(item) for item in value]
        return type(value).__name__

    problems: list[str] = []
    _expect(problems, "skeleton shape", shape(skeleton), shape(sample))
    _expect(problems, "skeleton schema_version", skeleton.get("schema_version"), sample.get("schema_version"))
    return problems


# Mutations: each breaks exactly one rule on a copy of a committed file.


def _job(workflow: dict) -> dict:
    """Return the reusable workflow's job.

    Args:
        workflow: The parsed reusable workflow.

    Returns:
        The ``compare`` job.
    """
    return workflow["jobs"]["compare"]


def _step(workflow: dict, position: int) -> dict:
    """Return one step of the reusable workflow's job.

    Args:
        workflow: The parsed reusable workflow.
        position: The step's position.

    Returns:
        The step.
    """
    return _job(workflow)["steps"][position]


def _call_inputs(workflow: dict) -> dict:
    """Return the reusable workflow's declared inputs.

    Args:
        workflow: The parsed reusable workflow.

    Returns:
        The inputs mapping.
    """
    return workflow["on"]["workflow_call"]["inputs"]


def _move(steps: list, source: int, target: int) -> None:
    """Move one step to another position.

    Args:
        steps: The step list.
        source: The position to take the step from.
        target: The position to put it at.
    """
    steps.insert(target, steps.pop(source))


_SECRET_USE = "touches a secret or the job token"
_NOT_PINNED = "action not pinned to a full commit SHA"
_OTHER_ACTION = "actions/cache@" + "a" * 40


def _engine_env(value: str) -> Callable[[dict], None]:
    """Build a mutation that hands the engine step one environment value.

    Args:
        value: The value to hand over.

    Returns:
        The mutation.
    """
    return lambda w: _step(w, 10).update(env={"KEY": value})


def _second_heredoc(workflow: dict) -> None:
    """Slip a shell command between two heredocs, keeping the block's first and last lines.

    Args:
        workflow: The parsed reusable workflow.
    """
    run = _step(workflow, 0)["run"]
    _step(workflow, 0)["run"] = run[: -len(_HEREDOC_CLOSE)] + "\nPY\necho extra\n: <<'PY'" + _HEREDOC_CLOSE


_REUSABLE_MUTATIONS: list[Mutation] = [
    ("push-trigger", "the trigger set", lambda w: w["on"].update(push=None)),
    (
        "number-input",
        "input pull_request_number type",
        lambda w: _call_inputs(w)["pull_request_number"].update(type="number"),
    ),
    ("optional-input", "input repository required", lambda w: _call_inputs(w)["repository"].update(required=False)),
    (
        "extra-input",
        "the input set",
        lambda w: _call_inputs(w).update(engine_ref={"type": "string", "required": False}),
    ),
    ("project-path-default", "project_path default", lambda w: _call_inputs(w)["project_path"].update(default="app")),
    ("default-shell", "workflow keys", lambda w: w.update(defaults={"run": {"shell": "true {0}"}})),
    ("permissions-removed", "top-level permissions", lambda w: w.pop("permissions")),
    ("permissions-widened", "top-level permissions", lambda w: w.update(permissions={"contents": "write"})),
    ("job-permissions", "job keys", lambda w: _job(w).update(permissions={"contents": "write"})),
    ("cache-mode-removed", "top-level cache-mode", lambda w: w.pop("cache-mode")),
    ("cache-mode-widened", "top-level cache-mode", lambda w: w.update({"cache-mode": "write"})),
    ("job-cache-mode", "job keys", lambda w: _job(w).update({"cache-mode": "write"})),
    ("concurrency-removed", "job concurrency", lambda w: _job(w).pop("concurrency")),
    ("concurrency-moved", "job concurrency", lambda w: w.update(concurrency=_job(w).pop("concurrency"))),
    ("concurrency-also-top-level", "workflow keys", lambda w: w.update(concurrency="design-compare")),
    (
        "concurrency-per-run",
        "job concurrency",
        lambda w: _job(w)["concurrency"].update(group="dc-${{ github.run_id }}"),
    ),
    (
        "concurrency-no-cancel",
        "job concurrency",
        lambda w: _job(w)["concurrency"].update({"cancel-in-progress": False}),
    ),
    ("second-job", "the job set", lambda w: w["jobs"].update(extra={"runs-on": "ubuntu-latest", "steps": []})),
    ("job-conditional", "job keys", lambda w: _job(w).update({"if": "false"})),
    ("job-failure-tolerated", "job keys", lambda w: _job(w).update({"continue-on-error": True})),
    ("job-default-shell", "job keys", lambda w: _job(w).update(defaults={"run": {"shell": "true {0}"}})),
    ("runner-changed", "runs-on", lambda w: _job(w).update({"runs-on": "self-hosted"})),
    ("no-timeout", "job keys", lambda w: _job(w).pop("timeout-minutes")),
    ("timeout-raised", "timeout-minutes must be", lambda w: _job(w).update({"timeout-minutes": 360})),
    ("action-on-tag", _NOT_PINNED, lambda w: _step(w, 2).update(uses="actions/checkout@v7")),
    ("action-on-release", _NOT_PINNED, lambda w: _step(w, 1).update(uses="actions/upload-artifact@v7.0.2")),
    ("secret-dot", _SECRET_USE, _engine_env("${{ secrets.KEY }}")),
    ("secret-bracket", _SECRET_USE, _engine_env("${{ secrets['KEY'] }}")),
    ("secret-all", _SECRET_USE, _engine_env("${{ toJSON(secrets) }}")),
    ("secret-uppercase", _SECRET_USE, _engine_env("${{ SECRETS.KEY }}")),
    ("job-token", _SECRET_USE, _engine_env("${{ github.token }}")),
    ("job-token-mixed-case", _SECRET_USE, _engine_env("${{ github.Token }}")),
    ("github-context-dumped", _SECRET_USE, _engine_env("${{ toJSON(github) }}")),
    (
        "expression-in-run",
        "no expression may be expanded",
        lambda w: _step(w, 10).update(run="echo ${{ inputs.repository }}"),
    ),
    (
        "engine-env-mapping-drifts",
        "engine step env",
        lambda w: _step(w, 10)["env"].update({"DC_VERDICT_RUN_URL": "${{ github.event.html_url }}"}),
    ),
    (
        "engine-env-loses-a-var",
        "engine step env",
        lambda w: _step(w, 10)["env"].pop("DC_VERDICT_INSTALLATION_ID"),
    ),
    (
        "engine-env-loses-app-user",
        "engine step env",
        lambda w: _step(w, 10)["env"].pop("DC_APP_USER"),
    ),
    (
        "expression-in-record",
        "no expression may be expanded",
        lambda w: _step(w, 0).update(
            run=_step(w, 0)["run"].replace("import json", "import json  # ${{ inputs.repository }}")
        ),
    ),
    ("failure-tolerated", "engine step keys", lambda w: _step(w, 10).update({"continue-on-error": True})),
    ("engine-shell-swapped", "engine step keys", lambda w: _step(w, 10).update(shell="true {0}")),
    ("record-shell-swapped", "record step keys", lambda w: _step(w, 0).update(shell="true {0}")),
    ("record-not-always", "record step condition", lambda w: _step(w, 0).pop("if")),
    (
        "record-miswired",
        "record step env",
        lambda w: _step(w, 0)["env"].update(DC_INPUT_REPOSITORY="${{ github.repository }}"),
    ),
    ("record-not-heredoc", "inline python3 heredoc", lambda w: _step(w, 0).update(run="python3 record.py\n")),
    ("record-second-heredoc", "inline python3 heredoc", _second_heredoc),
    ("upload-not-always", "upload step condition", lambda w: _step(w, 1).pop("if")),
    ("upload-other-action", "upload action", lambda w: _step(w, 1).update(uses=_OTHER_ACTION)),
    (
        "upload-tolerates-missing",
        "upload settings",
        lambda w: _step(w, 1)["with"].update({"if-no-files-found": "warn"}),
    ),
    ("upload-no-overwrite", "upload settings", lambda w: _step(w, 1)["with"].update(overwrite=False)),
    ("artifact-renamed", "upload settings", lambda w: _step(w, 1)["with"].update(name="correlation")),
    ("record-file-renamed", "upload settings", lambda w: _step(w, 1)["with"].update(path="correlation.json")),
    ("checkout-before-record", "record step condition", lambda w: _move(_job(w)["steps"], 2, 0)),
    ("engine-other-action", "engine checkout action", lambda w: _step(w, 2).update(uses=_OTHER_ACTION)),
    ("engine-on-branch", "engine checkout settings", lambda w: _step(w, 2)["with"].update(ref="main")),
    ("engine-on-caller-sha", "engine checkout settings", lambda w: _step(w, 2)["with"].update(ref="${{ github.sha }}")),
    ("engine-folder-moved", "engine checkout settings", lambda w: _step(w, 2)["with"].update(path="project/engine")),
    ("engine-keeps-credentials", "engine checkout settings", lambda w: _step(w, 2)["with"].pop("persist-credentials")),
    ("project-other-action", "project checkout action", lambda w: _step(w, 3).update(uses=_OTHER_ACTION)),
    ("project-off-pr-head", "project checkout settings", lambda w: _step(w, 3)["with"].update(ref="${{ github.sha }}")),
    ("project-folder-moved", "project checkout settings", lambda w: _step(w, 3)["with"].update(path=".")),
    (
        "project-keeps-credentials",
        "project checkout settings",
        lambda w: _step(w, 3)["with"].update({"persist-credentials": True}),
    ),
    ("checkouts-swapped", "engine checkout settings", lambda w: _move(_job(w)["steps"], 3, 2)),
    ("python-other-action", "python action", lambda w: _step(w, 4).update(uses=_OTHER_ACTION)),
    ("python-moved", "python settings", lambda w: _step(w, 4)["with"].update({"python-version": "3.13"})),
    ("step-removed", "exactly fifteen steps", lambda w: _job(w)["steps"].pop()),
    ("step-added", "exactly fifteen steps", lambda w: _job(w)["steps"].append({"run": "echo done"})),
    ("engine-id-removed", "engine step keys", lambda w: _step(w, 10).pop("id")),
    ("engine-id-renamed", "engine step id", lambda w: _step(w, 10).update(id="run")),
    ("upload-before-engine", "engine step keys", lambda w: _move(_job(w)["steps"], 11, 10)),
    (
        "uv-step-removed",
        "exactly fifteen steps",
        lambda w: _job(w)["steps"].pop(8),
    ),
    ("uv-not-pinned", _NOT_PINNED, lambda w: _step(w, 8).update(uses="astral-sh/setup-uv@v10")),
    ("uv-cache-enabled", "uv settings", lambda w: _step(w, 8)["with"].update({"enable-cache": True})),
    (
        "uv-after-engine",
        "uv step keys",
        lambda w: _move(_job(w)["steps"], 8, 11),
    ),
    (
        "app-user-step-removed",
        "exactly fifteen steps",
        lambda w: _job(w)["steps"].pop(9),
    ),
    (
        "app-user-after-engine",
        "app user step keys",
        lambda w: _move(_job(w)["steps"], 9, 10),
    ),
    (
        "app-user-failure-tolerated",
        "app user step keys",
        lambda w: _step(w, 9).update({"continue-on-error": True}),
    ),
    (
        "app-user-skips-handover",
        "app user command",
        lambda w: _step(w, 9).update(run="sudo useradd -m dcapp\n"),
    ),
    (
        "report-artifact-renamed",
        "report upload settings",
        lambda w: _step(w, 12)["with"].update(name="report"),
    ),
    (
        "comment-artifact-renamed",
        "comment upload settings",
        lambda w: _step(w, 13)["with"].update(name="comment"),
    ),
    (
        "fidelity-artifact-renamed",
        "fidelity upload settings",
        lambda w: _step(w, 14)["with"].update(name="fidelity"),
    ),
    ("report-whole-folder", "report upload settings", lambda w: _step(w, 12)["with"].update(path=_OUT_DIR)),
    (
        "comment-wildcard",
        "comment upload settings",
        lambda w: _step(w, 13)["with"].update(path=f"{_OUT_DIR}/*.md"),
    ),
    (
        "retention-lengthened",
        "report upload settings",
        lambda w: _step(w, 12)["with"].update({"retention-days": 90}),
    ),
    (
        "retention-dropped",
        "comment upload settings",
        lambda w: _step(w, 13)["with"].pop("retention-days"),
    ),
    (
        "result-no-overwrite",
        "fidelity upload settings",
        lambda w: _step(w, 14)["with"].pop("overwrite"),
    ),
    (
        "missing-result-ignored",
        "report upload settings",
        lambda w: _step(w, 12)["with"].update({"if-no-files-found": "ignore"}),
    ),
    (
        "missing-result-always-error",
        "comment upload settings",
        lambda w: _step(w, 13)["with"].update({"if-no-files-found": "error"}),
    ),
    (
        "hidden-files-included",
        "fidelity upload settings",
        lambda w: _step(w, 14)["with"].update({"include-hidden-files": True}),
    ),
    ("result-upload-on-cancel", "report upload condition", lambda w: _step(w, 12).update({"if": "always()"})),
    ("result-upload-condition-dropped", "comment upload step keys", lambda w: _step(w, 13).pop("if")),
    (
        "result-upload-tolerated",
        "fidelity upload step keys",
        lambda w: _step(w, 14).update({"continue-on-error": True}),
    ),
    ("result-upload-other-action", "report upload action", lambda w: _step(w, 12).update(uses=_OTHER_ACTION)),
    ("result-upload-on-tag", _NOT_PINNED, lambda w: _step(w, 13).update(uses="actions/upload-artifact@v7")),
    ("engine-other-script", "engine command", lambda w: _step(w, 10).update(run="python project/run.py")),
    (
        "outputs-inside-project",
        "engine command",
        lambda w: _step(w, 10).update(run=_step(w, 10)["run"].replace("$RUNNER_TEMP/design-compare/report", "report")),
    ),
    ("engine-other-directory", "engine directory", lambda w: _step(w, 10).update({"working-directory": "project"})),
    ("engine-conditional", "engine step keys", lambda w: _step(w, 10).update({"if": "false"})),
    ("node-not-pinned", _NOT_PINNED, lambda w: _step(w, 5).update(uses="actions/setup-node@v5")),
    ("node-version-drift", "node settings", lambda w: _step(w, 5)["with"].update({"node-version": "20"})),
    ("npm-in-the-project", "npm ci directory", lambda w: _step(w, 6).update({"working-directory": "project"})),
    ("browser-after-engine", "browser step keys", lambda w: _move(_job(w)["steps"], 7, 11)),
    ("browser-other-flags", "browser command", lambda w: _step(w, 7).update(run="npx playwright install chromium")),
]


def _check_job(ci: dict) -> dict:
    """Return the CI workflow's hand-over check job.

    Args:
        ci: The parsed CI workflow.

    Returns:
        The ``design-compare-dry-run-check`` job.
    """
    return ci["jobs"]["design-compare-dry-run-check"]


def _check_step(ci: dict, position: int) -> dict:
    """Return one step of the check job.

    Args:
        ci: The parsed CI workflow.
        position: The step's position.

    Returns:
        The step.
    """
    return _check_job(ci)["steps"][position]


_CHECK_MUTATIONS: list[Mutation] = [
    ("job-removed", "no design-compare-dry-run-check job", lambda w: w["jobs"].pop("design-compare-dry-run-check")),
    ("runs-on-push", "check job keys", lambda w: _check_job(w).pop("if")),
    ("conditional-off", "check condition", lambda w: _check_job(w).update({"if": "false"})),
    ("needs-dropped", "check needs", lambda w: _check_job(w).update(needs=["unit-and-contract-tests"])),
    ("permissions-widened", "check permissions", lambda w: _check_job(w).update(permissions="write-all")),
    ("cache-mode-widened", "check cache-mode", lambda w: _check_job(w).update({"cache-mode": "write"})),
    ("no-timeout", "check job keys", lambda w: _check_job(w).pop("timeout-minutes")),
    ("failure-tolerated", "check job keys", lambda w: _check_job(w).update({"continue-on-error": True})),
    ("secret-used", _SECRET_USE, lambda w: _check_step(w, 8)["env"].update(KEY="${{ secrets.KEY }}")),
    ("action-on-tag", _NOT_PINNED, lambda w: _check_step(w, 0).update(uses="actions/checkout@v7")),
    (
        "expression-in-run",
        "no expression may be expanded",
        lambda w: _check_step(w, 12).update(run="echo ${{ github.repository }}"),
    ),
    ("compare-removed", "exactly thirteen steps", lambda w: _check_job(w)["steps"].pop()),
    ("compare-tolerated", "compare step keys", lambda w: _check_step(w, 12).update({"continue-on-error": True})),
    ("download-skipped", "design-compare-comment download step keys", lambda w: _check_step(w, 10).update({"if": "false"})),
    (
        "check-uv-removed",
        "exactly thirteen steps",
        lambda w: _check_job(w)["steps"].pop(6),
    ),
    ("check-uv-cache-enabled", "check uv settings", lambda w: _check_step(w, 6)["with"].update({"enable-cache": True})),
    (
        "check-app-user-removed",
        "exactly thirteen steps",
        lambda w: _check_job(w)["steps"].pop(7),
    ),
    (
        "check-app-user-tolerated",
        "check app user step keys",
        lambda w: _check_step(w, 7).update({"continue-on-error": True}),
    ),
    (
        "check-app-user-skips-handover",
        "check app user command",
        lambda w: _check_step(w, 7).update(run="sudo useradd -m dcapp\n"),
    ),
    ("engine-keeps-credentials", "check engine checkout settings", lambda w: _check_step(w, 0)["with"].clear()),
    (
        "project-at-merge-commit",
        "check project checkout settings",
        lambda w: _check_step(w, 1)["with"].update(ref="${{ github.sha }}"),
    ),
    ("python-drifts", "check python settings", lambda w: _check_step(w, 2)["with"].update({"python-version": "3.13"})),
    ("node-drifts", "check node settings", lambda w: _check_step(w, 3)["with"].update({"node-version": "22"})),
    ("deps-differ", "check npm ci command", lambda w: _check_step(w, 4).update(run="npm install")),
    ("browser-differs", "check browser command", lambda w: _check_step(w, 5).update(run="npx playwright install")),
    ("plain-run-other-project", "plain run directory", lambda w: _check_step(w, 8).update({"working-directory": "."})),
    (
        "plain-run-into-the-downloads",
        "plain run command",
        lambda w: _check_step(w, 8).update(run=_check_step(w, 8)["run"].replace("plain/report", "uploaded")),
    ),
    ("plain-run-lost-a-value", "plain run values", lambda w: _check_step(w, 8)["env"].pop("DC_VERDICT_RUN_URL")),
    (
        "plain-run-loses-app-user",
        "plain run values",
        lambda w: _check_step(w, 8)["env"].pop("DC_APP_USER"),
    ),
    (
        "download-renamed",
        "design-compare-report download settings",
        lambda w: _check_step(w, 9)["with"].update(name="report"),
    ),
    (
        "download-shared-folder",
        "design-compare-fidelity download settings",
        lambda w: _check_step(w, 11)["with"].update(path="${{ runner.temp }}/plain/report"),
    ),
    (
        "download-other-action",
        "design-compare-comment download action",
        lambda w: _check_step(w, 10).update(uses=_OTHER_ACTION),
    ),
    (
        "other-runner",
        "check runs-on",
        lambda w: _check_job(w).update({"runs-on": "self-hosted"}),
    ),
    (
        "timeout-lengthened",
        "check timeout-minutes",
        lambda w: _check_job(w).update({"timeout-minutes": 360}),
    ),
    (
        "engine-checkout-swapped",
        "check engine checkout action",
        lambda w: _check_step(w, 0).update(uses=_OTHER_ACTION),
    ),
    (
        "project-checkout-swapped",
        "check project checkout action",
        lambda w: _check_step(w, 1).update(uses=_OTHER_ACTION),
    ),
    (
        "python-action-swapped",
        "check python action",
        lambda w: _check_step(w, 2).update(uses=_OTHER_ACTION),
    ),
    (
        "node-action-swapped",
        "check node action",
        lambda w: _check_step(w, 3).update(uses=_OTHER_ACTION),
    ),
    (
        "deps-elsewhere",
        "check npm ci directory",
        lambda w: _check_step(w, 4).update({"working-directory": "."}),
    ),
    (
        "browser-elsewhere",
        "check browser directory",
        lambda w: _check_step(w, 5).update({"working-directory": "."}),
    ),
    (
        "compare-self",
        "compare command",
        lambda w: _check_step(w, 12).update(run=_check_step(w, 12)["run"].replace("uploaded", "plain/report")),
    ),
]


def _caller_job(workflow: dict) -> dict:
    """Return the caller's single job.

    Args:
        workflow: The parsed caller workflow.

    Returns:
        The calling job.
    """
    return workflow["jobs"]["design-compare"]


def _dispatch_inputs(workflow: dict) -> dict:
    """Return the caller's declared dispatch inputs.

    Args:
        workflow: The parsed caller workflow.

    Returns:
        The inputs mapping.
    """
    return workflow["on"]["workflow_dispatch"]["inputs"]


_CALL = "octo/engine/.github/workflows/design-compare.yml"

_UNPINNED_CALL = "pinned to a full commit SHA"

_CALLER_MUTATIONS: list[Mutation] = [
    ("push-trigger", "the trigger set", lambda w: w["on"].update(pull_request=None)),
    ("optional-input", "input repository required", lambda w: _dispatch_inputs(w)["repository"].update(required=False)),
    (
        "number-input",
        "input pull_request_number type",
        lambda w: _dispatch_inputs(w)["pull_request_number"].update(type="number"),
    ),
    ("input-dropped", "the input set", lambda w: _dispatch_inputs(w).pop("installation_id")),
    ("run-name-removed", "run-name must carry", lambda w: w.pop("run-name")),
    (
        "run-name-without-pr",
        "carry the pull_request_number",
        lambda w: w.update({"run-name": "at ${{ inputs.pull_request_head_sha }}"}),
    ),
    (
        "run-name-without-sha",
        "carry the pull_request_head_sha",
        lambda w: w.update({"run-name": "PR ${{ inputs.pull_request_number }}"}),
    ),
    ("default-shell", "workflow keys", lambda w: w.update(defaults={"run": {"shell": "true {0}"}})),
    ("permissions-removed", "calling job permissions", lambda w: _caller_job(w).pop("permissions")),
    ("permissions-widened", "calling job permissions", lambda w: _caller_job(w).update(permissions="write-all")),
    ("top-permissions-widened", "top-level permissions", lambda w: w.update(permissions="write-all")),
    ("cache-mode-removed", "calling job cache-mode", lambda w: _caller_job(w).pop("cache-mode")),
    ("cache-mode-widened", "calling job cache-mode", lambda w: _caller_job(w).update({"cache-mode": "write"})),
    ("top-cache-mode-widened", "top-level cache-mode", lambda w: w.update({"cache-mode": "write"})),
    ("top-concurrency", "workflow keys", lambda w: w.update(concurrency="design-compare")),
    ("job-concurrency", "calling job keys", lambda w: _caller_job(w).update(concurrency="design-compare")),
    ("job-conditional", "calling job keys", lambda w: _caller_job(w).update({"if": "false"})),
    ("job-failure-tolerated", "calling job keys", lambda w: _caller_job(w).update({"continue-on-error": True})),
    ("engine-on-tag", _UNPINNED_CALL, lambda w: _caller_job(w).update(uses=f"{_CALL}@v1")),
    ("engine-unrendered", _UNPINNED_CALL, lambda w: _caller_job(w).update(uses=f"{_CALL}@__ENGINE_SHA__")),
    (
        "other-workflow",
        _UNPINNED_CALL,
        lambda w: _caller_job(w).update(uses="octo/engine/.github/workflows/x.yml@" + "a" * 40),
    ),
    ("forwarded-input-dropped", "forwarded inputs", lambda w: _caller_job(w)["with"].pop("repository")),
    (
        "forwarded-input-miswired",
        "forwarded inputs",
        lambda w: _caller_job(w)["with"].update(repository="${{ github.repository }}"),
    ),
    ("secrets-inherited", "calling job keys", lambda w: _caller_job(w).update(secrets="inherit")),
    (
        "secret-in-run-name",
        _SECRET_USE,
        lambda w: w.update({"run-name": w["run-name"] + " ${{ secrets.KEY }}"}),
    ),
    ("second-job", "exactly one job", lambda w: w["jobs"].update(extra={"runs-on": "ubuntu-latest", "steps": []})),
]


def _dry_run_job(ci: dict) -> dict:
    """Return the CI workflow's dry-run job.

    Args:
        ci: The parsed CI workflow.

    Returns:
        The ``design-compare-dry-run`` job.
    """
    return ci["jobs"]["design-compare-dry-run"]


_DRY_RUN_MUTATIONS: list[Mutation] = [
    ("job-removed", "no design-compare-dry-run job", lambda w: w["jobs"].pop("design-compare-dry-run")),
    ("runs-on-push", "dry run condition", lambda w: _dry_run_job(w).pop("if")),
    ("permissions-removed", "dry run permissions", lambda w: _dry_run_job(w).pop("permissions")),
    (
        "permissions-widened",
        "dry run permissions",
        lambda w: _dry_run_job(w).update(permissions={"contents": "write"}),
    ),
    ("cache-mode-removed", "dry run cache-mode", lambda w: _dry_run_job(w).pop("cache-mode")),
    ("cache-mode-widened", "dry run cache-mode", lambda w: _dry_run_job(w).update({"cache-mode": "write"})),
    ("needs-removed", "dry run needs", lambda w: _dry_run_job(w).pop("needs")),
    ("other-target", "dry run call", lambda w: _dry_run_job(w).update(uses=f"{_CALL}@" + "a" * 40)),
    ("input-dropped", "dry run inputs", lambda w: _dry_run_job(w)["with"].pop("installation_id")),
    (
        "raw-pr-number",
        "dry run inputs",
        lambda w: _dry_run_job(w)["with"].update(pull_request_number="${{ github.event.pull_request.number }}"),
    ),
    (
        "merge-sha",
        "dry run inputs",
        lambda w: _dry_run_job(w)["with"].update(pull_request_head_sha="${{ github.sha }}"),
    ),
    ("other-project", "dry run inputs", lambda w: _dry_run_job(w)["with"].update(project_path=".")),
    ("secrets-inherited", "dry run keys", lambda w: _dry_run_job(w).update(secrets="inherit")),
    (
        "secret-in-input",
        _SECRET_USE,
        lambda w: _dry_run_job(w)["with"].update(installation_id="${{ secrets.KEY }}"),
    ),
    ("job-concurrency", "dry run keys", lambda w: _dry_run_job(w).update(concurrency="design-compare")),
    ("failure-tolerated", "dry run keys", lambda w: _dry_run_job(w).update({"continue-on-error": True})),
]


def _caller_text() -> str:
    """Render the committed caller template with a synthetic pin.

    Returns:
        The rendered caller's text.
    """
    return render_caller(
        _CALLER.read_text(encoding="utf-8"), engine_repository="octo/engine", engine_sha="a" * 40
    )


def _real_caller() -> dict:
    """Parse the rendered committed caller.

    Returns:
        The parsed caller workflow.
    """
    document = yaml.safe_load(_caller_text())
    if True in document:
        document["on"] = document.pop(True)
    return document


# The committed files hold their contracts, and every rule can fail.


@pytest.mark.parametrize(
    ("check", "real"),
    [
        (check_reusable, lambda: _yaml(_REUSABLE)),
        (check_caller, _real_caller),
        (check_dry_run, lambda: _yaml(_CI)),
        (check_dry_run_check, lambda: _yaml(_CI)),
    ],
    ids=["reusable", "caller", "dry-run", "dry-run-check"],
)
def test_the_committed_file_has_no_problems(check: Callable[[dict], list[str]], real: Callable[[], dict]) -> None:
    """The committed workflow, the rendered caller and the CI dry run satisfy their contracts."""
    assert check(real()) == []


def _assert_reported(
    check: Callable[[dict], list[str]], original: dict, mutate: Callable[[dict], None], fragment: str
) -> None:
    """Break a copy of a document one way and require the check to report it by that rule.

    Args:
        check: The contract check.
        original: The committed document.
        mutate: The one change that breaks a rule.
        fragment: Text that the broken rule's message contains.
    """
    broken = copy.deepcopy(original)
    mutate(broken)
    assert repr(broken) != repr(original), "the mutation changed nothing"
    problems = check(broken)
    assert any(fragment in problem for problem in problems), f"no problem mentions {fragment!r}: {problems}"


def _cases(mutations: list[Mutation]) -> list[Any]:
    """Turn a mutation list into named test cases.

    Args:
        mutations: The mutations.

    Returns:
        One pytest parameter set per mutation, identified by its name.
    """
    return [pytest.param(fragment, mutate, id=name) for name, fragment, mutate in mutations]


@pytest.mark.parametrize(("fragment", "mutate"), _cases(_REUSABLE_MUTATIONS))
def test_each_reusable_workflow_rule_fails_when_it_is_broken(
    fragment: str, mutate: Callable[[dict], None]
) -> None:
    """Every rule of the reusable workflow reports its own breakage."""
    _assert_reported(check_reusable, _yaml(_REUSABLE), mutate, fragment)


@pytest.mark.parametrize(("fragment", "mutate"), _cases(_CALLER_MUTATIONS))
def test_each_caller_rule_fails_when_it_is_broken(fragment: str, mutate: Callable[[dict], None]) -> None:
    """Every rule of the caller reports its own breakage."""
    _assert_reported(check_caller, _real_caller(), mutate, fragment)


@pytest.mark.parametrize(("fragment", "mutate"), _cases(_DRY_RUN_MUTATIONS))
def test_each_dry_run_rule_fails_when_it_is_broken(fragment: str, mutate: Callable[[dict], None]) -> None:
    """Every rule of the CI dry run reports its own breakage."""
    _assert_reported(check_dry_run, _yaml(_CI), mutate, fragment)


@pytest.mark.parametrize(("fragment", "mutate"), _cases(_CHECK_MUTATIONS))
def test_each_hand_over_check_rule_fails_when_it_is_broken(fragment: str, mutate: Callable[[dict], None]) -> None:
    """Every rule of the check job reports its own breakage."""
    _assert_reported(check_dry_run_check, _yaml(_CI), mutate, fragment)


def test_the_comparison_looks_for_what_the_workflow_uploads() -> None:
    """The script's artifacts and files are the workflow's (DC-32, F6)."""
    script = _load("compare_for_workflow_contract", _ROOT / "scripts" / "compare_dry_run_outputs.py")
    assert script.HAND_OVER == {artifact: file for _, artifact, file in _HAND_OVER}


@pytest.mark.parametrize("placeholder", ["__ENGINE_REPOSITORY__", "__ENGINE_SHA__"])
def test_the_caller_template_holds_each_placeholder_exactly_once(placeholder: str) -> None:
    """The receiver substitutes one engine repository and one pin."""
    assert _CALLER.read_text(encoding="utf-8").count(placeholder) == 1


def test_the_rendered_caller_calls_exactly_the_substituted_engine() -> None:
    """The receiver's repository and pin end up on the ``uses`` line, nothing hardcoded."""
    assert _caller_job(_real_caller())["uses"] == f"{_CALL}@" + "a" * 40


def test_runs_on_one_pull_request_share_a_concurrency_group_and_others_do_not() -> None:
    """The group depends on the pull request number only."""
    group = _job(_yaml(_REUSABLE))["concurrency"]["group"]

    def evaluate(**context: str) -> str:
        """Expand the group's expressions from a run's context.

        Args:
            context: Context values keyed with ``__`` in place of dots.

        Returns:
            The concrete group name.
        """
        return re.sub(r"\$\{\{\s*([\w.]+)\s*\}\}", lambda m: context[m.group(1).replace(".", "__")], group)

    one_run = {"github__run_id": "1", "github__run_attempt": "1", "github__sha": "a" * 40}
    other_run = {"github__run_id": "2", "github__run_attempt": "2", "github__sha": "b" * 40}
    first = evaluate(inputs__pull_request_number="12", **one_run)
    again = evaluate(inputs__pull_request_number="12", **other_run)
    other = evaluate(inputs__pull_request_number="13", **one_run)
    assert first == again
    assert first != other


# The correlation record, produced by the committed script itself.

_KNOWN_RUN = {
    "DC_INPUT_INSTALLATION_ID": "42",
    "DC_INPUT_REPOSITORY": "octo/app",
    "DC_INPUT_PULL_REQUEST_NUMBER": "12",
    "DC_INPUT_PULL_REQUEST_HEAD_SHA": "a" * 40,
    "DC_INPUT_PROJECT_PATH": ".",
    "DC_ENGINE_REPOSITORY": "octo/engine",
    "DC_ENGINE_SHA": "b" * 40,
    "DC_RUN_ID": "1001",
    "DC_RUN_ATTEMPT": "2",
}


def _write_record(folder: Path, **overrides: str) -> tuple[subprocess.CompletedProcess[str], dict]:
    """Execute the committed record script with known values.

    Args:
        folder: The directory standing in for the runner's temp folder.
        overrides: Environment values to replace.

    Returns:
        The finished process and the record it wrote.
    """
    run_block = _step(_yaml(_REUSABLE), 0)["run"]
    script = run_block[len(_HEREDOC_OPEN) : -len(_HEREDOC_CLOSE)]
    path = folder / "design-compare" / "correlation.json"
    env = {**os.environ, **_KNOWN_RUN, **overrides, "DC_CORRELATION_RECORD": str(path)}
    done = subprocess.run(
        [sys.executable, "-"],
        input=script,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=_CHILD_SECONDS,
    )
    assert path.is_file(), f"no record written: {done.stderr}"
    return done, json.loads(path.read_text(encoding="utf-8"))


def test_the_record_script_writes_exactly_the_correlation_record(tmp_path: Path) -> None:
    """With known values the committed step writes every field, with its type."""
    done, record = _write_record(tmp_path)
    assert (done.returncode, done.stderr) == (0, "")
    assert check_correlation_record(record) == []


_RECORD_MUTATIONS: list[Mutation] = [
    ("field-missing", "record fields", lambda r: r.pop("engine")),
    ("field-extra", "record fields", lambda r: r.update(extra="x")),
    ("version-as-text", "record schema_version", lambda r: r.update(schema_version="1")),
    ("installation-as-number", "record installation_id", lambda r: r.update(installation_id=42)),
    ("other-repository", "record repository", lambda r: r.update(repository="octo/other")),
    ("number-as-number", "record pull_request_number", lambda r: r.update(pull_request_number=12)),
    ("other-head", "record pull_request_head_sha", lambda r: r.update(pull_request_head_sha="c" * 40)),
    ("input-dropped", "record inputs", lambda r: r["inputs"].pop("project_path")),
    ("other-engine", "record engine", lambda r: r["engine"].update(sha="c" * 40)),
    ("run-field-dropped", "record run fields", lambda r: r["run"].pop("attempt")),
    ("run-id-as-text", "record run id", lambda r: r["run"].update(id="1001")),
    ("run-attempt-as-float", "record run attempt", lambda r: r["run"].update(attempt=2.0)),
]


@pytest.mark.parametrize(("fragment", "mutate"), _cases(_RECORD_MUTATIONS))
def test_each_correlation_record_rule_fails_when_it_is_broken(
    tmp_path: Path, fragment: str, mutate: Callable[[dict], None]
) -> None:
    """Every field of the record the receiver reads reports its own breakage."""
    _, record = _write_record(tmp_path)
    _assert_reported(check_correlation_record, record, mutate, fragment)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("installation_id", ""),
        ("repository", ""),
        ("pull_request_number", ""),
        ("pull_request_number", "12a"),
        ("pull_request_head_sha", ""),
        ("pull_request_head_sha", "z" * 40),
        ("pull_request_head_sha", "a" * 39),
    ],
    ids=["no-installation", "no-repository", "no-number", "bad-number", "no-sha", "non-hex-sha", "short-sha"],
)
def test_the_record_script_rejects_a_bad_input_after_writing_the_record(
    tmp_path: Path, name: str, value: str
) -> None:
    """A bad dispatch input fails the step by name, and the record still exists for correlation."""
    done, record = _write_record(tmp_path, **{f"DC_INPUT_{name.upper()}": value})
    assert done.returncode != 0
    assert f"input {name} " in done.stderr
    assert f"got {value!r}" in done.stderr
    assert record[name] == value


def test_the_record_script_accepts_an_uppercase_head_sha(tmp_path: Path) -> None:
    """Hex is accepted in either case and echoed verbatim."""
    done, record = _write_record(tmp_path, DC_INPUT_PULL_REQUEST_HEAD_SHA="A" * 40)
    assert (done.returncode, record["pull_request_head_sha"]) == (0, "A" * 40)


# The config skeleton the receiver installs.


def _json(path: Path) -> dict:
    """Parse a JSON file.

    Args:
        path: The file.

    Returns:
        The parsed object.
    """
    return json.loads(path.read_text(encoding="utf-8"))


def test_the_config_skeleton_has_the_engine_s_file_name_and_the_sample_s_shape() -> None:
    """The skeleton is the file the engine loads, with the schema's keys and types."""
    assert _SKELETON.name == CFG.CONFIG_FILENAME
    assert check_skeleton(_json(_SKELETON), _json(_SAMPLES / CFG.CONFIG_FILENAME)) == []


_SKELETON_MUTATIONS: list[Mutation] = [
    ("field-missing", "skeleton shape", lambda s: s.pop("map_path")),
    ("field-extra", "skeleton shape", lambda s: s.update(extra="x")),
    ("field-retyped", "skeleton shape", lambda s: s.update(browser_projects="chromium")),
    ("other-version", "skeleton schema_version", lambda s: s.update(schema_version=2)),
]


@pytest.mark.parametrize(("fragment", "mutate"), _cases(_SKELETON_MUTATIONS))
def test_a_skeleton_that_drifts_from_the_schema_is_reported(
    fragment: str, mutate: Callable[[dict], None]
) -> None:
    """Each way of drifting from the sample's shape is reported."""
    sample = _json(_SAMPLES / CFG.CONFIG_FILENAME)
    _assert_reported(lambda skeleton: check_skeleton(skeleton, sample), _json(_SKELETON), mutate, fragment)


def test_the_filled_conventional_project_loads_from_the_skeleton(tmp_path: Path) -> None:
    """The engine's own loader accepts the skeleton once its REPLACE-ME values are filled in."""
    filled = json.loads(_SKELETON.read_text(encoding="utf-8"))
    filled["app_start_command"] = "npm run dev"
    filled["app_origin"] = "http://127.0.0.1:3000"
    (tmp_path / CFG.CONFIG_FILENAME).write_text(json.dumps(filled), encoding="utf-8")
    (tmp_path / "design-export" / "canvas").mkdir(parents=True)
    (tmp_path / "design-export" / "canvas" / "canvas.html").write_text("x", encoding="utf-8")
    (tmp_path / "login-states").mkdir()
    for name in ("design-export/map.json", "design-export/routes.json", "design-export/personas.json", "login-states/active.json"):
        (tmp_path / name).write_text("{}", encoding="utf-8")
    (tmp_path / "fonts").mkdir()
    loaded = CFG.load_config(tmp_path / CFG.CONFIG_FILENAME)
    assert loaded.app_origin == "http://127.0.0.1:3000"


def test_the_unfilled_skeleton_fails_naming_a_missing_path(tmp_path: Path) -> None:
    """Merged without being filled in, the skeleton fails loudly instead of passing."""
    (tmp_path / CFG.CONFIG_FILENAME).write_text(_SKELETON.read_text(encoding="utf-8"), encoding="utf-8")
    with pytest.raises(CFG.ConfigError, match="map_path: 'design-export/map.json'"):
        CFG.load_config(tmp_path / CFG.CONFIG_FILENAME)


# The sample project: a real app, served and run by the engine.


def _port_is_free() -> bool:
    """Check that nothing answers on the sample app's port.

    Returns:
        True when a connection is refused.
    """
    with socket.socket() as probe:
        probe.settimeout(1.0)
        return probe.connect_ex(("127.0.0.1", _SAMPLE_PORT)) != 0


@pytest.fixture
def sample_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make ``python`` in the sample's start command this interpreter, and require a free port.

    Args:
        monkeypatch: The patching fixture.
    """
    folder = str(Path(sys.executable).parent)
    monkeypatch.setenv("PATH", folder + os.pathsep + os.environ.get("PATH", ""))
    assert _port_is_free(), f"something already listens on port {_SAMPLE_PORT}"


def _fetch(route: str) -> tuple[int, bytes]:
    """Fetch one route from the running sample app, following redirects, without any proxy.

    Args:
        route: The route as the map names it.

    Returns:
        The final status code and the response body.
    """
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f"http://127.0.0.1:{_SAMPLE_PORT}{route}", timeout=_WAIT_SECONDS) as response:
        return response.status, response.read()


@dataclass
class _Element:
    """One element of a parsed page.

    Attributes:
        tag: The tag name.
        identifier: The ``id`` attribute, or an empty string.
        classes: The class names.
        parent: The enclosing element, or ``None`` at the top.
    """

    tag: str
    identifier: str
    classes: frozenset[str]
    parent: _Element | None


class _Page(HTMLParser):
    """Collect a page's elements with their ancestry."""

    _VOID = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "wbr"})

    def __init__(self, html: str) -> None:
        """Parse a page.

        Args:
            html: The page's text.
        """
        super().__init__()
        self.elements: list[_Element] = []
        self._open: list[_Element] = []
        self.feed(html)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Record an element under the currently open one.

        Args:
            tag: The tag name.
            attrs: The element's attributes.
        """
        values = {name: value or "" for name, value in attrs}
        element = _Element(
            tag,
            values.get("id", ""),
            frozenset(values.get("class", "").split()),
            self._open[-1] if self._open else None,
        )
        self.elements.append(element)
        if tag not in self._VOID:
            self._open.append(element)

    def handle_endtag(self, tag: str) -> None:
        """Close the nearest open element of this name.

        Args:
            tag: The tag name.
        """
        for position in range(len(self._open) - 1, -1, -1):
            if self._open[position].tag == tag:
                del self._open[position:]
                return


def selector_matches(html: str, selector: str) -> bool:
    """Tell whether a page has an element matching a simple CSS selector.

    Supports tag, ``#id`` and ``.class`` compounds joined by descendant
    and ``>`` combinators — what the sample map uses.

    Args:
        html: The page's text.
        selector: The selector.

    Returns:
        True when at least one element matches.

    Raises:
        ValueError: When the selector uses any other syntax.
    """
    parts = selector.replace(">", " > ").split()
    compound = re.compile(r"^([A-Za-z][\w-]*)?((?:[#.][\w-]+)*)$")
    for part in parts:
        if part != ">" and not compound.match(part):
            raise ValueError(f"unsupported selector syntax: {selector!r}")

    def fits(element: _Element, part: str) -> bool:
        """Tell whether one element satisfies one compound.

        Args:
            element: The element.
            part: The compound selector.

        Returns:
            True when tag, id and classes all agree.
        """
        match = compound.match(part)
        assert match is not None
        if match.group(1) and element.tag != match.group(1):
            return False
        return all(
            element.identifier == name[1:] if name[0] == "#" else name[1:] in element.classes
            for name in re.findall(r"[#.][\w-]+", match.group(2))
        )

    def chain(element: _Element, remaining: list[str]) -> bool:
        """Match the selector right to left from one element.

        Args:
            element: The candidate for the rightmost compound.
            remaining: The selector parts still to satisfy.

        Returns:
            True when the element and its ancestors satisfy them all.
        """
        if not fits(element, remaining[-1]):
            return False
        rest = remaining[:-1]
        if not rest:
            return True
        if rest[-1] == ">":
            return element.parent is not None and chain(element.parent, rest[:-1])
        ancestor = element.parent
        while ancestor is not None:
            if chain(ancestor, rest):
                return True
            ancestor = ancestor.parent
        return False

    return any(chain(element, parts) for element in _Page(html).elements)


@pytest.mark.parametrize(
    ("selector", "expected"),
    [
        ("main h1", True),
        ("main > h1", False),
        ("main > div > h1", True),
        ("#top .note", True),
        ("section h1", False),
    ],
)
def test_the_selector_matcher_tells_children_from_descendants(selector: str, expected: bool) -> None:
    """The page check's matcher honours ids, classes and both combinators."""
    html = '<main id="top"><div><h1>t</h1></div><p class="note x">n</p></main>'
    assert selector_matches(html, selector) is expected


@pytest.mark.parametrize("selector", ["main:first-child", "main [data-x]", "h1 + p"])
def test_the_selector_matcher_refuses_syntax_it_cannot_check(selector: str) -> None:
    """An unsupported selector fails the check instead of silently matching."""
    with pytest.raises(ValueError, match="unsupported selector"):
        selector_matches("<main></main>", selector)


def _routes_and_selectors() -> dict[str, list[str]]:
    """Read from the sample map each route and the app-side selectors its screens name.

    Returns:
        Route to selectors, for every screen that names a route.
    """
    screens = _json(_SAMPLES / "map.json")["screens"]
    wanted: dict[str, list[str]] = {}
    for screen in screens:
        if "route" in screen:
            selectors = wanted.setdefault(screen["route"], [])
            selectors.extend(region["app"] for region in screen.get("regions", []))
    return wanted


def test_the_sample_app_serves_every_mapped_route_with_its_app_selectors(sample_environment: None) -> None:
    """The sample's own start command serves a page for each route, carrying what the map measures."""
    cfg = CFG.load_config(_SAMPLES / CFG.CONFIG_FILENAME)
    wanted = _routes_and_selectors()
    assert wanted and any(wanted.values()), "the sample map names no route or selector to check"
    app = RUN.spawn_app(cfg.app_start_command, cwd=cfg.project_root)
    try:
        # Wait on the server answering, and stop waiting if it dies.
        deadline = time.monotonic() + _WAIT_SECONDS
        while _port_is_free():
            RUN.check_app_still_up(app)
            assert time.monotonic() < deadline, "the sample app never answered"
            time.sleep(0.1)
        for route, selectors in wanted.items():
            status, body = _fetch(route)
            assert status == 200, route
            # A server answers 200 with a folder listing too, so the body must be the route's own page.
            page = _SAMPLES / "app" / route.split("?")[0].strip("/") / "index.html"
            assert page.is_file(), f"route {route} has no page at {page}"
            assert body == page.read_bytes(), route
            html = body.decode("utf-8")
            assert [s for s in selectors if not selector_matches(html, s)] == [], route
    finally:
        RUN.stop_app(app)


def _workflow_engine_command(*, runner_temp: Path) -> list[str]:
    """Build the engine step's own command line as it would run on this machine.

    Args:
        runner_temp: The folder standing in for the runner's temp folder.

    Returns:
        The argument list, with this interpreter and this checkout filled in.
    """
    command = shlex.split(_step(_yaml(_REUSABLE), 10)["run"])
    assert command[0] == "python"
    places = {"$GITHUB_WORKSPACE/design-compare-engine": _ROOT.as_posix(), "$RUNNER_TEMP": runner_temp.as_posix()}
    for variable, folder in places.items():
        command = [argument.replace(variable, folder) for argument in command]
    assert not any("$" in argument for argument in command), f"unfilled variable in {command}"
    return [sys.executable, *command[1:]]


def _toolchain_available() -> bool:
    """Report whether the measuring stage's real toolchain is present.

    Returns:
        True when Node is on the PATH and the engine's installed browser
        dependencies sit where the stage looks for them.
    """
    if shutil.which("node") is None:
        return False
    return (_ENGINE / "node_modules" / "@playwright" / "test" / "cli.js").is_file()


def _toolchain_required() -> bool:
    """Report whether this run must have the toolchain.

    CI sets ``DC_REQUIRE_TOOLCHAIN=1``. On a laptop without Node a skip is the
    right answer; in CI a skipped test is a green light with nothing behind it.

    Returns:
        True only when ``DC_REQUIRE_TOOLCHAIN`` is exactly ``1``.
    """
    return os.environ.get("DC_REQUIRE_TOOLCHAIN") == "1"


_TOOLCHAIN_SKIP = pytest.mark.skipif(
    not _toolchain_available() and not _toolchain_required(),
    reason="the measuring stage needs Node on the PATH and the engine's installed browsers",
)


def test_the_requirement_to_have_the_toolchain_is_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only ``DC_REQUIRE_TOOLCHAIN=1`` makes a missing toolchain a failure; unset, empty or ``0`` leave the skip."""
    monkeypatch.delenv("DC_REQUIRE_TOOLCHAIN", raising=False)
    assert _toolchain_required() is False
    for value, expected in (("1", True), ("0", False), ("", False), ("yes", False)):
        monkeypatch.setenv("DC_REQUIRE_TOOLCHAIN", value)
        assert _toolchain_required() is expected, value


def test_the_toolchain_is_present_where_ci_requires_it() -> None:
    """CI sets ``DC_REQUIRE_TOOLCHAIN=1``: a missing Node or browser install must fail here, never skip (DC-22, C1)."""
    if _toolchain_required():
        assert _toolchain_available(), (
            "DC_REQUIRE_TOOLCHAIN=1 but the measuring stage's toolchain is missing: "
            "install Node and run `npm ci` and `npx playwright install --with-deps chromium` in engine/"
        )


@_TOOLCHAIN_SKIP
def test_the_type_check_covers_every_typescript_file_of_the_engine() -> None:
    """AC-C5: a new engine script or spec is type-checked without anyone adding it to a list."""
    npx = shutil.which("npx")
    assert npx is not None
    done = subprocess.run(
        [npx, "tsc", "-p", "tsconfig.json", "--listFilesOnly"], cwd=_ENGINE, capture_output=True, text=True, timeout=120
    )
    assert done.returncode == 0, done.stdout + done.stderr
    # Files under node_modules are the libraries' own; only the engine's folder is compared.
    checked = {Path(line).name for line in done.stdout.splitlines() if line.endswith(".ts") and "node_modules" not in line}
    assert checked == {path.name for path in _ENGINE.glob("*.ts")}


@_TOOLCHAIN_SKIP
def test_two_real_runs_of_the_sample_compare_equal(sample_environment: None, tmp_path: Path) -> None:
    """The comparison CI relies on passes for two honest runs of the workflow's command (DC-32, AC-7)."""
    script = _load("compare_for_two_runs", _ROOT / "scripts" / "compare_dry_run_outputs.py")
    for side in ("first", "second"):
        done = subprocess.run(
            _workflow_engine_command(runner_temp=tmp_path / side),
            cwd=_SAMPLES,
            capture_output=True,
            timeout=_REAL_RUN_SECONDS,
        )
        assert done.returncode == 0, done.stderr.decode("utf-8", errors="replace")
    # The second run stands in for the downloads: one folder per artifact, one file each.
    for artifact, file in script.HAND_OVER.items():
        (tmp_path / "uploaded" / artifact).mkdir(parents=True)
        shutil.copy(tmp_path / "second" / "design-compare" / "report" / file, tmp_path / "uploaded" / artifact)
    assert script.compare(tmp_path / "first" / "design-compare" / "report", tmp_path / "uploaded") == []


def _environment_note() -> str:
    """Describe the machine and browser a run was measured on, for a failure message.

    Returns:
        The runner image version (CI sets ``ImageVersion``), the Playwright version and the
        Chromium build, each ``unknown`` when it cannot be read.
    """
    browsers = _ENGINE / "node_modules" / "playwright-core" / "browsers.json"
    chromium = "unknown"
    if browsers.is_file():
        entries = json.loads(browsers.read_text(encoding="utf-8")).get("browsers", [])
        chromium = next((e.get("browserVersion", "unknown") for e in entries if e.get("name") == "chromium"), "unknown")
    package = json.loads((_ENGINE / "package.json").read_text(encoding="utf-8"))
    playwright = package.get("devDependencies", {}).get("@playwright/test", "unknown")
    return (
        f"runner image {os.environ.get('ImageVersion', 'unknown')}, Playwright {playwright}, Chromium {chromium}, "
        f"{sys.platform}"
    )


@_TOOLCHAIN_SKIP
def test_a_real_run_of_the_sample_reproduces_the_pinned_fidelity_file(sample_environment: None, tmp_path: Path) -> None:
    """AC-P3, R-G3: the real run's verdict file is the committed one, byte for byte, on every machine.

    The engine's own command runs on the committed sample with one change: the run date is
    injected, since the clock is the one input two days cannot share. A laptop and the CI
    runner both run this test, so passing in both is what "the same file on both" means. The
    pinned file is re-recorded with ``scripts/record_sample_run.py``; if CI disagrees with a
    laptop, CI's Linux output (uploaded by the job on failure) is the authority.
    """
    recorder = _load("record_sample_run_for_workflow_contract", _ROOT / "scripts" / "record_sample_run.py")
    compare = _load("compare_for_pinned_file", _ROOT / "scripts" / "compare_dry_run_outputs.py")
    driver = (
        "import datetime, sys; sys.path.insert(0, sys.argv[1]); import run; "
        "sys.exit(run.main(sys.argv[3:], today=datetime.date.fromisoformat(sys.argv[2])))"
    )
    done = subprocess.run(
        [
            sys.executable, "-c", driver, str(_ENGINE), recorder.SAMPLE_RUN_DATE.isoformat(),
            "--measure-dir", str(tmp_path / "measure"), "--out-dir", str(tmp_path / "report"),
        ],
        cwd=_SAMPLES,
        capture_output=True,
        timeout=_REAL_RUN_SECONDS,
    )
    assert done.returncode == 0, done.stderr.decode("utf-8", errors="replace")
    actual = (tmp_path / "report" / "fidelity.json").read_bytes()
    pinned = (recorder.FIXTURES / "fidelity.json").read_bytes()
    if actual != pinned:
        # CI sets this folder and uploads it on failure: the authority for a re-recording.
        keep = os.environ.get("DC_ACTUAL_OUTPUT_DIR")
        if keep:
            Path(keep).mkdir(parents=True, exist_ok=True)
            (Path(keep) / "fidelity.json").write_bytes(actual)
        text = [raw.decode("utf-8", errors="surrogateescape") for raw in (pinned, actual)]
        pytest.fail(
            f"the real run's fidelity.json is not the pinned file ({_environment_note()}).\n"
            f"{compare._difference('fidelity.json', *text)}\n"
            "If the change is intended, re-record with scripts/record_sample_run.py and review the diff."
        )


@_TOOLCHAIN_SKIP
def test_the_engine_command_reproduces_the_pinned_sample_result(sample_environment: None, tmp_path: Path) -> None:
    """The workflow's command, run on the committed sample, measures and prints the pinned result."""
    done = subprocess.run(
        _workflow_engine_command(runner_temp=tmp_path),
        cwd=_SAMPLES,
        capture_output=True,
        timeout=_CHILD_SECONDS,
    )
    stderr = (done.stderr or b"").decode("utf-8", errors="replace")
    stdout = (done.stdout or b"").decode("utf-8", errors="replace").replace(chr(13) + chr(10), chr(10))
    assert (done.returncode, stderr) == (0, "")
    assert stdout == _SAMPLE_OUTPUT
    cfg = CFG.load_config(_SAMPLES / CFG.CONFIG_FILENAME)
    assert stdout.startswith(
        "".join(f"{name} design digest {digest}\n" for name, digest in RUN.design_digests(cfg))
    )
    # Every file the workflow uploads is there, and the correlation record is the workflow's alone (DC-32).
    for _, _, file in _HAND_OVER:
        assert (tmp_path / "design-compare" / "report" / file).is_file(), file
    assert list(tmp_path.rglob("correlation.json")) == []
    assert (tmp_path / "design-compare" / "measure" / "chromium.measure.json").is_file()
    # The token check runs end to end on the sample (DC-19): its block lists one colour and no font,
    # so colours are compared and drift, and the fonts are stated as not compared.
    tokens = json.loads((tmp_path / "design-compare" / "report" / "fidelity.json").read_text(encoding="utf-8"))["tokens"]
    assert tokens["compared"]["colours"] >= 1
    assert (tokens["compared"]["font_families"], tokens["compared"]["text_styles"]) == (0, 0)
    assert any(entry["kind"].endswith("_colour") for entry in tokens["drift"])
    assert "the design system lists no font families" in {record["reason"] for record in tokens["not_compared"]}
    assert _port_is_free(), "the app outlived the run"

"""L2 contract suite: the standalone repo's CI wiring (design-compare).

The predecessor suite pinned the full uml_tool pipeline: the browser e2e job
judging and uploading the design comparison, the comment job posting it, and
every test file collected in one unit job. That pipeline needs the portal app
side (routes, personas, services, login states), which this standalone repo
deliberately does not carry — running it here produced permanently red checks
(missing scripts, missing ``uv``, missing terraform). This suite pins the
adapted reality instead: one job that runs exactly the Python suites this
repo can prove, on a pinned interpreter, with nothing referenced that does
not exist. The browser/report/comment wiring returns with the engine's own
CI (REQUIREMENTS M6c, R-G2); the blueprint for those steps stays in
``docs/ci-design-compare-job.md``, and the page-check pins on the report
config, tsconfig, spec and ignore list stay here because those files are real.
The workflow is parsed as YAML, never searched as text.
:func:`check_ci` returns the problems it finds, so the mutation cases below
can prove that each rule fails when it is broken.
"""

from __future__ import annotations

import ast
import copy
import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
CI_FILE = ROOT / ".github" / "workflows" / "ci.yml"
JUDGE = ROOT / "e2e" / "scripts" / "design_compare.py"
CI_JOB = "unit-and-contract-tests"
PY_VERSION = "3.12"
DEPS = ("pytest", "hypothesis", "pyyaml", "cryptography")
# The suites this repo's CI runs (the unit job's list, pinned by check_ci).
CI_TEST_FILES = (
    "tests/unit/test_e2e_pr_feedback_fidelity.py",
    "tests/unit/test_e2e_design_compare.py",
    "tests/unit/test_e2e_design_plain.py",
    "tests/unit/test_e2e_design_compare_report.py",
    "tests/unit/test_app_register_page.py",
    "tests/unit/test_bundle_generator.py",
    "tests/unit/test_campaign_project.py",
    "tests/unit/test_campaign_app_server.py",
    "tests/unit/test_dev_test_run_sheets.py",
    "tests/unit/test_dev_test_results.py",
    "tests/unit/test_campaign_support.py",
    "tests/integration/test_dev_campaign_workflow_contract.py",
    "tests/unit/test_ingest.py",
    "tests/unit/test_engine_config.py",
    "tests/unit/test_engine_render.py",
    "tests/integration/test_engine_render_contract.py",
    "tests/unit/test_engine_run.py",
    "tests/unit/test_engine_report.py",
    "tests/unit/test_compare_dry_run_outputs.py",
    "tests/unit/test_check_release_tag.py",
    "tests/integration/test_engine_parity_contract.py",
    "tests/unit/test_engine_measure.py",
    "tests/integration/test_design_compare_workflow_contract.py",
    "tests/integration/test_engine_measure_contract.py",
    "tests/integration/test_e2e_design_compare_render_contract.py",
    "tests/integration/test_e2e_design_compare_ci_contract.py",
    "tests/integration/test_app_manifest_contract.py",
    "tests/integration/test_map_schema2_contract.py",
    "tests/integration/test_engine_project_agnostic_contract.py",
    "tests/unit/test_engine_judge.py",
    "tests/unit/test_engine_map_contract.py",
    "tests/unit/test_engine_plain.py",
    "tests/unit/test_engine_tokens.py",
    "tests/integration/test_engine_judge_contract.py",
    "tests/integration/test_fidelity_json_contract.py",
    "tests/unit/test_receiver_signature.py",
    "tests/unit/test_receiver_routing.py",
    "tests/unit/test_receiver_marker.py",
    "tests/unit/test_receiver_records.py",
    "tests/unit/test_receiver_verdict.py",
    "tests/unit/test_receiver_rendering.py",
    "tests/unit/test_receiver_settings.py",
    "tests/unit/test_receiver_jwt.py",
    "tests/unit/test_receiver_guard.py",
    "tests/integration/test_receiver_contract.py",
    "tests/integration/test_receiver_subsystem.py",
)
# A suite of this subsystem that needs the portal app side: it exists here
# (so a rename cannot leave a dead entry) but runs in the full uml_tool
# checkout, never in this repo's CI.
PORTAL_GATED_TEST_FILES = (
    "tests/integration/test_e2e_design_compare_map_contract.py",
)


def _steps(job: dict[str, Any], *, run: str | None = None, uses: str | None = None) -> list[dict[str, Any]]:
    """Select the steps of a job.

    Args:
        job: The job mapping.
        run: A text the step's ``run`` must contain.
        uses: A prefix the step's ``uses`` must start with.

    Returns:
        The matching steps, in order.
    """
    return [
        step
        for step in job["steps"]
        if (run is None or run in str(step.get("run", "")))
        and (uses is None or str(step.get("uses", "")).startswith(uses))
    ]


def _run_path_tokens(run_text: str) -> list[str]:
    """Extract the path-like tokens a step's ``run`` block references.

    Skips flags, expressions, assignments, URLs and plain names: a token
    counts as a path when it contains a slash or names a script/suite file.

    Args:
        run_text: The step's ``run`` text.

    Returns:
        The path-like tokens, in order, duplicates kept.
    """
    tokens: list[str] = []
    for line in run_text.splitlines():
        line = line.split("#", 1)[0]
        line = re.sub(r"\$\{\{[^}]*\}\}", "EXPR", line)
        for raw in line.split():
            token = raw.strip("\\,").strip("\"'")
            if (
                not token
                or token == "EXPR"
                or token[0] in "-$@&"
                or "=" in token
                or "(" in token
                or token.startswith(("http", "node_modules"))
                or "/" not in token
            ):
                continue
            tokens.append(token)
    return tokens


def check_ci(ci: dict[str, Any]) -> list[str]:
    """Find what is wrong with the standalone CI wiring.

    Args:
        ci: The parsed workflow.

    Returns:
        A list of problems; empty when the wiring is right.
    """
    problems: list[str] = []

    # Pull requests must be checked: a push-only workflow would let a red
    # PR merge unnoticed.
    if "pull_request" not in ci.get("on", {}):
        problems.append("the workflow must run on pull_request")

    if CI_JOB not in ci["jobs"]:
        problems.append(f"the workflow must define the {CI_JOB} job")
        return problems
    job = ci["jobs"][CI_JOB]

    # Least privilege: the suites read the repo and talk to no service, so
    # the token needs nothing beyond read.
    if ci.get("permissions") != {"contents": "read"}:
        problems.append("the workflow's permissions must be exactly contents: read")

    # The interpreter is pinned: a floating default could drift under the
    # suites (the predecessor needed >= 3.11 for its pytest version).
    versions = [s["with"]["python-version"] for s in _steps(job, uses="actions/setup-python@")]
    if versions != [PY_VERSION]:
        problems.append(f"the job must pin setup-python to exactly {PY_VERSION}")

    # The dependencies are installed by name, so a suite gaining an import
    # fails loudly here instead of vanishing in a collected-not-run error.
    installs = [s for s in job["steps"] if str(s.get("run", "")).strip().startswith("python -m pip install")]
    if len(installs) != 1:
        problems.append("expected one pip install step")
    else:
        for dep in DEPS:
            if not re.search(rf"(?<![\w-]){dep}(?![\w-])", str(installs[0]["run"])):
                problems.append(f"the install step must install {dep}")

    # The suite list: one pytest step, named, listing every CI suite.
    pytest_steps = [s for s in job["steps"] if "python -m pytest" in str(s.get("run", ""))]
    if len(pytest_steps) != 1:
        problems.append("expected exactly one pytest step")
    else:
        step = pytest_steps[0]
        if not str(step.get("name", "")).startswith("Unit + hermetic L3 tests"):
            problems.append("the pytest step's name must start with 'Unit + hermetic L3 tests'")
        listed = {token for token in _run_path_tokens(str(step["run"]))}
        problems += [
            f"the pytest step's list must collect {path}"
            for path in CI_TEST_FILES
            if path not in listed
        ]
        # The other direction: a suite added to the workflow alone could
        # later be dropped from it without any rule noticing.
        problems += [
            f"the pytest step runs {path}, which CI_TEST_FILES does not name"
            for path in sorted(listed)
            if path not in CI_TEST_FILES
        ]

    # Every path any run block references must exist: the copied uml_tool
    # pipeline failed exactly this way (missing scripts), and a rename that
    # strands a run reference must fail here, not on a red run.
    for job_name, job_def in ci["jobs"].items():
        for step in job_def.get("steps", []):
            for token in _run_path_tokens(str(step.get("run", ""))):
                if not (ROOT / token).exists():
                    problems.append(f"{job_name}: run references a missing path: {token}")

    return problems


def _real() -> dict[str, Any]:
    """Load the real workflow.

    Returns:
        The parsed workflow.
    """
    return yaml.safe_load(CI_FILE.read_text(encoding="utf-8"))


def test_the_committed_wiring_has_no_problems() -> None:
    """The real workflow satisfies every rule."""
    assert check_ci(_real()) == []


def _mutations() -> list[tuple[str, Any]]:
    """List the ways the wiring can be broken, each as an id and a function that breaks a copy.

    Returns:
        ``(id, mutate)`` pairs; ``mutate`` takes the parsed workflow and returns the broken one.
    """

    def pytest_step(ci: dict[str, Any]) -> dict[str, Any]:
        """Find the pytest step."""
        return _steps(ci["jobs"][CI_JOB], run="python -m pytest")[0]

    def install_step(ci: dict[str, Any]) -> dict[str, Any]:
        """Find the pip install step."""
        return next(
            s for s in ci["jobs"][CI_JOB]["steps"] if str(s.get("run", "")).strip().startswith("python -m pip install")
        )

    def replace_suite_file(ci: dict[str, Any]) -> dict[str, Any]:
        """Drop a listed suite by renaming it."""
        pytest_step(ci)["run"] = str(pytest_step(ci)["run"]).replace(
            "tests/unit/test_e2e_design_plain.py", "tests/unit/other.py"
        )
        return ci

    def mention_suite_in_comment(ci: dict[str, Any]) -> dict[str, Any]:
        """Drop a listed suite but name it in a comment, so a text search would still find it."""
        step = pytest_step(ci)
        step["run"] = str(step["run"]).replace("tests/unit/test_e2e_design_plain.py", "tests/unit/other.py")
        step["run"] += "\n# tests/unit/test_e2e_design_plain.py\n"
        return ci

    def add_unlisted_suite(ci: dict[str, Any]) -> dict[str, Any]:
        """Run a real suite the contract's list does not name."""
        step = pytest_step(ci)
        step["run"] = f"{str(step['run']).rstrip()} {PORTAL_GATED_TEST_FILES[0]}\n"
        return ci

    def rename_step(ci: dict[str, Any]) -> dict[str, Any]:
        """Rename the pytest step."""
        pytest_step(ci)["name"] = "Run the tests"
        return ci

    def drift_python(ci: dict[str, Any]) -> dict[str, Any]:
        """Move the interpreter pin."""
        for step in _steps(ci["jobs"][CI_JOB], uses="actions/setup-python@"):
            step["with"]["python-version"] = "3.11"
        return ci

    def drop_dependency(ci: dict[str, Any]) -> dict[str, Any]:
        """Remove one installed dependency."""
        install_step(ci)["run"] = str(install_step(ci)["run"]).replace(" pyyaml", "")
        return ci

    def add_zombie_reference(ci: dict[str, Any]) -> dict[str, Any]:
        """Add the copied pipeline's phantom step: a run pointing at a missing script."""
        ci["jobs"][CI_JOB]["steps"].append(
            {"name": "Validate dev tfvars naming", "run": "bash ./scripts/validate_dev_tfvars.sh x.tfvars"}
        )
        return ci

    def widen_permissions(ci: dict[str, Any]) -> dict[str, Any]:
        """Give the token write access the suites never need."""
        ci["permissions"]["pull-requests"] = "write"
        return ci

    def drop_trigger(ci: dict[str, Any]) -> dict[str, Any]:
        """Make the workflow push-only."""
        del ci["on"]["pull_request"]
        return ci

    def rename_job(ci: dict[str, Any]) -> dict[str, Any]:
        """Rename the job the contract pins."""
        ci["jobs"]["tests"] = ci["jobs"].pop(CI_JOB)
        return ci

    return [
        ("trigger-dropped", drop_trigger),
        ("job-renamed", rename_job),
        ("suite-file-replaced", replace_suite_file),
        ("suite-file-mentioned-only-in-a-comment", mention_suite_in_comment),
        ("suite-run-but-not-listed", add_unlisted_suite),
        ("pytest-step-renamed", rename_step),
        ("python-version-drift", drift_python),
        ("dependency-dropped", drop_dependency),
        ("zombie-path-added", add_zombie_reference),
        ("permissions-widened", widen_permissions),
    ]


@pytest.mark.parametrize(("name", "mutate"), _mutations(), ids=[m[0] for m in _mutations()])
def test_each_rule_fails_when_it_is_broken(name: str, mutate: Any) -> None:
    """A rule that nothing can break is not a rule: every mutation of the wiring must be reported."""
    ci = copy.deepcopy(_real())
    assert check_ci(mutate(ci)) != [], name


def test_the_new_test_files_exist() -> None:
    """The CI list names real files, so a rename cannot leave a dead entry.

    The portal-gated suites are checked too: they are not run by this repo's
    CI, but they are still this subsystem's suites and must exist.
    """
    for path in CI_TEST_FILES + PORTAL_GATED_TEST_FILES:
        assert (ROOT / path).is_file(), path


def test_the_judges_expected_projects_are_the_playwright_projects() -> None:
    """A project the judge does not expect could go missing unnoticed; one it expects wrongly always warns."""
    config = (ROOT / "e2e" / "playwright.config.ts").read_text(encoding="utf-8")
    projects = re.findall(r'\{ name: "([a-z-]+)", use:', config)
    expected = re.search(r"EXPECTED_PROJECTS = \(([^)]*)\)", JUDGE.read_text(encoding="utf-8"))
    assert projects, "no projects found in the Playwright config"
    assert re.findall(r'"([a-z-]+)"', expected[1]) == projects


def test_the_comparison_output_is_never_committed() -> None:
    """The measurements, screenshots and reports are run output, not source."""
    ignored = {line.strip() for line in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()}
    assert "e2e/design-compare/" in ignored


# KAN-281 (A15e): the report page is opened in real browsers by its own
# Playwright config when the pipeline that builds it returns (M6c). The
# files themselves are real today, so their pins stay.
REPORT_CONFIG = ROOT / "e2e" / "playwright.report.config.ts"
REPORT_SPEC = ROOT / "e2e" / "report_tests" / "design_report.spec.ts"
GITIGNORE = ROOT / ".gitignore"
TSCONFIG = ROOT / "e2e" / "tsconfig.json"


def check_report_page_files(config: str, gitignore: str, tsconfig: str, spec: str) -> list[str]:
    """Find what is wrong with the report page's own files.

    Args:
        config: The text of ``e2e/playwright.report.config.ts``.
        gitignore: The text of ``.gitignore``.
        tsconfig: The text of ``e2e/tsconfig.json``.
        spec: The text of the report spec.

    Returns:
        A list of problems; empty when the files are right.
    """
    problems: list[str] = []

    # The config: outside the default run's folder, its own results folder,
    # no server, three desktop engines.
    if 'testDir: "./report_tests"' not in config:
        problems.append("the report config must search ./report_tests, outside the default run's ./tests")
    if 'outputDir: "./report-test-results"' not in config:
        problems.append("the report config needs its own outputDir, or it empties the default run's traces")
    if "webServer" in re.sub(r"//[^\n]*", "", config):
        problems.append("the report config must start no server: the page is a file")
    for engine in ("chromium-desktop", "firefox-desktop", "webkit-desktop"):
        if f'name: "{engine}"' not in config:
            problems.append(f"the report config must run {engine}")
    included = json.loads(tsconfig).get("include", [])
    for entry in ("playwright.report.config.ts", "report_tests/**/*.ts"):
        if entry not in included:
            problems.append(f"e2e/tsconfig.json must include {entry}")

    # The spec: no sleeps and no positional locators (the repository's rule for browser tests).
    if re.search(r"\.(first|last|nth)\(|waitForTimeout", spec):
        problems.append("the report spec must not sleep or use positional locators")

    # The run output folders are ignored: measurements, traces and reports
    # are never source.
    lines = gitignore.splitlines()
    if "e2e/design-compare/" not in lines:
        problems.append("e2e/design-compare/ must be git-ignored")
    if "e2e/report-test-results/" not in lines:
        problems.append("e2e/report-test-results/ must be git-ignored")
    return problems


def _report_page_real() -> tuple[str, str, str, str]:
    """Load the real files the report page's pins live in.

    Returns:
        The config, ``.gitignore``, ``tsconfig.json`` and the spec, as text.
    """
    return (path.read_text(encoding="utf-8") for path in (REPORT_CONFIG, GITIGNORE, TSCONFIG, REPORT_SPEC))  # type: ignore[return-value]


def test_the_committed_report_page_files_have_no_problems() -> None:
    """The real report config, ignore list, tsconfig and spec satisfy every rule."""
    assert check_report_page_files(*_report_page_real()) == []


def _report_page_mutations() -> list[tuple[str, Any]]:
    """List the ways the report page's files can be broken.

    Returns:
        ``(id, mutate)`` pairs; ``mutate`` takes the four texts and returns the broken four.
    """

    def edit(index: int, old: str, new: str) -> Any:
        """Build a mutation that replaces text in one of the four texts (0 config .. 3 spec)."""

        def apply(*texts: str) -> tuple[str, ...]:
            """Edit the text."""
            changed = list(texts)
            assert old in changed[index], old
            changed[index] = changed[index].replace(old, new)
            return (changed[0], changed[1], changed[2], changed[3])

        return apply

    return [
        ("config-inside-default-folder", edit(0, 'testDir: "./report_tests"', 'testDir: "./tests"')),
        ("config-shares-output-dir", edit(0, 'outputDir: "./report-test-results"', 'outputDir: "./test-results"')),
        ("config-starts-a-server", edit(0, "defineConfig({", "defineConfig({\n  webServer: {},")),
        ("config-drops-firefox", edit(0, 'name: "firefox-desktop"', 'name: "other"')),
        ("tsconfig-skips-config", edit(2, '"playwright.report.config.ts"', '"x.ts"')),
        ("tsconfig-skips-folder", edit(2, '"report_tests/**/*.ts"', '"x/**/*.ts"')),
        ("spec-sleeps", edit(3, "await page.goto(", "await page.waitForTimeout(1); await page.goto(")),
        ("spec-positional", edit(3, 'page.locator("html")', 'page.locator("html").first()')),
        ("gitignore-commits-comparison-output", edit(1, "e2e/design-compare/", "e2e/design-compare-out/")),
        ("gitignore-commits-report-results", edit(1, "e2e/report-test-results/", "e2e/other-results/")),
    ]


@pytest.mark.parametrize(
    ("name", "mutate"), _report_page_mutations(), ids=[m[0] for m in _report_page_mutations()]
)
def test_each_report_page_rule_fails_when_it_is_broken(name: str, mutate: Any) -> None:
    """Every mutation of the report page's files must be reported."""
    texts = tuple(_report_page_real())
    assert check_report_page_files(*mutate(*texts)) != [], name


# DC-22 (C1b): a skipped test in CI is a green light with nothing behind it, so a skip is
# allowed only where it is right on every machine (the operating system) or where it is the
# toolchain guard, which CI turns into a failure with DC_REQUIRE_TOOLCHAIN=1.
_TESTS = ROOT / "tests"
#: The guard's condition as ``ast.unparse`` writes it, so spacing and brackets in a source file never matter.
_GUARDED_CONDITION = ast.unparse(ast.parse("not _toolchain_available() and not _toolchain_required()", mode="eval").body)
_SKIP_CALLS = {"skip", "skipif", "importorskip", "xfail"}


def check_skips(sources: dict[str, str]) -> list[str]:
    """Find the skips that could hide a test in CI.

    Args:
        sources: Test file names mapped to their source text.

    Returns:
        One problem per skip, ``xfail`` or ``importorskip`` that is neither on the operating
        system nor the toolchain guard; empty when every skip is allowed.
    """
    problems: list[str] = []
    for name, source in sources.items():
        for node in ast.walk(ast.parse(source)):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            called = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            if called not in _SKIP_CALLS:
                continue
            condition = ast.unparse(node.args[0]) if node.args else ""
            if called == "skipif" and (condition.startswith("os.name") or condition == _GUARDED_CONDITION):
                continue
            problems.append(f"{name}:{node.lineno}: {called}({condition}) can hide a test in CI; use the toolchain guard")
    return problems


def _test_sources() -> dict[str, str]:
    """Read every test module of this repository.

    Returns:
        Repository-relative names mapped to their text.
    """
    return {path.relative_to(ROOT).as_posix(): path.read_text(encoding="utf-8") for path in sorted(_TESTS.rglob("*.py"))}


def test_every_skip_in_the_suites_is_the_operating_system_or_the_toolchain_guard() -> None:
    """AC-C1b: the committed tests hold no skip that CI could mistake for a pass."""
    assert check_skips(_test_sources()) == []


@pytest.mark.parametrize(
    ("planted", "fragment"),
    [
        ('@pytest.mark.skipif(shutil.which("node") is None, reason="no node")\ndef test_x(): ...', "skipif"),
        ('@pytest.mark.skipif(not _toolchain_available(), reason="r")\ndef test_x(): ...', "skipif"),
        ('def test_x():\n    pytest.skip("not today")', "skip("),
        ('def test_x():\n    pytest.importorskip("yaml")', "importorskip"),
        ('@pytest.mark.xfail(reason="flaky")\ndef test_x(): ...', "xfail"),
        ('@pytest.mark.skip(reason="later")\ndef test_x(): ...', "skip("),
    ],
    ids=["node-lookup", "toolchain-without-guard", "bare-skip", "importorskip", "xfail", "skip-mark"],
)
def test_an_unguarded_skip_is_reported(planted: str, fragment: str) -> None:
    """AC-C1b: each way of hiding a test from CI is named by the scan."""
    found = check_skips({"tests/unit/test_planted.py": planted})
    assert len(found) == 1
    assert fragment in found[0]


def test_the_guard_and_the_operating_system_skips_are_allowed() -> None:
    """The two permitted forms pass, so the scan is not simply forbidding every skip."""
    allowed = (
        '@pytest.mark.skipif(os.name == "nt", reason="posix")\ndef test_x(): ...\n'
        '@pytest.mark.skipif(not _toolchain_available() and not _toolchain_required(), reason="r")\ndef test_y(): ...\n'
    )
    assert check_skips({"tests/unit/test_planted.py": allowed}) == []


# DC-22 (C1-C8): the engine's own CI. Six jobs on one pinned image, every action pinned to a commit,
# the browser jobs with no retries, and the lint, type and release-tag gates. Rules that need the
# comment after a pinned action (``# v7.0.1``) read the file's text, since YAML parsing drops comments.
IMAGE = "ubuntu-26.04"
UNIT_JOB, LINT_JOB, ENGINE_JOB, REPORT_JOB = (
    "unit-and-contract-tests",
    "lint-and-types",
    "engine-browser-tests",
    "report-browser-check",
)
DRY_JOB, CHECK_JOB = "design-compare-dry-run", "design-compare-dry-run-check"
ALL_JOBS = {UNIT_JOB, LINT_JOB, ENGINE_JOB, REPORT_JOB, DRY_JOB, CHECK_JOB}
LONGEST_JOB_MINUTES = 15
READ_ONLY = {"contents": "read"}
RUFF_PIN = "ruff==0.17.0"
TAG_CONDITION = "startsWith(github.ref, 'refs/tags/v')"
TAG_COMMAND = 'python scripts/check_release_tag.py "$GITHUB_REF_NAME"'
PLAYWRIGHT_CONFIGS = ("playwright.config.ts", "report.config.ts")
RUFF_RULES = ["E4", "E7", "E9", "F", "B", "RUF015", "SIM102", "UP012"]
_ACTION_USE = re.compile(r"^\s*(?:-\s+)?uses:\s*(\S+)(.*)$")
_PINNED_COMMENT = re.compile(r"^\s*#\s*v\d+(?:\.\d+)*\s*$")


def _job_steps(ci: dict[str, Any], job: str) -> list[dict[str, Any]]:
    """Return a job's steps, or none when the job or its steps are absent.

    Args:
        ci: The parsed workflow.
        job: The job's name.

    Returns:
        The steps in order.
    """
    return list(ci.get("jobs", {}).get(job, {}).get("steps", []))


def _step_index(steps: list[dict[str, Any]], *, run: str | None = None, uses: str | None = None) -> int:
    """Find the position of the first step that runs a text or uses an action.

    Args:
        steps: A job's steps.
        run: A text the step's ``run`` must contain.
        uses: A prefix the step's ``uses`` must start with.

    Returns:
        The step's index, or ``-1`` when none matches.
    """
    for index, step in enumerate(steps):
        if run is not None and run in str(step.get("run", "")):
            return index
        if uses is not None and str(step.get("uses", "")).startswith(uses):
            return index
    return -1


def check_pins(text: str) -> list[str]:
    """Find every action that is not pinned to a commit with its version in a comment.

    Args:
        text: The workflow file's text.

    Returns:
        One problem per floating action or per pinned action without a ``# vX.Y.Z`` comment.
    """
    problems: list[str] = []
    for line in text.splitlines():
        found = _ACTION_USE.match(line)
        # A local reusable workflow has no ``@``: it is this repository's own file.
        if not found or "@" not in found[1]:
            continue
        if not re.fullmatch(r"[^@\s]+@[0-9a-f]{40}", found[1]):
            problems.append(f"{found[1]} is not pinned to a full commit")
        elif not _PINNED_COMMENT.match(found[2]):
            problems.append(f"{found[1]} carries no version comment")
    return problems


def check_engine_ci(ci: dict[str, Any], text: str, configs: dict[str, str], ruff: dict[str, Any]) -> list[str]:
    """Find what is wrong with the engine's CI beyond the unit job's suite list.

    Args:
        ci: The parsed workflow.
        text: The workflow file's text, for the rules that read comments.
        configs: Each engine Playwright config's file name mapped to its text.
        ruff: The parsed ``ruff.toml``.

    Returns:
        A list of problems; empty when the engine's CI is right.
    """
    problems: list[str] = []
    jobs = ci.get("jobs", {})

    # The triggers: a tag push runs the release-tag check, a branch push and a pull request run the rest.
    push = ci.get("on", {}).get("push")
    if push != {"branches": ["**"], "tags": ["v*"]}:
        problems.append(f"the push trigger must be every branch and v* tags, not {push!r}")
    if set(jobs) != ALL_JOBS:
        problems.append(f"the job set must be {sorted(ALL_JOBS)}, not {sorted(jobs)}")

    # One pinned image, so a laptop's Docker image or a runner migration cannot change what is measured.
    problems += [f"{name} must run on {IMAGE}, not {job['runs-on']}" for name, job in jobs.items() if job.get("runs-on", IMAGE) != IMAGE]
    if "ubuntu-latest" in text:
        problems.append("ubuntu-latest must not appear anywhere in ci.yml")

    # Every action by commit, with its version in a comment.
    problems += check_pins(text)

    # Time limits and permissions: a stuck job ends, and a job that runs steps reads the repository only.
    for name, job in jobs.items():
        limit = job.get("timeout-minutes")
        if "uses" in job and limit is not None:
            problems.append(f"{name} calls a workflow, which GitHub does not allow a timeout on")
        if "steps" in job and not (isinstance(limit, int) and 0 < limit <= LONGEST_JOB_MINUTES):
            problems.append(f"{name} needs a timeout-minutes of 1 to {LONGEST_JOB_MINUTES}")
        if "steps" in job and job.get("permissions", READ_ONLY) != READ_ONLY:
            problems.append(f"{name} must keep the token read-only")

    # The unit job installs the toolchain before the suites that need it, and says it is required.
    unit = _job_steps(ci, UNIT_JOB)
    pytest_at = _step_index(unit, run="python -m pytest")
    for label, at in (
        ("Node 24", _step_index(unit, uses="actions/setup-node@")),
        ("npm ci", _step_index(unit, run="npm ci")),
        ("the Chromium install", _step_index(unit, run="npx playwright install --with-deps chromium")),
    ):
        if not -1 < at < pytest_at:
            problems.append(f"{UNIT_JOB} must install {label} before the pytest step")
    node = [s for s in unit if str(s.get("uses", "")).startswith("actions/setup-node@")]
    if [s.get("with", {}).get("node-version") for s in node] != ["24"]:
        problems.append(f"{UNIT_JOB} must pin Node 24")
    env = unit[pytest_at].get("env", {}) if pytest_at >= 0 else {}
    if env.get("DC_REQUIRE_TOOLCHAIN") != "1":
        problems.append(f"{UNIT_JOB}'s pytest step must set DC_REQUIRE_TOOLCHAIN to 1")
    folder = env.get("DC_ACTUAL_OUTPUT_DIR", "")
    uploads = [s for s in unit if str(s.get("uses", "")).startswith("actions/upload-artifact@")]
    if not folder or [(s.get("if"), s.get("with", {}).get("path")) for s in uploads] != [("failure()", folder)]:
        problems.append(f"{UNIT_JOB} must upload DC_ACTUAL_OUTPUT_DIR, only on failure")

    # Lint, types and the release tag, in one job that needs no browser.
    lint = _job_steps(ci, LINT_JOB)
    if _step_index(lint, run=f"pip install {RUFF_PIN}") < 0:
        problems.append(f"{LINT_JOB} must install {RUFF_PIN}")
    if _step_index(lint, run="ruff check .") < 0:
        problems.append(f"{LINT_JOB} must run ruff check .")
    if _step_index(lint, run="npm run typecheck") < 0:
        problems.append(f"{LINT_JOB} must run npm run typecheck")
    tagged = [(s.get("if"), s.get("run")) for job in jobs.values() for s in job.get("steps", []) if "scripts/check_release_tag.py" in str(s.get("run", ""))]
    if tagged != [(TAG_CONDITION, TAG_COMMAND)]:
        problems.append(f"exactly one step, in {LINT_JOB}, must run {TAG_COMMAND} when {TAG_CONDITION}")
    elif _step_index(lint, run="scripts/check_release_tag.py") < 0:
        problems.append(f"the release-tag step must be in {LINT_JOB}")

    # The two browser jobs: what they run, which browsers, and that a missing browser fails.
    for job, run, browsers in (
        (ENGINE_JOB, "npm test", "chromium"),
        (REPORT_JOB, "npx playwright test --config=report.config.ts", "chromium firefox webkit"),
    ):
        steps = _job_steps(ci, job)
        if _step_index(steps, run=f"npx playwright install --with-deps {browsers}") < 0:
            problems.append(f"{job} must install {browsers}")
        if _step_index(steps, run=run) < 0:
            problems.append(f"{job} must run {run}")
        if _step_index(steps, uses="actions/setup-node@") < 0 or _step_index(steps, run="npm ci") < 0:
            problems.append(f"{job} must set up Node and run npm ci")
        if _step_index(steps, uses="actions/setup-python@") < 0:
            problems.append(f"{job} must set up Python: its global setup runs the engine")
        # The report spec skips a browser that is not installed unless this is set; a skip would pass.
        required = any(step.get("env", {}).get("DC_REQUIRE_TOOLCHAIN") == "1" for step in steps)
        if job == REPORT_JOB and not required:
            problems.append(f"{job} must set DC_REQUIRE_TOOLCHAIN to 1, so a missing browser fails")

    # No retries: a flaky test is fixed, not run until it turns green.
    if "--retries" in text:
        problems.append("ci.yml must not pass --retries")
    problems += [f"{name} must not set retries" for name, config in configs.items() if re.search(r"\bretries\s*:", config)]

    # The lint rules are stated, not inherited, and their target is the oldest interpreter in use.
    lint_table = ruff.get("lint", {})
    if ruff.get("target-version") != "py311":
        problems.append("ruff.toml must target py311")
    if "reference" not in ruff.get("extend-exclude", []):
        problems.append("ruff.toml must leave reference/ out")
    if lint_table.get("select") != RUFF_RULES or lint_table.get("ignore") != ["B905"]:
        problems.append(f"ruff.toml must select exactly {RUFF_RULES} and ignore only B905")

    return problems


def _real_engine_ci_inputs() -> tuple[dict[str, Any], str, dict[str, str], dict[str, Any]]:
    """Load what :func:`check_engine_ci` reads from the repository.

    Returns:
        The parsed workflow, its text, the Playwright configs by name, and the parsed ``ruff.toml``.
    """
    import tomllib

    text = CI_FILE.read_text(encoding="utf-8")
    configs = {name: (ROOT / "engine" / name).read_text(encoding="utf-8") for name in PLAYWRIGHT_CONFIGS}
    ruff = tomllib.loads((ROOT / "ruff.toml").read_text(encoding="utf-8"))
    return yaml.safe_load(text), text, configs, ruff


def test_the_engine_ci_has_no_problems() -> None:
    """AC-C1..C8: the committed workflow, configs and lint rules satisfy every engine-CI rule."""
    assert check_engine_ci(*_real_engine_ci_inputs()) == []


def _engine_ci_mutations() -> list[tuple[str, Any]]:
    """List the ways the engine's CI can be broken, each as an id and a function that breaks copies of the inputs.

    Returns:
        ``(id, mutate)`` pairs; ``mutate`` takes ``(ci, text, configs, ruff)`` and returns the broken four.
    """

    def on_job(job: str, change: Any) -> Any:
        """Build a mutation that changes one job of the parsed workflow."""

        def mutate(ci: dict, text: str, configs: dict, ruff: dict) -> tuple:
            """Apply the change to the named job."""
            change(ci["jobs"][job])
            return ci, text, configs, ruff

        return mutate

    def on_step(job: str, find: dict[str, str], change: Any) -> Any:
        """Build a mutation that changes the first step of a job that matches ``find``."""

        def mutate(ci: dict, text: str, configs: dict, ruff: dict) -> tuple:
            """Apply the change to the matching step."""
            step = next(s for s in ci["jobs"][job]["steps"] if all(v in str(s.get(k, "")) for k, v in find.items()))
            change(step)
            return ci, text, configs, ruff

        return mutate

    def on_text(old: str, new: str) -> Any:
        """Build a mutation that changes the workflow's text (and so what the text rules see)."""

        def mutate(ci: dict, text: str, configs: dict, ruff: dict) -> tuple:
            """Replace one occurrence in the text."""
            assert old in text, old
            return ci, text.replace(old, new, 1), configs, ruff

        return mutate

    def drop_step(job: str, find: dict[str, str]) -> Any:
        """Build a mutation that removes the first matching step from a job."""

        def mutate(ci: dict, text: str, configs: dict, ruff: dict) -> tuple:
            """Remove the step."""
            steps = ci["jobs"][job]["steps"]
            steps.remove(next(s for s in steps if all(v in str(s.get(k, "")) for k, v in find.items())))
            return ci, text, configs, ruff

        return mutate

    def others(change: Any) -> Any:
        """Build a mutation that changes the configs or the ruff table."""

        def mutate(ci: dict, text: str, configs: dict, ruff: dict) -> tuple:
            """Apply the change."""
            change(ci, configs, ruff)
            return ci, text, configs, ruff

        return mutate

    return [
        ("push-without-tags", others(lambda ci, c, r: ci["on"]["push"].pop("tags"))),
        ("tag-pattern-widened", others(lambda ci, c, r: ci["on"]["push"].update(tags=["*"]))),
        ("job-dropped", others(lambda ci, c, r: ci["jobs"].pop(REPORT_JOB))),
        ("image-floating", on_job(UNIT_JOB, lambda job: job.update({"runs-on": "ubuntu-latest"}))),
        ("image-older", on_job(CHECK_JOB, lambda job: job.update({"runs-on": "ubuntu-24.04"}))),
        ("image-named-in-a-comment", on_text("name: ci\n", "name: ci\n# was ubuntu-latest\n")),
        ("action-floating", on_text("actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1", "actions/checkout@v7")),
        ("action-version-comment-missing", on_text(" # v7.0.1\n", "\n")),
        ("timeout-missing", on_job(ENGINE_JOB, lambda job: job.pop("timeout-minutes"))),
        ("timeout-too-long", on_job(UNIT_JOB, lambda job: job.update({"timeout-minutes": 60}))),
        ("timeout-on-a-calling-job", on_job(DRY_JOB, lambda job: job.update({"timeout-minutes": 30}))),
        ("permissions-widened-on-a-job", on_job(LINT_JOB, lambda job: job.update({"permissions": {"contents": "write"}}))),
        ("node-step-dropped", drop_step(UNIT_JOB, {"uses": "actions/setup-node@"})),
        ("node-version-drift", on_step(UNIT_JOB, {"uses": "actions/setup-node@"}, lambda s: s["with"].update({"node-version": "22"}))),
        ("npm-install-dropped", drop_step(UNIT_JOB, {"run": "npm ci"})),
        ("chromium-install-dropped", drop_step(UNIT_JOB, {"run": "playwright install"})),
        ("toolchain-requirement-dropped", on_step(UNIT_JOB, {"run": "python -m pytest"}, lambda s: s["env"].pop("DC_REQUIRE_TOOLCHAIN"))),
        ("actual-output-never-uploaded", drop_step(UNIT_JOB, {"uses": "actions/upload-artifact@"})),
        ("actual-output-uploaded-always", on_step(UNIT_JOB, {"uses": "actions/upload-artifact@"}, lambda s: s.update({"if": "always()"}))),
        ("ruff-pin-moved", on_step(LINT_JOB, {"run": "ruff=="}, lambda s: s.update({"run": s["run"].replace("0.17.0", "0.18.0")}))),
        ("ruff-not-run", drop_step(LINT_JOB, {"run": "ruff check"})),
        ("typecheck-not-run", drop_step(LINT_JOB, {"run": "npm run typecheck"})),
        ("tag-check-without-condition", on_step(LINT_JOB, {"run": "scripts/check_release_tag.py"}, lambda s: s.pop("if"))),
        ("tag-check-on-every-ref", on_step(LINT_JOB, {"run": "scripts/check_release_tag.py"}, lambda s: s.update({"if": "always()"}))),
        ("tag-check-moved-to-another-job", others(lambda ci, c, r: ci["jobs"][UNIT_JOB]["steps"].append(ci["jobs"][LINT_JOB]["steps"].pop(next(i for i, s in enumerate(ci["jobs"][LINT_JOB]["steps"]) if "scripts/check_release_tag.py" in str(s.get("run", ""))))))),
        ("engine-tests-not-run", drop_step(ENGINE_JOB, {"run": "npm test"})),
        ("report-firefox-not-installed", on_step(REPORT_JOB, {"run": "playwright install"}, lambda s: s.update({"run": s["run"].replace(" firefox", "")}))),
        ("report-check-not-run", drop_step(REPORT_JOB, {"run": "report.config.ts"})),
        ("report-job-may-skip-a-browser", others(lambda ci, c, r: [s.get("env", {}).pop("DC_REQUIRE_TOOLCHAIN", None) for s in ci["jobs"][REPORT_JOB]["steps"]])),
        ("browser-job-without-python", drop_step(ENGINE_JOB, {"uses": "actions/setup-python@"})),
        ("retries-on-the-command", on_text("npm test", "npm test -- --retries=2")),
        ("retries-in-the-engine-config", others(lambda ci, c, r: c.update({"playwright.config.ts": c["playwright.config.ts"] + "\nretries: 2,\n"}))),
        ("retries-in-the-report-config", others(lambda ci, c, r: c.update({"report.config.ts": c["report.config.ts"] + "\nretries: 1,\n"}))),
        ("ruff-target-moved", others(lambda ci, c, r: r.update({"target-version": "py312"}))),
        ("ruff-scans-the-archive", others(lambda ci, c, r: r.update({"extend-exclude": []}))),
        ("ruff-rule-dropped", others(lambda ci, c, r: r["lint"]["select"].remove("B"))),
        ("ruff-ignores-more", others(lambda ci, c, r: r["lint"]["ignore"].append("F401"))),
    ]


@pytest.mark.parametrize(("name", "mutate"), _engine_ci_mutations(), ids=[m[0] for m in _engine_ci_mutations()])
def test_each_engine_ci_rule_fails_when_it_is_broken(name: str, mutate: Any) -> None:
    """AC-C8: every rule of the engine's CI has a mutation that is reported."""
    inputs = copy.deepcopy(_real_engine_ci_inputs())
    assert check_engine_ci(*mutate(*inputs)) != [], name

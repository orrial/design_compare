"""Contract tests for the receiver's cross-ticket constants (DC-24, R7).

The receiver is one side of several contracts: with GitHub's manifest
(the permissions it needs are the manifest's), with the engine (the
config file name), with the m6b workflow (the caller template and the
correlation record), and with DC-32/DC-16 (the artifacts the workflow
uploads and the marker each comment carries). Each ``check_*`` function returns
the list of broken rules, so every rule is proven twice: the committed
file has none, and a copy broken in that one way has some. Traces to
R7/R8 in ``.requirements/20261129T220531Z_m7b_receiver/REQUIREMENTS.md``.
"""

from __future__ import annotations

import ast
import copy
import html
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from types import SimpleNamespace
from typing import Any, Callable

import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st

_ROOT = Path(__file__).resolve().parents[2]
_RECEIVER = _ROOT / "app" / "receiver"
_CALLER_TEMPLATE = _ROOT / "app" / "templates" / "design-compare.caller.yml"
_SKELETON = _ROOT / "app" / "templates" / "design-compare.json"

_ENGINE_REPOSITORY = "orrial/design_compare"
_ENGINE_SHA = "b" * 40

#: The comment's machine marker for the shared fixture triple.
MARKER = (
    "<!-- design-compare verdict: installation=12"
    " repository=orrial/project pull_request=7 -->"
)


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


CONTRACT = _load("receiver_contract_suite_target", _RECEIVER / "contract.py")
RECORDS = _load("receiver_records_suite_target", _RECEIVER / "records.py")
RENDERING = _load("receiver_rendering_suite_target", _RECEIVER / "rendering.py")
MANIFEST_SUITE = _load("app_manifest_suite", _ROOT / "tests" / "integration" / "test_app_manifest_contract.py")
M6B = _load(
    "m6b_workflow_suite",
    _ROOT / "tests" / "integration" / "test_design_compare_workflow_contract.py",
)
ENGINE_CONFIG = _load("engine_config_suite_target", _ROOT / "engine" / "config.py")


def check_permissions(required: dict[str, str], manifest_permissions: dict[str, str]) -> list[str]:
    """Check the receiver's required permissions against the manifest's.

    The sets must be equal after excluding ``metadata``: GitHub grants
    metadata read to every app and it cannot be requested in a
    manifest, so the manifest's ``default_permissions`` lists five keys
    while the receiver's required set lists the same five.

    Args:
        required: The receiver's required permission set.
        manifest_permissions: The manifest's ``default_permissions``.

    Returns:
        A list of problems; empty when the sets match.
    """
    problems: list[str] = []
    wanted = {k: v for k, v in manifest_permissions.items() if k != "metadata"}
    if required != wanted:
        problems.append(f"required permissions {required} must equal the manifest's {wanted} (metadata excluded)")
    return problems


def check_no_github_token(sources: dict[str, str]) -> list[str]:
    """Check that no receiver source names ``GITHUB_TOKEN`` (R-H6).

    The app identity is the only comment identity; a fallback posting
    path under the workflow's own token is exactly what R-H6 forbids.

    Args:
        sources: Mapping of file name to source text for every file
            under ``app/receiver/``.

    Returns:
        A list of problems naming each offending file.
    """
    return [name for name, text in sources.items() if "GITHUB_TOKEN" in text]


def check_config_name(receiver_name: str, engine_name: str, skeleton_filename: str) -> list[str]:
    """Check the config file name is spelled identically on all three sides.

    The receiver's constant, the engine's constant and the skeleton
    file's actual name must agree: the receiver detects "configured"
    by this name, the engine loads the file by it, and the welcome PR
    ships it.

    Args:
        receiver_name: ``contract.CONFIG_FILENAME``.
        engine_name: ``engine/config.py``'s ``CONFIG_FILENAME``.
        skeleton_filename: The committed skeleton's file name.

    Returns:
        A list of problems; empty when all three agree.
    """
    problems: list[str] = []
    if receiver_name != engine_name:
        problems.append(f"the receiver's config name {receiver_name!r} must equal the engine's {engine_name!r}")
    if receiver_name != skeleton_filename:
        problems.append(f"the receiver's config name {receiver_name!r} must equal the skeleton file's {skeleton_filename!r}")
    return problems


def check_fixed_lines(module: Any) -> list[str]:
    """Check the receiver's fixed lines carry their marker and name their subject.

    Args:
        module: The ``contract`` module (or a stand-in namespace) whose
            line builders are under test.

    Returns:
        A list of problems; empty when the three lines are right.
    """
    run_url = "https://github.example/orrial/project/actions/runs/1234"
    problems: list[str] = []
    failure = module.failure_line(MARKER, run_url)
    if MARKER not in failure:
        problems.append("the failure line must embed the machine marker (master R-H7)")
    if run_url not in failure:
        problems.append("the failure line must name the Actions run")
    missing = module.missing_workflow_line(MARKER)
    if MARKER not in missing:
        problems.append("the missing-workflow line must embed the machine marker")
    if module.CALLER_PATH not in missing:
        problems.append("the missing-workflow line must name the caller file")
    fallback = module.fallback_line(MARKER, run_url)
    if MARKER not in fallback:
        problems.append("the fallback line must embed the machine marker")
    if run_url not in fallback or module.COMMENT_FILE not in fallback:
        problems.append("the fallback line must point at the artifact (the run and comment.md)")
    return problems


def _m6b_record() -> dict[str, Any]:
    """Build the canonical correlation record from the m6b suite's known run.

    Returns:
        The record exactly as the m6b suite's checker expects it.
    """
    known = M6B._KNOWN_RUN  # noqa: SLF001 - the suite exports its constants for reuse
    inputs = {name: known[f"DC_INPUT_{name.upper()}"] for name in M6B._ALL_INPUTS}
    return {
        "schema_version": 1,
        **{name: inputs[name] for name in M6B._DISPATCH_INPUTS},
        "inputs": inputs,
        "engine": {"repository": known["DC_ENGINE_REPOSITORY"], "sha": known["DC_ENGINE_SHA"]},
        "run": {"id": int(known["DC_RUN_ID"]), "attempt": int(known["DC_RUN_ATTEMPT"])},
    }


def test_the_required_permissions_equal_the_manifest_minus_metadata() -> None:
    """The manifest and the receiver's required set agree (issues included, metadata excluded)."""
    manifest_permissions = MANIFEST_SUITE._real()["default_permissions"]
    assert check_permissions(CONTRACT.REQUIRED_PERMISSIONS, manifest_permissions) == []


def test_the_manifest_contract_still_holds_with_issues() -> None:
    """The manifest (now with issues write) is exactly the canonical registration input."""
    assert MANIFEST_SUITE.check_manifest(MANIFEST_SUITE._real()) == []


def test_the_config_file_name_matches_the_engine_s() -> None:
    """The receiver and the engine must spell the config file name identically."""
    assert check_config_name(CONTRACT.CONFIG_FILENAME, ENGINE_CONFIG.CONFIG_FILENAME, _SKELETON.name) == []


def test_the_constants_are_the_pinned_values() -> None:
    """Each cross-ticket constant holds the exact agreed value."""
    assert CONTRACT.CALLER_PATH == ".github/workflows/design-compare-caller.yml"
    assert CONTRACT.WELCOME_BRANCH == "design-compare-welcome"
    assert CONTRACT.CORRELATION_ARTIFACT == "design-compare-correlation"
    assert CONTRACT.CORRELATION_FILE == "correlation.json"
    assert CONTRACT.COMMENT_ARTIFACT == "design-compare-comment"
    assert CONTRACT.COMMENT_FILE == "comment.md"
    assert CONTRACT.COMMENT_BODY_LIMIT == 65536


def test_the_rendered_caller_passes_the_m6b_caller_contract() -> None:
    """The receiver's rendering satisfies the m6b suite's caller checker, byte-for-byte with its own."""
    rendered = RENDERING.render_caller(_ENGINE_REPOSITORY, _ENGINE_SHA)
    parsed = yaml.safe_load(rendered)
    parsed["on"] = parsed.pop(True)
    assert M6B.check_caller(parsed) == []
    assert rendered == M6B.render_caller(
        _CALLER_TEMPLATE.read_text(encoding="utf-8"),
        engine_repository=_ENGINE_REPOSITORY,
        engine_sha=_ENGINE_SHA,
    )


def test_the_m6b_record_validates_and_matches_through_the_receiver() -> None:
    """The record built from the m6b suite's own known run passes the receiver's validator."""
    record = _m6b_record()
    assert RECORDS.validate(record) == []
    assert M6B.check_correlation_record(record) == []
    assert RECORDS.matches_delivery(
        record,
        installation_id=record["installation_id"],
        repository=record["repository"],
        run_id=record["run"]["id"],
    )


def test_the_fixed_lines_carry_their_marker_and_subject() -> None:
    """Failure, missing-workflow and fallback lines each embed the marker and name the subject."""
    assert check_fixed_lines(CONTRACT) == []


def test_no_receiver_source_names_github_token() -> None:
    """No file under app/receiver/ carries the forbidden fallback identity (R-H6)."""
    sources = {
        path.name: path.read_text(encoding="utf-8")
        for path in sorted(_RECEIVER.glob("*.py"))
    }
    assert sources, "the receiver package must exist"
    assert check_no_github_token(sources) == []


def check_hand_over_names(workflow: dict, receiver: Any, report: Any) -> list[str]:
    """Check the workflow's uploads against everyone who looks for them (DC-32).

    The receiver finds artifacts by name, the engine writes the files, and the
    comment tells a person what to download; each must say the same thing.

    Args:
        workflow: The parsed reusable workflow.
        receiver: The receiver's contract module or a stand-in.
        report: The engine's report module or a stand-in.

    Returns:
        A list of problems; empty when every name agrees.
    """
    steps = workflow["jobs"]["compare"]["steps"]
    uploads = {
        step["with"]["name"]: tuple(step["with"]["path"].rsplit("/", 1))
        for step in steps
        if str(step.get("uses", "")).startswith("actions/upload-artifact@")
    }
    problems: list[str] = []
    for artifact, file in (
        (receiver.CORRELATION_ARTIFACT, receiver.CORRELATION_FILE),
        (receiver.COMMENT_ARTIFACT, receiver.COMMENT_FILE),
    ):
        if uploads.get(artifact, ("", ""))[1] != file:
            problems.append(f"the workflow must upload {file} as {artifact}")
    if receiver.COMMENT_FILE != report.COMMENT_NAME:
        problems.append("the engine must write the comment file the receiver reads")
    holders = [name for name, (_, file) in uploads.items() if file == report.REPORT_NAME]
    if len(holders) != 1:
        problems.append(f"exactly one artifact must hold {report.REPORT_NAME}, found {holders}")
    else:
        sentence = report._closing_sentence("https://run")
        if f"`{holders[0]}`" not in sentence or f"`{report.REPORT_NAME}`" not in sentence:
            problems.append("the comment must name the artifact and file that hold the report")
    # The results are read from the folder the engine is told to write.
    command = next(str(step["run"]) for step in steps if "run.py" in str(step.get("run", "")))
    out_dir = command.split('--out-dir "')[1].split('"')[0].replace("$RUNNER_TEMP", "${{ runner.temp }}")
    # Only result uploads (unconditional, not debug/correlation) must come from out_dir.
    _result_cond = "${{ !cancelled() }}"
    result_uploads = {
        step["with"]["name"]: tuple(step["with"]["path"].rsplit("/", 1))
        for step in steps
        if str(step.get("uses", "")).startswith("actions/upload-artifact@") and step.get("if") == _result_cond
    }
    elsewhere = [name for name, (folder, _) in result_uploads.items() if folder != out_dir]
    if elsewhere:
        problems.append(f"results must be uploaded from the engine's out-dir: {elsewhere}")
    return problems


def _reusable() -> dict:
    """Parse the committed reusable workflow.

    Returns:
        The parsed workflow.
    """
    return M6B._yaml(M6B._REUSABLE)


def test_the_hand_over_names_agree() -> None:
    """Workflow, receiver, engine and comment text name the same artifacts and files."""
    assert check_hand_over_names(_reusable(), CONTRACT, M6B.RUN.report) == []


# Mutation cases: each way a contract could quietly break must be
# reported by its checker. (id, checker, mutate) triples; the checker
# receives the mutated inputs and must return non-empty.
def _mutations() -> list[tuple[str, Callable[[], list[str]]]]:
    """List the contract breakages, each as an id and a closure that must report it.

    Returns:
        ``(id, broken_check)`` pairs; ``broken_check`` runs the checker
        against a mutated copy and returns its problems.
    """

    def drop_required_permission() -> list[str]:
        """Drop issues from the receiver's required set."""
        return check_permissions(
            {k: v for k, v in CONTRACT.REQUIRED_PERMISSIONS.items() if k != "issues"},
            MANIFEST_SUITE._real()["default_permissions"],
        )

    def weaken_required_permission() -> list[str]:
        """Weaken contents to read in the receiver's required set."""
        broken = dict(CONTRACT.REQUIRED_PERMISSIONS)
        broken["contents"] = "read"
        return check_permissions(broken, MANIFEST_SUITE._real()["default_permissions"])

    def widen_manifest() -> list[str]:
        """Grow the manifest's permission set."""
        manifest = copy.deepcopy(MANIFEST_SUITE._real())
        manifest["default_permissions"]["deployments"] = "write"
        return check_permissions(CONTRACT.REQUIRED_PERMISSIONS, manifest["default_permissions"])

    def sneak_github_token() -> list[str]:
        """Plant the forbidden identity in one receiver source."""
        sources = {
            path.name: path.read_text(encoding="utf-8") for path in _RECEIVER.glob("*.py")
        }
        name = sorted(sources)[0]
        sources[name] = sources[name] + "\nGITHUB_TOKEN = os.environ.get('GITHUB_TOKEN')\n"
        return check_no_github_token(sources)

    def drift_config_name() -> list[str]:
        """Rename the receiver's config constant, against the real engine and skeleton."""
        return check_config_name(
            "design-compare.yaml", ENGINE_CONFIG.CONFIG_FILENAME, _SKELETON.name
        )

    def drift_engine_config_name() -> list[str]:
        """Rename the engine's config constant, against the real receiver."""
        return check_config_name(
            CONTRACT.CONFIG_FILENAME, "screens.json", _SKELETON.name
        )

    def _broken_contract(**overrides: Any) -> Any:
        """Build a contract stand-in with selected builders replaced.

        Args:
            overrides: Attribute values to replace on the stand-in.

        Returns:
            A namespace carrying the contract's attributes, with the
            overrides applied.
        """
        names = ("CALLER_PATH", "COMMENT_FILE", "COMMENT_ARTIFACT", "failure_line", "missing_workflow_line", "fallback_line")
        values = {name: getattr(CONTRACT, name) for name in names}
        values.update(overrides)
        return SimpleNamespace(**values)

    def unmark_failure_line() -> list[str]:
        """Break a contract copy whose failure line lost its marker."""
        return check_fixed_lines(
            _broken_contract(failure_line=lambda marker_text, run_url: f"design-compare run {run_url} failed.")
        )

    def unname_run_in_failure_line() -> list[str]:
        """Break a contract copy whose failure line lost the run link."""
        return check_fixed_lines(
            _broken_contract(failure_line=lambda marker_text, run_url: f"{marker_text}\ndesign-compare failed.")
        )

    def unname_caller_in_missing_line() -> list[str]:
        """Break a contract copy whose missing-workflow line lost the caller path."""
        return check_fixed_lines(
            _broken_contract(
                missing_workflow_line=lambda marker_text: (
                    f"{marker_text}\ndesign-compare could not start."
                )
            )
        )

    def fallback_line_unpointed() -> list[str]:
        """Break a contract copy whose fallback line lost the artifact pointer."""
        return check_fixed_lines(
            _broken_contract(
                fallback_line=lambda marker_text, run_url: f"{marker_text}\nverdict too large."
            )
        )

    def _report(**overrides: Any) -> Any:
        """Build a report-module stand-in with selected names replaced.

        Args:
            overrides: Attribute values to replace on the stand-in.

        Returns:
            A namespace carrying the report module's shared names.
        """
        names = ("REPORT_NAME", "COMMENT_NAME", "_closing_sentence")
        values = {name: getattr(M6B.RUN.report, name) for name in names}
        values.update(overrides)
        return SimpleNamespace(**values)

    def _rewired(position: int, **settings: str) -> list[str]:
        """Check the real names against a workflow with one upload changed.

        Args:
            position: The upload step's position.
            settings: The ``with`` values to replace.

        Returns:
            The checker's problems.
        """
        workflow = _reusable()
        workflow["jobs"]["compare"]["steps"][position]["with"].update(settings)
        return check_hand_over_names(workflow, CONTRACT, M6B.RUN.report)

    # Upload positions count every step before them; DC-25's uv step sits at
    # position 8, DC-34's "Prepare the app's user" step at position 9, and
    # the debug test-results upload at position 11, so results start at 12.
    def report_artifact_renamed() -> list[str]:
        """Rename the report artifact, leaving the comment text behind."""
        return _rewired(12, name="design-report")

    def comment_artifact_renamed() -> list[str]:
        """Rename the artifact the receiver downloads."""
        return _rewired(13, name="design-comment")

    def results_from_another_folder() -> list[str]:
        """Upload the data file from a folder the engine does not write."""
        return _rewired(14, path="${{ runner.temp }}/elsewhere/fidelity.json")

    def receiver_reads_another_file() -> list[str]:
        """Rename the file the receiver reads, against the real workflow."""
        receiver = SimpleNamespace(
            CORRELATION_ARTIFACT=CONTRACT.CORRELATION_ARTIFACT,
            CORRELATION_FILE=CONTRACT.CORRELATION_FILE,
            COMMENT_ARTIFACT=CONTRACT.COMMENT_ARTIFACT,
            COMMENT_FILE="verdict.md",
        )
        return check_hand_over_names(_reusable(), receiver, M6B.RUN.report)

    def engine_writes_another_report() -> list[str]:
        """Rename the engine's report file, against the real workflow."""
        return check_hand_over_names(_reusable(), CONTRACT, _report(REPORT_NAME="report.html"))

    def engine_writes_another_comment() -> list[str]:
        """Rename the engine's comment file, against the real workflow."""
        return check_hand_over_names(_reusable(), CONTRACT, _report(COMMENT_NAME="verdict.md"))

    def comment_text_names_another_artifact() -> list[str]:
        """Change the words that tell a person what to download."""
        broken = _report(_closing_sentence=lambda url: f"download `report` from {url}")
        return check_hand_over_names(_reusable(), CONTRACT, broken)

    return [
        ("report-artifact-renamed", report_artifact_renamed),
        ("comment-artifact-renamed", comment_artifact_renamed),
        ("results-from-another-folder", results_from_another_folder),
        ("receiver-reads-another-file", receiver_reads_another_file),
        ("engine-writes-another-report", engine_writes_another_report),
        ("engine-writes-another-comment", engine_writes_another_comment),
        ("comment-names-another-artifact", comment_text_names_another_artifact),
        ("required-permission-dropped", drop_required_permission),
        ("required-permission-weakened", weaken_required_permission),
        ("manifest-widened", widen_manifest),
        ("github-token-sneaked-in", sneak_github_token),
        ("config-name-drifted", drift_config_name),
        ("engine-config-name-drifted", drift_engine_config_name),
        ("failure-line-unmarked", unmark_failure_line),
        ("failure-line-run-unnamed", unname_run_in_failure_line),
        ("missing-line-caller-unnamed", unname_caller_in_missing_line),
        ("fallback-line-artifact-unpointed", fallback_line_unpointed),
    ]


def test_each_contract_rule_fails_when_it_is_broken() -> None:
    """A rule that nothing can break is not a rule: every mutation must be reported.

    Args:
        name: The mutation id.
        broken_check: The checker run against a mutated input.
    """
    for name, broken_check in _mutations():
        assert broken_check() != [], name


def test_scaffold_paths_match_config_template() -> None:
    """The contract path constants equal the config template's repository-relative paths.

    The welcome PR writes five files; the last three land where the engine
    will look for them based on the values in design-compare.json.  If the
    contract constants ever drift from the template defaults the engine and
    the welcome PR will disagree on where the files are.
    """
    config = json.loads(_SKELETON.read_bytes())
    assert CONTRACT.MAP_PATH == config["map_path"]
    assert CONTRACT.ROUTES_PATH == config["route_manifest_path"]
    assert CONTRACT.PERSONAS_PATH == config["persona_list_path"]


def test_setup_workflow_path_constant() -> None:
    """SETUP_WORKFLOW_PATH names the correct location inside a target repo."""
    assert CONTRACT.SETUP_WORKFLOW_PATH == ".github/workflows/design-compare-setup.yml"


# -- The welcome pull request's files against the engine (DC-49) ---------------

INGEST = _load("engine_ingest_suite_target", _ROOT / "engine" / "ingest.py")
JUDGE = _load("engine_judge_receiver_suite_target", _ROOT / "engine" / "judge.py")
MAP_UPDATER = _load("map_updater_suite_target", _ROOT / "app" / "scripts" / "map_updater.py")
BUNDLES = _load("bundle_generator_receiver_suite", _ROOT / "tests" / "bundle_generator.py")

_TITLES = ["Sample Console \u00b7 Overview", "Sample Console \u00b7 Usage & quota"]


def _export(titles: list[str], states: str | None = None) -> str:
    """Build a bundled export whose gallery labels differ from its page titles.

    Args:
        titles: The page titles as a reader sees them.
        states: The text of a hand-added ``const STATES =`` block, if any.

    Returns:
        The export as HTML.
    """
    pages = [
        BUNDLES.PageSpec(title=html.escape(title, quote=False), label=f"Label {n}", screen="s")
        for n, title in enumerate(titles)
    ]
    bundle = BUNDLES.build_bundle(pages=pages)
    if states is not None:
        block = f'<script type="text/x-dc">const STATES = {states};</script>\n</body>'
        bundle = bundle.replace("</body>\n</html>", f"{block}\n</html>")
    return bundle


def _welcome_project(root: Path, titles: list[str], export: str) -> Path:
    """Lay out a repository as it is once the welcome pull request is completed.

    The welcome pull request's own files, plus what its owner adds before a
    first run: the export, the two config values, fonts and a login state.

    Args:
        root: The repository root.
        titles: The titles the receiver pre-fills.
        export: The canvas bundle.

    Returns:
        The map file.
    """
    config = json.loads(RENDERING.skeleton_bytes())
    config.update(app_start_command="npm start", app_origin="http://127.0.0.1:3000")
    files = {
        CONTRACT.CONFIG_FILENAME: json.dumps(config),
        CONTRACT.MAP_PATH: RENDERING.populated_map_bytes(titles).decode("utf-8"),
        CONTRACT.ROUTES_PATH: RENDERING.populated_routes_bytes([]).decode("utf-8"),
        CONTRACT.PERSONAS_PATH: RENDERING.populated_personas_bytes([]).decode("utf-8"),
        "design-export/App/App.dc.html": export,
        "login-states/active.json": "{}",
    }
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    (root / "fonts").mkdir()
    return root / CONTRACT.MAP_PATH


def test_the_welcome_files_load_and_the_map_has_no_title_problem(tmp_path: Path) -> None:
    """The engine loads the welcome files; only route and origin are left to fill in (R1, R6)."""
    export = _export(_TITLES)
    map_file = _welcome_project(tmp_path, MAP_UPDATER.extract_states_data(export)[0], export)

    config = ENGINE_CONFIG.load_config(tmp_path / CONTRACT.CONFIG_FILENAME)
    pages = INGEST.ingest(export).pages
    problems = JUDGE.check_map_contract(
        json.loads(config.map_file.read_text(encoding="utf-8")),
        frozenset(page.title for page in pages),
        {page.title: page.normalized_markup for page in pages},
        frozenset(json.loads(config.route_manifest_file.read_text(encoding="utf-8"))),
        frozenset(json.loads(config.persona_list_file.read_text(encoding="utf-8"))),
        config.map_file,
    )

    assert config.map_file.resolve() == map_file.resolve()
    assert problems == [
        f"screen {number} ({title}): {problem}"
        for number, title in enumerate(_TITLES, start=1)
        for problem in (
            "the route must be an app path: it starts with / and names no scheme or host",
            "origin must be public or seeded",
        )
    ]


# -- The shipped setup workflow (DC-49) ----------------------------------------


def _setup_scripts() -> tuple[str, str]:
    """Take the two Python programs out of the shipped setup workflow.

    Returns:
        The map update script, and the commit step's map path lookup.
    """
    workflow = yaml.safe_load(RENDERING.setup_workflow_bytes().decode("utf-8"))
    update, commit = [step["run"] for step in workflow["jobs"]["update-map"]["steps"] if "run" in step]
    script = update.split("<< 'PYEOF'\n", 1)[1].rsplit("PYEOF", 1)[0]
    lookup = re.search(r'MAP_PATH=\$\(python3 -c "(.+)"\)', commit)
    assert lookup is not None
    return script, lookup.group(1)


def _run_in(root: Path, program: str) -> subprocess.CompletedProcess:
    """Run a Python program in a repository, as the runner's shell would.

    Args:
        root: The repository root.
        program: The program text.

    Returns:
        The finished process with its captured text output.
    """
    return subprocess.run(
        [sys.executable, "-c", program],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONUTF8": "1"},
    )


def _map_titles(map_file: Path) -> list[str]:
    """Read the screen titles a map holds.

    Args:
        map_file: The map.

    Returns:
        The titles in map order.
    """
    return [screen["title"] for screen in json.loads(map_file.read_text(encoding="utf-8"))["screens"]]


def test_shipped_workflow_adds_exactly_the_titles_ingest_reads(tmp_path: Path) -> None:
    """The customer's map update names screens by page title and is idempotent (R7)."""
    export = _export(_TITLES, states='{"Other": {"s": {}}}')
    map_file = _welcome_project(tmp_path, [], export)
    script, _ = _setup_scripts()
    # Files beside and below the canvas folders are not part of the design.
    for stray in ("design-export/stray.dc.html", "design-export/App/old/deep.dc.html"):
        (tmp_path / stray).parent.mkdir(exist_ok=True)
        (tmp_path / stray).write_text(_export(["Stray"]), encoding="utf-8")

    first = _run_in(tmp_path, script)
    after_first = map_file.read_bytes()
    second = _run_in(tmp_path, script)

    assert first.returncode == 0, first.stderr
    assert _map_titles(map_file) == [page.title for page in INGEST.ingest(export).pages]
    assert second.returncode == 0 and "No new screens found." in second.stdout
    assert map_file.read_bytes() == after_first


@pytest.mark.parametrize(
    ("name", "readable", "named_in_message"),
    [
        pytest.param("design-export/B/B.dc.html", False, "B.dc.html", id="not-an-export"),
        # A valid second export: only the one-file-per-folder rule can refuse it.
        pytest.param("design-export/App/preview.html", True, "App: 2 .html files", id="two-html-files"),
    ],
)
def test_shipped_workflow_stops_on_an_export_it_cannot_read(
    tmp_path: Path, name: str, readable: bool, named_in_message: str
) -> None:
    """The job fails, names the file or folder and leaves the map as it was (R7)."""
    map_file = _welcome_project(tmp_path, [], _export(_TITLES))
    (tmp_path / name).parent.mkdir(exist_ok=True)
    (tmp_path / name).write_text(_export(["Other"]) if readable else "<html></html>", encoding="utf-8")
    before = map_file.read_bytes()

    result = _run_in(tmp_path, _setup_scripts()[0])

    assert result.returncode != 0
    assert named_in_message in result.stderr
    assert map_file.read_bytes() == before


def test_shipped_workflow_commits_the_map_it_updates(tmp_path: Path) -> None:
    """The commit step looks the map up at its repository-relative path (R7)."""
    _welcome_project(tmp_path, [], _export(_TITLES))

    result = _run_in(tmp_path, _setup_scripts()[1])

    assert result.stdout.strip() == CONTRACT.MAP_PATH, result.stderr


@settings(max_examples=25, deadline=None)
@given(
    titles=st.lists(
        st.text(
            alphabet=st.characters(exclude_categories=("C", "Zl", "Zp"), exclude_characters="<>{}"),
            min_size=1,
            max_size=40,
        ),
        min_size=1,
        max_size=3,
        unique=True,
    )
)
def test_shipped_workflow_reads_titles_as_ingest_does_for_any_title(titles: list[str]) -> None:
    """The copy of the reader in the workflow agrees with the engine (R1, R7)."""
    tree = ast.parse(_setup_scripts()[0])
    reader = [
        node
        for node in tree.body
        if isinstance(node, (ast.Import, ast.ImportFrom))
        or (isinstance(node, ast.FunctionDef) and node.name == "page_titles")
    ]
    namespace: dict[str, Any] = {}
    exec(compile(ast.Module(body=reader, type_ignores=[]), "setup.yml", "exec"), namespace)
    bundle = _export(titles)

    assert namespace["page_titles"](bundle) == [page.title for page in INGEST.ingest(bundle).pages] == titles

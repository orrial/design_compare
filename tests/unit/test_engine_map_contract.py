"""L1 unit suite: the whole screen-map contract the judge enforces on every real run (DC-30).

``judge.check_map_contract`` holds the rules (the contract test calls it, so they exist once) and
``judge.validate_project`` reads a project's own map, route manifest, persona list and design
bundles and raises one ``InputError`` naming the breakage. Requirement and acceptance traces live
in ``.requirements/20261206T145835Z_dc30_map_contract_at_run_time/REQUIREMENTS.md``. No browser
and no network is involved.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import shutil
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_ENGINE = _ROOT / "engine"
_SAMPLES = _ENGINE / "samples"


def _load(name: str, path: Path) -> ModuleType:
    """Load a repo module by file path.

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


JUDGE = _load("judge_for_map_contract_unit", _ENGINE / "judge.py")
CONFIG = _load("config_for_map_contract_unit", _ENGINE / "config.py")


def _sample() -> dict[str, Any]:
    """Read the committed sample map.

    Returns:
        A fresh copy of the map.
    """
    return json.loads((_SAMPLES / "map.json").read_text(encoding="utf-8"))


def _inputs(body: dict[str, Any]) -> tuple[frozenset[str], dict[str, str], frozenset[str], frozenset[str]]:
    """Build inputs that suit every title, route and persona of the sample map.

    Titles, markup, routes and personas are not what these tests are about, so they are taken from
    the sound sample map itself.

    Args:
        body: The sound sample map.

    Returns:
        The digest titles, the page markup by title, the routes and the personas.
    """
    titles = frozenset(screen["title"] for screen in body["screens"])
    markup = dict.fromkeys(titles, "Alpha")
    routes = frozenset(screen["route"].partition("?")[0] for screen in body["screens"] if "route" in screen)
    personas = frozenset(screen["persona"] for screen in body["screens"] if "persona" in screen)
    return titles, markup, routes, personas


def _problems(body: Any) -> list[str]:
    """Run the contract on a map with inputs taken from the sound sample.

    Args:
        body: The map to check; any JSON value.

    Returns:
        The contract's problem list.
    """
    titles, markup, routes, personas = _inputs(_sample())
    return JUDGE.check_map_contract(body, titles, markup, routes, personas)


class TestScreenHeading:
    """R10: a problem found on a screen says which screen it is."""

    def test_the_sample_map_is_sound(self) -> None:
        """The committed sample map has no problem."""
        assert _problems(_sample()) == []

    def test_a_problem_on_the_second_screen_starts_with_that_screen(self) -> None:
        """Screens are counted from 1 and named by title."""
        body = _sample()
        body["screens"][1]["origin"] = "staging"
        (problem,) = _problems(body)
        assert problem.startswith("screen 2 (Beta screen): origin must be public or seeded")

    def test_a_title_with_a_line_break_is_shown_on_one_line(self) -> None:
        """A title is text from the pull request; the heading never breaks the line."""
        body = _sample()
        body["screens"][0]["title"] = "Alpha\nscreen\x1b[31m"
        problems = _problems(body)
        assert problems
        assert all("\n" not in problem and "\x1b" not in problem for problem in problems)
        assert any(problem.startswith("screen 1 (Alpha screen [31m):") for problem in problems)

    def test_a_long_title_is_cut_in_the_heading(self) -> None:
        """A 200-character title heads a problem with its first 60 characters."""
        body = _sample()
        body["screens"][0]["title"] = "a" * 200
        assert any(problem.startswith(f"screen 1 ({'a' * 60}): ") for problem in _problems(body))

    def test_a_screen_without_a_title_is_headed_by_its_number(self) -> None:
        """No usable title, no parentheses."""
        body = _sample()
        del body["screens"][2]["title"]
        problems = [problem for problem in _problems(body) if problem.startswith("screen 3")]
        assert problems
        assert all(problem.startswith("screen 3: ") for problem in problems)

    def test_a_screen_that_is_not_an_object_is_headed_by_its_number(self) -> None:
        """The heading needs no dict."""
        body = _sample()
        body["screens"].append(7)
        assert "screen 4: a screen must be a JSON object" in _problems(body)

    def test_problems_outside_the_screens_carry_no_heading(self) -> None:
        """Document-level problems are not about one screen."""
        body = _sample()
        body["schema"] = 1
        assert _problems(body) == ["schema must be 2"]


# What a hand-edited file can put where a value belongs: every JSON type, empty and not.
_JUNK = [None, True, False, 0, -1, 1.5, "", "x", [], {}, [None], [1], {"a": 1}, [[]], {"": ""}]


def _paths(value: Any, prefix: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    """List the path of every value inside a JSON document, containers included.

    Args:
        value: The document.
        prefix: The path to ``value``.

    Returns:
        Every path below ``value``, each a tuple of keys and indexes.
    """
    found: list[tuple[Any, ...]] = []
    if isinstance(value, dict):
        for key, inner in value.items():
            found.append((*prefix, key))
            found += _paths(inner, (*prefix, key))
    elif isinstance(value, list):
        for index, inner in enumerate(value):
            found.append((*prefix, index))
            found += _paths(inner, (*prefix, index))
    return found


def _replaced(body: dict[str, Any], path: tuple[Any, ...], junk: Any) -> dict[str, Any]:
    """Copy a document with one value replaced.

    Args:
        body: The document.
        path: The value's path.
        junk: The replacement.

    Returns:
        The edited copy.
    """
    edited = copy.deepcopy(body)
    holder: Any = edited
    for key in path[:-1]:
        holder = holder[key]
    holder[path[-1]] = junk
    return edited


class TestNeverATraceback:
    """R3: whatever JSON the map holds, the contract answers with a list."""

    @pytest.mark.parametrize("junk", [None, True, 0, 1.5, "map", [], [{}], {}])
    def test_any_top_level_value_is_reported(self, junk: Any) -> None:
        """A map that is not an object is one problem; an empty one is several."""
        problems = _problems(junk)
        assert isinstance(problems, list)
        assert problems

    def test_a_state_nested_past_the_stack_limit_is_reported(self) -> None:
        """The address of a state is its JSON text; a runaway nesting must not raise out of the contract."""
        body = _sample()
        nested: Any = []
        for _ in range(5000):
            nested = [nested]
        body["screens"][2]["state"] = nested
        assert any("a step carries exactly one of click or select" in problem for problem in _problems(body))

    def test_every_value_of_the_sample_replaced_by_every_kind_of_junk_is_reported_or_sound(self) -> None:
        """The whole sample, value by value: no replacement raises."""
        body = _sample()
        count = 0
        for path in _paths(body):
            for junk in _JUNK:
                problems = _problems(_replaced(body, path, junk))
                assert isinstance(problems, list)
                assert all(isinstance(problem, str) for problem in problems)
                if problems:
                    message = JUDGE._contract_message(Path("map.json"), problems)
                    assert "\n" not in message
                count += 1
        assert count > 1000


def _project(tmp_path: Path) -> Path:
    """Copy the committed sample project, which the contract holds sound.

    Args:
        tmp_path: The test's folder.

    Returns:
        The project root.
    """
    root = tmp_path / "project"
    shutil.copytree(_SAMPLES, root)
    return root


def _edit_map(root: Path, change: Any) -> None:
    """Edit the project's map in place.

    Args:
        root: The project root.
        change: A callable that edits the parsed map.
    """
    path = root / "map.json"
    body = json.loads(path.read_text(encoding="utf-8"))
    change(body)
    path.write_text(json.dumps(body), encoding="utf-8")


def _validate(root: Path) -> None:
    """Load the project's config and validate the project.

    Args:
        root: The project root.

    Raises:
        InputError: When the project breaks the contract.
    """
    JUDGE.validate_project(CONFIG.load_config(root / "design-compare.json"))


def _refusal(root: Path) -> str:
    """Validate a project that must be refused and return the message.

    Args:
        root: The project root.

    Returns:
        The ``InputError`` message.
    """
    with pytest.raises(JUDGE.InputError) as caught:
        _validate(root)
    return str(caught.value)


class TestValidateProject:
    """R2: a real project's own files are held to the whole contract."""

    def test_the_sample_project_is_sound(self, tmp_path: Path) -> None:
        """The committed sample project passes with its real bundle."""
        _validate(_project(tmp_path))

    @pytest.mark.parametrize(
        ("label", "change", "expected"),
        [
            (
                "a route the manifest does not list",
                lambda b: b["screens"][0].update(route="/nope"),
                "/nope: not in the route",
            ),
            (
                "a persona the list does not name",
                lambda b: b["screens"][0].update(persona="nobody"),
                "'nobody': not in the persona",
            ),
            (
                "a title the design digest lacks",
                lambda b: b["screens"][1].update(title="Ghost screen"),
                "'Ghost screen': the title is not in the design digest",
            ),
            (
                "a state label that is not on the page",
                lambda b: b["screens"][2].update(state=[{"select": "Quota reached"}]),
                "step label 'Quota reached' does not occur",
            ),
            (
                "a switch-off with no reason",
                lambda b: b["screens"][0].pop("reasons"),
                "navigation is switched off without a reason",
            ),
            (
                "a screen both marked and without a counterpart",
                lambda b: b["screens"][2].update(marked=True),
                "a screen with no counterpart cannot be marked",
            ),
            (
                "a region switched off with no reason",
                lambda b: b["screens"][0]["regions"][2].pop("reasons"),
                "off marker 'colours' carries no reason",
            ),
        ],
    )
    def test_each_breakage_is_refused_naming_it(
        self, tmp_path: Path, label: str, change: Any, expected: str
    ) -> None:
        """A map the loader would accept but the contract refuses stops the run (R2 a-f)."""
        root = _project(tmp_path)
        _edit_map(root, change)
        message = _refusal(root)
        assert expected in message, f"{label}: {message}"
        assert str(root / "map.json") in message

    def test_one_message_names_every_problem(self, tmp_path: Path) -> None:
        """Three different problems come back together, with their count (R2 g)."""
        root = _project(tmp_path)

        def change(body: dict[str, Any]) -> None:
            """Break one screen three ways."""
            body["screens"][0]["route"] = "/nope"
            body["screens"][0]["persona"] = "nobody"
            body["screens"][0].pop("reasons")

        _edit_map(root, change)
        message = _refusal(root)
        assert "(3 problems)" in message
        for expected in ("/nope: not in the route manifest", "'nobody': not in the persona list", "without a reason"):
            assert expected in message

    def test_one_problem_is_counted_in_the_singular(self, tmp_path: Path) -> None:
        """The count reads as English."""
        root = _project(tmp_path)
        _edit_map(root, lambda b: b["screens"][0].update(route="/nope"))
        assert "(1 problem)" in _refusal(root)

    def test_a_long_list_is_cut_after_twenty_and_counted(self, tmp_path: Path) -> None:
        """25 problems: the count says 25, 20 are listed, the rest are counted (R2 g2)."""
        root = _project(tmp_path)

        def change(body: dict[str, Any]) -> None:
            """Add 25 screens that the digest does not know."""
            body["screens"] += [{"title": f"Ghost {n}", "marked": False, "no_counterpart": "x"} for n in range(25)]

        _edit_map(root, change)
        message = _refusal(root)
        assert "(25 problems)" in message
        assert message.count("the title is not in the design digest") == 20
        assert message.endswith("; and 5 more")

    def test_text_from_the_map_cannot_break_the_printed_line(self, tmp_path: Path) -> None:
        """A route with a line break and a very long route still make one short line (E-8)."""
        root = _project(tmp_path)
        _edit_map(root, lambda b: b["screens"][0].update(route="/x\n::error::pwned" + "y" * 1000))
        message = _refusal(root)
        assert "\n" not in message
        assert len(message) < 700
        assert "…" in message


class TestFileFaults:
    """R3: a file that cannot be used is named, never a traceback."""

    @pytest.mark.parametrize("name", ["routes.json", "personas.json"])
    @pytest.mark.parametrize("content", ["{}", "[1]", '"x"', "null"])
    def test_a_list_file_that_is_not_a_list_of_strings_is_named(
        self, tmp_path: Path, name: str, content: str
    ) -> None:
        """The route manifest and the persona list are lists of strings."""
        root = _project(tmp_path)
        (root / name).write_text(content, encoding="utf-8")
        message = _refusal(root)
        assert name in message
        assert "list of strings" in message

    @pytest.mark.parametrize("name", ["routes.json", "personas.json", "map.json"])
    def test_a_file_that_is_not_json_is_named(self, tmp_path: Path, name: str) -> None:
        """Invalid JSON in any of the three files names the file."""
        root = _project(tmp_path)
        (root / name).write_text("{not json", encoding="utf-8")
        assert name in _refusal(root)

    def test_a_map_that_cannot_be_read_is_named(self, tmp_path: Path) -> None:
        """A map that is not text is an unreadable map, named, and not a decoding error."""
        root = _project(tmp_path)
        (root / "map.json").write_bytes(b"\xff\xfe\x00")
        message = _refusal(root)
        assert "map.json" in message
        assert "unreadable screen map" in message

    def test_a_file_nested_past_the_parsers_limit_is_named(self, tmp_path: Path) -> None:
        """A deeply nested list raises RecursionError in the parser; it is refused, not raised."""
        root = _project(tmp_path)
        (root / "routes.json").write_text("[" * 200000, encoding="utf-8")
        assert "routes.json" in _refusal(root)

    def test_a_bundle_that_cannot_be_read_names_the_canvas(self, tmp_path: Path) -> None:
        """Bytes that are not text stop the run, naming the canvas."""
        root = _project(tmp_path)
        (root / "export" / "sample-canvas" / "sample.html").write_bytes(b"\xff\xfe\x00")
        assert "sample-canvas" in _refusal(root)

    def test_a_bundle_ingest_refuses_names_the_canvas(self, tmp_path: Path) -> None:
        """A page that is not a bundle stops the run, naming the canvas."""
        root = _project(tmp_path)
        (root / "export" / "sample-canvas" / "sample.html").write_text("<html></html>", encoding="utf-8")
        assert "sample-canvas" in _refusal(root)


def _fake_ingest(pages_by_canvas: dict[str, list[tuple[str, str]]]) -> SimpleNamespace:
    """Stand in for the ingest module, so canvases can differ without building bundles.

    Args:
        pages_by_canvas: ``(title, markup)`` pairs per canvas name.

    Returns:
        A namespace with the two names the contract reads: ``ingest`` and ``IngestError``.
    """

    class IngestError(Exception):
        """The fake's loud failure."""

    def ingest(text: str, source: str) -> SimpleNamespace:
        """Return the canvas's canned pages, whatever the bundle's text."""
        pages = [SimpleNamespace(title=title, normalized_markup=markup) for title, markup in pages_by_canvas[source]]
        return SimpleNamespace(pages=pages)

    return SimpleNamespace(IngestError=IngestError, ingest=ingest)


class TestSeveralCanvases:
    """E-5: the design digest is the union of the canvases."""

    def _two_canvases(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, first: list, second: list) -> Path:
        """Build a sample project with a second canvas and a stand-in ingest.

        Args:
            tmp_path: The test's folder.
            monkeypatch: The patching fixture.
            first: ``(title, markup)`` pairs of the first canvas, ``sample-canvas``.
            second: The same for the second canvas, ``second-canvas``.

        Returns:
            The project root.
        """
        root = _project(tmp_path)
        shutil.copytree(root / "export" / "sample-canvas", root / "export" / "second-canvas")
        fake = _fake_ingest({"sample-canvas": first, "second-canvas": second})
        monkeypatch.setattr(JUDGE, "_ingest_module", lambda: fake)
        return root

    def test_a_title_on_the_second_canvas_only_is_accepted(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Beta screen exists only on the second canvas, and that is enough (R2 i)."""
        root = self._two_canvases(tmp_path, monkeypatch, [("Alpha screen", "Alpha")], [("Beta screen", "Beta")])
        _validate(root)

    def test_a_state_label_on_the_second_canvas_page_is_accepted(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The same title on two canvases: the label may occur on either page."""
        root = self._two_canvases(
            tmp_path,
            monkeypatch,
            [("Alpha screen", "nothing here"), ("Beta screen", "b")],
            [("Alpha screen", "has Alpha in it")],
        )
        _validate(root)

    def test_a_label_in_neither_page_is_refused(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """The union is not a free pass."""
        root = self._two_canvases(
            tmp_path,
            monkeypatch,
            [("Alpha screen", "nothing"), ("Beta screen", "b")],
            [("Alpha screen", "still nothing")],
        )
        assert "step label 'Alpha' does not occur" in _refusal(root)

    def test_a_label_cannot_match_across_the_seam_between_two_pages(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Pages are joined with a newline, so the end of one and the start of the next never make a label."""
        root = self._two_canvases(
            tmp_path,
            monkeypatch,
            [("Alpha screen", "ends with Al"), ("Beta screen", "b")],
            [("Alpha screen", "pha starts")],
        )
        assert "step label 'Alpha' does not occur" in _refusal(root)


def _judge_main(root: Path, tmp_path: Path) -> int:
    """Run the judge's command line on a project with its usual folders.

    Args:
        root: The project root.
        tmp_path: The test's folder, for the measurement and output folders.

    Returns:
        The exit code.
    """
    return JUDGE.main(
        [
            "--config",
            str(root / "design-compare.json"),
            "--measure-dir",
            str(tmp_path / "measure"),
            "--out-dir",
            str(tmp_path / "out"),
        ]
    )


def _without_a_reason(body: dict[str, Any]) -> None:
    """Break a map the loader accepts and the contract refuses: a switch-off with no reason.

    Args:
        body: The parsed map, edited in place.
    """
    body["screens"][0].pop("reasons")


class TestJudgeCommandLine:
    """R4: the judge's own command line cannot judge a broken map."""

    def test_the_sample_project_is_judged_clean(self, tmp_path: Path) -> None:
        """A sound project still exits 0 and writes its report (R4 b)."""
        assert _judge_main(_project(tmp_path), tmp_path) == 0
        assert (tmp_path / "out" / "fidelity.json").is_file()

    def test_a_broken_map_exits_two_naming_the_problem(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Exit 2 and one message that names the breakage (R4 a)."""
        root = _project(tmp_path)
        _edit_map(root, _without_a_reason)
        assert _judge_main(root, tmp_path) == 2
        err = capsys.readouterr().err
        assert err.startswith("judge: screen map ")
        assert "navigation is switched off without a reason" in err

    def test_a_broken_map_leaves_no_earlier_report(self, tmp_path: Path) -> None:
        """A regression pin: the judge already cleared its folder first, and still does (R4 d)."""
        root = _project(tmp_path)
        assert _judge_main(root, tmp_path) == 0
        _edit_map(root, _without_a_reason)
        assert _judge_main(root, tmp_path) == 2
        assert not (tmp_path / "out" / "fidelity.json").exists()

    def test_the_map_is_reported_before_a_measurement_is_read(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A corrupt measurement file beside a broken map still reports the map (R4 c)."""
        root = _project(tmp_path)
        _edit_map(root, _without_a_reason)
        (tmp_path / "measure").mkdir()
        (tmp_path / "measure" / "chromium.measure.json").write_text("{not json", encoding="utf-8")
        assert _judge_main(root, tmp_path) == 2
        err = capsys.readouterr().err
        assert "breaks the contract" in err
        assert "measurement" not in err

    def test_a_config_that_will_not_load_still_exits_two(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The guard sits after the config, which keeps its own refusal."""
        root = _project(tmp_path)
        (root / "design-compare.json").write_text("{}", encoding="utf-8")
        assert _judge_main(root, tmp_path) == 2
        assert capsys.readouterr().err.startswith("judge: ")

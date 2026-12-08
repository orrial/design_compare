"""L1 suite: the script that compares the dry run's uploads with a plain run (DC-32).

CI uses ``scripts/compare_dry_run_outputs.py`` to prove R-G1: what the
reusable workflow uploaded is what the engine produces on its own. A
comparison that tolerates too much would make that proof empty, so every
difference it must report, and each one it must forgive, has its own
case. Traces to F5 and AC-4 in
``.requirements/20261203T145014Z_m6b_workflow_uploads/REQUIREMENTS.md``.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "compare_dry_run_outputs.py"


def _load() -> ModuleType:
    """Load the script by path, the way every suite in this repo does.

    Returns:
        The loaded module.
    """
    spec = importlib.util.spec_from_file_location("compare_dry_run_outputs_under_test", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


COMPARE = _load()

_COMMENT = "<!-- marker -->\n\n1 screen compared.\n"
_FIDELITY = {"schema_version": 3, "as_of": "2026-12-03", "compared": 1, "findings": 8, "screens": {}}


def _page(*payloads: str, words: str = "8 differences") -> str:
    """Write a small report page.

    Args:
        *payloads: The base64 text of each picture.
        words: The page's own text.

    Returns:
        The page.
    """
    pictures = "".join(f'<img src="data:image/png;base64,{payload}">' for payload in payloads)
    return f"<html><body><p>{words}</p>{pictures}</body></html>\n"


class Folders:
    """A plain run's out-dir beside the three downloaded artifacts, equal until changed."""

    def __init__(self, root: Path) -> None:
        """Write matching outputs on both sides.

        Args:
            root: A temporary folder.
        """
        self.local = root / "local"
        self.uploaded = root / "uploaded"
        self.local.mkdir()
        files = {
            "design-report.html": _page("AAAA", "BBBB"),
            "comment.md": _COMMENT,
            "fidelity.json": json.dumps(_FIDELITY, indent=2) + "\n",
        }
        for artifact, name in COMPARE.HAND_OVER.items():
            (self.uploaded / artifact).mkdir(parents=True)
            self.write_local(name, files[name])
            self.write_uploaded(name, files[name])

    def path(self, name: str) -> Path:
        """Locate a downloaded file.

        Args:
            name: The file's name.

        Returns:
            Its path inside its artifact's folder.
        """
        artifact = next(key for key, value in COMPARE.HAND_OVER.items() if value == name)
        return self.uploaded / artifact / name

    def write_local(self, name: str, text: str) -> None:
        """Replace a plain run's file.

        Args:
            name: The file's name.
            text: Its new content.
        """
        (self.local / name).write_bytes(text.encode("utf-8"))

    def write_uploaded(self, name: str, text: str) -> None:
        """Replace a downloaded file.

        Args:
            name: The file's name.
            text: Its new content.
        """
        self.path(name).write_bytes(text.encode("utf-8"))

    def write_uploaded_data(self, **changes: object) -> None:
        """Replace the downloaded data file with changed fields.

        Args:
            **changes: Fields to override.
        """
        self.write_uploaded("fidelity.json", json.dumps({**_FIDELITY, **changes}, indent=2) + "\n")

    def problems(self) -> list[str]:
        """Compare the two sides.

        Returns:
            The script's problems.
        """
        return COMPARE.compare(self.local, self.uploaded)


def test_the_hand_over_is_the_three_named_files() -> None:
    """The script looks for exactly the artifacts the design names."""
    assert COMPARE.HAND_OVER == {
        "design-compare-report": "design-report.html",
        "design-compare-comment": "comment.md",
        "design-compare-fidelity": "fidelity.json",
    }


def test_equal_outputs_have_no_problems(tmp_path: Path) -> None:
    """Identical files on both sides pass."""
    assert Folders(tmp_path).problems() == []


def test_the_run_date_and_picture_payloads_may_differ(tmp_path: Path) -> None:
    """Only ``as_of`` and the pictures' bytes are forgiven."""
    folders = Folders(tmp_path)
    folders.write_uploaded_data(as_of="2026-12-04")
    folders.write_uploaded("design-report.html", _page("CCCCCCCC", "DD=="))
    assert folders.problems() == []


def _reorder(folders: Folders) -> None:
    """Upload the same data with its keys in another order.

    Args:
        folders: The two sides.
    """
    shuffled = dict(reversed(list(_FIDELITY.items())))
    folders.write_uploaded("fidelity.json", json.dumps(shuffled, indent=2) + "\n")


def _nested_extra(folders: Folders) -> None:
    """Add a file in a subfolder of an artifact.

    Args:
        folders: The two sides.
    """
    extra = folders.uploaded / "design-compare-report" / "more"
    extra.mkdir()
    (extra / "x.txt").write_text("x", encoding="utf-8")


def _drop_the_date(folders: Folders) -> None:
    """Upload data that lost its date field.

    Args:
        folders: The two sides.
    """
    data = {key: value for key, value in _FIDELITY.items() if key != "as_of"}
    folders.write_uploaded("fidelity.json", json.dumps(data, indent=2) + "\n")


def _move_the_date(folders: Folders) -> None:
    """Upload data whose date field sits last.

    Args:
        folders: The two sides.
    """
    data = {key: value for key, value in _FIDELITY.items() if key != "as_of"}
    folders.write_uploaded("fidelity.json", json.dumps({**data, "as_of": "2026-12-03"}, indent=2) + "\n")


def _age_days_changed(folders: Folders) -> None:
    """Make the two sides differ only in a staleness record's ``age_days``.

    Args:
        folders: The two sides.
    """
    record = {"canvas": "c", "as_of": "2026-12-03", "age_days": 3}
    folders.write_local("fidelity.json", json.dumps({**_FIDELITY, "staleness": [record]}, indent=2) + "\n")
    changed = {**_FIDELITY, "staleness": [{**record, "age_days": 4}]}
    folders.write_uploaded("fidelity.json", json.dumps(changed, indent=2) + "\n")


#: A case's name, a fragment of the problem it must produce, and the one change.
_DIFFERENCES: list[tuple[str, str, Callable[[Folders], None]]] = [
    ("artifact-not-downloaded", "design-compare-comment must hold exactly", lambda f: f.path("comment.md").unlink()),
    (
        "extra-file",
        "design-compare-comment must hold exactly",
        lambda f: (f.uploaded / "design-compare-comment" / "other.md").write_text("x", encoding="utf-8"),
    ),
    ("nested-extra-file", "design-compare-report must hold exactly", _nested_extra),
    ("plain-run-lacks-a-file", "the plain run wrote no comment.md", lambda f: (f.local / "comment.md").unlink()),
    ("comment-changed", "comment.md differs", lambda f: f.write_uploaded("comment.md", _COMMENT.replace("1", "2"))),
    (
        "comment-line-endings",
        "comment.md differs",
        lambda f: f.write_uploaded("comment.md", _COMMENT.replace("\n", "\r\n")),
    ),
    ("finding-changed", "fidelity.json differs", lambda f: f.write_uploaded_data(findings=9)),
    ("field-added", "fidelity.json differs", lambda f: f.write_uploaded_data(extra="x")),
    ("key-order-changed", "fidelity.json differs", _reorder),
    ("number-became-a-float", "fidelity.json differs", lambda f: f.write_uploaded_data(findings=8.0)),
    ("date-missing", "fidelity.json differs", _drop_the_date),
    ("date-moved", "fidelity.json differs", _move_the_date),
    ("date-not-text", "fidelity.json differs", lambda f: f.write_uploaded_data(as_of=5)),
    # M6c (AC-P4): the run date is forgiven, but a staleness record's age (which the date drives) is not.
    ("age-days-changed", "fidelity.json differs", _age_days_changed),
    ("data-not-json", "fidelity.json is not readable", lambda f: f.write_uploaded("fidelity.json", "{")),
    ("data-not-an-object", "fidelity.json is not readable", lambda f: f.write_uploaded("fidelity.json", "[]")),
    (
        "page-words-changed",
        "design-report.html differs",
        lambda f: f.write_uploaded("design-report.html", _page("AAAA", "BBBB", words="no differences")),
    ),
    (
        "page-lost-a-picture",
        "design-report.html differs",
        lambda f: f.write_uploaded("design-report.html", _page("AAAA")),
    ),
]


@pytest.mark.parametrize(
    ("fragment", "change"),
    [pytest.param(fragment, change, id=name) for name, fragment, change in _DIFFERENCES],
)
def test_each_difference_is_reported(tmp_path: Path, fragment: str, change: Callable[[Folders], None]) -> None:
    """Every way the uploads can stray from the plain run is named."""
    folders = Folders(tmp_path)
    change(folders)
    problems = folders.problems()
    assert any(fragment in problem for problem in problems), problems


@pytest.mark.parametrize("compared", [0, True, None], ids=["none", "not-a-count", "missing"])
def test_a_run_that_compared_no_screen_is_reported_even_when_both_agree(tmp_path: Path, compared: object) -> None:
    """A green result must mean the design was checked."""
    folders = Folders(tmp_path)
    text = json.dumps({**_FIDELITY, "compared": compared}, indent=2) + "\n"
    folders.write_local("fidelity.json", text)
    folders.write_uploaded("fidelity.json", text)
    assert folders.problems() == [f"the uploaded fidelity.json shows no compared screen: compared = {compared!r}"]


@pytest.mark.parametrize(
    "payloads", [(), ("AAAA",), ("AAAA", "")], ids=["no-picture", "one-picture", "empty-picture"]
)
def test_a_report_without_both_pictures_is_reported_even_when_both_agree(
    tmp_path: Path, payloads: tuple[str, ...]
) -> None:
    """Two runs that both produced no pictures prove nothing about the report."""
    folders = Folders(tmp_path)
    page = _page(*payloads)
    folders.write_local("design-report.html", page)
    folders.write_uploaded("design-report.html", page)
    assert any("needs at least two pictures" in problem for problem in folders.problems())


def test_the_command_succeeds_and_says_what_it_proved(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A match exits 0 with one line."""
    folders = Folders(tmp_path)
    assert COMPARE.main([str(folders.local), str(folders.uploaded)]) == 0
    assert capsys.readouterr().out == "the uploads match a plain run: 3 files, 1 screen(s) compared\n"


def test_the_command_fails_naming_the_difference_and_the_runner_image(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A red check says what differs, line by line, and which runner image it ran on."""
    monkeypatch.setenv("ImageVersion", "20261130.1")
    folders = Folders(tmp_path)
    folders.write_uploaded("comment.md", _COMMENT.replace("1 screen", "7 screen"))
    assert COMPARE.main([str(folders.local), str(folders.uploaded)]) == 1
    printed = capsys.readouterr().err
    assert "comment.md differs" in printed
    assert "-1 screen compared." in printed and "+7 screen compared." in printed
    assert "runner image: 20261130.1" in printed
    assert "Set up job" in printed


def test_a_difference_far_along_one_line_is_shown(tmp_path: Path) -> None:
    """The report is one very long line: the log must show the place that differs, not the line's start."""
    folders = Folders(tmp_path)
    lead = "x" * 5000
    folders.write_local("design-report.html", _page("AAAA", "BBBB", words=f"{lead} outlines"))
    folders.write_uploaded("design-report.html", _page("AAAA", "BBBB", words=f"{lead} borders!"))
    (problem,) = folders.problems()
    assert "outlines" in problem and "borders!" in problem
    assert "first difference at character 5" in problem


def test_a_difference_in_the_last_newline_is_shown(tmp_path: Path) -> None:
    """Two texts that look alike line by line still show what differs."""
    folders = Folders(tmp_path)
    folders.write_uploaded("comment.md", _COMMENT.rstrip("\n"))
    (problem,) = folders.problems()
    assert r"compared.\n'" in problem and r"compared.'" in problem


def test_a_long_difference_is_cut(tmp_path: Path) -> None:
    """A page that changed everywhere does not flood the log."""
    folders = Folders(tmp_path)
    folders.write_uploaded("comment.md", "".join(f"{n} {'x' * 500}\n" for n in range(500)))
    (problem,) = folders.problems()
    assert len(problem.splitlines()) <= 34
    assert max(len(line) for line in problem.splitlines()) <= 200

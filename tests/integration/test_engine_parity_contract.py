"""L2 contract suite: one verdict file on every machine (DC-22, M6c; R-G3).

R-G3 says a developer's run and CI's run of the same project write the same
``fidelity.json``, byte for byte. The judge's output is a function of the
project's files, the browser's measurements and one date, so this suite
proves, without a browser, everything the engine controls: the file's line
endings do not depend on the operating system, and its bytes do not depend
on where the project sits, where the run starts or how git checked the
inputs out. The measured numbers themselves are proven against a pinned
file by the toolchain-gated test in ``test_design_compare_workflow_contract.py``.

The measurements used here were recorded from a real run of the sample
project (``tests/fixtures/sample-run/``), so the judge sees a realistic
input. Requirement and acceptance traces:
``.requirements/20261206T063224Z_m6c_engine_ci_parity/REQUIREMENTS.md``.
"""

from __future__ import annotations

import builtins
import importlib.util
import io
import shutil
import sys
from datetime import date
from pathlib import Path
from types import ModuleType

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_ENGINE = _ROOT / "engine"
_SAMPLES = _ENGINE / "samples"
_RECORDED = _ROOT / "tests" / "fixtures" / "sample-run"
#: The run date every test in this suite injects: the one the pinned file was recorded with.
_DAY = date(2026, 12, 1)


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
        return _load("run_for_parity_contract", _ENGINE / "run.py")
    finally:
        sys.path.pop(0)


RUN = _load_run()


def _project(where: Path) -> Path:
    """Copy the sample project to a folder.

    Args:
        where: The folder to create; its parents are created too.

    Returns:
        The copy's root.
    """
    shutil.copytree(_SAMPLES, where, ignore=shutil.ignore_patterns("__pycache__"))
    return where


def _measurements(where: Path) -> Path:
    """Copy the recorded measurement files to a folder.

    Args:
        where: The folder to create.

    Returns:
        The copy's path.
    """
    shutil.copytree(_RECORDED / "measure", where)
    return where


def _judge(project: Path, measure_dir: Path, out_dir: Path) -> None:
    """Run the engine's judge stage on recorded measurements, as ``run.py`` does.

    Args:
        project: The project root, holding ``design-compare.json``.
        measure_dir: The folder of measurement files.
        out_dir: Where the judge writes ``fidelity.json``.
    """
    RUN.run_judge(project / "design-compare.json", measure_dir, out_dir, today=_DAY)


def _windows_text_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every text-mode write behave as it does on Windows when no newline is given.

    Python's text mode translates ``\\n`` to the platform's line ending
    unless the caller says which one it wants. On Windows that is CRLF.
    Opening a file in text-write mode with no ``newline`` argument is
    patched to ask for CRLF, which is that translation, so any writer that
    forgets to say (``Path.write_text``, ``open``, ``json.dump`` to a handle)
    fails here on Linux too.

    Args:
        monkeypatch: The test's patcher.
    """
    real = io.open

    def windows_open(file, mode="r", buffering=-1, encoding=None, errors=None, newline=None, *rest, **named):
        """Open a file, asking for CRLF when a text write left the choice to the platform."""
        if newline is None and "b" not in mode and any(flag in mode for flag in "wax+"):
            newline = "\r\n"
        return real(file, mode, buffering, encoding, errors, newline, *rest, **named)

    monkeypatch.setattr(io, "open", windows_open)
    monkeypatch.setattr(builtins, "open", windows_open)


def test_the_simulated_windows_text_mode_really_writes_carriage_returns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The simulation must be able to fail the tests below: plain writes gain ``\\r``, explicit ones do not."""
    _windows_text_mode(monkeypatch)
    (tmp_path / "plain.txt").write_text("a\n", encoding="utf-8")
    (tmp_path / "explicit.txt").write_text("a\n", encoding="utf-8", newline="\n")
    with open(tmp_path / "handle.txt", "w", encoding="utf-8") as handle:
        handle.write("a\n")
    assert (tmp_path / "plain.txt").read_bytes() == b"a\r\n"
    assert (tmp_path / "handle.txt").read_bytes() == b"a\r\n"
    assert (tmp_path / "explicit.txt").read_bytes() == b"a\n"


def test_fidelity_json_has_no_carriage_return_when_the_platform_translates_newlines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC-P1: the verdict file is LF on every operating system, so Windows and Linux write the same bytes."""
    _windows_text_mode(monkeypatch)
    out = tmp_path / "out"
    _judge(_project(tmp_path / "project"), _measurements(tmp_path / "measure"), out)
    written = (out / "fidelity.json").read_bytes()
    assert written.startswith(b"{\n")
    assert b"\r" not in written


def test_the_report_and_the_comment_have_no_carriage_return_when_the_platform_translates_newlines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC-P1: the page's script hash and the comment's bytes do not depend on the platform's newline."""
    _windows_text_mode(monkeypatch)
    out, measure = tmp_path / "out", _measurements(tmp_path / "measure")
    _judge(_project(tmp_path / "project"), measure, out)
    RUN.build_reports(out, measure)
    for name in ("design-report.html", "comment.md"):
        assert b"\r" not in (out / name).read_bytes(), name


def _rewrite_with_crlf(folder: Path) -> None:
    """Rewrite every text file under a folder with CRLF line endings, as a Windows checkout does.

    Args:
        folder: The folder whose text files are rewritten in place; binary files are left alone.
    """
    for path in folder.rglob("*"):
        if path.is_file() and path.suffix in {".json", ".html", ".css", ".md", ".txt"}:
            path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))


def _verdict_bytes(tmp_path: Path, name: str, *, where: str = "", crlf: bool = False) -> bytes:
    """Run the judge on the sample from one place and return the verdict file's bytes.

    Args:
        tmp_path: The test's temporary folder.
        name: A name for this variant's folder.
        where: Folders to nest the project under, so its absolute path differs.
        crlf: Whether the inputs are rewritten with CRLF first.

    Returns:
        The bytes of the written ``fidelity.json``.
    """
    root = tmp_path / name / where
    project, measure, out = _project(root / "project"), _measurements(root / "measure"), root / "out"
    if crlf:
        _rewrite_with_crlf(project)
        _rewrite_with_crlf(measure)
    _judge(project, measure, out)
    return (out / "fidelity.json").read_bytes()


def test_the_verdict_file_is_the_same_bytes_wherever_the_project_sits_and_the_run_starts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC-P2: one project, one date, one set of measurements give one file, from any folder."""
    monkeypatch.chdir(tmp_path)
    plain = _verdict_bytes(tmp_path, "plain")
    # A deeper folder with a space and non-ASCII names, the run started from yet another folder.
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    deep = _verdict_bytes(tmp_path, "deep", where="a folder with spaces/Ünïcode/测试")
    assert deep == plain


def test_the_verdict_file_is_the_same_bytes_whether_the_inputs_were_checked_out_with_crlf_or_lf(
    tmp_path: Path,
) -> None:
    """AC-P2: git's line-ending conversion on a Windows laptop must not reach the verdict.

    A structural guard, not a proof: the sample's judged inputs are all JSON, so a CRLF
    copy parses to the same data and today nothing in the sample can make this fail. It
    starts to bite the day the sample gains a text input the judge reads line by line
    (for example a refresh manifest); the pinned-file tests are the proof meanwhile.
    """
    assert _verdict_bytes(tmp_path, "crlf", crlf=True) == _verdict_bytes(tmp_path, "lf")


def _leaks(text: str, folders: list[Path]) -> list[str]:
    """Find what in a text points at a folder of this machine.

    Args:
        text: The file's text.
        folders: The folders this run used.

    Returns:
        One message per leak: a folder's name, or a Windows path separator.
    """
    found = [f"names {folder}" for folder in folders if str(folder) in text or folder.as_posix() in text]
    # A JSON backslash is written doubled; the sample's texts hold none, so any is a path.
    return found + (["holds a backslash"] if "\\\\" in text else [])


def test_the_verdict_file_names_no_folder_of_the_machine(tmp_path: Path) -> None:
    """AC-P2, R-G3: paths are recorded repo-relative only; an absolute path would leak a username (R-I1).

    A structural guard: the sample's verdict file carries no path field today, so this
    holds trivially now and fails the day one is added with an absolute path. The leak
    finder itself is proven by its own test below.
    """
    written = _verdict_bytes(tmp_path, "plain").decode("utf-8")
    assert _leaks(written, [tmp_path, _ROOT, Path.home()]) == []


def test_the_recorder_and_this_suite_use_the_same_date() -> None:
    """The pinned file is made with one date and checked with the same one, or every byte test is noise."""
    recorder = _load("record_sample_run_for_parity_contract", _ROOT / "scripts" / "record_sample_run.py")
    assert recorder.SAMPLE_RUN_DATE == _DAY


def test_the_recorded_measurements_judge_to_the_pinned_file(tmp_path: Path) -> None:
    """AC-P3 without a browser: the pinned file is what the judge writes from the measurements beside it.

    The pinned file and its inputs cannot drift apart unseen, and the judge's own part of the
    promise (same input, same bytes) is proven on every machine and in every CI job.
    """
    assert _verdict_bytes(tmp_path, "pinned") == (_RECORDED / "fidelity.json").read_bytes()


def test_the_leak_finder_finds_a_folder_and_a_windows_path(tmp_path: Path) -> None:
    """A check that cannot fail proves nothing: the finder reports both forms it exists for."""
    doctored = f'{{"path": "{tmp_path.as_posix()}/x", "other": "refresh\\\\manifests"}}'
    assert _leaks(doctored, [tmp_path]) == [f"names {tmp_path}", "holds a backslash"]

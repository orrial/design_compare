"""Compare what the CI dry run uploaded with a plain run of the engine (DC-32, R-G1).

The reusable workflow hands a run's results to GitHub as three artifacts.
R-G1 asks that they equal what the engine produces on its own, so the
``design-compare-dry-run-check`` job runs the engine plainly and calls::

    python scripts/compare_dry_run_outputs.py LOCAL_OUT_DIR UPLOADED_DIR

where ``UPLOADED_DIR`` holds one folder per downloaded artifact. "Equal"
means the same files and findings: the comment byte for byte; the data
file with its key order and types, apart from the run's date; the report
apart from the bytes of its pictures. See
``docs/SYSTEM_DESIGN-design-compare.md``, section "M6b", "The hand-over".
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import sys
from pathlib import Path

#: Each artifact the workflow uploads and the one file in it; a contract test
#: keeps this equal to the workflow.
HAND_OVER = {
    "design-compare-report": "design-report.html",
    "design-compare-comment": "comment.md",
    "design-compare-fidelity": "fidelity.json",
}
_PICTURE = re.compile(r"(data:image/png;base64,)([A-Za-z0-9+/=]*)")
#: How much of a difference reaches the log; the report's lines can be huge.
_DIFF_LINES = 30
_DIFF_LINE_CHARS = 200
#: How much text is shown before and after the first differing character.
_BEFORE, _AFTER = 40, 80


def _difference(name: str, local: str, uploaded: str) -> str:
    """Describe how two texts differ, briefly enough for a log.

    Args:
        name: The file's name.
        local: The plain run's text.
        uploaded: The downloaded text.

    Returns:
        A headline, the text around the first differing character, then the
        first lines of a unified diff.
    """
    # The report's lines are huge, so a cut diff line alone can look the same on both sides.
    at = next((i for i, (a, b) in enumerate(zip(local, uploaded)) if a != b), min(len(local), len(uploaded)))
    window = slice(max(0, at - _BEFORE), at + _AFTER)
    excerpt = [
        f"first difference at character {at}",
        f"plain run: {local[window]!r}",
        f"uploaded:  {uploaded[window]!r}",
    ]
    diff = difflib.unified_diff(
        local.splitlines(keepends=True), uploaded.splitlines(keepends=True), "plain run", "uploaded", n=1
    )
    # repr-free but line-ending aware: a carriage return would otherwise hide the difference.
    lines = [line.rstrip("\n").replace("\r", "\\r")[:_DIFF_LINE_CHARS] for line in diff]
    return "\n".join([f"{name} differs", *excerpt, *lines[:_DIFF_LINES]])


def _data(text: str) -> dict:
    """Parse a data file.

    Args:
        text: The file's text.

    Returns:
        The parsed object.

    Raises:
        ValueError: When the text is not a JSON object.
    """
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("not a JSON object")
    return parsed


def _compare_data(local: str, uploaded: str) -> list[str]:
    """Compare two data files and require that the uploaded one checked a screen.

    Args:
        local: The plain run's text.
        uploaded: The downloaded text.

    Returns:
        The problems found.
    """
    try:
        sides = [_data(local), _data(uploaded)]
    except ValueError as exc:
        return [f"fidelity.json is not readable: {exc}"]
    compared = sides[1].get("compared")
    # Re-serialised, not compared as mappings: key order is part of the contract, and 8 must not equal 8.0.
    # Only the date's text is forgiven: the field must still be there, in place, and be text.
    texts = [
        json.dumps({k: "<date>" if k == "as_of" and isinstance(v, str) else v for k, v in side.items()}, indent=1)
        for side in sides
    ]
    problems = [] if texts[0] == texts[1] else [_difference("fidelity.json", *texts)]
    # A green result must mean the design was checked.
    if type(compared) is not int or compared < 1:
        problems.append(f"the uploaded fidelity.json shows no compared screen: compared = {compared!r}")
    return problems


def _compare_report(local: str, uploaded: str) -> list[str]:
    """Compare two report pages apart from their pictures' bytes.

    Args:
        local: The plain run's page.
        uploaded: The downloaded page.

    Returns:
        The problems found.
    """
    masked = [_PICTURE.sub(r"\1…", page) for page in (local, uploaded)]
    problems = [] if masked[0] == masked[1] else [_difference("design-report.html", *masked)]
    payloads = [match.group(2) for match in _PICTURE.finditer(uploaded)]
    # Two runs that both lost their pictures would agree and prove nothing.
    if len(payloads) < 2 or not all(payloads):
        problems.append(f"design-report.html needs at least two pictures, none empty; found {len(payloads)}")
    return problems


def compare(local_dir: Path, uploaded_dir: Path) -> list[str]:
    """Compare a plain run's out-dir with the downloaded artifacts.

    Args:
        local_dir: The plain run's out-dir.
        uploaded_dir: The folder holding one folder per downloaded artifact.

    Returns:
        One message per problem; empty when the uploads match.
    """
    problems: list[str] = []
    for artifact, name in HAND_OVER.items():
        folder = uploaded_dir / artifact
        held = sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file())
        if held != [name]:
            problems.append(f"{artifact} must hold exactly {name}, found {held}")
            continue
        if not (local_dir / name).is_file():
            problems.append(f"the plain run wrote no {name}")
            continue
        # Decoded from bytes, so line endings are compared as they are.
        local = (local_dir / name).read_bytes().decode("utf-8", errors="surrogateescape")
        uploaded = (folder / name).read_bytes().decode("utf-8", errors="surrogateescape")
        if name == "fidelity.json":
            problems += _compare_data(local, uploaded)
        elif name == "design-report.html":
            problems += _compare_report(local, uploaded)
        elif local != uploaded:
            problems.append(_difference(name, local, uploaded))
    return problems


def main(argv: list[str] | None = None) -> int:
    """Run the comparison from the command line.

    Args:
        argv: Command-line arguments (defaults to ``sys.argv[1:]``).

    Returns:
        0 when the uploads match a plain run, 1 otherwise.
    """
    parser = argparse.ArgumentParser(description="Compare the dry run's uploads with a plain run of the engine.")
    parser.add_argument("local_dir", type=Path, help="the plain run's out-dir")
    parser.add_argument("uploaded_dir", type=Path, help="the folder holding one folder per downloaded artifact")
    args = parser.parse_args(argv)
    problems = compare(args.local_dir, args.uploaded_dir)
    if problems:
        print("\n".join(problems), file=sys.stderr)
        # Two jobs can land on different runner images; that is the first thing to rule out.
        image = os.environ.get("ImageVersion", "unknown")
        print(f"runner image: {image} (the dry run's is under 'Set up job' in its log)", file=sys.stderr)
        return 1
    data = _data((args.uploaded_dir / "design-compare-fidelity" / "fidelity.json").read_text(encoding="utf-8"))
    print(f"the uploads match a plain run: {len(HAND_OVER)} files, {data['compared']} screen(s) compared")
    return 0


if __name__ == "__main__":
    sys.exit(main())

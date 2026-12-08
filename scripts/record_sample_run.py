"""Record a real run of the sample project as the pinned files (DC-22, M6c; R-G3).

R-G3 says a laptop and CI write the same ``fidelity.json`` for the same
inputs. The proof is a committed copy that every machine must reproduce:
``tests/fixtures/sample-run/fidelity.json``, judged from the measurements
recorded beside it. When the sample, the judge or a browser build changes a
number on purpose, record again and review the diff::

    python scripts/record_sample_run.py

The run needs what a real run needs (Node, ``npm ci`` and
``npx playwright install chromium`` in ``engine/``, and ``python`` on the
PATH for the sample app). The run date is fixed so the file does not change
from day to day. If CI disagrees with what a laptop recorded, CI's Linux
output is the authority: the failing job uploads its actual file. See
``docs/local-development.md`` and ``docs/SYSTEM_DESIGN-design-compare.md``,
section "M6c".
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENGINE = ROOT / "engine"
SAMPLES = ENGINE / "samples"
FIXTURES = ROOT / "tests" / "fixtures" / "sample-run"
#: The run date every pinned file is made with; tests inject the same one.
SAMPLE_RUN_DATE = date(2026, 12, 1)


def record(destination: Path = FIXTURES) -> int:
    """Run the sample for real and replace the pinned files with what it wrote.

    Args:
        destination: The folder that holds ``fidelity.json`` and ``measure/``.

    Returns:
        0 when recorded, otherwise the run's exit code (nothing is replaced).
    """
    # The engine's modules import each other by bare name, so its folder goes on the path.
    sys.path.insert(0, str(ENGINE))
    try:
        import run
    finally:
        sys.path.pop(0)
    with tempfile.TemporaryDirectory() as work:
        measure, report = Path(work) / "measure", Path(work) / "report"
        code = run.main([str(SAMPLES), "--measure-dir", str(measure), "--out-dir", str(report)], today=SAMPLE_RUN_DATE)
        if code != 0:
            return code
        # Only now replace the old files: a failed run must not leave half a recording.
        shutil.rmtree(destination / "measure", ignore_errors=True)
        shutil.copytree(measure, destination / "measure")
        shutil.copyfile(report / "fidelity.json", destination / "fidelity.json")
    return 0


if __name__ == "__main__":
    sys.exit(record())

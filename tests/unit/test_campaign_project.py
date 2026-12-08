"""L1/L2 suite: the campaign's project builder (DC-33, stage 1; R-1).

The campaign drives the real engine against synthetic projects that one
builder writes (``tests/campaign/project_builder.py``). This suite proves,
without a browser, that what the builder writes is something the engine
accepts: the config loads, the export ingests with one page per screen, the
map lists every screen once, and two builds of the same screens carry the same
design digest. Requirement and acceptance traces:
``.requirements/20261206T151156Z_dc33_dev_test_campaign_stage1/REQUIREMENTS.md``.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_ENGINE = _ROOT / "engine"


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


# The engine's modules import each other by bare name, so its folder is on the path while they load.
sys.path.insert(0, str(_ENGINE))
try:
    CONFIG = _load("config_for_campaign_project_tests", _ENGINE / "config.py")
    INGEST = _load("ingest_for_campaign_project_tests", _ENGINE / "ingest.py")
finally:
    sys.path.pop(0)
BUILDER = _load("project_builder_under_test", _ROOT / "tests" / "campaign" / "project_builder.py")

PORT = 8791


def _titles(project: Path) -> list[str]:
    """Read the screen titles a built project's map lists.

    Args:
        project: The built project's root.

    Returns:
        The titles, in map order.
    """
    return [screen["title"] for screen in json.loads((project / "map.json").read_text(encoding="utf-8"))["screens"]]


def _ingested(project: Path) -> object:
    """Ingest the one canvas a built project carries.

    Args:
        project: The built project's root.

    Returns:
        The engine's unpacked bundle.
    """
    (canvas,) = (project / "export").iterdir()
    (bundle,) = canvas.glob("*.html")
    return INGEST.ingest(bundle.read_text(encoding="utf-8"), source=str(bundle))


def test_build_project_writes_a_project_the_engine_config_loads(tmp_path: Path) -> None:
    """R-1: the engine's own config loader accepts a built project, with the given port as its origin."""
    project = BUILDER.build_project(tmp_path / "p", BUILDER.matched_screens(3), port=PORT)
    config = CONFIG.load_config(project / "design-compare.json")
    assert config.app_origin.endswith(f":{PORT}")
    assert "--bind 127.0.0.1" in config.app_start_command
    assert str(PORT) in config.app_start_command


def test_build_project_lists_each_screen_once_in_the_map_in_order(tmp_path: Path) -> None:
    """R-1: the map carries every screen once, marked, in the order given."""
    screens = BUILDER.matched_screens(5)
    project = BUILDER.build_project(tmp_path / "p", screens, port=PORT)
    assert _titles(project) == [screen.title for screen in screens]
    marked = [s["marked"] for s in json.loads((project / "map.json").read_text(encoding="utf-8"))["screens"]]
    assert marked == [True] * 5


def test_build_project_gives_each_screen_a_page_in_the_export_and_a_page_in_the_app(tmp_path: Path) -> None:
    """R-1: one design page and one app page per screen; the app page sits at the screen's route."""
    screens = BUILDER.matched_screens(4)
    project = BUILDER.build_project(tmp_path / "p", screens, port=PORT)
    assert [page.title for page in _ingested(project).pages] == [screen.title for screen in screens]
    for entry in json.loads((project / "map.json").read_text(encoding="utf-8"))["screens"]:
        assert (project / "app" / entry["route"].strip("/") / "index.html").is_file()


def test_build_project_two_builds_have_the_same_design_digest(tmp_path: Path) -> None:
    """R-1: ids are random per build, but the design digest (ids masked) is the same."""
    screens = BUILDER.matched_screens(3)
    first = _ingested(BUILDER.build_project(tmp_path / "a", screens, port=PORT))
    second = _ingested(BUILDER.build_project(tmp_path / "b", screens, port=PORT))
    assert INGEST.overall_sha256(INGEST.digest_of(first)) == INGEST.overall_sha256(INGEST.digest_of(second))


def test_build_project_thirty_one_screens_load_and_ingest(tmp_path: Path) -> None:
    """R-14: the 31-screen project of case 2.8 builds, loads in the config and ingests, titles unique."""
    project = BUILDER.build_project(tmp_path / "p", BUILDER.matched_screens(31), port=PORT)
    CONFIG.load_config(project / "design-compare.json")
    titles = [page.title for page in _ingested(project).pages]
    assert len(titles) == 31 and len(set(titles)) == 31


def test_build_project_rejects_a_repeated_title(tmp_path: Path) -> None:
    """R-1: two screens with one title would make the map ambiguous, so the builder refuses."""
    screens = [BUILDER.Screen(title="Same"), BUILDER.Screen(title="Same")]
    with pytest.raises(ValueError, match="Same"):
        BUILDER.build_project(tmp_path / "p", screens, port=PORT)


def test_a_matched_screen_has_the_same_content_on_both_sides(tmp_path: Path) -> None:
    """R-2: the design and the page of a matched screen are made from one markup, so only a seed can differ."""
    (screen,) = BUILDER.matched_screens(1)
    assert BUILDER.usage_main(screen.design) == BUILDER.usage_main(screen.app)


def test_a_seed_changes_the_page_and_leaves_the_design(tmp_path: Path) -> None:
    """R-3: a seeded screen's design is the control's design; only its page differs."""
    control = BUILDER.Screen(title="Control")
    seeded = BUILDER.Screen(title="Moved", app=BUILDER.Look(card_left=24))
    assert BUILDER.usage_main(seeded.design) == BUILDER.usage_main(control.design)
    assert BUILDER.usage_main(seeded.app) != BUILDER.usage_main(control.app)


def test_every_text_a_screen_draws_is_one_the_judge_would_show(tmp_path: Path) -> None:
    """R-3: texts are lowercase words, the only kind the judge lists, so a one-sided text can be seen."""
    import re

    look = BUILDER.Look(extra_text="extra note")
    texts = [text.strip() for text in re.sub(r"<[^>]+>", "\n", BUILDER.usage_main(look)).splitlines() if text.strip()]
    assert texts
    assert all(re.fullmatch(r"[a-z]+( [a-z]+)*", text) for text in texts), texts


def test_build_project_uses_a_ready_made_export_when_given_one(tmp_path: Path) -> None:
    """R-1: the corruption cases put a generator bundle into a project; the builder writes it as it is."""
    bundle = BUILDER._BG.build_bundle(render_probe=True)
    project = BUILDER.build_project(tmp_path / "p", BUILDER.matched_screens(2), port=PORT, export_html=bundle)
    (canvas,) = (project / "export").iterdir()
    assert (canvas / "campaign.html").read_text(encoding="utf-8") == bundle


def _files(project: Path) -> dict[str, bytes]:
    """Read every file of a built project, except the export, whose ids differ on each build.

    Args:
        project: The built project's root.

    Returns:
        The bytes of each file, by path relative to the project.
    """
    return {
        path.relative_to(project).as_posix(): path.read_bytes()
        for path in sorted(project.rglob("*"))
        if path.is_file() and "export" not in path.relative_to(project).parts
    }


def test_the_command_line_writes_a_project_of_the_asked_size(tmp_path: Path) -> None:
    """R-1, R-14: ``--screens N --out DIR`` writes the project case 2.8 needs, and says where."""
    code = BUILDER.main(["--screens", "31", "--out", str(tmp_path / "big"), "--port", str(PORT)])
    assert code == 0
    assert len(_titles(tmp_path / "big")) == 31
    CONFIG.load_config(tmp_path / "big" / "design-compare.json")


def test_the_command_line_writes_the_same_project_as_the_function(tmp_path: Path) -> None:
    """R-1: the documented way to make a project is the same project ``build_project`` makes, file for file."""
    BUILDER.main(["--screens", "4", "--out", str(tmp_path / "cli"), "--port", str(PORT)])
    BUILDER.build_project(tmp_path / "api", BUILDER.matched_screens(4), port=PORT)
    assert _files(tmp_path / "cli") == _files(tmp_path / "api")


def test_the_builder_runs_as_a_script_the_way_the_run_sheets_say(tmp_path: Path) -> None:
    """R-1: ``python tests/campaign/project_builder.py --screens N --out DIR`` writes a project the engine loads."""
    script = _ROOT / "tests" / "campaign" / "project_builder.py"
    done = subprocess.run(
        [sys.executable, "-I", str(script), "--screens", "3", "--out", str(tmp_path / "scripted"), "--port", str(PORT)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert len(_titles(tmp_path / "scripted")) == 3
    CONFIG.load_config(tmp_path / "scripted" / "design-compare.json")


def test_the_command_line_refuses_a_folder_that_exists(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """R-1: nothing is overwritten; the refusal is one line naming the folder."""
    (tmp_path / "taken").mkdir()
    code = BUILDER.main(["--screens", "2", "--out", str(tmp_path / "taken"), "--port", str(PORT)])
    assert code == 1
    assert "taken" in capsys.readouterr().err


def test_the_map_marks_the_four_regions_every_screen_is_judged_on(tmp_path: Path) -> None:
    """R-2: each screen carries the header, card, list and footer regions with a design and a page selector."""
    project = BUILDER.build_project(tmp_path / "p", BUILDER.matched_screens(1), port=PORT)
    (screen,) = json.loads((project / "map.json").read_text(encoding="utf-8"))["screens"]
    assert [region["name"] for region in screen["regions"]] == ["header", "card", "list", "footer"]
    assert all(region["design"].startswith("#dc-root ") and region["app"] for region in screen["regions"])

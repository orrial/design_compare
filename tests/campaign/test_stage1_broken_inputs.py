"""L4 campaign, case 1.4: broken inputs end the run on one line that names the gap (DC-33, stage 1; R-6).

Every way the plan lists for the inputs to be wrong must end the run with a
non-zero exit and one line naming what is wrong, never a traceback, never a
green run, and never a leftover report from an earlier good run: a stale
``fidelity.json`` is planted in the output folder before each failing run and
must be gone after it. The expected message text of each row was read from the
engine's source and written here before the first run.

The corrupted exports come from the bundle generator's knobs and the mutators
in ``tests/mutate_bundle.py``, applied to a generator bundle (the mutators anchor
on the generator's own markup, so on the campaign's static markup they would
change nothing and the run would pass for the wrong reason). A table says for
every public corruption whether ingest stops it, with its own message text, or
still accepts it (several are valid changes); a corruption without a row fails
the suite, so a new one cannot slip through unproven. Requirement and
acceptance traces:
``.requirements/20261206T151156Z_dc33_dev_test_campaign_stage1/REQUIREMENTS.md``.
"""

from __future__ import annotations

import importlib.util
import inspect
import json
import shutil
import sys
from pathlib import Path
from types import ModuleType
from urllib.parse import urlparse

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import campaign_support as support  # noqa: E402
import project_builder as builder  # noqa: E402

pytestmark = support.NEEDS_TOOLCHAIN

_TESTS = Path(__file__).resolve().parents[1]
#: The titles the generator's own pages carry; the map uses them so a title mismatch is never the cause of a failure.
_GENERATOR_TITLES = ("Alpha screen", "Beta screen")

#: Corruptions ingest stops: name (``knob:`` for a generator knob) and a piece of ingest's own message.
FAILS = {
    "knob:bad_hole": "non-lookup hole",
    "knob:missing_nested_template": "not exactly the recorded set",
    "knob:unexpected_mime": "unexpected mime",
    "knob:truncated_gzip": "does not decompress as gzip",
    "add_second_ds_vars": "2 data-dc-design-system-vars blocks",
    "bare_constant_hole": "bare constant",
    "corrupt_deflate": "does not decompress as gzip",
    "dangling_ext_uuid": "resolves to no embedded resource",
    "disagreeing_ds_vars": "blocks disagree between pages",
    "duplicate_outer_section": "outer sections",
    "duplicate_page_section": "per-page sections",
    "duplicate_title": "duplicate title",
    "extra_outer_section": "outer sections",
    "extra_page_section": "per-page sections",
    "missing_outer_section": "outer sections",
    "missing_page_order": "per-page sections",
    "missing_title": "no <title>",
    "nested_manifest_not_object": "not an object",
    "non_gzip_entry": "encoding change",
    "non_utf8_payload": "not valid UTF-8",
    "non_uuid_nested_key": "is not a UUID",
    "non_uuid_outer_key": "is not a UUID",
    "populated_page_order": "page_order is always empty",
    "remove_ds_vars_one": "present on Beta screen but missing on Alpha screen",
    "stray_uuid_in_markup": "unmasked UUID",
}
#: Corruptions that are valid changes to a design export: ingest accepts them, and the run is not a failure case.
STILL_INGESTS = {
    "added_page": "a page more is a refresh, not a break",
    "dropped_page": "a page fewer is a refresh, not a break",
    "flip_heading_byte": "a changed heading is a refreshed design",
    "remove_ds_vars_all": "no design-system block on any page is a legal export",
    "retitle": "a new title is a refreshed design",
    "single_segment_hole": "a one-segment lookup is a legal hole",
}
_KNOBS = ("bad_hole", "missing_nested_template", "unexpected_mime", "truncated_gzip")


def _mutators() -> ModuleType:
    """Load ``tests/mutate_bundle.py`` by path.

    Returns:
        The loaded module.
    """
    spec = importlib.util.spec_from_file_location("mutate_bundle_for_campaign", _TESTS / "mutate_bundle.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


MUTATE = _mutators()


def _corrupted(name: str) -> str:
    """Make the export a named corruption produces.

    Args:
        name: A key of :data:`FAILS` or :data:`STILL_INGESTS`.

    Returns:
        The bundled export.
    """
    generator = builder._BG
    if name.startswith("knob:"):
        return generator.build_bundle(render_probe=True, **{name.split(":", 1)[1]: True})
    base = generator.build_bundle(render_probe=True)
    function = getattr(MUTATE, name)
    return function(base, "A New Title") if len(inspect.signature(function).parameters) == 2 else function(base)


def _public_corruptions() -> set[str]:
    """List every corruption the generator and the mutators offer.

    Returns:
        The knob names (with ``knob:``) and the public mutator names.
    """
    functions = {
        name
        for name, function in inspect.getmembers(MUTATE, inspect.isfunction)
        if not name.startswith("_") and function.__module__ == MUTATE.__name__
    }
    return {f"knob:{knob}" for knob in _KNOBS} | functions


def _project(tmp_path: Path, *, export_html: str | None = None, screens: int = 1) -> Path:
    """Build a one-canvas project, optionally around a ready-made export.

    Args:
        tmp_path: The test's own folder.
        export_html: A bundle to use as the export, or ``None`` for the built one.
        screens: How many matching screens (ignored when an export is given).

    Returns:
        The project's root.
    """
    if export_html is None:
        return builder.build_project(tmp_path / "project", builder.matched_screens(screens), port=support.free_port())
    screens_for_export = [builder.Screen(title=title) for title in _GENERATOR_TITLES]
    return builder.build_project(
        tmp_path / "project", screens_for_export, port=support.free_port(), export_html=export_html
    )


def test_every_public_corruption_has_a_row_in_the_table() -> None:
    """R-6: a new mutator or knob without a row fails here, so none goes unproven by accident."""
    assert set(FAILS) | set(STILL_INGESTS) == _public_corruptions()
    assert not set(FAILS) & set(STILL_INGESTS)


@pytest.mark.parametrize("name", sorted(STILL_INGESTS))
def test_a_corruption_listed_as_still_ingesting_really_does(name: str) -> None:
    """R-6: each valid change is accepted by the engine's own ingest, so it is not a failure case."""
    support.RUN.ingest.ingest(_corrupted(name))


@pytest.mark.parametrize("name", sorted(FAILS))
def test_a_corrupted_export_ends_the_run_on_one_line_with_ingests_own_words(tmp_path: Path, name: str) -> None:
    """R-6: each corruption ingest stops fails the run on one line carrying ingest's message, leaving no stale report."""
    project = _project(tmp_path, export_html=_corrupted(name))
    support.plant_stale_reports(tmp_path / "run")

    result = support.run_command_line(project, tmp_path / "run")

    support.assert_failed_cleanly(result, FAILS[name])


def test_a_project_without_a_config_fails_naming_the_file(tmp_path: Path) -> None:
    """R-6: no ``design-compare.json`` stops the run before anything starts, naming the file."""
    project = _project(tmp_path)
    (project / "design-compare.json").unlink()
    support.plant_stale_reports(tmp_path / "run")

    support.assert_failed_cleanly(support.run_command_line(project, tmp_path / "run"), "design-compare.json")


def test_a_project_without_a_map_fails_naming_the_field_and_the_path(tmp_path: Path) -> None:
    """R-6: a missing map names the config field and the path."""
    project = _project(tmp_path)
    (project / "map.json").unlink()
    support.plant_stale_reports(tmp_path / "run")

    support.assert_failed_cleanly(
        support.run_command_line(project, tmp_path / "run"), "map_path: 'map.json' is not an existing file"
    )


def test_a_project_without_an_export_fails_naming_the_field_and_the_path(tmp_path: Path) -> None:
    """R-6: a missing export folder names the config field and the path."""
    project = _project(tmp_path)
    shutil.rmtree(project / "export")
    support.plant_stale_reports(tmp_path / "run")

    support.assert_failed_cleanly(
        support.run_command_line(project, tmp_path / "run"),
        "design_export_path: 'export' is not an existing directory",
    )


def test_an_app_that_does_not_start_fails_naming_its_command_and_exit_code(tmp_path: Path) -> None:
    """R-6: a start command that exits at once is "did not start", with the command and its exit code."""
    project = _project(tmp_path)
    support.edit_json(
        project / "design-compare.json",
        lambda config: config.update(app_start_command='python -c "import sys; sys.exit(7)"'),
    )
    support.plant_stale_reports(tmp_path / "run")

    support.assert_failed_cleanly(
        support.run_command_line(project, tmp_path / "run"), "the app did not start", "exited with code 7"
    )


def test_an_app_that_dies_when_its_screen_is_asked_for_fails_the_run_with_no_report(tmp_path: Path) -> None:
    """R-6: the app exits on the screen's own route; whichever message wins, the run fails and leaves no report.

    Which line comes last depends on which of two things notices first (the browser's failed
    navigation or the engine's check that the app is still up), so only the outcome is asserted.
    """
    project = _project(tmp_path)
    route = json.loads((project / "map.json").read_text(encoding="utf-8"))["screens"][0]["route"]
    server = Path(__file__).resolve().parent / "app_server.py"
    command = f'python "{server}" {urlparse(_origin(project)).port} --directory app --mode die-on-route={route}'
    support.edit_json(project / "design-compare.json", lambda config: config.update(app_start_command=command))
    support.plant_stale_reports(tmp_path / "run")

    result = support.run_command_line(project, tmp_path / "run")

    support.assert_failed_cleanly(result)


def test_a_design_selector_that_matches_nothing_fails_the_run_and_leaves_no_report(tmp_path: Path) -> None:
    """R-6: a region whose design selector matches nothing (a refreshed design) stops the run in the measuring stage.

    The judge's own "stale map" message is never reached: the measuring stage fails the screen first, and
    the engine's one line quotes only the end of the browser's output, so it does not name the region
    (a finding, recorded in the results file; the test asserts what the engine really says).
    """
    project = _project(tmp_path)
    support.edit_json(
        project / "map.json",
        lambda screen_map: screen_map["screens"][0]["regions"][1].update(design="#dc-root main nothing-like-this"),
    )
    support.plant_stale_reports(tmp_path / "run")

    support.assert_failed_cleanly(
        support.run_command_line(project, tmp_path / "run"), "the measuring child for chromium exited with code 1"
    )


def test_a_tolerance_the_config_states_against_the_map_fails_the_run_naming_both(tmp_path: Path) -> None:
    """R-6: a config tolerance that disagrees with the map's default stops the run and says which two disagree."""
    project = _project(tmp_path)
    support.edit_json(project / "design-compare.json", lambda config: config.update(default_tolerances={"layout_px": 5}))
    support.plant_stale_reports(tmp_path / "run")

    support.assert_failed_cleanly(
        support.run_command_line(project, tmp_path / "run"),
        "the config states default_tolerances.layout_px = 5",
        "the screen map",
    )


def _origin(project: Path) -> str:
    """Read the address a project's app is configured to answer at.

    Args:
        project: The project's root.

    Returns:
        The config's ``app_origin``.
    """
    return json.loads((project / "design-compare.json").read_text(encoding="utf-8"))["app_origin"]

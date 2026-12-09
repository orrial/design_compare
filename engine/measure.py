"""The engine's measuring stage (DC-13, M3b): the plan, the child, the verification.

One prepare half runs before the app starts (it reads only the project's
files): the map is loaded with the judge's loader, every seeded marked
screen's persona must have a login state, every marked title must sit on
exactly one canvas, every screen-level viewport is shape-checked (the
judge reads the key but does not shape-check it), and each screen's
render manifest (:mod:`render`) is written beside the plan. One measure
half runs while the app is up: the old measurement files are removed,
the Playwright child is spawned once per configured browser with the
plan path in its environment, and a green child must leave one
``<browser>.measure.json`` file per browser. TypeScript measures; this
module never judges. Stdlib-only, like every engine module: Node and
the browser belong to the child, never to this process, and no fetch
client crosses this file.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import ingest
import judge
import render

#: The environment variable the plan file's path travels in.
PLAN_ENV = "DC_MEASURE_PLAN"
#: The plan's own schema version (the measurement file's schema is the judge's).
PLAN_SCHEMA_VERSION = 1
#: How long one screen may take (the predecessor's measured budget on a
#: slow box), plus the browser's own startup allowance: together they
#: bound the child, so a hung browser cannot hang a run.
SCREEN_BUDGET_SECONDS = 105.0
STARTUP_BUDGET_SECONDS = 60.0
#: How many of the child's last output lines a failure quotes.
_OUTPUT_TAIL_LINES = 20
#: How many characters of each quoted output line are kept.
_OUTPUT_LINE_CHARS = 200


class MeasureError(Exception):
    """The measuring stage reported a broken pipeline; the message names the gap."""


@dataclass(frozen=True)
class Prepared:
    """A project prepared for measuring: one plan per configured browser.

    Attributes:
        plans: The plan body per browser name, in config order. Each body
            carries the schema, the browser, the app origin, the project
            viewport, the font source and the resolved screens (with the
            paths of their render manifests and login states); the
            measure folder is added when the plan file is written.
        _temp: The temporary folder holding the manifests and plan files;
            :meth:`cleanup` removes it.
        _state_refresh: ``(source, target)`` pairs for every configured
            login storage state: source is the original file on the
            project root, target is the staged copy inside ``_temp``.
            :meth:`refresh_login_states` re-copies source → target so
            the measuring child sees the files the app wrote at startup.
    """

    plans: dict[str, dict[str, Any]]
    _temp: tempfile.TemporaryDirectory
    _state_refresh: tuple[tuple[Path, Path], ...]

    def cleanup(self) -> None:
        """Remove the temporary folder the manifests and plans were written to."""
        self._temp.cleanup()

    def refresh_login_states(self) -> None:
        """Re-copy login state files from their project originals into the staged copies.

        Some projects (e.g. ``uml_tool``) mint login storage state files at
        app startup with a freshly generated key. Because :func:`prepare`
        stages the copies *before* the app starts, those copies are stale by
        the time the measuring child reads them. Calling this method after
        :func:`run.await_app` replaces each staged copy with the current
        on-disk content, so the measuring child authenticates correctly
        (DC-41).

        Raises:
            OSError: When a source file cannot be read or its staged copy
                cannot be written.
        """
        for source, target in self._state_refresh:
            shutil.copy2(source, target)


def prepare(cfg: Any) -> Prepared:
    """Validate the project for measuring and build one plan per browser.

    The whole build is static: nothing is spawned, so every failure here
    stops the run before the app starts.

    Args:
        cfg: The loaded project config.

    Returns:
        The prepared plans; the caller runs :func:`measure` on them and
        must :meth:`Prepared.cleanup` afterwards.

    Raises:
        MeasureError: When a seeded marked screen's persona has no login
            state, a marked title sits on two canvases or on none, or a
            screen viewport is malformed. Ingest failures propagate as
            :class:`ingest.IngestError`; map failures as
            :class:`judge.InputError` — both already fail the run.
    """
    map_body = judge.load_map(cfg.map_file)
    marked = [screen for screen in map_body["screens"] if screen.get("marked") is True]
    # One ingest per canvas: the titles decide which canvas a screen's
    # render manifest is built from.
    unpacked: dict[str, Any] = {}
    for canvas in cfg.canvases:
        try:
            unpacked[canvas.name] = ingest.ingest(canvas.bundle.read_text(encoding="utf-8"), source=canvas.name)
        except (ValueError, TypeError) as exc:
            # A bundle that cannot even be decoded is a named failure, never a traceback.
            raise ingest.IngestError(f"{canvas.name}: {exc}") from exc

    temp = tempfile.TemporaryDirectory(prefix="dc-measure-plan-")
    try:
        # The measuring child reads copies, not the project's originals (DC-34):
        # the app runs while the child reads these, and the copies predate it.
        fonts = Path(temp.name) / "fonts"
        shutil.copytree(cfg.font_source_dir, fonts)
        staged: dict[str, str] = {}
        state_refresh: list[tuple[Path, Path]] = []
        for persona, rel in cfg.login_storage_state_paths.items():
            source = cfg.project_root / rel
            target = Path(temp.name) / "states" / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            staged[persona] = str(target)
            state_refresh.append((source, target))
        screens: list[dict[str, Any]] = []
        for index, screen in enumerate(marked):
            entry = dict(screen)
            title = entry["title"]
            holders = [name for name, pages in unpacked.items() if any(page.title == title for page in pages.pages)]
            if len(holders) != 1:
                raise MeasureError(
                    f"the marked screen {title!r} sits on {len(holders)} canvases "
                    f"({', '.join(holders) if holders else 'none'}); a screen must have exactly one design"
                )
            # A seeded screen opens the app through its persona's login state; a
            # persona without one would measure the wrong (signed-out) page.
            if entry.get("origin") == "seeded":
                persona = entry.get("persona")
                rel = cfg.login_storage_state_paths.get(persona)
                if rel is None:
                    known = ", ".join(sorted(cfg.login_storage_state_paths)) or "none"
                    raise MeasureError(
                        f"the seeded screen {title!r} names persona {persona!r}, which the config's "
                        f"login_storage_state_paths does not list (its keys: {known})"
                    )
                entry["storage_state"] = staged[persona]
            if "viewport" in entry:
                _check_screen_viewport(entry["viewport"], title)
            # The canvas's token block (DC-19): ingest proved every page agrees, so
            # this screen's own page speaks for its canvas. No block, no key.
            tokens_css = next(page.ds_vars for page in unpacked[holders[0]].pages if page.title == title)
            if tokens_css is not None:
                entry["tokens_css"] = tokens_css
            manifest_path = Path(temp.name) / f"manifest-{index}.json"
            manifest_path.write_text(json.dumps(render.render_manifest(unpacked[holders[0]], title)), encoding="utf-8")
            entry["manifest"] = str(manifest_path)
            screens.append(entry)
        plans = {
            browser: {
                "schema_version": PLAN_SCHEMA_VERSION,
                "browser": browser,
                "app_origin": cfg.app_origin,
                "viewport": {"width": cfg.viewport[0], "height": cfg.viewport[1]},
                "font_source": str(fonts),
                "screens": screens,
            }
            for browser in cfg.browser_projects
        }
        return Prepared(plans, temp, tuple(state_refresh))
    except BaseException:
        temp.cleanup()
        raise


def measure(
    prepared: Prepared,
    measure_dir: Path,
    *,
    engine_dir: Path | None = None,
    run_child: Any = None,
) -> None:
    """Run the measuring child once per browser and verify one file each.

    The old measurement files are removed first, so a failed run leaves
    nothing old to be read as its result. The plan travels to the child
    through :data:`PLAN_ENV`; the child command stays short and never
    carries a path.

    Args:
        prepared: The plans :func:`prepare` built.
        measure_dir: The folder the ``<browser>.measure.json`` files belong in.
        engine_dir: The engine folder holding ``measure.spec.ts`` and the
            installed browser dependencies; this file's own folder by default.
        run_child: The child runner; ``_run_child`` by default. Injectable
            so tests do not need Node.

    Raises:
        MeasureError: When Node or the engine's installed dependencies are
            missing, the child exits non-zero or overruns its budget, or a
            configured browser is left without its measurement file.
    """
    engine_dir = Path(engine_dir) if engine_dir is not None else Path(__file__).resolve().parent
    run_child = run_child if run_child is not None else _run_child
    folder = Path(measure_dir)

    # A run that fails must leave no earlier measurement to be read as its result.
    for path in folder.glob("*.measure.json"):
        path.unlink()
    # The same for the pictures the report once showed (DC-16): a stale
    # picture must never stand in for this run's, even on a failed run.
    for path in folder.glob("*.png"):
        path.unlink()
    # And for the token records (DC-19): they are never required, so a stale one
    # would be read as this run's.
    for path in folder.glob("*.tokens.json"):
        path.unlink()

    if shutil.which("node") is None:
        raise MeasureError("Node was not found on PATH; the measuring stage needs Node 20 or later (https://nodejs.org).")
    cli = engine_dir / "node_modules" / "@playwright" / "test" / "cli.js"
    if not cli.is_file():
        raise MeasureError(f"{cli} is missing; run npm ci in {engine_dir} to install the engine's browser dependencies.")

    body = next(iter(prepared.plans.values()))
    budget = SCREEN_BUDGET_SECONDS * max(1, len(body["screens"])) + STARTUP_BUDGET_SECONDS
    for browser, plan in prepared.plans.items():
        plan_path = Path(prepared._temp.name) / f"plan-{browser}.json"
        plan_path.write_text(json.dumps({**plan, "out_dir": str(folder)}), encoding="utf-8")
        command = _child_command(engine_dir, browser)
        code, output = run_child(command, engine_dir, {**os.environ, PLAN_ENV: str(plan_path)}, budget)
        if code is None:
            raise MeasureError(
                f"the measuring child for {browser} was killed after its budget ({budget:.0f} s); output: {_tail(output)}"
            )
        if code != 0:
            raise MeasureError(
                f"the measuring child for {browser} exited with code {code}; output: {_tail(output)}"
            )
        if not (folder / f"{browser}.measure.json").is_file():
            raise MeasureError(
                f"the measuring child for {browser} exited green but left no {browser}.measure.json in {folder}"
            )
        # Withheld navigation is advisory, so a green run still says which
        # screen carries no click data and why: the notice lines are the
        # only thing the stage repeats from the child's output.
        for line in output.splitlines():
            if "navigation withheld" in line:
                print(line)


def _child_command(engine_dir: Path, browser: str) -> list[str]:
    """Build the measuring child's command line.

    Args:
        engine_dir: The engine folder holding the installed browser dependencies.
        browser: The configured browser to run the spec's project for.

    Returns:
        The argument list: Node, the pinned Playwright CLI, the measuring
        spec and the browser's project.
    """
    cli = engine_dir / "node_modules" / "@playwright" / "test" / "cli.js"
    return [shutil.which("node") or "node", str(cli), "test", "measure.spec.ts", f"--project={browser}"]


def _run_child(
    command: list[str],
    cwd: Path,
    env: dict[str, str],
    timeout: float,
) -> tuple[int | None, str]:
    """Run the measuring child under its budget, capturing its output.

    Args:
        command: The argument list (no shell).
        cwd: The child's working directory (the engine folder).
        env: The child's environment, plan path included.
        timeout: The child's budget in seconds.

    Returns:
        The exit code and the combined output; the code is ``None`` when
        the budget ran out and the child was killed.
    """
    try:
        done = subprocess.run(
            command,
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        # subprocess.run already killed the child; its partial output says how far it got.
        partial = error.stdout if isinstance(error.stdout, str) else (error.stdout or b"").decode("utf-8", errors="replace")
        return None, f"the measuring child was killed after its {timeout:.0f} s budget. Output: {partial}"
    return done.returncode, done.stdout + done.stderr


def _tail(output: str) -> str:
    """Quote the child's last output lines for a failure message.

    Args:
        output: The child's combined output.

    Returns:
        One line with the tail, each line clipped.
    """
    lines = output.strip().splitlines()
    return " | ".join(line[:_OUTPUT_LINE_CHARS] for line in lines[-_OUTPUT_TAIL_LINES:]) or "(no output)"


def _check_screen_viewport(viewport: Any, title: str) -> None:
    """Check one screen-level viewport: exactly ``width`` and ``height``, positive integers.

    The judge reads the key but does not shape-check it, so this is the
    run-time guard the map contract mirrors.

    Args:
        viewport: The raw map value.
        title: The screen's title, for the message.

    Raises:
        MeasureError: Naming the screen and the key on any other shape.
    """
    if not isinstance(viewport, dict) or set(viewport) != {"width", "height"}:
        raise MeasureError(f"the screen {title!r} viewport must be an object with exactly width and height")
    for key in ("width", "height"):
        value = viewport[key]
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise MeasureError(f"the screen {title!r} viewport {key} must be a positive integer")

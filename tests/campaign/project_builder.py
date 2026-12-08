"""Build the synthetic projects the dev test campaign runs the engine against (DC-33, stage 1; R-1).

One builder writes a complete design-compare project in a folder: the design
export (one probe-booting page per screen, with plain static markup rather
than the generator's template holes), the matching app pages, the config,
the screen map, the route and persona lists, a login state and the fonts.
A :class:`Screen` holds two :class:`Look` values, one for the design and one
for the page. Equal looks make a screen that matches; a look that differs in
one setting makes a seeded difference, so a seed changes exactly one thing.

Layout is made independent of the machine's fonts on purpose (decision A-3):
every size, margin and line height is a pixel value, so a seed's expected
findings do not depend on font metrics. This is fixture tooling for tests,
never engine code.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

_ROOT = Path(__file__).resolve().parents[2]
_SAMPLES = _ROOT / "engine" / "samples"

#: The persona every screen is measured as; the sample's login state is empty.
_PERSONA = "active"
#: The font face the probe puts on the design's first heading, and the map's font check.
_FONT_REQUIRED = '400 14px "Schibsted Grotesk"'
#: The date the map's switch-off reason carries.
_REASON_DATE = "2026-12-06"
#: The words that name a list entry; texts are lowercase words only, the one kind the judge shows.
_ORDINALS = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth")
#: The selectors of the four regions every screen is judged on: name, label, design, page, container.
_REGIONS = (
    ("header", "Header", "#dc-root main h1", "main h1", False),
    ("card", "Content card", "#dc-root main section", "main section", False),
    ("list", "Item list", "#dc-root main ul", "main ul", True),
    ("footer", "Footer note", "#dc-root main > p", "main > p", False),
)


def _load_generator() -> ModuleType:
    """Load the bundle generator by file path.

    Returns:
        The loaded ``bundle_generator`` module.
    """
    path = Path(__file__).resolve().parents[1] / "bundle_generator.py"
    spec = importlib.util.spec_from_file_location("bundle_generator_for_campaign_builder", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


_BG = _load_generator()


@dataclass(frozen=True)
class Look:
    """Everything about a screen that a seed can change.

    Attributes:
        card_left: How far the card is pushed right, in pixels, without moving anything else.
        card_width: The card's width in pixels.
        card_bg: The card's background colour.
        card_border: The card's border colour.
        card_text: The text inside the card.
        items: How many entries the list holds.
        footer_text: The footer's text.
        extra_text: A line of text placed outside every region; empty for none.
        spacer: Extra height at the bottom of the page, in pixels.
    """

    card_left: int = 0
    card_width: int = 600
    card_bg: str = "rgb(232, 240, 254)"
    card_border: str = "rgb(26, 115, 232)"
    card_text: str = "quota resets monthly"
    items: int = 3
    footer_text: str = "footer note"
    extra_text: str = ""
    spacer: int = 0


@dataclass(frozen=True)
class Screen:
    """One screen of a campaign project.

    Attributes:
        title: The screen's title: the design page's title and the map's key. Unique in a project.
        design: How the design draws the screen.
        app: How the real page draws it; the same as ``design`` for a screen that matches.
    """

    title: str
    design: Look = Look()
    app: Look = Look()

    @property
    def slug(self) -> str:
        """Return the title as a folder-safe word.

        Returns:
            The lower-cased title with every run of other characters turned into one dash.
        """
        return re.sub(r"[^a-z0-9]+", "-", self.title.lower()).strip("-")

    @property
    def route(self) -> str:
        """Return the app route the screen is measured at.

        Returns:
            The route, ending in a slash so the sample server never redirects.
        """
        return f"/s/{self.slug}/"


def usage_main(look: Look) -> str:
    """Write the markup inside ``<main>`` for one look.

    Every text element has a fixed line height and a minimum height, so removing
    its text never changes its box (decision A-3). The texts the seeds change sit in
    headings, because the engine's text check reads only headings, buttons and labels
    (``measure.ts``, ``collectTextElements``).

    Args:
        look: The settings to draw.

    Returns:
        The markup, one block after another: heading, card, list, footer, then any spacer and extra text.
    """
    items = "".join(f'<li style="height: 24px; line-height: 24px">{_ORDINALS[n]} item</li>' for n in range(look.items))
    card = (
        f'<section style="position: relative; left: {look.card_left}px; width: {look.card_width}px; '
        "margin: 0 0 16px; padding: 12px; box-sizing: border-box; "
        f'background: {look.card_bg}; border: 2px solid {look.card_border}">'
        f'<h2 style="margin: 0; font-size: 14px; font-weight: normal; line-height: 20px; min-height: 20px">{look.card_text}</h2></section>'
    )
    parts = [
        '<h1 style="margin: 0 0 16px; font-size: 24px; line-height: 32px">usage</h1>',
        card,
        f'<ul style="margin: 0 0 16px; padding: 0; list-style: none; width: 600px">{items}</ul>',
        f'<p style="margin: 0; font-size: 12px; line-height: 16px; min-height: 16px">{look.footer_text}</p>',
    ]
    if look.spacer:
        parts.append(f'<div style="height: {look.spacer}px"></div>')
    if look.extra_text:
        parts.append(f'<h3 style="position: absolute; left: 700px; top: 16px; margin: 0">{look.extra_text}</h3>')
    return "\n    ".join(parts)


def matched_screens(count: int) -> list[Screen]:
    """Make screens whose page matches their design.

    Args:
        count: How many screens.

    Returns:
        The screens, titled ``Screen 01``, ``Screen 02`` and so on.
    """
    return [Screen(title=f"Screen {number:02d}") for number in range(1, count + 1)]


def _page_html(screen: Screen) -> str:
    """Write the real app's page for a screen.

    Args:
        screen: The screen.

    Returns:
        The page: the same ``<main>`` wrapper the design page carries, around the page's look.
    """
    return (
        '<!doctype html>\n<html lang="en">\n<head><meta charset="utf-8"><title>'
        f"{screen.title}</title></head>\n"
        '<body style="margin: 0">\n  <main style="padding: 16px">\n    '
        f"{usage_main(screen.app)}\n  </main>\n</body>\n</html>\n"
    )


def _map_entry(screen: Screen) -> dict:
    """Write one marked screen's map entry.

    Args:
        screen: The screen.

    Returns:
        The map entry with the four regions every screen is judged on.
    """
    regions = []
    for name, label, design, app, container in _REGIONS:
        region = {"name": name, "label": label, "design": design, "app": app}
        if container:
            region["container"] = True
        regions.append(region)
    return {
        "title": screen.title,
        "marked": True,
        "route": screen.route,
        "origin": "seeded",
        "persona": _PERSONA,
        "navigation": False,
        "reasons": {
            "navigation": {
                "measured": 0,
                "date": _REASON_DATE,
                "text": "The synthetic design has no runtime to click through, so the click check is off (DC-33 A-4).",
            }
        },
        "prepare": ["#dc-root .sample-banner"],
        "ready": "#dc-root main h1",
        "fonts_required": [_FONT_REQUIRED],
        "regions": regions,
    }


def build_project(root: Path, screens: list[Screen], *, port: int, export_html: str | None = None) -> Path:
    """Write a campaign project into a folder.

    Args:
        root: The folder to create; it must not exist yet.
        screens: The screens, in map order. Titles must be unique.
        port: The port the project's app listens on, on 127.0.0.1.
        export_html: A ready-made bundle to write as the design export instead of
            the one built from the screens (the corruption cases use this).

    Returns:
        The project's root.

    Raises:
        ValueError: When two screens share a title.
    """
    titles = [screen.title for screen in screens]
    for title in titles:
        if titles.count(title) > 1:
            raise ValueError(f"the title {title!r} is used by more than one screen")

    # The design export: one probe-booting page per screen, drawn from its design look.
    bundle = (
        export_html
        if export_html is not None
        else _BG.build_bundle(
            pages=[_BG.PageSpec(title=s.title, main=usage_main(s.design)) for s in screens],
            render_probe=True,
        )
    )
    canvas = root / "export" / "campaign-canvas"
    canvas.mkdir(parents=True)
    (canvas / "campaign.html").write_text(bundle, encoding="utf-8", newline="\n")

    # The app: one page per screen at its route, served by the standard library's file server.
    for screen in screens:
        page = root / "app" / screen.route.strip("/") / "index.html"
        page.parent.mkdir(parents=True)
        page.write_text(_page_html(screen), encoding="utf-8", newline="\n")

    # The sample's font source and login state are what a real project's would be: reused as they are.
    shutil.copytree(_SAMPLES / "fonts", root / "fonts")
    (root / "login-states").mkdir()
    (root / "login-states" / "active.json").write_text("{}\n", encoding="utf-8", newline="\n")

    # The map, the lists and the config, written in the sample's own shape.
    screen_map = {
        "schema": 2,
        "defaults": {"layout_px": 8, "delta_e": 3.0},
        "never_compared": [],
        "screens": [_map_entry(screen) for screen in screens],
    }
    config = {
        "schema_version": 1,
        "design_export_path": "export",
        "map_path": "map.json",
        "route_manifest_path": "routes.json",
        "persona_list_path": "personas.json",
        "app_start_command": f"python -m http.server {port} --bind 127.0.0.1 --directory app",
        "app_origin": f"http://127.0.0.1:{port}",
        "login_storage_state_paths": {_PERSONA: "login-states/active.json"},
        "font_source": "fonts",
        "browser_projects": ["chromium"],
    }
    for name, content in (
        ("map.json", screen_map),
        ("routes.json", [screen.route for screen in screens]),
        ("personas.json", [_PERSONA]),
        ("design-compare.json", config),
    ):
        (root / name).write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8", newline="\n")
    return root


def main(argv: list[str] | None = None) -> int:
    """Write a project of matching screens from the command line.

    Used to make the 31-screen project of case 2.8 and the planted-title
    projects of stage 3: ``python tests/campaign/project_builder.py --screens 31 --out DIR``.

    Args:
        argv: The arguments; the process's own when omitted.

    Returns:
        0 when the project was written, 1 when the folder already exists.
    """
    parser = argparse.ArgumentParser(description="Write a synthetic design-compare project.")
    parser.add_argument("--screens", type=int, required=True, help="how many matching screens")
    parser.add_argument("--out", type=Path, required=True, help="the folder to create")
    parser.add_argument("--port", type=int, default=8765, help="the port the project's app listens on")
    args = parser.parse_args(argv)
    # Refuse rather than overwrite: the folder may hold someone's work.
    if args.out.exists():
        print(f"project_builder: {args.out} already exists; nothing was written", file=sys.stderr)
        return 1
    build_project(args.out, matched_screens(args.screens), port=args.port)
    print(f"wrote {args.screens} screens to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

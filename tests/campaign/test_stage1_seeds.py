"""L4 campaign, case 1.2: one seeded difference at a time (DC-33, stage 1; R-3, R-4).

Twelve screens in one run, each a matching design and page with exactly one
setting of the page changed. The table below is the list written down in
advance (REQUIREMENTS section 4, committed before the first seeded run); a
seed is compared to it exactly, as a list of findings and as the screen's
records, never as a count. One change can move other blocks: the extra list
entry also makes the list taller and pushes the footer down, and the table
says so.

Geometry worked out in advance: the page draws its blocks at the left edge 16,
heading y 16, card y 64 (600 x 48), list y 128 (600 x 72), footer y 216
(1248 x 16); content is 248 high, so the design's page is the 720 high screen.
Tolerance is the map default, 8 px and delta E 3.0; the judge reports a
difference only when the distance is greater than the tolerance.

Click destinations are not seeded (owner decision D-4: the synthetic design has
no runtime to click through; see DC-35). Requirement and acceptance traces:
``.requirements/20261206T151156Z_dc33_dev_test_campaign_stage1/REQUIREMENTS.md``.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import campaign_support as support  # noqa: E402
import project_builder as builder  # noqa: E402

pytestmark = support.NEEDS_TOOLCHAIN

#: A finding as the table writes it: (region, kind, axis or property or None, design value, page value, delta or None).
Finding = tuple[str, str, str | None, object, object, float | None]


@dataclass(frozen=True)
class Seed:
    """One row of the table written in advance.

    Attributes:
        name: The seed's short name, used in the test id and the screen's title.
        page: How the real page differs from the design.
        findings: The findings the run must report for the screen, in the judge's order.
        design_only_text: The (text, region) pairs only the design has, as the judge shows them.
        page_only_text: The (text, region) pairs only the page has; a text outside every region has region ``None``.
        page_heights: The (design, page) page heights the screen's ``blocks`` record must hold, or ``None`` for equal.
        page_coverage: The share of the page the regions cover, worked out in advance as region area over page area.
    """

    name: str
    page: builder.Look = field(default_factory=builder.Look)
    findings: tuple[Finding, ...] = ()
    design_only_text: tuple[tuple[str, str | None], ...] = ()
    page_only_text: tuple[tuple[str, str | None], ...] = ()
    page_heights: tuple[float, float] | None = None
    page_coverage: float = 14.3

    @property
    def title(self) -> str:
        """Return the screen's title.

        Returns:
            ``Seed`` and the name.
        """
        return f"Seed {self.name}"


SEEDS = (
    Seed("control"),
    Seed("move", builder.Look(card_left=24), (("card", "layout", "x", 16, 40, 24),)),
    Seed("resize", builder.Look(card_width=560), (("card", "layout", "w", 600, 560, -40),), page_coverage=14.1),
    Seed("under", builder.Look(card_left=7)),
    Seed("edge", builder.Look(card_left=8)),
    Seed("over", builder.Look(card_left=9), (("card", "layout", "x", 16, 25, 9),)),
    Seed("page height", builder.Look(spacer=800), page_heights=(720.0, 1048.0), page_coverage=9.8),
    Seed(
        "background",
        builder.Look(card_bg="rgb(255, 235, 238)"),
        (("card", "colour", "bg", "rgb(232, 240, 254)", "rgb(255, 235, 238)", None),),
    ),
    Seed(
        "border",
        builder.Look(card_border="rgb(198, 40, 40)"),
        (("card", "colour", "border", "rgb(26, 115, 232)", "rgb(198, 40, 40)", None),),
    ),
    Seed(
        "item count",
        builder.Look(items=4),
        (
            ("list", "layout", "h", 72, 96, 24),
            ("list", "count", None, 3, 4, None),
            ("footer", "layout", "y", 216, 240, 24),
        ),
        page_coverage=15.9,
    ),
    Seed("missing text", builder.Look(card_text=""), design_only_text=(("quota resets monthly", "card"),)),
    Seed("extra text", builder.Look(extra_text="extra note"), page_only_text=(("extra note", None),)),
)


def _as_written(finding: dict) -> Finding:
    """Write a finding the way the table writes it.

    Args:
        finding: One entry of a screen's ``findings``.

    Returns:
        The finding as (region, kind, axis or property or None, design, page, delta or None).
    """
    kind = finding["kind"]
    if kind == "layout":
        return (finding["region"], kind, finding["axis"], finding["design"], finding["app"], finding["delta"])
    if kind == "count":
        return (finding["region"], kind, None, finding["design"], finding["app"], None)
    return (finding["region"], kind, finding.get("property"), finding.get("design"), finding.get("app"), None)


@pytest.fixture(scope="module")
def verdict(tmp_path_factory: pytest.TempPathFactory) -> dict:
    """Run all twelve seeded screens once and give the verdict file.

    Args:
        tmp_path_factory: The session's folder factory.

    Returns:
        The parsed ``fidelity.json``.
    """
    root = tmp_path_factory.mktemp("seeds")
    screens = [builder.Screen(title=seed.title, app=seed.page) for seed in SEEDS]
    project = builder.build_project(root / "project", screens, port=support.free_port())
    result = support.run_engine(project, root / "run")
    assert result.code == 0, result.output
    return result.fidelity


def test_every_seeded_screen_was_compared_and_none_failed(verdict: dict) -> None:
    """R-3: all twelve screens were measured and judged, with no error among them."""
    assert (verdict["compared"], verdict["not_compared"], verdict["errors"]) == (len(SEEDS), 0, 0)


@pytest.mark.parametrize("seed", SEEDS, ids=[seed.name for seed in SEEDS])
def test_a_seed_gives_exactly_the_findings_written_down_in_advance(verdict: dict, seed: Seed) -> None:
    """R-3, R-4: the screen's findings equal the table, each colour finding is past the tolerance, and the verdict follows."""
    (screen,) = [s for s in verdict["screens"]["chromium"] if s["title"] == seed.title]
    assert [_as_written(finding) for finding in screen["findings"]] == list(seed.findings)
    for finding in screen["findings"]:
        if finding["kind"] == "colour":
            assert finding["delta_e"] > 3.0
    assert screen["verdict"] == ("differs" if seed.findings else "match")


@pytest.mark.parametrize("seed", SEEDS, ids=[seed.name for seed in SEEDS])
def test_a_seed_gives_exactly_the_records_written_down_in_advance(verdict: dict, seed: Seed) -> None:
    """R-3: one-sided texts and page heights, which are records and not findings, equal the table."""
    (screen,) = [s for s in verdict["screens"]["chromium"] if s["title"] == seed.title]
    # The whole record: no record at all when no text is one-sided, and no hidden or cut-off text either way.
    one_sided = {
        "design": [{"text": text, "region": region} for text, region in seed.design_only_text],
        "design_hidden": 0,
        "design_truncated": 0,
        "app": [{"text": text, "region": region} for text, region in seed.page_only_text],
        "app_hidden": 0,
        "app_truncated": 0,
    }
    assert screen.get("texts") == (one_sided if seed.design_only_text or seed.page_only_text else None)
    for side in ("design", "app"):
        assert (screen["blocks"][side]["truncated"], screen["blocks"][side]["unlisted"]) == (0, [])
    heights = (screen["blocks"]["design"]["page_height"], screen["blocks"]["app"]["page_height"])
    assert heights == (seed.page_heights or (720.0, 720.0))
    coverage = (screen["blocks"]["design"]["coverage"], screen["blocks"]["app"]["coverage"])
    assert coverage == (14.3, seed.page_coverage)

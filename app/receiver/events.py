"""Event routing for the design-compare receiver.

Maps a delivery's event name and payload ``action`` onto one of the
receiver's flows, or to nothing. Everything outside the table is
acknowledged and dropped before any API call (R2); the table is the
only place that decision lives.
"""

from __future__ import annotations

import enum


class Flow(enum.Enum):
    """The work a delivery can trigger.

    Attributes:
        WELCOME: Open (or confirm) the welcome pull request for the
            repositories named in the delivery (R-H1).
        DISPATCH: Start the caller workflow for a configured pull
            request (R-H2).
        VERDICT: Post the run's verdict comment or failure line (R-H3,
            R-H7).
    """

    WELCOME = "welcome"
    DISPATCH = "dispatch"
    VERDICT = "verdict"


#: The routing table: exactly the event/action pairs R2 handles. Every
#: other pair — including events GitHub sends by default and actions of
#: handled events that carry no new information (labelled, closed,
#: requested) — routes to nothing on purpose.
_ROUTES: dict[tuple[str, str], Flow] = {
    ("installation", "created"): Flow.WELCOME,
    ("installation_repositories", "added"): Flow.WELCOME,
    ("pull_request", "opened"): Flow.DISPATCH,
    ("pull_request", "reopened"): Flow.DISPATCH,
    ("pull_request", "synchronize"): Flow.DISPATCH,
    ("workflow_run", "completed"): Flow.VERDICT,
}


def route(event: str, action: str | None) -> Flow | None:
    """Map a delivery onto its flow, or to nothing.

    Args:
        event: The ``x-github-event`` header value.
        action: The payload's ``action`` field, or ``None`` when the
            payload carries none.

    Returns:
        The flow to run, or ``None`` for any event/action pair the
        receiver does not handle (acknowledged, no API call, R2).
    """
    if action is None:
        return None
    return _ROUTES.get((event, action))

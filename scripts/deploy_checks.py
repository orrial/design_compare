"""The three checks behind the deploy button (DC-50).

CI calls one subcommand per step of
``.github/workflows/deploy-receiver.yml``; each reads its document from
standard input (JSON) or arguments and answers with exit code 0 when the
check passes, 1 with the problems named on standard error. The checks are
a script, not shell in the workflow, so they can be tested; see
``docs/SYSTEM_DESIGN-design-compare.md``, section "DC-50".

The repository and its run logs are public, so no output ever carries a
service description or the value of a setting: a failed check names what
is wrong, never the value (R12).
"""

from __future__ import annotations

import argparse
import http.client
import json
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable

#: The ref the button is allowed to deploy.
_DEPLOYABLE_REF = "refs/heads/main"

#: The CI workflow whose push run is the evidence that the commit is tested.
_CI_WORKFLOW = ".github/workflows/ci.yml"


def may_deploy(runs: dict, *, ref: str, sha: str, tip: str) -> list[str]:
    """Decide whether this commit may be deployed right now.

    The commit must be the tip of ``main`` (a re-run of an old run would
    put old code, and an old engine version, back into service) and its
    ``push`` run of the CI workflow on ``main`` must have finished with
    success (R2, R3).

    Args:
        runs: GitHub's list of workflow runs. Each run is checked here
            too, whatever the query string filtered on.
        ref: The ref the deploy was started on.
        sha: The commit the deploy would ship.
        tip: The newest commit of ``main``.

    Returns:
        The problems found; empty when the deploy may go ahead.
    """
    problems: list[str] = []
    if ref != _DEPLOYABLE_REF:
        problems.append(f"deploys run from {_DEPLOYABLE_REF} only, not from {ref}")
    if sha != tip:
        problems.append("only the latest commit of main is deployed: this commit is not the tip")
    wanted = {"path": _CI_WORKFLOW, "head_sha": sha, "head_branch": "main", "event": "push"}
    evidence = [
        run for run in runs.get("workflow_runs", []) if all(run.get(key) == value for key, value in wanted.items())
    ]
    if not evidence:
        problems.append("no ci run found for this commit: push it to main and let ci finish first")
        return problems
    latest = max(evidence, key=lambda run: run.get("run_number", 0))
    if latest.get("status") != "completed":
        problems.append("the ci run of this commit has not finished yet: wait for it to pass first")
        return problems
    if latest.get("conclusion") != "success":
        problems.append(f"the ci run of this commit did not pass: its result was {latest.get('conclusion')}")
    return problems


def serving(service: dict, *, image: str, repository: str, sha: str) -> list[str]:
    """Decide whether the deploy of this commit is really serving.

    The latest revision must be ready, run this image with this engine
    version, and take all the traffic (R7). A description that carries
    none of that fails; its values are never echoed (R12).

    Args:
        service: ``gcloud run services describe --format=json`` output.
        image: The image the deploy pushed.
        repository: The engine repository the deploy set.
        sha: The engine commit the deploy set.

    Returns:
        The problems found; empty when the new version is serving.
    """
    problems: list[str] = []
    template = (service.get("spec") or {}).get("template") or {}
    container = ((template.get("spec") or {}).get("containers") or [{}])[0]
    # Secret references carry no "value", so it is read with get.
    env = {entry.get("name"): entry.get("value") for entry in container.get("env") or []}
    if container.get("image") != image:
        problems.append("the latest revision does not run the deployed image")
    if env.get("DC_ENGINE_SHA") != sha:
        problems.append("the latest revision does not carry the deployed DC_ENGINE_SHA")
    if env.get("DC_ENGINE_REPOSITORY") != repository:
        problems.append("the latest revision does not carry the deployed DC_ENGINE_REPOSITORY")
    status = service.get("status") or {}
    ready = status.get("latestReadyRevisionName")
    created = status.get("latestCreatedRevisionName")
    if not ready or ready != created:
        problems.append(f"the latest revision is not ready: ready is {ready!r}, created is {created!r}")
    # A traffic entry per tag shares one revision, so the revision's
    # whole share counts, not one entry's.
    traffic = status.get("traffic") or []
    share = sum(entry.get("percent", 0) for entry in traffic if entry.get("revisionName") == created)
    if share != 100:
        problems.append(f"the latest revision takes {share}% of the traffic, not 100%")
    return problems


def rejects_unsigned(
    url: str,
    *,
    attempts: int = 6,
    delay: float = 5.0,
    timeout: float = 5.0,
    sleep: Callable[[float], None] | None = None,
) -> list[str]:
    """Decide whether the live webhook still rejects an unsigned request.

    An unsigned ``POST /webhook`` must be answered ``401``: that is the
    signature gate proving the new container is reachable (R8; Cloud Run
    intercepts ``/healthz``). Anything else, or no answer, fails after a
    bounded number of tries (R8, R13).

    Args:
        url: The webhook URL of the live service.
        attempts: How many tries at most.
        delay: Seconds between tries.
        timeout: Seconds each request may take.
        sleep: Pauses between tries; ``time.sleep`` when omitted.

    Returns:
        The problems found; empty when the gate answers ``401``.
    """
    sleep = sleep or time.sleep
    problem = ""
    for attempt in range(1, attempts + 1):
        if attempt > 1:
            sleep(delay)
        request = urllib.request.Request(url, data=b"{}", method="POST", headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                status = response.status
        except urllib.error.HTTPError as error:
            status = error.code
        except (OSError, http.client.HTTPException):
            status = None
        if status == 401:
            return []
        # The answer's body is never read out: the service's responses
        # are not for the run log.
        problem = (
            f"the service answered {status} to an unsigned POST /webhook, expected 401"
            if status is not None
            else "the service gave no answer to an unsigned POST /webhook"
        )
    return [problem]


def _read_document() -> dict | None:
    """Read the JSON document piped in on standard input.

    Returns:
        The parsed JSON object, or ``None`` when there is none to read. The
        raw input is never echoed (R12).
    """
    try:
        document = json.load(sys.stdin)
    except ValueError:
        return None
    return document if isinstance(document, dict) else None


def main(argv: list[str] | None = None) -> int:
    """Run one check from the command line.

    Args:
        argv: Command-line arguments (defaults to ``sys.argv[1:]``).

    Returns:
        0 when the check passes, 1 otherwise, with the problems on
        standard error.
    """
    parser = argparse.ArgumentParser(description="The deploy button's checks (DC-50).")
    subparsers = parser.add_subparsers(dest="check", required=True)

    may = subparsers.add_parser("may-deploy", help="whether this commit may be deployed")
    may.add_argument("--ref", required=True)
    may.add_argument("--sha", required=True)
    may.add_argument("--tip", required=True)

    serving_parser = subparsers.add_parser("serving", help="whether the deployed version is serving")
    serving_parser.add_argument("--image", required=True)
    serving_parser.add_argument("--repository", required=True)
    serving_parser.add_argument("--sha", required=True)

    unsigned = subparsers.add_parser("rejects-unsigned", help="whether the live webhook rejects an unsigned request")
    unsigned.add_argument("--url", required=True)

    arguments = parser.parse_args(argv)
    document = None
    if arguments.check != "rejects-unsigned":
        document = _read_document()
        if document is None:
            print("could not read the input: the lookup before this check may have failed", file=sys.stderr)
            return 1
    if arguments.check == "may-deploy":
        passed = "ok: this is the tip of main and its ci run passed"
        problems = may_deploy(document, ref=arguments.ref, sha=arguments.sha, tip=arguments.tip)
    elif arguments.check == "serving":
        passed = "ok: the new version is ready and takes all the traffic"
        problems = serving(
            document, image=arguments.image, repository=arguments.repository, sha=arguments.sha
        )
    else:
        passed = "ok: the live webhook answers 401 to an unsigned request"
        problems = rejects_unsigned(arguments.url)
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    print(passed)
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""L1 suite: the three checks behind the deploy button (DC-50).

``scripts/deploy_checks.py`` decides whether a commit may be deployed, whether
the new revision is really serving, and whether the live webhook still rejects
an unsigned request. The last one is also run against the real receiver server,
so the check and the service cannot disagree. Traces to R2, R3, R7, R8 and R12
in ``.requirements/20261231T124306Z_one_button_deploy/REQUIREMENTS.md``.
"""

from __future__ import annotations

import http.server
import importlib.util
import io
import json
import socket
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = _ROOT / "scripts" / "deploy_checks.py"

sys.path.insert(0, str(_ROOT / "app" / "receiver"))


def _load() -> ModuleType:
    """Load the script by path, the way every suite in this repo does.

    Returns:
        The loaded module.
    """
    spec = importlib.util.spec_from_file_location("deploy_checks_under_test", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


CHECKS = _load()

SHA = "a" * 40
OLDER = "b" * 40
MAIN = "refs/heads/main"
REPOSITORY = "orrial/design_compare"
IMAGE = f"europe-west1-docker.pkg.dev/p/r/receiver:{SHA}"
NEW = "receiver-00002-new"
OLD = "receiver-00001-old"
SECRET = "s3cr3t-value-that-must-never-be-printed"


def _run(**changes: Any) -> dict[str, Any]:
    """Build one ``ci`` workflow run as GitHub reports it.

    Args:
        **changes: Fields that differ from a successful run of the commit on
            ``main``.

    Returns:
        The run object.
    """
    run = {
        "path": ".github/workflows/ci.yml",
        "head_sha": SHA,
        "head_branch": "main",
        "event": "push",
        "status": "completed",
        "conclusion": "success",
        "run_number": 10,
    }
    run.update(changes)
    return run


def _may_deploy(*runs: dict[str, Any], ref: str = MAIN, sha: str = SHA, tip: str = SHA) -> list[str]:
    """Ask whether a commit may be deployed.

    Args:
        *runs: The workflow runs GitHub lists for the commit.
        ref: The ref the deploy was started on.
        sha: The commit the deploy would ship.
        tip: The newest commit of ``main``.

    Returns:
        The problems found.
    """
    return CHECKS.may_deploy({"workflow_runs": list(runs)}, ref=ref, sha=sha, tip=tip)


def test_may_deploy_the_tested_tip_of_main_has_no_problem() -> None:
    """The one accepted case."""
    assert _may_deploy(_run()) == []


@pytest.mark.parametrize("ref", ["refs/heads/feature", "refs/tags/v0.1.0", "refs/heads/main2", "main", ""])
def test_may_deploy_another_ref_is_refused(ref: str) -> None:
    """Only ``main`` is deployed (R2)."""
    (problem,) = _may_deploy(_run(), ref=ref)
    assert "main" in problem


def test_may_deploy_an_older_commit_of_main_is_refused() -> None:
    """A re-run of an old run would put old code back into service (R2)."""
    (problem,) = _may_deploy(_run(head_sha=OLDER), sha=OLDER, tip=SHA)
    assert "latest commit" in problem


def test_may_deploy_a_commit_with_no_test_run_is_refused() -> None:
    """No result is not a pass (R3)."""
    (problem,) = _may_deploy()
    assert "no ci run" in problem


@pytest.mark.parametrize(
    "foreign",
    [
        {"head_sha": OLDER},
        {"head_branch": "feature"},
        {"head_branch": "v0.1.0"},
        {"event": "pull_request"},
        {"path": ".github/workflows/dev-campaign.yml"},
    ],
    ids=["other-commit", "other-branch", "tag-run", "pull-request-run", "other-workflow"],
)
def test_may_deploy_a_success_from_another_run_does_not_count(foreign: dict[str, str]) -> None:
    """Only the push run of this commit on ``main`` is evidence (R3)."""
    (problem,) = _may_deploy(_run(**foreign))
    assert "no ci run" in problem


@pytest.mark.parametrize("status", ["queued", "in_progress", "waiting", "requested", "pending"])
def test_may_deploy_while_the_tests_run_is_refused(status: str) -> None:
    """An unfinished run is not a pass (R3)."""
    (problem,) = _may_deploy(_run(status=status, conclusion=None))
    assert "not finished" in problem


@pytest.mark.parametrize(
    "conclusion",
    ["failure", "cancelled", "skipped", "neutral", "timed_out", "action_required", "stale", "startup_failure", None],
)
def test_may_deploy_an_unsuccessful_test_run_is_refused_naming_the_result(conclusion: str | None) -> None:
    """Only success passes, and the operator is told what happened (R3)."""
    (problem,) = _may_deploy(_run(conclusion=conclusion))
    assert "did not pass" in problem
    assert str(conclusion) in problem


def test_may_deploy_the_newest_run_decides() -> None:
    """An old success does not outvote a newer failure, whatever the listing order (R3)."""
    good = _run(run_number=10)
    bad = _run(run_number=11, conclusion="failure")
    assert _may_deploy(good, bad) != []
    assert _may_deploy(bad, good) != []
    assert _may_deploy(_run(run_number=12), bad) == []


def _service(
    *,
    image: str = IMAGE,
    sha: str = SHA,
    repository: str = REPOSITORY,
    created: str = NEW,
    ready: str | None = NEW,
    traffic: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build a Cloud Run service description as ``gcloud`` prints it.

    Args:
        image: The image of the latest revision.
        sha: Its ``DC_ENGINE_SHA``.
        repository: Its ``DC_ENGINE_REPOSITORY``.
        created: The latest created revision.
        ready: The latest ready revision.
        traffic: The traffic entries; all of it on the new revision when omitted.

    Returns:
        The service object, with a secret-looking setting that must stay private.
    """
    env = [
        {"name": "DC_ENGINE_REPOSITORY", "value": repository},
        {"name": "DC_ENGINE_SHA", "value": sha},
        {"name": "DC_PRIVATE_KEY", "value": SECRET},
        {"name": "DC_WEBHOOK_SECRET", "valueFrom": {"secretKeyRef": {"name": "dc-webhook-secret", "key": "latest"}}},
    ]
    status: dict[str, Any] = {
        "latestCreatedRevisionName": created,
        "traffic": [{"revisionName": NEW, "percent": 100, "latestRevision": True}] if traffic is None else traffic,
    }
    if ready is not None:
        status["latestReadyRevisionName"] = ready
    return {"spec": {"template": {"spec": {"containers": [{"image": image, "env": env}]}}}, "status": status}


def _serving(service: dict[str, Any]) -> list[str]:
    """Ask whether the deploy of this commit is serving.

    Args:
        service: The service description.

    Returns:
        The problems found.
    """
    return CHECKS.serving(service, image=IMAGE, repository=REPOSITORY, sha=SHA)


def test_serving_the_new_revision_with_all_traffic_has_no_problem() -> None:
    """The accepted case (R7)."""
    assert _serving(_service()) == []


def test_serving_tagged_entries_of_the_new_revision_add_up() -> None:
    """A tag adds a second traffic entry; the revision's whole share counts (R7)."""
    traffic = [
        {"revisionName": NEW, "percent": 60},
        {"revisionName": NEW, "percent": 40, "tag": "blue"},
        {"revisionName": OLD, "tag": "previous"},
    ]
    assert _serving(_service(traffic=traffic)) == []


@pytest.mark.parametrize(
    ("changes", "named"),
    [
        ({"image": "europe-west1-docker.pkg.dev/p/r/receiver:v10"}, "image"),
        ({"sha": OLDER}, "DC_ENGINE_SHA"),
        ({"repository": "someone/else"}, "DC_ENGINE_REPOSITORY"),
        ({"ready": OLD}, "not ready"),
        ({"ready": None}, "not ready"),
        ({"traffic": [{"revisionName": OLD, "percent": 100}]}, "0%"),
        ({"traffic": [{"revisionName": NEW, "percent": 90}, {"revisionName": OLD, "percent": 10}]}, "90%"),
        ({"traffic": []}, "0%"),
    ],
    ids=["old-image", "old-engine", "other-repository", "not-ready", "never-ready", "traffic-pinned", "split", "none"],
)
def test_serving_anything_less_is_refused_naming_the_fault(changes: dict[str, Any], named: str) -> None:
    """Each way a deploy can look done and not be (R7)."""
    problems = _serving(_service(**changes))
    assert any(named in problem for problem in problems), problems


def test_serving_an_empty_description_is_refused() -> None:
    """A description with nothing in it must not read as healthy (R7)."""
    assert _serving({}) != []


class _Scripted(http.server.ThreadingHTTPServer):
    """A loopback server answering POSTs with a scripted list of status codes."""

    def __init__(self, statuses: list[int]) -> None:
        """Bind on an ephemeral port.

        Args:
            statuses: The codes to answer, in order; the last one repeats.
        """
        self.statuses = list(statuses)
        self.requests: list[tuple[str, str, dict[str, str], bytes]] = []
        super().__init__(("127.0.0.1", 0), _ScriptedHandler)


class _ScriptedHandler(http.server.BaseHTTPRequestHandler):
    """Answer one scripted status and record the request."""

    def do_POST(self) -> None:  # noqa: N802 - the base class's spelling
        """Record the delivery and answer the next code."""
        server: Any = self.server
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        headers = {name.lower(): value for name, value in self.headers.items()}
        server.requests.append((self.command, self.path, headers, body))
        status = server.statuses.pop(0) if len(server.statuses) > 1 else server.statuses[0]
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        """Keep the test output quiet."""


@contextmanager
def _serve(server: http.server.HTTPServer) -> Iterator[str]:
    """Serve on a background thread.

    Args:
        server: A bound server.

    Yields:
        The webhook URL.
    """
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/webhook"
    finally:
        server.shutdown()
        server.server_close()


def test_rejects_unsigned_a_401_passes_at_once_with_an_unsigned_post() -> None:
    """The request carries no signature, and one good answer is enough (R8)."""
    naps: list[float] = []
    server = _Scripted([401])
    with _serve(server) as url:
        assert CHECKS.rejects_unsigned(url, sleep=naps.append) == []
    ((method, path, headers, body),) = server.requests
    assert (method, path, body) == ("POST", "/webhook", b"{}")
    assert "x-hub-signature-256" not in headers
    assert naps == []


@pytest.mark.parametrize("status", [200, 403, 404, 500])
def test_rejects_unsigned_any_other_answer_fails_after_bounded_tries(status: int) -> None:
    """A service that accepts, hides or breaks on the request fails the run (R8)."""
    naps: list[float] = []
    server = _Scripted([status])
    with _serve(server) as url:
        (problem,) = CHECKS.rejects_unsigned(url, attempts=3, delay=2.0, sleep=naps.append)
    assert str(status) in problem
    assert len(server.requests) == 3
    assert naps == [2.0, 2.0]


def test_rejects_unsigned_a_late_401_passes() -> None:
    """A new revision may take a moment to be reachable (R8)."""
    server = _Scripted([404, 404, 401])
    with _serve(server) as url:
        assert CHECKS.rejects_unsigned(url, sleep=lambda _: None) == []
    assert len(server.requests) == 3


def test_rejects_unsigned_no_answer_fails() -> None:
    """Nothing listening is a failure, not a crash (R8)."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    (problem,) = CHECKS.rejects_unsigned(f"http://127.0.0.1:{port}/webhook", attempts=2, sleep=lambda _: None)
    assert "no answer" in problem


def test_rejects_unsigned_a_server_that_never_answers_fails() -> None:
    """A connection that is accepted and then stalls is a failed attempt, not a hang (R8)."""

    class Stalled(http.server.BaseHTTPRequestHandler):
        """Answer 401, but only after the check must have given up."""

        def do_POST(self) -> None:  # noqa: N802 - the base class's spelling
            """Read the body, wait, then answer a socket nobody reads."""
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            time.sleep(1.0)
            try:
                self.send_response(401)
                self.end_headers()
            except OSError:
                pass

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            """Keep the test output quiet."""

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Stalled)
    with _serve(server) as url:
        (problem,) = CHECKS.rejects_unsigned(url, attempts=2, timeout=0.2, sleep=lambda _: None)
    assert "no answer" in problem


def test_rejects_unsigned_the_real_receiver_passes() -> None:
    """The check and the service agree: the real edge answers 401 (R8)."""
    import main as receiver_main
    import settings

    config = settings.load(
        {
            "DC_APP_ID": "Iv1test",
            "DC_WEBHOOK_SECRET": "test-secret",
            "DC_PRIVATE_KEY": "unused: an unsigned delivery never mints a token",
            "DC_ENGINE_REPOSITORY": REPOSITORY,
            "DC_ENGINE_SHA": SHA,
            "DC_APP_BOT_LOGIN": "app[bot]",
        }
    )
    edge = receiver_main.make_edge(receiver_main.build_receiver(config))
    with _serve(http.server.ThreadingHTTPServer(("127.0.0.1", 0), edge)) as url:
        assert CHECKS.rejects_unsigned(url, sleep=lambda _: None) == []


def _main(argv: list[str], stdin: str, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> tuple[int, str]:
    """Run the command line with a given standard input.

    Args:
        argv: The arguments.
        stdin: What the workflow would pipe in.
        capsys: Captures the output.
        monkeypatch: Replaces standard input.

    Returns:
        The exit code and everything printed.
    """
    monkeypatch.setattr(sys, "stdin", io.StringIO(stdin))
    code = CHECKS.main(argv)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


_MAY = ["may-deploy", "--ref", MAIN, "--sha", SHA, "--tip", SHA]
_SERVING = ["serving", "--image", IMAGE, "--repository", REPOSITORY, "--sha", SHA]


@pytest.mark.parametrize(
    ("argv", "document", "expected"),
    [
        (_MAY, {"workflow_runs": [_run()]}, 0),
        (_MAY, {"workflow_runs": [_run(conclusion="failure")]}, 1),
        (_SERVING, _service(), 0),
        (_SERVING, _service(sha=OLDER), 1),
    ],
    ids=["may-deploy-yes", "may-deploy-no", "serving-yes", "serving-no"],
)
def test_the_command_exit_code_follows_the_check(
    argv: list[str],
    document: dict[str, Any],
    expected: int,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The workflow step goes red exactly when the check finds a problem."""
    code, output = _main(argv, json.dumps(document), capsys, monkeypatch)
    assert code == expected
    assert output.strip()


@pytest.mark.parametrize("argv", [_MAY, _SERVING], ids=["may-deploy", "serving"])
@pytest.mark.parametrize("stdin", ["", "not json " + SECRET, "[]", "null"], ids=["empty", "text", "list", "null"])
def test_the_command_fails_on_unreadable_input_without_echoing_it(
    argv: list[str], stdin: str, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed lookup upstream is a red step, and its output is not reprinted (R12)."""
    code, output = _main(argv, stdin, capsys, monkeypatch)
    assert code == 1
    assert "could not read the input" in output
    assert SECRET not in output


def test_the_command_never_prints_a_setting_value(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Run logs are public: a failed check names the fault, never the value (R12)."""
    service = _service(sha=SECRET, repository=SECRET, image=SECRET, traffic=[])
    code, output = _main(_SERVING, json.dumps(service), capsys, monkeypatch)
    assert code == 1
    assert SECRET not in output


def test_the_rejects_unsigned_command_exit_code_follows_the_answer(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The third subcommand is wired to its check."""
    monkeypatch.setattr(CHECKS.time, "sleep", lambda _: None)
    for status, expected in ((401, 0), (200, 1)):
        with _serve(_Scripted([status])) as url:
            code, _ = _main(["rejects-unsigned", "--url", url], "", capsys, monkeypatch)
        assert code == expected

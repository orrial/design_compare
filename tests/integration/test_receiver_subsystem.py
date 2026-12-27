"""L3 subsystem tests: the receiver against a fake GitHub API (DC-24).

The real receiver server runs over loopback HTTP and talks to a fake
GitHub API — an in-process HTTP server implementing the documented
endpoint subset, recording every request. Deliveries are the
documented payload fixtures (owner decision: no recordings exist yet;
DC-33 swaps in real ones). The matrix covers the R1–R9 acceptance
rows in
``.requirements/20261129T220531Z_m7b_receiver/REQUIREMENTS.md``,
including redeliveries, the two-instance redeploy, and the R-H8 write
sweep over every case.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import http.server
import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_RECEIVER = _ROOT / "app" / "receiver"
_FIXTURES = _ROOT / "tests" / "fixtures" / "webhooks"

sys.path.insert(0, str(_RECEIVER))
sys.path.insert(0, str(_ROOT / "tests"))

import contract  # noqa: E402 - the receiver's own layout
import settings as config_module  # noqa: E402
import bundle_generator as BUNDLES  # noqa: E402 - tests/ is on the path

from cryptography.hazmat.primitives.serialization import Encoding  # noqa: E402
from cryptography.hazmat.primitives.serialization import NoEncryption  # noqa: E402
from cryptography.hazmat.primitives.serialization import PrivateFormat  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402

WEBHOOK_SECRET = b"test-webhook-secret"
APP_ID = "Iv1builder123456"
BOT_LOGIN = "orrial-design-compare[bot]"

# A real RSA key pair: the receiver mints a real app JWT for every
# delivery, and the fake accepts any signed token for minting.
_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PRIVATE_KEY_PEM = _KEY.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())

_INSTALLATION = "12"
_REPOSITORY = "orrial/project"
_PULL_REQUEST = 7
_HEAD = "a" * 40


def _zip(files: dict[str, bytes]) -> bytes:
    """Build an in-memory zip archive with named files.

    Args:
        files: Mapping of file name to content bytes.

    Returns:
        The zip archive's bytes.
    """
    import io
    import zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def _fixture(name: str) -> dict:
    """Load a documented payload fixture.

    Args:
        name: The fixture file's name.

    Returns:
        The parsed payload; tests mutate copies, never the file.
    """
    return json.loads((_FIXTURES / name).read_text(encoding="utf-8"))


class FakeGitHub:
    """A fake GitHub API: the documented endpoint subset, with request recording.

    State lives in plain dicts (repositories, branches, contents, pull
    requests, workflow runs, artifacts, issue comments); every request
    is appended to ``calls`` as ``(method, path, authorization, body)``
    so tests assert on what the receiver actually asked for.
    """

    def __init__(self) -> None:
        """Start with the shared fixture world: one repo, its default branch, one PR."""
        self.repositories: dict[str, dict] = {
            _REPOSITORY: {"default_branch": "main", "full_name": _REPOSITORY},
            "orrial/second": {"default_branch": "trunk", "full_name": "orrial/second"},
        }
        self.branches: dict[tuple[str, str], str] = {(_REPOSITORY, "main"): "c" * 40, ("orrial/second", "trunk"): "c" * 40}
        self.contents: dict[tuple[str, str, str], bytes] = {}
        self.pulls: dict[int, dict] = {}
        self.next_pull = 1
        self.runs: dict[int, dict] = {}
        self.next_run = 100
        self.artifacts: dict[int, dict[int, dict]] = {}
        self.zip_blobs: dict[int, bytes] = {}
        self.next_artifact = 1
        self.comments: dict[int, list[dict]] = {}
        self.next_comment = 1
        self.tokens_issued: list[tuple[str, str]] = []
        self.dispatches: list[dict] = []
        self.fail_dispatch = False
        self.fail_artifact_download = False
        self.calls: list[tuple[str, str, str, bytes]] = []
        # Tree state: (repo, sha) -> list of file paths.
        self.trees: dict[tuple[str, str], list[str]] = {}
        # SHAs for which the tree response reports truncated: true.
        self.truncated_shas: set[tuple[str, str]] = set()

    def open_pull_for(self, repo: str, branch: str) -> int | None:
        """Find an open pull request whose head is the given branch.

        Args:
            repo: The repository as ``owner/repo``.
            branch: The head branch's name.

        Returns:
            The pull request number, or ``None``.
        """
        for number, pull in self.pulls.items():
            if pull["repo"] == repo and pull["head"] == branch and pull["state"] == "open":
                return number
        return None

    def default_comment_id(self, pr: int) -> int | None:
        """The id of the PR's first comment, for update assertions.

        Args:
            pr: The pull request number.

        Returns:
            The comment id, or ``None``.
        """
        listed = self.comments.get(pr) or []
        return listed[0]["id"] if listed else None

    # -- HTTP surface -------------------------------------------------

    def _handle(self, method: str, path: str, query: dict, auth: str, body: bytes) -> tuple[int, Any]:
        """Serve one request against the state dicts.

        Args:
            method: The HTTP method.
            path: The URL path, without the query.
            query: The parsed query parameters.
            auth: The Authorization header value.
            body: The raw request body.

        Returns:
            The ``(status, json_or_bytes)`` response; a 302's payload
            is ``{"location": ...}``.
        """
        self.calls.append((method, path, auth, body))
        parts = [p for p in path.split("/") if p]

        # The redirect target of an artifact download: raw zip bytes.
        if method == "GET" and parts[:1] == ["artifact-bytes"]:
            return 200, self.zip_blobs.get(int(parts[1]), b"")

        # App authentication and installation tokens.
        if method == "POST" and len(parts) == 4 and parts[:2] == ["app", "installations"]:
            installation = parts[3]
            if not auth.startswith("Bearer "):
                return 401, {"message": "Bad credentials"}
            token = f"installation-token-{installation}-{len(self.tokens_issued)}"
            self.tokens_issued.append((installation, token))
            return 201, {"token": token, "expires_at": "2099-01-01T00:00:00Z"}

        # Every installation call must carry a minted installation token.
        if not auth.startswith("Bearer installation-token-"):
            return 401, {"message": "Requires installation token"}

        repo = f"{parts[1]}/{parts[2]}" if len(parts) >= 3 else ""
        rest = parts[3:]

        # Repository metadata.
        if method == "GET" and repo and not rest:
            if repo not in self.repositories:
                return 404, {"message": "Not Found"}
            return 200, dict(self.repositories[repo])

        # Git references.
        if method == "GET" and rest[:3] == ["git", "ref", "heads"] and len(rest) == 4:
            sha = self.branches.get((repo, rest[3]))
            if sha is None:
                return 404, {"message": "Not Found"}
            return 200, {"ref": f"refs/heads/{rest[3]}", "object": {"sha": sha, "type": "commit"}}
        if method == "POST" and rest[:2] == ["git", "refs"] and len(rest) == 2:
            payload = json.loads(body)
            branch = payload["ref"].rsplit("/", 1)[-1]
            if (repo, branch) in self.branches:
                return 422, {"message": "Reference already exists"}
            self.branches[(repo, branch)] = payload["sha"]
            return 201, {}
        if method == "PATCH" and rest[:3] == ["git", "refs", "heads"] and len(rest) == 4:
            payload = json.loads(body)
            self.branches[(repo, rest[3])] = payload["sha"]
            return 200, {}

        # Contents.
        if method == "GET" and rest[:1] == ["contents"]:
            ref = query.get("ref", [self.repositories[repo]["default_branch"]])[0]
            blob = self.contents.get((repo, ref, urllib.parse.unquote("/".join(rest[1:]))))
            if blob is None:
                return 404, {"message": "Not Found"}
            encoded = base64.b64encode(blob).decode("ascii")
            return 200, {"content": encoded, "path": "/".join(rest[1:]), "sha": hashlib.sha1(blob).hexdigest()}
        if method == "PUT" and rest[:1] == ["contents"]:
            payload = json.loads(body)
            branch = payload.get("branch", self.repositories[repo]["default_branch"])
            self.contents[(repo, branch, "/".join(rest[1:]))] = base64.b64decode(payload["content"])
            return 201, {}

        # Pull requests: one first, then the list filters.
        if method == "GET" and len(rest) == 2 and rest[0] == "pulls" and rest[1].isdigit():
            pull = self.pulls.get(int(rest[1]))
            if pull is None or pull["repo"] != repo:
                return 404, {"message": "Not Found"}
            return 200, {
                "number": int(rest[1]),
                "state": pull["state"],
                "head": {"sha": pull["head_sha"], "ref": pull["head"]},
                "base": {"ref": pull["base"]},
                "title": pull["title"],
            }
        if method == "GET" and rest[:1] == ["pulls"] and len(rest) == 1:
            head_filter = query.get("head", [None])[0]
            if head_filter:
                # GitHub spells the filter ``owner:branch``.
                branch = head_filter.split(":", 1)[-1]
                return 200, [
                    {"number": number, "head": {"ref": pull["head"]}, "state": "open"}
                    for number, pull in sorted(self.pulls.items())
                    if pull["repo"] == repo and pull["head"] == branch and pull["state"] == "open"
                ]
            return 200, [
                {"number": number, "head": {"ref": pull["head"]}, "state": pull["state"]}
                for number, pull in sorted(self.pulls.items())
                if pull["repo"] == repo
            ]
        if method == "POST" and rest[:1] == ["pulls"] and len(rest) == 1:
            payload = json.loads(body)
            number = self.next_pull
            self.next_pull += 1
            self.pulls[number] = {
                "repo": repo,
                "head": payload["head"],
                "base": payload["base"],
                "state": "open",
                "title": payload["title"],
                # The head SHA of a same-repo welcome PR is its branch
                # tip; the fake does not model merge commits.
                "head_sha": self.branches.get((repo, payload["head"]), "f" * 40),
            }
            return 201, {"number": number, "html_url": f"https://github.example/{repo}/pull/{number}"}

        # Actions: runs, dispatches, artifacts.
        if method == "GET" and rest[:2] == ["actions", "runs"] and len(rest) == 2:
            head_sha = query.get("head_sha", [None])[0]
            return 200, {
                "total_count": len(self.runs),
                "workflow_runs": [
                    {"id": run_id, **{k: v for k, v in run.items() if k != "artifacts"}}
                    for run_id, run in sorted(self.runs.items())
                    if head_sha is None or run["head_sha"] == head_sha
                ],
            }
        if method == "POST" and len(rest) == 4 and rest[:2] == ["actions", "workflows"] and rest[3] == "dispatches":
            file_name = rest[2]
            known = {contract.CALLER_PATH.rsplit("/", 1)[-1]}
            if file_name not in known or self.fail_dispatch:
                return 404, {"message": "Not Found"}
            payload = json.loads(body)
            run_id = self.next_run
            self.next_run += 1
            self.runs[run_id] = {
                "path": contract.CALLER_PATH,
                # MODELLING CHOICE (DC-26 settles the live value): the
                # fake records the run's head_sha as the PR head the
                # dispatch carried; live GitHub may record the
                # dispatched ref's (default-branch) tip instead, which
                # would change what the staleness gate and the skip
                # filter see. The verdict flow therefore judges
                # staleness by the resolution source's head SHA, not
                # this field.
                "head_sha": payload["inputs"]["pull_request_head_sha"],
                "conclusion": None,
                "run_attempt": 1,
                "html_url": f"https://github.example/{repo}/actions/runs/{run_id}",
                "name": f"design-compare PR {payload['inputs']['pull_request_number']} at {payload['inputs']['pull_request_head_sha']}",
            }
            self.dispatches.append({"run_id": run_id, **payload, "workflow_file": file_name})
            return 200, {}
        if method == "GET" and len(rest) == 4 and rest[:2] == ["actions", "runs"] and rest[3] == "artifacts":
            run_id = int(rest[2])
            artifacts = (self.runs.get(run_id) or {}).get("artifacts", {})
            return 200, {
                "total_count": len(artifacts),
                "artifacts": [
                    {
                        "id": artifact_id,
                        "name": artifact["name"],
                        "size_in_bytes": len(artifact["zip"]),
                        "expired": False,
                    }
                    for artifact_id, artifact in sorted(artifacts.items())
                ],
            }
        if method == "GET" and len(rest) == 4 and rest[:2] == ["actions", "artifacts"] and rest[3] == "zip":
            artifact_id = int(rest[2])
            if artifact_id not in self.zip_blobs:
                return 404, {"message": "Not Found"}
            if self.fail_artifact_download:
                return 500, {"message": "download failed"}
            return 302, {"location": f"/artifact-bytes/{artifact_id}"}

        # Issue comments (a PR conversation is an issue).
        if method == "GET" and len(rest) == 3 and rest[0] == "issues" and rest[2] == "comments":
            pr = int(rest[1])
            page = int(query.get("page", ["1"])[0])
            per_page = int(query.get("per_page", ["30"])[0])
            listed = self.comments.get(pr, [])
            start = (page - 1) * per_page
            return 200, listed[start : start + per_page]
        if method == "POST" and len(rest) == 3 and rest[0] == "issues" and rest[2] == "comments":
            pr = int(rest[1])
            payload = json.loads(body)
            comment_id = self.next_comment
            self.next_comment += 1
            self.comments.setdefault(pr, []).append(
                {"id": comment_id, "body": payload["body"], "user": {"login": BOT_LOGIN, "type": "Bot"}}
            )
            return 201, {"id": comment_id}
        if method == "PATCH" and len(rest) == 3 and rest[:2] == ["issues", "comments"]:
            comment_id = int(rest[2])
            payload = json.loads(body)
            for listed in self.comments.values():
                for comment in listed:
                    if comment["id"] == comment_id:
                        comment["body"] = payload["body"]
                        return 200, {"id": comment_id}
            return 404, {"message": "Not Found"}

        # Git tree (recursive).
        if method == "GET" and rest[:2] == ["git", "trees"] and len(rest) == 3:
            sha = rest[2]
            paths = self.trees.get((repo, sha))
            if paths is None:
                return 404, {"message": "Not Found"}
            truncated = (repo, sha) in self.truncated_shas
            return 200, {
                "sha": sha,
                "truncated": truncated,
                "tree": [{"path": p, "type": "blob", "sha": "0" * 40} for p in paths],
            }

        return 404, {"message": f"unhandled {method} {path}"}


class _FakeHandler(http.server.BaseHTTPRequestHandler):
    """Serve ``FakeGitHub`` state over real loopback HTTP."""

    server: "FakeServer"

    def do_GET(self) -> None:  # noqa: N802 - the base class's spelling
        """Serve a GET."""
        self._serve("GET")

    def do_POST(self) -> None:  # noqa: N802
        """Serve a POST."""
        self._serve("POST")

    def do_PUT(self) -> None:  # noqa: N802
        """Serve a PUT."""
        self._serve("PUT")

    def do_PATCH(self) -> None:  # noqa: N802
        """Serve a PATCH."""
        self._serve("PATCH")

    def _serve(self, method: str) -> None:
        """Run one request through the fake's handler and answer.

        Args:
            method: The HTTP method.
        """
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length else b""
        parsed = urllib.parse.urlsplit(self.path)
        query = urllib.parse.parse_qs(parsed.query)
        status, payload = self.server.github._handle(  # noqa: SLF001 - the test's own fake
            method, parsed.path, query, self.headers.get("Authorization", ""), body
        )
        data = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
        self.send_response(status)
        if status == 302:
            self.send_header("Location", payload["location"])
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        """Stay quiet: the fake's recording is the test's evidence."""
        return None


class FakeServer(http.server.ThreadingHTTPServer):
    """The fake GitHub's HTTP server, holding the state object."""

    def __init__(self, github: FakeGitHub) -> None:
        """Bind on an ephemeral loopback port.

        Args:
            github: The state object to serve.
        """
        self.github = github
        super().__init__(("127.0.0.1", 0), _FakeHandler)

    @property
    def base_url(self) -> str:
        """The server's base URL for client configuration."""
        return f"http://127.0.0.1:{self.server_address[1]}"


class ReceiverServer(http.server.ThreadingHTTPServer):
    """The real receiver's HTTP server (main.make_edge) on an ephemeral port."""

    def __init__(self, receiver: Any) -> None:
        """Bind on an ephemeral loopback port.

        Args:
            receiver: The receiver application object.
        """
        import main as main_module

        super().__init__(("127.0.0.1", 0), main_module.make_edge(receiver))

    @property
    def base_url(self) -> str:
        """The server's base URL."""
        return f"http://127.0.0.1:{self.server_address[1]}"


def _signed_delivery(
    base_url: str,
    event: str,
    payload: dict,
    *,
    signature: str | None = None,
) -> tuple[int, str]:
    """Deliver a payload to the receiver with a correct HMAC signature.

    Args:
        base_url: The receiver's base URL.
        event: The ``x-github-event`` header value.
        payload: The payload dict, serialized as the body.
        signature: Overrides the signature header; ``None`` sends the
            correct one.

    Returns:
        The ``(status, body)`` of the receiver's response.
    """
    body = json.dumps(payload).encode("utf-8")
    if signature is None:
        digest = hmac.new(WEBHOOK_SECRET, body, hashlib.sha256).hexdigest()
        signature = "sha256=" + digest
    request = urllib.request.Request(
        base_url + "/webhook",
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "x-github-event": event,
            "x-hub-signature-256": signature,
            "x-github-delivery": "delivery-1",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8")


@pytest.fixture()
def world():
    """Start a fresh fake GitHub and a real receiver against it.

    Yields:
        A namespace with the fake state, both servers' URLs, and the
        delivery helper bound to the receiver.
    """
    import main as main_module  # the receiver's own main

    github = FakeGitHub()
    fake = FakeServer(github)
    threading.Thread(target=fake.serve_forever, daemon=True).start()
    config = config_module.Config(
        app_id=APP_ID,
        webhook_secret=WEBHOOK_SECRET,
        private_key=PRIVATE_KEY_PEM,
        engine_repository="orrial/design_compare",
        engine_sha="b" * 40,
        app_bot_login=BOT_LOGIN,
        api_base_url=fake.base_url,
        port=0,
    )
    receiver = main_module.build_receiver(config)
    server = ReceiverServer(receiver)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    class World:
        """The test's handle on both servers."""

        def __init__(self) -> None:
            """Store the servers and the fake."""
            self.github = github
            self.fake_url = fake.base_url
            self.receiver_url = server.base_url

        def deliver(self, event: str, payload: dict, **kwargs: Any) -> tuple[int, str]:
            """Deliver a payload to the receiver."""
            return _signed_delivery(self.receiver_url, event, payload, **kwargs)

    try:
        yield World()
    finally:
        server.shutdown()
        fake.shutdown()
        server.server_close()
        fake.server_close()


# -- The receiver's HTTP edge (R1, R2, R9) ---------------------------------


def test_a_correctly_signed_delivery_is_processed(world) -> None:
    """A valid signature passes the gate and drives its flow (which calls the API)."""
    status, _ = world.deliver("ping", {"zen": "Keep it simple."})
    assert status == 200


def test_a_wrong_signature_gets_401_and_no_api_call(world) -> None:
    """A tampered body's signature fails: 401, and the fake records no request."""
    status, _ = world.deliver("ping", {"zen": "Keep it simple."}, signature="sha256=" + "0" * 64)
    assert status == 401
    assert world.github.calls == []


def test_a_missing_signature_gets_401_and_no_api_call(world) -> None:
    """No signature header is a 401 with no processing."""
    import urllib.request

    request = urllib.request.Request(
        world.receiver_url + "/webhook",
        data=b"{}",
        method="POST",
        headers={"x-github-event": "ping"},
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            status = response.status
    except urllib.error.HTTPError as error:
        status = error.code
    assert status == 401
    assert world.github.calls == []


@pytest.mark.parametrize(
    ("event", "payload"),
    [
        ("installation", {"action": "deleted"}),
        ("pull_request", {"action": "closed"}),
        ("workflow_run", {"action": "requested"}),
        ("push", {}),
    ],
)
def test_an_ignored_event_answers_2xx_and_makes_no_api_call(world, event: str, payload: dict) -> None:
    """Events and actions outside the routing table are dropped before any API call."""
    status, _ = world.deliver(event, payload)
    assert 200 <= status < 300
    assert world.github.calls == []


def test_a_health_probe_answers_200(world) -> None:
    """GET /healthz answers 200 for deploy probes."""
    with urllib.request.urlopen(world.receiver_url + "/healthz", timeout=10) as response:
        assert response.status == 200


# -- Shared helpers for the flow matrices ----------------------------------


def _seed_config(world, repo: str = _REPOSITORY, branch: str = "main") -> None:
    """Seed the project config on a default branch (the repo is configured).

    Args:
        world: The test world.
        repo: The repository as ``owner/repo``.
        branch: The branch to seed the config on.
    """
    world.github.contents[(repo, branch, contract.CONFIG_FILENAME)] = b"{}"


def _seed_run(
    world,
    run_id: int,
    *,
    conclusion: str | None,
    head_sha: str = _HEAD,
    path: str | None = None,
    sender: str | None = BOT_LOGIN,
    inputs: dict | None = None,
    artifacts: dict[int, dict] | None = None,
) -> None:
    """Seed one workflow run in the fake, with optional artifacts.

    Args:
        world: The test world.
        run_id: The run's id.
        conclusion: The run's conclusion.
        head_sha: The run's head SHA.
        path: The run's workflow path; defaults to the caller path.
        sender: The delivery's sender login; ``None`` sends no sender.
        inputs: Dispatch inputs surfaced in the payload (the DC-26
            hedge).
        artifacts: Artifact id → ``{"name", "zip"}``; their zip bytes
            also land in the download blob store.
    """
    world.github.runs[run_id] = {
        "path": path or contract.CALLER_PATH,
        "head_sha": head_sha,
        "conclusion": conclusion,
        "run_attempt": 1,
        "html_url": f"https://github.example/{_REPOSITORY}/actions/runs/{run_id}",
        "name": f"design-compare PR {_PULL_REQUEST} at {head_sha}",
        **({"inputs": inputs} if inputs is not None else {}),
        "artifacts": artifacts or {},
    }
    # Zip blobs are keyed by ARTIFACT id, not run id; seeding callers
    # register them explicitly (see _seed_run_with_artifacts).


def _seed_run_with_artifacts(world, run_id: int, **kwargs: Any) -> dict[int, int]:
    """Seed a run with a correlation artifact and a comment artifact.

    Args:
        world: The test world.
        run_id: The run's id.
        **kwargs: Forwarded to ``_seed_run``.

    Returns:
        Mapping of artifact name to artifact id.
    """
    record = {
        "schema_version": 1,
        "installation_id": _INSTALLATION,
        "repository": _REPOSITORY,
        "pull_request_number": str(_PULL_REQUEST),
        "pull_request_head_sha": kwargs.get("head_sha", _HEAD),
        "inputs": {
            "installation_id": _INSTALLATION,
            "repository": _REPOSITORY,
            "pull_request_number": str(_PULL_REQUEST),
            "pull_request_head_sha": kwargs.get("head_sha", _HEAD),
            "project_path": "engine/samples",
        },
        "engine": {"repository": "orrial/design_compare", "sha": "b" * 40},
        "run": {"id": run_id, "attempt": 1},
    }
    comment_text = kwargs.pop(
        "comment",
        "<!-- design-compare verdict: installation=12"
        " repository=orrial/project pull_request=7 -->\ndesign-compare verdict body",
    )
    comment_zip = _zip({contract.COMMENT_FILE: comment_text.encode("utf-8")})
    record_zip = _zip({contract.CORRELATION_FILE: json.dumps(record).encode("utf-8")})
    artifacts = {
        1: {"name": contract.COMMENT_ARTIFACT, "zip": comment_zip},
        2: {"name": contract.CORRELATION_ARTIFACT, "zip": record_zip},
    }
    _seed_run(world, run_id, artifacts=artifacts, **kwargs)
    world.github.zip_blobs[1] = comment_zip
    world.github.zip_blobs[2] = record_zip
    return {artifact["name"]: artifact_id for artifact_id, artifact in artifacts.items()}


def _seed_pull(world, number: int, head_sha: str = _HEAD, repo: str = _REPOSITORY) -> None:
    """Seed one pull request in the fake.

    Args:
        world: The test world.
        number: The pull request number.
        head_sha: The pull request's head SHA.
        repo: The repository as ``owner/repo``.
    """
    world.github.pulls[number] = {
        "repo": repo,
        "head": "feature-branch",
        "base": world.github.repositories[repo]["default_branch"],
        "state": "open",
        "title": "A pull request",
        "head_sha": head_sha,
    }


# -- Flow: the welcome pull request (R-H1, R-H8) ----------------------------


def test_a_welcome_delivery_opens_one_pull_request(world) -> None:
    """A documented installation.created yields exactly one welcome PR with all six files."""
    status, _ = world.deliver("installation", _fixture("installation.created.json"))
    assert status == 200
    number = world.github.open_pull_for(_REPOSITORY, contract.WELCOME_BRANCH)
    assert number is not None
    pull = world.github.pulls[number]
    assert pull["base"] == "main"
    caller = world.github.contents[(_REPOSITORY, contract.WELCOME_BRANCH, contract.CALLER_PATH)]
    assert b"orrial/design_compare/.github/workflows/design-compare.yml@" + b"b" * 40 in caller
    skeleton = world.github.contents[(_REPOSITORY, contract.WELCOME_BRANCH, contract.CONFIG_FILENAME)]
    assert skeleton == (_ROOT / "app" / "templates" / "design-compare.json").read_bytes()
    # DC-46: three design-export scaffold files must also land on the branch.
    templates = _ROOT / "app" / "templates" / "design-export"
    assert world.github.contents[(_REPOSITORY, contract.WELCOME_BRANCH, contract.MAP_PATH)] == (templates / "map.json").read_bytes()
    assert world.github.contents[(_REPOSITORY, contract.WELCOME_BRANCH, contract.ROUTES_PATH)] == (templates / "routes.json").read_bytes()
    assert world.github.contents[(_REPOSITORY, contract.WELCOME_BRANCH, contract.PERSONAS_PATH)] == (templates / "personas.json").read_bytes()
    assert world.github.contents[(_REPOSITORY, contract.WELCOME_BRANCH, contract.SETUP_WORKFLOW_PATH)] == (_ROOT / "app" / "templates" / "design-compare.setup.yml").read_bytes()


def test_the_same_welcome_delivery_again_writes_nothing(world) -> None:
    """Redelivery of installation.created is a no-op: an open PR from the branch exists."""
    world.deliver("installation", _fixture("installation.created.json"))
    before = len(world.github.calls)
    world.deliver("installation", _fixture("installation.created.json"))
    second_calls = world.github.calls[before:]
    repository_writes = [
        c for c in second_calls
        if c[0] in ("PUT", "POST", "PATCH") and not c[1].startswith("/app/installations/")
    ]
    assert repository_writes == []


def test_a_redelivery_after_merge_changes_nothing(world) -> None:
    """With both files on the default branch (welcome PR merged), redelivery is a no-op."""
    world.github.contents[(_REPOSITORY, "main", contract.CALLER_PATH)] = b"caller"
    world.github.contents[(_REPOSITORY, "main", contract.CONFIG_FILENAME)] = b"{}"
    status, _ = world.deliver("installation", _fixture("installation.created.json"))
    assert status == 200
    assert world.github.open_pull_for(_REPOSITORY, contract.WELCOME_BRANCH) is None
    assert not [
        c for c in world.github.calls
        if c[0] in ("PUT", "POST", "PATCH") and not c[1].startswith("/app/installations/")
    ]


def test_a_repo_added_later_gets_its_own_welcome_pr(world) -> None:
    """A repo added to an existing installation gets the same welcome PR."""
    status, _ = world.deliver("installation_repositories", _fixture("installation_repositories.added.json"))
    assert status == 200
    number = world.github.open_pull_for("orrial/second", contract.WELCOME_BRANCH)
    assert number is not None
    assert world.github.pulls[number]["base"] == "trunk"


def test_a_stale_welcome_branch_is_healed_from_the_default_head(world) -> None:
    """A reused welcome branch is refetched from the current default HEAD before use."""
    world.github.branches[(_REPOSITORY, contract.WELCOME_BRANCH)] = "9" * 40
    status, _ = world.deliver("installation", _fixture("installation.created.json"))
    assert status == 200
    assert world.github.branches[(_REPOSITORY, contract.WELCOME_BRANCH)] == "c" * 40
    assert world.github.open_pull_for(_REPOSITORY, contract.WELCOME_BRANCH) is not None


def test_the_default_branch_is_never_written_by_the_welcome_flow(world) -> None:
    """Across the whole welcome flow, no write lands on a default branch (R-H8)."""
    world.deliver("installation", _fixture("installation.created.json"))
    world.deliver("installation_repositories", _fixture("installation_repositories.added.json"))
    _allowed_workflow_names = {
        contract.CALLER_PATH.rsplit("/", 1)[-1],
        contract.SETUP_WORKFLOW_PATH.rsplit("/", 1)[-1],
    }
    for method, path, _auth, _body in world.github.calls:
        if method in ("PUT", "PATCH", "DELETE"):
            assert ".github/workflows/" not in path or any(n in path for n in _allowed_workflow_names)
    # No default-branch file keys were created.
    written_branches = {branch for (_repo, branch, _path) in world.github.contents}
    assert written_branches <= {contract.WELCOME_BRANCH}


def _export(*titles: str, states: str | None = None) -> bytes:
    """Build a bundled export whose gallery labels differ from its page titles.

    Args:
        *titles: The page titles, in page order.
        states: The text of a hand-added ``const STATES =`` block, if any.

    Returns:
        The export's bytes.
    """
    pages = [BUNDLES.PageSpec(title=title, label=f"Label {n}", screen="s") for n, title in enumerate(titles)]
    html = BUNDLES.build_bundle(pages=pages)
    if states is not None:
        block = f'<script type="text/x-dc">const STATES = {states};</script>\n</body>'
        html = html.replace("</body>\n</html>", f"{block}\n</html>")
    return html.encode("utf-8")


def _welcome_with(world, files: dict[str, bytes]) -> tuple[list[str], list[str], list[str]]:
    """Run the welcome flow over a default branch holding the given files.

    Args:
        world: The test world.
        files: Path to bytes, as committed on the default branch.

    Returns:
        The written map titles, personas and routes.
    """
    head = "c" * 40
    world.github.trees[(_REPOSITORY, head)] = sorted(files)
    for path, blob in files.items():
        world.github.contents[(_REPOSITORY, head, path)] = blob
    status, _ = world.deliver("installation", _fixture("installation.created.json"))
    assert status == 200
    assert world.github.open_pull_for(_REPOSITORY, contract.WELCOME_BRANCH) is not None

    def written(path: str) -> Any:
        """Parse one file the flow wrote to the welcome branch."""
        return json.loads(world.github.contents[(_REPOSITORY, contract.WELCOME_BRANCH, path)])

    titles = [screen["title"] for screen in written(contract.MAP_PATH)["screens"]]
    return titles, written(contract.PERSONAS_PATH), written(contract.ROUTES_PATH)


def _assert_starter_files(world) -> None:
    """Assert the three design-export files equal the committed templates.

    Args:
        world: The test world, after a welcome delivery.
    """
    templates = _ROOT / "app" / "templates" / "design-export"
    for path, name in (
        (contract.MAP_PATH, "map.json"),
        (contract.ROUTES_PATH, "routes.json"),
        (contract.PERSONAS_PATH, "personas.json"),
    ):
        assert world.github.contents[(_REPOSITORY, contract.WELCOME_BRANCH, path)] == (templates / name).read_bytes()


def test_welcome_prefills_page_titles_and_never_states_keys(world) -> None:
    """Map titles are the pages' titles; a STATES block only feeds personas and routes (DC-49 R1, R3)."""
    states = '{"Other": {"s": {"demo": "admin", "screen": "home"}}, "Else": {"s": {"demo": "user"}}}'
    export = _export("App \u00b7 Home", "App \u00b7 Login", states=states)

    result = _welcome_with(world, {"design-export/App/App.dc.html": export})

    assert result == (["App \u00b7 Home", "App \u00b7 Login"], ["admin", "user"], ["/home"])


def test_welcome_on_a_fresh_export_writes_starter_personas_and_routes(world) -> None:
    """Without a STATES block: every title, the persona "active" and no route (DC-49 R3)."""
    result = _welcome_with(world, {"design-export/App/App.dc.html": _export("App \u00b7 Home")})

    assert result == (["App \u00b7 Home"], ["active"], [])


def test_welcome_reads_names_with_spaces_and_accents(world) -> None:
    """A canvas folder and file named with spaces and accents are read (DC-49 R2)."""
    path = "design-export/Caf\u00e9 app/Caf\u00e9 export.html"

    titles, _, _ = _welcome_with(world, {path: _export("Home")})

    assert titles == ["Home"]


def test_welcome_reads_only_canvas_folder_bundles(world) -> None:
    """Files beside or below the canvas folders add nothing (DC-49 R2)."""
    files = {
        "design-export/stray.dc.html": _export("Stray"),
        "design-export/App/old/deep.dc.html": _export("Deep"),
        "design-export/App/App.dc.html": _export("Home"),
    }

    titles, _, _ = _welcome_with(world, files)

    assert titles == ["Home"]


def test_welcome_deduplicates_demos_and_screens_across_canvas_files(world) -> None:
    """Two canvases sharing a persona or route produce no duplicate."""
    states_a = '{"A": {"s": {"demo": "admin", "screen": "home"}}}'
    states_b = '{"B": {"s": {"demo": "admin", "screen": "home"}}}'
    files = {
        "design-export/A/A.dc.html": _export("One", states=states_a),
        "design-export/B/B.dc.html": _export("Two", states=states_b),
    }

    assert _welcome_with(world, files) == (["One", "Two"], ["admin"], ["/home"])


def test_welcome_writes_one_route_for_both_spellings(world) -> None:
    """A screen written with and without a slash is one route (DC-49 R3)."""
    states = '{"A": {"s": {"screen": "home"}}, "B": {"s": {"screen": "/home"}}}'

    _, _, routes = _welcome_with(world, {"design-export/App/App.dc.html": _export("One", states=states)})

    assert routes == ["/home"]


@pytest.mark.parametrize(
    ("extra", "readable"),
    [
        pytest.param("design-export/B/B.dc.html", False, id="one-canvas-is-not-an-export"),
        # A valid second export: only the one-file-per-folder rule can refuse it.
        pytest.param("design-export/A/preview.html", True, id="one-canvas-has-two-html-files"),
    ],
)
def test_welcome_writes_starter_files_when_a_canvas_cannot_be_read(world, capsys, extra: str, readable: bool) -> None:
    """One unreadable canvas means starter files, never a short list (DC-49 R4)."""
    head = "c" * 40
    files = {"design-export/A/A.dc.html": _export("One"), extra: _export("Two") if readable else b"<html></html>"}
    world.github.trees[(_REPOSITORY, head)] = sorted(files)
    for path, blob in files.items():
        world.github.contents[(_REPOSITORY, head, path)] = blob

    status, _ = world.deliver("installation", _fixture("installation.created.json"))

    assert status == 200
    assert world.github.open_pull_for(_REPOSITORY, contract.WELCOME_BRANCH) is not None
    _assert_starter_files(world)
    assert "[welcome] prepop_exception" in capsys.readouterr().out


def test_welcome_falls_back_to_empty_scaffolds_when_tree_raises(world) -> None:
    """A tree API error falls back silently; the welcome PR is still created (AC2).

    When list_tree raises (404 from FakeGitHub for an unregistered sha), the
    welcome flow must not propagate the error — it writes the committed empty
    scaffold bytes and opens the pull request exactly as if no canvas existed.
    """
    templates = _ROOT / "app" / "templates" / "design-export"
    # No entry in world.github.trees -> FakeGitHub returns 404 -> ApiError -> fallback.
    status, _ = world.deliver("installation", _fixture("installation.created.json"))
    assert status == 200
    assert world.github.open_pull_for(_REPOSITORY, contract.WELCOME_BRANCH) is not None
    assert world.github.contents[(_REPOSITORY, contract.WELCOME_BRANCH, contract.MAP_PATH)] == (templates / "map.json").read_bytes()
    assert world.github.contents[(_REPOSITORY, contract.WELCOME_BRANCH, contract.ROUTES_PATH)] == (templates / "routes.json").read_bytes()
    assert world.github.contents[(_REPOSITORY, contract.WELCOME_BRANCH, contract.PERSONAS_PATH)] == (templates / "personas.json").read_bytes()


def test_welcome_falls_back_to_empty_scaffolds_when_tree_truncated(world) -> None:
    """A truncated tree triggers the fallback; the welcome PR is still created (AC3).

    When GitHub returns a tree response with ``truncated: true`` (very large
    repo), ``list_tree`` raises and the flow falls back to empty scaffolds rather
    than writing a silently incomplete scaffold.

    The canvas content is also registered so that if truncation were NOT detected
    (i.e. list_tree returned the partial path list), read_file would succeed and
    the scaffold would be populated — causing the template-bytes assertion below
    to fail. This makes the test actually sensitive to the truncation detection.
    """
    head = "c" * 40
    path = "design-export/App/App.dc.html"
    # Register the tree AND the export: without truncation detection the map
    # would be filled and the starter-file assertion would fail.
    world.github.trees[(_REPOSITORY, head)] = [path]
    world.github.contents[(_REPOSITORY, head, path)] = _export("Home")
    world.github.truncated_shas.add((_REPOSITORY, head))

    status, _ = world.deliver("installation", _fixture("installation.created.json"))
    assert status == 200
    assert world.github.open_pull_for(_REPOSITORY, contract.WELCOME_BRANCH) is not None
    _assert_starter_files(world)


# -- Flow: dispatch (R-H2) ---------------------------------------------------


def test_a_configured_pr_dispatches_once_with_the_four_inputs(world) -> None:
    """A PR delivery with the config on the default branch dispatches the caller once."""
    _seed_config(world)
    _seed_pull(world, _PULL_REQUEST)
    status, _ = world.deliver("pull_request", _fixture("pull_request.opened.json"))
    assert status == 200
    assert len(world.github.dispatches) == 1
    dispatch = world.github.dispatches[0]
    assert dispatch["workflow_file"] == contract.CALLER_PATH.rsplit("/", 1)[-1]
    assert dispatch["ref"] == "main"
    assert dispatch["inputs"] == {
        "installation_id": _INSTALLATION,
        "repository": _REPOSITORY,
        "pull_request_number": str(_PULL_REQUEST),
        "pull_request_head_sha": _HEAD,
    }


def test_a_redelivered_pr_delivery_does_not_dispatch_twice(world) -> None:
    """The same PR delivery again dispatches nothing: a run for the head exists."""
    _seed_config(world)
    _seed_pull(world, _PULL_REQUEST)
    world.deliver("pull_request", _fixture("pull_request.opened.json"))
    assert len(world.github.dispatches) == 1
    world.deliver("pull_request", _fixture("pull_request.opened.json"))
    assert len(world.github.dispatches) == 1


def test_an_unconfigured_pr_is_silent(world) -> None:
    """Without the config on the default branch, no dispatch and no comment."""
    _seed_pull(world, _PULL_REQUEST)
    status, _ = world.deliver("pull_request", _fixture("pull_request.opened.json"))
    assert status == 200
    assert world.github.dispatches == []
    assert world.github.comments == {}


def test_a_fork_pr_dispatches_nothing(world) -> None:
    """A fork PR gets no dispatch and no comment (v1 limitation)."""
    payload = _fixture("pull_request.opened.json")
    payload["pull_request"]["head"]["repo"]["fork"] = True
    payload["pull_request"]["head"]["repo"]["full_name"] = "someone/project"
    status, _ = world.deliver("pull_request", payload)
    assert status == 200
    assert world.github.calls == []


def test_a_setup_pr_dispatches_nothing(world) -> None:
    """A PR that adds the config (not yet on the default branch) dispatches nothing."""
    _seed_config(world, branch="converge-sign-in")
    _seed_pull(world, _PULL_REQUEST)
    world.deliver("pull_request", _fixture("pull_request.opened.json"))
    assert world.github.dispatches == []


def test_a_pr_that_edits_the_caller_still_dispatches(world) -> None:
    """A PR that edits the caller workflow or the pin gets the default-branch dispatch."""
    _seed_config(world)
    _seed_pull(world, _PULL_REQUEST)
    # The PR branch carries a tampered caller; the default branch's
    # version is what must run (R-H2).
    world.github.contents[(_REPOSITORY, "converge-sign-in", contract.CALLER_PATH)] = b"hostile: caller"
    status, _ = world.deliver("pull_request", _fixture("pull_request.opened.json"))
    assert status == 200
    assert len(world.github.dispatches) == 1
    assert world.github.dispatches[0]["ref"] == "main"


def test_a_dispatch_failure_posts_the_missing_workflow_line(world) -> None:
    """A dispatch failure (workflow renamed) posts the failure line naming the caller file."""
    _seed_config(world)
    _seed_pull(world, _PULL_REQUEST)
    world.github.fail_dispatch = True
    status, _ = world.deliver("pull_request", _fixture("pull_request.opened.json"))
    assert status == 200
    comments = world.github.comments.get(_PULL_REQUEST, [])
    assert len(comments) == 1
    assert contract.CALLER_PATH.rsplit("/", 1)[-1] in comments[0]["body"]
    assert "design-compare verdict" in comments[0]["body"]


# -- Flow: the verdict (R-H3, R-H7) -------------------------------------------


def _completed_payload(world, run_id: int, *, sender: str | None = BOT_LOGIN) -> dict:
    """Build a workflow_run.completed delivery from a seeded run.

    Args:
        world: The test world.
        run_id: The seeded run's id.
        sender: The delivery's sender login.

    Returns:
        The payload dict.
    """
    run = world.github.runs[run_id]
    payload = _fixture("workflow_run.completed.json")
    run_view = {k: v for k, v in run.items() if k != "artifacts"}
    payload["workflow_run"].update(run_view)
    payload["workflow_run"]["id"] = run_id
    if sender is None:
        payload.pop("sender", None)
    else:
        payload["sender"] = {"login": sender, "type": "User"}
    return payload


def _comment_bodies(world, pr: int = _PULL_REQUEST) -> list[str]:
    """The bodies of a PR's comments.

    Args:
        world: The test world.
        pr: The pull request number.

    Returns:
        The comment bodies, in creation order.
    """
    return [c["body"] for c in world.github.comments.get(pr, [])]


def test_a_successful_run_posts_comment_md_verbatim(world) -> None:
    """The artifact's comment.md goes out byte for byte."""
    body_text = "design-compare verdict\nMeasured: 3 screens, 1 finding é"
    _seed_run_with_artifacts(world, 1234, conclusion="success", comment=body_text)
    _seed_pull(world, _PULL_REQUEST)
    status, _ = world.deliver("workflow_run", _completed_payload(world, 1234))
    assert status == 200
    assert _comment_bodies(world) == [body_text]


def test_a_second_app_run_updates_the_same_comment_in_place(world) -> None:
    """A second app-dispatched run for the same PR updates the one comment."""
    marker_text = contract.marker(_INSTALLATION, _REPOSITORY, str(_PULL_REQUEST))
    _seed_run_with_artifacts(world, 1234, conclusion="success", comment=f"{marker_text}\nfirst verdict")
    _seed_pull(world, _PULL_REQUEST)
    world.deliver("workflow_run", _completed_payload(world, 1234))
    _seed_run_with_artifacts(world, 1235, conclusion="success", comment=f"{marker_text}\nsecond verdict")
    world.deliver("workflow_run", _completed_payload(world, 1235))
    assert _comment_bodies(world) == [f"{marker_text}\nsecond verdict"]
    assert world.github.default_comment_id(_PULL_REQUEST) is not None


def test_an_oversize_comment_gets_the_fallback_line(world) -> None:
    """An over-limit comment.md is never posted; the fallback points at the artifact."""
    _seed_run_with_artifacts(world, 1234, conclusion="success", comment="x" * 70_000)
    _seed_pull(world, _PULL_REQUEST)
    world.deliver("workflow_run", _completed_payload(world, 1234))
    body = _comment_bodies(world)[0]
    assert body.startswith("<!-- design-compare verdict: installation=12")
    assert contract.COMMENT_ARTIFACT in body


def test_an_undecodable_comment_gets_the_fallback_line(world) -> None:
    """A comment.md that is not valid UTF-8 posts the fallback line."""
    comment_zip = _zip({contract.COMMENT_FILE: b"\xff\xfe\xff\xfe"})
    _seed_run(
        world,
        1234,
        conclusion="success",
        artifacts={1: {"name": contract.COMMENT_ARTIFACT, "zip": comment_zip}},
    )
    world.github.zip_blobs[1] = comment_zip
    _seed_pull(world, _PULL_REQUEST)
    world.deliver("workflow_run", _completed_payload(world, 1234))
    assert contract.COMMENT_ARTIFACT in _comment_bodies(world)[0]


def test_a_failed_run_posts_the_failure_line(world) -> None:
    """A failed run posts the constant failure line naming the run."""
    _seed_run_with_artifacts(world, 1234, conclusion="failure")
    _seed_pull(world, _PULL_REQUEST)
    world.deliver("workflow_run", _completed_payload(world, 1234))
    body = _comment_bodies(world)[0]
    assert body.startswith("<!-- design-compare verdict: installation=12")
    assert "actions/runs/1234" in body


def test_a_download_failure_posts_the_failure_line(world) -> None:
    """An artifact download failure posts the failure line, not silence."""
    _seed_run_with_artifacts(world, 1234, conclusion="success")
    _seed_pull(world, _PULL_REQUEST)
    world.github.fail_artifact_download = True
    world.deliver("workflow_run", _completed_payload(world, 1234))
    body = _comment_bodies(world)[0]
    assert "actions/runs/1234" in body


def test_a_malformed_zip_posts_the_failure_line(world) -> None:
    """A corrupt comment artifact posts the failure line."""
    comment_zip = b"this is not a zip"
    _seed_run(
        world,
        1234,
        conclusion="success",
        artifacts={1: {"name": contract.COMMENT_ARTIFACT, "zip": comment_zip}},
    )
    world.github.zip_blobs[1] = comment_zip
    _seed_pull(world, _PULL_REQUEST)
    world.deliver("workflow_run", _completed_payload(world, 1234))
    assert "actions/runs/1234" in _comment_bodies(world)[0]


def test_a_run_without_artifacts_posts_the_failure_line(world) -> None:
    """A completed run with no artifacts at all posts the failure line."""
    _seed_run_with_artifacts(world, 1234, conclusion="success")
    world.github.runs[1234]["artifacts"] = {}
    _seed_pull(world, _PULL_REQUEST)
    world.deliver("workflow_run", _completed_payload(world, 1234))
    assert "actions/runs/1234" in _comment_bodies(world)[0]


def test_a_cancelled_run_on_the_current_head_posts_the_failure_line(world) -> None:
    """A run cancelled on the current head is a loud failure, not silence."""
    _seed_run_with_artifacts(world, 1234, conclusion="cancelled")
    _seed_pull(world, _PULL_REQUEST)
    world.deliver("workflow_run", _completed_payload(world, 1234))
    assert "actions/runs/1234" in _comment_bodies(world)[0]


def test_a_startup_failure_with_inputs_posts_the_failure_line(world) -> None:
    """A startup_failure run (no artifacts, inputs surfaced) posts the failure line."""
    _seed_run(
        world,
        1234,
        conclusion="startup_failure",
        inputs={"pull_request_number": str(_PULL_REQUEST), "pull_request_head_sha": _HEAD},
    )
    _seed_pull(world, _PULL_REQUEST)
    world.deliver("workflow_run", _completed_payload(world, 1234))
    assert "actions/runs/1234" in _comment_bodies(world)[0]


def test_a_run_of_an_old_head_posts_nothing(world) -> None:
    """Nothing is posted for a run whose head is no longer the PR's head."""
    _seed_run_with_artifacts(world, 1234, conclusion="success")
    _seed_pull(world, _PULL_REQUEST, head_sha="e" * 40)
    world.deliver("workflow_run", _completed_payload(world, 1234))
    assert world.github.comments == {}


def test_a_run_of_another_workflow_posts_nothing(world) -> None:
    """A run of any other workflow path is ignored outright."""
    _seed_run(world, 1234, conclusion="success", path=".github/workflows/ci.yml")
    world.deliver("workflow_run", _completed_payload(world, 1234))
    assert world.github.comments == {}
    assert world.github.calls == []


def test_a_writer_dispatched_run_posts_nothing(world) -> None:
    """A run whose sender is not the app bot is dropped by the origin gate."""
    _seed_run_with_artifacts(world, 1234, conclusion="success", sender="developer")
    _seed_pull(world, _PULL_REQUEST)
    world.deliver("workflow_run", _completed_payload(world, 1234, sender="developer"))
    assert world.github.comments == {}
    assert world.github.calls == []


def test_a_ghost_sender_posts_nothing(world) -> None:
    """The documented `ghost` sender (or no sender at all) fails the gate closed."""
    _seed_run_with_artifacts(world, 1234, conclusion="success", sender="ghost")
    _seed_pull(world, _PULL_REQUEST)
    world.deliver("workflow_run", _completed_payload(world, 1234, sender="ghost"))
    assert world.github.comments == {}
    assert world.github.calls == []


def test_a_forged_correlation_record_touches_no_other_pr(world) -> None:
    """A record naming another pull request moves no other PR's comment."""
    record_zip = _zip(
        {
            contract.CORRELATION_FILE: json.dumps(
                {
                    "schema_version": 1,
                    "installation_id": _INSTALLATION,
                    "repository": _REPOSITORY,
                    "pull_request_number": "8",
                    "pull_request_head_sha": _HEAD,
                    "inputs": {
                        "installation_id": _INSTALLATION,
                        "repository": _REPOSITORY,
                        "pull_request_number": "8",
                        "pull_request_head_sha": _HEAD,
                        "project_path": "engine/samples",
                    },
                    "engine": {"repository": "orrial/design_compare", "sha": "b" * 40},
                    "run": {"id": 1234, "attempt": 1},
                }
            ).encode("utf-8")
        }
    )
    comment_zip = _zip({contract.COMMENT_FILE: b"attacker words"})
    _seed_run(
        world,
        1234,
        conclusion="success",
        artifacts={
            2: {"name": contract.CORRELATION_ARTIFACT, "zip": record_zip},
            1: {"name": contract.COMMENT_ARTIFACT, "zip": comment_zip},
        },
    )
    world.github.zip_blobs[1] = comment_zip
    world.github.zip_blobs[2] = record_zip
    _seed_pull(world, _PULL_REQUEST)
    world.deliver("workflow_run", _completed_payload(world, 1234))
    # PR 8 does not exist: the run-name source resolves the true PR 7,
    # and nothing was created or changed on any other PR.
    assert 8 not in world.github.comments
    assert len(_comment_bodies(world)) == 1


def test_a_pasted_marker_by_a_human_is_not_updated(world) -> None:
    """A human comment carrying the derivable marker is never replaced."""
    _seed_run_with_artifacts(world, 1234, conclusion="success", comment="the verdict")
    _seed_pull(world, _PULL_REQUEST)
    world.github.comments[_PULL_REQUEST] = [
        {
            "id": 900,
            "body": "Nice work <!-- design-compare verdict: installation=12"
            " repository=orrial/project pull_request=7 -->",
            "user": {"login": "developer", "type": "User"},
        }
    ]
    world.deliver("workflow_run", _completed_payload(world, 1234))
    bodies = _comment_bodies(world)
    assert "the verdict" not in bodies[0]
    assert len(bodies) == 2


def test_the_comment_scan_follows_pagination(world) -> None:
    """The receiver's comment is found on a later page (the scan requests 100 per page)."""
    marker_text = contract.marker(_INSTALLATION, _REPOSITORY, str(_PULL_REQUEST))
    _seed_run_with_artifacts(world, 1234, conclusion="success", comment=f"{marker_text}\nupdated verdict")
    _seed_pull(world, _PULL_REQUEST)
    marked = {
        "id": 950,
        "body": f"{marker_text}\nold verdict",
        "user": {"login": BOT_LOGIN, "type": "Bot"},
    }
    # 150 comments before the marked one: page 1 (100) and page 2
    # (50) hold none of the receiver's, so only page 2's follow-up
    # request can find it.
    world.github.comments[_PULL_REQUEST] = [
        {"id": 900 + i, "body": f"human comment {i}", "user": {"login": "developer", "type": "User"}}
        for i in range(150)
    ] + [marked]
    world.deliver("workflow_run", _completed_payload(world, 1234))
    assert f"{marker_text}\nupdated verdict" in _comment_bodies(world)
    assert len(_comment_bodies(world)) == 151
    # The scan actually walked to a second page: two comment-list
    # calls for this PR (100 + 51 comments).
    assert len([c for c in world.github.calls if c[1].endswith("/issues/7/comments")]) == 2


def test_two_fresh_instances_complete_one_prs_flow(world) -> None:
    """A redeploy mid-flow loses nothing: a fresh instance finishes the verdict."""
    import main as main_module

    _seed_config(world)
    _seed_pull(world, _PULL_REQUEST)
    # Instance one dispatches.
    world.deliver("pull_request", _fixture("pull_request.opened.json"))
    run_id = world.github.dispatches[0]["run_id"]
    # Instance two (fresh receiver, same fake state) posts the verdict.
    config = config_module.Config(
        app_id=APP_ID,
        webhook_secret=WEBHOOK_SECRET,
        private_key=PRIVATE_KEY_PEM,
        engine_repository="orrial/design_compare",
        engine_sha="b" * 40,
        app_bot_login=BOT_LOGIN,
        api_base_url=world.fake_url,
        port=0,
    )
    second = ReceiverServer(main_module.build_receiver(config))
    threading.Thread(target=second.serve_forever, daemon=True).start()
    try:
        second_base = second.base_url
        _seed_run_with_artifacts(world, run_id, conclusion="success", comment="post-redeploy verdict")
        status, _ = _signed_delivery(second_base, "workflow_run", _completed_payload(world, run_id))
        assert status == 200
    finally:
        second.shutdown()
        second.server_close()
    assert _comment_bodies(world) == ["post-redeploy verdict"]


# -- Sweeps (R6, R8, R9) ------------------------------------------------------


def test_every_api_call_carries_a_minted_installation_token(world) -> None:
    """One installation token per delivery; every other call carries it (R6)."""
    _seed_config(world)
    _seed_pull(world, _PULL_REQUEST)
    world.deliver("installation", _fixture("installation.created.json"))
    world.deliver("pull_request", _fixture("pull_request.opened.json"))
    mints = [c for c in world.github.calls if c[1].startswith("/app/installations/")]
    assert len(mints) == 2  # one per delivery
    for _method, path, auth, _body in world.github.calls:
        if path.startswith("/app/installations/"):
            assert auth.startswith("Bearer ey")
        else:
            assert auth.startswith("Bearer installation-token-"), path


def test_no_receiver_call_ever_deletes_merges_or_writes_other_workflow_files(world) -> None:
    """The R-H8 sweep across welcome, dispatch and verdict deliveries."""
    _seed_config(world)
    _seed_pull(world, _PULL_REQUEST)
    world.deliver("installation", _fixture("installation.created.json"))
    world.deliver("pull_request", _fixture("pull_request.opened.json"))
    _seed_run_with_artifacts(world, 1234, conclusion="success")
    world.deliver("workflow_run", _completed_payload(world, 1234))
    for method, path, _auth, body in world.github.calls:
        assert method != "DELETE", path
        assert "merge" not in path, path
        if ".github/workflows/" in path and method == "PUT":
            assert contract.CALLER_PATH in path or contract.SETUP_WORKFLOW_PATH in path
            # The workflow files may only be written onto the welcome
            # branch — the body's branch field is the write's target.
            assert contract.WELCOME_BRANCH in str(body), path
        if method == "POST" and "git/refs" in path:
            assert contract.WELCOME_BRANCH in str(body)
        if method == "PATCH" and "git/refs" in path:
            assert contract.WELCOME_BRANCH in path


def test_an_unexpected_error_answers_5xx(world) -> None:
    """A flow that fails unexpectedly answers 5XX so GitHub marks the delivery failed."""
    _seed_config(world)
    _seed_pull(world, _PULL_REQUEST)
    # A payload whose shape no flow expects, routed to the dispatch flow.
    payload = _fixture("pull_request.opened.json")
    del payload["pull_request"]
    status, _ = world.deliver("pull_request", payload)
    assert status >= 500

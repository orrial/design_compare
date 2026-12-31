"""The receiver's GitHub API client and the write guard (R-H8).

One session object carries the installation token minted for one
delivery; every read is a thin REST call, and **every** write funnels
through :func:`check_write` — the single place that enforces R-H8's
rules: under ``.github/workflows/`` the receiver writes only the
caller file on the welcome branch; it never deletes; there is no
merge call at all. The write-guard decision is a pure function, so
the rules are unit-tested without HTTP.
"""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator
from typing import Any

import contract
import jwt as app_jwt

#: GitHub's recommended API version header.
_API_VERSION = "2022-11-28"

#: The workflows directory every rule is about.
_WORKFLOWS_DIR = ".github/workflows/"


class _StripAuthOnCrossOriginRedirect(urllib.request.HTTPRedirectHandler):
    """Follow redirects but strip the Authorization header when the redirect
    crosses to a different host.

    GitHub's artifact zip endpoint returns a 303 to signed Azure Blob Storage.
    Azure rejects requests that carry both a SAS token (in the redirect URL)
    and an Authorization header.  Standard urllib forwards all headers on
    redirect; this handler drops Authorization whenever the hostname changes.
    """

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        """Strip Authorization when the redirect goes to a different host."""
        new_req = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new_req is not None:
            orig = urllib.parse.urlparse(req.full_url).netloc
            dest = urllib.parse.urlparse(newurl).netloc
            if orig != dest:
                new_req.headers.pop("Authorization", None)
                new_req.unredirected_hdrs.pop("Authorization", None)
        return new_req


class ApiError(Exception):
    """Raised when GitHub answers a call with a non-2xx status.

    Attributes:
        status: The HTTP status code.
        message: The response's message, when it carried one.
        path: The API path that failed, so a log names the call.
    """

    def __init__(self, status: int, message: str, path: str = "") -> None:
        """Store the status, message and the failing path.

        Args:
            status: The HTTP status code.
            message: The response's message.
            path: The API path that failed.
        """
        super().__init__(f"GitHub API {status} at {path or '?'}: {message}")
        self.status = status
        self.message = message
        self.path = path


def check_write(path: str, branch: str, *, delete: bool = False) -> str | None:
    """Decide whether a repository write is allowed (R-H8's rules).

    Args:
        path: The file path the write touches.
        branch: The branch the write targets.
        delete: Whether the write deletes the file.

    Returns:
        ``None`` when the write is allowed, otherwise the reason it is
        refused.
    """
    # The welcome pull request is the only branch the receiver writes.
    if branch != contract.WELCOME_BRANCH:
        return f"writes are only allowed on {contract.WELCOME_BRANCH}, not {branch}"
    if delete:
        return "the receiver never deletes repository files"
    under_workflows = path.startswith(_WORKFLOWS_DIR)
    _allowed_workflows = {contract.CALLER_PATH, contract.SETUP_WORKFLOW_PATH}
    if under_workflows and path not in _allowed_workflows:
        return f"the only workflow files the receiver writes are {_allowed_workflows}, not {path}"
    return None


class Client:
    """The app-level GitHub client: mints installation sessions.

    Attributes:
        api_base: The API base URL (overridable for the fake API).
        app_id: The app's client/app id, the JWT's ``iss``.
        private_key: The app's PEM private key.
    """

    def __init__(self, api_base: str, app_id: str, private_key: bytes) -> None:
        """Store the app credentials and the API base.

        Args:
            api_base: The API base URL.
            app_id: The app's client/app id.
            private_key: The app's PEM private key.
        """
        self.api_base = api_base.rstrip("/")
        self.app_id = app_id
        self.private_key = private_key

    def _raw_request(self, method: str, path: str, *, token: str) -> tuple[int, Any]:
        """Send one request with a given bearer token, returning the parsed answer.

        The app-level variant of :meth:`Session._request`: the bearer is
        the caller's (the app JWT when minting an installation token),
        not an installation token.

        Args:
            method: The HTTP method.
            path: The API path, starting with ``/``.
            token: The bearer token for the Authorization header.

        Returns:
            The ``(status, parsed_json)`` pair.
        """
        request = urllib.request.Request(
            self.api_base + path,
            data=b"{}" if method == "POST" else None,
            method=method,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "X-GitHub-Api-Version": _API_VERSION,
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.status, json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as error:
            message = error.read().decode("utf-8", "replace")
            try:
                parsed: Any = json.loads(message)
            except ValueError:
                parsed = {"message": message}
            return error.code, parsed

    def session(self, installation_id: str) -> "Session":
        """Mint a session for one installation (one per delivery, R6).

        Args:
            installation_id: The installation the delivery is for.

        Returns:
            An authenticated session whose calls carry the minted
            1-hour installation token.
        """
        app_token = app_jwt.mint(self.app_id, self.private_key)
        status, data = self._raw_request(
            "POST",
            f"/app/installations/{installation_id}/access_tokens",
            token=app_token,
        )
        if status != 201:
            raise ApiError(status, str(data.get("message", "token minting failed")))
        return Session(self.api_base, data["token"], installation_id)


class Session:
    """One installation's authenticated calls for one delivery.

    Attributes:
        api_base: The API base URL.
        token: The installation access token.
    """

    def __init__(self, api_base: str, token: str, installation_id: str) -> None:
        """Store the base URL, the token and the installation it serves.

        Args:
            api_base: The API base URL.
            token: The installation access token.
            installation_id: The installation the token was minted for.
        """
        self.api_base = api_base.rstrip("/")
        self.token = token
        self.installation_id = installation_id

    # -- Transport ----------------------------------------------------

    def _request(
        self,
        method: str,
        path: str,
        *,
        body: dict | None = None,
        raw: bool = False,
    ) -> tuple[int, Any]:
        """Send one API request.

        Args:
            method: The HTTP method.
            path: The API path, starting with ``/``.
            body: The JSON body, when the call carries one.
            raw: When true, the response bytes are returned instead of
                the parsed JSON (artifact downloads; urllib follows the
                documented 302).

        Returns:
            The ``(status, payload)`` pair.

        Raises:
            ApiError: On a non-2xx response (redirects already handled
                by urllib).
        """
        request = urllib.request.Request(
            self.api_base + path,
            data=json.dumps(body).encode("utf-8") if body is not None else None,
            method=method,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {self.token}",
                "X-GitHub-Api-Version": _API_VERSION,
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                status = response.status
                data: Any = response.read() if raw else json.loads(response.read() or b"{}")
                return status, data
        except urllib.error.HTTPError as error:
            message = error.read().decode("utf-8", "replace")
            try:
                parsed: Any = json.loads(message)
            except ValueError:
                parsed = {"message": message}
            raise ApiError(error.code, str(parsed.get("message", message)), path) from None

    # -- Reads --------------------------------------------------------

    def get_json(self, path: str) -> Any:
        """GET a JSON document.

        Args:
            path: The API path.

        Returns:
            The parsed response.
        """
        _, data = self._request("GET", path)
        return data

    def get_bytes(self, path: str) -> bytes:
        """GET a raw document, following cross-domain redirects without auth.

        GitHub's artifact zip endpoint returns a 303 redirect to signed
        blob storage (Azure).  Blob storage rejects requests that carry both
        a SAS token (in the URL) and an ``Authorization`` header.
        :class:`_StripAuthOnCrossOriginRedirect` follows the redirect while
        dropping the header whenever the hostname changes.

        Args:
            path: The API path.

        Returns:
            The response bytes.

        Raises:
            ApiError: On a non-2xx response.
        """
        opener = urllib.request.build_opener(_StripAuthOnCrossOriginRedirect())
        request = urllib.request.Request(
            self.api_base + path,
            method="GET",
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {self.token}",
                "X-GitHub-Api-Version": _API_VERSION,
            },
        )
        try:
            with opener.open(request, timeout=30) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            message = error.read().decode("utf-8", "replace")
            try:
                parsed: Any = json.loads(message)
            except ValueError:
                parsed = {"message": message}
            raise ApiError(error.code, str(parsed.get("message", message)), path) from None

    def get_repository(self, full_name: str) -> dict:
        """GET a repository's metadata.

        Args:
            full_name: The repository as ``owner/repo``.

        Returns:
            The repository object.
        """
        return self.get_json(f"/repos/{full_name}")

    def get_branch_sha(self, full_name: str, branch: str) -> str | None:
        """GET a branch's head SHA.

        Args:
            full_name: The repository as ``owner/repo``.
            branch: The branch name.

        Returns:
            The 40-character head SHA, or ``None`` when the branch does
            not exist.
        """
        try:
            document = self.get_json(f"/repos/{full_name}/git/ref/heads/{branch}")
        except ApiError as error:
            if error.status == 404:
                return None
            raise
        return document["object"]["sha"]

    def get_contents(self, full_name: str, path: str, ref: str) -> dict | None:
        """GET a file's content metadata at a ref.

        Args:
            full_name: The repository as ``owner/repo``.
            path: The file's path.
            ref: The branch, tag or commit to read at.

        Returns:
            The content object (``content`` is base64), or ``None``
            when the file does not exist at the ref.
        """
        try:
            return self.get_json(f"/repos/{full_name}/contents/{path}?ref={ref}")
        except ApiError as error:
            if error.status == 404:
                return None
            raise

    def list_tree(self, repo: str, sha: str) -> list[str]:
        """Return every file path in a commit tree.

        Calls ``GET /repos/{repo}/git/trees/{sha}?recursive=1`` and
        extracts the ``path`` field from each tree object.

        Args:
            repo: The repository as ``owner/repo``.
            sha: The tree SHA (usually a commit SHA).

        Returns:
            A flat list of file paths in the tree.

        Raises:
            ApiError: On a non-2xx response.
            ApiError: When the GitHub response reports ``truncated: true``,
                indicating the tree is too large to return in one call.
                Callers that want best-effort results on large repos should
                handle this explicitly; the welcome-PR flow falls back to
                empty scaffolds.
        """
        path = f"/repos/{repo}/git/trees/{sha}?recursive=1"
        data = self.get_json(path)
        if data.get("truncated"):
            raise ApiError(206, "tree response is truncated; repo may be too large", path)
        return [item["path"] for item in data.get("tree", [])]

    def read_file(self, repo: str, path: str, ref: str) -> str:
        """Return a file's content as a UTF-8 string.

        Calls ``GET /repos/{repo}/contents/{path}?ref={ref}``.  For files
        up to ~1 MB GitHub includes the base64 ``content`` inline; for
        larger files it omits ``content`` and sets ``sha`` instead.  In
        that case the method falls back to the Git Blobs endpoint, which
        always returns the full content up to 100 MB.

        Args:
            repo: The repository as ``owner/repo``.
            path: The file's path.
            ref: The branch, tag, or commit to read at.

        Returns:
            The file content decoded as a UTF-8 string.

        Raises:
            ApiError: On a non-2xx response.
        """
        # Customer folder and file names may hold spaces or non-ASCII letters.
        data = self.get_json(f"/repos/{repo}/contents/{urllib.parse.quote(path)}?ref={ref}")
        if data.get("content"):
            return base64.b64decode(data["content"]).decode("utf-8")
        # Large file: GitHub omits content and provides sha instead.
        blob = self.get_json(f"/repos/{repo}/git/blobs/{data['sha']}")
        return base64.b64decode(blob["content"]).decode("utf-8")

    def get_pull(self, full_name: str, number: int) -> dict | None:
        """GET one pull request.

        Args:
            full_name: The repository as ``owner/repo``.
            number: The pull request number.

        Returns:
            The pull request object, or ``None`` when there is none.
        """
        try:
            return self.get_json(f"/repos/{full_name}/pulls/{number}")
        except ApiError as error:
            if error.status == 404:
                return None
            raise

    def list_open_pulls_from(self, full_name: str, branch: str) -> list:
        """List the repository's open pull requests whose head is a branch.

        Args:
            full_name: The repository as ``owner/repo``.
            branch: The head branch's name.

        Returns:
            The matching pull request objects.
        """
        owner = full_name.split("/", 1)[0]
        data = self.get_json(f"/repos/{full_name}/pulls?head={owner}:{branch}&state=open")
        return list(data)

    def list_runs_for_head(self, full_name: str, head_sha: str) -> list:
        """List the repository's workflow runs for a head commit.

        Args:
            full_name: The repository as ``owner/repo``.
            head_sha: The commit SHA to filter by.

        Returns:
            The run objects, in any status.
        """
        data = self.get_json(f"/repos/{full_name}/actions/runs?head_sha={head_sha}")
        return list(data.get("workflow_runs", []))

    def list_artifacts(self, full_name: str, run_id: int) -> list:
        """List a run's artifacts.

        Args:
            full_name: The repository as ``owner/repo``.
            run_id: The workflow run's id.

        Returns:
            The artifact objects (``id``, ``name``, ...).
        """
        data = self.get_json(f"/repos/{full_name}/actions/runs/{run_id}/artifacts")
        return list(data.get("artifacts", []))

    def list_comments(self, full_name: str, number: int) -> Iterator[dict]:
        """Iterate a pull request's comments, following pagination.

        Args:
            full_name: The repository as ``owner/repo``.
            number: The pull request number.

        Yields:
            Each comment object, across every page.
        """
        page = 1
        while True:
            batch = self.get_json(f"/repos/{full_name}/issues/{number}/comments?per_page=100&page={page}")
            if not batch:
                return
            yield from batch
            if len(batch) < 100:
                return
            page += 1

    # -- Writes (guarded) ---------------------------------------------

    def create_branch(self, full_name: str, branch: str, sha: str) -> None:
        """Create a branch at a commit — only the welcome branch passes the guard.

        Args:
            full_name: The repository as ``owner/repo``.
            branch: The branch to create.
            sha: The commit to create it at.

        Raises:
            ApiError: On refusal, including a refused write.
        """
        refused = check_write(f"refs/heads/{branch}", branch)
        if refused:
            raise ApiError(403, refused)
        _, _ = self._request(
            "POST",
            f"/repos/{full_name}/git/refs",
            body={"ref": f"refs/heads/{branch}", "sha": sha},
        )

    def update_branch(self, full_name: str, branch: str, sha: str) -> None:
        """Move a branch to a commit — only the welcome branch passes the guard.

        Args:
            full_name: The repository as ``owner/repo``.
            branch: The branch to move.
            sha: The commit to move it to.

        Raises:
            ApiError: On refusal, including a refused write.
        """
        refused = check_write(f"refs/heads/{branch}", branch)
        if refused:
            raise ApiError(403, refused)
        _, _ = self._request(
            "PATCH",
            f"/repos/{full_name}/git/refs/heads/{branch}",
            body={"sha": sha, "force": True},
        )

    def write_file(
        self,
        full_name: str,
        branch: str,
        path: str,
        content: bytes,
        message: str,
        *,
        blob_sha: str | None = None,
    ) -> None:
        """Create or update a file on a branch, through the guard.

        Args:
            full_name: The repository as ``owner/repo``.
            branch: The branch to write on (always the welcome branch).
            path: The file's path.
            content: The file's bytes.
            message: The commit message.
            blob_sha: The file's blob SHA when updating an existing
                file; ``None`` creates it.

        Raises:
            ApiError: On refusal, including a refused write.
        """
        refused = check_write(path, branch)
        if refused:
            raise ApiError(403, refused)
        body: dict[str, Any] = {
            "message": message,
            "content": base64.b64encode(content).decode("ascii"),
            "branch": branch,
        }
        if blob_sha is not None:
            body["sha"] = blob_sha
        _, _ = self._request("PUT", f"/repos/{full_name}/contents/{path}", body=body)

    def create_pull(self, full_name: str, head: str, base: str, title: str, body_text: str) -> int:
        """Open a pull request.

        Args:
            full_name: The repository as ``owner/repo``.
            head: The head branch's name.
            base: The base branch's name (the default branch).
            title: The pull request title.
            body_text: The pull request body.

        Returns:
            The new pull request's number.

        Raises:
            ApiError: On refusal (including GitHub's 422 when the pull
                request already exists or carries no commits).
        """
        _, data = self._request(
            "POST",
            f"/repos/{full_name}/pulls",
            body={"head": head, "base": base, "title": title, "body": body_text},
        )
        return int(data["number"])

    def post_comment(self, full_name: str, number: int, body_text: str) -> None:
        """Create a pull request comment.

        Args:
            full_name: The repository as ``owner/repo``.
            number: The pull request number.
            body_text: The comment body.
        """
        _, _ = self._request(
            "POST",
            f"/repos/{full_name}/issues/{number}/comments",
            body={"body": body_text},
        )

    def update_comment(self, full_name: str, comment_id: int, body_text: str) -> None:
        """Update one pull request comment in place.

        Args:
            full_name: The repository as ``owner/repo``.
            comment_id: The comment's id.
            body_text: The new comment body.
        """
        _, _ = self._request(
            "PATCH",
            f"/repos/{full_name}/issues/comments/{comment_id}",
            body={"body": body_text},
        )

    def dispatch_workflow(self, full_name: str, file_name: str, ref: str, inputs: dict[str, str]) -> None:
        """Dispatch a workflow by file name at a ref (R-H2).

        Args:
            full_name: The repository as ``owner/repo``.
            file_name: The workflow file's name (GitHub accepts it in
                place of the workflow id).
            ref: The git ref whose version of the workflow runs (the
                default branch, R-H2).
            inputs: The four dispatch inputs, string-valued.
        """
        _, _ = self._request(
            "POST",
            f"/repos/{full_name}/actions/workflows/{file_name}/dispatches",
            body={"ref": ref, "inputs": inputs},
        )

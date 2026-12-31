"""The design-compare receiver's flows.

One :class:`Receiver` object routes a delivery to one of the three
flows — welcome pull request, dispatch, verdict — after the signature
gate. Every rule the flows apply traces to R1–R9 in the task
REQUIREMENTS; the decision logic they consume lives in the pure
modules (``records``, ``verdict``, ``contract``) and is unit-tested
there. This module is the wiring: API calls in the order the rules
need them, nothing more.
"""

from __future__ import annotations

import io
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import contract
import events
import github
import records as records_module
import rendering
import settings as config_module
import signature as signature_module
import verdict as verdict_module
from map_updater import extract_states_data


class Rejected(Exception):
    """Raised for a delivery whose signature does not verify (R1: 401)."""


#: The caller's ``run-name`` carries the PR number and head SHA (the
#: M6b hand-off); this is the third PR-resolution source for runs that
#: left no correlation artifact. Searched, not anchored: the name
#: starts with the workflow's display name.
_RUN_NAME = re.compile(r"PR (\d+) at ([0-9a-f]{40})")


class Receiver:
    """The receiver application: signature gate, routing, flows.

    Attributes:
        config: The receiver's deployment configuration.
        client: The app-level GitHub client.
    """

    def __init__(self, config: config_module.Config, client: github.Client) -> None:
        """Store the configuration and the client.

        Args:
            config: The deployment configuration.
            client: The app-level GitHub client.
        """
        self.config = config
        self.client = client

    def accept(self, event: str, body: bytes, signature: str | None) -> None:
        """Accept one webhook delivery: gate, route, run its flow.

        Args:
            event: The ``x-github-event`` header value.
            body: The raw request body.
            signature: The ``x-hub-signature-256`` header value.

        Raises:
            Rejected: When the signature does not verify (R1).
            Exception: On unexpected flow errors — the HTTP edge maps
                this to a 5XX (R9); the delivery stays redeliverable.
        """
        if not signature_module.verify_signature(self.config.webhook_secret, body, signature):
            raise Rejected()
        payload = json.loads(body)
        flow = events.route(event, payload.get("action"))
        if flow is None:
            return
        if flow is events.Flow.WELCOME:
            self.welcome(payload)
        elif flow is events.Flow.DISPATCH:
            self.dispatch(payload)
        else:
            self.verdict(payload)

    # -- Flow: the welcome pull request (R-H1, R-H8) -------------------

    def welcome(self, payload: dict) -> None:
        """Open the welcome pull request for each repository in the delivery.

        Skips a repository whose two files are already on the default
        branch (welcome-once) or which has an open pull request from
        the welcome branch (redelivery); otherwise creates/heals the
        welcome branch, writes the two files on it only, and opens the
        pull request.

        Args:
            payload: The ``installation``/``installation_repositories``
                payload.
        """
        repositories = payload.get("repositories") or payload.get("repositories_added") or []
        if not repositories:
            return
        installation = str(payload["installation"]["id"])
        session = self.client.session(installation)
        for repository in repositories:
            self._welcome_repository(session, str(repository["full_name"]))

    def _welcome_repository(self, session: github.Session, full_name: str) -> None:
        """Run the welcome flow for one repository.

        Args:
            session: The delivery's authenticated session.
            full_name: The repository as ``owner/repo``.
        """
        import traceback

        print(f"[welcome] start repo={full_name}")
        default_branch = session.get_repository(full_name)["default_branch"]
        head = session.get_branch_sha(full_name, default_branch)
        print(f"[welcome] default_branch={default_branch} head={head}")
        if head is None:
            print(f"[welcome] skip repo={full_name} reason=empty_repository")
            return

        # Welcome-once: both files already on the default branch means
        # the welcome PR was merged; bytes are deliberately not
        # compared, so a later pin bump is never clobbered.
        caller_on_default = session.get_contents(full_name, contract.CALLER_PATH, default_branch) is not None
        skeleton_on_default = session.get_contents(full_name, contract.CONFIG_FILENAME, default_branch) is not None
        print(f"[welcome] welcome_once_check caller_on_default={caller_on_default} skeleton_on_default={skeleton_on_default}")
        if caller_on_default and skeleton_on_default:
            print(f"[welcome] skip repo={full_name} reason=welcome_once_guard_fired")
            return

        # An open pull request from the welcome branch: redelivery of a
        # flow already in progress — change nothing.
        open_pulls = session.list_open_pulls_from(full_name, contract.WELCOME_BRANCH)
        print(f"[welcome] open_welcome_pulls={len(open_pulls)}")
        if open_pulls:
            print(f"[welcome] skip repo={full_name} reason=open_pr_exists")
            return

        # Create or heal the welcome branch at the current default
        # HEAD; healing also fixes the closed-unmerged case.
        welcome_head = session.get_branch_sha(full_name, contract.WELCOME_BRANCH)
        if welcome_head is None:
            print(f"[welcome] creating branch={contract.WELCOME_BRANCH} at head={head}")
            session.create_branch(full_name, contract.WELCOME_BRANCH, head)
        else:
            print(f"[welcome] healing branch={contract.WELCOME_BRANCH} old={welcome_head} new={head}")
            session.update_branch(full_name, contract.WELCOME_BRANCH, head)

        # Attempt to populate scaffolds from canvas files on the default branch.
        # Any exception (API error, parse failure, truncated tree) silently falls
        # back to empty scaffold bytes so the welcome PR is never blocked.
        map_bytes = rendering.scaffold_map_bytes()
        routes_bytes = rendering.scaffold_routes_bytes()
        personas_bytes = rendering.scaffold_personas_bytes()
        populated = False
        try:
            paths = session.list_tree(full_name, head)
            # The engine's canvas rule: design-export/<canvas>/<one bundle>.html.
            canvas_paths = [p for p in paths if p.count("/") == 2 and p.startswith("design-export/") and p.endswith(".html")]
            print(f"[welcome] tree_size={len(paths)} canvas_paths={canvas_paths}")
            # A short list would look complete, so an ambiguous folder stops the pre-fill.
            if len({p.rsplit("/", 1)[0] for p in canvas_paths}) != len(canvas_paths):
                raise ValueError("a canvas folder holds several .html files")
            if canvas_paths:
                titles: list[str] = []
                demos: list[str] = []
                screens: list[str] = []
                for canvas_path in canvas_paths:
                    content = session.read_file(full_name, canvas_path, head)
                    t, d, s = extract_states_data(content)
                    print(f"[welcome] extracted path={canvas_path} titles={len(t)} demos={len(d)} screens={len(s)}")
                    titles.extend(t)
                    demos.extend(d)
                    screens.extend(s)
                # Dedup across files: extract_states_data deduplicates within
                # each file, but extend() across files can re-introduce duplicates
                # when two canvases share a demo or screen slug. dict.fromkeys
                # preserves insertion order while dropping duplicates.
                titles = list(dict.fromkeys(titles))
                demos = list(dict.fromkeys(demos))
                screens = list(dict.fromkeys(screens))
                # extract_states_data already prefixes each slug with "/";
                # populated_routes_bytes adds its own "/" — strip first to prevent "//slug".
                screens_clean = list(dict.fromkeys(sc.lstrip("/") for sc in screens))
                print(f"[welcome] deduped titles={titles} demos={demos} screens={screens_clean}")
                map_bytes = rendering.populated_map_bytes(titles)
                personas_bytes = rendering.populated_personas_bytes(demos)
                routes_bytes = rendering.populated_routes_bytes(screens_clean)
                populated = True
            else:
                print("[welcome] no_canvas_found using_scaffold_fallback=True")
        except Exception:
            print(f"[welcome] prepop_exception repo={full_name}\n{traceback.format_exc()}")

        print(f"[welcome] writing files populated={populated}")
        self._write_welcome_file(session, full_name, contract.WELCOME_BRANCH, contract.CALLER_PATH, rendering.render_caller(self.config.engine_repository, self.config.engine_sha).encode("utf-8"))
        self._write_welcome_file(session, full_name, contract.WELCOME_BRANCH, contract.CONFIG_FILENAME, rendering.skeleton_bytes())
        self._write_welcome_file(session, full_name, contract.WELCOME_BRANCH, contract.MAP_PATH, map_bytes)
        self._write_welcome_file(session, full_name, contract.WELCOME_BRANCH, contract.ROUTES_PATH, routes_bytes)
        self._write_welcome_file(session, full_name, contract.WELCOME_BRANCH, contract.PERSONAS_PATH, personas_bytes)
        self._write_welcome_file(session, full_name, contract.WELCOME_BRANCH, contract.SETUP_WORKFLOW_PATH, rendering.setup_workflow_bytes())
        print(f"[welcome] files_written repo={full_name}")

        try:
            session.create_pull(
                full_name,
                contract.WELCOME_BRANCH,
                default_branch,
                contract.WELCOME_TITLE,
                contract.WELCOME_BODY,
            )
            print(f"[welcome] pr_created repo={full_name}")
        except github.ApiError as error:
            if error.status != 422:
                raise
            # GitHub's 422 covers both the lost race (the pull request
            # now exists — the state we wanted) and "no commits
            # between branches". Only the first is success; the second
            # would loop redeliveries silently, so it re-raises.
            if session.list_open_pulls_from(full_name, contract.WELCOME_BRANCH):
                print(f"[welcome] pr_already_exists repo={full_name}")
                return
            raise

    def _write_welcome_file(
        self,
        session: github.Session,
        full_name: str,
        branch: str,
        path: str,
        content: bytes,
    ) -> None:
        """Write one welcome file on the welcome branch, updating when present.

        Args:
            session: The delivery's authenticated session.
            full_name: The repository as ``owner/repo``.
            branch: The welcome branch.
            path: The file's path.
            content: The file's bytes.
        """
        existing = session.get_contents(full_name, path, branch)
        session.write_file(
            full_name,
            branch,
            path,
            content,
            contract.WELCOME_TITLE,
            blob_sha=existing["sha"] if existing else None,
        )

    # -- Flow: dispatch (R-H2) -----------------------------------------

    def dispatch(self, payload: dict) -> None:
        """Dispatch the caller for a configured pull request, else stay silent.

        Args:
            payload: The ``pull_request`` payload.
        """
        pull_request = payload["pull_request"]
        head_repo = pull_request.get("head", {}).get("repo") or {}
        if head_repo.get("fork"):
            # Fork pull requests get no dispatch and no comment (v1).
            return
        full_name = str(payload["repository"]["full_name"])
        installation = str(payload["installation"]["id"])
        number = str(payload.get("number", pull_request["number"]))
        session = self.client.session(installation)

        default_branch = session.get_repository(full_name)["default_branch"]
        # Unconfigured repositories stay silent: no config on the
        # default branch, no dispatch, no comment (R-H2).
        if session.get_contents(full_name, contract.CONFIG_FILENAME, default_branch) is None:
            return

        # Idempotency under redelivery: a run of the caller for this
        # head already exists (any status) — dispatch nothing.
        # DC-26 F8: app-dispatched runs record head_sha = default branch
        # tip, not the PR head SHA, so this filter never finds them.
        # The reusable workflow's concurrency group (cancel-in-progress)
        # bounds re-dispatches; correctness is preserved.
        head_sha = str(pull_request["head"]["sha"])
        for run in session.list_runs_for_head(full_name, head_sha):
            if run.get("path") == contract.CALLER_PATH:
                return

        inputs = {
            "installation_id": installation,
            "repository": full_name,
            "pull_request_number": number,
            "pull_request_head_sha": head_sha,
        }
        marker_text = contract.marker(installation, full_name, number)
        try:
            session.dispatch_workflow(
                full_name,
                contract.CALLER_PATH.rsplit("/", 1)[-1],
                default_branch,
                inputs,
            )
        except github.ApiError:
            # The dispatch failed — the workflow file is renamed or
            # gone. R-H2/R-H7: the PR gets the failure line naming it.
            self._post_or_update(session, full_name, int(number), contract.missing_workflow_line(marker_text))

    # -- Flow: the verdict (R-H3, R-H7) ---------------------------------

    def verdict(self, payload: dict) -> None:
        """Post the run's verdict, its failure line, or nothing.

        Args:
            payload: The ``workflow_run`` ``completed`` payload.
        """
        run = payload["workflow_run"]
        if run.get("path") != contract.CALLER_PATH:
            # Any other workflow's run is ignored outright, even one
            # uploading artifacts under our names.
            return
        sender = (payload.get("sender") or {}).get("login")
        if sender != self.config.app_bot_login:
            # The origin gate: only runs the receiver dispatched (the
            # app bot is the triggering user) may mint a comment. A
            # writer's manual dispatch, or an unresolvable sender
            # (``ghost``), fails closed (R5).
            return

        full_name = str(payload["repository"]["full_name"])
        installation = str(payload["installation"]["id"])
        session = self.client.session(installation)

        resolved = self._resolve_pull_request(session, payload)
        if resolved is None:
            # No source could name the pull request: log-and-silence is
            # the rule (a forged or corrupted record must never move
            # another PR's comment).
            print(f"receiver: could not resolve the pull request for run {run.get('id')}")
            return
        number, head_current = resolved

        artifact_state, content = self._fetch_comment_artifact(session, full_name, int(run["id"]))
        decision = verdict_module.decide(
            origin_is_app=True,
            head_current=head_current,
            conclusion=run.get("conclusion"),
            artifact=artifact_state,
        )
        if decision is verdict_module.Decision.SILENT:
            return
        marker_text = contract.marker(installation, full_name, str(number))
        if decision is verdict_module.Decision.POST_VERDICT:
            body = content
        elif decision is verdict_module.Decision.POST_FAILURE:
            body = contract.failure_line(marker_text, str(run.get("html_url", "")))
        else:
            body = contract.fallback_line(marker_text, str(run.get("html_url", "")))
        self._post_or_update(session, full_name, number, body)

    def _resolve_pull_request(self, session: github.Session, payload: dict) -> tuple[int, str] | None:
        """Resolve the delivery's run to its pull request, through three sources.

        The correlation record comes first (the workflow's own upload,
        validated against the signed delivery); then the dispatch
        inputs if they surfaced in the payload (DC-26 hedge); then the
        caller's run-name. Each source also carries the head SHA the
        run was dispatched for, which decides staleness against the
        pull request's current head.

        Args:
            session: The delivery's authenticated session.
            payload: The ``workflow_run`` payload.

        Returns:
            ``(number, dispatch_head_sha)``, or ``None`` when no
            source resolves; the caller checks the pull request still
            exists.
        """
        run = payload["workflow_run"]
        full_name = str(payload["repository"]["full_name"])

        record = self._load_correlation_record(session, payload)
        candidates: list[tuple[int, str]] = []
        if record is not None:
            candidates.append((int(record["pull_request_number"]), str(record["pull_request_head_sha"])))
        # DC-26 F5: inputs are NOT present in the workflow_run payload
        # (GitHub REST API schema has no inputs field on the run object).
        # This branch is a no-op in practice; kept for forward compatibility.
        inputs = run.get("inputs") or {}
        if isinstance(inputs, dict) and str(inputs.get("pull_request_number", "")).isdigit():
            candidates.append(
                (int(inputs["pull_request_number"]), str(inputs.get("pull_request_head_sha", "")))
            )
        run_name = _RUN_NAME.search(str(run.get("name", "")))
        if run_name:
            candidates.append((int(run_name.group(1)), run_name.group(2)))

        # A source counts when its pull request still exists. Staleness
        # compares the PR's current head with the head the run was
        # dispatched for — the source's head SHA (record, surfaced
        # inputs, run-name), not the webhook's head_sha, whose value
        # for a dispatched run is a DC-26 fact; when a naming source
        # carries no head, the webhook's fills in.
        webhook_head = str(run.get("head_sha", ""))
        for number, dispatch_head_sha in candidates:
            pull = session.get_pull(full_name, number)
            if pull is None:
                continue
            head_current = str(pull["head"]["sha"]) == (dispatch_head_sha or webhook_head)
            return number, head_current
        return None

    def _load_correlation_record(self, session: github.Session, payload: dict) -> dict | None:
        """Download and validate the run's correlation record, if any.

        Args:
            session: The delivery's authenticated session.
            payload: The ``workflow_run`` payload.

        Returns:
            The validated record, or ``None`` when there is none or it
            fails validation.
        """
        run = payload["workflow_run"]
        full_name = str(payload["repository"]["full_name"])
        installation = str(payload["installation"]["id"])
        try:
            artifacts = session.list_artifacts(full_name, int(run["id"]))
        except github.ApiError:
            return None
        artifact = next((a for a in artifacts if a.get("name") == contract.CORRELATION_ARTIFACT), None)
        if artifact is None:
            return None
        try:
            archive = zipfile.ZipFile(io.BytesIO(session.get_bytes(f"/repos/{full_name}/actions/artifacts/{artifact['id']}/zip")))
            record = json.loads(archive.read(contract.CORRELATION_FILE).decode("utf-8"))
        except (github.ApiError, KeyError, ValueError, zipfile.BadZipFile):
            return None
        if records_module.validate(record):
            return None
        if not records_module.matches_delivery(
            record,
            installation_id=installation,
            repository=full_name,
            run_id=int(run["id"]),
        ):
            return None
        return record

    def _fetch_comment_artifact(self, session: github.Session, full_name: str, run_id: int) -> tuple[Any, str | None]:
        """Download the run's comment artifact and classify its state.

        Args:
            session: The delivery's authenticated session.
            full_name: The repository as ``owner/repo``.
            run_id: The workflow run's id.

        Returns:
            ``(state, content)`` — the :mod:`verdict` artifact state
            and the decoded ``comment.md`` text when present.
        """
        try:
            artifacts = session.list_artifacts(full_name, run_id)
        except github.ApiError:
            return verdict_module.Artifact.DOWNLOAD_FAILED, None
        artifact = next((a for a in artifacts if a.get("name") == contract.COMMENT_ARTIFACT), None)
        if artifact is None:
            return verdict_module.Artifact.MISSING, None
        try:
            archive = zipfile.ZipFile(io.BytesIO(session.get_bytes(f"/repos/{full_name}/actions/artifacts/{artifact['id']}/zip")))
            raw = archive.read(contract.COMMENT_FILE)
        except github.ApiError:
            return verdict_module.Artifact.DOWNLOAD_FAILED, None
        except (KeyError, zipfile.BadZipFile):
            return verdict_module.Artifact.CORRUPT_ZIP, None
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            return verdict_module.Artifact.UNDECODABLE, None
        if len(text) > contract.COMMENT_BODY_LIMIT:
            return verdict_module.Artifact.OVERSIZE, None
        return verdict_module.Artifact.PRESENT, text

    def _post_or_update(self, session: github.Session, full_name: str, number: int, body: str) -> None:
        """Post the receiver's comment, updating its existing one in place.

        The receiver's comment is found by the machine marker and its
        author: only the app bot's own comments are updated, so a
        pasted marker in a human comment is never replaced.

        Args:
            session: The delivery's authenticated session.
            full_name: The repository as ``owner/repo``.
            number: The pull request number.
            body: The exact comment body to post.
        """
        comments = session.list_comments(full_name, number)
        existing = contract.find_marked_comment(
            comments,
            session.installation_id,
            full_name,
            str(number),
            author_login=self.config.app_bot_login,
        )
        if existing is not None:
            session.update_comment(full_name, existing, body)
        else:
            session.post_comment(full_name, number, body)

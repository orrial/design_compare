"""A small app server for the campaign, with named failure modes (DC-33, stage 1; R-1b).

``python app_server.py PORT --directory DIR [--mode MODE]`` serves a folder on
127.0.0.1 like ``python -m http.server``, and can also misbehave in one named
way, so the campaign can prove what the engine does when a real app does:

* ``static``: the default, a plain file server.
* ``login-required``: a mapped route (under ``/s/``) without the cookie
  ``session=ok`` is answered with a redirect to ``/login/``, which is a real page.
* ``hang``: every connection is accepted and no request is ever answered.
* ``die-on-route=PATH``: the process exits with code 3 the moment PATH is
  requested, before it answers. Tying the death to one route keeps the failing
  screen fixed whatever else the browser asks for (it re-requests the favicon).

Standard library only, like the engine. Fixture tooling for tests.
"""

from __future__ import annotations

import argparse
import functools
import http.server
import os
import sys
import time
from pathlib import Path

#: The exit code of an app that died on its named route.
DIED = 3
#: The page a refused login lands on: a real document with a ``main``.
_LOGIN_PAGE = b"<!doctype html><html><head><title>sign in</title></head><body><main><h1>sign in</h1></main></body></html>"


class _Handler(http.server.SimpleHTTPRequestHandler):
    """Serve a folder, and misbehave in the mode the server was started with."""

    #: The mode name; set on the class by :func:`_handler_for`.
    mode = "static"
    #: The route that kills the process in ``die-on-route`` mode.
    fatal_route = ""

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - the base class's signature
        """Say nothing: the campaign reads the engine's output, not the server's.

        Args:
            format: The log line's format (unused).
            *args: The log line's values (unused).
        """

    def do_GET(self) -> None:  # noqa: N802 - the base class's name
        """Answer one GET according to the mode.

        In ``hang`` mode the request is never answered. In ``die-on-route`` mode the process
        exits when the named route is asked for. In ``login-required`` mode a mapped route
        without the cookie is redirected. Everything else is a plain file answer.
        """
        if self.mode == "hang":
            # Never answer; sleeping in this request's own thread keeps the port open for others.
            while True:
                time.sleep(3600)
        if self.mode == "die-on-route" and self.path == self.fatal_route:
            # No clean shutdown: an app that crashes does not say goodbye.
            os._exit(DIED)
        if self.mode == "login-required":
            if self.path == "/login/":
                self._send(200, _LOGIN_PAGE)
                return
            if self.path.startswith("/s/") and "session=ok" not in (self.headers.get("Cookie") or ""):
                self.send_response(302)
                self.send_header("Location", "/login/")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
        super().do_GET()

    def _send(self, status: int, body: bytes) -> None:
        """Send a small HTML answer.

        Args:
            status: The HTTP status.
            body: The document.
        """
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def _parse_mode(text: str) -> tuple[str, str]:
    """Split a mode argument into its name and its value.

    Args:
        text: ``static``, ``login-required``, ``hang`` or ``die-on-route=PATH``.

    Returns:
        The mode's name and its value (the route; empty for the others).

    Raises:
        ValueError: When the mode is not one of the four.
    """
    name, _, value = text.partition("=")
    if name not in {"static", "login-required", "hang", "die-on-route"} or (name == "die-on-route") != bool(value):
        raise ValueError(f"unknown mode {text!r}: use static, login-required, hang or die-on-route=PATH")
    return name, value


def main(argv: list[str] | None = None) -> int:
    """Serve until killed.

    Args:
        argv: The arguments; the process's own when omitted.

    Returns:
        2 when the mode is unknown; otherwise the call does not return.
    """
    parser = argparse.ArgumentParser(description="The campaign's app server.")
    parser.add_argument("port", type=int)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--mode", default="static")
    args = parser.parse_args(argv)
    try:
        name, value = _parse_mode(args.mode)
    except ValueError as error:
        print(f"app_server: {error}", file=sys.stderr)
        return 2
    handler = type("_Configured", (_Handler,), {"mode": name, "fatal_route": value})
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", args.port), functools.partial(handler, directory=str(args.directory))
    )
    server.daemon_threads = True
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

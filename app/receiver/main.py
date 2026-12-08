"""The design-compare receiver service's entry point.

Builds the receiver from the environment and serves GitHub's webhooks
over HTTP (Cloud Run in production; any environment elsewhere). The
HTTP edge is deliberately small: verify the signature (401 on
failure), run the flow synchronously, answer 2XX, and map unexpected
errors to 5XX (R9) so GitHub marks the delivery failed and manual
redelivery can recover it.
"""

from __future__ import annotations

import os
import sys
import traceback
from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import github
import handlers
import settings as config_module


def build_receiver(config: config_module.Config) -> handlers.Receiver:
    """Build the receiver application from a configuration.

    Args:
        config: The validated deployment configuration.

    Returns:
        The receiver with a real GitHub client.
    """
    return handlers.Receiver(
        config,
        github.Client(config.api_base_url, config.app_id, config.private_key),
    )


def make_edge(receiver: handlers.Receiver) -> type[BaseHTTPRequestHandler]:
    """Build the HTTP edge handler class for a receiver.

    Args:
        receiver: The receiver application.

    Returns:
        A handler class serving ``POST /webhook`` and
        ``GET /healthz``.
    """

    class Edge(BaseHTTPRequestHandler):
        """Serve webhook deliveries and health probes."""

        def do_GET(self) -> None:  # noqa: N802 - the base class's spelling
            """Answer health probes."""
            if self.path == "/healthz":
                self._answer(200, b"ok")
                return
            self._answer(404, b"")

        def do_POST(self) -> None:  # noqa: N802
            """Serve one delivery: gate, flow, status."""
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length) if length else b""
            try:
                receiver.accept(
                    self.headers.get("x-github-event", ""),
                    body,
                    self.headers.get("x-hub-signature-256"),
                )
                self._answer(200, b"")
            except handlers.Rejected:
                self._answer(401, b"")
            except Exception:
                # R9: an unexpected error answers 5XX (the delivery is
                # marked failed and can be redelivered) and logs the
                # cause to stdout, never to the response.
                traceback.print_exc(file=sys.stdout)
                self._answer(500, b"")

        def _answer(self, status: int, body: bytes) -> None:
            """Send a response.

            Args:
                status: The HTTP status code.
                body: The response body.
            """
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if body:
                self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            """Stay quiet; errors print their own tracebacks."""
            return None

    return Edge


def main() -> None:
    """Load the configuration and serve until stopped."""
    config = config_module.load(os.environ)
    receiver = build_receiver(config)
    server = ThreadingHTTPServer(("0.0.0.0", config.port), make_edge(receiver))
    print(f"receiver: serving on port {config.port}")
    server.serve_forever()


if __name__ == "__main__":
    main()

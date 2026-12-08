"""A payment service for the tests of the shop: a local HTTP server that charges whoever asks."""

from __future__ import annotations

import threading
import urllib.parse
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer


@dataclass(slots=True, eq=False)
class PaymentService:
    """A running payment service: its address, and whether it answers its health check."""

    url: str
    healthy: bool


@contextmanager
def payment_service() -> Iterator[PaymentService]:
    """Run a payment service on a free local port for the duration of the block."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers["Content-Length"])
            form = urllib.parse.parse_qs(self.rfile.read(length).decode("utf-8"))
            self._answer(HTTPStatus.OK, f"pay-{form['customer'][0]}-{form['amount'][0]}")

        def do_GET(self) -> None:
            if service.healthy:
                self._answer(HTTPStatus.OK, "ok")
            else:
                self._answer(HTTPStatus.INTERNAL_SERVER_ERROR, "out of order")

        def _answer(self, status: HTTPStatus, text: str) -> None:
            body = text.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            del format, args  # the tests are not interested in the access log

    server = HTTPServer(("127.0.0.1", 0), Handler)
    service = PaymentService(f"http://127.0.0.1:{server.server_port}", True)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        yield service
    finally:
        server.shutdown()
        thread.join()
        server.server_close()

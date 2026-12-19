"""Zero-dependency local HTTP server forwarding requests to lambda_function.lambda_handler."""

from __future__ import annotations

import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from lambda_function import lambda_handler

PORT = int(os.environ.get("PORT", "8000"))


class ShaadiRequestHandler(BaseHTTPRequestHandler):
    def _dispatch(self) -> None:
        parsed = urlparse(self.path)
        content_len = int(self.headers.get("Content-Length", "0") or "0")
        body_bytes = self.rfile.read(content_len) if content_len > 0 else b""
        query_params = {k: v[0] for k, v in parse_qs(parsed.query).items()}

        event = {
            "httpMethod": self.command,
            "path": parsed.path,
            "rawPath": parsed.path,
            "queryStringParameters": query_params,
            "headers": {k.lower(): v for k, v in self.headers.items()},
            "body": body_bytes.decode("utf-8") if body_bytes else "",
            "requestContext": {
                "http": {
                    "method": self.command,
                    "path": parsed.path,
                }
            },
        }

        resp = lambda_handler(event, None)
        status_code = int(resp.get("statusCode", 200))
        headers = resp.get("headers") or {}
        body = (resp.get("body") or "").encode("utf-8")

        self.send_response(status_code)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        self._dispatch()

    def do_POST(self) -> None:
        self._dispatch()

    def do_OPTIONS(self) -> None:
        self._dispatch()

    def log_message(self, format: str, *args: object) -> None:
        print(f"[ShaadiAPI] {self.address_string()} - {format % args}")


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", PORT), ShaadiRequestHandler)
    print(f"Shaadi Seating Solver API listening on http://localhost:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()

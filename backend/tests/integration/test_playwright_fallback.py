from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from signal_stack.infrastructure.crawling.fetcher import PoliteWebFetcher


class _JsSpaHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/robots.txt":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"User-agent: *\nAllow: /\n")
            return

        html = (
            b"<!doctype html><html><head><title>SPA Demo</title></head>"
            b'<body><div id="root"></div>'
            b"<script>document.getElementById('root').innerText = "
            b"'Rendered by headless Chromium for JS-heavy Signal Stack verification.';"
            b"</script></body></html>"
        )
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(html)

    def log_message(self, format: str, *args: object) -> None:
        return


async def test_playwright_fallback_renders_js_spa() -> None:
    server = HTTPServer(("127.0.0.1", 0), _JsSpaHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        fetcher = PoliteWebFetcher(min_host_delay_seconds=0.0, enable_playwright_fallback=True)
        page = await fetcher.fetch_page(f"http://127.0.0.1:{port}/spa")
        assert page.status_code == 200
        assert "Rendered by headless Chromium" in page.text
    finally:
        server.shutdown()
        server.server_close()

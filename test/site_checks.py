"""Verify the static export at a repository-style URL prefix."""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from stage_site import stage_site


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


def main():
    with TemporaryDirectory() as directory, sync_playwright() as playwright:
        website = Path(directory) / "relay-heat"
        stage_site(website)
        expected = {".nojekyll", "index.html", "style.css", "rules.js", "app.js"}
        assert {path.name for path in website.iterdir()} == expected

        handler = partial(QuietHandler, directory=directory)
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        with server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}/relay-heat/"
                browser = playwright.chromium.launch(channel="msedge")
                page = browser.new_page()
                loaded = []
                page.context.on("response", lambda response: loaded.append((response.url, response.status)))
                page.goto(url)
                with page.expect_popup() as popup:
                    page.get_by_role("link", name="Live display").click()
                display = popup.value
                expect(display.locator("#live-state")).to_have_text("Waiting for a player")
                page.get_by_role("button", name="Start relay").click()
                expect(display.locator("#live-state")).to_have_text("Relay in progress")
                for asset in ["style.css", "rules.js", "app.js"]:
                    assert (url + asset, 200) in loaded
                assert all(request.startswith(url) for request, _ in loaded)
                browser.close()
            finally:
                server.shutdown()
                thread.join()

    print("PASS static export, prefixed assets, popup and live sync")


if __name__ == "__main__":
    main()

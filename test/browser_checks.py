"""Run browser handoff, score persistence, input and narrow-layout checks."""

import argparse
import re
from contextlib import contextmanager
from pathlib import Path
from threading import Thread
from http.server import ThreadingHTTPServer
from urllib.request import urlopen
from urllib.error import HTTPError
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kiosk import KioskHandler


@contextmanager
def local_server():
    with ThreadingHTTPServer(("127.0.0.1", 0), KioskHandler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/"
        finally:
            server.shutdown()
            thread.join()


def check_kiosk_access(origin):
    try:
        urlopen(origin + "kiosk.py", timeout=5)
    except HTTPError as error:
        assert error.code == 404
    else:
        raise AssertionError("The kiosk served an off-list file")


def bank_round(page, initials):
    expect(page.get_by_role("heading", name="Bank it before you burn it.")).to_be_visible()
    page.get_by_role("button", name="Start relay").click()
    expect(page.locator("#signal-label")).to_have_text("Signal 1 / 15")
    expect(page.locator("#banked")).to_have_text("0")
    expect(page.locator("#heat-number")).to_have_text("0 / 6")
    page.keyboard.press("ArrowLeft")
    cargo = page.locator("#cargo").inner_text()
    assert int(cargo) > 0
    page.keyboard.down("ArrowRight")
    page.keyboard.down("ArrowRight")
    page.keyboard.up("ArrowRight")
    expect(page.locator("#cargo")).to_have_text(cargo)
    page.clock.run_for(3_000)
    expect(page.locator("#signal-label")).to_have_text("Signal 2 / 15")
    page.keyboard.press("Space")
    expect(page.locator("#banked")).to_have_text(cargo)
    expect(page.locator("#cargo")).to_have_text("0")
    page.clock.fast_forward(42_100)
    expect(page.locator("#final-score")).to_have_text(cargo)

    page.locator("#initials").fill("!")
    page.get_by_role("button", name="Save score").click()
    expect(page.locator("#save-note")).to_have_text(re.compile("Enter one to three"))
    page.locator("#initials").fill(initials)
    page.get_by_role("button", name="Save score").click()
    expect(page.locator("#score-form")).to_be_hidden()
    page.get_by_role("button", name="Next player").click()
    return cargo


def check_handoffs(browser, origin):
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    external = []

    def local_only(route):
        if route.request.url.startswith(origin):
            route.continue_()
        else:
            external.append(route.request.url)
            route.abort()

    context.route("**/*", local_only)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.clock.install(time="2026-12-01T12:00:00Z")
    page.goto(origin)
    display = context.new_page()
    display.goto(origin + "?display=1")
    expect(display.locator(".game")).to_be_hidden()

    for index in range(12):
        bank_round(page, f"P{index:02d}")
    expect(display.locator("#leaderboard li")).to_have_count(8)
    expect(display.locator("#leaderboard li").first).to_contain_text("P00")
    page.reload()
    expect(page.locator("#leaderboard li")).to_have_count(8)
    assert not external, external
    assert not errors, errors
    context.close()


def check_mobile(browser, origin):
    page = browser.new_page(viewport={"width": 320, "height": 640}, has_touch=True)
    page.goto(origin)
    width = "document.documentElement.scrollWidth <= window.innerWidth"
    assert page.evaluate(width)
    overflow = page.get_by_role("button", name="Start relay")
    overflow.tap()
    expect(page.locator("#arena")).to_be_visible()
    assert page.evaluate(width)
    page.locator("#left").tap()
    expect(page.locator("#cargo")).to_have_text(re.compile("^[1-9]"))
    page.close()


def check_storage_denial(browser, origin):
    page = browser.new_page()
    page.add_init_script("Storage.prototype.setItem = () => { throw new Error('blocked'); };")
    page.clock.install(time="2026-12-01T12:00:00Z")
    page.goto(origin)
    amount = bank_round(page, "MEM")
    expect(page.locator("#leaderboard li").first).to_contain_text(f"MEM{amount}")
    page.reload()
    expect(page.locator("#leaderboard li")).to_have_count(0)
    page.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", default="msedge")
    args = parser.parse_args()
    with local_server() as origin, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=args.channel)
        check_kiosk_access(origin)
        print("PASS kiosk allow-list")
        check_handoffs(browser, origin)
        print("PASS 12 sequential handoffs, key hold, deadline, separate display, reload and offline requests")
        check_mobile(browser, origin)
        print("PASS 320 px layout and touch controls")
        check_storage_denial(browser, origin)
        print("PASS storage denial falls back to the current tab")
        browser.close()


if __name__ == "__main__":
    main()

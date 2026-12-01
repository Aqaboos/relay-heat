"""Verify the live display from two browser tabs without internet access."""

import argparse
import re
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from browser_checks import local_server

IDLE = "Waiting for a player"
ACTIVE = "Relay in progress"
FINISHED = "Relay complete"


def expect_metric(display, metric, value):
    digits = re.escape(str(value))
    expect(display.locator(f"#live-{metric}")).to_have_text(
        re.compile(rf"^\s*(?:[^\d\n]+)?{digits}(?:\s*/\s*\d+)?\s*$")
    )


def kiosk_value(kiosk, selector):
    return int(kiosk.locator(selector).inner_text().replace(",", ""))


def check_live_display(browser, origin):
    expected_origin = urlsplit(origin)
    external_requests = []
    page_errors = []
    context = browser.new_context(viewport={"width": 1280, "height": 800})

    def local_only(route):
        url = urlsplit(route.request.url)
        if (url.scheme, url.netloc) == (expected_origin.scheme, expected_origin.netloc):
            route.continue_()
        else:
            external_requests.append(route.request.url)
            route.abort()

    def open_page(url, use_clock=False):
        page = context.new_page()
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        if use_clock:
            page.clock.install(time="2026-12-01T12:00:00Z")
        page.goto(url)
        return page

    context.route("**/*", local_only)
    try:
        display = open_page(origin + "?display=1", use_clock=True)
        expect(display.locator(".game")).to_be_hidden()
        expect(display.locator("#live-state")).to_have_text(IDLE)
        expect(display.locator("#live-stats")).to_be_hidden()

        kiosk = open_page(origin)
        kiosk.get_by_role("button", name="Start relay").click()
        heated_route = kiosk.locator(".route", has_text=re.compile(r"Heat \+\d+")).first
        heated_route.click()
        cargo = kiosk_value(kiosk, "#cargo")
        heat = int(kiosk.locator("#heat-number").inner_text().split("/")[0])
        assert cargo > 0 and heat > 0, (cargo, heat)
        expect(display.locator("#live-state")).to_have_text(ACTIVE)
        expect_metric(display, "cargo", cargo)
        expect_metric(display, "heat", heat)

        late_display = open_page(origin + "?display=1")
        kiosk.clock.run_for(500)
        expect(late_display.locator("#live-state")).to_have_text(ACTIVE)
        expect(late_display.locator("#live-stats")).to_be_visible()
        expect_metric(late_display, "cargo", cargo)
        expect_metric(late_display, "heat", heat)
        expect_metric(late_display, "banked", 0)
        print("PASS idle display, route heat/cargo, and a spectator tab joining mid-round")

        context.set_offline(True)
        shown_time = late_display.locator("#live-clock").inner_text()
        kiosk.clock.run_for(3_000)
        expect(late_display.locator("#live-clock")).not_to_have_text(shown_time)
        signal = int(re.search(r"\d+", kiosk.locator("#signal-label").inner_text())[0])
        assert signal >= 2, signal
        expect_metric(late_display, "signal", signal)
        kiosk.get_by_role("button", name=re.compile(r"^Bank\b")).click()
        expect_metric(late_display, "banked", cargo)
        expect_metric(late_display, "cargo", 0)
        expect_metric(late_display, "heat", 0)
        print("PASS countdown, signal and bank updates with browser network offline")

        kiosk.clock.fast_forward(45_000)
        expect(kiosk.locator("#final-score")).to_have_text(str(cargo))
        expect(late_display.locator("#live-state")).to_have_text(FINISHED)
        kiosk.locator("#initials").fill("QA")
        kiosk.get_by_role("button", name="Save score").click()
        expect(late_display.locator("#leaderboard li").first).to_contain_text("QA")
        kiosk.get_by_role("button", name="Next player").click()
        expect(late_display.locator("#live-state")).to_have_text(IDLE)
        expect(late_display.locator("#live-stats")).to_be_hidden()
        print("PASS final result, saved local score, and next-player handoff")

        kiosk.get_by_role("button", name="Start relay").click()
        expect(late_display.locator("#live-state")).to_have_text(ACTIVE)
        expect_metric(late_display, "banked", 0)
        kiosk.close()
        expect(late_display.locator("#live-state")).to_have_text(IDLE, timeout=7_000)
        expect(late_display.locator("#live-stats")).to_be_hidden()
        expect(late_display.locator("#leaderboard li").first).to_contain_text("QA")
        assert not external_requests, external_requests
        assert not page_errors, page_errors
        print("PASS stale publisher clears live metrics and preserves the leaderboard")
    finally:
        context.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", default="msedge")
    args = parser.parse_args()
    with local_server() as origin, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=args.channel)
        try:
            check_live_display(browser, origin)
        finally:
            browser.close()


if __name__ == "__main__":
    main()

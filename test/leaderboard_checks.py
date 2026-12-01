"""Check legacy leaderboard migration and two-tab booth scoring."""

import argparse
import json
from datetime import datetime, timedelta, timezone

from playwright.sync_api import expect, sync_playwright

from browser_checks import bank_round, local_server


LEGACY_KEY = "relay-heat:scores:v1"
SCORE_KEY = "relay-heat:scores:v2"
BOOTH_NOON = datetime(2026, 12, 1, 9, tzinfo=timezone.utc)


def check_rankings(browser, origin):
    context = browser.new_context(timezone_id="Asia/Riyadh")
    try:
        kiosk = context.new_page()
        kiosk.clock.install(time=BOOTH_NOON)
        display = context.new_page()
        today = int(BOOTH_NOON.timestamp() * 1_000)
        yesterday = int((BOOTH_NOON - timedelta(days=1)).timestamp() * 1_000)
        legacy = [
            {
                "initials": f"A{index:02}",
                "score": 1_000 + index,
                "recordedAt": today - 60_000 if index == 0 else yesterday,
            }
            for index in range(8)
        ]
        kiosk.add_init_script(
            f"if (localStorage.getItem({json.dumps(LEGACY_KEY)}) === null) "
            f"localStorage.setItem({json.dumps(LEGACY_KEY)}, {json.dumps(json.dumps(legacy))});"
        )
        for page, url in ((kiosk, origin), (display, origin + "?display=1")):
            page.goto(url)
            expect(page.get_by_role("button", name="Today")).to_have_attribute("aria-pressed", "true")
            rows = page.locator("#leaderboard li")
            expect(rows).to_have_count(1)
            expect(rows.first.get_by_text("A00", exact=True)).to_be_visible()

        before_round = kiosk.evaluate("Date.now()")
        new_score = int(bank_round(kiosk, "NEW"))
        after_save = kiosk.evaluate("Date.now()")
        expect(display.locator("#leaderboard li")).to_have_count(2)
        for page in (kiosk, display):
            rows = page.locator("#leaderboard li")
            expect(rows).to_have_count(2)
            expect(rows.nth(1).get_by_text("NEW", exact=True)).to_be_visible()
            all_time = page.get_by_role("button", name="All time")
            all_time.click()
            expect(all_time).to_have_attribute("aria-pressed", "true")
            expect(rows).to_have_count(8)
            expect(rows.first.get_by_text("A07", exact=True)).to_be_visible()
            expect(rows.last.get_by_text("A00", exact=True)).to_be_visible()
            expect(rows.get_by_text("NEW", exact=True)).to_have_count(0)
            page.get_by_role("button", name="Today").click()

        stored = kiosk.evaluate("key => JSON.parse(localStorage.getItem(key))", SCORE_KEY)
        assert len(stored) == 9
        assert all(entry in stored for entry in legacy)
        saved = next(entry for entry in stored if entry["initials"] == "NEW")
        assert saved["score"] == new_score
        assert before_round <= saved["recordedAt"] <= after_save

        kiosk.reload()
        expect(kiosk.locator("#leaderboard li")).to_have_count(2)
        expect(kiosk.locator("#leaderboard").get_by_text("NEW", exact=True)).to_be_visible()
        print("PASS legacy scores migrate and a lower daily result persists and syncs across tabs")

        display.clock.fast_forward(12 * 60 * 60 * 1_000 + 1_000)
        expect(display.locator("#leaderboard li")).to_have_count(0)
        display.get_by_role("button", name="All time").click()
        expect(display.locator("#leaderboard li")).to_have_count(8)
        print("PASS the open display switches its Today board at local midnight")
    finally:
        context.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", default="msedge")
    args = parser.parse_args()
    with local_server() as origin, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=args.channel)
        try:
            check_rankings(browser, origin)
        finally:
            browser.close()


if __name__ == "__main__":
    main()

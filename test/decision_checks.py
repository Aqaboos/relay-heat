"""Check pre-action route and bank information against actual browser outcomes."""

import argparse
import re

from playwright.sync_api import expect, sync_playwright

from browser_checks import local_server

HEAT = re.compile(r"^Heat\s+(\d+)\s*/\s*6\s+after route\.?$", re.I)
OVERLOAD = re.compile(r"\boverheats\b.*\blose\s+([\d,]+)\s+points?\b", re.I)
POINTS = re.compile(r"\+\s*([\d,]+)\s*(?:pts?|points?)\b", re.I)
BUZZER = re.compile(r"unbanked\s+at\s+the\s+buzzer", re.I)
ROUTES = (("#left", "ArrowLeft"), ("#right", "ArrowRight"))


def start_round(browser, origin):
    page = browser.new_page(viewport={"width": 1152, "height": 768})
    page.clock.install(time="2026-01-01T00:00:00Z")
    page.goto(origin)
    page.clock.pause_at("2026-01-01T00:01:00Z")
    page.get_by_role("button", name="Start relay").press("Enter")
    expect(page.locator("#signal-label")).to_have_text("Signal 1 / 15")
    return page


def read_number(page, selector):
    return int(page.locator(selector).inner_text().strip().replace(",", ""))


def bank_offer(page, value):
    amount = r"(?:\s+0)?" if value == 0 else rf"\s+{value:,}"
    expect(page.locator(".bank-label")).to_have_text(
        re.compile(rf"^\s*Bank{amount}\s*$", re.I)
    )


def get_forecasts(page):
    for selector, key in ROUTES:
        route = page.locator(selector)
        outcome = route.locator(".route-outcome").inner_text().strip()
        yield route, key, outcome


def choose_safe_route(page, forecast):
    route, key, outcome = forecast
    heat = HEAT.fullmatch(outcome)
    points = POINTS.search(route.locator(".route-stats").inner_text())
    assert heat and points, (outcome, route.inner_text())
    previous_cargo = read_number(page, "#cargo")
    new_cargo = previous_cargo + int(points[1].replace(",", ""))
    page.keyboard.press(key)
    expect(page.locator("#heat-number")).to_have_text(f"{heat[1]} / 6")
    expect(page.locator("#cargo")).to_have_text(f"{new_cargo:,}")
    return new_cargo


def advance_signal(page, signal):
    page.clock.run_for(3_020)
    expect(page.locator("#signal-label")).to_have_text(f"Signal {signal} / 15")


def check_forecast_and_overload(browser, origin):
    page = start_round(browser, origin)
    try:
        bank_offer(page, 0)
        forecasts = list(get_forecasts(page))
        first_warm_route = max(forecasts, key=lambda route: int(HEAT.fullmatch(route[2])[1]))
        first_cargo = choose_safe_route(page, first_warm_route)
        first_heat = page.locator("#heat-number").inner_text()

        quiet_key = "ArrowRight" if first_warm_route[1] == "ArrowLeft" else "ArrowLeft"
        page.keyboard.press(quiet_key)
        page.keyboard.press("Space")
        expect(page.locator("#cargo")).to_have_text(f"{first_cargo:,}")
        expect(page.locator("#heat-number")).to_have_text(first_heat)
        expect(page.locator("#banked")).to_have_text("0")

        advance_signal(page, 2)
        bank_offer(page, first_cargo)
        for _, _, outcome in get_forecasts(page):
            overload = OVERLOAD.search(outcome)
            if overload:
                assert int(overload[1].replace(",", "")) == first_cargo
        page.keyboard.press("Space")
        expect(page.locator("#banked")).to_have_text(f"{first_cargo:,}")
        expect(page.locator("#cargo")).to_have_text("0")
        expect(page.locator("#heat-number")).to_have_text("0 / 6")

        advance_signal(page, 3)
        for signal in range(3, 9):
            forecasts = list(get_forecasts(page))
            risky = [(route, key, OVERLOAD.search(outcome)) for route, key, outcome in forecasts
                     if OVERLOAD.search(outcome)]
            cargo = read_number(page, "#cargo")
            if risky and cargo:
                route, key, loss = risky[0]
                original_warning = route.locator(".route-outcome").inner_text()
                assert int(loss[1].replace(",", "")) == cargo
                page.keyboard.press(key)
                expect(page.locator("#feedback")).to_have_text(
                    re.compile(rf"overheated.*lost\s+{cargo:,}\s+at-risk points", re.I)
                )
                expect(page.locator("#cargo")).to_have_text("0")
                expect(page.locator("#heat-number")).to_have_text("0 / 6")
                expect(page.locator("#banked")).to_have_text(f"{first_cargo:,}")
                expect(route.locator(".route-outcome")).to_have_text(original_warning)
                expect(page.locator("#bank")).to_have_attribute("aria-disabled", "true")
                expect(page.locator(".bank-label")).to_have_text("Bank")
                return

            safe = [forecast for forecast in forecasts if HEAT.fullmatch(forecast[2])]
            assert safe, forecasts
            hottest = max(safe, key=lambda route: int(HEAT.fullmatch(route[2])[1]))
            choose_safe_route(page, hottest)
            advance_signal(page, signal + 1)
        raise AssertionError("The opening sequence did not allow an overload with cargo")
    finally:
        page.close()


def check_last_signal(browser, origin):
    page = start_round(browser, origin)
    try:
        coolest = min(get_forecasts(page), key=lambda route: int(HEAT.fullmatch(route[2])[1]))
        cargo = choose_safe_route(page, coolest)
        page.clock.fast_forward(42_030)
        expect(page.locator("#signal-label")).to_have_text("Signal 15 / 15")
        expect(page.locator("#feedback")).to_have_text(re.compile(r"final.*\bbank", re.I))
        for route, _, _ in get_forecasts(page):
            expect(route.locator(".route-outcome")).to_have_text(BUZZER)
        bank_offer(page, cargo)

        page.keyboard.press("Space")
        page.clock.fast_forward(3_050)
        expect(page.locator("#final-score")).to_have_text(f"{cargo:,}")
    finally:
        page.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", default="msedge")
    args = parser.parse_args()
    with local_server() as origin, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=args.channel)
        try:
            check_forecast_and_overload(browser, origin)
            print("PASS route forecast, overload preview, exact bank and one action per signal")
            check_last_signal(browser, origin)
            print("PASS final-signal warning, buzzer disclosure and final bank")
        finally:
            browser.close()


if __name__ == "__main__":
    main()

"""Record a real-time two-panel demonstration of the browser entry."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
from time import perf_counter

import imageio_ffmpeg
from playwright.sync_api import expect, sync_playwright

PANELS = """<!DOCTYPE html><html lang="en"><meta charset="utf-8">
<title>Relay Heat booth demonstration</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#101313;color:#f5f7eb;font-family:'Segoe UI',sans-serif;padding:20px}
main{display:grid;grid-template-columns:3fr 2fr;gap:14px}
h1{font-size:24px;margin:0 0 12px 4px}
h1 span{font-size:14px;color:#a8b4a9;float:right;font-weight:400}
h2{font-size:18px;color:#d6ff66;font-weight:600;margin:0 0 6px 4px}
#cue{font-size:20px;color:#f5f7eb;margin:0 0 13px 4px;min-height:26px}
iframe{width:100%;height:750px;border:1px solid #3a423d}
</style>
<script>
const yesterday = new Date();
yesterday.setDate(yesterday.getDate() - 1);
yesterday.setHours(12, 0, 0, 0);
localStorage.setItem("relay-heat:scores:v2", JSON.stringify([
    { initials: "PRE", score: 880, recordedAt: yesterday.getTime() },
]));
</script>
<h1>Relay Heat • Booth demo <span>Build BUILD_REVISION</span></h1>
<p id="cue">The same 15 signals for everyone. Choose, cool down, or bank.</p>
<main><section><h2>Player station</h2><iframe id="game" title="Player station" src="/"></iframe></section>
<section><h2>Spectator display</h2><iframe id="display" title="Spectator display" src="/?display=1"></iframe></section></main>
</html>"""


def record(project, media, source_revision, site_revision):
    changes = subprocess.check_output(
        ["git", "-C", str(project), "status", "--porcelain", "--untracked-files=no"], text=True
    )
    if changes.strip():
        raise RuntimeError("Record only a clean source checkout")
    revision = subprocess.check_output(
        ["git", "-C", str(project), "rev-parse", "HEAD"], text=True
    ).strip()
    if revision != source_revision:
        raise RuntimeError(f"Unexpected source revision {revision}")
    sys.path.insert(0, str(project / "test"))
    from browser_checks import local_server

    media.mkdir(parents=True, exist_ok=True)
    capture = media.parent / "capture-temporary"
    evidence = {}

    with local_server() as origin, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge")
        size = {"width": 1600, "height": 900}
        context = browser.new_context(
            viewport=size, record_video_size=size, record_video_dir=capture,
            locale="en-US", timezone_id="Asia/Riyadh",
        )
        capture_started = perf_counter()
        page = context.new_page()
        panels = PANELS.replace("BUILD_REVISION", revision[:10])
        page.route(origin + "capture", lambda route: route.fulfill(content_type="text/html", body=panels))
        page.goto(origin + "capture", wait_until="networkidle")
        game = page.frame_locator("#game")
        display = page.frame_locator("#display")

        def cue(message, checkpoint=None):
            page.locator("#cue").evaluate(
                "(element, message) => { element.textContent = message; }", message
            )
            if checkpoint:
                evidence[checkpoint] = round(perf_counter() - capture_started + 0.85, 3)

        expect(display.locator("#live-state")).to_have_text("Waiting for a player")
        cue("One 45-second run. The same route sequence for every player.", "01-ready")
        page.wait_for_timeout(3300)
        game.get_by_role("button", name="Start relay").click()
        expect(display.locator("#live-state")).to_have_text("Relay in progress")
        opening_routes = game.locator(".route-title").all_inner_texts()
        cue("Each card forecasts its effect before you choose.")
        overheated = False
        for signal in range(1, 16):
            expect(game.locator("#signal-label")).to_have_text(f"Signal {signal} / 15", timeout=4200)
            if signal == 15:
                expect(game.locator("#feedback")).to_contain_text("Final signal. Bank")
                cue("Final signal. Bank these points before the buzzer.")
            page.wait_for_timeout(950 if signal in [1, 4, 15] else 600)
            if signal in [2, 9, 13, 15]:
                game.locator("#bank").click()
                expect(display.locator("#live-banked")).to_have_text(game.locator("#banked").inner_text())
                if signal == 2:
                    cue("Banking locks in points and resets heat on both screens.", "02-bank")
                continue

            routes = [game.locator("#left"), game.locator("#right")]
            if signal not in [3, 4, 5]:
                safe_routes = [route for route in routes if "Overheats" not in route.inner_text()]
                if not safe_routes:
                    game.locator("#bank").click()
                    continue
                routes = safe_routes
            route = max(routes, key=lambda button: int(re.search(r"\+(\d+) pts", button.inner_text())[1]))
            route.click()
            expect(display.locator("#live-cargo")).to_have_text(game.locator("#cargo").inner_text())
            if "Overheated" in game.locator("#feedback").inner_text() and not overheated:
                overheated = True
                cue("Overload burns the carried points. The banked score survives.", "03-overload")
            if signal == 8:
                cue("The live display follows each decision on the same booth computer.")

        assert overheated, "The demonstration did not capture the overload state"
        expect(game.get_by_role("heading", name="Relay complete.")).to_be_visible(timeout=4600)
        expect(display.locator("#live-state")).to_have_text("Relay complete")
        score = game.locator("#final-score").inner_text()
        assert int(score.replace(",", "")) > 0
        expect(display.locator("#live-banked")).to_have_text(score)
        cue("Time is up. Only the score you banked counts.", "04-result")
        page.wait_for_timeout(2800)
        game.locator("#initials").fill("DEM")
        game.get_by_role("button", name="Save score").click()
        rows = display.locator("#leaderboard li")
        today = display.get_by_role("button", name="Today")
        all_time = display.get_by_role("button", name="All time")
        expect(today).to_have_attribute("aria-pressed", "true")
        expect(rows).to_have_count(1)
        expect(rows.first).to_contain_text("DEM")
        cue("Today shows this booth day's scores. DEM is the run you just saw.", "05-today")
        page.wait_for_timeout(4600)

        all_time.click()
        expect(all_time).to_have_attribute("aria-pressed", "true")
        expect(rows).to_have_count(2)
        expect(rows.get_by_text("DEM", exact=True)).to_be_visible()
        expect(rows.get_by_text("PRE", exact=True)).to_be_visible()
        cue("All time adds earlier results. PRE is a sample score from yesterday.", "06-all-time")
        page.wait_for_timeout(4800)
        today.click()
        expect(today).to_have_attribute("aria-pressed", "true")
        expect(rows).to_have_count(1)
        page.wait_for_timeout(2400)

        game.get_by_role("button", name="Next player").click()
        expect(game.get_by_role("button", name="Start relay")).to_be_visible()
        expect(game.locator("#finish")).to_be_hidden()
        expect(display.locator("#live-state")).to_have_text("Waiting for a player")
        expect(display.locator("#live-stats")).to_be_hidden()
        expect(rows).to_have_count(1)
        expect(rows.first).to_contain_text("DEM")
        cue("Next player clears the round and keeps the daily standings.", "07-reset")
        page.wait_for_timeout(4000)
        game.get_by_role("button", name="Start relay").click()
        expect(game.locator("#signal-label")).to_have_text("Signal 1 / 15")
        expect(display.locator("#live-state")).to_have_text("Relay in progress")
        assert opening_routes == game.locator(".route-title").all_inner_texts()
        cue("The next player gets the same opening routes.", "08-same-course")
        page.wait_for_timeout(2400)
        taping = page.video
        context.close()
        source = taping.path()
        browser.close()

    video = media / "Relay-Heat-judge-demo-leaderboard.mp4"
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run([
        ffmpeg, "-hide_banner", "-v", "error", "-y", "-i", str(source),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(video),
    ], check=True)
    reader = imageio_ffmpeg.read_frames(str(video))
    try:
        metadata = next(reader)
    finally:
        reader.close()
    duration = metadata["duration"]
    if not 60 <= duration <= 90 or metadata["size"] != (1600, 900):
        raise RuntimeError(f"Unexpected final video metadata: {metadata}")

    frames = media / "visual-review"
    frames.mkdir()
    for name, timestamp in evidence.items():
        if not 0 < timestamp < duration:
            raise RuntimeError(f"Checkpoint {name} outside the encoded video")
        subprocess.run([
            ffmpeg, "-hide_banner", "-v", "error", "-y", "-ss", str(timestamp), "-i", str(video),
            "-frames:v", "1", "-q:v", "2", "-update", "1", str(frames / f"{name}.jpg"),
        ], check=True)
    with video.open("rb") as stream:
        digest = sha256(stream.read()).hexdigest()
    manifest = {
        "source_commit": revision,
        "pages_commit": site_revision,
        "duration_seconds": duration,
        "dimensions": metadata["size"],
        "sha256": digest,
        "saved_score": score,
        "sample_score": "PRE is a synthetic previous-day score.",
        "checkpoints_seconds": evidence,
    }
    (media / "capture-evidence.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("media_directory", type=Path)
    parser.add_argument("--source-revision", required=True)
    parser.add_argument("--site-revision", required=True)
    args = parser.parse_args()
    record(args.project.resolve(), args.media_directory.resolve(), args.source_revision, args.site_revision)

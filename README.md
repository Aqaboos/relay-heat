# Relay Heat

Relay Heat is an original 45-second booth game for one player. Everyone gets the same 15 route signals. Route cards show points and the change in heat. Decide whether to grow your unbanked points, take a cooler route, or spend a signal banking the points and clearing your heat. Crossing six heat wipes the points you were carrying. When the clock expires, only banked points count.

## Play

Open `index.html` in a current browser, or run the loopback kiosk for persistent scores and a second display.

```sh
python kiosk.py
```

Open [the kiosk](http://127.0.0.1:8767/) and optionally [the live display](http://127.0.0.1:8767/?display=1) in a separate window on a second display in the same browser profile. Use one visible game window per booth. The display mirrors the clock, signal, heat and score, and shows the top eight after plays. Use the left and right arrows or the route buttons to choose a route. Use Space or the Bank button to bank. The screen accepts one choice every three seconds. Cards preview resulting heat or points lost to overload, and the final signal reminds players when to bank. Tap **Next player** to clear the round and pass the controls. A player can optionally save one score under up to three letters or digits.

The leaderboard defaults to **Today** on both screens and turns over at midnight in the booth device's time zone. Select **All time** to see the eight highest scores saved on this browser profile. The game retains the top eight for each view, so a strong result today can place even if older scores dominate the all-time board.

The loopback launcher uses Python 3.10+ and the standard library. It supports offline play and live updates between tabs on the same origin. If a game tab stops updating during a round, the second screen returns to its waiting state. Scores are stored in the browser profile. A static export works at a host root or a repository subpath.

## Stage a site

```sh
python stage_site.py path/to/site
```

The export contains four playable assets and the GitHub Pages `.nojekyll` marker. Serve the folder with a static host. If using GitHub Pages, publish the export branch from its repository root.

## Verify

```sh
node --test test/rules.test.cjs test/leaderboard.test.cjs
python -m pip install playwright==1.65.2
python -B test/browser_checks.py
python -B test/spectator_checks.py
python -B test/site_checks.py
python -B test/decision_checks.py
python -B test/leaderboard_checks.py
```

The browser checks use installed Microsoft Edge by default. Use `--channel chrome` if Chrome is installed. Browser tests use a simulated clock to cover consecutive rounds, and the demo uses a full wall-clock round.

## Approach

- Quickly readable route cards pair every reward with its heat cost. A fixed signal time makes repeated key presses ineffective.
- The bank preserves earlier decisions even if a later route overheats. A fair fixed sequence supports score comparison on the same booth.
- A player can start immediately. The visible result, optional local score, and next-player control support quick handoff.

The interface and mechanics are original. All gameplay and display assets ship with the game.

JetBrains PyCharm Community 2025.2.6.1 (build PC-252.28539.58) formatted the Python loopback launcher and browser verification script using its command-line formatter. The game itself runs in the browser.

The daily leaderboard's ranking, local-date grouping, and score retention logic in `rules.js` was implemented in the PyCharm editor. The 55-second judge demo shows build `5339cf0`, with the same course, scoring and spectator flow. The daily standings are available in the live build.

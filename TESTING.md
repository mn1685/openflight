# Outdoor branch verification

See [hardware and pipeline review](docs/outdoor-review.md) for assumptions, deployment flags and the reference CSV format. All runs were on Intel macOS. No installation, firmware write, hardware test or simulator integration was performed. Baseline and rollback point is the unchanged fork main at `b7ef76869d3ebdd3a593be4a0c94185a3e1f5b49`.

## Results

* Full Python run at `11c9951` passed 2,567 tests plus four subtests, with 12 skips and nine legacy K-LD7 warnings. Two tests require Linux affinity, three require Linux process/lock tools, four need unavailable local IWR captures and three need missing older capture/session files.
* After moving two variable initializers to clear a Pylint control flow warning, fetched the published runtime commit `6d9cb751790a1fd153cf5173948d1aceef301644` and checked its Git tree against the local checkout. Both were `e51dd78454449d9152dd8bb63084d98409e8416a`. Rechecked server, ballistics and outdoor tests on that identical tree. 286 passed, one unavailable session skipped. GitHub returned no push workflow runs. Checks ran locally on fork contents. This branch does not trigger the main-only push workflow.
* Ruff lint and format passed on all 102 backend files. Pylint cleared the project threshold of 9 with 9.67 overall and 9.80 for the final server file. Pylint still reports optional modules, Linux-only functions, OpenCV stubs, legacy K-LD7 and complexity warnings.
* Production TypeScript/Vite build, ESLint and Prettier passed. Vitest passed 289 tests. Playwright Chromium passed 42 browser flows on a local server with simulated hardware, including the 390 × 844 landing dialog, history and kiosk sizes.
* Separately replayed a checked-in raw OPS I/Q capture through FFT, shot creation, profile-aware server callback, production browser build, Live → Flight → Shots → Flight and JSONL. All three outputs agreed at 166.9 yd forward. No IWR or camera data in this test. The 0.0 yd lateral value was assumed. This test checks transport and display, not landing accuracy.
* Synthetic cases exercised time-step halving, crosswind, slope, mirrored curvature, invalid inputs, missing angle evidence, sensor gaps, inconsistent speeds, frame withholding, contact signs, radar-only truncation, incomplete flight, archive boundaries, reference ID errors, missed swings and matching-weather replay. The camera fallback routing test supplies a controlled consensus result. It cannot establish image detection accuracy.

## Reproduction

From the fork root with Python 3.13.18, uv 0.14.0, Node 24.24.0, npm 11.6.2 and Playwright Chromium available. Use a dedicated environment. Local log filenames are disposable.

```bash
uv sync --extra camera --python 3.13
export PYTHONPATH="$PWD/src" UV_NO_SYNC=1
uv run ruff check src/openflight/
uv run ruff format --check src/openflight/
uv run ruff check scripts/analysis/{outdoor_session,replay_phone}.py tests/test_outdoor.py
uv run pylint src/openflight/ --fail-under=9
uv run pylint src/openflight/server.py --fail-under=9
uv run pytest tests/ -q -rs --basetemp=/tmp/of-published -o faulthandler_timeout=45
uv run pytest -q tests/test_server.py tests/test_ballistics.py tests/test_outdoor.py
(cd ui && npm run build && npm run lint && npm run format:check && npm test)
(cd ui && npm run test:e2e)
uv run python scripts/analysis/replay_phone.py
uv run python scripts/analysis/replay_captures.py session_logs/session_20260506_152406_range.jsonl --summary
uv run --offline python scripts/analysis/replay_spin_dechirp.py --openflight session_logs/session_20260506_152406_range.jsonl --comparison session_logs/comparison_20260506.csv --output /tmp/of-spin.csv
uv run --offline python scripts/analysis/validate_ballistics.py --trackman session_logs/OpenFlight-Test.Normalized.csv --comparison session_logs/comparison_20260506.csv --output-dir /tmp/of-verified
shasum -a 256 firmware/releases/l3_dump_configurable_capture_20260818.bin
git fetch origin outdoor-physics
git diff --exit-code --stat FETCH_HEAD HEAD
```

The UI requires installed dependencies (`cd ui && npm ci`) and a matching browser (`npx playwright install chromium` from ui). The browser suite needs loopback ports 5173 and 8080. The separate raw replay uses an ephemeral port. Use a fresh disposable pytest base directory because pytest clears it.

## Numerical and replay evidence

The Wolfram Language expressions are preserved in [outdoor.wl](scripts/analysis/outdoor.wl). An independent NDSolve integration gave these results. Python agreed within 0.0001 in each reported unit at 2 ms and 1 ms steps.

| Case | Time s | Forward yd | Right yd |
| --- | ---: | ---: | ---: |
| Still air, 134 mph, 18.2°, 7,894 rpm, zero tilt | 6.88695 | 180.03135 | 0 |
| 165 mph, 11°, 2,700 rpm, 10° tilt, 3 m/s headwind, 4 m/s right wind, 2% uphill | 6.58971 | 264.32046 | 33.25946 |
| Gravity only, 125 mph, 15° | 2.94858 | 174.05090 | 0 |

Wolfram also verified the RPM conversion (125 Hz × 60 = 7,500 rpm if the fundamental is observed), −2.8624° path, −4.2838° attack, and 7.5588° centered-strike tilt for the unit fixtures. Mathematical agreement does not validate the ball coefficients, harmonic identity or center contact assumption.

Replayed 24 archived OPS captures. For comparable carry numbers, rerun the same validation command at the pre-physics commit `78f9014` with a different output directory. That baseline removes reference spin-axis leakage from the original comparison. Same archived normalized data, no newly measured landings. Optional scatter plots were skipped because matplotlib was unavailable.

| Input set | Count | Mean absolute error before → after (yd) | RMSE before → after (yd) |
| --- | ---: | ---: | ---: |
| Reference launches | 24 | 2.22 → 2.16 | 2.90 → 2.75 |
| OpenFlight good pairs | 22 | 18.14 → 18.06 | 25.43 → 25.38 |

OpenFlight mean signed error was −16.58 yd. Worst absolute error remained 76.95 yd. Driver MAE was 16.49 yd across seven shots, 7-iron 19.43 across eight and pitching wedge 18.06 across seven. Two speed mismatches were excluded. Seventeen rows used typical spin. These historical inputs do not exercise the new fused camera/club logic. On 22 archived pairs, the live envelope spin method had 2,938 rpm MAE and the alternate dechirp method 3,295 rpm. Leave dechirp offline. The harmonic oracle uses reference information and is unsuitable for live use.

## Learned rules

Keep the camera extra installed and pass the source path to subprocesses on macOS. Avoid interpreting optional Linux-only tests as device coverage. Send raw replays through the normal profile-aware callback so the phone sees the shot. Never fit to simulator distances or borrow the reference axis in device scoring.

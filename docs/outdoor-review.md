# Outdoor OpenFlight review

This branch estimates a ball's airborne path to first ground contact. The origin is the ball at impact. Forward is the aim line, positive lateral is right, and positive height is up. Alignment errors rotate the answer. For example, a 1° heading error alone moves a 200-yard prediction about 3.5 yards sideways. Coordinates are relative to the hitting position. There is no GPS fix, terrain survey, tracked landing, bounce or roll in this view.

## Scope and findings

Inventory at fork base `b7ef768` covered 826 tracked files. Its parent was upstream `b801375`. The fork added a staged spin guard. Review included the runtime call paths, file formats, hardware configuration, reference data, build and test entry points. The inventory included binary and inactive assets. It is not a line-by-line audit, a firmware build or a hardware qualification. [Verification and benchmarks](../TESTING.md) separate numerical checks from shot accuracy.

| Priority | Area and evidence | Action or remaining limit |
| --- | --- | --- |
| High | `scripts/analysis/validate_ballistics.py` let the reference instrument supply spin axis to the OpenFlight replay | Removed that input. Compare against the corrected baseline. The CSV lacks spin confidence and the benchmark treats available spin as measured. |
| High | `rolling_buffer/processor.py`, `monitor.py`, `spin_estimate.py` and `session_logger.py` | OPS I/Q yields radial speed and candidate spin. A spectral peak can be a harmonic. The replay does not justify promoting the alternate detector. Preserve diagnostics and check finite speed and angle. A weak elevation reading now limits the confidence of calculated RPM. |
| High | `iwr6843/monitor.py`, `runtime.py`, `tracking.py`, `lcmf.py`, `club.py` | A missed trigger or speed/tee mismatch can prevent useful alignment. An OPS shot survives an IWR rejection. Debug and raw upload settings used to control dump retention. Local recording is now separately selectable. |
| High | `camera/capture_runtime.py`, `process.py`, `ball_flight.py`, `club_delivery.py` | Keep sensor and host timestamps distinct. The club fit uses exposure intervals where available. The ball detector retains host trigger alignment. Verify actual frame rate, exposure, crop, optical orientation and delays on the mounted camera. |
| High | `ballistics.py`, `speed_correction.py`, `clubs/physics.py` | Preserve the existing ball model, drag/lift polynomials and correction order. Rotate the backspin vector with aim, compute air-relative force, decay spin within RK4 stages, and interpolate first contact on a constant grade. Flag timeouts. Unknown direction and axis can dominate lateral uncertainty. |
| Medium | `server.py`, `launch_monitor.py`, `shot_stream.py`, `phone_catch_up.py`, `ui/src/components/panel` | Attach the final model output to the shot. The live and saved views use the same reported carry. A provisional event may arrive before the estimate. The new Flight dialog targets the browser. No new BLE protocol. |
| Medium | `cloud/filtering.py`, `profiles.py`, `session_logger.py` and setup scripts | The existing cloud allowlist includes shot summaries and session configuration. Saving dumps does not enable cloud upload. Existing opt-ins still apply. Protect archives, including images, local paths and profile names. |
| Medium | `firmware/iwr6843/l3_dump.c`, `l3_impact_fit.c`, `dump_format.h`, config files, linker settings and flash utility | The HWA range-FFT ring has finite RAM and streams a frozen window. Changing chirps or dump format needs paired host and firmware validation. The release binary's hash matches the developer guide. No firmware changes. |
| Integration | `scripts/start-kiosk.sh`, setup, startup splash, dependency metadata, CI, tests and docs | Python 3.13 with camera extra, Vite/React/TypeScript and Playwright. Linux GPIO, power, serial timing, thermal performance and kiosk start still require the target Pi. |
| Inventory | CAD, archived designs, six model files, drivers, battery and touchscreen tools, calibration utilities, BLE, deprecated K-LD7 and simulator paths | No additional sensor or simulator dependency. No CAD or model changes. A separate mechanical formatting commit includes two simulator files with no behavioral change. |

Python paths in this table are relative to `src/openflight` unless explicitly rooted elsewhere.

## What the existing sensors can support

* The nominal OPS window is 4096 samples at 30 kHz, about 136.5 ms total. Successful rolling-buffer shots retain I/Q in JSONL. A missed impact cannot be reconstructed from a shot that was never captured.
* The IWR wide profile retains 24 frames at 3 ms with IQ16. Both dense variants use 36 frames at 2 ms with IQ8 and different range windows. All cover 72 ms. Dense offers more time samples at lower precision. Keep the existing profile until paired recordings show better yield. Neither profile tracks an entire outdoor flight.
* The OV9281 mono global shutter is the only camera target. OpenFlight requests 640 × 400 at 300 fps by default, 150 ms before and 50 ms after the trigger. That is about 60 frames or 15.36 MB of 8-bit pixels per capture before metadata. Actual cadence must come from timestamps. At 130 mph the ball moves about 19 cm in one 300 fps interval. The listing's maximum frame rate does not guarantee clear, evenly spaced images.
* For an accepted IWR approach, a fitted horizontal path and an eligible attack candidate give a short straight estimate. The range slope approximates forward speed. The attack fit can include post-contact returns. This is not a set of directly observed 3D positions.
* With usable camera and radar data, fit a contact-centered quadratic to velocities from overlapping image intervals and IWR range, checked against OPS speed. Dropping each frame and rechecking held-out velocities exposes unstable fits. Reject bad timing, large gaps around impact and inconsistent velocities. Scores combine support, residuals and the fraction of usable checks. Post-contact estimates are limited to the supported interval and capped at 0.4 because the approach depth is extrapolated. A ball return can still be mistaken for a club. No independent 3D truth set exists here.
* The usual camera heading estimator covers 35–130 mph and 18–55° elevation. Outside that regime, only high-tier consensus with IWR range, reliable elevation and angle gates can replace a fallback. This is a candidate for physical testing.
* A centered-impact spin plane is conditional on high-quality club and launch evidence. Off-center contact and gear effect remain unresolved. The solver may assume zero tilt while the underlying spin-axis field stays unknown. The comparative scenarios change one input at a time. They are neither confidence intervals nor guaranteed bounds.

## Configuration for a later trial

Keep the existing OPS sound trigger and measured IWR calibration. Recheck tee distance, radar center height relative to the ball, mounting tilt, azimuth, camera height, lateral offset, roll and image sign after any move. The indoor setup distances are not defaults. No change to the device is required to review this branch.

For a later controlled run, add `--iwr6843 --camera-shot-analysis --ballistics --save-iwr-dumps` to the existing calibrated launch command. Logging must be enabled. Use `--calculated-spin` as a separate comparison and retain the baseline. The camera needs its existing Pi OS camera stack. Do not enable debug or a raw cloud upload just to keep dumps. Ensure any existing cloud preferences match the intended data handling.

Optional process settings, illustrated with hypothetical conditions:

```bash
export OPENFLIGHT_SITE='{"tail_mph":3,"right_mph":-2,"grade_pct":1,"temperature_c":18,"pressure_hpa":980,"humidity_pct":55}'
export OPENFLIGHT_BALL="practice ball"
```

Wind is the direction the air moves relative to aim. Positive grade rises downrange. Use local station pressure. No site setting means calm air, standard density and level ground. Unspecified fields in a partial site use the defaults in `outdoor.Site`. Invalid site configuration logs a warning and falls back to standard conditions. The ball label is metadata only. The aerodynamic model assumes a regulation golf ball. Foam balls and hand tosses cannot calibrate full shots.

Open **Flight** on Live or expand a row in Shots. The top and side views project the same sampled path. A separate club table uses milliseconds and millimeters relative to estimated contact. Short evidence produces a partial trace or an unavailable message. If no flight resolves, table carry can remain available without a trajectory.

## Private replay and validation

Use a completed session. By default keep the JSONL, IWR and camera directories together under the log root. Each numbered entry has a shared session UUID/shot number. The session header contains configuration and geometry, including calibration paths. Keep separate copies of the actual calibration and firmware configuration files if changing them. The archive preserves the original log and referenced dump and clip files. It does not collect arbitrary configuration files, orphan dumps or serial console logs. The export limit applies to source bytes, not ongoing disk usage. Budget roughly 1.6 GB per 100 clips at default settings plus radar and log overhead. No automatic deletion.

```bash
uv run python scripts/analysis/outdoor_session.py "$SESSION" --archive "$DEST" --limit-mib 2048
uv run python scripts/analysis/outdoor_session.py "$SESSION" --reference "$PAIRS"
```

Use a new private ZIP destination. Check the manifest for missing files. Logs keep original paths, so a move to another machine may require path remapping. The comparison accepts the following CSV header. Leave unavailable measurements empty.

```csv
capture_id,club,ball_speed_mph,club_speed_mph,launch_angle_vertical,launch_angle_horizontal,spin_rpm,backspin_rpm,axis_deg,path_deg,attack_deg
```

Pair by time and sequence, copy the logged club key and ID, and leave the ID blank for a reference swing OpenFlight missed. Older single-session logs can use shot number. Use degrees, right positive, upward positive, positive tilt curving right. Total spin and backspin are different fields. The comparison excludes unmeasured launch angles, assumed tilt and club-typical spin from direct sensor scores. Full reference launches produce forward, right and separation differences under the same conditions, including assumptions made in the saved OpenFlight launch. The CLI uses the current solver for both launches. Use a separate file per reference device and validation split.

During winter, reserve complete sessions across clubs for blind EYE XO comparison. Track coverage alongside bias, mean, median and worst absolute differences. Initial goals are 90% speed plus both angles per club, median errors of 2 mph speed, 1° per launch angle, 500 rpm backspin and 2° path. These are targets. Score Bushnell separately when available. Neither comparison establishes first-bounce accuracy or the whole club trace shape. Independent observed landing points would be required to calibrate a landing probability region.

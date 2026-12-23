# Synchronise a video and a laser restart

If the camera was carried separately, use the [handheld revisit procedure](handheld.md) for that interval. A time offset alone cannot recover a detached camera pose.

Use the two gyroscopes to map frames into a laser trajectory. The method works offline. It does not require simultaneous record buttons, AI, a published map, matching time zones or a known camera orientation. It **does** require sustained shared movement on a rigid mount, usable gyro timestamps and enough rotation about more than one axis.

## Run one pair

First run the [Raven audit](raven.md). Keep the raw recordings on the source volume. Install with `python -m pip install ".[raven]"`. Use the actual frame rate and number of frames in the original lens stream. For example, from a local scratch directory with an installed package, run

```powershell
python -m caveflow.motion_sync "scan-a/decoded/timing.npz" "archive/mounted.insv" "a-sync.json" --fps 24 --frames 7200 --frame-times "a-frames.csv"
```

Replace 7200 and 24 with your measured values. For gyro matching alone, omit the last three options. Run the same command with the **same video** and a different scan and output names when a video spans several scanner restarts. Keep their timeline origins separate. A negative offset is expected if the video started first. Negative or out-of-range frame times are retained with sweep index −1. Never snap these to an endpoint. A detached recording needs independent visual localisation.

For streams other than the supported trailer, the second input may be an NPZ with `t` (strictly increasing camera gyro seconds relative to the first video exposure) and `gyro` (N × 3 angular velocity in radians per second). For frame export include `frame` (exposure timestamps in those same seconds, one per frame with optional leading and trailing samples). Only use the frame export on verified constant-rate streams with unbroken exposure correspondence. The tool checks cadence but cannot detect every possible frame deletion or edit. Check stream timestamps and container start independently. Standard video exports may no longer contain the necessary sensor records.

The native reader targets the 20-byte sensor layout observed in supported original Insta360 recordings. It requires a telemetry footer, timing, IMU scale information and exposure data. It is not a universal INSV decoder. Record the archive hash and verify the source. The sync utility reads the trailer directly and does not hash the entire recording. Use trusted files only.

## Interpret the fit

* The coarse search correlates angular speed magnitude over signed time shifts with at least 60 s overlap by default. The next peak at least one second away is recorded. Long static holds and repeated turns can be ambiguous.
* The solver estimates a proper rotation between sensor axes, refines lags in 24 s windows, and fits a straight clock relationship to the even-numbered windows. The alternating windows are withheld from the final clock regression. All windows inform the coarse search. The axis matrix maps row gyro vectors. It does not measure lens orientation or camera position.
* Inspect `offset_s`, `rate`, each window's agreement, `held_error_s` (median, 95th percentile, maximum), and the competing peak. Residuals measure consistency of motion timing, not absolute time accuracy. The coarse search requires correlation at least 0.72 and a margin at least 0.06. A held median above 12 ms or less than 85% explained motion is rejected. These are preliminary screening values. Review the residuals for discontinuities, weak windows and repeated patterns even on a successful run.
* Camera sensor seconds can differ from video playback seconds. Use the generated per-frame CSV for placement. Its zero-based sweep index refers to the nearest 100 ms sweep centre. Interpolate the actual trajectory at `scanner_s` for precise projection. `playback` is a convenient linear summary of that mapping. The native reader's exposure index includes pre-roll. Do not assume the first telemetry sample was the first video exposure.
* On shorter recordings choose shorter windows and overlap explicitly. Use at least three well-excited windows, two for fitting and one for checking. If a camera was remounted during capture, split the sensor observations at the event and retain the original time origin. Do not force a single rigid fit.
* Confirm the mapping on fixed rock in both cameras. Calibrate the two lenses separately, checking which preview half corresponds to which original lens. Keep laser observations as the geometry source and camera measurements as checks. Test competing trajectories on observations excluded from fitting. Leave an interval uncertain if the correction makes the adjoining rock worse.

## Repeatable checks

Run `python -m unittest discover -s tests -v`. The synthetic cases include a single long video crossing two independently started scans, rotated axes, nonzero clock rate error, stationary and ambiguous signals, missing observations, trailer parsing and out-of-coverage frames. The automatic workflow ends at timing. Scene-specific lens calibration, rock matching, review and any trajectory revision remain separate.

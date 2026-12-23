# Withhold a camera

Use this check before spending more time on a small underwater surface correction. It asks whether a second camera sees the same rock and whether denser reconstruction recovers more of it. No model is updated automatically.

## Inputs and limits

Use a completed metric section trial with its bank, plan, merged transform, registered COLMAP model and matching photo directory. Install the CaveFlow surfaces extra. Put COLMAP with CUDA and Blender on PATH or specify their executable paths. Keep databases and stereo work local. Allow at least 50 GiB of free space **in addition to** the working budget. The initial estimate uses the smaller resolution. Include the larger stereo pass and concurrent jobs in your own peak estimate.

Verify that each camera ID identifies a different physical stream, the filenames within each stream sort chronologically and both have useful lines of sight. Two intrinsics groups from the same sensor do not qualify. Use only one ID per stream here. Shared camera registration, calibration, section planning and any previous use of those images limit independence. A separate traverse with survey control is stronger evidence.

## Run

Replace the example IDs, section names and paths. Use a new local directory for each run. Both camera sets are selected by section membership plus a margin of sorted images, without ranking existing tracks. Inspect `run/selection.json` before building. Check for motion blur, masks and duplicated content beyond the byte-identity check. Decide on the two edge sizes before opening the test stream. Use a fine edge no larger than the source resolution.

```text
python -m caveflow.camera_holdout plan trial registered photos run --sections s002 s003 --streams 7 9 --margin 18 --edge 960
python -m caveflow.camera_holdout A trial registered photos run
python -m caveflow.camera_freeze base trial photos run
python -m caveflow.camera_freeze fine trial photos run --fine-edge 1392
python -m caveflow.camera_holdout B trial registered photos run
python -m caveflow.camera_freeze test trial photos run
python -m caveflow.camera_score trial run run/score
```

Each stream starts with its own new database, sequential matches and empty 3D tracks. Only the intrinsics and camera poses are carried forward. The first stream builds both surfaces. The second stream requires a lock for both and produces validation stereo at the base resolution. Keep the lock files, release, reports and hashes together. Do not retune on the same test set.

To compare a previously frozen local vertex edit, append `--baseline original --candidate adjusted` to **both** the fine freeze and score commands. Supply working model directories with matching topology and units. These distances are retrospective if the earlier models used either camera. The comparison searches within 20 cm of moved vertices and scores points within 10 cm of a changed original triangle. The 10 cm cell count indicates clustering. Neither dense samples nor cells are independent trials.

## Read the decision

* In `score/score.json`, inspect each section before the total. The denominator is the set of 2 cm validation voxels assigned to that region by the nearest registered camera within 3 m. It does not measure total cave coverage. A sample is covered within 10 cm of the surface. Net gain subtracts losses and divides by previously covered samples.
* The reverse check samples each connected candidate patch at 256 locations. Confirming a patch requires median distance up to 4 cm, 90th percentile up to 10 cm, support in at least three 5 cm cells, no successful ±15 cm normal offset control and depth conflicts at no more than 10% of samples. Unseen patches remain unresolved.
* The conservative fit screen requires at least 30 shared samples, positive confirmed area for both builds, no drop in that area, and the fine paired median and 90th percentile within 4 and 10 cm. Review both paired quantiles for deterioration. The raw counts remain visible on rejection. No net gain, complete coverage, insufficient overlap, failed fit or relative gain below 5% stops recursion. The 5% rule governs additional processing, not acceptance of a geometric change.
* Preserve unsupported gaps. A passing aggregate cannot determine the direction of a millimetre-scale local edit.

## Camera-position sensitivity

After each corresponding fresh build, optionally run the following on the new databases. The mapper may update SQLite header counters. CaveFlow checks that the database payload is unchanged. Use `--resume` only to validate an already completed mapping log with no check report.

```text
python -m caveflow.camera_pose_check run photos A
python -m caveflow.camera_pose_check run photos B
```

The mapper uses fixed intrinsics without starting poses. Within each usable component a proper similarity fits alternating centres back to the metric registration. The remaining centres give median, 90th percentile and maximum distances in metres in `independent/check.json`. Count unique registered names across components. Components may overlap or fail to connect. The residuals describe sensitivity within each component and cannot establish absolute scale, inter-component drift or vertical accuracy.

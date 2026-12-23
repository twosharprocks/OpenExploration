# Test sensitivity to known movement

Start with the stereo split, locked mesh and decision files from [Freeze A and check with B](blind-surface.md). Use a local output directory with 2 GiB of headroom above the default 50 GiB reserve for a small trial. Check the sizes of larger splits separately. This runs on the CPU with cached depth maps. The optional track experiment uses the registered sparse bank and pycolmap.

```sh
python -m caveflow.distortion trial run/stereo run/stereo/locked run/check test/surface
python -m caveflow.distortion_tracks trial run/stereo run/stereo/locked test/surface test/tracks
python -m caveflow.distortion_report test/surface test/report --tracks test/tracks
```

Use a fresh destination for each command. For a surface-only report omit the second command and the final `--tracks test/tracks`. In that case the combined result equals the surface check. Use the actual lock and check paths if replaying an older split. Retain the source checkout and the split, including calibration, image selection, camera poses, B depth maps and receipts.

## What moves

The test first reconstructs the frozen material samples and requires an exact replay of the original decisions, median, 90th percentile and support counts. Only A moves, in memory. B stays fixed. The test never refits a pose or writes a replacement model. Each mode uses both signs at 2, 5, 10, 20 and 50 cm.

* East, north and up refer to the three coordinate axes of the local metric frame. Check frame orientation before using compass labels. The rigid summary pools the six signed directions.
* Normal and tangent use the strongest axis of the patch normal distribution and one perpendicular direction. Adjacent patches may move differently. These are local sensitivity probes. Other directions in the tangent plane may give different results.
* Bend applies a squared sine displacement along the shortest principal axis over the longest span of each section. Both ends stay fixed. Recompute face normals for the shifted controls.
* Scale expands or contracts each section about its vertex mean. Divide the peak shift by the radius in the receipt to get fractional scale change. A radius greater than 50 cm is required. For bend and scale the nominal shift is the peak at a vertex. Read median_cm to see actual typical movement of sampled material.

The original B checks still apply. The program skips depth voting where the distance or ambiguity tests already decide the outcome. A missing conflict score there means untested. A control that lost confirmation counts as a detection. Repeated signs, sizes and nearby patches are correlated. Results are patch counts, with no weighting by area.

## Read the report

Check `summary.json` for original decisions and eligibility, then open `rates.csv`. Divide each count by the tests column with the same prefix. A zero denominator means unavailable. Use either the pooled rows or individual sections. Never add the rigid rows to their constituent axes.

* surface / tests measures changes among originally confirmed patches.
* paired_surface and paired_combined compare both checks on the same patches after excluding existing feature alerts. Missing features fall back to surface alone.
* linked_surface and linked_combined restrict the comparison to patches with enough matches and a clean baseline.

The optional diagnostic triangulates each existing point identity separately from at least two views per split. It attaches each A point within 4 cm of a frozen A sample, keeping one per 5 cm cell. With at least three cells, shift the A endpoint by the displacement at its sample. Flag the patch if the length of the componentwise median A minus B vector exceeds 4 cm. The threshold sweep in the JSON uses all feature-eligible patches, excludes existing alerts per threshold and counts newly detected signed tangent shifts in ascending size order.

This assumes features move with the surface and their identities survive. It can overestimate performance on real drift. A shared pose error can escape both checks. Use alerts for review and retain unsupported geometry separately. Validate on independently captured imagery before using any threshold for acceptance or correction.

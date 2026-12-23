# From a field trip to a release

Start with a question. A survey line drawing needs labelled shots. A measurable surface needs independent scale, orientation and coverage. A visitor illustration may include interpreted areas if readers can identify them. Write down the intended use and unacceptable errors before collecting data. This is a documentation workflow, not field safety guidance.

## 1 • Before collecting

Prepare [independent span checks](spans.md) and a [field log](../templates/span-field-log.csv). Repeat the checks against each proposed model revision before dense processing. Keep the same physical points out of fitting throughout.

For [temporary targets](tags.md), record one ID per deployment, check stability against fixed features, and account for every plate before closing the log.

- Obtain permission to collect and share. Identify sensitive locations, people and restricted imagery. Allocate neutral IDs per cave, session, device, restart, lens and medium.
- Choose a local frame, metres, north reference and vertical datum. Note declination, date, device settings and whether corrections have already been applied. Keep a sketch with station IDs and a branch index. Record what was actually measured at a tie, where the guideline enters water and any unmeasured jump.
- Design a short closed loop. Reserve independent lengths, height changes and rock groups throughout the route. Include a distant check beyond each bend and both sides of any proposed connection. Record precision and endpoint uncertainty. Plan fit and withheld sets before processing.
- Record a visible clock event near both ends of each session where possible. Record scanner trajectory, onboard camera timestamps, rig offsets and settings. Changing a camera, housing, lens mode or medium creates a new calibration. Photograph reference features from multiple translated viewpoints. Capture the approach and departure as well as the close-up.
- Record room interiors where coverage is wanted and feasible. A perimeter traverse alone leaves the centre unknown. Never infer an extra tunnel from a blank patch. Record separate levels, openings, water edges and inaccessible areas in the sketch.

## 2 • Ingest once

Keep originals read-only and make an independent verified backup. RAID alone is insufficient. Use a private directory outside this repository. An example project has `raw/session01`, `records`, `prepared`, `runs` and `releases`. Create the directories first. Keep one site and session per inventory, and exclude unrelated sites by selecting only the correct root.

```sh
python -m caveflow inventory raw/session01 records/session01.json
python -m caveflow verify raw/session01 records/session01.json
```

Verify the backup by passing its matching session folder and the same manifest. The check reads every byte and rejects missing, changed and additional files. Confirm expected cards, interrupted captures, lens pairs, logs and calibration independently. A hash cannot detect a card that was never ingested. Keep the manifest outside the source. Fill [sessions.csv](../templates/sessions.csv). This is an operator log, not a second list of files to copy.

Estimate peak storage from a representative tile including frames, database journals, intermediates, dense depths, outputs and concurrent jobs. Use read-only network reads for originals where efficient. Put databases, cache and temporary work on local storage. Use separate run IDs. Never clean up sole originals, unresolved matches or calibration history. Reuse products only when source hashes, software versions, parameters and reference frame still agree.

## 3 • Establish the reference before adding texture

| Inputs | First product | Stop if |
|---|---|---|
| Survey notes | Raw legs, route aliases, adjusted centreline, original and held-out discrepancies | A junction depends on name similarity, a map crossing or a guessed jump |
| Terrestrial laser | Metric scan in its own frame with poses and timestamps | Trajectory/export axes disagree or adjacent scans meet on one plane only |
| Surface drone | Separate aerial component, camera and independent ground checks | GPS tags are the only validation or terrain detail is hidden by vegetation |
| Underwater images | Short calibrated optical block per lens and recording | The only matches are transient or all support lies on a single small feature |
| Dive computer | Time-depth series with clock and sensor offset | There is an unmodelled restart, pressure datum change or recording gap |

**Survey.** Transcribe the raw shots using [the contract](formats.md). Use [the alias table](formats.md#documented-aliases) for confirmed shared stations. Never turn a row number into a confirmed junction. Solve each connected component and plot early. Compare bearings, line lengths, closure, vertical differences and independent lengths. Resolve bad transcription before adjusting cameras.

**Laser.** Preserve the native scanner project. Export a local metric cloud, trajectory and matched camera images. A proprietary decoder may be necessary upstream. Use an open point-cloud editor such as [CloudCompare](https://www.cloudcompare.org/) on a working copy to crop a representative overlap. Record origin shifts. Export vertex-coloured PLY. Test a rigid transform on several separated surfaces facing different directions. Check a withheld patch using signed surface distances and a section through the seam. Lock the accepted laser frame. Use synchronized onboard imagery first and fit additional camera restarts separately for appearance. A camera-only dry survey without a scanner is a separate photogrammetry project with independent scale requirements.

**Optical.** Use the [small reconstruction recipe](photographs.md). Inspect track coverage, parallax, reprojection error, apparent jumps and independent paths. Join windows by fixed rocks away from the line as well as near it. Prefer a third visit. Keep out-of-sample rocks in a different spatial group. A coloured clip can help locate a frame but may move. Mask bubbles, silt, moving people, lights, reflections, loose equipment and moving lines.

**Clocks and water.** Fit time by session from paired events. Use `log_time = a + b × camera_time` with elapsed seconds and explicit epochs. Check intermediate events for drift. Do not interpolate through a restart. Separate playback time, capture time and frame number. Compare logged positive-down depth with camera Z using measured sensor offset and water datum. Plot residuals versus time, segment and travel direction. Depth constrains vertical motion. It cannot establish horizontal scale on a level traverse. Keep banks and submerged components independent until shared fixed references, water level and withheld heading and distance all agree.

## 4 • Decide whether to join

Record each candidate in [decisions.csv](../templates/decisions.csv). Attach two nearby views per approach, timestamps, pixel marks, uncertainty, control group and a note about alternatives. Use accepted, provisional, rejected and repeat coverage as distinct decisions.

1. Overlay sparse shots, footprint and sections at the same scale. Look for duplicate walls, improbable vertical offsets, turn errors and station order conflicts before expensive surfacing.
2. Compare an unchanged baseline and a rigid fit. Only solve scale for unscaled observations. Use the controls command on each candidate independently. A successful transform places a component. It does not weld surfaces or establish a traversable connection.
3. Test a different feature, leave one rock group out and repeat from the opposite direction. Examine median, upper-tail and maximum errors with counts in metres, pixels and seconds separately. Check for spatially coherent drift. Repeated marks on one rock count as one group.
4. If residuals grow, shorten the window. Revisit lens calibration, timing, baseline, station identity and loop constraints before moving geometry. Keep any local deformation experimental. Compare section width, neighbour distances, area change, reversed triangles, intersections and every protected earlier join. Reject the update if it distorts the passage to fit the line.
5. Approve only a reproducible improvement within the declared budget with protected references unchanged. When a check influences the next fit it becomes development evidence. Find a new blind check or mark the result provisional. If an unresolved fragment repeats existing coverage, archive its evidence without inserting duplicate geometry.

## 5 • Dense work and visual review

Rank candidates by visible unrepresented area, quality of actual viewpoints, likely scientific gain, ambiguity and cost. Pilot the best tile first. Measure supported new area at a fixed resolution and report the denominator. Track point density, photographic support and interpreted plan cells separately.

Mesh a verified copy only. Compare sections and laser-to-mesh distances on withheld patches. Keep holes where data end. Maintain separate layers for observed surfaces, derived interpolation and explicit sketch guidance. A large unobserved room is still one room when the evidence supports it. Preserve islands and superimposed levels. Use a colour profile, inspect visibility, prefer sharp and oblique-complementary views, and correct exposure within groups of shared observations. Never globally tint data to imitate another site. Keep the original photos, UVs and a geometry fingerprint. Recheck gaps and colour transitions after simplification.

Stop a refinement when it adds no independent support, changes less than the measurement uncertainty or makes protected checks worse. Record the missing observation that could reopen it. A clear unknown is a valid result.

## 6 • Generate and release

Build separate metric and illustrative products. The pilot creates one plan, elevation and model per approved input. Use [Blender](https://www.blender.org/) for a textured master or sectional cutaways and [Inkscape](https://inkscape.org/) for editorial editions. Keep a layered source. Tie labels to model coordinates. Check true print scale, datum, direction, crossing separation, label collisions and colour. Keep inferred water edges, artistic infill and filtered fragments reversible and identified on a legend or accompanying sheet. Never infer survey grade from camera residuals.

Have a second reader reopen the GLB, compare several spans to known lengths, inspect openings from both sides and print a ruler check. Redact location data, station names, EXIF, file paths, embedded extras and personal details where needed. Review whether the shape itself is sensitive. Confirm source, map, logo and photograph rights independently. Keep full records private. Fill [release.csv](../templates/release.csv), inventory the approved folder, verify a separate copy and freeze a numbered edition. A correction gets a new revision. Publication is a separate owner decision.

AI can suggest candidate frames or draft notes. Every decision above has a manual path through logs, visual comparison, measurements and explicit numerical checks. Do not send private field data to an external service by default.

# Temporary survey plates • OE-001 to OE-010

This kit uses ten AprilTag tag36h11 patterns, numbered 1 to 10. Each plate has a permanent inventory ID and a temporary placement. Give the trip a new deployment ID. After removal or repositioning, never assume the same plate represents the same place. Use this for recording observations only. Follow site permissions and recovery procedures. Keep survey targets distinct from navigation markers and clear of guideline use. The template describes plate geometry only.

## Print and mount

Use the supplied PDF, or generate a clean set from the CaveFlow source root using Python 3.11 or 3.12 in your virtual environment.

```sh
python -m pip install ".[tags]"
python -m caveflow tags print runs/kit
```

1. Print A4 at **100% actual size**, single sided. Disable fit, shrink and borderless enlargement. Use opaque white matte waterproof stock. Pages 1–3 provide ten labels and a measurement table. Page 4 is a full-size mounting template. Page 5 is the field log. Print the last two on plain paper. The SVG alternatives in `labels/` use physical millimetres. Never mix two copies of one ID.
2. Check the 100 mm ticks on every label page and both axes of the template. Trim only at the corner marks. With the ID readable, place the 80 × 90 mm label 3 mm from the left and 5 mm from the top of the 100 × 100 × 3 mm plate. The black square is 64 mm across with an uninterrupted 8 mm white margin. The orange acrylic remains exposed at right.
3. For a lower-right hole, the template shows a **6 mm example** centred 12 mm from each adjacent edge. It leaves 2 mm between the bore and label. Test your actual fitting on scrap. Follow the acrylic supplier's requirements, allow for edge rounding and check the complete hardware movement. The template does not rate the attachment, prescribe line placement or establish access permission. If hardware obscures the label, change the mount. Do not enlarge the hole by default.
4. Measure the mounted **outside black edge** across both axes with callipers. Preserve the master and edit a copy of `registry.csv`. Fill `measured_width_mm`, `measured_height_mm`, `uncertainty_mm` (positive) and `measured_on` (YYYY-MM-DD) together. Record a realistic uncertainty from the instrument, edge definition and repeat readings. Leave all four blank if unmeasured. Never use plate width or label width for tag scale. Keep the registry version associated with that trip. Recheck after replacement or damage.

The optional `--mount plain` design has a 72 mm black square on a 90 × 96 mm label and no drilling template. Use its own registry. The same ID cannot tell CaveFlow which design was printed.

## Record the deployment

Make a private copy of `deployment.csv`. Use all ten rows, the same deployment ID on each (letters, digits, dash, dot or underscore, beginning with a letter or digit). Use a different ID if markers are reset. Keep checks and fitting controls separate. Photograph each placement and nearby fixed rock, including close, oblique and wider context views. Measure longer independent spans between well-defined fixed endpoints. For a first X5 trial, include a front-facing full-resolution view around 1–1.5 m and two translated views. Avoid glare, blur, folds and lens seams. Capture clean views after retrieval for texturing.

Record `placed_at`, `landmark`, `placement_photo`, `stability`, `recovered_at` and optionally `recovery_photo` and notes. Use consistent timestamped field records. Keep these separate from device times. Stability values are:

- **fixed** — placement confirmed against nearby rock for the entire recording, including the return. Supply a placement photo ID. A clip alone cannot establish this.
- **unknown** — placement cannot be confirmed.
- **moved** — any displacement or rotation. Exclude from geometric constraints.
- **unused** — never placed. Leave placement and recovery fields empty.

Account for all plates and any attachment materials. If recovery is outstanding, leave that time blank. Verify the physical count against the log.

```sh
python -m caveflow tags audit records/deployment.csv runs/count --deployment trip01
```

The audit emits `recovery.csv` and a hashed run record. Exit 2 lists outstanding IDs or indicates input error. A clear log cannot verify actual recovery. The printed checklist works offline without software.

## Detect and review

Use a fresh output folder per recording. Use one photograph, a directory containing only supported stills, or a local video. Keep run folders and logs outside the photo directory.

```sh
python -m caveflow tags detect photos runs/photos-check --registry records/registry.csv --deployment trip01 --log records/deployment.csv
python -m caveflow tags detect clip.insv runs/video-check --registry records/registry.csv --deployment trip01 --log records/deployment.csv
```

Video requires FFmpeg and FFprobe on PATH with support for the input codec. The detector reads all visible video streams except attached pictures, in sequence, at native resolution with no autorotation. Check the reported stream count against your recording. Split-file recordings require a separate run per file. This is a 2D detector. It does not stitch, undistort, correct for refraction, join camera clocks or map observations into the cave. Original lens views may need calibrated reprojection near their edges. Use `--stream 0` for the first video track only. Default stride 1 checks every frame. Use larger `--stride` only for exploratory scans. Keep all frames for time lapses. Input hashing reads the source before and after the run. No decoded video is stored.

- `detections.csv` records the deployment, source, zero-based video stream and frame, source presentation timestamp in seconds, dimensions, ID, calibration and detected corners. Pixel origin is the upper-left stored pixel centre, X right and Y down. C0–C3 are top left, top right, bottom right and bottom left **with the printed ID upright**. The centre is the intersection of the projected diagonals. Still images have no video time. Group observations by deployment and ID. Keep raw-lens and rendered coordinates separate.
- `summary.csv` lists every ID, counts and the largest unflagged view by shortest edge. Review those frames and the surrounding rock. No detection does not establish absence.
- `run.json` records software versions, options and checksums. Exit 0 means the screen completed without review flags. Exit 2 with a completed REVIEW record means inspect detections, coverage or recovery. An interrupted run or input error without a complete record must be retried in a fresh directory.

Unknown IDs, duplicates in one image, small or clipped observations, unused plates found in imagery and suspect dimensions are held for review. The default 40 px shortest edge and 1 mm dimension discrepancy screens are practical starting values, not accuracy claims. Review marginal views manually. Even a correct ID may be a reflection. Cross-check other viewpoints.

Without the optional log, detections are identity only. A verified fixed plate with placement evidence is a tie candidate. It becomes a scale candidate only with a complete measurement record. Detection never modifies a camera, laser trajectory, surface or survey. Reconstruct fixed corners across multiple calibrated viewpoints before using measured edge lengths. Keep the four corners of one marker together when withholding controls. Reserve independent longer [span checks](spans.md) and recheck earlier rock joins. In dry passages retain the scanner as the geometric reference.

## Check registered plates

Install from the source directory with `python -m pip install ".[tags]"`. The features and raven-camera extras also include the detector. Open **Match points → Photos… → AprilTags…** on a practice dataset or run the following command.

```sh
python -m caveflow tags practice example-check
```

The example photographs show three synthetic plates in four views. Two have a 64 mm black edge and read close to 1 m per model unit. OE-003 has an 80 mm edge recorded as 64 mm. It reads near 0.8 m per unit and about +25% in size. Practice points stay separate from your control pairs.

### Field photographs

1. Select a CaveFlow sparse component and its original registered photographs. If storage is split, select the matching working folder such as `models/0` when prompted. Use a component spanning one fixed deployment. Image times are not checked against the log. Exclude photographs taken before placement, after recovery or after a plate moved. Raw video and stitched panoramas cannot be used directly here.
2. Choose **AprilTags…**, supply the registry and completed placement log, then enter the deployment ID. CaveFlow reads each registered JPEG or PNG in place, checks file hashes and rechecks evidence before showing results. Budget for two reads of the originals. Stop cancels between images. The CLI also saves the detailed review.
3. Select a plate. Compare the four leading crops with the placement photo. Check for movement, reflections and repeated IDs. The largest clear view comes first. Further views favour detail and separation between camera rays. **Review centre in Photos** loads the marks. Inspect the full photos, then choose **Use 3D point** to offer the centre as a control. A manual edit converts it to an ordinary photo point.
4. Reserve different plates or independently surveyed rocks as checks. Keep all four corners together. Never treat two sightings of one plate as independent controls. A placement reused on another trip needs its own deployment ID. Compare long measured spans before considering a scale adjustment. Keep the Raven reference fixed.

```sh
python -m caveflow tags triangulate sparse/0.ply plate-check --photos originals --registry registry.csv --log deployment.csv --deployment trip01
```

Add `--component work/models/0` for a separate camera folder. Add `--metric` only if the **input component** is already in metres. Use a new output directory outside the inputs. Keep `tag-review.json` and `run.json` private. They include names, measurements, coordinates and local provenance. Successful execution means the review ran. Check the decisions even when the command exits with zero.

### Reading the checks

| Decision | Meaning |
| --- | --- |
| Identity only | No documented fixed placement. No control or scale. |
| Tie only | Fixed and geometrically consistent. Missing measured dimensions. |
| Measured | Fixed with measured black edges and consistent geometry. Candidate for review. |
| Review | Weak geometry, insufficient views, or inconsistent projections or plate shape. |
| Review scale | A scale screen fired. Check the print, camera calibration, placement and nearby geometry. |

The detector screens short edges below 40 px, duplicates, badly printed plates and clipped borders. CaveFlow converts OpenCV pixel centres to the registration convention, undistorts the four rays and intersects the diagonals. It solves the centre and corners independently from 3–32 views with at least 3° of spread. Maximum projection error is 3 px. **Omit px** shows the largest error when one photograph is withheld at a time. Withheld and extra views must agree within 6 px. The plate screen checks longest to shortest edge ratio (1.08), perpendicularity (absolute cosine 0.08), diagonal midpoints (3% of the shortest edge) and axis scale ratio (1.05).

**m / unit** averages the measured width and height in metres divided by their respective reconstructed spans. **vs peers** compares that factor to the median of the other measured plates. **vs metre** compares reconstructed size to measured size when the model is metric. Percent signs have opposite interpretations for size and correction factor. One plate cannot reveal drift. With two, a scale ratio over 1.05 flags both. With three or more, a factor more than 5% from the whole-group median triggers review. Metric size errors above 5% also trigger review. The median includes flagged values and is diagnostic only. A bad plate can skew the peer column. Compare the physical locations and look for repeated differences across several plates.

These thresholds are screening heuristics, separate from the surface coverage stopping rule. Measurement uncertainty is recorded without propagating it into a confidence interval. Camera errors can be correlated across the whole group. The review never rescales or moves the model.

## References

- [AprilRobotics tag36h11 family](https://github.com/AprilRobotics/apriltag/blob/master/tag36h11.c) and [detection size convention](https://github.com/AprilRobotics/apriltag#pose-estimation). CaveFlow checks the generated dictionary against a fixed signature and normalises rotation.
- [ACRYLITE hole positioning](https://www.acrylite.co/resources/knowledge-base/article/how-far-in-should-I-drill-a-hole-from-the-edge-of-acrylic-sheet?category=working-with-acrylite-r) and [PLEXIGLAS drilling advice](https://www.plexiglas.de/en/service/processing/drilling-plexiglas). Check the actual material and fitting before manufacture.

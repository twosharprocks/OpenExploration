# Triangulate a rock from photographs

Open **Match points** and choose **Photos…** on the side whose coordinates you want. The photo view uses the same local frame as that 3D dataset. Cameras and geometry stay fixed.

## First try

If you have survey plates, choose **AprilTags…** for [automatic detection and scale checks](tags.md#check-registered-plates). On a practice model this opens a separate synthetic exercise.

1. Choose **Photos…** on the moving practice model. Click the white centre of B. Wait for **Best views** and click the first ranked photo. Compare the two close-ups and the blue diamond with the feature you selected. Choose **Confirm** if it is correct. Repeat with a different view. The four practice views are synthetic.
2. Scroll over the rock to zoom, drag to pan, or press **Fit**. A click replaces the mark in the selected photo. **Clear mark** removes only that observation. Choose any row to review it.
3. After two marks, inspect the provisional position. Rotate the 3D view to check the rays from different directions. The teal cross is the observation. The gold circle shows where the calculated point projects into a marked image. Turn off **Suggest** before opening another view for a blind manual check.
4. With three marks, check the pixel errors. Try moving one cross away from B. The point should fail validation. Restore it, then choose **Copy XYZ** to copy tab-separated coordinates or **Use 3D point** to return to the two models.
5. Click B in the fixed 3D view to complete the pair. Alternatively, triangulate B on the fixed side too. Repeat with other features, reserving separate rocks for checks. Follow the [matching guide](matching.md) to review the registration and save a separate copy.

## Choosing another photograph

With **Suggest** enabled, the first manual mark starts a background search of up to 12 other registered images. **Best views** lists the strongest alternatives. Click a row to inspect the original and recheck the proposal. A row never confirms a mark. After each confirmation the order updates to favour an angle you do not already have. After three marks the picker returns to **All photos** for error review.

| Column | Meaning |
|---|---|
| Angle | Smallest angular separation between this proposed ray and the rays already marked. Larger separation can improve depth estimation. |
| Detail | Local contrast, fine texture and exposure near the proposed pixel. |
| Match | Lower of the forward and reverse patch correlations. This is a similarity score, not a probability. |

**Stop** cancels pending reads and keeps completed results. **More** searches another batch. Click any unavailable-photo warning for details. Check the source before retrying. **All photos** retains every registered view in filename order, including ones with no strong match. Turn off **Suggest** before marking the source to avoid background photo reads and obtain a blind manual check.

For large sets, sampled cloud depths along the source ray help choose which photos to read first. The search spreads reads across different camera positions. Only a successful two-way image match and a forward ray intersection qualify a view for ranking. When the existing rays span less than 3°, the picker favours views that could meet that threshold immediately or together with a second available photo. Texture, exposure, image margins, angle and reverse error then determine the order. Nearby geometry can hide a feature and similar textures can still match. Inspect each suggestion. Batches do not modify camera poses, control points or project files.

## Reviewing a suggestion

Your first manual click sets the source. Each unmarked image is compared directly with that source. The tracker uses the two calibrated poses to narrow the search, compares local texture under different lighting and searches back to the original image. Return error is how far that reverse match lands from your click in source pixels. Even a small value can occur on the wrong rock.

- **Confirm** adds the proposal to the measured pixels. Alternatively, click the correct spot directly in the large image. A manual click always overrides a suggestion.
- **Dismiss** leaves the view unmarked. **Retry** looks again. Navigation alone never accepts a suggestion.
- **Set source** on another manual mark if the viewing angle changes too much. A confirmed suggestion never automatically becomes a new source. This limits drift.
- If the area is blank, repeated, at the image edge or hard to see, the tracker may offer nothing. Mark the view manually or try another. Check for reflections, shadows and moving features.

The search requires no AI service, GPU or extra dependency. Candidate patches need a normalised correlation of at least 0.76 in each direction, a lead of at least 0.065 over competing peaks and a reverse error no larger than 1.5 pixels. These are experimental filters. The existing triangulation and registration checks still apply. Use separately identified features and blind observations to check an alignment independently. A shared source click can bias every assisted mark.

Saved photo picks include a `confirmed` entry for each accepted suggestion with its original source, source pixel, hash and match diagnostics. Clicking a replacement turns that observation into a manual pick. Unconfirmed suggestions never enter the fit or the saved picks.

## Original photographs

- Select a registered sparse, fused or mesh result from a guided underwater photo run. The sparse registration must still be available, including for dense results. You can also open a standalone CaveFlow sparse component such as `0.ply` with its adjacent `run.json` and `models/0` folder. Use the guided menu for split storage profiles.
- Choose the original source directory used for that registration, keeping its relative file names. Only registered images are listed. CaveFlow checks the sparse coordinates, camera group and image hashes. It reads the selected JPEG or PNG without modifying it. A resized, edited, rotated or missing original needs investigation before continuing.
- Supported COLMAP binary camera models are SIMPLE_PINHOLE, PINHOLE, SIMPLE_RADIAL, RADIAL, OPENCV and OPENCV_FISHEYE. Pick in the forward-facing calibrated area. Raw video, stitched panoramas and unregistered photos lack the required perspective model or poses. A standalone GLB with only vertex colours or camera directions is insufficient.
- A bare PLY has unknown units. Keep the correct reference in metres and solve uniform scale for the moving unscaled model. A copied XYZ remains in its **original local frame**, even when a later alignment solves scale. Keep Raven fixed and retain separate dry and wet geometry pending independent waterline verification.

## Interpreting discrepancies

The solver undistorts each click, rotates the ray into model coordinates and finds the least-squares intersection by minimising squared perpendicular distances. Pixel coordinates use the original image with origin at the upper left and the first pixel centre at (0.5, 0.5).

| Check | Meaning |
|---|---|
| 3D rays | Gold marks the selected camera. Teal marks other observations. The white circle is the estimated position. The displayed point cloud is sampled for speed. |
| Spread | Largest acute angle between two rays. Below 3° the estimate is rejected. Seek another camera position with more lateral separation. |
| Fit px | Distance between the click and the projection of the point estimated from all marks. Maximum 3 pixels per view. |
| Omit px | Predict this click using only the other photos. Maximum 6 pixels per omitted view. An outlier may affect several rows. |

Choose 3–32 different camera positions. Two views give a provisional result only. All projections must be in front of their cameras and the solution must be sufficiently well conditioned. These thresholds screen for inconsistent image picks. They cannot detect a shared calibration bias, establish scale or assign a survey grade. Check a fixed, sharply identifiable feature with meaningful parallax. Avoid moving lines, people, reflections or bubbles.

## Review and replay

Choose **Photos…** and use the menu under the photo table to revisit a pending photo pick or edit a completed pair. Apply edits before closing. Complete both sides and use **Save picks**. A saved pair includes the original pixels, relative names, hashes, local XYZ, parallax and errors. Treat the file as private. To restore, select the same 3D inputs and units, open Photos on each side used and choose the original photo folder, close the photo windows and choose **Load picks**. CaveFlow recomputes the points and verifies the inputs.

The independent registration checks still need three non-collinear fit pairs and at least two separate check pairs. Even an excellent pixel fit is only one control. An accepted copy records transformed moving photo positions in `alignment.json`. Triangulated picks do not insert vertices, fill gaps or merge models.

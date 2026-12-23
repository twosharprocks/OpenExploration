# Match control points

Choose [Photos](photo-points.md) in either pane for a 3D pick derived from multiple calibrated photographs. A photo pick can be paired with a surface point, survey target or another independent photo pick.

Use **Match points** on the [desktop](desktop.md) to estimate one rotation and translation between two 3D datasets. The fixed side defines the local metric frame. An unscaled moving dataset can also receive one uniform scale factor. Neither source changes. The result is a separate copy for inspection.

## Try it with the practice models

1. Open **Match points** without a project. Compare the two views of the synthetic rock floor. Click A on each side, then B and C. These three pairs estimate the correction.
2. Pick D, E and F on both sides. These are independent checks. The check points do not influence the fitted transform. Use **Fit ↔ Check** to change a selected row's role, **Rename** to record an identity or **Remove** to repeat a pair. **Clear pick** cancels an unfinished pair.
3. Select **Preview correction**. The left panel shows the original overlap, the right the proposed correction. Teal denotes fixed geometry, amber denotes moving geometry and white shows their overlap in this projection. Rotate to see whether apparent coincidences persist. Check the scale bars, especially for different units or widely separated frames.
4. With the labelled targets, expect a maximum error of about 0.011 m. Try a 0.001 m tolerance after choosing **Edit pairs**. The screen should still allow inspection but disable acceptance. Choose a tolerance from the survey requirements and measurement uncertainty before working with real observations.
5. To test saving, return to the example's 0.10 m tolerance, preview again and choose **Accept copy**. Use a new local output location outside both input directories. Inspect the resulting GLB using **3D preview → Open PLY or GLB**.

## Use your own data

Open a saved project and select completed results in the two menus. From **3D preview**, the Match points button can bring the selected result into a fresh matching session. Prepared files can also be loaded independently with **Open**. Replace both practice inputs before using real observations.

- Put the reference on the **fixed** side. A guided Raven audit stays fixed. Choosing an external file cannot establish its instrument or provenance, so verify the source and units yourself. Keep the established Raven frame and include protected joins as independent checks.
- Use a bounded PLY, a single-primitive CaveFlow GLB or a metric station table. PLY units are unknown until you confirm **Metres**. Only confirm after checking units. Use **Solve scale** for an unscaled moving model. The scale is locked for metric datasets.
- For surveyed points, supply an unmodified CaveFlow stations CSV with columns `station,x_m,y_m,z_m` or a CSV with exactly `id,east_m,north_m,up_m`. Use metres in one local coordinate frame. IDs must be unique. An AprilTag centre needs a known 3D position in that frame. An image pixel, unlocated detection or geographic latitude and longitude is insufficient.
- Drag to rotate, Shift-drag to pan and scroll to zoom. Use **Link views** for similar angles, **Top** for local XY and **Cut** to expose interior surfaces. Mesh clicks use the frontmost visible triangle and barycentric coordinates. Point clouds and meshes over 500,000 triangles snap to displayed vertices. Named targets snap to their actual positions. Check the feature from another direction to avoid selecting the wrong depth.
- Use at least three well-spaced, non-collinear fit points and two genuinely independent checks. Choose fixed corners across the whole overlap, including changes in height. Avoid movable targets, air bubbles and points on inferred infill. Different reconstructions derived from the same photos are not independent evidence.
- **Before** is the raw numeric separation in metres when both inputs use metres. It may include arbitrary changes of origin. A dash indicates incompatible units or an incomplete fit. **After** is the 3D residual length. XYZ is corrected moving minus fixed in metres. The check RMS uses only withheld pairs. The maximum includes all pairs. White overlap alone does not establish a 3D match.
- Review red rows and re-identify any disputed points. A rigid fit cannot cure local distortion. Keep dry and underwater observations separate until the waterline tie and heading have independent support. These diagnostics do not establish a survey grade.

## Saving and replay

**Save picks** writes a new folder with `matches.json`. Reopen the same inputs in the same order with the same unit choices, then use **Load picks**. The file identifies inputs by content hashes and stores the point or triangle selections. Keep the original files. Pick files contain local data and belong in a private workspace.

**Accept copy** requires a rendered preview, at least three fit and two check pairs, unchanged sources and all residuals within tolerance. Editing invalidates approval. With a storage profile select the output root or a folder within it. Each export has a new name. Only folders with a final `alignment.json` receipt are accepted.

| File | Purpose |
|---|---|
| `aligned.glb` | Moving geometry transformed to the fixed local frame. No reference geometry is merged. |
| `matches.json` | Reopenable picks, source identities and settings |
| `controls.csv` | Numeric inputs for the existing surface registration command |
| `alignment.json` | Transform convention, scale, individual residuals, exported precision and checksums |
| `poses.json` | Transformed camera centres and directions when available |
| `targets.csv` | Transformed named targets when available |

For an original moving PLY, replay the numeric controls using `python -m caveflow surface moving.ply review --controls controls.csv --limit 0.10`. Substitute the actual tolerance. Add `--solve-scale` only when the original fit solved scale. Use a fresh destination. The GUI replays these controls and checks the exported GLB before writing its receipt. Processing checkpoints and previous registrations are never overwritten.

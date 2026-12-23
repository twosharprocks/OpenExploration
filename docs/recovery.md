# Recovering underwater coverage with fixed cameras

Use this after [overlapping sections](whole.md) with the surfaces extra, COLMAP 4.2 and CUDA. It tests additions to the original screened mesh. It cannot repair a bad camera solution or invent surfaces beyond the first mesh candidate. Use a new local directory. Keep source photography and the completed trial read-only.

## Select photographs

The registered input is the original distorted COLMAP model with the same image names and poses as the trial. Use single-image frames. A dry run lists the required images and storage estimate. Replace the example groups with IDs in plan/sections.json.

```sh
python -m caveflow.recover trial registered photos recovery --sections s000 s001
```

The default targets are rejected triangle centres sampled on a 12 cm grid. Alternatively pass `--targets targets.npz` instead of `--sections`. Use NumPy numeric arrays indexed by section ID with one XYZ row per search location in the registered metric frame. Preserve an independent evaluation set before using reference data to choose search areas. Targets influence the view list only. No target becomes a vertex, survey constraint or camera adjustment.

CaveFlow projects targets through the completed undistorted camera bank. It discounts missing depths and shadows behind measured rock. The selector favours near, consistent views and adds neighbours with shared tracks, up to 40 photos per group by default. Inspect exposure, blur and field coverage. Projection cannot guarantee a visible or textured wall.

## Reconstruct and test

Supply only the selected images if storage is tight. Keep names and crops identical. If each dimension is double the registered dimensions, use `--factor 2`. The factor changes camera pixel units only. Use 1 for matching input dimensions. Larger stereo sizes cannot restore detail absent in the source. Set the reserve above the storage needed by concurrent jobs.

```sh
python -m caveflow.recover trial registered photos recovery --sections s000 s001 --edge 1600 --reserve-gib 50 --run
```

The run writes the selection, camera subset, higher-resolution depth maps and a fusion with three consistent pixels minimum. It verifies unchanged poses. The direct check compares the candidate boundary faces to disjoint camera lists. The pooled check queries each vertex, each edge midpoint and the centroid against the original fused measurements before grid thinning and the new fused cloud. Each probe must pass the original distance limit. The original maximum edge length remains in force. Repeated tile samples never count as independent votes. Reject faces with more conflicting deeper views than supporting views, allowing one disagreement. Retain edge-connected groups covering at least 0.01 square metres with two or more faces touching original mesh edges.

Inspect `recovery/pooled/patches` in the fixed frame. The files contain only proposed additions. Never assume that an empty result means the passage is closed. Direct and pooled tests use related imagery. Depth agreement can be wrong in silt, reflections, low texture or occlusion.

## Evaluate and apply

Evaluate candidate patches separately against a trusted fixed-frame reference. Never align the patches to it. For each patch in the index supply a matching filename with extension .npz in a checks folder. Use the following fields.

* `mesh` and `baseline` are scalar SHA-256 strings for the patch PLY and original supported PLY.
* `forward` contains at least 1,000 area-weighted patch-to-reference distances, in metres.
* `before` and `reverse` are distances from identical reference positions in that section to the baseline and patch respectively. `test` is a matching boolean array selecting held-out positions.
* `intersections` counts unintended intersections. Shared topology on an original candidate boundary is expected. Inspect for false bridges and intersecting surfaces.

```sh
python -m caveflow.recovery_pool trial recovery recovery/pooled --assess checks working
```

These experimental acceptance limits require a median of 4 cm or less, a 90th percentile of 10 cm or less, no reported intersections and at least one held-out sample newly within 10 cm. They measure agreement with the supplied reference. They do not assign a survey grade. Keep weak or unverified groups as proposals when independent checks are unavailable.

The output records each decision and appends accepted triangles to a separate PLY and GLB. All original vertices, colours and triangle indices are compared after writing. A fully rejected run writes only a decision. Reopen the GLB, test fixed reference samples again, check topology and retain the evidence with the working copy. Do not replace the original trial.

## Stop low-yield follow-up passes

Use the same reference samples, section ownership, order, metric frame and held-out split for every pass. Measure the change from the **preceding accepted model**. For additions, the closest accepted patch or baseline surface wins at each sample. Overlapping gains count once. For a replacement, pass distances to the complete replacement into `coverage_stop.decision` so losses count too.

The default threshold is 5% relative improvement per section. Going from 100 covered samples to 105 qualifies for another pass. Going from 105 to 109 keeps the validated gain and stops. A failed fit, no net gain, no patch or complete coverage also stops. A first positive result from zero can continue if gaps remain.

```sh
python -m caveflow.recovery_pool trial recovery recovery/pooled --assess checks working --min-improvement-pct 5
python -m caveflow.recover trial registered photos next-pass --sections s000 s001 --previous-decision working/decision.json
```

Pass the latest decision on every follow-up, including with `--run`. Omitting it starts a fresh investigation. The planner checks the camera bank and skips stopped sections before allocating work. A missing decision for a requested section stops the command. Use the same bank and a compatible baseline for further stereo. The gate does not convert a deformed display mesh into a new COLMAP reconstruction. Never reapply the same patch against the same baseline as a new gain.

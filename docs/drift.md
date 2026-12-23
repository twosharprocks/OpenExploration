# Testing scale drift in a sparse reconstruction

Use this experiment when repeated photographs disagree around a bend or when short camera spacings change along a loop. It adjusts a copy of one binary COLMAP component from its existing image measurements. The image check is useful even if no survey exists. Physical scale still requires measurements independent of the reconstruction.

## Prepare the experiment

Run from the toolkit root in an isolated Python environment. Use a read-only source and separate, fresh output folders on a local drive. Budget space for another sparse model if exporting. Direct sparse solving can use substantially more memory than the default solver. Start on a representative component.

```sh
python -m pip install ".[drift]"
python -m caveflow.drift data/sparse/0 work/locked --variant fixed --seed 17 --steps 180 --threads 4 --direct
python -m caveflow.drift_check data/sparse/0 work/locked work/locked-check
python -m caveflow.drift data/sparse/0 work/revised --variant opencv --seed 17 --steps 180 --threads 4 --direct --export
python -m caveflow.drift_check data/sparse/0 work/revised work/revised-check
```

Run each check independently. Exit code 2 can mean either a review result or an execution error. Check the terminal message and whether a completed check report exists. A control that needs review is still useful. Keep the split seed identical between variants. Repeat promising experiments with another seed in fresh folders.

* **fixed** optimises poses and points with the incoming lens calibration locked.
* **native** also refines focal length and extra lens coefficients in the input model.
* **opencv** requires RADIAL cameras. It starts with equal focal lengths, the existing principal point and two radial coefficients, and zero tangential terms. It then refines all eight parameters per camera ID. Check that camera IDs represent consistent optical configurations.
* **--export** writes a training-only binary component under `training/`. Excluded frames and withheld points are intentionally absent. The input images and database are never copied. Existing depth maps, dense surfaces and textures still correspond to the original poses.

## What the solver does

1. Read the binary model into memory and fingerprint its binary files. Use one connected component with an ordinary perspective lens and one sensor per rig. Multi-sensor rigs are rejected. Do not apply this to a fixed laser survey, a surveyed control network or a stitched panorama.
2. Screen out poses with fewer than 12 points or farther than five median radii from the component median. Inspect every exclusion. Long branches with sparse coverage may fail this compact-scene heuristic. Reject the trial if the screening fragments the network or removes a real branch.
3. Exclude whole tracks touching screened poses. Unite tracks sharing a rounded pixel in an image, including transitive ties. Hash the seed and minimum point ID of each group to reserve about 20% for checking. Point IDs must remain stable across trials.
4. Run CPU bundle adjustment with a 3-pixel Huber loss and a two-camera gauge. The direct option raises the direct sparse solver threshold and initial trust radius. A trimmed similarity brings the result back into the input frame. No reference positions, field controls or arbitrary regional scale factors enter the fit.
5. Read `candidate.json` for the termination status, lens parameters, per-image support and poses, excluded and held-out point IDs, and the similarity. Check `run.json` for hashes and solver settings. Treat a usable unconverged solution as exploratory.

## Decide whether the change helps

The checker verifies input and candidate hashes. For each reserved point with at least four observations it sets aside one view, intersects the other rays by least squares and scores the angular miss at the unused view. Both variants use the original camera focal length to express angles in pixel equivalents. Degenerate intersections and predictions at or behind 90 degrees count as failures. Short tracks are counted separately.

Inspect the check's `points.csv` by camera and region. `IMAGE CHECK IMPROVED` requires a lower median and no regression in the 90th percentile, invalid predictions or errors above ten pixel equivalents. This is a screening result. The original reconstruction already saw these tracks. Pixel grouping reduces duplicate leakage but cannot guarantee that nearby patches are independent.

Before using the result for further modelling, require convergence, plausible lens parameters and coverage, fresh cross-pass correspondences outside fitted features, and agreement with independent scale observations wherever possible. Define test pairs and spatial blocks before looking at the revised fit. Compare the same pairs in one common frame and report both signed and absolute length differences. A reference derived from the same photos can reveal disagreement but cannot certify accuracy. Inspect local outliers even when the overall median improves.

Keep trial outputs private when they include site identifiers, source paths or coordinates. Save the source hashes, full commands and software versions. Promote only a reviewed copy. Revalidate any later fit using additional tracks before rebuilding surfaces.

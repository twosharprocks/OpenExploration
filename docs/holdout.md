# Check a proposed surface using withheld photographs

A mesh can get closer to a reference sample without adding any new rock. First find the nearest point **on the candidate mesh** to each apparent gain, then measure those points against the existing mesh. Group nearby samples by patch. Draw comparison samples from areas already covered. Use the same registration and scale throughout.

## Choose the photographs before examining their depths

Start with one registered COLMAP binary model. Keep a list of every view that influenced the original dense reconstruction. Put the relative names in `exclude.lst`, one per line. List the subset that faced the area in `focus.lst`. The earlier [dense trial](dense.md) at `runs/original` should use a subset of the excluded views.

```sh
python -m caveflow.holdout models/0 focus.lst exclude.lst runs/choice --count 24
python -m caveflow.dense models/0 /archive/photos runs/check --selection runs/choice/selection.lst --edges 960
```

Review the images, costs and selection. Repeat the dense command with `--run`. Each selected camera needs at least eight shared sparse tracks with the focus set, plus three selected neighbours sharing at least eight tracks each. The selection favours overlap. Use `--minimum` (inclusive) and `--maximum` (exclusive) for distance from the nearest **focus** camera centre in model units. Use disjoint distance bands or include previous check views in the next exclusion list. Confirm the target lies in frame and inspect foreground obstructions. A viewpoint change can hide a small patch.

## Evaluate fixed points

Create a NumPy array with 1–10,000 rows of XYZ coordinates in the native parent model frame, with no header or point identifiers. For example, for a three-column CSV without a header use

```sh
python -c "import numpy as np; np.save('targets.npy',np.loadtxt('targets.csv',delimiter=',',ndmin=2))"
python -m caveflow.support models/0 runs/original runs/check exclude.lst targets.npy runs/evidence --edge 960 --tolerance 0.05 --angle 8 --inventory receipts/photos.json
```

Use a [CaveFlow inventory](archive.md) whose keys match the registered photo names. Without `--inventory` only the training and check run hashes can be compared, and other exclusions are checked by name. The example tolerance is 5 cm **only** if the native model unit is one metre. Divide the tolerance in metres by metres per native unit when using a similarity transform. Undo the placement transform on XYZ as well. The tool compares the camera poses to the parent. It cannot establish the coordinate frame of an arbitrary array.

Use undistorted PINHOLE camera models and photometric depth maps at the same resolution. Each signed residual is measured depth minus expected camera-axis depth at the containing pixel. A negative value may indicate foreground occlusion. Invalid or missing measurements give no support. Three agreeing maps with a pair of rays separated by 8°–90° pass the default screen. Repeat at tighter and looser tolerances in fresh directories.

Read `summary.json` and `observations.npz`. Camera names index rows of `errors`, `uv` and `z`, and input point order indexes columns. Inspect regions of agreement and disagreement, nearest fused cloud distances and sensitivity on the comparison samples. Separate photos may still share a sparse solution, a dive and the same lighting. This screen cannot establish survey accuracy. Require repeatable rock detail over a continuous patch before editing an accepted model. Leave unsupported openings unresolved.

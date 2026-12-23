# Compare a repeat camera trajectory

Use this check when a local reconstruction and an existing metric solution contain the **same exposures**. Match them by original file identity first. This check measures how well the local model predicts held camera poses in the reference frame. It cannot identify a rock, approve a join, or assign a survey grade. For different visits to a passage use the [rock workflow](photographic-traverse.md#check-a-separate-photographic-visit) to establish common observations first.

Prepare a private UTF-8 JSON array. Each item contains one exposure, like this synthetic row.

```json
{"id":"camera2-045","group":45,"local":[0,1,0],"reference_m":[3,6,0],
 "rotation":[[1,0,0],[0,1,0],[0,0,1]],
 "reference_rotation":[[1,0,0],[0,1,0],[0,0,1]]}
```

Use camera centres and right-handed camera-to-world matrices, with camera axes right, down and forward. For a world-to-camera transform (R, t), use R transposed for the rotation and minus R transposed times t for the centre. The local frame can have arbitrary uniform scale. The reference centres must be in metres.

Use one integer group for all cameras at a capture instant after checking clock offsets. Use consecutive acquisition order, including gaps. Include enough observations that every fit has at least six centres with lateral spread. For useful validation aim for substantially more, across turns and multiple distances.

```sh
python -m caveflow.visit poses.json checks.json --folds 3 --metres 0.10 --degrees 2
```

Each fold withholds a contiguous block of groups, fits a similarity to the remaining centres and predicts the withheld cameras. The report lists the fit scale, individual errors and the 90th percentiles. Pick limits before inspecting the results. Check the maximum errors and the support for each block too. Sparse observations can hide failures.

Exit 0 means every block met both limits. Exit 2 with a new report means review the trajectory. Invalid input also exits 2 and produces no completed report. Use a fresh report path. When both solutions share photos, the check measures agreement only. Keep independent survey controls for accuracy checks. No model is written or adjusted.

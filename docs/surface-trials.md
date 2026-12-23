# Test resolution, viewing angles and surface support

Use these local, optional trials on a single calibrated COLMAP component. No external service or AI is needed. Keep measurements, poses, lens parameters, exclusions and the common reference transform fixed. A dense tile is a test surface. It must not replace a measured laser boundary or close a real opening.

## Before running

Install with `python -m pip install ".[surfaces]"`. See [dense reconstruction](dense.md) for the external COLMAP and Blender requirements. Use a new directory per run and preserve inputs and masks. Check free space before running. Set the disk reserve for your machine and include concurrent work.

Choose test windows before inspecting differences. Include a well-covered area, an overlap, an edge and a known opening. Record centre and radius in both native coordinates and the comparison frame. The view selector expects native units. Measure scale independently where possible. If uncertain, identify the assumed scale as nominal. Never fit a different similarity for each tile.

Reserve other photographs for a [held-out depth check](holdout.md). Exclude these from every training selection. Keep rejected or weak cameras on the same exclusion list. The dense workflow accepts 5–100 distinct images per selection. A registered image may still be poorly supported.

## 1. Change only the resolution

Prepare a list of registered relative image names, one per line. Run a preflight first. After checking the proposed images and space, repeat with `--run`.

```sh
python -m caveflow.dense data/sparse/0 data/photos runs/resolution --selection prepared/base.lst --edges 960 2048 --reserve-gib 50
```

Compare the same camera names, hashes, lens parameters, original poses, sparse tracks and neighbour settings. Automatic stereo choices may vary. Record runtime, valid depth maps and point count. Check distances from raw fused samples to a trusted surface as well as mesh distances. To measure raw coverage, query the nearest fused point for each fixed reference sample in the same frame. Higher pixel count can add observations on an already covered wall while producing holes elsewhere.

## 2. Change the viewpoints at one resolution

The example uses a fictional native-coordinate sphere around (1, 2, 3). Replace these numbers and the input lists. Keep all seed photos.

```sh
python -m caveflow.complement data/sparse/0 prepared/base.lst runs/views --centre 1 2 3 --radius 2 --add 12 --shared 8 --angle 8 --exclude prepared/omit.lst
python -m caveflow.dense data/sparse/0 data/photos runs/angles --selection runs/views/views.lst --edges 960 --reserve-gib 50
```

Inspect the preflight and append `--run` to the second command. Each added image must share the minimum track count with each of two already selected views. Only tracks inside the sphere with three or more observations in the full registration count. The greedy score awards 1, 3 and 5 for the first, second and third observations of a track, plus 4 for its first useful ray pair between the specified angle and 90°. These are heuristic weights. A close camera can still add an oblique view. Check `selection.json` for why each view was added and whether the requested count was reached. Selection stops when overlap or benefit runs out. The tool cannot discover a region with no shared tracks.

## 3. Derive a conservative surface

Use a completed dense run. The example assumes one native unit equals one metre. Choose limits using local point spacing, uncertainty and the size of features you need to preserve. These values are illustrative.

```sh
python -m caveflow.surface_guard runs/angles 960 runs/supported --metres-per-unit 1 --tolerance-m 0.05 --max-edge-m 0.15 --workers 2
```

The filter verifies the paired mesh and fused cloud hashes. It checks each triangle's corners, edge midpoints and centre against the nearest fused point. The largest of these seven distances must pass, the longest edge must pass and area must be positive. The output PLY keeps the source units, positions, face order and RGB values of retained triangles. It renumbers vertices and drops other attributes. The input stays intact. `faces.npz` stores the original face mask, worst sampled distance, area, edge length and vertex mapping. Save the mask even if you reject the candidate.

This screen can remove real rock in sparse views. A near point across a thin wall may also pass. The seven probes cannot detect every small gap. Review silhouettes, topology, normals and independent photographs before using the mesh. The reader accepts coloured triangle meshes and fused point clouds within CaveFlow's review limits of three million vertices and two million triangles per file. Use smaller overlapping tiles for larger projects.

## 4. Compare and decide

Use the [Blender comparison recipe](dense.md) to produce paired NPZ files. Run on a common reference mesh, transform and seed. Each named model needs both a forward and a reverse distance array. For example, give the two models the keys `base` and `test` in the design.

```sh
python -m caveflow.paired runs/check/turn.npz runs/check/turn.npz runs/turn-review.json --before-key base --after-key test --limit-m 0.10
```

The checker requires identical reference XYZ samples in identical order. Forward distances measure the trial surface against the reference, using area-weighted sampling. Reverse distances measure the reference against the trial. Report median and 95th percentile forward distances, reverse coverage at the chosen threshold, gained and lost sample counts and the fraction of prior coverage retained. Keep overlapping windows separate. The output file must be new.

`IMPROVED` means no regression across the two forward statistics and overall coverage, with at least one improvement. It is a numerical screen only. Look at lost samples even when the net change is positive. A shared-photo reference measures agreement, not absolute accuracy. If a new face is supported only by the interpolated mesh, preserve it as a separate hypothesis. When a filter improves distance by reducing coverage, retain both outputs and compare the removed portions with reserved photographs. Missing evidence cannot establish a void.

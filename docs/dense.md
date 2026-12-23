# Is a larger image size worth it?

Use the [three surface trials](surface-trials.md) to compare resolution with additional viewpoints and screen triangles against the fused cloud. More samples alone do not establish better coverage.

Run this optional test after you have an accepted binary COLMAP reconstruction, the original image folder and enough GPU and local disk space. Use a fresh working directory on a local drive. The pilot uses COLMAP 4.2.1 with CUDA and experimental Poisson meshing. The input model must have poses and surviving tracks. Do not use the program to turn a few isolated pictures into an assumed connection.

## Select a pilot

First choose a registered image in a representative part of the project. Use a relative name exactly as stored in the reconstruction. The program grows the group by selecting the view with the highest sum of shared 3D tracks with already selected views. This favours overlap. It does not guarantee parallax, non-moving rock, lighting quality or full room coverage.

```sh
python -m caveflow.dense runs/sfm/models/0 prepared/photos runs/test01 --anchor frame004.png --count 8 --edges 960 2048 --reserve-gib 50
```

This command **only lists** views and an estimated disk allowance. For field data try 24 views, then review each selection. Repeat with `--run` to start the GPU job. Use `--selection prepared/group01.lst` instead of `--anchor` for a UTF-8 file containing one registered image name per line, with no empty rows. Set the reserve for your own disk, accounting for concurrent jobs. The estimate uses 32 bytes per possible square-image pixel per view per resolution, plus 512 MiB. It is a planning allowance, not an upper bound. Watch free space during the run. The reserve is rechecked between commands.

## What stays fixed

The run hashes selected images and model binaries, trims an independent sparse copy when needed, checks the surviving poses, undistorts the same views for each long-edge limit, runs photometric PatchMatch and fusion, then builds a trimmed Poisson candidate. The source model remains unchanged. The comparison checks the stereo selection policy recorded in the configuration. Automatic neighbours are chosen by COLMAP. Actual GPU computations are not guaranteed to repeat bit for bit.

Inspect the logs and `steps.jsonl` even on failure. The run stops on missing depth files. Check depth validity, moving foregrounds, fusion counts, gaps, scale and shapes separately. Keep the original sparse and fused clouds for comparison. Poisson can invent surfaces. Treat every output as experimental. Each new attempt requires a new folder.

## Evaluate against another surface

For candidate additions, [check the actual surface points against withheld photographs](holdout.md) before promoting any geometry.

Use a known transform for each component. Do not optimise it separately to make one resolution look better. The source checkout includes an optional Blender 5.2 script. Supply a trusted local reference mesh in the target frame. For a reference .blend, also give the exact mesh object name in the top-level `object` field. Candidate meshes must be triangle PLYs. Use applied transforms, no modifiers and no shape keys.

Example JSON for two candidates **already expressed in target metres**, with fictitious triangle count and location:

```json
{
  "reference": "reference.ply",
  "reference_triangles": 15112,
  "samples": 30000,
  "seed": 201,
  "regions": {
    "test1": {
      "centre": [1,2,3],
      "radius": 3.5,
      "models": {
        "lower": {"file":"lower.ply"},
        "higher": {"file":"higher.ply"}
      }
    }
  }
}
```

For a native, unscaled mesh add a `transform` object inside its model entry with positive `scale`, a 3×3 proper row-vector `rotation` and a three-number `offset`. The convention is target = scale × (source @ rotation) + offset. From the registered surface command, divide the row matrix by the scale to get rotation and use translation_m as offset. Apply only when the two source coordinate frames are identical. Files resolve relative to the JSON. Pick the region centre, radius, thresholds and sampling count *before* examining differences.

```sh
blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python tools/compare_surfaces.py -- design.json runs/check01
```

For each region the script samples triangles in proportion to area and rejects points outside the sphere. It uses the same reference samples for every candidate. Distances are 3D closest points on the full target mesh. Inspect `comparison.json` and retain the NPZ arrays for repeat checks.

* Candidate to reference measures surface agreement where a candidate exists. Less coverage can improve this score by losing difficult surfaces.
* Reference to candidate measures how well the candidate covers the fixed reference region. Use it alongside the first direction and split by level if needed.
* Check median, 95th percentile and shares within 10, 25 and 50 cm. These are diagnostic bands. Choose a tolerance appropriate to the survey before accepting a change.
* Compare runtime and storage. A larger mesh can contain more repeated or artificial surfaces. Inspect sections, withheld features and boundaries. Only promote a new result if those checks hold.

The pilot does not measure absolute accuracy or combine underwater and surface components. Keep failed trials for diagnosis. A useful outcome can be to keep the less expensive default.

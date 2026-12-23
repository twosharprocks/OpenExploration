# Connecting photographic camera streams

Use overlapping underwater photographs to test a missing view against a **fixed** registered camera sequence. The programme estimates the added camera poses from the photographs. Coarse locations only nominate photo pairs. It does not fit to a reference surface.

## Prepare

Install the surfaces extra and COLMAP 4.2 with CUDA support. Keep the source database closed and checkpointed. Use the exact feature database that built the anchor COLMAP binary model, with only those registered views and their original IDs. Prepare one local photo directory with the original relative names, camera-specific intrinsics and unique content across streams. Avoid spaces in image names. Use camera-specific directories if names overlap. Preserve the source data, images and metadata.

Build a JSON spec. The short example shows the keys only. Supply all anchor views and all selected views in each stream, in sequence order, with SHA-256 digests of the actual image bytes. Use a positive scale in metres per COLMAP unit, calibrated FULL_OPENCV intrinsics in pixels at the supplied image resolution, and approximate centres in any one common Cartesian coordinate system. These centres can come from a prior traverse or a rough synchronisation. Do not derive them from the desired final surface.

```json
{
  "anchor":"A", "scale":1.0, "window":10, "neighbours":13,
  "links":[["B","A"],["C","B"]],
  "params":{
    "B":[800,800,640,480,0,0,0,0,0,0,0,0],
    "C":[800,800,640,480,0,0,0,0,0,0,0,0]
  },
  "streams":{
    "A":{"a/01.png":{"sha":"replace","center":[0,0,0]},"a/02.png":{"sha":"replace","center":[1,0,0]}},
    "B":{"b/01.png":{"sha":"replace","center":[0,0.1,0]},"b/02.png":{"sha":"replace","center":[1,0.1,0]}},
    "C":{"c/01.png":{"sha":"replace","center":[0,0.2,0]},"c/02.png":{"sha":"replace","center":[1,0.2,0]}}
  }
}
```

## Run and verify

```sh
python -m caveflow.stream_map spec.json anchor_model anchor.db photos trial
python -m caveflow.stream_check anchor_model trial/mapped trial/streams.json audit --scale 1.0
```

Replace the example scale on the second line. The first command already performs the check. The second repeats it in a fresh directory. Allocate scratch space for the database copy, new features and matches as well as any later stereo processing. Use a fresh local output directory with an existing parent. The first command copies the database, adds calibrated views, matches neighbours within each stream plus the listed cross-stream pairs, then extends the registered model with anchor frames fixed. No automatic merge or dense surface change occurs.

Review `links/check.json` for missing photos and paths reachable from the anchor. The check rejects changed anchor poses and intrinsics. It separately intersects distortion-corrected rays from at least two views within each stream for each shared track. Require at least 3° spread, angular residuals within 0.5°, twelve paired tracks, four occupied 25 cm cells within 10 cm, median separation within 10 cm and at least 70% within 25 cm. The point files contain the midpoint in scaled reconstruction axes and the distance in metres. Apply the normal model rotation and offset for display.

A track may span multiple streams through a third camera even if a direct image pair was excluded. The two ray estimates share registration. Neither the track count nor the connected graph alone proves a correct join. Inspect poorly supported views, repeat the test without a connecting stream where possible, and compare against independent observations. A receipt records completion, including failed or disconnected links.

For a supported result, use the [section workflow](whole.md) on `trial/mapped` with the original anchor transform and fresh outputs. Keep the original model. Compare both additions and losses against identical frozen samples before replacing anything. Apply the [5% stopping rule](refine.md) on the new bank and preserve real gaps.

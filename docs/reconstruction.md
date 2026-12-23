# Guided reconstruction

Save a [project](projects.md), open **Processing → Reconstruction**, choose the stages and select **Preview stages**. Read the list before **Run next stage** or **Run all**. Both options start off. Changing a saved run's settings requires **New run**. It preserves the earlier results and performs the first inspection.

## Raven scans

1. Add a **Raven LiDAR / Above water** folder. Install the Raven dependencies and check **Software**. Enable **Track Raven scans in both directions**.
2. Each indexed ROS1 bag with one PointCloud2 and one Imu connection gets a separate [tracking audit](raven.md). Other bags receive index checks only. The decoder checks sensor frames, times and message counts.
3. Review both paths and the largest disagreement. Look at weak sweeps, rejected steps and the worst five-second window in the audit. The comparison measures consistency. Two tracks can share an error.
4. Select the audit row for `local.ply`, `review.json` and the path to `audit/diagnostics.csv` in `stage.json`. The filter requires support from laser samples withheld from fitting at a different time. Select the local preview row for `model.glb` and `map.pdf`. These show a levelled local frame in metres. Its horizontal axes have no surveyed north.

Keep restarts separate until independently checked. Validate timestamped onboard images and calibration before adding colour. Use exterior and dry 360 photos for detail against the laser geometry. No dry photographic reconstruction runs here.

## Underwater photos

1. Add **Camera photos / Underwater**. Each folder should contain only 5–200 distinct overlapping JPEG or PNG views with the same dimensions and orientation. Use one lens setting across selected folders. Split incompatible calibrations into separate projects. Prepare perspective views from raw 360 imagery first. The screen rejects 2:1 images as possible panoramas.
2. Check **Software** for the scientific dependencies and the COLMAP 4.2 executable. **Sparse** uses CPU feature extraction, exhaustive matching and mapping with two threads. Start small. Use the calibration field order shown for your camera. Enter intrinsics in pixels at the actual input resolution. Supplied intrinsics remain fixed.
3. Review registration counts, missing views, tracks, the individual component PLY files and `colmap.log`. The parent folder contains `registration.json`. With a storage profile, `sparse/run.json` points to the workspace. Check independent rocks, camera order and loop consistency. All components are unscaled.
4. **Sparse + dense** accepts 5–24 views per folder. Even **Run all** pauses after each sparse registration. Inspect it, then select **Resume** for the 480 px stereo test on NVIDIA GPU 0. This requires a CUDA-enabled COLMAP build. Only a single component containing every original photo can proceed. The pilot verifies camera poses and depth maps, fuses points and checks for nonempty mesh faces. Compare `fused.ply` against `mesh.ply` for unsupported faces over openings.
5. Establish independent scale and controls before metric exports or [coverage recovery](recovery.md). A successful pilot never joins underwater components to Raven automatically.

## Inspect before continuing

Select the completed stage and choose **View in 3D**. The [desktop guide](desktop.md) explains how to check coverage, camera positions and discrepancies. The GPU stereo pilot requires CUDA and is unavailable on macOS. Use the CPU sparse path on a Mac.

## Checkpoints and space

The [processing guide](processing.md) explains recovery. A retry gets a new directory. Forward and reverse tracking are separate checkpoints. Each sparse or dense job restarts as a unit. The reserve defaults to 50 GiB per local processing volume. Estimates are per job and cannot guarantee remaining capacity during concurrent work. Allow for retained attempts. With a [profile](storage.md), decoded bags use cache, tracks and COLMAP databases use working, and review exports use output. Keep these roots together for reuse.

Verification checks output hashes, including scientific work files, and re-reads the selected sensor bags and photos for their SHA-256 checksums at final validation. Ordinary status refresh still uses source size and modification time for media. Never edit source files in place.

## Terminal equivalents

Use the same options for a preview and the first action. Omit them to resume a saved run. The second example uses the [synthetic test camera](photographs.md#reproduce-a-known-scene). Its calibration only applies to those generated views.

```sh
python -m caveflow init Scan --source raven:dry raw/scan
python -m caveflow process Scan --raven
python -m caveflow process Scan --raven --run

python examples/photos.py test-views
python -m caveflow init Photos --source photo:wet test-views
python -m caveflow process Photos --photos dense --camera PINHOLE --params 700,700,400,300 --run
python -m caveflow process Photos --json
```

After reviewing the sparse fit, run `python -m caveflow process Photos --run`. For a CPU-only project choose `--photos sparse` at the start. Set `--reserve-gib` on the initial action to change the local free-space reserve.

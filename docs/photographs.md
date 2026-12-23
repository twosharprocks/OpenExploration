# Small photogrammetry pilot

The optional adapter uses the [COLMAP command line](https://colmap.github.io/cli.html). It was tested on 4.2.1 with classical SIFT on CPU. Install COLMAP separately and check `colmap help`. If it is outside PATH, pass `--colmap "path/to/colmap"` to the sparse command and use that executable for subsequent operations. Check local help for version-specific option names. A shell script or batch launcher may need a native executable path.

## Reproduce a known scene

The synthetic camera travels across three patterned planes. This exercise tests plumbing, pose convention and scale. It is easier than a real cave. Run from the repository root with the project Python. Use a new run tree for a repeat.

```sh
python examples/photos.py runs/photos
python -m caveflow sparse runs/photos runs/sfm --camera PINHOLE --params 700,700,400,300
colmap model_converter --input_path runs/sfm/models/0 --output_path runs/sfm --output_type TXT
python examples/test_rig.py runs/sfm/images.txt runs/targets.csv
python -m caveflow surface runs/sfm/0.ply runs/registered --controls runs/targets.csv --solve-scale --limit 0.01 --title "Synthetic camera check"
```

Confirm one component with all ten images in `colmap.log` before selecting 0. The fixture recovers camera centres from the [COLMAP pose format](https://colmap.github.io/format.html) and compares them to the simulated trajectory. Three centres are reserved. The 1 cm limit is specific to this synthetic test. The cameras share the same reconstruction. This exercise cannot establish real survey accuracy.

## Your own photos

If repeated passes disagree or the scale changes along the component, run a [drift trial](drift.md) before dense reconstruction.

1. Select 5–200 overlapping JPEG or PNG files from one camera, lens, medium and focus setting. Use a smaller translated loop first. Preserve original IDs, remove duplicates from the selection and resolve EXIF rotations on derived files. Keep the same dimensions and calibration. Avoid feeding a panorama to a perspective model.
2. For video, inspect the source with [FFprobe](https://ffmpeg.org/ffprobe.html). For short time lapses review every encoded frame. Real elapsed time can be much longer than playback. For ordinary perspective clips, an example of a bounded all-frame extraction to an existing empty directory with [FFmpeg](https://ffmpeg.org/ffmpeg.html) follows. Record source hash, stream and the start offset. Keep the frame timestamp table alongside the pilot. Validate boundaries against the decoded images, especially with variable frame rates.
   
   ```sh
   ffprobe -v error -select_streams v:0 -show_entries stream=width,height,time_base,avg_frame_rate,duration -of json clip.mp4
   ffprobe -v error -select_streams v:0 -show_entries frame=best_effort_timestamp_time -of csv=p=0 clip.mp4 > times.csv
   ffmpeg -n -ss 12 -i clip.mp4 -t 5 -map 0:v:0 -fps_mode passthrough -q:v 2 frames/%06d.jpg
   ```

3. For a 360 camera, inspect both raw lenses and the stitch. Either decode a calibrated lens per session or derive a fixed perspective view from each full sphere. For an actual equirectangular input, add `-vf "v360=input=equirect:output=flat:yaw=0:pitch=0:h_fov=90:v_fov=90:w=1024:h=1024"` before the output filename where the [v360 filter](https://ffmpeg.org/ffmpeg-filters.html#v360) is available. Save heading and exposure ID. Multiple directions from a single exposure give no translation. Keep them in separate pilots. Check against seam-free views and calibrate housings underwater. A proprietary raw export may precede this workflow.
4. Run `python -m caveflow sparse prepared/photos runs/pilot` for ordinary perspective shots. Default SIMPLE_RADIAL estimates focal length and distortion. Use `--camera OPENCV_FISHEYE --params fx,fy,cx,cy,k1,k2,k3,k4` with measured values for an appropriate lens. Providing parameters fixes the intrinsics. With OPENCV the last four are k1,k2,p1,p2. Do not reuse the synthetic parameters. This is a single-camera pilot, not a spherical rig solver.
5. Inspect `colmap.log`, each model and its PLY independently. Compare registered images against the intended coverage, track length, residuals and isolated groups. Do not add overlapping component counts. Preserve feature databases with their sidecars. Registration can vary across builds. For real field data replace the synthetic rig step with physical [control pairs](formats.md). Pick the source coordinates in the component and target coordinates on independently identified references. Never treat a raw sparse PLY as metric.

## Dense handoff after acceptance

This optional manual path needs a suitable GPU build for COLMAP PatchMatch. Budget storage separately. See the [dense reconstruction guide](https://colmap.github.io/tutorial.html). Use the original camera model and a new workspace for each trial. The following assumes a verified component 0 and the same prepared images. Inspect each output before advancing.

```sh
colmap image_undistorter --image_path prepared/photos --input_path runs/pilot/models/0 --output_path runs/dense01 --output_type COLMAP --max_image_size 1600
colmap patch_match_stereo --workspace_path runs/dense01 --workspace_format COLMAP --PatchMatchStereo.geom_consistency true
colmap stereo_fusion --workspace_path runs/dense01 --workspace_format COLMAP --input_type geometric --output_path runs/dense01/fused.ply
colmap delaunay_mesher --input_path runs/dense01 --output_path runs/dense01/mesh.ply
```

Inspect the fused cloud before accepting any mesh. Compare depth edges, holes and held-out measurements in sections. Retain the original component coordinates until you apply the reviewed control fit to the derived PLY in the same frame. If camera poses changed, remeasure the controls. A mesh may have no vertex colour. Use the fused cloud for colour review or preserve a UV-textured master separately. On builds with `mesh_texturer` inspect `colmap mesh_texturer -h`, then supply the undistorted workspace, approved input mesh path and a fresh output directory. Keep camera and mesh coordinates identical for texturing. The core pilot tests sparse reconstruction and PLY interchange. Dense processing, UV baking and seam cleanup require separate validation.

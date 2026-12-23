# Rematch photographs and test camera drift

Use this after [freezing A and checking B](blind-surface.md). The `features` extra includes the Python dependencies. Retain the stereo inputs, undistorted PINHOLE images, registered sparse poses, split assignment, mesh lock and depth audit. The experiment needs a metric frame. It has no AI service or external reference model dependency.

Check that camera IDs refer to the same physical streams across splits and that sorting image names within each camera gives capture order. Split views can be interleaved. A short gap in file numbering and a long break between recordings have the same effect on index order. Separate unrelated sessions before testing. Keep at least 2 GiB above the 50 GiB disk reserve for small trials. Descriptor memory grows with the total number of photos. Use a representative split first.

```sh
python -m caveflow.rematch trial run/stereo verify/matches
python -m caveflow.pose_probe trial run/stereo verify/matches run/stereo/locked run/check verify/probe
python -m caveflow.ray_check verify/matches verify/probe verify/projection
python -m caveflow.feature_review verify/matches verify/probe verify/projection verify/review
```

Choose fresh local output directories. The commands run a sparse verification experiment with 120 in-memory pose perturbations and an unchanged control. No fitted poses, meshes, databases or photos are overwritten. Use the original split, lock and audit for a retrospective replay.

## Review the original observations first

Read `verify/review/groups.csv`. A cell is a 40 cm cube located by triangulation from B views. Section labels use the nearest registered camera within 3 m. Nearby disconnected walls can share a cube. A patch is a connected piece of the locked surface previously confirmed by B. The same feature may occur in both summaries. Never sum them.

Each cell or patch needs three tracks from separate 5 cm spatial bins. The candidate with the lowest maximum B reprojection error represents its bin. Mesh assignment uses the closest frozen sample within 4 cm of the B position. Group offset is the length of the componentwise median A–B position difference. The second test projects B back into the A views, measuring both pixel error and perpendicular distance to the viewing ray. It uses B-valid landmarks even when A loses its triangulation. It takes medians over views per track and tracks per group.

* **within_limit** means neither check exceeds the experimental 4 cm review threshold.
* **depth_review** means 3D positions differ while the perpendicular miss stays within tolerance. Inspect the limiting angle and seek another camera farther to the side.
* **ray_review** means the landmark contradicts the viewing rays at the threshold. Recheck the feature and camera poses before any adjustment.
* **insufficient** means too few independent spatial bins with valid triangulations. Keep the coverage gap visible.

Use track_ids to retrieve observations by index in `matches/rays.npz` and names in `matches/match.json`. The UV positions follow COLMAP's pixel-centre convention. Check `angles.csv` before changing the minimum parallax. The limiting angle is the smaller of each split’s widest ray pair. The sweep recalculates 3D offsets after removing narrow-angle tracks. The rechecked_flags column counts original alerts still measurable at each cut. A drop to zero can mean all the suspect groups disappeared.

## How to interpret the benchmark

The matcher uses contrast equalisation, RootSIFT, mutual nearest-neighbour ratios below 0.78 and an image-only fundamental matrix check. It searches the next six images within the same camera stream by default. Use `--window` and `--limit` to vary the search and feature count. A track must have distinct images and at least two observations per split. Each side must have at least 3° of parallax, positive depths and no reprojection residual above 2 pixels. The grouping stage uses poses. No stored point IDs or reference mesh distances determine the matches. The procedure cannot certify that matches depict fixed rock.

Images and descriptors stay fixed while camera centres move before ray intersection. Use `projection/rates.csv` for the combined test. It compares unchanged groups with movements in both directions on three coordinate axes. Each of the five sizes is a peak displacement in centimetres. Translation moves all A centres equally. Ramp grows linearly and bow follows a squared sine of image order per camera, normalised to the largest A weight. Common moves both sides together and must leave relative checks unchanged. This last control explains why independent survey anchors matter. Camera rotations, lens calibration errors and missing photographic overlap remain separate problems.

Divide combined by tests for the rate of new alerts among previously clear groups. Lost counts missing A triangulations and recovered counts those still flagged by the B ray check. Unresolved means missing with no ray alert. These remain in the denominator. Local columns restrict the comparison to groups with median imposed motion of at least 5 cm across participating A images, using a per-track median first. Actual movement is known only for this synthetic experiment. Repeated directions and nearby groups are correlated. Do not use detection rates as a measure of surveyed accuracy or as authority for automatic correction.

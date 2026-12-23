# OpenExploration • CaveFlow

**New in this preview** · [Design an A2 plan or save an offline 3D viewer](docs/presentation.md) from **3D preview → Share & map**. Try the full workflow with Lantern Hall before using field material.

Take survey shots, a laser export or a set of overlapping photographs through to a **3D model and a printable plan and elevation**. Work locally. No AI service, account, GIS server or paid processing software is required for the examples.

**0.2.0a14 • experimental alpha • [MIT](LICENSE)**. Start with one surveyed loop or a single room. Review every fit before combining observations. Use these models and maps for documentation only. Do not use them for navigation.

**[Try the standalone desktop and Lantern Hall](docs/standalone.md)**. Choose **Project → Explore demo cave** to inspect a synthetic survey, introduce a bad shot and export two maps and models. Portable builds are experimental.

**[Desktop setup and 3D preview from source](docs/desktop.md)** for macOS, Linux and Windows. Explore the built-in example, or select a completed stage and choose **View in 3D**. No GPU is needed for viewing.

**[Match control points](docs/matching.md)** to align rocks, stations and survey targets in two 3D datasets. Compare the original and corrected positions, test independent points and export a separate aligned copy.

**[Match original photographs](docs/photo-points.md)** to mark a rock once, find the best alternative views and triangulate the observations you confirm.

**[Check scale with AprilTags](docs/tags.md#check-registered-plates)** in registered photographs. Try the built-in three-plate test to see how a print error affects a reconstruction. Read the [alpha release notes](docs/release.md) for scope, limitations and feedback.

**Have your own folders?** Open the [project launcher](docs/projects.md) with `python -m caveflow.launcher` or double-click **Launch-CaveFlow.cmd** in the Windows source folder. Assign a type and setting to each folder. Use [guided processing](docs/processing.md) to check inputs and resume after a break. In **Processing → Reconstruction**, opt into [Raven tracking or underwater photogrammetry](docs/reconstruction.md).

**New here?** [Install and try a synthetic cave](#first-run), then [run both examples](#reproduce-both-examples). For field data, start with the [field-to-release workflow](docs/field-to-release.md). See [the alpha checklist](docs/alpha.md) before sharing outputs or testing a release.

If your archive and processing drive are separate, [configure storage](docs/storage.md) and preview all four directories before starting a run. Existing direct-path commands work unchanged when no profile is selected.

## Choose a workflow

| Starting point | Guide |
|---|---|
| First time here | [Run the offline demo](#first-run) |
| Field observations | [Capture, preserve, validate and publish](docs/field-to-release.md) |
| Survey shots | [CSV formats and coordinate conventions](docs/formats.md) |
| Dry cave | [Raven tracking and checks](docs/raven.md) |
| Overlapping photographs | [Ten-view photographic example](docs/photographs.md#reproduce-a-known-scene) |
| Registered model | [Printable plans and cross-sections](docs/map-editions.md) |

<details>
<summary>All workflows and specialist checks</summary>

| You have | Start here | What you get |
|---|---|---|
| Tape, compass, clino or paired depths | `survey` with [CSV](examples/shots.csv) | Adjusted stations, 3D linework, raw loop errors and leg corrections |
| Independent distances or compass checks | [Check spans](docs/spans.md) | Report local scale and bearing differences and find checks sharing a rock |
| Temporary survey plates | [Print, detect and recover AprilTags](docs/tags.md) | A4 artwork, a calibration registry, per-frame corners and a deployment log |
| A local metric laser or coloured mesh export | `surface` with a PLY | Point or triangle GLB and a source-colour sheet |
| A reviewed north-up surface or registered layers | [A2 map editions](docs/map-editions.md) with `maps` or `surface --editions` | Paired colour and grayscale portrait sheets or a landscape whole-cave sheet with measured cross-sections |
| An underwater reconstruction with gaps | [Recover coverage](docs/recovery.md) using fixed cameras | Screen observed edges, compare candidate additions and export a separate working model |
| A complete set of sections and a trusted reference mesh | [Whole-cave refinement](docs/refine.md) with `python -m caveflow.refine` | Validate additions per section, preserve earlier joins and stop low-yield passes automatically |
| A registered underwater model without an external reference | [Photographic cross-check](docs/photo-audit.md) | Rebuild two photo sets separately, measure agreement and flag proposals for review |
| A prospective underwater surface test | [Freeze A and check with B](docs/blind-surface.md) | Build new geometry from A, test it against withheld photographs, and check for new coverage |
| Known errors in a locked surface | [Test sensitivity to movement](docs/distortion.md) | Measure which translations, bends and scale errors the photographic checks can detect |
| Camera drift in underwater photography | [Rematch photographs and test camera drift](docs/rematch.md) | Rebuild tracks from pixels, check depth against rays and measure sensitivity to camera movement |
| Underwater photographs from multiple cameras | [Extend a locked section](docs/photographic-traverse.md) | Compare a new camera solution with supplied registration and separate linked surfaces from detached patches |
| Uncertain depth from narrow angles | [Recover wider views](docs/wide-views.md) | Test extra photographs against reserved observations and export supported point estimates separately |
| Two supported features on a local surface | [Search neighbouring rock](docs/neighbours.md) | Find more features along connected triangles, check reserved photos and test a reversible adjustment |
| Two cameras covering the same rock | [Withhold a camera](docs/camera-holdout.md) | Rebuild features separately, freeze two resolutions and measure net coverage on the other stream |
| A disconnected view and overlapping cameras | [Connect camera streams](docs/stream-map.md) | Extend fixed camera poses through intermediate views and triangulate the same rock separately on each stream |
| An unscaled PLY and known landmarks | `surface` with [controls](examples/controls.csv) | Rigid or explicit similarity fit, withheld residuals and a reviewed frame |
| Overlapping photos | [Photo pilot](docs/photographs.md) | CPU sparse reconstruction with external COLMAP, then control and export |
| A component with suspected drift | [Drift trial](docs/drift.md) | Refit camera poses on a copy and check omitted tracks before dense processing |
| An accepted COLMAP component | [Dense comparison](docs/dense.md) | Controlled GPU trials with fixed camera poses and optional surface validation in Blender |
| A registered underwater loop | [Overlapping sections](docs/whole.md) | Shared stereo, checked overlaps, local metric GLB and supported triangle PLY |
| Two sets of camera poses | [Check a return](docs/visit.md) | Withhold entire capture groups and compare position and orientation |
| A dense section with gaps or suspect faces | [Surface trials](docs/surface-trials.md) | Compare resolution, add complementary views and retain faces supported by depth samples |
| A new field session | [Archive and verify](docs/archive.md) | One-way copy with hash verification and optional ROS recording index checks |
| Raw Raven ROS1 recordings | [Tracking audit](docs/raven.md) | Reciprocal laser trajectories, per-sweep checks and candidate rock overlaps |
| A possible new surface | [Withheld photo checks](docs/holdout.md) | Test proposed additions against separate depth maps before editing geometry |
| Mixed sensors or different trips | [Field to release](docs/field-to-release.md) | Separate components, comparison gates and a record of each accepted join |
| A later handheld visit to a laser scan | [Handheld revisit](docs/handheld.md) | Check a turn using gravity, measured landmarks and a separate camera trajectory |

</details>

## First run

The demo creates two small synthetic examples. It needs no field files, GPU or external reconstruction program. Run it in a fresh shell without a storage profile, or use a [test profile](docs/storage.md). A selected profile sends the demo to its output directory.

Download the source ZIP, extract it and open a terminal **in the folder containing this README**. Use Python 3.11 or 3.12. On Windows substitute `py -3.12` for the first `python` if needed.

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\python.exe -m caveflow demo first-run
```

**macOS or Linux**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/python -m caveflow demo first-run
```

The first install needs package access or a local wheel collection. The demo works offline. If you already installed the wheel, run `python -m caveflow demo first-run` from any directory. Each run needs a new folder name.

1. Open **first-run/relief/map.pdf**. Look for the oval opening in the coloured floor. Check that it remains open in **relief/model.glb**.
2. Open **first-run/loop/map.pdf**. The practice loop has 11 stations and a closure error of 3.27 cm before adjustment. The 10 cm review limit applies only to this example.
3. Inspect the input files in **first-run/generated**. When ready, use `python -m caveflow.start` for the guided prompts or follow the individual commands below. Use the virtual environment's Python for these commands.

If a step fails, check `python -m caveflow --version` and [troubleshoot the demo](docs/alpha.md#troubleshooting). Keep receipts and project profiles private.

Open `model.glb` in Blender through **File → Import → glTF 2.0**. Select the imported object and frame selected. Use edit mode for points or wires if they are invisible in a rendered view. Use Material Preview for the coloured floor. Some viewers only display triangles.

## Reproduce both examples

Below, `python` means the environment interpreter used above. Use a fresh run name every time. Keep your own data and runs in a separate private project folder.

```sh
python -m caveflow survey examples/shots.csv runs/loop --title "Practice loop" --limit 0.10
python examples/floor.py runs/generated
python -m caveflow surface runs/generated/floor.ply runs/relief --metres-z-up --title "Synthetic floor"
python -m unittest discover -s tests -v
```

The floor example has an intentional hole. Check it in the PDF and in 3D. The examples are separate scenes. Run `python -m caveflow --help` or add `--help` after any command for options. The base installation skips optional scientific tests. To check a non-editable installation outside the source tree, run `python -I checks/installed.py`.

Include measured cross-sections on finished cave maps wherever observations support them. Review suggested cuts for orientation and coverage. A centreline alone cannot supply the walls or roof. See [cross sections](docs/whole.md#cross-sections).

* `map.pdf` is a landscape A3 proof with two separately scaled views. Print at actual size. Confirm the scale bar with a ruler.
* `model.glb` is a self-contained model in metres. A survey produces edges only. A point cloud stays a point cloud. Only a mesh input produces faces.
* `run.json` is the private completion record with source hashes, arguments, versions, transforms or residuals and output hashes. It can contain sensitive local paths. A failed run may leave diagnostics. Check the exit status and record before using any result.
* `stations.csv` accompanies a survey. Import station IDs as plain text.

Read [the workflow](docs/field-to-release.md) before going into the field, [the contracts and math](docs/formats.md) before registering data and [the camera recipe](docs/photographs.md) before dense work. [Contributions](CONTRIBUTING.md) should include synthetic acceptance tests.

This pilot does not decode proprietary scanners, stitch dual lenses, automatically recognise rock identities, solve multi-session bundle adjustment, infer walls, grade a survey or publish anything. Existing branded map styles and expedition archives are outside the toolkit. The [MIT licence](LICENSE) covers this code, documentation and synthetic examples. Your data and third-party programs retain their own licences.

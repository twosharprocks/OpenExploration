# Desktop setup and 3D review

If you have a [standalone build](standalone.md), extract it and open the application directly. The following setup is for Python users.

Start with the extracted source ZIP and Python 3.12. These commands run locally. Only the initial package installation needs internet access. No account, cloud renderer, AI service or Blender installation is needed for the viewer.

## macOS and Linux

Open Terminal in the extracted folder containing `pyproject.toml`. Use a current Python 3.12 installation with Tcl/Tk support. On a Mac, the [Python downloads for macOS](https://www.python.org/downloads/macos/) are a good place to start. On Debian or Ubuntu install the matching `python3-tk` and `python3-venv` packages with the system Python. Use `python3` below if it already points to Python 3.11 or 3.12.

```sh
python3.12 -m tkinter
```

Close the Tk demonstration window. If it never appears, check the selected Python interpreter and display before proceeding. From the same folder run these commands once.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install ".[raven-camera]"
.venv/bin/python -m pip check
```

Start the app with `sh Launch-CaveFlow.sh`. This also works when the ZIP extractor removes the execute bit. For the smaller viewer and survey installation, use `.venv/bin/python -m pip install .` in place of the Raven installation above. The viewer opens saved local clouds and meshes without COLMAP.

## Windows

From PowerShell in the extracted folder, run the following commands.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".[raven-camera]"
.\.venv\Scripts\python.exe -m pip check
.\Launch-CaveFlow.cmd
```

## A two-minute check

1. Choose **3D preview**. With no saved project the example shows a synthetic cutaway with a deliberate opening and 13 camera positions. Drag to orbit, Shift-drag to pan and scroll or use the zoom buttons. **Fit** restores the framing. **Top** looks down local Z, with positive Y at the top. It only represents geographic north if the data has that orientation.
2. Turn on **Coverage gaps**, rotate the opening into view and try **Cut away near side**. **Points only** shows vertices without faces. On dense reconstructions select **Fused points** for the observations behind the mesh.
3. Turn on **Alignment errors**. **Locate largest error** should centre the white ring on example camera 10. Click a teal marker to read its name and XYZ. Check the current units.
4. Select **Open PLY or GLB** for a trusted file. Supported inputs are [bounded PLY](formats.md) and single-primitive GLB exports written by CaveFlow. Standalone files do not contain the project's diagnostics. Windows project folders reference absolute paths. Share a GLB or PLY for viewing on another machine.
5. To check the [guided workflow](reconstruction.md), save a project and run a stage. Choose **View in 3D** on an available result. The selector keeps independent components separate. Return to **Processing** and choose **Resume** only after the checks are satisfactory. The viewer never approves, scales or alters a result. Verified 0.2.0a5 results can be inspected read-only. Use **New run** for processing with a different release.

Choose [Match points](matching.md) to compare rocks and survey targets in two models. A checked registration creates a separate copy and leaves the guided checkpoints intact.

## Reading the overlays

- Teal camera symbols show registered centres and the projected forward direction. A laser trajectory depicts the scanner, without an assumed camera offset. Markers remain visible through geometry. The cut removes the near portion of the displayed depth range, leaving markers for context.
- Amber lines identify mesh edges with a single incident face. Shaded amber cells mark possible gaps in projected observations at the current zoom. Rotation, other surfaces, sampling and scale affect this indication. A real opening can have exactly the same appearance. No gap is filled.
- Error colours run from teal at zero to red at the 95th percentile of the current group. The white ring identifies the maximum. Compare numeric values within a single measurement type. The colours are relative to the group.
- Raven shows forward versus reverse displacement from the common start in metres at each sweep. Survey lines show adjustment magnitude at leg midpoints in metres. Photo overlays show the sparse landmark reprojection errors in pixels, including on a dense preview. These are internal checks, not absolute positional accuracy or dense surface errors.
- Large previews use a point sample while dragging. Above 500,000 triangles the preview uses vertices. Face sorting and projected overlays are approximate. The review screen is unsuitable for measurements or navigation.

## Processing limits

[COLMAP](https://colmap.github.io/install.html) 4.2 is a separate installation for CPU sparse alignment. The guided dense stereo pilot also calls NVIDIA CUDA and is disabled on macOS. Inspect a finished mesh on the Mac or run the dense pilot on a compatible Linux or Windows workstation. The optional scientific tools may require separate binary packages. The **Software** tab lists missing dependencies. Local paths are machine specific. Keep the capture archive read-only and set [working paths](storage.md) for your machine.

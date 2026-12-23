# Testing the alpha

Start with Python 3.11 or 3.12 in a fresh virtual environment. Run commands from the extracted source folder. The [README](../README.md#first-run) explains how to select the environment interpreter on Windows and Unix.

## What to test first

1. Install with `python -m pip install .`. Run `python -m pip check`, then `python -I checks/installed.py demo`. Use a new directory name on every attempt. This checks the installed package in isolation and keeps a synthetic survey and a synthetic relief model.
2. Open the two PDFs and GLBs in `demo/loop` and `demo/relief`. Expect a wire survey and a coloured floor with an intentional hole. Use a viewer that supports lines. Check the scale bars and confirm the floor opening stays open.
3. Run `python -m unittest discover -s tests -v`. The base installation skips tests for optional packages. Repeat in a separate environment with `python -m pip install ".[features,raven-camera]"` for the full scientific tests.
4. For a photographic pilot, install the separate COLMAP application and follow the [ten-view example](photographs.md#reproduce-a-known-scene). The Python bindings alone do not provide the executable. Dense reconstruction can require a supported GPU. Mesh comparison workers require a separate Blender installation.

## Troubleshooting

For a quick camera test with the tags extra, run `python -m caveflow tags practice example-check`. Expect two measured references and a scale warning on OE-003. See [plate checks](tags.md#check-registered-plates).

| Symptom | What to check |
|---|---|
| The demo command is missing | Run `python -m caveflow --version` in the environment that installed 0.2.0a12. To check the wheel, run outside the checkout. |
| A desktop window does not open | Use `python -m caveflow doctor` to check the selected Python environment and Tcl/Tk. See [project preparation](projects.md) for terminal alternatives. |
| The destination exists | Choose a fresh name. Keep the previous folder and its diagnostic files. |
| A source or volume is unavailable | Check `python -m caveflow paths` if you set `CAVEFLOW_CONFIG`. For an isolated example, open a clean shell without that variable. |
| The survey GLB looks empty | Some viewers hide edges. Check the PDF and import the linework in Blender. The relief GLB contains triangles. |
| The PDF prints at the wrong scale | Turn off page fitting, select the specified paper size and measure the printed bar at actual size. |
| A test needs a package or executable | Check the test's skip reason. The base demo uses no external reconstruction tools. |

For a bug report, share only a small synthetic reproduction. Include the expected and observed results and your software versions. Keep local paths, original observations and coordinates out of public reports.

## Boundaries

The survey, surface and map examples use synthetic data and run locally without AI. Camera, laser and reconstruction modules are experimental. Their inputs and calibration requirements differ. A good local match may leave the surrounding cave unconstrained. A missing overlap is a reason to preserve a gap. The 5% refinement threshold applies only to validated changes in surface coverage.

Keep field projects outside the source directory. Only process trusted local files. Use copies for experiments, retain the original observations, and record the exact application versions. Do not post field paths, coordinates, console logs, EXIF, camera names or private survey data in public issues. Provide a synthetic reproduction and the software versions. Review the [contribution guide](../CONTRIBUTING.md) and [release checklist](../templates/release.csv) before sharing.

## Maintainer checks

Use a clean source export with an explicit file list. Verify all local documentation links, inspect the archive and wheel contents, run both dependency profiles, and compare the installed examples with a second viewer. Record checksums outside the archive. Check actual CI results on Windows and Linux before claiming both platforms work. Keep experimental releases labelled as such. Publication needs a separate owner decision.

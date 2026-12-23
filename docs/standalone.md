# Standalone desktop preview

These are portable test builds. They include Python 3.12, Tcl/Tk, NumPy, Pillow, ReportLab, SciPy, LZ4 and headless OpenCV. No Python install, administrator access or GPU is needed for the example. The native archives are unsigned development builds without a notarised macOS distribution. Use a trusted build and compare its SHA-256 checksum with the supplied file. If your device blocks the application, use the [source installation](desktop.md) instead of disabling security controls.

| System | Start after extracting the entire archive |
| --- | --- |
| Windows x86-64 | Open the CaveFlow folder and run CaveFlow.exe. Keep the adjacent _internal directory in place. |
| macOS Apple silicon | Move CaveFlow.app to Applications and open it in Finder. Use an arm64 build on Apple silicon. |
| Linux x86-64 | Extract the tar.gz with permissions intact and run `./CaveFlow/CaveFlow` from a graphical session. The build targets Ubuntu 22.04 or compatible newer systems. |

Keep the extracted folder separate from project inputs. No auto-update, device access or publication is performed by the demonstration. Advanced processing can still need external COLMAP, FFmpeg, Blender or GPU support. PyCOLMAP workflows require the scientific source installation. Third-party notices are in the bundled notices directory.

## Explore Lantern Hall

1. Select **Project → Explore demo cave** after the startup check. Drag to orbit, switch to Plan and select a survey station. Toggle Survey to compare the linework to the rock. The surface is an artificial cutaway with an intentional hole. It represents no real location.
2. In **Check**, the survey returns to Fork with a 4 cm closure error. Introduce a bad shot to move the gap to 26 cm. The example uses a 10 cm tolerance. Inspect the highlighted leg and try Export. Restore the observation to proceed. Real survey errors require checking the original records.
3. In **Export**, inspect the unmeasured middle and select **Save demo project**. Choose a local parent folder. The self-contained demo requires starting without a storage profile. It uses the normal guided pipeline and creates a new Lantern Hall folder every time. It does not replace the open project.
4. Open both maps and compare the survey loop with the surface. **3D files** opens the surface export directory. **Project** opens the sample root. To revisit the saved results, close the demo and choose **Open project** on the inner Project folder. Use Processing or 3D preview to inspect both outputs. The run records contain local paths.

## Build and verify

Use a fresh Python 3.12 virtual environment with Tk on the target operating system. Run the following from a clean source checkout.

```sh
python -m pip install ".[raven-camera]" "pyinstaller==6.22.3"
python -m pip check
python -I desktop/package_app.py build/native
```

Choose an unused destination on each run. The builder installs nothing globally. It tests the extracted binary with a restricted program search path, loads the real desktop, checks the survey error, exports and reopens both models, checks the map files, and checks a synthetic AprilTag discrepancy. On headless Linux use `xvfb-run -a` before the final command. Only a passing build creates the artifacts folder. A passing test does not establish compatibility with every system or test an operating system's downloaded application security prompts.

The standalone workflow on branches under `desktop/` builds each platform independently. Download the job artifact, unpack the outer archive, then verify and extract the platform package inside. Keep build directories and private project data out of releases.

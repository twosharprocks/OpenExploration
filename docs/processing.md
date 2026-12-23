# Guided processing

Use the [project launcher](projects.md) to save a project. Open **Processing** to see one row per stage. Opening this screen checks the sources and any previous results. It can take time to read large PLY files. Processing begins only when you choose a run action.

For laser bags and underwater photos, open **Reconstruction** and [preview the extra stages](reconstruction.md) before starting. With both options off, the screen checks recordings and runs the existing survey and surface exports.

## Try it on the examples

1. Run `python -m caveflow demo trial` in a private folder. Create a new project outside the inputs and select `trial/generated` with Auto-detect.
2. Open **Processing**. The synthetic floor uses metres with Z up, so tick the confirmation box. Use the example survey limit of 0.10 m. Declare a suitable tolerance before working with your own observations.
3. Choose **Run next stage** to inspect the inputs. **Run all** or **Resume** continues through the remaining stages. The bar counts verified stages, so the percentage does not predict elapsed time.
4. Choose **Pause after stage** to checkpoint before starting the next stage. Reopen the saved project, select **Processing**, then **Resume**. Closing during a run requests a pause. Close again when the stage finishes.
5. Select a row to read its validation result. **Open results folder** shows that attempt's files. Each successful survey or surface export contains a GLB, a PDF and a private run record. The survey adds station coordinates. The two examples are independent scenes.

## What the stages check

| Stage | Evidence | Limits |
|---|---|---|
| Inspect sources | Counts, classification, file access, timing and duplicate clues | Resolve ambiguous folders and media in Project |
| Check software and plan | Dependency and storage checks, recommended field checks | Pilot storage estimates cover individual tasks |
| Camera sample per folder | Metadata from up to five stills or recordings | Clock sync, overlap, calibration and geometry require further work |
| Raven index per BAG | Recording times, chunk gaps, message counts | Select Raven tracking for compatible laser and IMU bags |
| Raven reconstruction | Decode, track both directions, audit repeated returns, export local PLY, GLB and PDF | Each restart remains isolated |
| Underwater photos | Register views, count components and tracks, optionally run dense stereo | Review the sparse fit before resuming. No scale or automatic registration |
| Survey model and map | [Shot CSV](formats.md), raw loop gaps and adjusted leg changes against the declared limit | An open traverse has no closure check. A failed tolerance stops the run |
| Surface model and map | [PLY](formats.md) in an operator-confirmed metric, Z-up frame | For unregistered files, use the surface command with controls first |
| Verify outputs and report | File hashes, GLB header and length, PDF header and end marker, private summary | Check orientation, scale, openings and registration independently |

Each survey CSV or PLY is processed independently. Keep unrelated CSVs out of a folder marked Survey shots. Use the specialist commands for target measurements, time alignment, calibrated views, controlled joins and whole-cave refinement. The survey limit in metres and the relative coverage threshold in percent serve different purposes.

**Passed** means the stated check succeeded. **Review** means that the stage completed with qualifications. **Stopped** blocks later stages and shows the reason. Check failed attempts before using any files in them. **Complete** covers only the listed stages. Raw data can finish input checks without producing a model.

## Recovery and storage

- **Refresh** rechecks the latest run. An abrupt exit leaves the last unfinished stage marked Interrupted. Resume retries that stage in a new attempt folder. Work inside that stage starts over.
- Missing or changed output files trigger a retry from the first affected stage. Earlier verified results are reused. **New run** preserves the old run and executes the first stage with the new settings. Use it after input changes, a software update or a change in survey tolerance. A saved project revision has its own run history.
- Checks use the project revision, CaveFlow version, output root, relative source names, file sizes and modification times, plus full SHA-256 hashes for CSV and PLY inputs. Same-size media edits with unchanged timestamps can escape detection. Use [archive verification](archive.md) for full source checks. Keep the source folders stable during a run.
- Checkpoints live in `guided/r000001/run-000001/state.json` below the project, with the numbers increasing by revision and run. An exclusive writer lock and atomic state replacement protect progress. Failed attempt folders stay available. With a [storage profile](storage.md), exported artifacts go under the output root. Keep the profile active when reopening.
- Treat the project, logs and JSON reports as private. Work only with trusted projects. Keep independent backups.

## Terminal

The desktop and terminal share checkpoints. Run one writer at a time.

```sh
python -m caveflow init Example --source auto trial/generated
python -m caveflow process Example
python -m caveflow process Example --next --metres-z-up --limit 0.10
python -m caveflow process Example --run
python -m caveflow process Example --json
```

Without an action, the command reads status. Add `--new` to `--next` or `--run` for a separate run. Use the same project and profile to resume. Exit code 2 indicates a blocked, changed or interrupted run, a required retry or an invalid command. Review any warnings even when the exit code is zero.

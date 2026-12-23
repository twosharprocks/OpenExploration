# Set up a project

Start with the [installation instructions](../README.md#first-run). The launcher uses Python 3.11 or newer with Tcl/Tk. It works locally. No account, upload or AI service is involved.

## Desktop

On Windows, double-click **Launch-CaveFlow.cmd** in the extracted source. It prefers the project's `.venv`, then tries `python` on PATH. After installing, you can also use `caveflow-launcher` or `python -m caveflow.launcher` on any supported desktop. If Tk is unavailable, use the terminal commands below.

1. Open **Software** to review the interpreter, packages, programs, GPU and free space. Core checks cover Python, NumPy, Pillow and ReportLab. Optional tools vary by task. No installer runs automatically.
2. In **Project**, enter a short name and select a local parent folder. The project directory must be new. For an existing project, use **Open project** and select the folder containing `project.json`.
3. Use **+ Add folder** for each recording group. Set **Data type** and **Setting** separately. For example, select X5 and Above water for a camera carried with a scanner, then X5 and Underwater for a separate dive. Pick separate source directories for different devices, media or sessions. Avoid overlapping selections and links. Never place the project inside a source.
4. Choose **Inspect folders**. The summary separates observed types from your choices. Resolve errors and check guesses before proceeding. You can change the selections and inspect again.
5. Choose **Build plan**. This repeats inspection and checks the software for the proposed steps. It does not run reconstruction, install software or alter source files. Review warnings even if the software checks pass.
6. **Save project** records locations and the improvement threshold. A changed selection creates the next numbered project file. **Save report** retains a timestamped JSON inspection or plan beside the project, saving any pending project edits first. These files include private paths. Keep them out of issue reports and public releases.

To practise, run `python -m caveflow demo trial`, then add the `trial/generated` folder using Auto-detect. Choose a separate project folder. Expect one survey CSV and one PLY. The examples are separate scenes.

7. Choose **Processing** to [run and resume stages](processing.md). A plan alone never starts a job.

## Terminal equivalents

```sh
python -m caveflow doctor
python -m caveflow init Example --source raven:dry raw/scan --source x5:dry raw/mounted --source x5:wet raw/dive --source survey raw/shots
python -m caveflow inspect Example --save
python -m caveflow plan Example --save
```

Replace the paths with your own. Run from a private directory outside the source checkout. An empty project can be created with `python -m caveflow init Example` and populated in the launcher. Choose an alternate threshold with `--min-improvement-pct 3` on init. Add `--json` for machine-readable results. Exit code 2 indicates a failed check or an invalid command. Missing optional tools alone do not fail the general doctor check. A specific plan can require them.

| Type | Input |
|---|---|
| `auto` | Infer candidates from names, extensions, small headers and optional metadata |
| `raven`, `calibration` | ROS1 bag candidates and camera calibration files |
| `x4`, `x5`, `360` | Insta360 captures or other 360 imagery |
| `drone`, `photo`, `video` | Aerial media, conventional stills or video |
| `survey`, `mnemo`, `subsurface`, `tags` | Survey shots, line survey, dive log or target registry |
| `ply` | Existing mesh or point cloud |

Append `:dry` or `:wet` to a type. Unspecified media remain unresolved when the choice affects geometry. A generic INSV file alone cannot prove the camera generation. A file type prediction does not validate its calibration, survey syntax or tracking quality.

## Scope and cost

- Select only trusted capture folders. Default inspection traverses directory entries and reads bounded file headers for selected formats. It reports same-name, same-size files as possible duplicates. No videos are extracted.
- **Sample metadata** uses the first five eligible files per folder in sorted traversal order. The CLI accepts `--samples 1` through `--samples 50`. It checks selected stills with Pillow and videos with FFprobe. GPS presence is reported without exporting coordinates. Filename and metadata dates are clues. Validate time zones and sensor offsets manually.
- **Compare same-size photos** or `--hash-photos` reads all bytes of candidate photos. This can cost substantial network traffic. Videos are excluded. Nothing is deleted. Use the [archive checks](archive.md) for a full inventory.
- Space allowances cover individual trial stages. They cannot predict whole-cave storage. Check all drives, other jobs and reserves before running a trial. NVIDIA diagnostics use nvidia-smi if available. A detected card does not establish that a specific dense job will run.
- The plan prioritises laser geometry on dry sections and photographic geometry underwater. Verify independent controls before joining components. The default 5% threshold applies to relative coverage gain after a valid fit. The preview records your choice. Pass that same value to [refinement](refine.md) when running it separately.

With a [storage profile](storage.md), put `--config FILE` before the command. Project names resolve under working and relative CLI sources under source. Explicit source directories may point to other read-only locations. Use the same profile on reopening. The launcher honours `CAVEFLOW_CONFIG` or `python -m caveflow --config FILE launcher`. Without a profile, terminal paths are relative to the current directory. The desktop defaults to a folder in your home directory.

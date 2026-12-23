# Overlapping underwater sections

Use one accepted, registered COLMAP binary model. Confirm calibration, scale and independent controls before running. Keep rejected cameras out of a new working copy. Use relative image names with matching dimensions. Install the surfaces extra, COLMAP 4.2 with CUDA, and a local filesystem with hard links. If links are unavailable, budget for verified local copies of each tile's selected images and maps, including the overlaps. Run from an installed package or the repository root. Treat the derived stereo bank and its links as read-only. Keep originals outside the workspace.

Create a JSON file defining the known local transform for row vectors, in metres. Replace the example with your actual scale, proper rotation and offset. Use identity only for a model already in your local metric frame.

```json
{"scale":1.0,"rotation":[[1,0,0],[0,1,0],[0,0,1]],"offset":[0,0,0]}
```

Run the first command for a storage estimate, then the second for processing. Set reserve to suit your disk. The allowance for fusion is approximate. Monitor free space for larger trials. Each concurrent job runs up to four fusion threads and consumes additional memory.

```sh
python -m caveflow.reconstruct trial frame.json --prepare model photos --reserve-gib 50
python -m caveflow.reconstruct trial frame.json --prepare model photos --reserve-gib 50 --jobs 2 --run
python -m caveflow.reconstruct trial frame.json --reserve-gib 50 --jobs 2 --run
```

The last command resumes a completed bank or verifies the final products. It uses the stored plan. A partial tile without a valid receipt needs investigation. Preserve failed trials. Use fresh directories for changed settings. For manual stages run the modules depth_bank, sections, section_check, and whole with --help. The working products are model/surface.glb (metres, Y up, vertex colours), model/supported.ply (metres, Z up) and model/keep.npy (candidate triangle mask).

1. Undistort once and calculate a depth and normal pair per registered view. Keep calibration and poses fixed. A missing image or map stops processing.
2. Divide the camera and observed rock centres by their leading spatial direction. Each image has one owner. Add up to 25 neighbours with many shared tracks and favour coverage of different adjacent sections.
3. Check each join by intersecting rays separately within each owner group. Require positive depth, at least 3 degrees of spread and angular residuals under 0.5 degrees. Require 12 paired tracks, four distinct 25 cm cells with good matches, median separation at most 10 cm and 70% within 25 cm. Shared adjustment limits independence.
4. Fuse overlapping sections individually, with at least three consistent pixels per sample. Recheck in both directions. Of samples with a neighbour within 20 cm, require at least 35% and at least 100 within 6 cm each way. Check both graphs for connectivity. A connected graph does not validate every possible link. Shared depth maps can inflate agreement. Review rejected edges, held-out controls and overlap.json.
5. Keep the nearest real sample to each 35 mm cell centre and require five points including itself within 2.5 cells. Screen the depth-10 Poisson candidate at all three vertices, edge midpoints and the centre of each triangle. Reject faces further than 60 mm from samples or wider than 150 mm. Inspect for bridges, open boundaries, ghost walls and missing branches. These are trial settings, not accuracy claims. Compare against an independent reference in a fixed frame where possible.

## Cross sections

Every finished map should include cross sections keyed to the plan. The A3 surface proof tries the quarter, middle and three-quarter positions along the longer horizontal extent. It samples points in a 12 cm slab or intersects mesh triangles directly. It draws only the available evidence, at equal horizontal and vertical scale. Cuts at constant Y look toward +Y, cuts at constant X toward +X. Check the endpoints in run.json. Use profiles.cut with custom metric limits and positions to select better locations after reviewing the passage. Avoid oblique cuts that overstate widths and distinguish levels. If a sheet lacks usable sections, keep it as a draft until a supported cut is available. A station network alone has no evidence of passage boundaries.

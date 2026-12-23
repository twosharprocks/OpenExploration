# Freeze A and check with B

Use this experiment to ask two separate questions. Can a second image set reproduce the rock? Does the rock extend the existing surface? You do not need a second surveyor's model, a cloud service or an AI system.

## Prepare

Follow the [underwater section workflow](whole.md) through registration and section planning. This implementation expects the completed trial layout with bank, plan and merged records, a verified metric transform, the original native registered model and the matching photo tree. Install CaveFlow with the surfaces extra. Provide CUDA COLMAP and Blender on PATH or specify `--colmap` and `--blender` on their respective commands. Work locally with a fresh output tree. Keep the original inputs and working model read-only.

Select the sections and thresholds before looking at the validation results. The trial uses fixed poses and one shared calibration. Within each physical camera it alternates sorted image names across the two sets. Overlap views keep the same assignment across sections. The split rejects identical image hashes across sets. Near-duplicate frames, common capture times and systematic errors can still correlate the measurements. A dedicated second traverse with independent controls is preferable for testing drift or absolute accuracy.

```sh
python -m caveflow.blind_stereo A trial registered photos run/stereo --sections s011 s013
python -m caveflow.blind_surface trial run/stereo run/stereo/locked --sections s011 s013
python -m caveflow.blind_stereo B trial registered photos run/stereo
python -m caveflow.blind_check trial run/stereo run/stereo/locked run/check
python -m caveflow.blind_gain run/stereo run/stereo/locked run/check working run/gain
```

The A command accepts repeated `--exclude previous/stereo/selection.json` options to exclude photos used in earlier trials of the same bank. The default maximum image edge is 960 pixels. Use the same underlying photo tree in both commands. The B command verifies the lock and uses the selection and resolution recorded by A. Keep at least 50 GiB of reserve plus scratch. For a retrospective replay on an existing stereo split, run the surface and check steps with a fresh lock directory outside the split. The result is marked retrospective.

## What gets frozen

Only A contributes depth observations to the proposed mesh. The fixed registration assigns section ownership. The method retains measured points in 23 mm cells, screens isolated observations, builds a Poisson surface and requires all seven triangle probes within 6 cm of measured support. Edges are limited to 15 cm. The 30 cm boundary margin helps meshing at the crop edge. Only faces whose centroids belong to the requested sections are tested.

Each edge-connected piece within a 40 cm grid cell and section is a separate patch. Patches below 0.01 m² are excluded before testing. Each remaining patch gets 256 area-weighted samples and two displaced controls. Keep lock.json with the mesh, test points, rules and hashes. Never change the settings or resample against the same holdout after seeing B. Use a new independent set to test a revised rule.

## Read the results

* `locked/surface.glb` shows the screened A surface. `check/confirmed.glb`, when present, contains only existing A triangles that passed. Vertex colours come from A. Both are diagnostic meshes.
* A patch needs a median distance to B of at most 4 cm and a 90th percentile of at most 10 cm. The same shape test must fail at both 15 cm normal offsets. At least three different 5 cm cells must contain close B neighbours. More than 10% of samples with excess deeper observations flags a depth conflict. The denominator includes poorly observed areas.
* `check/audit.json` records decisions by section and `results.npz` retains every patch outcome. A hold means further evidence is needed. Never delete previously accepted geometry based on this test.
* `gain/gain.json` requires a matching metric frame and original surface checksum. A possible extension needs a confirmed patch, A and B observations within 4 cm of each other and both more than 10 cm from the working mesh. Potential area uses original sample weights and may double-count overlapping sheets. It is a review queue, not a measured cave extension. Before applying anything, check topology, openings and independent survey controls.
* Neither stage edits a model or starts recursive recovery. The [5% stopping rule](recovery.md) still applies to measured gain after acceptance. Do not compare repeatability percentages with whole-cave coverage.

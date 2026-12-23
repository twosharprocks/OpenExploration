# Check a cave surface without an external model

Use this experimental audit after [overlapping sections](whole.md). It compares two stereo reconstructions at fixed camera poses. You need the registered photographs, an established metric frame, the original section trial and proposed triangle patches. There is no requirement for another surveyor's mesh or an AI service. This workflow writes a report only. Keep the original survey and check openings before accepting changes.

## Run

Use the surfaces extra, COLMAP with CUDA and Blender. Keep every output directory separate and new. Supply one or more patch folders containing at most one PLY for each section, named like `s003.ply`, `s003-rim.ply` or `s003-local.ply`. Choose the baseline that actually precedes the proposed additions.

```sh
python -m caveflow.photo_targets trial locations patches
python -m caveflow.split_stereo trial registered photos locations/targets.npz stereo
python -m caveflow.split_stereo trial registered photos locations/targets.npz stereo --run
python -m caveflow.photo_audit trial stereo trial/model/supported.ply locations/patches.json audit
python -m caveflow.photo_local audit stereo/controls local.json
python -m caveflow.photo_review audit stereo/controls Review.html
```

The second command estimates disk demand. Default settings select up to 16 views per section per set at 800 px maximum edge. Change `--budget`, `--edge` or `--reserve-gib` on both stereo commands as needed. Specify `--colmap` and `--blender` when the programs are outside PATH. Use local storage for stereo. The camera model and proxy photo hashes must match the trial. Never put private photo lists or machine paths in a public repository.

## What the audit tests

* Two disjoint image sets alternate sorted names within each camera. The search uses projected locations and shared tracks to find stereo partners. A photo and its exact byte duplicates cannot count on both sides. Related exposures and synchronised cameras can still have correlated errors.
* Depth and fusion run separately. Before processing B, CaveFlow saves one measured A point per occupied 10 cm cell near cameras. It then checks these fixed locations and controls shifted ±15 cm along their normals against B. Unseen surfaces stay in the denominator. Partial overlap can lower this measure without implying camera drift.
* Shared feature tracks are triangulated separately from each set with at least two rays and 3° of angular spread per set. The report gives 3D separation and median reprojection error in opposite-set pixels per track. These statistics are conditional on the tracks passing the ray checks.
* For coverage, a mutual nearest pair must agree within 4 cm and have normals within 40°. Only one pair per 5 cm cell is counted. Both observations must be farther than 10 cm from the baseline and within 10 cm of the proposed addition to count as a gain.
* Each proposed group gets 4,096 area-weighted samples. The worse of the two cloud distances at each point must have a median at most 4 cm and a 90th percentile at most 10 cm. The two displaced controls must each fail that same test. More than 10% of samples with excess deeper-view contradictions flags a possible false surface.

## Read audit.json

The last two commands are optional. The local report partitions A into 40 cm grid cells containing at least eight controls, then tests the original and both shifted versions against B. It also evaluates each edge-connected part of a proposal with at least 64 samples. Smaller parts stay unresolved. Counts from nearby cells are correlated. Review.html shows the controls in plan and elevation. Use the north-up and west-to-east labels only with a verified east, north, up frame. The HTML embeds local coordinates and should be treated as private until approved for release.

| Outcome | Meaning |
|---|---|
| supported | The group passes the local consistency and gain checks. Inspect it for topology and possible closure of openings. |
| insufficient_support | The two reconstructions cannot establish the proposed surface over enough of its area. Check lighting, viewpoint diversity, occlusion and drift. |
| depth_conflict | Deeper observations may contradict the proposed rock. |
| ambiguous | A displaced control also passed. The observations do not distinguish the proposed location. |
| no_confirmed_gain | The group passed the shape checks but no paired cell demonstrated additional coverage within its section. |

A missing patch is untested. Sections without proposals still receive a camera and overlap summary. The audit keeps sparse tracks, paired observations, distance arrays and source checksums alongside the report. Coverage of repeatable rock cells is a local diagnostic. The original cameras may have common calibration, scale or registration errors, and previous reconstructions may already have used both sets. For a prospective holdout, construct the proposed surfaces from A alone before opening B. Use separate survey measurements to test absolute accuracy. Do not substitute these percentages for whole-cave coverage or an assigned survey grade.

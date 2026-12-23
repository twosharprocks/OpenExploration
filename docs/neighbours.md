# Search neighbouring rock

Start with the [wider-view test](wide-views.md), the same metric frame and its matching working surface. The source is an existing underwater reconstruction. Install the features extra. Retain the camera bank, both image sets, sparse observations and registered photos. Check free space first. Allow at least 2 GiB of headroom above the 50 GiB reserve for a small trial and budget for a full extra PLY and GLB if exporting. Choose fresh local destinations.

## Find candidates and test their photographs

```sh
python -m caveflow.neighbour_search working verify/matches verify/probe wide/search wide/verified near/plan
python -m caveflow.wide_corridor trial run/stereo verify/matches verify/probe near/plan near/corridor
python -m caveflow.wide_reserve trial registered photos verify/matches verify/probe near/plan near/reserve
python -m caveflow.wide_verify verify/matches verify/probe near/plan near/corridor near/reserve near/test
python -m caveflow.neighbour_fit working verify/matches wide/verified wide/reserve near/plan near/test near/reserve near/assessment
```

Use `near/plan/plan.json` to see the proposed points and their nearest surface locations. The planner starts with spatial cells containing two previously supported estimates. It searches previously untested tracks in the same ray bank that had valid intersections in both image sets. It does not infer points in an unobserved area. The bridge to the existing wide-view commands uses the original hashed camera matrices and image registry.

The default radius is 0.8 m, configurable with `--radius` on the first command. The search bounds both straight-line distance from the pair centre and a path from a seed triangle through shared edge midpoints and face centres. Vertex-only contacts, boundary edges and edges shared by more than two triangles do not connect surfaces. The path is a conservative approximation to surface distance. Reject points over 4 cm from the mesh or within 5 cm of the anchor line. Prefer longer tracks and leave at least 5 cm between proposed points. Recheck geometry after wider-view fitting. Connected triangles do not guarantee a single rigid object.

## Test a possible local correction

Read `near/test/tracks.csv` alongside `near/assessment/assessment.json`. An improved point position can be closer to a mesh that was already correct. Evaluate displacement from the nearest triangle to the revised estimate. The original sparse estimate may have a much larger depth error.

These experimental screens are conservative and require validation with other cameras.

* Require three or more supported features including both anchors. At least 75% of the mesh offsets must be within 60° of the componentwise median vector. Hold shifts over 4 cm.
* Omit each point and predict it from the common displacement of the remainder. Then simulate a smooth local adjustment. Pin both anchor faces, boundaries and very thin triangles. The adjustment is limited by distance to fixed vertices. No faces are added or removed.
* Independently triangulate available reserve matches after excluding every original or fitting photo used by any track under test in the group. Check at least two images with 3° parallax and no more than 2 pixels reprojection error. Compare all such estimates and the supported subset separately. These are internal checks with shared calibration. Photo matches have already been screened using these observations.
* Each distance check requires three points, improvement on a majority, a median reduction over 5% and no increase in the 90th percentile. Reject any local triangle rotation reaching 10° or edge-length change reaching 10%. Check earlier contacts and unresolved openings independently before promotion. These tests cannot rule out every intersection or establish absolute accuracy.

## Export one candidate for inspection

Only a row marked `candidate` has passed the internal screens. Substitute its key in the following command.

```sh
python -m caveflow.neighbour_export working near/assessment CANDIDATE_KEY near/experimental
```

This exports a separate PLY, GLB, surface record and sparse undo array. The baseline is untouched. Load `undo.npz` and replace the experimental PLY vertex rows at `indices` with `xyz` to verify exact restoration. Verify the reference hashes, topology and colours. Do not stack overlapping local changes. Use a separate traverse, independent survey controls or an existing reference only after locking the trial. Compare the same sampled material before and after, and check the reverse distance as well. If those disagree with the photo test, retain the baseline and the evidence for review.

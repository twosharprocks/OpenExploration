# Automatic whole-cave refinement

Use this local benchmark after [overlapping reconstruction](whole.md). It looks for measured surfaces along existing edges. It cannot reconstruct unphotographed passages or fix survey drift. It needs a trusted, already aligned reference and fixed samples. For work without a reference, use [coverage recovery](recovery.md) to inspect proposals instead.

## Prepare inputs

Install CaveFlow with the surfaces extra. Supply Blender on PATH or pass its executable with `--blender`. The workflow uses the original section plan, undistorted camera bank, depth maps, tile fusions, merge record and screened candidate. It does not start COLMAP or fetch imagery. Keep these inputs unchanged.

Use the original screened model directory or a derived working directory containing supported.ply and surface.json. Newer surfaces must retain the old vertex order and colours and append only original boundary triangles. The workflow excludes faces touching moved vertices. Previous section decisions in decision.json carry forward for the same bank. Preserve those records with their models.

Use a trusted metric triangle PLY or Blender file. Apply transforms and modifiers in advance and use the same axes as the trial. Set `--object` to select a Blender mesh explicitly. Otherwise the largest mesh by face count is used. Supply a fixed N by 3 NumPy array of area-weighted reference positions in metres. Freeze it before testing. Use the same reference, object and samples for every pass.

```sh
python -m caveflow.refine trial trial/model reference.npy reference.ply refinement-01 --reference-sha256 "$REFERENCE_SHA256" --min-improvement-pct 5
```

Use a fresh local destination outside the input trees. Free space must cover the reserve (50 GiB) plus estimated scratch (4 GiB). Increase `--scratch-gib` for large datasets. Add `--extra recovery` only for a verified pooled run from the same camera bank. Extra camera views replace their original depth votes to avoid double counting.

## How decisions work

1. Identify measured triangles that are absent from the current model. Test the three corners, three edge midpoints and centre against the unthinned fused observations. Keep the original maximum edge and support distance. Use the existing depth conflict test. Tile duplicates do not count as additional cameras.
2. Group connected triangles by nearest camera owner within 3 m. Require an area of at least 0.01 m² and at least two triangles touching old edges per component. Reject nonmanifold joins and check for intersections between triangles without shared vertices.
3. Sample each section's proposed additions at 20,000 area-weighted positions. Require median error at most 4 cm, 90th percentile at most 10 cm and at least one newly covered held-out sample. Alternating half-metre cells are reserved for evaluation. The reference informs acceptance only. Its points are never used as geometry.
4. Count fixed owner samples within 10 cm. Keep accepted gains, even small ones. Continue only if the section's own relative gain is at least the configured percentage and misses remain. Newly attached faces may expose another supported boundary. Stop if nothing new attaches. The finite candidate set cannot be applied twice. Neighbouring sections can receive incidental coverage without triggering another pass.
5. Reopen the combined mesh. Compare the complete original vertex, colour and index prefixes, check edge incidence, verify predicted coverage and reopen the GLB in Blender. Treat a run as complete only after its decision record is written.

## Review

Check each pass's review.json and blender.log. The final working directory holds supported.ply, surface.glb, surface.json, decision.json and verify/. Use the summary for actual changes by sample owner, and sections for the stopping decisions. If no additions passed, keep the original model. A fully stopped input set exits without creating another workspace.

Coverage describes agreement with a reference inside the original camera neighbourhood. It does not estimate the fraction of the natural cave surveyed. Check the accepted patches visually before releasing a map. The automatic checks do not prove that every opening has been retained.

## Comparing a different camera after stopping

The stopping decision belongs to a section and its current evidence. A different camera can still show a missing wall. Compare two separate surfaces in the same metric frame with identical reference samples. Use a completed primary refinement with a measured first pass and two full verification directories, each containing the Blender request, samples, distances and reopened model counts. Keep the original model paths available.

```sh
python -m caveflow.view_gain refinement-01/working/verify alternate/verify refinement-01 view-gain.json --min-improvement-pct 5
```

The report counts each reference sample once if either mesh covers it within 10 cm. It keeps section membership fixed to the primary camera bank. Check both the overall and per-section gains, including the reserved cells. The threshold here identifies a promising new viewpoint. Before any merge, validate the new geometry against photographs and check overlap in both directions. The comparison leaves the stopped model untouched.

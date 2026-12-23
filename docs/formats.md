# Data contracts and checks

## Physical entrance

For a local survey or surface map, pass `--entrance-gps entrance.json` to place a signed decimal latitude and longitude under the title. Keep this optional file private. This synthetic example illustrates the fields.

```json
{"feature":"entrance","datum":"WGS84","latitude":-1.23456,"longitude":2.34567,"source":"Synthetic example"}
```

Use the principal exterior threshold. A lake, aircraft position or local origin may be far from it. For imagery, register the aircraft poses and transfer the marked threshold into that frame before computing its coordinates. Four decimal places give about 11 m latitude spacing. The field accuracy depends on the observations. This label does not transform the model. Check location disclosure before sharing the PDF or run record. Omit the option to keep the location off the sheet.

## Survey

Use UTF-8 comma-separated text. [Copy the header](../examples/shots.csv). Station IDs are exact, case-sensitive strings with surrounding spaces removed. Preserve leading zeroes. Prefix stations with their survey namespace when numbers are reused. IDs must be distinct for different physical endpoints. Only use the same ID for a documented common point. Do not merge nearly touching endpoints automatically.

| Column | Meaning |
|---|---|
| from, to | Distinct station IDs, in observation order |
| length_m | Positive measured slope distance in metres |
| bearing_deg | Clockwise from +Y in [0,360). Resolve heading corrections once before import |
| inclination_deg | Signed degrees from horizontal, up positive, inclusive ±90 |
| depth_from_m, depth_to_m | Alternative to inclination. Both nonnegative, positive down, same water datum |
| sigma_m | Optional isotropic per-axis uncertainty for relative weighting. Omit throughout for equal weights |

Enter either a slope angle or both depths. Never enter a missing value as zero. Coordinate origin is the first departure. Depth differences set vertical changes, so the origin remains zero even for a submerged first point. Apply independently known datum offsets outside this pilot. North defaults to model +Y. Only set `--north grid`, `--north true` or `--north magnetic` when justified. This changes the label alone.

For distance L and bearing b, ΔZ is L sin(inclination) or start depth minus end depth. Horizontal run H is √(L² − ΔZ²). The vector is (H sin b, H cos b, ΔZ). A breadth-first spanning tree exposes the raw vector misclosure length at each extra edge. Keys use 1-based shot numbers, excluding the header. These cycles depend on input order. Fix the first station and minimise the sum of squared residual vectors weighted by 1/σ². Corrections are adjusted minus observed vectors in CSV order. This is an isotropic small-network model. It does not model compass bias, correlated observations or a full survey covariance.

Set `--limit` before testing. It compares both raw cycle misclosures and individual leg adjustment magnitudes against one project-specific distance. `REVIEW` writes a diagnostic and returns 2. `NO LOOPS` means closure is untested even if all residuals are zero. A passing screen only tests internal consistency. Always compare independent check lengths and bearings. Above 2,000 stations or eight million matrix cells use a specialist sparse survey adjustment.

### Documented aliases

For two recording sessions naming a common physical point differently, keep the original CSV and supply a separate [reviewed crosswalk](../templates/aliases.csv) with `--aliases records/aliases.csv`. Number shots from 1 in CSV order, excluding the header. For example, `2,from,C,B,Survey sketch S1 shared bolt` assigns only the departure of the second shot to B after checking that it was recorded as C. Repeat for each confirmed occurrence. A new composite identity is allowed. A jump between distinct points needs its own measured leg. Put provisional candidates in the decisions log only.

Review row order and evidence against the exact source revision before every use. The program checks the old ID and records the file hash and every applied row. It cannot verify the evidence statement. Mismatches, duplicate substitutions and incomplete rows stop the solve.

## PLY and registration

Export local XYZ from a derived copy. Use ASCII or little-endian binary PLY with vertex data followed by optional triangular faces. Use byte red, green, blue in sRGB or no colour, unsigned byte or 32-bit integer face counts and 32-bit signed or unsigned vertex indices. Extra scalar vertex properties are ignored. Preserve the original normals, uncertainty, UVs and materials separately. UV texture files are not read. Bake a derived colour-per-vertex copy or keep the texture master in a separate renderer. Work in tiles up to three million vertices and two million triangles. Test memory on a smaller tile first. Use a nearby local origin to avoid loss of float32 detail and keep the geographic transform private.

```sh
python -m caveflow surface inputs/scan.ply runs/tile01 --metres-z-up --title "North gallery"
python -m caveflow surface inputs/cloud.ply runs/rigid --controls inputs/ties.csv --limit 0.15
python -m caveflow surface inputs/cloud.ply runs/unscaled --controls inputs/ties.csv --solve-scale --limit 0.15
```

[Control CSV](../examples/controls.csv) demonstrates a known synthetic rotation, scale and shift. Replace all rows for real data. `x,y,z` are source coordinates. `east_m,north_m,up_m` are coordinates in the target local metric axes. Choose identifiable stationary points, label rows `fit` or `check` and retain images, measurement method and uncertainty in a separate evidence log. At least three non-collinear fit points and two independent check points are required. Spread them across the full site and range of heights. Duplicate identities or identical coordinates fail. The program cannot detect multiple marks on the same loose boulder.

The fit uses centred SVD with a positive-determinant rotation. Scale stays 1 unless explicitly solved for unscaled input. Row-vector convention is `target = source @ row_matrix + translation_m`. The matrix includes scale. Every fit and withheld 3D residual must be within the chosen limit. A rejected fit prints the residuals and produces no model. Retain the console output with the attempt. Do not widen the limit after seeing a failure. Do not fit to known checks on the next iteration and keep calling them blind.

## Publication checks

The model uses glTF (X, Z, −Y) with Y up. Point and mesh colours are converted to linear vertex colours and use unlit materials. PDF plans use X to the right, +Y up. Elevation looks along +Y with +Z up. Scale is uniform within a view. Point previews show the nearest occupied pixel with a small symbol. Mesh previews paint mean triangle colours ordered by centroid depth. Intersecting or stacked triangles may draw in the wrong order. Split levels or export reviewed cutaways before interpreting them. Gaps are never filled in the GLB. Survey label suppression is recorded. Proofread labels, especially on steep shots. PDF labels use Western European encodings. Supply a transliterated review title where necessary.

The [glTF specification](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html) describes the coordinate and material conventions. Independent source and output hashes are useful for integrity. They do not prove a field observation is correct.

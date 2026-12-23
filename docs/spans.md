# Check known distances before dense reconstruction

A good overall fit can hide a room that is too short or a connection that has stretched. Use measurements held out of the alignment to check the placed model. This workflow needs a spreadsheet or text editor and CaveFlow. It works offline.

## In the field

Copy the [field log](../templates/span-field-log.csv) into the private trip folder. Give each physical feature a group ID and each precise endpoint a point ID. Record a rock corner, scratch or notch you can identify again. Keep separate IDs for different points on the same rock.

1. Choose **fit** and **check** groups in advance. Keep every observation of a check group out of registration and scale fitting. Include independent pairs on either side of a bend, near each end of a connection and in known overlap. Add at least one pair with neither endpoint on a suspect rock.
2. With a folding ruler, open the sections straight and read the actual straight-line distance between the two marks. Record metres, uncertainty and exact endpoints. A 2 m ruler does not imply a 2 m measurement. Photograph the ruler and both contacts, then the uncovered rock close up and in context from different viewpoints. The ruler may move. Match the rock.
3. For a compass check, record the direction from the first mark to the second, the horizontal bearing and the north reference. Repeat independently and note the back bearing if available. Keep uncorrected readings in the log. Leave unreliable bearings blank. Length checks alone are useful. A compass and length alone do not resolve a 3D traverse.
4. Record the scan ID and time and the camera file and time separately. Capture a common event and note restarts. On a return pass, repeat measurements without copying the first readings. Retain both sets. Keep separate files per pass.
5. In dry passages establish the laser trajectory and coverage first. Use timestamped scanner photographs to locate points and external cameras to check feature identity. Where a dry laser gap remains, document it. Keep underwater imagery in its own frame until an independent tie is verified.

## Run a check

Extract the fixed model coordinates in metres, Z up, from the placed model or survey. Use the survey's `stations.csv` directly or copy [landmarks.csv](../templates/landmarks.csv). Use local coordinates before the GLB axis conversion. Omit the entire group column if station IDs already identify independent physical groups.

Copy the check rows from the field log into [spans.csv](../templates/spans.csv). Supply direct 3D distances. Bearings are clockwise from model +Y. Use them only after measured and model north are on the same basis. `--north` records that basis and does no conversion. Keep the original compass readings and document any conversion separately. For lengths alone omit the bearing column or leave its cells blank, and omit both angle options.

**Synthetic example** — save these as `landmarks.csv` and `spans.csv` in your working directory.

```csv
station,x_m,y_m,z_m,group
A,0,0,0,west
B,2,0,0,east
C,0,2,0,west
D,2,2,0,north
```

```csv
from,to,length_m,bearing_deg
A,B,1.50,90
C,D,1.50,
B,D,2.00,0
```

```sh
python -m caveflow spans landmarks.csv runs/check-01 --checks spans.csv --limit 0.10 --north grid --angle-limit 5
```

Choose limits from the intended use and measurement uncertainty before reviewing results. The example values are illustrative. The output directory must be new. The example returns **REVIEW** with two flagged distances. Both touch the west rock. One independent span remains within limits. This prioritises a recheck of the west rock. It cannot establish which point moved.

- `residuals.csv` gives model minus measured length and signed angular difference in [−180°, 180°). A vertical pair has no bearing. A supplied bearing on such a pair triggers review. A model bearing without a measured counterpart is informational.
- `groups.csv` reports what remains after omitting every comparison touching a physical group, without refitting. Zero remaining spans means no independent evidence. Several flags can share one cause.
- `run.json` records input hashes, parameters, software versions and output hashes. Exit 0 means within limits. Exit 2 with a complete REVIEW record means investigate. Invalid input also exits 2 with an error. Never treat a missing record as a pass.

## Decide before continuing

Compare the same held-out points across revisions. Check for a change in sign across the site, repeated errors on different passes and several large discrepancies sharing one endpoint. Preserve suspect observations. If checks inform a correction, reserve fresh points for confirmation. Keep the baseline until corrections improve independent checks without damaging previous joins. This check does not assign a survey grade.

For research on existing camera solutions, `caveflow.blocks.blocked(source, reference, groups, guard=1.0)` takes corresponding N×3 arrays and one group ID per row. It holds back each group and its nearby reference neighbours, then estimates a trimmed similarity using other groups. Choose a guard in reference units. The return values are predicted coordinates and per-fold fit records. Compare only pairs within one fold. Never combine predictions into geometry. These checks test placement against the supplied reference. Shared photographs cannot substitute for independent measurements.

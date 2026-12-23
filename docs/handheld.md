# Check a laser turn with a later handheld recording

The two visits have independent clocks. A later recording can test the **change in heading** through a turn if both approaches contain recognisable static surfaces. The result depends on the laser reference and the camera calibration. It cannot establish north or a survey datum.

## Prepare observations

1. Keep the reference laser trajectories, measured points, original camera timestamps and calibrations unchanged. Retain a separate set of laser returns for checks. Place any rigidly mounted footage with [motion synchronisation](synchronisation.md).
2. Search the later recording at low cadence against the calibrated onboard frames and any mounted views. Use both lenses. Look for clusters over time, then sample the likely overlap more closely. Record the search bounds and distinguish movie seconds from laser seconds.
3. Use a lens model to unproject a pixel to a unit ray. For a reference view, transform the ray and lens centre using its exposure time. Query nearby laser directions, reject weak support and mixed depths at occlusions, and attach measured range. Keep reference times so each alternative placement can reproject the same points. Exclude people, handheld objects and reflections.
4. Integrate the handheld gyro at its own sample times. Correct constant bias from independently quiet intervals, smooth gravity in the integrated frame, then correct only tilt. Use an arbitrary initial yaw. Apply calibrated lens orientation and exposure timing. Inspect whether gyro bias changes across the file. Smooth motion at constant angular velocity alone cannot establish stationarity.
5. For each handheld frame, rank descriptor matches and remove repeated rays and near-duplicate reference landmarks. Keep the strongest candidate per feature. Match spatially distributed rock surfaces. Preserve the reference XYZ and the corresponding levelled handheld bearing in paired rows.

## Solve one frame

Install the optional `raven` dependencies. The library takes arrays supplied by the caller. The video decoder and lens calibration remain device specific.

```python
import numpy as np
from caveflow.handheld import solve_levelled, quiet_bias

# Optional. Supply a uniformly sampled quiet segment in radians per second.
bias, blocks = quiet_bias(gyro, 200, spread_rad_s=np.radians(0.32))
# After integrating the bias-corrected rates and levelling the camera
fix = solve_levelled(xyz_metres, levelled_rays, min_count=7,
                     min_span_deg=35, angle_deg=3, limit=8)
if fix is not None:
    print(fix.centre, np.degrees(fix.yaw), fix.inliers.sum())
```

The example thresholds are starting values for short-range scenes. The solver assumes a common optical centre. It enumerates positive range solutions for pairs with usable height and horizontal separation, then robustly refines the position and yaw against angular agreement. It returns no fix when support is weak. Refine accurate close-range work with each lens centre separately. A collection of duplicate features, nearly horizontal rays or one thin rock edge can give misleading or missing solutions.

## Compare candidates

Require local agreement across neighbouring frames before interpreting a pose. Keep ambiguous intervals blank. Check the difference of typical fitted yaw on each side, unwrapping at ±180°. Compare with a further reference on the return. Vary the quiet periods and inspect outliers. Adjacent frames reuse features and do not count as independent survey observations.

Fit candidate dry geometry from laser and inertial measurements on a copy. Hold supported returns and external controls fixed. Where an entire dependent branch must move, record its rigid transform, verify the join on both sides and report the furthest displacement. Check the same image features with each candidate. Record both typical residuals and fractions meeting a distance threshold, plus any metric that worsens. Treat checks used to choose a candidate as model selection evidence. Preserve earlier revisions when no independent station or loop fixes the branch position.

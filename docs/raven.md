# Raw Raven tracking audit

Use one directory per recording. Start with a short representative restart. Keep originals read-only and choose a fresh local output outside the capture tree. Use the archive manifest to check inputs. The core workflow runs locally without AI, proprietary scanner software or a network service.

## 1. Decode and track

From the repository in a fresh Python environment, install `python -m pip install ".[raven]"`. For sparse onboard photograph checks use `".[raven-camera]"` instead. Substitute a real SHA-256 digest from your verified inventory for DIGEST.

```powershell
python -m caveflow.raven_review "archive/scan-a/laser.bag" "scratch/a" --sha256 DIGEST
python -m caveflow.raven_review "archive/scan-b/laser.bag" "scratch/b" --sha256 SECOND_DIGEST
```

The input is a trusted ROS1 v2 bag with a final index, one co-framed Imu and one little-endian PointCloud2 topic. Supported chunks are uncompressed or standard LZ4 frames. This experimental driver expects a 10 Hz spinning scanner, relative point timestamps in seconds across a 100 ms sweep, XYZ metres, intensity, ring, gyro in rad/s and acceleration in m/s². Confirm those conventions on new hardware. This is not a general ROS player. Raw decode writes 24 bytes per finite return. Allow extra space for two sets of poses and sampled surfaces. Estimate local storage from point counts, especially with compressed inputs.

Open `local.ply` as a point cloud. Its coordinates are local metres in an approximately gravity-level frame. The output is a repeat-supported sample. Retain the source, hashes, both trajectories and observations. The filter can omit a genuine surface seen only once. Never infer a sealed passage from a missing surface.

For separate commands, use the following sequence. These create new directories.

```powershell
python -m caveflow.raven "archive/scan-a/laser.bag" scratch/cache --sha256 DIGEST
python -m caveflow.odometry scratch/cache scratch/fwd
python -m caveflow.odometry scratch/cache scratch/rev --reverse --minimum .42 --step .052
python -m caveflow.track_audit scratch/cache scratch/fwd scratch/rev scratch/assessment
```

## 2. Read the evidence

* Inspect the packet sequence, header times, IMU coverage and actual sensor axes before trusting a fit. The first or last sweep may lack complete IMU coverage. The gyro integrator interpolates inside the observation range and holds its endpoints outside it.
* The tracker compensates rotation in 5 ms bins and estimates translation during each sweep. Point-to-plane registration uses ten recent keyframes. The reverse pass changes the minimum range and voxel spacing. Returns whose acquisition index meets a deterministic 1 in 11 mask stay out of both pose fits.
* `audit/diagnostics.csv` gives one row per sweep. Compare relative motion over five seconds and from the shared starting pose. Watch for poor support, increasing tilt, gyro corrections and ill conditioning. A zero condition means the solver could not take a full step. Treat that stretch as suspect. Neither reciprocal tracking nor withheld returns provide independent absolute survey control.
* The preview averages relative rotations and body displacements, then corrects tilt using 2.5 s Gaussian-smoothed acceleration. Sustained acceleration can bias that estimate. The trajectory file contains poses as 3 by 4 arrays with local XYZ = R @ scanner XYZ + t. The split clouds store XYZ and sweep time in seconds.

## 3. Compare two rock groups

Choose compact windows in seconds from the first laser header, ideally with several different planes and distinctive relief. For example, for a restart 70 seconds long or longer, try the following and substitute your own windows.

```powershell
python -m caveflow.raven_pair scratch/a/audit scratch/b/audit scratch/tie.json --first-s 32 64 --second-s 3 35
```

Check at least one alternative heading. A bounded 3D FFT proposes translations at headings 3 degrees apart. Large or repetitive rooms can give aliases. Refine with rigid registration and check the other returns. No scale changes are fitted. The score ranks candidates only for the same pair. Proximity medians are conditional on an 8 cm gate. Also inspect both overlap fractions, normal agreement, spread, competing transforms and the shift when refitting the check returns.

A strong 60 cm cell has at least 12 compatible samples and at least 38% support. Each sample requires a neighbour within 85 mm, residual to its plane below 35 mm, absolute normal dot product over 0.91 and local planarity over 0.08 on both sides. These exploratory thresholds must be validated for the scene. A person or a similar wall can also match. Recheck at another time and close at least one independent route wherever possible. No threshold automatically accepts a join.

## 4. Check the camera and keep revisions separate

For a separately started, rigidly mounted action camera, see [Synchronise a video and a laser restart](synchronisation.md). Fit a fresh clock for each recording pair.

```powershell
python -m caveflow.raven_camera archive/scan-a/image.bag archive/scan-a/calibration/calib.json scratch/front --interval 1.45 --sha256 IMAGE_DIGEST
```

The front camera path expects the tested portrait fisheye orientation after a 90° counterclockwise rotation, a four-coefficient fisheye model and the scanner-to-camera matrix in the calibration file. Check orientation, timestamps and lag per recording. `caveflow.raven_projection.associate` projects local returns into sampled camera frames, using interpolated laser poses. SIFT features are optical checks. Their 3D positions still depend on the laser. Preserve weak matches and mismatches.

The experimental `caveflow.scan_network.solve` accepts manually reviewed ties between local frames. Supply a connected component, fixed root and explicit drift priors. A tie contains zero-based frame indices, two correction fractions, measured rotation and translation mapping the second into the first frame, and a pivot in the second frame. The fitted parameters are rotation vector, translation, incremental local yaw and incremental world translation. The caller must define how each correction fraction changes with time. Preserve the raw solution, keep alternate ties out of the solve, and compare overlapping surfaces again. Never force an unsupported component into a final model.

Run `python -m unittest discover -s tests -v` with the optional packages installed. Synthetic checks cover a complete small stationary recording, known rigid transforms, reciprocal drift, missing coverage and disconnected components.

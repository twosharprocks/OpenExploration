# Recover wider views

Run [photographic feature review](rematch.md) first. Use an existing metric underwater trial, the original registered OPENCV or PINHOLE cameras and photos, the undistorted PINHOLE bank and a split with some views excluded. All commands use the features extra. Keep the original files and work in a fresh local directory with at least 2 GiB of headroom above the 50 GiB reserve for a small trial. The images are read locally as needed. Disk usage is primarily measurements and hashes.

```sh
python -m caveflow.wide_search trial run/stereo verify/matches verify/probe verify/projection verify/review wide/search
python -m caveflow.wide_corridor trial run/stereo verify/matches verify/probe wide/search wide/corridor
python -m caveflow.wide_reserve trial registered photos verify/matches verify/probe wide/search wide/reserve
python -m caveflow.wide_verify verify/matches verify/probe wide/search wide/corridor wide/reserve wide/verified
```

## Separate texture evidence from a tested position

1. Search the registered camera bank for images outside the split. The broad diagnostic transfers a local image patch between cameras, checks the reverse match and looks for votes from A and B. These candidates illustrate texture ambiguity. Keep them separate from the final fit.
2. The second search uses the original A/B midpoint and an interval extending 42 cm along either side of the mean viewing direction. It projects that interval into candidate photos and searches within three pixels of it. Two patch sizes and both original image groups contribute to the texture score. The matcher tries a view-facing plane and, where the local B points support it, a plane through nearby rock. The search considers 5–50° and ranges under 9 m. Look outside these bounds manually if the prior is poor.
3. Reserve images from the original split that contributed no observation to this particular track. Reproject the original sensor photos using the supplied calibration to the bank pixel grid. The reserve matcher sees the original point and source imagery but has no access to the proposed position. The same cameras, prior, texture algorithm and registration are shared. The check measures local predictive consistency. Absolute accuracy and independent-survey validation require other controls.
4. Fit the original pixel observations jointly with robust least squares. Add only the second search's new observations, keeping poses and lenses fixed. Omit each additional view in turn and predict its mark. Evaluate both fits against the separate reserve matches. Rebuild A and B separately with alternating new views sorted by decreasing angle. Overlapping alerts share point IDs and must not be counted twice.

## Read the outputs

Open `verified/groups.csv` first, followed by `tracks.csv` for individual decisions. The previous and revised split distances describe repeatability. Movement is measured from the original pooled fit. The error columns compare predicted and measured pixels on the same reserve set. `predictions.json` retains unsuccessful proposals and per-image residuals. `supported.json` contains only the screened coordinates in the original metric frame. No source geometry changes. Verify receipts before reusing stored results.

These experimental screening choices are local to this workflow.

* Require two or more extra images and two or more reserve images, with at least one angle of 8° or more on each side.
* Limit every original and reserve residual to 2 px. The 90th percentile of omitted-view errors must be at most 2 px and the maximum at most 3 px.
* Require reserved root mean square error to improve by more than 5% and at least 0.1 px, with a majority of reserve predictions improving. Require the revised A and B estimates to agree within 4 cm.
* Three supported features in one group trigger surface review only. Inspect distribution, stability of neighbouring controls and potential duplicates before considering a local change. A correct feature can have too little improvement to qualify. A rejected alert remains recorded.

The cutoffs were explored on a development benchmark. Check transfer to untouched sections before treating them as defaults for other cameras. Surface support, a review alert and the amount of new cave coverage are separate quantities.

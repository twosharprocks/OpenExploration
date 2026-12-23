# Bring a field session into the archive

Keep the cards unchanged. Assign an expedition date and one directory per instrument. Record the time zone, device clock offsets, recording breaks, mounting changes and any tracking concerns in the field log. Keep original names, including companion files and calibration. Sort the **sessions** by device and time in a separate catalogue. Never reorganise files inside a camera’s original tree.

## A readable card or export

Use an existing, authorised archive parent and an existing local receipts folder. Select the folder that includes the entire session. If separate folders are needed, use separate destinations. Check for data in internal storage too. For unsupported filesystems use a trusted read-only reader or the device’s own export. Reject format or repair prompts while collecting data.

```sh
python -m caveflow.ingest /media/card/session /archive/trip/scanner receipts/scanner.json
python -m caveflow.ingest /media/card/session /archive/trip/scanner receipts/scanner.json --copy
python -m caveflow verify /archive/trip/scanner receipts/scanner.json
```

The first command totals logical bytes and checks the reserve (50 GiB by default). Include extra headroom for filesystem overhead and concurrent jobs. The second streams files once, hashes the source bytes and reopens all destination files for SHA-256 verification. It records original file sizes and modification times in nanoseconds as pairs. File content and empty directories are preserved. Destination filesystem timestamps, access permissions and device-specific attributes can differ. The last command is an optional later audit.

Keep the source stable and use trusted folders with one writer. A failure leaves partial files and no successful verification receipt. Investigate separately and use a fresh destination for a retry. Do not treat the presence of a folder as a completed copy. This tool never erases media. Verify every other session on the card and maintain an independent backup before reusing it. RAID in a single appliance is one copy.

## Laser and onboard camera recordings

```sh
python -m caveflow.bag_index /archive/trip/scanner receipts/recordings.json
```

For ROS 1 bag v2, compare sensor topics, message counts, time bounds, backward jumps in chunk start times and gaps between chunks. The tool reads terminal indexes only. Gaps inside a chunk or an individual stream may be hidden, and missing tracking can occur while recording continues. An interrupted file with no final index needs separate investigation on a working copy.

Use the scanner trajectory and calibration to check repeat surfaces, loop closure, timing and drift. Register auxiliary panoramic imagery separately for each mounting configuration. Keep drone control independent until the comparisons pass. Do not join unrelated components by timestamps alone.

## Process from the archive

Use read-only archive paths for inputs. Keep matching databases, temporary files, depth maps, candidate meshes and logs on a local working drive. Run [small trials](dense.md) first. For heavy random reads, measure the bottleneck, stage the smallest useful set and compare hashes with the receipt before use. Preserve the original receipt and keep private field information out of the public repository.

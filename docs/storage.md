# Storage profiles

Use a profile when original data, active processing, scratch files and exports belong in different places. This is optional. With no profile selected, paths keep their original command-line meaning.

## Try a local profile

Save the following as `storage.toml` in a private project folder next to an existing `originals` directory. Put a copy of the synthetic `examples/shots.csv` in that directory for this example. Keep the profile outside the archive.

```toml
[storage]
source  = 'originals'
working = 'processing'
cache   = 'scratch'
output  = 'exports'
```

All four entries are required. Relative paths start at the folder containing the profile. You can also use absolute paths. On Windows, single quotes keep backslashes literal. Choose four distinct, non-overlapping directories. The source may be a read-only network share. Keep the three writable directories on local storage. On Windows, CaveFlow rejects UNC destinations and mapped network drives. On other systems check the underlying mount yourself.

```sh
python -m caveflow --config storage.toml paths
python -m caveflow --config storage.toml paths --check
python -m caveflow --config storage.toml survey shots.csv review-01 --limit 0.10
```

The preview reads just the profile. The check looks for the source and mounted volumes, resolves aliases and reports free space for each writable location. A missing leaf directory is allowed. Neither command creates directories, checks write permissions or moves data. Free space may be repeated when several directories share a drive. Count that space once.

The example produces `exports/review-01/map.pdf`, `model.glb`, `stations.csv` and `run.json` together. A second run needs a fresh name. Check the hash and review status in the receipt. Receipts can contain private paths.

## How paths are chosen

| Directory | Typical contents |
|---|---|
| `source` | Original survey files, photos, video, Raven captures, calibration and registration inputs |
| `working` | Active databases, registered cameras, depth and normal maps, section plans, tiles, model and validation evidence |
| `cache` | Decoded Raven data and temporary directories for sparse COLMAP, dense trials and the depth bank |
| `output` | Review maps, exported models, inventories, selected reports and their receipts |

Place `--config FILE` before the command or subcommand. For repeated use, set `CAVEFLOW_CONFIG` to an absolute profile filename in the current shell. An explicit flag takes priority. Clear the variable to resume direct-path operation. A missing profile, unavailable source or missing drive stops processing. There is no automatic staging or fallback copy.

Main commands read relative inputs from source and place results under output. Both `inventory` and `verify` use the same manifest under output. For `sparse`, the database, models and log go to working under the run name. PLY components and the receipt go to output. The temporary folder is under `cache/colmap`.

Advanced tools generally read and write intermediate products in working. Original photographs and captures come from source. For example, `raven_review` reads a source bag, decodes into cache, tracks and audits in working, and exports the local cloud and review report under output. Run names are shared across all three destinations. Choose a fresh name for each new trial. For tools that write a single file or require existing parents, create the relevant local parent directories first.

Use a quoted prefix on an **input** to choose another directory, such as `"@working/run/model/supported.ply"`, `"@cache/run/decoded"`, `"@source/control.csv"` or `"@output/review-01/stations.csv"`. Absolute inputs are also supported. Relative paths cannot climb out with `..`. Write destinations must stay inside the directory assigned to that operation, even if absolute. Keep paths inside map recipes relative to their recipe as before. Programs that call the Python functions directly still supply their own paths.

## Reconstruct and export

A whole-cave run keeps its internal depth bank, section files, model and receipts together. This preserves the links used to validate and resume a run. To preview a new run using a registered model under working, photos and a verified transform under source, use the following command with the required dependencies installed.

```sh
python -m caveflow.reconstruct --config storage.toml trial-01 transform.json --prepare registered photos --reserve-gib 50
```

Review the estimate and allow room for fusion, meshing and concurrent work before adding `--run`. Once the model is verified in metres with Z up, export a separate review sheet and GLB.

```sh
python -m caveflow --config storage.toml surface "@working/trial-01/model/supported.ply" review-02 --metres-z-up
```

The profile controls new CLI paths. It does not rewrite historical receipts or embedded references, relocate existing projects, configure every external program's own caches, or delete intermediates. Keep any decoded files and other evidence used by later stages. Use read-only permissions on archive shares as an additional safeguard.

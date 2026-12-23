# Contributing

The unit of change is a reproducible observation, transformation or check. Keep the manual path documented. Keep machine-specific paths, credentials, telemetry and embedded service calls out of the core. External tools should use explicit executables and new run directories. The project uses the MIT licence. Submit only work you are authorised to distribute under it.

## Before a pull request

1. Use synthetic inputs. Do not include real site coordinates, identifiable site names, photos, native device projects, survey exports, proprietary assets, EXIF, application logs or local path screenshots. Review the actual staged file list even with the restrictive ignore file.
2. Describe the failure, measurement units, coordinate frame, reference data, acceptance limit and known failure cases. Include both a passing fixture and a rejection case when changing a fit.
3. Run `python -m unittest discover -s tests -v`. For camera changes run [the optional ten-frame pilot](docs/photographs.md). Report component count, registered images and withheld errors. Varying numerical outcomes across systems are expected.
4. Reopen representative GLBs in a second application. Check scale and orientation. Look for disappearing true openings or implied connections. Inspect a PDF at full size. Treat material changes to geometry or output semantics as a new version.
5. For each release, build an archive from a reviewed allow-list in a clean checkout, unpack it elsewhere and rerun both examples. Record dependency versions and SHA-256 externally. Keep data licences separate.

## Useful extensions

- A visual editor for the endpoint-alias ledger, residual plots and common survey format adapters.
- Session clock, underwater calibration and depth comparison tools with explicit sensor offsets.
- Multi-tile photogrammetry with separate preserved cameras, conservative masks and an independent surface test.
- A visibility-aware renderer for per-pixel texture sampling, optional vector edits, stacked levels and evidence masks.
- A local interface and translated guides tested by a first-time mapper. Keep every operation scriptable.

Avoid adding credentials or real field datasets to issues. Use anonymised, artificial reproductions to report data handling or privacy problems.

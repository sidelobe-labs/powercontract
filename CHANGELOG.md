# Changelog

## Unreleased

### Added

- evaluate independent acquisitions with `batch` and a JSON manifest. Each run keeps its own result, input hashes and any capture error.

### Fixed

- preserve exact voltage thresholds at measurement window boundaries on the triggering channel.
- parse equivalent duration limits consistently and accept both µs and μs.
- reject signals mapped to the time column in ordinary CSV files and extra values in Rigol sequence samples.
- keep JSON reports valid when a margin exceeds the floating-point range.
- keep the first mapping's precedence in YAML merge lists across PyYAML versions.
- report malformed references, overflowing numeric inputs and invalid UTF-8 as input errors.

## 0.1.3 - 2026-11-10

### Added

- include exact-byte contract and capture SHA-256 hashes, sample count and capture time range in JSON reports, without adding input paths.

### Fixed

- reject JSON report paths that refer to the contract or a capture file, including symbolic and hard links, instead of overwriting input data.
- retain local crossing offsets when calculating delays, transitions and voltage windows, preventing rounded absolute timestamps from producing incorrect results.
- evaluate event stability on a local time axis so short intervals and interpolated crossing offsets do not round away at large timestamps.
- reject non-empty fields after the sample value in Tektronix five-column CSV files instead of silently discarding them.
- reject incomplete or non-numeric samples in Tektronix five-column CSV files instead of skipping them.
- reject extra fields in source-and-units and paired-XY CSV sample rows instead of silently discarding them.

## 0.1.2 - 2026-10-20

### Fixed

- reject Siglent CSV sample rows with more fields than the declared two-column header.
- reject NaN, infinity and overflowing timing values before evaluating a capture;
- reject duplicate YAML keys instead of silently replacing contract values; preserve anchors and merge overrides.
- measure the first complete rise or fall after an edge that began before the capture.

## 0.1.1 - 2026-10-14

### Changed

- made PyPI the default installation path in user documentation;
- added PyPI, Python, CI, and license badges to the README;
- made README documentation links work from both GitHub and PyPI;
- updated release documentation for the post-0.1.0 workflow;
- added PyPI, documentation, and changelog project links to package metadata;
- clarified the README introduction and package summary;
- checked links in the built package description before publishing.

## 0.1.0 - 2026-10-11

Initial release.

### Added

- strict YAML contracts for electrical requirements;
- threshold events with interpolation and optional stability windows;
- delay, minimum/maximum voltage, rise-time, and fall-time checks;
- `PASS`, `FAIL`, and `INDETERMINATE` results with measured margin;
- explicit per-requirement measurement uncertainty;
- optional requirement `source`;
- CLI output and versioned JSON reports;
- normal table CSV input;
- grouped Siglent SDS800X HD per-channel CSV input;
- source+units, Rigol sequence, Rigol paired-XY, and Tektronix five-column CSV parsers;
- Siglent group checks for time axis, sample interval, record length, metadata, and instrument identity;
- ESP32-C3 power-up example;
- user documentation for setup, contracts, input formats, vendor notes, CI, and troubleshooting;
- Python 3.11 and 3.12 CI;
- wheel and sdist build checks plus clean wheel-install smoke tests.

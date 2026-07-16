# Changelog

All notable user-visible changes to ARDK are recorded here.

## 3.5.0 - 2026-07-16

- Added a strict, deterministic NES 2bpp to three-layer C64 hires sprite API
  and dry-run-by-default CLI.
- Added JSON/YAML manifests with pinned source and manifest hashes, exact
  four-tile 16x16 assembly, whole-frame horizontal flip, and lossless indexed
  reconstruction checks.
- Added 64-byte hires sprite block encoding/decoding, `$5800-$67FF` allocation
  checks, VIC bank pointer calculation, deterministic binary/ca65/metadata
  artifacts, and palette-variant verification through the existing ARDK
  NES-to-C64 converter.
- Added synthetic positive, negative, CLI integration, and reproducibility
  coverage. Generated layered-sprite derivatives are ignored by default.

## 3.4.0

- Added unified configuration (`.ardk.yaml`), CLI utilities, and progress and
  reporting support.

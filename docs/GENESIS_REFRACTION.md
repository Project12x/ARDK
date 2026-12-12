# Genesis refraction

Active development, 2026-12-11. tools/pipeline/genesis_refraction.py
generates radial inverse fields in pixels and packs arbitrary source
index plus ink tuples into native cell lookups and 32-byte patterns.
Ink zero preserves the source palette index. Positive or zero lookup
entries select original tile words. Negative values encode the bitwise
complement of a replacement slot. The caller supplies one tile-aligned
indexed region with at most 16 colors. No VDP or DMA dependency.

Run python -B tools/test_genesis_refraction.py. The reconstruction,
whole-cell reuse, out-of-range and restoration probes passed.
The initial consuming exporter is Astral MD tools/md_refraction.py.

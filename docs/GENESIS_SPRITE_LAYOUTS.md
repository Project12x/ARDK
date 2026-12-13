# Adaptive sprite layouts

Use pipeline.genesis_animation_pack.pack_representations on one sequence
of indexed frames. Set max_entries and a strictly smaller compact_entries
limit plus optional tile_budget in 32-byte patterns. Both returned packs
reference one bank. Pose indices and anchors match. Rectangles can differ,
including transparent padding and scanline demand. Check each layout
against real SAT usage. An impossible layout or bank raises ValueError.
The ordinary single-layout path remains available.

Run python -B -m unittest discover -s tools/pipeline/tests -p test_genesis_animation_pack.py
to reconstruct the indexed frames through both layouts.

When both banks exceed the tile budget, try splitting an outer column
at transparent trailing padding. Both layouts can then use just the
compact patterns. The extra entries must fit the H40 reserve.
Turbine Hall fits both layouts in 12 of 20 tiles instead of 22.

Use pack_sprite_pages for replacement cels of one 1..4 by 1..4 tile
hardware rectangle. Pass matching indexed images with a common palette
and index zero transparent. Each output bank uses 32 bytes per tile in
column-major order, including all empty rows and columns. The Astral MD
--sprite-page-sheet exporter checks the first bank against resident art.

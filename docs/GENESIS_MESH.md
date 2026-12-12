# Genesis texture fetch compiler

tools/pipeline/genesis_mesh.py accepts projected address images with
-1 for uncovered pixels, a static indexed background and one or more
texture pages of the same layout. Each UV pair gets a shared 16-bit
key. Each material stores a byte per key. Programs are big-endian keys
in tile order. The map uses -1 for untouched cells and relative slots
otherwise. A partially covered tile incorporates the fixed background.
Split groups above 65535 pairs. Budget 64 ROM bytes per covered tile
per view plus one dictionary per material. No emulator or target code
is required to run python -B tools/test_genesis_mesh.py.

Call cache_invariant_tiles(programs, maps, pages) after pack_fetches.
Use the returned maps in place of the originals. Each view starts
with counts[i] native 32-byte tiles followed by 64-byte UV programs.
Only substitute pages that preserve every cached key. Regenerate the
partition if any material changes. Iron Reactor uses this path.

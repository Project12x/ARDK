"""Tests for baked target-palette index remapping."""

from __future__ import annotations

import pytest

from pipeline.snes_genesis_scene import (
    SnesGenesisSceneError,
    apply_snes_index_remap,
    pack_genesis_tile,
)

IDENTITY = tuple(range(16))


def test_identity_remap_leaves_pixels_untouched() -> None:
    pixels = (0, 1, 2, 3, 15, 8, 4, 7)
    assert apply_snes_index_remap(pixels, IDENTITY) == pixels


def test_remap_moves_each_index_to_its_baked_position() -> None:
    # A real row from the title bake: SNES line 2 sharing a Genesis line.
    remap = (0, 13, 12, 14, 14, 10, 10, 10, 1, 14, 14, 15, 15, 12, 1, 14)
    assert apply_snes_index_remap((1, 2, 3, 5), remap) == (13, 12, 14, 10)


def test_distinct_source_indices_may_collapse_onto_one_position() -> None:
    """Collapsing is the point when two source colours are the same colour.

    The bake reports the error it introduces; the remap itself must not object,
    or it could not express a shared line at all.
    """
    remap = (0,) + (1,) * 15
    assert apply_snes_index_remap((3, 7, 15), remap) == (1, 1, 1)


def test_transparent_index_is_preserved() -> None:
    remap = (0, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5)
    assert apply_snes_index_remap((0, 1, 0), remap) == (0, 5, 0)


def test_moving_the_transparent_index_is_refused() -> None:
    remap = (1,) + tuple(range(1, 16))
    with pytest.raises(SnesGenesisSceneError, match="transparent"):
        apply_snes_index_remap((0, 1), remap)


@pytest.mark.parametrize(
    "remap",
    [
        tuple(range(15)),
        tuple(range(17)),
    ],
)
def test_remap_must_cover_exactly_sixteen_indices(remap) -> None:
    with pytest.raises(SnesGenesisSceneError, match="sixteen"):
        apply_snes_index_remap((0,), remap)


def test_remap_entries_must_be_four_bit() -> None:
    remap = (0, 16) + tuple(range(2, 16))
    with pytest.raises(SnesGenesisSceneError, match="4bpp indices"):
        apply_snes_index_remap((0,), remap)


def test_source_pixels_must_be_four_bit() -> None:
    with pytest.raises(SnesGenesisSceneError, match="4bpp source pixels"):
        apply_snes_index_remap((0, 16), IDENTITY)


def test_remapped_pixels_still_pack_as_a_genesis_tile() -> None:
    """The remap runs before packing, so its output must remain packable."""
    remap = (0, 9, 10, 11, 12, 13, 14, 15, 1, 2, 3, 4, 5, 6, 7, 8)
    pixels = tuple(index % 16 for index in range(64))
    packed = pack_genesis_tile(apply_snes_index_remap(pixels, remap))
    assert len(packed) == 32
    # High nibble is the leftmost pixel of each pair.
    assert packed[0] == (remap[0] << 4) | remap[1]

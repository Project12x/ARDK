"""Repack one native 4bpp Mega Drive sprite for independently selected vertical bands."""


def pack_sprite_bands(words, width_tiles, band_heights):
    """Return column-major 8-word tiles per hardware sprite, in top-to-bottom band order."""
    heights = tuple(band_heights)
    if not 1 <= width_tiles <= 4 or not heights or any(not 1 <= h <= 4 for h in heights):
        raise ValueError("Each band must fit a 1..4 by 1..4 tile hardware sprite")
    height = sum(heights)
    if len(words) != width_tiles * height * 8:
        raise ValueError("Source word count does not match the frame dimensions")
    result = []
    top = 0
    for rows in heights:
        for x in range(width_tiles):
            start = (x * height + top) * 8
            result.extend(words[start:start + rows * 8])
        top += rows
    return result

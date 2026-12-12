from pipeline.genesis_refraction import radial_fields, refract_tiles
from pipeline.genesis_export import _extract_tile_4bpp

def test_inverse():
    pixels = bytes((i//8+i//24+i%5)%16 for i in range(24*24))
    fields = list(radial_fields(24,24,5,6,7,(6,7,8)))
    changed = 0
    for f in fields:
        cells, bank = refract_tiles(pixels,24,24,f)
        expected = bytes(ink or pixels[k] for k, ink in f)
        changed += expected != pixels
        for i, k in enumerate(cells):
            actual = (bank[(~k)*32:(~k+1)*32] if k < 0 else
                      _extract_tile_4bpp(pixels,24,k%3,k//3))
            assert actual == _extract_tile_4bpp(expected,24,i%3,i//3)
    assert changed >= 8 and not bank and cells == tuple(range(9))
    swap = [((i+8)%24+i//24*24,0) for i in range(len(pixels))]
    assert not refract_tiles(pixels,24,24,swap)[1]
    try:
        refract_tiles(pixels,24,24,[(-1,0)]*len(pixels))
    except ValueError:
        return
    raise AssertionError("Negative source index accepted")

if __name__ == "__main__":
    test_inverse()

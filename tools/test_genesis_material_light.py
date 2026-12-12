from pipeline.genesis_material_light import relief_sweep


def test_projection():
    pixels = bytes([3]*32*16)
    args = (pixels,32,16,[((1,2,3,4,5,6,7),3)])
    lit = list(relief_sweep(*args,[],12,16,8,4))
    cast = list(relief_sweep(*args,[(14,5,3,6,8)],12,16,8,4))
    assert not any(k[3] for k in lit)
    assert any(k[3] for k in cast)
    assert cast[0][2] == cast[-1][2] == bytes([0x33])*64
    # As the lamp moves right, the raised bar projects to the left.
    for i, x in [(6,16),(8,12)]:
        _, first, data, _ = cast[i]
        index = (x//8*2-first)*32 + x%8//2 + 32
        assert data[index] >> 4 < 3 < lit[i][2][index] >> 4


if __name__ == "__main__":
    test_projection()
    from pipeline.genesis_material_light import rotating_beacon, searchlight
    args = (bytes([3]*1024),32,32,[((1,2,3,4,5,6,7),3)],[(20,13,4,4,6)],8,16)
    orbit = list(rotating_beacon(*args,16))
    assert len({pixels for pixels,_ in orbit})==16 and max(n for _,n in orbit)>0
    assert orbit[0][0][16*32+28]>3 and orbit[8][0][16*32+28]==3
    assert max(n for _,n in searchlight(*args,[12,16,20]))>0

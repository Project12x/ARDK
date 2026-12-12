from pipeline.genesis_mesh import pack_fetches
from struct import iter_unpack

v=[-1]*128
v[8:12]=[0,1,1,0]
programs,maps,pages=pack_fetches([v],bytes([3]*128),16,8,[[1,2],[4,5]])
assert maps==[[-1,0]]
assert [bytes(p[i] for i, in iter_unpack(">H",programs[0]))[:3] for p in pages]==[
    bytes([0x12,0x21,0x33]),bytes([0x45,0x54,0x33])]
try:
    pack_fetches([[2]*64],bytes(64),8,8,[[1,2]])
except ValueError:
    pass
else:
    raise AssertionError("accepted invalid UV")

from pipeline.genesis_mesh import cache_invariant_tiles
rows = [i%16 >= 8 for i in range(128)]
p,c,m = pack_fetches([rows],bytes(128),16,8,[[1,2],[4,2]])
mixed, cells, counts = cache_invariant_tiles(p,c,m)
assert counts == [1] and cells == [[1,0]]
assert mixed[0] == bytes([0x22]*32)+p[0][:64]

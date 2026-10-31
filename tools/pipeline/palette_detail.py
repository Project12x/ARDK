"""Detail-preserving palette tools for low-bit-depth targets.

Game-independent pieces of a port's palette pass, first used by the
zelda3-sega Mega Drive port (2026-10-31). The caller supplies the colour
model (source word -> Lab, target levels -> Lab) and the target grid, so the
same rules serve 9-bit Genesis CRAM, 12-bit SNES-to-anything bakes and other
level sets.

* ``split_ramp_collisions``: nearest-level quantisation sends distinct shades
  of one palette ramp to the same target colour (a tree canopy's two greens
  became one), so tiles lose a shading step whatever the planner does. Words
  within ``window`` places of each other in a palette are one ramp
  neighbourhood; a colliding pair is split by moving one word to its next
  candidate that collides with no neighbour and keeps their light/dark
  order, at most ``max_shift`` extra cost. Lightness steps are cheaper than
  hue shifts (``shift_cost``). The table is global per source word, so a
  colour shared by several palettes stays one colour.
* ``port_distance`` / ``hue_drift``: a perceptual metric for planning that
  lets shades of one material merge before hues change, and the test for a
  colour shown in another hue family (pink walls shown teal, brown shown
  green).
* ``shades_merged``: count of tile colour pairs whose source shades differ but
  which show one target colour (lost detail).
* ``choose_spare_words``: k-medoids over one palette line where some entries
  are locked (shown by tiles that cannot move) and the rest are spare.
* ``remap_tile_pixels``: re-point 4bpp packed tile pixels in a sheet copy.
"""
from __future__ import annotations

import math
from typing import Callable, Iterable, Sequence

Lab = Sequence[float]


def shift_cost(a: Lab, b: Lab, chroma_weight: float = 2.0) -> float:
    """Cost of showing Lab ``a`` as ``b``: lightness steps are cheap; hue and
    chroma shifts cost ``chroma_weight`` times as much (squared terms)."""
    return math.sqrt((a[0] - b[0]) ** 2 +
                     chroma_weight * ((a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2))


def split_ramp_collisions(
        palettes: Iterable[Sequence[int]],
        nearest: Callable[[int], tuple],
        source_lab: Callable[[int], Lab],
        level_lab: Callable[[tuple], Lab],
        grid: Sequence[tuple],
        window: int = 7, min_de: float = 3.0, max_shift: float = 12.0,
        candidates: int = 16, passes: int = 8) -> dict:
    """{word: levels} overrides keeping ramp neighbours distinct.

    ``grid`` lists every target colour as levels tuples; ``nearest(word)`` is
    the plain quantiser. Words are compared as given (mask them first if the
    format has flag bits)."""
    pals = [list(p) for p in palettes]
    words = sorted({w for p in pals for w in p})
    src = {w: source_lab(w) for w in words}
    out = {w: nearest(w) for w in words}
    grid_lab = [(level_lab(g), g) for g in grid]
    near = {w: set() for w in words}
    for p in pals:
        for i, a in enumerate(p):
            for b in p[i + 1:i + 1 + window]:
                if a != b and math.dist(src[a], src[b]) > min_de:
                    near[a].add(b)
                    near[b].add(a)

    def ok(x, levels):
        lab = level_lab(levels)
        for y in near[x]:
            if out[y] == levels:
                return False
            dl = src[x][0] - src[y][0]
            if abs(dl) > min_de and (lab[0] - level_lab(out[y])[0]) * dl < 0:
                return False
        return True
    for _ in range(passes):
        changed = False
        for a in words:
            for b in sorted(near[a]):
                if b < a or out[a] != out[b]:
                    continue
                best = None
                for x in (a, b):
                    now = shift_cost(src[x], level_lab(out[x]))
                    ranked = sorted(grid_lab, key=lambda e: shift_cost(src[x], e[0]))
                    for lab, levels in ranked[:candidates]:
                        extra = shift_cost(src[x], lab) - now
                        if levels == out[x] or extra > max_shift:
                            continue
                        if ok(x, levels):
                            if best is None or extra < best[0]:
                                best = (extra, x, levels)
                            break
                if best:
                    out[best[1]] = best[2]
                    changed = True
        if not changed:
            break
    return {w: out[w] for w in words if out[w] != nearest(w)}


def ramp_collisions(palettes: Iterable[Sequence[int]], quantise: Callable[[int], tuple],
                    source_lab: Callable[[int], Lab], window: int = 7,
                    min_de: float = 3.0) -> int:
    """Distinct ramp-neighbour shades that share one target colour."""
    n = 0
    for p in palettes:
        p = list(p)
        for i, a in enumerate(p):
            for b in p[i + 1:i + 1 + window]:
                if (a != b and quantise(a) == quantise(b) and
                        math.dist(source_lab(a), source_lab(b)) > min_de):
                    n += 1
    return n


def port_distance(a: Lab, b: Lab, chroma_weight: float = 1.5, chromatic: float = 10.0,
                  hue_free_deg: float = 35.0, per_deg: float = 0.5,
                  cap: float = 40.0) -> float:
    """Planning metric: chroma-weighted CIELab plus a hue-family penalty when
    both colours are chromatic and their hue angles differ by more than
    ``hue_free_deg``."""
    dl, da, db = a[0] - b[0], a[1] - b[1], a[2] - b[2]
    d = math.sqrt(dl * dl + chroma_weight * (da * da + db * db))
    ca, cb = math.hypot(a[1], a[2]), math.hypot(b[1], b[2])
    if ca > chromatic and cb > chromatic:
        ha = math.degrees(math.atan2(a[2], a[1]))
        hb = math.degrees(math.atan2(b[2], b[1]))
        dh = abs((ha - hb + 180.0) % 360.0 - 180.0)
        if dh > hue_free_deg:
            d += min(cap, per_deg * (dh - hue_free_deg))
    return d


def hue_drift(source: Lab, shown: Lab, chromatic: float = 10.0) -> bool:
    """True when a chromatic colour is shown in another hue family, or a
    neutral one as a saturated green."""
    ca, cb = math.hypot(source[1], source[2]), math.hypot(shown[1], shown[2])
    hb = math.degrees(math.atan2(shown[2], shown[1])) % 360.0
    if ca > chromatic and cb > chromatic:
        ha = math.degrees(math.atan2(source[2], source[1])) % 360.0
        return abs((ha - hb + 180.0) % 360.0 - 180.0) > 45.0
    return ca <= chromatic and cb > 2 * chromatic and 100.0 <= hb <= 200.0


def shades_merged(tiles: Iterable[Sequence[tuple]], distance: Callable[[object, object], float],
                  distinct: float = 6.0, same: float = 3.0) -> int:
    """Lost detail: per tile, a list of (source colour, shown colour) pairs;
    counts pairs of entries whose sources differ by more than ``distinct``
    but which show colours closer than ``same``."""
    n = 0
    for tile in tiles:
        tile = list(tile)
        for i, (sa, wa) in enumerate(tile):
            for sb, wb in tile[i + 1:]:
                if distance(sa, sb) > distinct and distance(wa, wb) < same:
                    n += 1
    return n


def choose_spare_words(words: Sequence, locked: set, demand: dict, candidates: Sequence,
                       distance: Callable[[object, object], float],
                       power: float = 0.7, rounds: int = 60) -> list:
    """k-medoids (best single swap per round) over the unlocked entries of
    one palette line. ``demand`` maps a wanted colour to its weight; each
    demand is served by its nearest entry. Locked entries keep their word."""
    words = list(words)
    dem = [(c, w ** power) for c, w in sorted(demand.items(), key=lambda kv: repr(kv[0]))]

    def total(ws):
        return sum(w * min(distance(c, x) for x in ws) for c, w in dem)
    cur = total(words)
    for _ in range(rounds):
        best = (cur - 1e-9, None)
        for i in range(len(words)):
            if i in locked:
                continue
            for cand in candidates:
                trial = words[:i] + [cand] + words[i + 1:]
                t = total(trial)
                if t < best[0]:
                    best = (t, (i, cand))
        if best[1] is None:
            break
        words[best[1][0]] = best[1][1]
        cur = best[0]
    return words


def remap_tile_pixels(sheet: bytes, slot_maps: dict, default: dict | None = None,
                      default_slots: Iterable[int] = ()) -> bytes:
    """Copy of a sheet of 32-byte 4bpp packed tiles (two pixels per byte,
    high nibble first or not: each nibble is remapped alike) with each
    listed slot's pixel values moved simultaneously ({slot: {old: new}});
    ``default`` applies to ``default_slots`` that have no map of their own.
    Every mapped value of a listed slot must occur in it."""
    out = bytearray(sheet)
    for slot in default_slots:
        if slot in slot_maps:
            continue
        for i in range(slot * 32, slot * 32 + 32):
            lo, hi = sheet[i] & 15, sheet[i] >> 4
            out[i] = (default or {}).get(lo, lo) | ((default or {}).get(hi, hi) << 4)
    for slot, mapping in sorted(slot_maps.items()):
        for src, dst in mapping.items():
            if not (1 <= src <= 15 and 1 <= dst <= 15) or src == dst:
                raise ValueError(f'slot {slot}: bad re-index {src} -> {dst}')
        found = set()
        for i in range(slot * 32, slot * 32 + 32):
            lo, hi = sheet[i] & 15, sheet[i] >> 4
            if lo in mapping:
                found.add(lo)
                lo = mapping[lo]
            if hi in mapping:
                found.add(hi)
                hi = mapping[hi]
            out[i] = lo | (hi << 4)
        missing = set(mapping) - found
        if missing:
            raise ValueError(f'slot {slot}: pixels {sorted(missing)} absent')
    return bytes(out)

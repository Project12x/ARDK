"""Losslessly pack indexed animation into an H40 sprite pattern bank."""

from dataclasses import dataclass, replace
from heapq import nsmallest
from struct import pack, unpack

from PIL.Image import Image

from .genesis_export import _extract_tile_4bpp
from .genesis_sprite_bands import SpriteRectangle, plan_sprite_bands, plan_sprite_rectangle


_TILE_BYTES = 32
_TILE_PIXELS = 8
_MAX_BANK_TILES = 2048
_SEARCH_WIDTH = 12


@dataclass(frozen=True)
class AnimationSprite(SpriteRectangle):
    """One native sprite run. Tile indices are relative to the packed bank."""

    tile: int


@dataclass(frozen=True)
class AnimationLayout:
    """Geometry and measured fetch pressure of one feasible pose layout."""

    name: str
    rectangles: tuple[SpriteRectangle, ...]
    tiles: int
    peak_line_sprites: int
    peak_line_columns: int
    selected: bool = False


@dataclass(frozen=True)
class AnimationPack:
    """A resident pattern bank and its pose table, with clip-wide H40 peaks."""

    patterns: bytes
    poses: tuple[tuple[AnimationSprite, ...], ...]
    peak_total: int
    peak_line_sprites: int
    peak_line_columns: int
    sprite_peak_lines: tuple[tuple[int, int], ...]
    column_peak_lines: tuple[tuple[int, int], ...]
    layout_choices: tuple[tuple[AnimationLayout, ...], ...]


@dataclass(frozen=True)
class _Candidate:
    layout: AnimationLayout
    runs: tuple[bytes, ...]
    unique_runs: frozenset[bytes]


@dataclass(frozen=True)
class _Selection:
    runs: frozenset[bytes]
    size: int
    entries: int
    picks: tuple[int, ...]

    def score(self):
        return self.size, self.entries, self.picks


def _ink_bounds(pixels, width, height):
    left, top, right, bottom = width, height, 0, 0
    for y in range(height):
        row = pixels[y * width:(y + 1) * width]
        through_ink = row.rstrip(b"\x00")
        if through_ink:
            left = min(left, width - len(row.lstrip(b"\x00")))
            top = min(top, y)
            right = max(right, len(through_ink))
            bottom = y + 1
    return (left, top, right, bottom) if right else None


def _native_grid(pixels, source_width, bounds):
    left, top, right, bottom = bounds
    columns = (right - left + 7) // 8
    rows = (bottom - top + 7) // 8
    width = columns * _TILE_PIXELS
    raster = bytearray(width * rows * _TILE_PIXELS)
    for y in range(bottom - top):
        start = (top + y) * source_width + left
        raster[y * width:y * width + right - left] = pixels[start:start + right - left]
    native = b"".join(
        _extract_tile_4bpp(raster, width, tx, ty)
        for tx in range(columns) for ty in range(rows)
    )
    return columns, rows, unpack(f">{len(native) // 4}I", native)


def _scanlines(rectangles):
    count = max((rect.y + rect.height * _TILE_PIXELS for rect in rectangles), default=0)
    sprites = [0] * count
    columns = [0] * count
    for rect in rectangles:
        for y in range(rect.y, rect.y + rect.height * _TILE_PIXELS):
            sprites[y] += 1
            columns[y] += rect.width
    return sprites, columns


def _add_candidate(options, name, bands, words, left, top, limits, *, reanchor=False):
    rectangles = []
    runs = []
    for band in bands:
        start = band.tile_offset * 8
        stop = start + band.width * band.height * 8
        source = words[start:stop]
        if not any(source):
            continue
        rect = SpriteRectangle(0, 0, band.width, band.height)
        if reanchor:
            rect, (source,) = plan_sprite_rectangle([source], band.width, band.height)
        rectangles.append(SpriteRectangle(left + band.x * 8 + rect.x, top + band.y * 8 + rect.y,
                                          rect.width, rect.height))
        runs.append(pack(f">{len(source)}I", *source))
    geometry = tuple(rectangles)
    if geometry in options:
        return
    sprites, columns = _scanlines(geometry)
    line_sprites, line_columns = max(sprites, default=0), max(columns, default=0)
    if len(geometry) <= limits[0] and line_sprites <= limits[1] and line_columns <= limits[2]:
        layout = AnimationLayout(name, geometry, sum(len(run) for run in runs) // _TILE_BYTES,
                                 line_sprites, line_columns)
        options[geometry] = _Candidate(layout, tuple(runs), frozenset(runs))


def _add_layouts(options, name, pixels, image_width, bounds, limits, *, fewer_entries=False, reanchor=False):
    entries, line_sprites, line_columns = limits
    if not entries or not line_sprites or not line_columns:
        return
    left, top, _, _ = bounds
    grids = [_native_grid(frame, image_width, bounds) for frame in pixels]
    w, h, _ = grids[0]
    frames = [grid[2] for grid in grids]
    for compact in (False, True) if fewer_entries else (False,):
        try:
            bands, packed = plan_sprite_bands(
                frames, w, h, max_entries=entries,
                max_line_sprites=line_sprites, max_line_columns=40 if reanchor else line_columns,
            )
        except ValueError as exc:
            if "No lossless horizontal-band layout" not in str(exc):
                raise
            return
        variant = f"{name}-fewer-entries" if compact else name
        for poses, words in zip(options, packed, strict=True):
            _add_candidate(poses, variant, bands, words, left, top, limits, reanchor=reanchor)
        entries = len(bands) - 1
        if entries < 1:
            break


def _select_layouts(candidates):
    # Keep a bounded set of clip prefixes with different resident run sets.
    # More than one prefix matters when a later pose can reuse some of its art.
    best = [_Selection(frozenset(), 0, 0, ())]
    for options in candidates:
        prefixes = {}
        for prefix in best:
            for index, choice in enumerate(options):
                resident = prefix.runs | choice.unique_runs
                added = sum(len(run) for run in choice.unique_runs - prefix.runs)
                current = _Selection(resident, prefix.size + added,
                                     prefix.entries + len(choice.runs), prefix.picks + (index,))
                previous = prefixes.get(resident)
                if previous is None or current.score() < previous.score():
                    prefixes[resident] = current
        best = nsmallest(_SEARCH_WIDTH, prefixes.values(), key=_Selection.score)
    return best[0]


def pack_sprite_pages(frames):
    """Encode fixed-footprint 8px-aligned cels without trimming their anchor."""
    frames = tuple(frames)
    if not 2 <= len(frames) <= 65535 or any(
            not isinstance(f, Image) or f.mode != "P" or f.info.get("transparency", 0) != 0
            for f in frames):
        raise ValueError("Expected indexed frames with transparent index zero")
    width, height = frames[0].size
    if not (8 <= width <= 32 and 8 <= height <= 32 and width % 8 == height % 8 == 0):
        raise ValueError("A sprite page must cover one hardware rectangle")
    banks = []
    for frame in frames:
        if frame.size != (width, height):
            raise ValueError("Sprite page dimensions must agree")
        pixels = frame.tobytes()
        if max(pixels) > 15:
            raise ValueError("Sprite page indices must fit 4bpp")
        banks.append(b"".join(_extract_tile_4bpp(pixels, width, x, y)
                              for x in range(width//8) for y in range(height//8)))
    return tuple(banks)


def _trim_outer_column(sprite, patterns):
    # Only a single column can change stride in a column-major run.
    w, h = sprite.width, sprite.height
    if w > 1 and h > 1:
        for col in (0, w - 1):
            tile = sprite.tile + col * h
            end = (tile + h) * _TILE_BYTES
            if not any(patterns[end-_TILE_BYTES:end]):
                edge = replace(sprite, x=sprite.x + col * 8, width=1, height=h-1, tile=tile)
                rest = replace(sprite, x=sprite.x + (8 if not col else 0), width=w-1,
                               tile=sprite.tile + (h if not col else 0))
                return (rest, edge) if col else (edge, rest)
    return (sprite,)


def _share_patterns(compact, limit, reserve_sprites):
    poses, choices, pressures = [], [], []
    for original in compact.poses:
        pose = list(original)
        for sprite in original:
            if len(pose) >= limit:
                break
            parts = _trim_outer_column(sprite, compact.patterns)
            if len(parts) == 1:
                continue
            i = pose.index(sprite)
            trial = pose[:i] + list(parts) + pose[i+1:]
            if max(_scanlines(trial)[0], default=0) + reserve_sprites <= 20:
                pose = trial
        pressure = _scanlines(pose)
        pressures.append(pressure)
        poses.append(tuple(pose))
        choices.append((AnimationLayout("shared-columns", tuple(pose),
                        sum(r.width*r.height for r in pose),
                        *(max(axis, default=0) for axis in pressure), selected=True),))
    if poses != list(compact.poses):
        return _animation_pack(compact.patterns, poses, choices, pressures)
    return None


def pack_representations(frames, *, max_entries, compact_entries, reserve_sprites=0,
                         reserve_columns=0, tile_budget=2048):
    """Two pixel-identical layouts, sharing a single tile address space.

    The primary minimizes pattern use. The second has a tighter SAT cap.
    Reuse whole column-major runs (including subranges) without splitting
    the address range required by a hardware sprite.
    """
    if (any(type(x) is not int for x in (max_entries, compact_entries, tile_budget))
            or not 1 <= compact_entries < max_entries <= 80
            or not 1 <= tile_budget <= _MAX_BANK_TILES):
        raise ValueError("Invalid representation budgets")
    frames = tuple(frames)
    normal, compact = (pack_animation(frames, reserve_total=80-limit,
                       reserve_sprites=reserve_sprites, reserve_columns=reserve_columns)
                       for limit in (max_entries, compact_entries))
    bank = bytearray(normal.patterns)
    poses = []
    offsets = {}
    for pose in compact.poses:
        remapped = []
        for sprite in pose:
            start = sprite.tile * _TILE_BYTES
            length = sprite.width * sprite.height * _TILE_BYTES
            run = compact.patterns[start:start+length]
            if run not in offsets:
                at = bank.find(run)
                while at >= 0 and at % _TILE_BYTES:
                    at = bank.find(run, at+1)
                if at < 0:
                    at = len(bank)
                    bank.extend(run)
                offsets[run] = at // _TILE_BYTES
            remapped.append(replace(sprite, tile=offsets[run]))
        poses.append(tuple(remapped))
    if len(bank) > tile_budget * _TILE_BYTES:
        if len(compact.patterns) <= tile_budget * _TILE_BYTES:
            shared = _share_patterns(compact, max_entries, reserve_sprites)
            if shared:
                return shared, compact
        raise ValueError("Combined sprite layouts exceed the resident tile budget")
    data = bytes(bank)
    return replace(normal, patterns=data), replace(compact, patterns=data, poses=tuple(poses))


def pack_animation(frames, *, reserve_sprites=0, reserve_columns=0, reserve_total=0):
    """Choose native sprite runs for equal-size Pillow P images with index 0 transparent.

    Reserve per-line sprite entries and fetched tile columns and whole-SAT entries
    for gameplay. The returned pressure measures this animation alone over each
    complete sprite fetch rectangle, including any transparent padding.
    """
    reservations = ((reserve_total, 80), (reserve_sprites, 20), (reserve_columns, 40))
    if any(type(amount) is not int or not 0 <= amount <= limit for amount, limit in reservations):
        raise ValueError("Reservations must be integers within H40 hardware limits")
    frames = tuple(frames)
    if not frames or any(not isinstance(frame, Image) or frame.mode != "P" for frame in frames):
        raise ValueError("Expected at least one indexed Pillow P frame")
    width, height = frames[0].size
    if not (1 <= width <= 512 and 1 <= height <= 512) or any(frame.size != (width, height) for frame in frames):
        raise ValueError("Expected equal frame dimensions in 1..512 pixels per axis")
    pixels = [frame.tobytes() for frame in frames]
    if any(max(frame) > 15 for frame in pixels):
        raise ValueError("Genesis animation indices must be in 0..15")

    limits = tuple(limit - amount for amount, limit in reservations)
    bounds = [_ink_bounds(frame, width, height) for frame in pixels]
    options = [{} for _ in frames]
    for index, rect in enumerate(bounds):
        if rect is None:
            _add_candidate(options[index], "transparent", (), (), 0, 0, limits)
            continue
        left, top, right, bottom = rect
        aligned = (left & ~7, top & ~7, right, bottom)
        for name, grid in (("tight", rect), ("tile-grid", aligned)):
            if name == "tile-grid" and grid == rect:
                continue
            _add_layouts([options[index]], name, [pixels[index]], width, grid, limits, fewer_entries=True)
        # Independently trim a sparse cover to fit a reserved line budget.
        # Each trimmed rectangle stays inside its original nonoverlapping band.
        _add_layouts([options[index]], "reanchored", [pixels[index]], width, rect, limits,
                     fewer_entries=True, reanchor=True)

    nonempty = [rect for rect in bounds if rect is not None]
    if len(nonempty) > 1:
        shared = (min(rect[0] for rect in nonempty), min(rect[1] for rect in nonempty),
                  max(rect[2] for rect in nonempty), max(rect[3] for rect in nonempty))
        _add_layouts(options, "shared", pixels, width, shared, limits)

    for index, pose in enumerate(options):
        if not pose:
            raise ValueError(f"No lossless layout for pose {index} within the available H40 budget")
    candidates = [tuple(pose.values()) for pose in options]
    winner = _select_layouts(candidates)
    if winner.size > _MAX_BANK_TILES * _TILE_BYTES:
        raise ValueError("Animation pattern bank exceeds the 2,048 Mega Drive VRAM patterns")

    patterns = bytearray()
    run_tiles = {}
    poses = []
    choices = []
    pressures = []
    for index, selection in enumerate(winner.picks):
        choice = candidates[index][selection]
        pose = []
        for rect, run in zip(choice.layout.rectangles, choice.runs, strict=True):
            if run not in run_tiles:
                run_tiles[run] = len(patterns) // _TILE_BYTES
                patterns.extend(run)
            pose.append(AnimationSprite(rect.x, rect.y, rect.width, rect.height, run_tiles[run]))
        poses.append(tuple(pose))
        choices.append(tuple(replace(candidate.layout, selected=idx == selection)
                             for idx, candidate in enumerate(candidates[index])))
        pressures.append(_scanlines(pose))

    return _animation_pack(patterns, poses, choices, pressures)


def _animation_pack(patterns, poses, choices, pressures):
    sprite_peak, column_peak = (
        max((max(pose[axis], default=0) for pose in pressures), default=0) for axis in (0, 1)
    )
    sprite_lines, column_lines = (
        tuple((i, y) for i, pose in enumerate(pressures)
              for y, amount in enumerate(pose[axis]) if amount == peak and peak > 0)
        for axis, peak in ((0, sprite_peak), (1, column_peak))
    )
    return AnimationPack(bytes(patterns), tuple(poses), max(map(len, poses)), sprite_peak, column_peak,
                         sprite_lines, column_lines, tuple(choices))


@dataclass(frozen=True)
class PlaneAnimation:
    """Relative name words. Static slots precede one relocatable page."""
    width_tiles: int
    height_tiles: int
    resident: bytes
    banks: tuple[bytes, ...]
    bank_ids: tuple[int, ...]
    page_tiles: int
    initial: tuple[int, ...]
    spans: tuple[tuple[int, int], ...]  # row-major first cell and count
    patches: tuple[tuple[int, ...], ...]


def pack_plane_animation(frames, width, height, *, tile_budget=2048):
    """Compile equal-size unpacked index buffers, one byte per pixel.

    The caller supplies one shared 16-colour palette. Unlike SAT packing,
    plane cells can reuse individual flipped patterns. A map patch always
    describes the whole changing region, so seeking needs no predecessor.
    """
    from .genesis_export import find_tile_match

    if (any(type(n) is not int for n in (width, height, tile_budget)) or
            not 8 <= width <= 512 or not 8 <= height <= 512 or
            width % 8 or height % 8 or not 1 <= tile_budget <= 2048):
        raise ValueError("Use whole 8px tiles up to 512px per axis and 1..2048 slots")
    cols, rows = width // 8, height // 8
    tiles, lookup, poses, used = [], {}, [], []
    for pixels in frames:
        if (not isinstance(pixels, bytes) or len(pixels) != width * height or
                max(pixels) > 15 or len(poses) >= 65535):
            raise ValueError("Expected 1..65535 equally sized byte frames with indices 0..15")
        pose = []
        for y in range(rows):
            for x in range(cols):
                raw = _extract_tile_4bpp(pixels, width, x, y)
                match = find_tile_match(raw, tiles, lookup)
                if match is None:
                    lookup[raw] = len(tiles)
                    pose.append((len(tiles), 0))
                    tiles.append(raw)
                else:
                    pose.append((match.index, match.h_flip * 0x800 | match.v_flip * 0x1000))
        poses.append(pose)
        used.append({index for index, _ in pose})
    if not poses:
        raise ValueError("Empty plane animation")

    common = set.intersection(*used)
    page = max(len(ids) - len(common) for ids in used)
    # Some clips only rearrange a small vocabulary. Avoid reserving
    # two pages when the entire vocabulary actually costs less VRAM.
    if len(tiles) < len(common) + 2 * page:
        common, page = set(range(len(tiles))), 0
    required = len(common) + 2 * page
    if required > tile_budget:
        raise ValueError(f"Plane animation needs {required} slots ({len(common)} fixed + 2 x {page})")
    pinned = {index: slot for slot, index in enumerate(sorted(common))}
    resident = b"".join(tiles[i] for i in pinned)
    spans = []
    for cell, first in enumerate(poses[0]):
        if all(pose[cell] == first for pose in poses[1:]):
            continue
        if cell % cols and spans and sum(spans[-1]) == cell:
            spans[-1] = (spans[-1][0], spans[-1][1] + 1)
        else:
            spans.append((cell, 1))

    banks, bank_ids, patches = {}, [], []
    for pose, ids in zip(poses, used):
        dynamic = sorted(ids - common)
        bank = b"".join(tiles[i] for i in dynamic)
        bank_ids.append(banks.setdefault(bank, len(banks)))
        slots = dict(pinned)
        slots.update((index, len(common) + i) for i, index in enumerate(dynamic))
        words = tuple(flags | slots[index] for index, flags in pose)
        if not patches:
            initial = words
        patches.append(tuple(word for start, count in spans for word in words[start:start+count]))
    return PlaneAnimation(cols, rows, resident, tuple(banks), tuple(bank_ids),
                          page, initial, tuple(spans), tuple(patches))

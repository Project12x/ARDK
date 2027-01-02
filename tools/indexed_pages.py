"""Pack true-colour cels into indexed texture pages with exact palettes.

For hardware that samples 8-bit textures through one palette per page. Cels
keep their colours bit for bit. A page closes when its colours run out, not
when a quantiser would start to merge them. Offline and deterministic."""
from typing import NamedTuple

import numpy as np


class Page(NamedTuple):
    group: object
    colors: tuple       # entry 0 is transparent and always 0
    pixels: np.ndarray  # uint8, full page width


class Spot(NamedTuple):
    page: int
    x: int
    y: int


def pack_pages(images, *, size, colors=256, groups=None, row_align=1):
    """Return pages and one placement per unsigned 2D image, in input order.

    Colour 0 means transparent. Images only share a page with their own group,
    so a caller can load groups separately. Page heights round up to row_align.
    """
    width, height = size
    if not 2 <= colors <= 256 or row_align < 1 or height % row_align:
        raise ValueError("expected 2 to 256 colours and a height that is a multiple of row_align")
    groups = [None] * len(images) if groups is None else list(groups)
    if len(groups) != len(images):
        raise ValueError("expected one group per image")
    inks = []
    for n, image in enumerate(images):
        if image.ndim != 2 or image.dtype.kind != "u" or not all(image.shape):
            raise TypeError(f"image {n}: expected a nonempty 2D unsigned array")
        if image.shape[0] > height or image.shape[1] > width:
            raise ValueError(f"image {n}: {image.shape} exceeds the page")
        inks.append(frozenset(np.unique(image).tolist()) - {0})
        if len(inks[-1]) > colors - 1:
            raise ValueError(f"image {n}: needs {len(inks[-1])} colours")

    filling, spots = [], [None] * len(images)
    # Tall cels first keeps shelves full. Ties keep the caller's order.
    for n in sorted(range(len(images)), key=lambda n: (-images[n].shape[0], -images[n].shape[1])):
        h, w = images[n].shape
        for number, page in enumerate(filling):
            if page["group"] != groups[n] or len(page["ink"] | inks[n]) > colors - 1:
                continue
            shelf = next((s for s in page["shelves"] if s[1] + w <= width and h <= s[2]), None)
            if shelf is None and page["used"] + h <= height:
                shelf = [page["used"], 0, h]
                page["shelves"].append(shelf)
                page["used"] += h
            if shelf:
                break
        else:
            number, shelf = len(filling), [0, 0, h]
            page = dict(group=groups[n], ink=set(), shelves=[shelf], used=h)
            filling.append(page)
        page["ink"] |= inks[n]
        spots[n] = Spot(number, shelf[1], shelf[0])
        shelf[1] += w

    pages = []
    for page in filling:
        rows = -(-page["used"] // row_align) * row_align
        pages.append(Page(page["group"], (0, *sorted(page["ink"])), np.zeros((rows, width), "u1")))
    for image, spot in zip(images, spots):
        page = pages[spot.page]
        h, w = image.shape
        page.pixels[spot.y:spot.y + h, spot.x:spot.x + w] = np.searchsorted(
            np.array(page.colors, image.dtype), image)
    return pages, spots

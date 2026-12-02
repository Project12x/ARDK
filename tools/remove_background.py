#!/usr/bin/env python3
"""
Background Removal for NES Sprite Extraction

NES sprites:
- Index 0 is ALWAYS transparent
- Only 3 actual colors available (indices 1, 2, 3)
- Need to identify and remove background before conversion

Methods:
1. Chroma key (remove specific color like green/magenta)
2. Edge detection (find sprite bounds, make outside transparent)
3. Brightness threshold (make dark pixels transparent)
"""

import sys
from PIL import Image
import argparse

def remove_background_chroma(img, chroma_color=(0, 0, 0), tolerance=30):
    """
    Remove background by chroma key (color matching)

    Args:
        img: PIL Image (RGB)
        chroma_color: RGB tuple of background color to remove
        tolerance: How close colors need to be to match (0-255)
    """
    if img.mode != 'RGBA':
        img = img.convert('RGBA')

    pixels = img.load()
    width, height = img.size

    removed_count = 0
    for y in range(height):
        for x in range(width):
            r, g, b, a = pixels[x, y]

            # Check if pixel is close to chroma color
            cr, cg, cb = chroma_color
            diff = abs(r - cr) + abs(g - cg) + abs(b - cb)

            if diff <= tolerance:
                pixels[x, y] = (0, 0, 0, 0)  # Make transparent
                removed_count += 1

    print(f"  Removed {removed_count}/{width*height} pixels ({100*removed_count/(width*height):.1f}%)")
    return img

def remove_background_brightness(img, threshold=50):
    """
    Remove dark pixels (assume dark = background)

    Good for sprites on black/dark backgrounds
    """
    if img.mode != 'RGBA':
        img = img.convert('RGBA')

    pixels = img.load()
    width, height = img.size

    removed_count = 0
    for y in range(height):
        for x in range(width):
            r, g, b, a = pixels[x, y]
            brightness = (r + g + b) / 3

            if brightness <= threshold:
                pixels[x, y] = (0, 0, 0, 0)  # Make transparent
                removed_count += 1

    print(f"  Removed {removed_count}/{width*height} pixels ({100*removed_count/(width*height):.1f}%)")
    return img

def remove_background_edges(img, margin=2):
    """
    Flood-fill from edges to remove background

    Assumes:
    - Background connects to image edges
    - Sprites are in the center, not touching edges
    """
    if img.mode != 'RGBA':
        img = img.convert('RGBA')

    pixels = img.load()
    width, height = img.size

    # Get edge color (sample from corners)
    edge_color = pixels[0, 0][:3]  # Top-left corner
    print(f"  Edge color: RGB{edge_color}")

    # Flood fill from all edges
    to_check = set()

    # Add all edge pixels
    for x in range(width):
        to_check.add((x, 0))  # Top edge
        to_check.add((x, height-1))  # Bottom edge
    for y in range(height):
        to_check.add((0, y))  # Left edge
        to_check.add((width-1, y))  # Right edge

    visited = set()
    removed_count = 0
    tolerance = 40

    while to_check:
        x, y = to_check.pop()

        if (x, y) in visited:
            continue
        if x < 0 or x >= width or y < 0 or y >= height:
            continue

        visited.add((x, y))

        r, g, b, a = pixels[x, y]
        er, eg, eb = edge_color

        # Check if similar to edge color
        diff = abs(r - er) + abs(g - eg) + abs(b - eb)

        if diff <= tolerance:
            pixels[x, y] = (0, 0, 0, 0)  # Make transparent
            removed_count += 1

            # Check neighbors
            to_check.add((x+1, y))
            to_check.add((x-1, y))
            to_check.add((x, y+1))
            to_check.add((x, y-1))

    print(f"  Removed {removed_count}/{width*height} pixels ({100*removed_count/(width*height):.1f}%)")
    return img

def remove_indexed_matte(sheet, frame_width, frame_height, matte):
    """Clear only the exterior matte of each hardware sprite frame."""
    if sheet.mode != "P" or not 1 <= matte <= 255:
        raise ValueError("Use an indexed sheet and a nonzero matte index")
    if (frame_width <= 0 or frame_height <= 0 or sheet.width % frame_width
            or sheet.height % frame_height):
        raise ValueError("Frame dimensions must divide the sheet exactly")

    result = sheet.copy()
    source = sheet.load()
    output = result.load()
    for top in range(0, sheet.height, frame_height):
        for left in range(0, sheet.width, frame_width):
            right, bottom = left + frame_width - 1, top + frame_height - 1
            pending = [(x, y) for x in range(left, right + 1) for y in (top, bottom)]
            pending.extend((x, y) for x in (left, right) for y in range(top, bottom + 1))
            seen = set()
            while pending:
                x, y = pending.pop()
                if (x, y) in seen:
                    continue
                seen.add((x, y))
                if source[x, y] not in (0, matte):
                    continue
                outline = False
                for nx, ny in ((x-1, y), (x+1, y), (x, y-1), (x, y+1)):
                    if left <= nx <= right and top <= ny <= bottom:
                        if source[nx, ny] in (0, matte):
                            pending.append((nx, ny))
                        else:
                            outline = True
                if not outline:
                    output[x, y] = 0
    return result


def main():
    parser = argparse.ArgumentParser(description='Remove background from sprite images')
    parser.add_argument('input', help='Input PNG file')
    parser.add_argument('output', help='Output PNG file (with alpha)')
    parser.add_argument('--method', choices=['chroma', 'brightness', 'edges', 'indexed-matte'], default='edges',
                       help='Background removal method')
    parser.add_argument('--threshold', type=int, default=50,
                       help='Brightness threshold (for brightness method)')
    parser.add_argument('--tolerance', type=int, default=30,
                       help='Color tolerance (for chroma method)')

    parser.add_argument('--frame-size', type=int, nargs=2, metavar=('WIDTH', 'HEIGHT'))
    parser.add_argument('--matte-index', type=int)
    args = parser.parse_args()

    print(f"[REMOVING BACKGROUND] {args.input}")
    print(f"  Method: {args.method}")

    img = Image.open(args.input)
    print(f"  Original: {img.size[0]}x{img.size[1]} ({img.mode})")

    if args.method == 'indexed-matte':
        if args.frame_size is None or args.matte_index is None:
            parser.error('indexed-matte requires --frame-size and --matte-index')
        try:
            img_clean = remove_indexed_matte(img, *args.frame_size, args.matte_index)
        except ValueError as error:
            parser.error(str(error))
    elif args.method == 'chroma':
        # Remove black background by default
        img_clean = remove_background_chroma(img, chroma_color=(0, 0, 0), tolerance=args.tolerance)
    elif args.method == 'brightness':
        img_clean = remove_background_brightness(img, threshold=args.threshold)
    elif args.method == 'edges':
        img_clean = remove_background_edges(img)

    img_clean.save(args.output, 'PNG')
    print(f"  [OK] Saved: {args.output}")

if __name__ == '__main__':
    main()

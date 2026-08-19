"""
Cross-Platform Palette Converter (Phase 2.0.4)

Converts palettes between platform-specific formats while preserving visual intent.
Supports Genesis (9-bit BGR), SNES (15-bit BGR), NES (fixed 64-color),
C64 (fixed 16-color VIC-II), Game Boy, and standard RGB.

Usage:
    from pipeline.palette_converter import PaletteConverter, PaletteFormat

    converter = PaletteConverter()

    # Convert RGB colors to Genesis format
    genesis_pal = converter.convert(rgb_colors, PaletteFormat.RGB_24BIT, PaletteFormat.GENESIS_9BIT)

    # Export as Genesis CRAM data
    cram_bytes = converter.export_genesis_cram(genesis_pal)

    # Generate C header
    header = converter.export_c_header(genesis_pal, "player", PaletteFormat.GENESIS_9BIT)
"""

from enum import Enum
from dataclasses import dataclass
from typing import List, Tuple, Optional, Dict
from datetime import datetime
from pathlib import Path
import math


# =============================================================================
# PALETTE FORMAT DEFINITIONS
# =============================================================================

class PaletteFormat(Enum):
    """Supported palette formats for retro platforms."""
    GENESIS_9BIT = "genesis"    # 3-3-3 BGR (512 colors total)
    NES_6BIT = "nes"            # Fixed 64-color palette (2-2-2 emphasis)
    SNES_15BIT = "snes"         # 5-5-5 BGR (32768 colors)
    C64_4BIT = "c64"            # Fixed 16-color VIC-II palette
    GAMEBOY_2BIT = "gameboy"    # 4 shades of green/gray
    RGB_24BIT = "rgb"           # Standard 8-8-8 RGB


@dataclass
class PaletteInfo:
    """Information about a converted palette."""
    format: PaletteFormat
    colors: List[Tuple[int, int, int]]  # RGB tuples
    raw_values: List[int]               # Platform-specific values
    color_count: int

    @property
    def bytes_per_color(self) -> int:
        """Bytes per color entry for this format."""
        return {
            PaletteFormat.GENESIS_9BIT: 2,
            PaletteFormat.NES_6BIT: 1,
            PaletteFormat.SNES_15BIT: 2,
            PaletteFormat.C64_4BIT: 1,
            PaletteFormat.GAMEBOY_2BIT: 1,
            PaletteFormat.RGB_24BIT: 3,
        }.get(self.format, 2)


# =============================================================================
# NES PALETTE (Fixed 64 colors)
# =============================================================================

# NES PPU palette - 64 fixed colors (values are approximate RGB)
# Based on the 2C02 PPU color output
NES_PALETTE = [
    # Row 0 (0x00-0x0F)
    (84, 84, 84),    # 0x00 - Dark gray
    (0, 30, 116),    # 0x01 - Dark blue
    (8, 16, 144),    # 0x02 - Blue-violet
    (48, 0, 136),    # 0x03 - Violet
    (68, 0, 100),    # 0x04 - Purple
    (92, 0, 48),     # 0x05 - Dark magenta
    (84, 4, 0),      # 0x06 - Dark red
    (60, 24, 0),     # 0x07 - Brown
    (32, 42, 0),     # 0x08 - Olive
    (8, 58, 0),      # 0x09 - Dark green
    (0, 64, 0),      # 0x0A - Green
    (0, 60, 0),      # 0x0B - Dark cyan-green
    (0, 50, 60),     # 0x0C - Dark cyan
    (0, 0, 0),       # 0x0D - Black
    (0, 0, 0),       # 0x0E - Black (mirror)
    (0, 0, 0),       # 0x0F - Black (mirror)

    # Row 1 (0x10-0x1F)
    (152, 150, 152), # 0x10 - Light gray
    (8, 76, 196),    # 0x11 - Medium blue
    (48, 50, 236),   # 0x12 - Blue
    (92, 30, 228),   # 0x13 - Blue-violet
    (136, 20, 176),  # 0x14 - Violet
    (160, 20, 100),  # 0x15 - Magenta
    (152, 34, 32),   # 0x16 - Red
    (120, 60, 0),    # 0x17 - Orange
    (84, 90, 0),     # 0x18 - Yellow-green
    (40, 114, 0),    # 0x19 - Green
    (8, 124, 0),     # 0x1A - Green
    (0, 118, 40),    # 0x1B - Cyan-green
    (0, 102, 120),   # 0x1C - Cyan
    (0, 0, 0),       # 0x1D - Black
    (0, 0, 0),       # 0x1E - Black (mirror)
    (0, 0, 0),       # 0x1F - Black (mirror)

    # Row 2 (0x20-0x2F)
    (236, 238, 236), # 0x20 - White
    (76, 154, 236),  # 0x21 - Light blue
    (120, 124, 236), # 0x22 - Periwinkle
    (176, 98, 236),  # 0x23 - Light violet
    (228, 84, 236),  # 0x24 - Pink-violet
    (236, 88, 180),  # 0x25 - Pink
    (236, 106, 100), # 0x26 - Light red
    (212, 136, 32),  # 0x27 - Orange
    (160, 170, 0),   # 0x28 - Yellow
    (116, 196, 0),   # 0x29 - Yellow-green
    (76, 208, 32),   # 0x2A - Light green
    (56, 204, 108),  # 0x2B - Cyan-green
    (56, 180, 204),  # 0x2C - Light cyan
    (60, 60, 60),    # 0x2D - Dark gray
    (0, 0, 0),       # 0x2E - Black (mirror)
    (0, 0, 0),       # 0x2F - Black (mirror)

    # Row 3 (0x30-0x3F)
    (236, 238, 236), # 0x30 - White
    (168, 204, 236), # 0x31 - Pale blue
    (188, 188, 236), # 0x32 - Pale periwinkle
    (212, 178, 236), # 0x33 - Pale violet
    (236, 174, 236), # 0x34 - Pale pink
    (236, 174, 212), # 0x35 - Pale magenta
    (236, 180, 176), # 0x36 - Pale red
    (228, 196, 144), # 0x37 - Pale orange
    (204, 210, 120), # 0x38 - Pale yellow
    (180, 222, 120), # 0x39 - Pale yellow-green
    (168, 226, 144), # 0x3A - Pale green
    (152, 226, 180), # 0x3B - Pale cyan-green
    (160, 214, 228), # 0x3C - Pale cyan
    (160, 162, 160), # 0x3D - Medium gray
    (0, 0, 0),       # 0x3E - Black (mirror)
    (0, 0, 0),       # 0x3F - Black (mirror)
]


# =============================================================================
# C64 PALETTES (Fixed 16 VIC-II color indices)
# =============================================================================

# VICE 3.10's shipped Colodore (PAL) palette. VIC-II colors are analog and do
# not have a single exact RGB representation, so the conversion target is named
# and pinned rather than described as universal hardware RGB.
C64_PALETTE_COLODORE = [
    (0x00, 0x00, 0x00),  # 0: Black
    (0xFF, 0xFF, 0xFF),  # 1: White
    (0x96, 0x28, 0x2E),  # 2: Red
    (0x5B, 0xD6, 0xCE),  # 3: Cyan
    (0x9F, 0x2D, 0xAD),  # 4: Purple
    (0x41, 0xB9, 0x36),  # 5: Green
    (0x27, 0x24, 0xC4),  # 6: Blue
    (0xEF, 0xF3, 0x47),  # 7: Yellow
    (0x9F, 0x48, 0x15),  # 8: Orange
    (0x5E, 0x35, 0x00),  # 9: Brown
    (0xDA, 0x5F, 0x66),  # A: Light red
    (0x47, 0x47, 0x47),  # B: Dark gray
    (0x78, 0x78, 0x78),  # C: Medium gray
    (0x91, 0xFF, 0x84),  # D: Light green
    (0x68, 0x64, 0xFF),  # E: Light blue
    (0xAE, 0xAE, 0xAE),  # F: Light gray
]

# Original VICE palette, also shipped with VICE 3.10. Callers can select it or
# load any 16-entry .vpl file with load_vice_palette().
C64_PALETTE_VICE = [
    (0x00, 0x00, 0x00), (0xFD, 0xFE, 0xFC), (0xBE, 0x1A, 0x24), (0x30, 0xE6, 0xC6),
    (0xB4, 0x1A, 0xE2), (0x1F, 0xD2, 0x1E), (0x21, 0x1B, 0xAE), (0xDF, 0xF6, 0x0A),
    (0xB8, 0x41, 0x04), (0x6A, 0x33, 0x04), (0xFE, 0x4A, 0x57), (0x42, 0x45, 0x40),
    (0x70, 0x74, 0x6F), (0x59, 0xFE, 0x59), (0x5F, 0x53, 0xFE), (0xA4, 0xA7, 0xA2),
]

C64_PALETTE = C64_PALETTE_COLODORE


def load_vice_palette(path: str) -> List[Tuple[int, int, int]]:
    """Load a 16-color VICE .vpl palette file."""
    colors: List[Tuple[int, int, int]] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        fields = stripped.split()
        if len(fields) < 3:
            continue
        try:
            colors.append(tuple(int(field, 16) for field in fields[:3]))
        except ValueError as exc:
            raise ValueError(f"Invalid VICE palette line: {line!r}") from exc

    if len(colors) != 16:
        raise ValueError(f"VICE palette must contain exactly 16 colors, found {len(colors)}")
    return colors


# =============================================================================
# GAMEBOY PALETTE (4 shades)
# =============================================================================

# Classic GameBoy green shades (DMG)
GAMEBOY_PALETTE_GREEN = [
    (155, 188, 15),   # Lightest (white)
    (139, 172, 15),   # Light
    (48, 98, 48),     # Dark
    (15, 56, 15),     # Darkest (black)
]

# GameBoy grayscale (for emulators/GBP)
GAMEBOY_PALETTE_GRAY = [
    (255, 255, 255),  # White
    (170, 170, 170),  # Light gray
    (85, 85, 85),     # Dark gray
    (0, 0, 0),        # Black
]


# =============================================================================
# COLOR SPACE CONVERSION UTILITIES
# =============================================================================

def rgb_to_lab(r: int, g: int, b: int) -> Tuple[float, float, float]:
    """
    Convert RGB to CIE LAB color space for perceptual color distance.

    LAB is device-independent and better represents human color perception.
    """
    # Normalize RGB to 0-1
    r_lin = r / 255.0
    g_lin = g / 255.0
    b_lin = b / 255.0

    # Convert to linear RGB (remove gamma)
    def linearize(c):
        if c > 0.04045:
            return ((c + 0.055) / 1.055) ** 2.4
        return c / 12.92

    r_lin = linearize(r_lin)
    g_lin = linearize(g_lin)
    b_lin = linearize(b_lin)

    # Convert to XYZ (D65 illuminant)
    x = r_lin * 0.4124564 + g_lin * 0.3575761 + b_lin * 0.1804375
    y = r_lin * 0.2126729 + g_lin * 0.7151522 + b_lin * 0.0721750
    z = r_lin * 0.0193339 + g_lin * 0.1191920 + b_lin * 0.9503041

    # Normalize for D65 white point
    x /= 0.95047
    y /= 1.00000
    z /= 1.08883

    # Convert to LAB
    def f(t):
        if t > 0.008856:
            return t ** (1/3)
        return (7.787 * t) + (16/116)

    l = (116 * f(y)) - 16
    a = 500 * (f(x) - f(y))
    b_val = 200 * (f(y) - f(z))

    return (l, a, b_val)


def color_distance_lab(c1: Tuple[int, int, int], c2: Tuple[int, int, int]) -> float:
    """
    Calculate perceptual color distance using CIE LAB Delta E.

    Lower values = more similar colors.
    """
    lab1 = rgb_to_lab(*c1)
    lab2 = rgb_to_lab(*c2)

    dl = lab1[0] - lab2[0]
    da = lab1[1] - lab2[1]
    db = lab1[2] - lab2[2]

    return math.sqrt(dl*dl + da*da + db*db)


def color_distance_rgb(c1: Tuple[int, int, int], c2: Tuple[int, int, int]) -> float:
    """Simple Euclidean distance in RGB space (faster but less accurate)."""
    dr = c1[0] - c2[0]
    dg = c1[1] - c2[1]
    db = c1[2] - c2[2]
    return math.sqrt(dr*dr + dg*dg + db*db)


# =============================================================================
# PALETTE CONVERTER CLASS
# =============================================================================

class PaletteConverter:
    """
    Cross-platform palette converter.

    Converts between RGB, Genesis 9-bit, SNES 15-bit, NES fixed palette,
    C64 fixed palette, and GameBoy 2-bit formats.
    """

    def __init__(self, use_perceptual: bool = True,
                 c64_palette: Optional[List[Tuple[int, int, int]]] = None):
        """
        Initialize converter.

        Args:
            use_perceptual: Use LAB color space for matching (slower but better)
            c64_palette: Optional 16-entry RGB palette, such as a loaded VICE .vpl
        """
        self.use_perceptual = use_perceptual
        self._distance_func = color_distance_lab if use_perceptual else color_distance_rgb
        self.c64_palette = list(c64_palette or C64_PALETTE)
        if len(self.c64_palette) != 16:
            raise ValueError("C64 palette must contain exactly 16 colors")
        if any(len(color) != 3 or any(channel < 0 or channel > 255 for channel in color)
               for color in self.c64_palette):
            raise ValueError("C64 palette colors must be RGB triples in the range 0-255")

    # =========================================================================
    # MAIN CONVERSION API
    # =========================================================================

    def convert(self, colors: List[Tuple[int, int, int]],
                source: PaletteFormat,
                target: PaletteFormat) -> List[Tuple[int, int, int]]:
        """
        Convert palette between formats.

        Args:
            colors: List of RGB tuples (0-255 per channel)
            source: Source format (for documentation, assumed RGB internally)
            target: Target format

        Returns:
            List of RGB tuples converted to target format's color space
        """
        if target == PaletteFormat.RGB_24BIT:
            return colors  # No conversion needed

        if target == PaletteFormat.GENESIS_9BIT:
            return [self._rgb_to_genesis(c) for c in colors]

        if target == PaletteFormat.SNES_15BIT:
            return [self._rgb_to_snes(c) for c in colors]

        if target == PaletteFormat.NES_6BIT:
            return [self._rgb_to_nes(c) for c in colors]

        if target == PaletteFormat.C64_4BIT:
            return [self._rgb_to_c64(c) for c in colors]

        if target == PaletteFormat.GAMEBOY_2BIT:
            return [self._rgb_to_gameboy(c) for c in colors]

        raise ValueError(f"Unsupported target format: {target}")

    def convert_to_raw(self, colors: List[Tuple[int, int, int]],
                       target: PaletteFormat) -> List[int]:
        """
        Convert RGB colors to raw platform-specific values.

        Args:
            colors: List of RGB tuples
            target: Target format

        Returns:
            List of platform-specific integer values
        """
        if target == PaletteFormat.GENESIS_9BIT:
            return [self._rgb_to_genesis_raw(c) for c in colors]

        if target == PaletteFormat.SNES_15BIT:
            return [self._rgb_to_snes_raw(c) for c in colors]

        if target == PaletteFormat.NES_6BIT:
            return [self._find_nearest_nes(c) for c in colors]

        if target == PaletteFormat.C64_4BIT:
            return [self._find_nearest_c64(c) for c in colors]

        if target == PaletteFormat.GAMEBOY_2BIT:
            return [self._rgb_to_gameboy_index(c) for c in colors]

        if target == PaletteFormat.RGB_24BIT:
            return [(c[0] << 16) | (c[1] << 8) | c[2] for c in colors]

        raise ValueError(f"Unsupported target format: {target}")

    def decode_raw(self, values: List[int], source: PaletteFormat) -> List[Tuple[int, int, int]]:
        """Decode platform-native palette values into RGB tuples."""
        if source == PaletteFormat.GENESIS_9BIT:
            return [self.genesis_raw_to_rgb(value) for value in values]
        if source == PaletteFormat.SNES_15BIT:
            return [self.snes_raw_to_rgb(value) for value in values]
        if source == PaletteFormat.NES_6BIT:
            return [NES_PALETTE[value & 0x3F] for value in values]
        if source == PaletteFormat.C64_4BIT:
            return [self.c64_raw_to_rgb(value) for value in values]
        if source == PaletteFormat.GAMEBOY_2BIT:
            return [GAMEBOY_PALETTE_GRAY[value & 0x03] for value in values]
        if source == PaletteFormat.RGB_24BIT:
            return [((value >> 16) & 0xFF, (value >> 8) & 0xFF, value & 0xFF)
                    for value in values]
        raise ValueError(f"Unsupported source format: {source}")

    def convert_raw(self, values: List[int], source: PaletteFormat,
                    target: PaletteFormat) -> List[int]:
        """Convert platform-native palette values directly to another format."""
        return self.convert_to_raw(self.decode_raw(values, source), target)

    # =========================================================================
    # GENESIS (9-bit BGR)
    # =========================================================================

    def _rgb_to_genesis(self, rgb: Tuple[int, int, int]) -> Tuple[int, int, int]:
        """
        Convert RGB to Genesis color space (quantized to 3-3-3).

        Genesis uses 9-bit BGR: 3 bits per channel (8 levels: 0, 36, 73, 109, 146, 182, 219, 255)
        """
        from .color_grid import quantize_channel

        r = quantize_channel(rgb[0], 3)
        g = quantize_channel(rgb[1], 3)
        b = quantize_channel(rgb[2], 3)

        return (r, g, b)

    def _rgb_to_genesis_raw(self, rgb: Tuple[int, int, int]) -> int:
        """
        Convert RGB to Genesis CRAM format (16-bit word).

        Format: 0000BBB0GGG0RRR0
        - Bits 1-3: Red (0-7)
        - Bits 5-7: Green (0-7)
        - Bits 9-11: Blue (0-7)
        """
        from .color_grid import channel_levels, quantize_channel

        levels = channel_levels(3)  # 3 bits
        r = levels.index(quantize_channel(rgb[0], 3))
        g = levels.index(quantize_channel(rgb[1], 3))
        b = levels.index(quantize_channel(rgb[2], 3))

        return (r << 1) | (g << 5) | (b << 9)

    def genesis_raw_to_rgb(self, cram_value: int) -> Tuple[int, int, int]:
        """Convert Genesis CRAM value back to RGB."""
        from .color_grid import channel_levels

        levels = channel_levels(3)
        r = levels[(cram_value >> 1) & 0x07]
        g = levels[(cram_value >> 5) & 0x07]
        b = levels[(cram_value >> 9) & 0x07]
        return (r, g, b)

    # =========================================================================
    # SNES (15-bit BGR)
    # =========================================================================

    def _rgb_to_snes(self, rgb: Tuple[int, int, int]) -> Tuple[int, int, int]:
        """
        Convert RGB to SNES color space (quantized to 5-5-5).

        SNES uses 15-bit BGR: 5 bits per channel (32 levels)
        """
        from .color_grid import quantize_channel

        r = quantize_channel(rgb[0], 5)
        g = quantize_channel(rgb[1], 5)
        b = quantize_channel(rgb[2], 5)

        return (r, g, b)

    def _rgb_to_snes_raw(self, rgb: Tuple[int, int, int]) -> int:
        """
        Convert RGB to SNES CGRAM format (16-bit word).

        Format: 0BBBBBGGGGGRRRRR
        - Bits 0-4: Red (0-31)
        - Bits 5-9: Green (0-31)
        - Bits 10-14: Blue (0-31)
        """
        from .color_grid import channel_levels, quantize_channel

        levels = channel_levels(5)  # 5 bits
        r = levels.index(quantize_channel(rgb[0], 5))
        g = levels.index(quantize_channel(rgb[1], 5))
        b = levels.index(quantize_channel(rgb[2], 5))

        return r | (g << 5) | (b << 10)

    def snes_raw_to_rgb(self, cgram_value: int) -> Tuple[int, int, int]:
        """Convert SNES CGRAM value back to RGB."""
        from .color_grid import channel_levels

        levels = channel_levels(5)
        r = levels[cgram_value & 0x1F]
        g = levels[(cgram_value >> 5) & 0x1F]
        b = levels[(cgram_value >> 10) & 0x1F]
        return (r, g, b)

    # =========================================================================
    # NES (Fixed 64-color palette)
    # =========================================================================

    def _rgb_to_nes(self, rgb: Tuple[int, int, int]) -> Tuple[int, int, int]:
        """Find nearest NES palette color and return its RGB value."""
        idx = self._find_nearest_nes(rgb)
        return NES_PALETTE[idx]

    def _find_nearest_nes(self, rgb: Tuple[int, int, int]) -> int:
        """
        Find nearest NES palette entry for an RGB color.

        Uses perceptual color distance (LAB) if enabled.

        Returns:
            NES palette index (0-63)
        """
        best_idx = 0
        best_dist = float('inf')

        for idx, nes_color in enumerate(NES_PALETTE):
            dist = self._distance_func(rgb, nes_color)
            if dist < best_dist:
                best_dist = dist
                best_idx = idx

        return best_idx

    def find_nearest_nes(self, rgb: Tuple[int, int, int]) -> int:
        """Public API for finding nearest NES palette index."""
        return self._find_nearest_nes(rgb)

    # =========================================================================
    # C64 (Fixed 16-color VIC-II palette)
    # =========================================================================

    def _rgb_to_c64(self, rgb: Tuple[int, int, int]) -> Tuple[int, int, int]:
        """Find the nearest configured C64 color and return its RGB value."""
        return self.c64_palette[self._find_nearest_c64(rgb)]

    def _find_nearest_c64(self, rgb: Tuple[int, int, int]) -> int:
        """Return the nearest VIC-II color index (0-15)."""
        best_idx = 0
        best_dist = float('inf')
        for idx, c64_color in enumerate(self.c64_palette):
            dist = self._distance_func(rgb, c64_color)
            if dist < best_dist:
                best_dist = dist
                best_idx = idx
        return best_idx

    def find_nearest_c64(self, rgb: Tuple[int, int, int]) -> int:
        """Public API for finding the nearest configured C64 color index."""
        return self._find_nearest_c64(rgb)

    def c64_raw_to_rgb(self, color_index: int) -> Tuple[int, int, int]:
        """Convert a VIC-II color index to the configured RGB representation."""
        if not 0 <= color_index <= 0x0F:
            raise ValueError(f"C64 color index out of range: {color_index}")
        return self.c64_palette[color_index]

    def extract_c64_indices_from_image(self, img, max_colors: int = 4,
                                       reserve_transparent: bool = True) -> List[int]:
        """Choose deterministic VIC-II indices for an RGBA sprite image.

        When reserve_transparent is true, palette slot zero is reserved for the
        transparent sprite code. Opaque black may still appear in another slot.
        """
        if not 1 <= max_colors <= 16:
            raise ValueError("max_colors must be in the range 1-16")

        rgba = img.convert("RGBA")
        counts: Dict[int, int] = {}
        has_transparency = False
        pixel_data = (rgba.get_flattened_data() if hasattr(rgba, "get_flattened_data")
                      else rgba.getdata())
        for r, g, b, a in pixel_data:
            if a < 128:
                has_transparency = True
                continue
            idx = self._find_nearest_c64((r, g, b))
            counts[idx] = counts.get(idx, 0) + 1

        ranked = [idx for idx, _ in sorted(counts.items(), key=lambda item: (-item[1], item[0]))]
        result: List[int] = []
        if reserve_transparent or has_transparency:
            result.append(0)

        for idx in ranked:
            if len(result) >= max_colors:
                break
            # Index zero may be repeated so opaque black can occupy a visible slot.
            if idx == 0 and result == [0]:
                result.append(0)
            elif idx not in result:
                result.append(idx)

        for fallback in (1, 11, 12, 15, 2, 5, 6, 7, 8, 3, 4, 9, 10, 13, 14):
            if len(result) >= max_colors:
                break
            if fallback not in result:
                result.append(fallback)

        return result[:max_colors]

    def extract_pce_indices_from_image(self, img, max_colors: int = 16,
                                       reserve_transparent: bool = True) -> List[int]:
        """Choose deterministic GRB333 palette words for a PCE sprite image.

        Unlike C64's fixed 16-entry VIC-II palette, the PC Engine has no
        small candidate set to select from -- every color must be
        genuinely quantized from the source pixels via
        pce_format.rgb888_to_grb333, not looked up in a table (this is why
        PCEngineConfig.get_palette_rgb previously received unrelated NES
        palette indices from the generic extractor and silently
        misinterpreted them as raw GRB333 words). When reserve_transparent
        is true, slot zero is a placeholder that never carries real color
        data -- PC Engine hardware sprite color 0 is genuinely transparent
        (see PCEngineConfig.sprite_transparent), unlike C64's convention of
        merely avoiding that slot.
        """
        if not 1 <= max_colors <= 16:
            raise ValueError("max_colors must be in the range 1-16")

        from .pce_format import rgb888_to_grb333

        rgba = img.convert("RGBA")
        counts: Dict[int, int] = {}
        has_transparency = False
        pixel_data = (rgba.get_flattened_data() if hasattr(rgba, "get_flattened_data")
                      else rgba.getdata())
        for r, g, b, a in pixel_data:
            if a < 128:
                has_transparency = True
                continue
            word = rgb888_to_grb333(r, g, b)
            counts[word] = counts.get(word, 0) + 1

        ranked = [word for word, _ in sorted(counts.items(), key=lambda item: (-item[1], item[0]))]

        result: List[int] = []
        if reserve_transparent or has_transparency:
            result.append(0x000)

        for word in ranked:
            if len(result) >= max_colors:
                break
            if word not in result:
                result.append(word)

        # Not enough distinct colors to fill every slot: repeat the most
        # common real color rather than inventing arbitrary fallback
        # entries (unlike C64, which has a small fixed palette to draw
        # spare entries from).
        fill_value = ranked[0] if ranked else 0x000
        while len(result) < max_colors:
            result.append(fill_value)

        return result[:max_colors]

    # =========================================================================
    # GAMEBOY (4 shades)
    # =========================================================================

    def _rgb_to_gameboy(self, rgb: Tuple[int, int, int],
                        use_green: bool = False) -> Tuple[int, int, int]:
        """
        Convert RGB to nearest GameBoy shade.

        Args:
            rgb: Input RGB color
            use_green: Use classic green palette (True) or grayscale (False)
        """
        idx = self._rgb_to_gameboy_index(rgb)
        palette = GAMEBOY_PALETTE_GREEN if use_green else GAMEBOY_PALETTE_GRAY
        return palette[idx]

    def _rgb_to_gameboy_index(self, rgb: Tuple[int, int, int]) -> int:
        """
        Convert RGB to GameBoy shade index (0-3).

        Uses luminance to determine shade.
        """
        # Calculate perceived luminance (ITU-R BT.601)
        luma = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]

        # Map to 4 levels
        if luma >= 192:
            return 0  # Lightest
        elif luma >= 128:
            return 1  # Light
        elif luma >= 64:
            return 2  # Dark
        else:
            return 3  # Darkest

    # =========================================================================
    # EXPORT FUNCTIONS
    # =========================================================================

    def export_genesis_cram(self, colors: List[Tuple[int, int, int]],
                            pad_to: int = 16) -> bytes:
        """
        Export palette as Genesis CRAM data (binary).

        Args:
            colors: List of RGB tuples
            pad_to: Pad to this many colors (default 16 for one palette)

        Returns:
            Binary data for CRAM (2 bytes per color, big-endian)
        """
        result = bytearray()

        for i in range(pad_to):
            if i < len(colors):
                raw = self._rgb_to_genesis_raw(colors[i])
            else:
                raw = 0  # Transparent/black padding

            # Genesis is big-endian
            result.append((raw >> 8) & 0xFF)
            result.append(raw & 0xFF)

        return bytes(result)

    def export_snes_cgram(self, colors: List[Tuple[int, int, int]],
                          pad_to: int = 16) -> bytes:
        """
        Export palette as SNES CGRAM data (binary).

        Args:
            colors: List of RGB tuples
            pad_to: Pad to this many colors (default 16)

        Returns:
            Binary data for CGRAM (2 bytes per color, little-endian)
        """
        result = bytearray()

        for i in range(pad_to):
            if i < len(colors):
                raw = self._rgb_to_snes_raw(colors[i])
            else:
                raw = 0  # Black padding

            # SNES is little-endian
            result.append(raw & 0xFF)
            result.append((raw >> 8) & 0xFF)

        return bytes(result)

    def export_nes_palette(self, colors: List[Tuple[int, int, int]],
                           pad_to: int = 4) -> bytes:
        """
        Export palette as NES palette indices.

        Args:
            colors: List of RGB tuples
            pad_to: Pad to this many colors (default 4 for one attribute set)

        Returns:
            Binary data (1 byte per color, NES palette index)
        """
        result = bytearray()

        for i in range(pad_to):
            if i < len(colors):
                idx = self._find_nearest_nes(colors[i])
            else:
                idx = 0x0F  # Black padding

            result.append(idx)

        return bytes(result)

    def export_c64_palette(self, colors: List[Tuple[int, int, int]],
                           pad_to: int = 4) -> bytes:
        """Export RGB colors as VIC-II color indices (one byte per color)."""
        result = bytearray()
        for i in range(pad_to):
            result.append(self._find_nearest_c64(colors[i]) if i < len(colors) else 0)
        return bytes(result)

    def export_c64_ca65(self, colors: List[Tuple[int, int, int]],
                        name: str, pad_to: Optional[int] = None) -> str:
        """Generate deterministic ca65 source containing VIC-II color indices."""
        if pad_to is None:
            pad_to = len(colors)
        if pad_to < len(colors):
            raise ValueError("pad_to cannot be smaller than the number of colors")

        identifier = ''.join(c if c.isalnum() or c == '_' else '_' for c in name)
        if not identifier:
            raise ValueError("Palette name must contain at least one identifier character")
        if identifier[0].isdigit():
            identifier = f"_{identifier}"

        raw_values = self.convert_to_raw(colors, PaletteFormat.C64_4BIT)
        raw_values.extend([0] * (pad_to - len(raw_values)))
        byte_list = ", ".join(f"${value:02X}" for value in raw_values)
        return "\n".join([
            "; Auto-generated by ARDK palette_converter.py",
            "; Format: C64 VIC-II color indices (0-15)",
            f".export pal_{identifier}",
            "",
            f"pal_{identifier}:",
            f"    .byte {byte_list}",
            "",
        ])

    def export_c_header(self, colors: List[Tuple[int, int, int]],
                        name: str, target: PaletteFormat,
                        pad_to: Optional[int] = None) -> str:
        """
        Generate C header with palette data.

        Args:
            colors: List of RGB tuples
            name: Palette name (used for C identifiers)
            target: Target format
            pad_to: Pad to this many colors (auto if None)

        Returns:
            C header file content as string
        """
        # Sanitize name for C identifier
        c_name = ''.join(c if c.isalnum() or c == '_' else '_' for c in name)
        c_name_upper = c_name.upper()

        # Determine padding
        if pad_to is None:
            if target in (PaletteFormat.GENESIS_9BIT, PaletteFormat.SNES_15BIT):
                pad_to = 16
            elif target == PaletteFormat.NES_6BIT:
                pad_to = 4
            elif target == PaletteFormat.C64_4BIT:
                pad_to = 4
            elif target == PaletteFormat.GAMEBOY_2BIT:
                pad_to = 4
            else:
                pad_to = len(colors)

        # Get raw values
        raw_values = self.convert_to_raw(colors, target)

        # Pad if needed
        while len(raw_values) < pad_to:
            raw_values.append(0)

        # Generate header content
        lines = [
            f"// Auto-generated palette data",
            f"// Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"// Source: palette_converter.py",
            f"// Format: {target.value}",
            f"// Colors: {len(colors)} (padded to {pad_to})",
            f"",
            f"#ifndef _PAL_{c_name_upper}_H_",
            f"#define _PAL_{c_name_upper}_H_",
            f"",
        ]

        # Add platform-specific include
        if target == PaletteFormat.GENESIS_9BIT:
            lines.append(f"#include <genesis.h>")
        elif target == PaletteFormat.SNES_15BIT:
            lines.append(f"// SNES/libsfc compatible")
        elif target == PaletteFormat.C64_4BIT:
            lines.append(f"// C64 VIC-II color indices")
        lines.append("")

        # Generate constant array
        lines.append(f"#define PAL_{c_name_upper}_COUNT {pad_to}")
        lines.append("")

        if target == PaletteFormat.GENESIS_9BIT:
            lines.append(f"// Genesis CRAM format: 0000BBB0GGG0RRR0")
            lines.append(f"const u16 pal_{c_name}[PAL_{c_name_upper}_COUNT] = {{")
            for i, val in enumerate(raw_values):
                rgb = colors[i] if i < len(colors) else (0, 0, 0)
                comment = f"// #{i:02d}: RGB({rgb[0]:3}, {rgb[1]:3}, {rgb[2]:3})"
                if i < len(raw_values) - 1:
                    lines.append(f"    0x{val:04X}, {comment}")
                else:
                    lines.append(f"    0x{val:04X}  {comment}")
            lines.append(f"}};")

        elif target == PaletteFormat.SNES_15BIT:
            lines.append(f"// SNES CGRAM format: 0BBBBBGGGGGRRRRR")
            lines.append(f"const unsigned short pal_{c_name}[PAL_{c_name_upper}_COUNT] = {{")
            for i, val in enumerate(raw_values):
                rgb = colors[i] if i < len(colors) else (0, 0, 0)
                comment = f"// #{i:02d}: RGB({rgb[0]:3}, {rgb[1]:3}, {rgb[2]:3})"
                if i < len(raw_values) - 1:
                    lines.append(f"    0x{val:04X}, {comment}")
                else:
                    lines.append(f"    0x{val:04X}  {comment}")
            lines.append(f"}};")

        elif target == PaletteFormat.NES_6BIT:
            lines.append(f"// NES palette indices (0x00-0x3F)")
            lines.append(f"const unsigned char pal_{c_name}[PAL_{c_name_upper}_COUNT] = {{")
            for i, val in enumerate(raw_values):
                nes_rgb = NES_PALETTE[val] if val < len(NES_PALETTE) else (0, 0, 0)
                comment = f"// #{i:02d}: NES ${val:02X} = RGB({nes_rgb[0]:3}, {nes_rgb[1]:3}, {nes_rgb[2]:3})"
                if i < len(raw_values) - 1:
                    lines.append(f"    0x{val:02X}, {comment}")
                else:
                    lines.append(f"    0x{val:02X}  {comment}")
            lines.append(f"}};")

        elif target == PaletteFormat.GAMEBOY_2BIT:
            lines.append(f"// GameBoy palette indices (0-3, lightest to darkest)")
            lines.append(f"const unsigned char pal_{c_name}[PAL_{c_name_upper}_COUNT] = {{")
            for i, val in enumerate(raw_values):
                shade = ["white", "light", "dark", "black"][val] if val < 4 else "?"
                comment = f"// #{i:02d}: {shade}"
                if i < len(raw_values) - 1:
                    lines.append(f"    {val}, {comment}")
                else:
                    lines.append(f"    {val}  {comment}")
            lines.append(f"}};")

        elif target == PaletteFormat.C64_4BIT:
            lines.append(f"// C64 VIC-II color indices (0x0-0xF)")
            lines.append(f"const unsigned char pal_{c_name}[PAL_{c_name_upper}_COUNT] = {{")
            for i, val in enumerate(raw_values):
                c64_rgb = self.c64_palette[val] if val < 16 else (0, 0, 0)
                comment = f"// #{i:02d}: VIC ${val:01X} = RGB({c64_rgb[0]:3}, {c64_rgb[1]:3}, {c64_rgb[2]:3})"
                if i < len(raw_values) - 1:
                    lines.append(f"    0x{val:02X}, {comment}")
                else:
                    lines.append(f"    0x{val:02X}  {comment}")
            lines.append(f"}};")

        lines.append("")
        lines.append(f"#endif // _PAL_{c_name_upper}_H_")
        lines.append("")

        return "\n".join(lines)

    # =========================================================================
    # IMAGE PALETTE EXTRACTION
    # =========================================================================

    def extract_from_image(self, img, max_colors: int = 16) -> List[Tuple[int, int, int]]:
        """
        Extract palette from a PIL Image.

        Args:
            img: PIL Image object
            max_colors: Maximum colors to extract

        Returns:
            List of RGB tuples
        """
        # Convert to RGB if needed
        if img.mode == 'P':
            # Indexed image - extract from palette
            palette = img.getpalette()
            if palette:
                colors = []
                for i in range(min(max_colors, 256)):
                    r = palette[i * 3]
                    g = palette[i * 3 + 1]
                    b = palette[i * 3 + 2]
                    colors.append((r, g, b))
                return colors

        # For other modes, quantize
        if img.mode != 'RGB':
            img = img.convert('RGB')

        # Quantize to get palette
        quantized = img.quantize(colors=max_colors)
        palette = quantized.getpalette()

        colors = []
        for i in range(max_colors):
            r = palette[i * 3]
            g = palette[i * 3 + 1]
            b = palette[i * 3 + 2]
            colors.append((r, g, b))

        return colors


# =============================================================================
# CONVENIENCE FUNCTIONS
# =============================================================================

def convert_palette(colors: List[Tuple[int, int, int]],
                    target: PaletteFormat) -> List[Tuple[int, int, int]]:
    """
    Quick palette conversion.

    Args:
        colors: List of RGB tuples
        target: Target format

    Returns:
        Converted colors
    """
    converter = PaletteConverter()
    return converter.convert(colors, PaletteFormat.RGB_24BIT, target)


def export_genesis_palette(colors: List[Tuple[int, int, int]],
                           output_path: str,
                           name: str = "palette") -> bool:
    """
    Export colors as Genesis CRAM binary and C header.

    Args:
        colors: List of RGB tuples
        output_path: Base path (will add .bin and .h extensions)
        name: Palette name for C identifiers

    Returns:
        True if successful
    """
    import os

    converter = PaletteConverter()

    # Export binary
    bin_path = output_path if output_path.endswith('.bin') else f"{output_path}.bin"
    cram_data = converter.export_genesis_cram(colors)

    os.makedirs(os.path.dirname(bin_path) or '.', exist_ok=True)

    try:
        with open(bin_path, 'wb') as f:
            f.write(cram_data)
        print(f"      [EXPORT] Genesis palette: {bin_path}")
    except Exception as e:
        print(f"      [ERROR] Failed to write palette: {e}")
        return False

    # Export header
    header_path = bin_path.replace('.bin', '.h')
    header_content = converter.export_c_header(colors, name, PaletteFormat.GENESIS_9BIT)

    try:
        with open(header_path, 'w') as f:
            f.write(header_content)
        print(f"      [EXPORT] Palette header: {header_path}")
    except Exception as e:
        print(f"      [WARN] Failed to write header: {e}")

    return True


# =============================================================================
# MODULE EXPORTS
# =============================================================================

__all__ = [
    # Enums
    'PaletteFormat',
    # Classes
    'PaletteConverter',
    'PaletteInfo',
    # Constants
    'NES_PALETTE',
    'C64_PALETTE',
    'C64_PALETTE_COLODORE',
    'C64_PALETTE_VICE',
    'GAMEBOY_PALETTE_GREEN',
    'GAMEBOY_PALETTE_GRAY',
    # Functions
    'convert_palette',
    'export_genesis_palette',
    'load_vice_palette',
    'rgb_to_lab',
    'color_distance_lab',
    'color_distance_rgb',
]

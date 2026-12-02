"""Compile bounded Mega Drive H40 line and two-cell column shear tracks."""

from math import radians, tan


def _sample(value, slope):
    # Round symmetrically at the pixel centers. Sign reversal should produce
    # the exact opposite register delta, including at the screen edges.
    magnitude = int(abs(value * slope) + 0.5)
    return -magnitude if value * slope > 0 else magnitude


def compile_tilt(angles, pivot_x=160, pivot_y=112):
    """Compile up to 256 clockwise angles in hundredths of a degree.

    The result is a tuple of poses, each containing 224 H-scroll deltas by
    scanline and 20 V-scroll deltas at the centers of 16-pixel H40 columns.
    Add the signed deltas to the presenter's own scroll words. The two VDP
    tables approximate rotation with orthogonal shears. Use a separate plane
    with art bleed and keep gameplay geometry in its own coordinate system.
    """
    if (type(pivot_x) is not int or not 0 <= pivot_x < 320 or
            type(pivot_y) is not int or not 0 <= pivot_y < 224):
        raise ValueError("Pivot must be an integer pixel in the 320×224 viewport")

    poses = []
    for index, angle in enumerate(angles):
        if index >= 256 or type(angle) is not int or not -800 <= angle <= 800:
            raise ValueError("Expected 1..256 angles within ±800 centidegrees")
        slope = tan(radians(angle / 100))
        horizontal = tuple(_sample(y - pivot_y, slope) for y in range(224))
        # Positive V-scroll moves displayed art up. A clockwise turn must push
        # scenery down on the right, giving the same register sign as H-scroll.
        vertical = tuple(_sample(x - pivot_x, slope) for x in range(8, 320, 16))
        poses.append((horizontal, vertical))
    if not poses:
        raise ValueError("Provide at least one tilt pose")
    return tuple(poses)

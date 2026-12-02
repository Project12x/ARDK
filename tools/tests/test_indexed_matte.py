from PIL import Image

from tools.remove_background import remove_indexed_matte


def test_exterior_matte_preserves_enclosed_shadow_and_frame_boundaries():
    image = Image.new("P", (10, 5), 14)
    # A closed ring encloses its own black pixel. A second frame touches
    # the seam and must never supply an outline to the first frame.
    for x, y in [(1, 1), (2, 1), (3, 1), (1, 2), (3, 2),
                 (1, 3), (2, 3), (3, 3), (5, 0)]:
        image.putpixel((x, y), 2)
    result = remove_indexed_matte(image, 5, 5, 14)
    assert result.getpixel((2, 2)) == 14
    assert result.getpixel((2, 0)) == 14
    assert result.getpixel((4, 0)) == 0
    assert result.getpixel((5, 0)) == 2
    assert result.getpixel((6, 0)) == 14
    assert result.getpixel((9, 4)) == 0

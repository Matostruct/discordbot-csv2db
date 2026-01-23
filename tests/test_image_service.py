"""Tests for image service."""

import pytest

from bot.services.image_service import force_white_background_png


def test_force_white_background_png_with_transparent():
    """Test converting transparent PNG to white background."""
    # Create a simple 2x2 RGBA image with transparency
    try:
        from PIL import Image
    except ImportError:
        pytest.skip("Pillow not available")

    # Create image with transparent area
    img = Image.new("RGBA", (2, 2), (0, 0, 0, 0))
    import io

    img_bytes = io.BytesIO()
    img.save(img_bytes, format="PNG")
    input_data = img_bytes.getvalue()

    # Process the image
    output_data = force_white_background_png(input_data)

    # Verify output is valid PNG
    assert output_data.startswith(b"\x89PNG")
    assert len(output_data) > 0

    # Verify it can be loaded as image
    result_img = Image.open(io.BytesIO(output_data))
    assert result_img.size == (2, 2)
    assert result_img.format == "PNG"


def test_force_white_background_png_with_valid_png():
    """Test processing a valid PNG doesn't corrupt it."""
    try:
        from PIL import Image
    except ImportError:
        pytest.skip("Pillow not available")

    import io

    # Create a simple RGB image (no transparency)
    img = Image.new("RGB", (2, 2), (255, 0, 0))
    img_bytes = io.BytesIO()
    img.save(img_bytes, format="PNG")
    input_data = img_bytes.getvalue()

    output_data = force_white_background_png(input_data)

    # Verify output is valid PNG
    assert output_data.startswith(b"\x89PNG")
    result_img = Image.open(io.BytesIO(output_data))
    assert result_img.size == (2, 2)


def test_force_white_background_png_invalid_data():
    """Test handling of invalid PNG data - should return input unchanged."""
    invalid_data = b"not a real PNG file"

    # Invalid PNG should be returned unchanged, not raise an exception
    result = force_white_background_png(invalid_data)
    assert result == invalid_data

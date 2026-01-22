from __future__ import annotations

import io
import logging

LOG = logging.getLogger("ai-db-normalizer")


def force_white_background_png(png_bytes: bytes) -> bytes:
    """Flatten a PNG onto a white background.

    Discord dark mode can make transparent PNGs look like they have a black background.
    This function makes the background deterministic by alpha-compositing onto white.

    If Pillow is not available or the image has no alpha, returns the input unchanged.
    """

    if not png_bytes:
        return png_bytes

    try:
        from PIL import Image  # type: ignore
    except Exception:
        # Keep running even if Pillow isn't installed.
        return png_bytes

    try:
        with Image.open(io.BytesIO(png_bytes)) as im:
            im.load()
            has_alpha = im.mode in {"RGBA", "LA"} or ("transparency" in (im.info or {}))
            if not has_alpha:
                return png_bytes

            rgba = im.convert("RGBA")
            bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            bg.alpha_composite(rgba)

            out = io.BytesIO()
            bg.convert("RGB").save(out, format="PNG")
            return out.getvalue()
    except Exception:
        LOG.info("Failed to flatten PNG background", exc_info=True)
        return png_bytes

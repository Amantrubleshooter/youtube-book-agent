"""Generate a clean default YouTube background image."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw


def create_default_background(path: Path, *, width: int = 1920, height: int = 1080) -> Path:
    """Create a calm dark gradient background suitable for book-summary videos."""
    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (width, height), (12, 18, 32))
    draw = ImageDraw.Draw(image)

    # Vertical gradient (deep navy -> soft teal)
    for y in range(height):
        t = y / max(height - 1, 1)
        r = int(12 + (18 - 12) * t)
        g = int(18 + (48 - 18) * t)
        b = int(32 + (72 - 32) * t)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    # Soft vignette corners
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ov = ImageDraw.Draw(overlay)
    for i in range(180):
        alpha = int(90 * (1 - i / 180))
        ov.rectangle((i, i, width - 1 - i, height - 1 - i), outline=(0, 0, 0, alpha))
    image = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(image)

    # Subtle accent bar on the left (brand feel without clutter)
    draw.rectangle((0, 0, 28, height), fill=(232, 93, 58))
    draw.rectangle((0, height - 18, width, height), fill=(232, 93, 58))

    # Soft center glow for text readability behind subtitles
    cx, cy = width // 2, int(height * 0.62)
    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    for radius, alpha in ((520, 35), (360, 55), (220, 70)):
        gd.ellipse(
            (cx - radius, cy - radius // 2, cx + radius, cy + radius // 2),
            fill=(8, 12, 24, alpha),
        )
    image = Image.alpha_composite(image.convert("RGBA"), glow).convert("RGB")

    image.save(path, quality=92, optimize=True)
    return path


if __name__ == "__main__":
    out = Path(__file__).resolve().parents[1] / "assets" / "backgrounds" / "default.jpg"
    create_default_background(out)
    print(f"Wrote {out}")

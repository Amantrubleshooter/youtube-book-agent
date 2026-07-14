"""Generate a cinematic dark background for YouTube audiobook videos."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter


def create_audiobook_background(path: Path, *, width: int = 1920, height: int = 1080) -> Path:
    """Dark full-bleed cinematic still (Limitless Audiobook style)."""
    path.parent.mkdir(parents=True, exist_ok=True)

    # Deep black → charcoal gradient (no bright accent bars).
    image = Image.new("RGB", (width, height), (5, 6, 10))
    draw = ImageDraw.Draw(image)
    for y in range(height):
        t = y / max(height - 1, 1)
        r = int(5 + (22 - 5) * t)
        g = int(6 + (24 - 6) * t)
        b = int(10 + (36 - 10) * t)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    # Soft center glow so captions stay readable.
    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    cx, cy = width // 2, int(height * 0.55)
    for radius, alpha in ((700, 28), (480, 40), (300, 55)):
        gd.ellipse(
            (cx - radius, cy - int(radius * 0.55), cx + radius, cy + int(radius * 0.55)),
            fill=(18, 22, 34, alpha),
        )
    glow = glow.filter(ImageFilter.GaussianBlur(radius=40))
    image = Image.alpha_composite(image.convert("RGBA"), glow).convert("RGB")

    # Strong vignette (cinematic frame).
    vignette = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    vd = ImageDraw.Draw(vignette)
    for i in range(220):
        alpha = int(110 * (1 - i / 220))
        vd.rectangle((i, i, width - 1 - i, height - 1 - i), outline=(0, 0, 0, alpha))
    image = Image.alpha_composite(image.convert("RGBA"), vignette).convert("RGB")

    image.save(path, quality=93, optimize=True)
    return path


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    out = root / "assets" / "backgrounds" / "audiobook_cinematic.jpg"
    create_audiobook_background(out)
    print(f"Wrote {out}")

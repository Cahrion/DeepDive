"""DeepDive logo and cursor.

The logo images are rendered in Blender (blender_logo.py); this module turns those renders into the app's files
(deepdive-logo.png, deepdive.png, deepdive.ico) and draws the V-shaped on-screen cursor.

    blender -b --python blender_logo.py -- <render folder>
    python logo.py --blender <render folder>"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).parent
LOGO_PNG = ROOT / "deepdive-logo.png"

ORANGE = "#D97757"
V_LIGHT = "#F2A86F"
V_DARK = "#E2703F"


def v_cursor(x: float, y: float, scale: float):
    """V with its tip at (x, y): left wing, right wing polygons and the notch point at the top."""
    top_left, top_right = (x - 0.5 * scale, y - 0.79 * scale), (x + 0.5 * scale, y - 0.79 * scale)
    notch = (x, y - 0.46 * scale)  # proportions taken from the V in the logo
    return [(x, y), top_left, notch], [(x, y), notch, top_right], notch


def v_cursor_tk(c, x: float, y: float, scale: float, **kw):
    left, right, _ = v_cursor(x, y, scale)
    c.create_polygon([v for p in left for v in p], fill=V_LIGHT, outline="", **kw)
    c.create_polygon([v for p in right for v in p], fill=V_DARK, outline="", **kw)


def logo_image(size: int):
    """Transparent logo for tkinter (PhotoImage). The caller must keep a reference."""
    from PIL import Image, ImageTk
    im = Image.open(LOGO_PNG).resize((size, size), Image.LANCZOS)
    return ImageTk.PhotoImage(im)


def _crop_square(im, margin: float = 0.04):
    """Drops transparent borders and centers the image on a square canvas."""
    from PIL import Image
    box = im.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    im = im.crop(box)
    side = int(max(im.size) * (1 + 2 * margin))
    sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    sq.paste(im, ((side - im.width) // 2, (side - im.height) // 2))
    return sq


def from_blender(folder: str):
    """Builds the app images from blender_logo.py's renders (logo-3d.png, icon-3d.png)."""
    from PIL import Image
    logo = _crop_square(Image.open(Path(folder) / "logo-3d.png").convert("RGBA"))
    logo.resize((768, 768), Image.LANCZOS).save(LOGO_PNG)
    icon = _crop_square(Image.open(Path(folder) / "icon-3d.png").convert("RGBA"), margin=0.0)
    icon.resize((256, 256), Image.LANCZOS).save(ROOT / "deepdive.png")
    icon.save(ROOT / "deepdive.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return logo


def write_extras(logo):
    """Cursor image and a dark/light preview of the logo."""
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
    left, right, _ = v_cursor(512, 900, 1000)
    d = ImageDraw.Draw(im)
    d.polygon(left, fill=V_LIGHT)
    d.polygon(right, fill=V_DARK)
    im.resize((256, 256), Image.LANCZOS).save(ROOT / "deepdive-cursor.png")
    pv = Image.new("RGBA", (520, 260), (20, 18, 17, 255))
    pv.paste(Image.new("RGBA", (260, 260), (245, 245, 245, 255)), (260, 0))
    small = logo.resize((240, 240), Image.LANCZOS)
    pv.alpha_composite(small, (10, 10))
    pv.alpha_composite(small, (270, 10))
    pv.save(ROOT / "deepdive-preview.png")


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 3 or sys.argv[1] != "--blender":
        sys.exit("usage: python logo.py --blender <render folder>")
    write_extras(from_blender(sys.argv[2]))
    print("wrote deepdive-logo.png, deepdive.png, deepdive.ico, deepdive-cursor.png, deepdive-preview.png")

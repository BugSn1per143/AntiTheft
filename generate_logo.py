"""Generate the Anti-Theft logo: a shield + keyhole on an aqua gradient tile.

Outputs:
  web/static/img/logo.png   (256px, used in the dashboard + favicon)
  assets/logo.ico           (multi-size, used as the AntiTheft.exe icon)
"""

import os

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

S = 512
AQUA = (34, 227, 196)
DEEP = (15, 182, 214)
DARK = (6, 40, 46)

HERE = os.path.dirname(os.path.abspath(__file__))


def rounded_mask(size, radius):
    m = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(m)
    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    return m


def gradient(size, c1, c2):
    y, x = np.mgrid[0:size, 0:size]
    t = ((x + y) / (2.0 * size)).astype(np.float32)
    arr = np.zeros((size, size, 3), np.uint8)
    for i in range(3):
        arr[..., i] = (c1[i] * (1 - t) + c2[i] * t).astype(np.uint8)
    return Image.fromarray(arr, "RGB")


def build():
    # gradient tile with rounded corners + soft glow
    tile = gradient(S, AQUA, DEEP).convert("RGBA")
    base = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    base.paste(tile, (0, 0), rounded_mask(S, int(S * 0.22)))

    d = ImageDraw.Draw(base)

    # shield (white, slightly translucent for depth)
    cx = S // 2
    shield = [
        (cx - 108, 150), (cx + 108, 150),
        (cx + 108, 270), (cx, 400), (cx - 108, 270),
    ]
    d.polygon(shield, fill=(255, 255, 255, 235))

    # keyhole cut into the shield (uses the deep gradient colour)
    d.ellipse([cx - 34, 212, cx + 34, 280], fill=DEEP + (255,))
    d.polygon([(cx - 18, 262), (cx + 18, 262), (cx + 30, 340), (cx - 30, 340)],
              fill=DEEP + (255,))

    # subtle top highlight
    hi = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hi)
    hd.ellipse([cx - 150, -120, cx + 150, 120], fill=(255, 255, 255, 40))
    hi = hi.filter(ImageFilter.GaussianBlur(20))
    base = Image.alpha_composite(base, Image.composite(
        hi, Image.new("RGBA", (S, S), (0, 0, 0, 0)), rounded_mask(S, int(S * 0.22))))

    # outputs
    img_dir = os.path.join(HERE, "web", "static", "img")
    os.makedirs(img_dir, exist_ok=True)
    base.resize((256, 256), Image.LANCZOS).save(os.path.join(img_dir, "logo.png"))

    assets = os.path.join(HERE, "assets")
    os.makedirs(assets, exist_ok=True)
    base.save(os.path.join(assets, "logo.ico"),
              sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
    print("logo.png and logo.ico generated")


if __name__ == "__main__":
    build()

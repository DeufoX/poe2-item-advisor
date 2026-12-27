"""Desenha o ícone do programa: um orbe vermelho "corrompido" (arte original, no estilo das orbes do PoE)."""
import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

S = 512
OUT = Path(__file__).resolve().parent.parent / "assets"


def orb():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    cx = cy = S // 2
    r = int(S * 0.40)

    # brilho externo avermelhado
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((cx - r - 30, cy - r - 30, cx + r + 30, cy + r + 30), fill=(200, 20, 20, 120))
    img = Image.alpha_composite(img, glow.filter(ImageFilter.GaussianBlur(28)))

    # corpo da orbe: gradiente radial de vermelho escuro a carmim, luz vindo de cima à esquerda
    body = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    px = body.load()
    lx, ly = cx - r * 0.35, cy - r * 0.40
    for y in range(cy - r, cy + r + 1):
        for x in range(cx - r, cx + r + 1):
            d = math.hypot(x - cx, y - cy)
            if d > r:
                continue
            t = min(1.0, math.hypot(x - lx, y - ly) / (r * 1.55))
            edge = (d / r) ** 3
            red = int(235 * (1 - t) + 70 * t - 60 * edge)
            g = int(40 * (1 - t) + 5 * t)
            b = int(35 * (1 - t) + 10 * t)
            px[x, y] = (max(red, 30), max(g, 0), max(b, 0), 255)
    img = Image.alpha_composite(img, body)

    # rachaduras escuras ("corrupção")
    cracks = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    cd = ImageDraw.Draw(cracks)
    random.seed(7)
    for k in range(9):
        ang = k * (2 * math.pi / 9) + random.uniform(-0.25, 0.25)
        x, y = cx + math.cos(ang) * r * 0.15, cy + math.sin(ang) * r * 0.15
        w = 9
        for _ in range(7):
            ang += random.uniform(-0.6, 0.6)
            step = r * random.uniform(0.10, 0.16)
            nx, ny = x + math.cos(ang) * step, y + math.sin(ang) * step
            if math.hypot(nx - cx, ny - cy) > r * 0.93:
                break
            cd.line((x, y, nx, ny), fill=(25, 0, 0, 235), width=max(2, w))
            x, y, w = nx, ny, w - 1
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).ellipse((cx - r, cy - r, cx + r, cy + r), fill=255)
    cracks.putalpha(Image.composite(cracks.getchannel("A"), Image.new("L", (S, S), 0), mask))
    img = Image.alpha_composite(img, cracks.filter(ImageFilter.GaussianBlur(1.2)))

    # núcleo brilhante e reflexo
    core = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    kd = ImageDraw.Draw(core)
    kd.ellipse((cx - r * 0.22, cy - r * 0.22, cx + r * 0.22, cy + r * 0.22), fill=(255, 120, 60, 150))
    img = Image.alpha_composite(img, core.filter(ImageFilter.GaussianBlur(22)))
    hl = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hl)
    hd.ellipse((cx - r * 0.62, cy - r * 0.72, cx - r * 0.05, cy - r * 0.30), fill=(255, 230, 220, 110))
    img = Image.alpha_composite(img, hl.filter(ImageFilter.GaussianBlur(14)))

    # aro dourado
    rim = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rim)
    rd.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(120, 80, 20, 255), width=22)
    rd.ellipse((cx - r + 5, cy - r + 5, cx + r - 5, cy + r - 5), outline=(231, 190, 90, 255), width=9)
    rd.arc((cx - r + 3, cy - r + 3, cx + r - 3, cy + r - 3), 200, 290, fill=(255, 240, 170, 255), width=6)
    img = Image.alpha_composite(img, rim)
    return img


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    im = orb()
    im.save(OUT / "icone.png")
    im.save(OUT / "icone.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("ok", OUT)

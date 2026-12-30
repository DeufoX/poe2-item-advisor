"""Peças visuais desenhadas (assets/ui): molduras em relevo, botões, espaços de item. Tudo por 9-slice: os cantos ficam
do tamanho certo e o meio estica. As imagens estão em 2x, e k é o zoom do Windows (1.0 = 100%)."""
import base64
import ctypes
import functools
import io
import tkinter as tk
from tkinter import font as tkfont

from PIL import Image, ImageEnhance

from paths import RES

DIR = RES / "assets" / "ui"
BG = "#17140f"                       # fundo dos painéis (as telas ficam em cima dele)
BORDER = {"panel": 110, "slot": 24, "slot_on": 24, "btn": 21, "hot": 30, "field": 10, "row": 14, "row_on": 14,
          "nav_on": 22}


def load_fonts():
    """Fontes que vierem em assets/fonts valem só para este programa (nada é instalado no Windows)."""
    for p in (RES / "assets" / "fonts").glob("*.ttf"):
        try:
            ctypes.windll.gdi32.AddFontResourceExW(str(p), 0x10, 0)
        except Exception:
            pass


def title_family(root):
    return "Cinzel" if "Cinzel" in tkfont.families(root) else "Georgia"


def rgb(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


@functools.lru_cache(maxsize=None)
def art(name, k=1.0):
    im = Image.open(DIR / f"{name}.png").convert("RGBA")
    return im.resize((max(1, round(im.width * k / 2)), max(1, round(im.height * k / 2))), Image.LANCZOS)


@functools.lru_cache(maxsize=240)
def nine(name, w, h, k=1.0, light=1.0, gray=False):
    """A peça no tamanho w x h (px), com os cantos no zoom k."""
    w, h = max(4, int(w)), max(4, int(h))
    b = BORDER[name]
    k = min(k, w / (2 * b + 4), h / (2 * b + 4)) if name == "panel" else k
    s = art(name, k)
    bx, by = min(round(b * k), w // 2), min(round(b * k), h // 2, s.height // 2)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    xs, ys = (0, bx, s.width - bx, s.width), (0, by, s.height - by, s.height)
    xd, yd = (0, bx, w - bx, w), (0, by, h - by, h)
    for i in range(3):
        for j in range(3):
            sw, sh = xs[i + 1] - xs[i], ys[j + 1] - ys[j]
            dw, dh = xd[i + 1] - xd[i], yd[j + 1] - yd[j]
            if min(sw, sh, dw, dh) <= 0:
                continue
            p = s.crop((xs[i], ys[j], xs[i + 1], ys[j + 1]))
            out.paste(p if (sw, sh) == (dw, dh) else p.resize((dw, dh), Image.BILINEAR), (xd[i], yd[j]))
    if gray or light != 1.0:
        a = out.getchannel("A")
        c = out.convert("RGB")
        c = ImageEnhance.Color(c).enhance(0.15) if gray else c
        out = ImageEnhance.Brightness(c).enhance(light).convert("RGBA")
        out.putalpha(a)
    return out


def panel(w, h, k=1.0, inset=9):
    """Painel cheio (fundo BG) com a moldura de arabescos. inset: folga de fora da moldura no desenho original."""
    fr = nine("panel", w, h, k * 0.8)
    real = min(k * 0.8, w / 224, h / 224)
    m = round(inset * real)
    out = Image.new("RGBA", fr.size, (0, 0, 0, 0))
    out.paste(rgb(BG) + (255,), (m, m, fr.width - m, fr.height - m))
    out.alpha_composite(fr)
    return out


@functools.lru_cache(maxsize=None)
def glyph(name, size, color):
    """Ícone de linha na cor pedida."""
    a = Image.open(DIR / f"g_{name}.png").convert("L").resize((size, size), Image.LANCZOS)
    im = Image.new("RGBA", (size, size), rgb(color) + (255,))
    im.putalpha(a)
    return im


@functools.lru_cache(maxsize=2)
def _texture(size):
    im = Image.open(DIR / "bg.jpg").convert("RGB")
    w, h = size
    f = max(w / im.width, h / im.height, 0.72)
    im = im.resize((max(w, round(im.width * f)), max(h, round(im.height * f))), Image.BILINEAR)
    x = (im.width - w) // 2
    return im.crop((x, im.height - h, x + w, im.height))


def texture(w, h):
    return _texture((w, h)).copy()


def photo(im):
    """PIL -> Tk pelo próprio Tk (o ImageTk do Pillow falha em pastas de caminho longo). Guarde a referência."""
    buf = io.BytesIO()
    if im.mode == "RGB":
        im.save(buf, "PPM")
        return tk.PhotoImage(data=buf.getvalue(), format="ppm")
    im.save(buf, "PNG", compress_level=1)
    return tk.PhotoImage(data=base64.b64encode(buf.getvalue()))


def ornate(win, k, pad=16):
    """Moldura trabalhada em volta de uma janelinha sem borda: devolve a área do conteúdo (empacote nela)."""
    win.configure(bg="#0b0a08")
    back = tk.Label(win, bd=0, bg="#0b0a08")
    back.place(x=0, y=0)
    body = tk.Frame(win, bg=BG)
    m = round(pad * k)
    body.pack(padx=m, pady=m)
    body.size = None

    def draw(_e=None):
        size = (body.winfo_reqwidth() + 2 * m, body.winfo_reqheight() + 2 * m)
        if size != body.size and min(size) > 2 * m + 4:
            body.size = size
            im = Image.new("RGB", size, (11, 10, 8))
            p = panel(size[0] + round(8 * k), size[1] + round(8 * k), 0.72 * k)
            im.paste(p, (-round(4 * k), -round(4 * k)), p)
            body.photo = photo(im)
            back.configure(image=body.photo)
    body.draw = draw
    body.bind("<Configure>", draw)
    return body

"""Faz o ícone do programa a partir de uma imagem com fundo claro liso (tira o fundo).

Uso: python tools/icon_from_image.py <imagem.png>
Grava assets/icone.png e assets/icone.ico. O fundo é achado a partir das bordas; o brilho em volta
do desenho vira semitransparente em vez de sumir.
"""
import sys
from collections import deque
from pathlib import Path

from PIL import Image

OUT = Path(__file__).resolve().parent.parent / "assets"
TOL = 70          # quão longe da cor do fundo ainda conta como fundo (para o preenchimento)


def remove_background(im):
    im = im.convert("RGBA")
    w, h = im.size
    px = im.load()
    # cor do fundo: a mais comum nas bordas
    border = [px[x, y][:3] for x in range(w) for y in (0, h - 1)] + \
             [px[x, y][:3] for y in range(h) for x in (0, w - 1)]
    common = sorted(set(border), key=border.count, reverse=True)
    bg = common[0]
    # fundo "xadrez" de imagem copiada (branco + cinza claro): a segunda cor também é fundo
    second = next((c for c in common[1:3] if border.count(c) > len(border) * 0.2), None)

    def dist(c):
        return max(abs(c[i] - bg[i]) for i in range(3))

    # região do fundo ligada às bordas
    seen = bytearray(w * h)
    q = deque((x, y) for x in range(w) for y in (0, h - 1))
    q.extend((x, y) for y in range(h) for x in (0, w - 1))
    while q:
        x, y = q.popleft()
        i = y * w + x
        if seen[i] or dist(px[x, y]) > TOL:
            continue
        seen[i] = 1
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < w and 0 <= ny < h and not seen[ny * w + nx]:
                q.append((nx, ny))

    def alpha_of(c):
        a = 0.0
        for i in range(3):
            if c[i] > bg[i]:
                a = max(a, (c[i] - bg[i]) / max(1, 255 - bg[i]))
            elif c[i] < bg[i]:
                a = max(a, (bg[i] - c[i]) / max(1, bg[i]))
        return a

    a0 = alpha_of(second) if second else 0.0
    # na região do fundo: "cor para transparência" (o brilho fica, o fundo some)
    for y in range(h):
        for x in range(w):
            if not seen[y * w + x]:
                continue
            r, g, b, _ = px[x, y]
            c = (r, g, b)
            a_raw = alpha_of(c)
            a = max(0.0, (a_raw - a0) / (1 - a0)) if a0 else a_raw
            if a < 0.04:
                px[x, y] = (0, 0, 0, 0)
                continue
            nc = tuple(max(0, min(255, round((c[i] - bg[i]) / a_raw + bg[i]))) for i in range(3))
            px[x, y] = (*nc, round(a * 255))
    return im


def main(src):
    im = remove_background(Image.open(src))
    box = im.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    im = im.crop(box)
    side = max(im.size)
    sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    sq.paste(im, ((side - im.width) // 2, (side - im.height) // 2))
    big = sq.resize((512, 512), Image.LANCZOS)
    big.save(OUT / "icone.png")
    big.save(OUT / "icone.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("ok", OUT / "icone.ico")


if __name__ == "__main__":
    main(sys.argv[1])

"""Janela principal: menu lateral, título e as telas. Fundo, molduras e menu são desenhados num Canvas só; as telas
são frames normais colocados dentro dos painéis."""
import tkinter as tk
from tkinter import font as tkfont

from PIL import Image

import layout
import ui

GOLD, GOLD_HI, FG, MUTED = "#e6c98a", "#ffe2a6", "#e4dccb", "#a89c85"
GROUPS = [("item", "Item"), ("buy", "Comprar"), ("coin", "Dinheiro"), ("man", "Personagem"), ("fil", "Filtro"),
          ("help", "Ajuda"), ("set", "Ajustes")]


class Page:
    def __init__(self, group, title, frames, on_show):
        self.group, self.title, self.frames, self.on_show = group, title, frames, on_show


class CanvasText:
    """Texto do Canvas com o jeito de um Label: configure(text=, fg=, state=). Clicável se tiver command."""

    def __init__(self, shell, command=None, **kw):
        self.shell, self.command = shell, command
        self.id = shell.cv.create_text(0, 0, **kw)
        self.enabled = True

    def configure(self, text=None, fg=None, state=None, **_):
        cv = self.shell.cv
        if text is not None:
            cv.itemconfigure(self.id, text=text)
        if fg is not None:
            cv.itemconfigure(self.id, fill=fg)
        if state is not None:
            self.enabled = state != "disabled"
        if text is not None:
            self.shell.text_changed()

    def cget(self, k):
        return self.shell.cv.itemcget(self.id, "fill" if k == "fg" else k)

    __getitem__ = cget


class Shell:
    def __init__(self, root):
        self.root = root
        self.k = layout.scale(root)
        fam = ui.title_family(root)
        self.f_nav = (fam, 12)
        self.f_title = (fam, 14, "bold")
        self.f_tab = (fam, 10)
        self.cv = tk.Canvas(root, bg="#0b0a08", highlightthickness=0, bd=0)
        self.cv.pack(fill="both", expand=True)
        self.pages, self.cur, self.last = [], None, {}
        self.head = []                              # [(widget, janela no canvas)] do cabeçalho
        self.hot, self.over = [], None              # áreas clicáveis e a que está sob o mouse
        self._job, self._size, self._ph, self._foot = None, None, {}, 0
        cv = self.cv
        self.bg = cv.create_image(0, 0, anchor="nw")
        self.name = cv.create_text(0, 0, text="Item Advisor", fill=GOLD, font=(fam, 13, "bold"))
        self.title = cv.create_text(0, 0, text="", fill="#1c1405", font=self.f_title)
        self.navsel = cv.create_image(0, 0, anchor="w")
        self.nav = {g: (cv.create_image(0, 0), cv.create_text(0, 0, text=t, anchor="w", font=self.f_nav, fill=FG))
                    for g, t in GROUPS}
        self.follow = cv.create_text(0, 0, text="", fill=MUTED, font=("Segoe UI", 9))
        self.update = CanvasText(self, anchor="center", justify="center", fill=MUTED, font=("Segoe UI", 9))
        self.status = CanvasText(self, anchor="sw", justify="left", fill=MUTED, font=("Segoe UI", 9))
        self.res = []
        cv.bind("<Configure>", lambda e: self.later())
        cv.bind("<Motion>", self._move)
        cv.bind("<Leave>", lambda e: self._hover(None))
        cv.bind("<Button-1>", self._click)
        root.bind("<Control-Tab>", lambda e: self._cycle(1))
        root.bind("<Control-Shift-Tab>", lambda e: self._cycle(-1))

    # ---------------------------------------------------------------- telas
    def add(self, group, title, two=False, on_show=None):
        """Tela nova. two: dois painéis (devolve os dois frames); senão um painel só."""
        frames = [tk.Frame(self.cv, bg=ui.BG) for _ in range(2 if two else 1)]
        p = Page(group, title, frames, on_show)
        p.items = [self.cv.create_window(0, 0, window=f, anchor="nw", state="hidden") for f in frames]
        self.pages.append(p)
        return (p, *frames)

    def group_pages(self, g):
        return [p for p in self.pages if p.group == g]

    def show(self, page):
        """page: uma Page ou o nome do grupo (volta para a última tela aberta dele)."""
        if isinstance(page, str):
            page = self.last.get(page) or self.group_pages(page)[0]
        if page is self.cur:
            return
        old, self.cur = self.cur, page
        self.last[page.group] = page
        self._size = None
        self._draw()
        if old:
            for i in old.items:
                self.cv.itemconfigure(i, state="hidden")
        if page.on_show:
            page.on_show()

    def _cycle(self, d):
        i = self.pages.index(self.cur) if self.cur else 0
        self.show(self.pages[(i + d) % len(self.pages)])
        return "break"

    # ---------------------------------------------------------------- mouse
    def _hit(self, e):
        return next((h for h in self.hot if h[0] <= e.x < h[2] and h[1] <= e.y < h[3]), None)

    def _move(self, e):
        self._hover(self._hit(e))

    def _hover(self, h):
        key = h[4] if h else None
        if key == self.over:
            return
        self.over = key
        self.cv.configure(cursor="hand2" if h else "")
        self._colors()

    def _click(self, e):
        self.cv.focus_set()
        h = self._hit(e)
        if h:
            h[5]()

    # ---------------------------------------------------------------- desenho
    def later(self):
        if self._job is None:
            self._job = self.root.after(30, self._run)

    def _run(self):
        self._job = None
        self._draw()

    def text_changed(self):
        """O rodapé mudou de altura? Refaz a divisão da tela."""
        if self._size and self._foot_height(self._size[0]) != self._foot:
            self._size = None
            self.later()

    def _foot_height(self, w):
        sw = self.side_width(w)
        self.cv.itemconfigure(self.status.id, width=max(200, w - sw - round(52 * self.k)))
        b = self.cv.bbox(self.status.id)
        return max(round(20 * self.k), (b[3] - b[1]) if b else 0)

    def side_width(self, w):
        return round((212 if w >= 1120 * self.k else 178) * self.k)

    def _photo(self, key, im):
        self._ph[key] = p = ui.photo(im)
        return p

    def _colors(self):
        cur = self.cur.group if self.cur else ""
        for g, (img, txt) in self.nav.items():
            on, over = g == cur, self.over == ("nav", g)
            c = GOLD_HI if on else GOLD if over else FG
            self.cv.itemconfigure(txt, fill=c)
            key = ("g", g, on or over)
            if key not in self._ph:
                self._photo(key, ui.glyph(g, round(20 * self.k), "#ffd58f" if on or over else "#8f836c"))
            self.cv.itemconfigure(img, image=self._ph[key])
        for i, p in enumerate(self.group_pages(cur)):
            t = f"tab{i}"
            self.cv.itemconfigure(t, fill=GOLD_HI if p is self.cur else GOLD if self.over == ("tab", i) else MUTED)
        if self.update.command:
            c = self.update.cget("fg")
            if c in (MUTED, FG):
                self.update.configure(fg=FG if self.over == ("upd",) else MUTED)

    def _draw(self):
        cv, k = self.cv, self.k
        w, h = cv.winfo_width(), cv.winfo_height()
        if w < 50 or h < 50 or self.cur is None or self._size == (w, h):
            return
        self._size = (w, h)
        z = lambda v: round(v * k)
        small = h < z(760)
        sw = self.side_width(w)
        pages = self.group_pages(self.cur.group)
        top = z(62 if small else 92) + (z(32) if len(pages) > 1 else 0)
        self._foot = self._foot_height(w)
        x0, x1, y0, y1 = sw + z(14), w - z(14), top, h - self._foot - z(12)

        # fundo + faixa do menu
        im = ui.texture(w, h).convert("RGBA")
        side = Image.new("L", (sw, 1))
        side.putdata([int(150 - 70 * x / sw) for x in range(sw)])
        shade = Image.new("RGBA", (sw, h), (0, 0, 0, 0))
        shade.putalpha(side.resize((sw, h)))
        im.alpha_composite(shade)
        im.paste((90, 71, 39, 255), (sw, 0, sw + max(1, z(1)), h))
        # emblema, plaquinha do título e painéis
        em = ui.art("emblem", k * (0.72 if small else 1.0) * min(1, sw / z(200)))
        im.alpha_composite(em, ((sw - em.width) // 2, z(8)))
        cx = (sw + w) // 2
        pk = k * (0.72 if small else max(0.72, min(1.0, (w - sw) / z(980))))
        pl = ui.art("plaque", pk)
        px, py = cx - pl.width // 2, z(4 if small else 6)
        im.alpha_composite(pl, (max(sw, px), py))
        cv.coords(self.title, cx, py + round(46 * pk))
        cv.itemconfigure(self.title, text=dict(GROUPS)[self.cur.group],
                         font=(self.f_title[0], 13 if small else 14, "bold"))
        rects = self._rects(x0, y0, x1, y1)
        for a, b, c, d in rects:
            p = ui.panel(c - a, d - b, k)
            im.alpha_composite(p, (a, b))
        cv.itemconfigure(self.bg, image=self._photo("bg", im.convert("RGB")))
        inset = z(24)
        for it, fr, (a, b, c, d) in zip(self.cur.items, self.cur.frames, rects):
            cv.coords(it, a + inset, b + inset)
            cv.itemconfigure(it, width=max(10, c - a - 2 * inset), height=max(10, d - b - 2 * inset), state="normal")

        # menu
        self.hot = []
        y = z(8) + em.height + z(12)
        cv.coords(self.name, sw // 2, y)
        for _, txt in self.nav.values():
            cv.itemconfigure(txt, font=(self.f_nav[0], 10 if sw < z(200) else 12))
        step = z(38 if small else 50)
        y += z(20 if small else 28) + step // 2
        bottom = h - z(60)
        for g, _t in GROUPS:
            yy = bottom - step // 2 - z(12) if g == "set" else y
            img, txt = self.nav[g]
            cv.coords(img, z(40), yy)
            cv.coords(txt, z(62), yy)
            if g == self.cur.group:
                cv.itemconfigure(self.navsel, image=self._photo("nav", ui.nine("nav_on", sw - z(20), z(44), k)))
                cv.coords(self.navsel, z(10), yy)
            self.hot.append((z(10), yy - step // 2, sw - z(10), yy + step // 2, ("nav", g), lambda g=g: self.show(g)))
            y += step if g != "set" else 0
        cv.itemconfigure(self.update.id, width=sw - z(16))
        cv.coords(self.follow, sw // 2, bottom + z(4))
        cv.coords(self.update.id, sw // 2, bottom + z(32))
        self.hot.append((0, bottom + z(18), sw, h, ("upd",),
                         lambda: self.update.command() if self.update.enabled else None))

        # telas do mesmo grupo
        cv.delete("subtab")
        if len(pages) > 1:
            f = tkfont.Font(root=self.root, font=self.f_tab)
            ws = [f.measure(p.title) + z(38) for p in pages]
            x, ty = cx - (sum(ws) + z(8) * (len(ws) - 1)) // 2, top - z(17)
            for i, (p, pw) in enumerate(zip(pages, ws)):
                on = p is self.cur
                ph = self._photo(("tab", i), ui.nine("row_on" if on else "row", pw, z(28), 0.7 * k))
                cv.create_image(x, ty, image=ph, anchor="w", tags="subtab")
                cv.create_text(x + pw // 2, ty, text=p.title, font=self.f_tab, tags=("subtab", f"tab{i}"))
                self.hot.append((x, ty - z(14), x + pw, ty + z(14), ("tab", i), lambda p=p: self.show(p)))
                x += pw + z(8)
        # cabeçalho: build e etapa à esquerda, resistências à direita
        plate = round(125 * pk)
        room = cx - plate - (sw + z(16)) - z(10)
        for i, (wd, it) in enumerate(self.head):
            cv.coords(it, sw + z(16), z((2 if small else 14) + i * (28 if small else 32)))
            cv.itemconfigure(it, width=max(z(110), min(room, z(300))))
        self._place_res(w, z(20 if small else 28))
        cv.coords(self.status.id, sw + z(20), h - z(7))
        self._colors()
        cv.tag_raise(self.status.id)

    def _rects(self, x0, y0, x1, y1):
        if len(self.cur.frames) == 1:
            return [(x0, y0, x1, y1)]
        z, gap = self.k, round(6 * self.k)
        lw = min(round(640 * z), round((x1 - x0) * 0.47), round(max(500 * z, (y1 - y0) * 0.8)))
        return [(x0, y0, x0 + lw, y1), (x0 + lw + gap, y0, x1, y1)]

    # ---------------------------------------------------------------- cabeçalho
    def add_head(self, widget):
        self.head.append((widget, self.cv.create_window(0, 0, window=widget, anchor="nw")))

    def set_res(self, items):
        """items: [(nome, texto, cor)] das resistências (vazio = não mostra)."""
        self.cv.delete("res")
        self.res = list(items)
        if self._size:
            self._place_res(self._size[0], round((20 if self._size[1] < 760 * self.k else 28) * self.k))

    def _place_res(self, w, y):
        self.cv.delete("res")
        z = lambda v: round(v * self.k)
        for i, (name, text, color) in enumerate(self.res):
            col, row = i % 2, i // 2
            x = w - z(22) - (z(92) if col == 0 else 0)
            t = self.cv.create_text(x, y + z(19) * row, text=text, anchor="e", fill=color, tags="res",
                                    font=("Segoe UI", 10, "bold"))
            b = self.cv.bbox(t)
            self.cv.create_text(b[0] - z(4), y + z(19) * row, text=name, anchor="e", fill=MUTED, tags="res",
                                font=("Segoe UI", 9))

"""Tela Comprar: o boneco com o que você usa (clique numa peça), as opções da busca e os anúncios achados."""
import tkinter as tk
from tkinter import font as tkfont, ttk

from PIL import ImageFilter

import build_loader
import layout
import pob_calc
import theme
import ui
from theme import BG, CARD, FG, GOLD, MUTED

ALL = "Todos os slots"
NOUN = {"Weapon": "arma", "Offhand": "mão secundária", "Helm": "elmo", "BodyArmour": "peitoral", "Gloves": "luvas",
        "Boots": "botas", "Amulet": "amuleto", "Ring": "anel", "Belt": "cinto", "Charm": "charm", "Jewel": "joias"}
NO_DEFENCE = ("Ring", "Amulet", "Belt", "Charm", "Jewel", "Weapon")     # peças sem armadura/evasão/escudo
# lugar de cada peça no desenho de 460 x 484: (x, y, largura, altura, ícone de linha)
SPOTS = {"Weapon": (6, 50, 108, 204, "arma"), "Helm": (180, 2, 100, 104, "elmo"),
         "Offhand": (346, 50, 108, 204, "foco"), "BodyArmour": (180, 114, 100, 156, "peito"),
         "Amulet": (283, 120, 60, 64, "amul"), "Ring1": (117, 198, 60, 64, "anel"),
         "Ring2": (283, 198, 60, 64, "anel"), "Ring3": (117, 120, 60, 64, "anel"),
         "Gloves": (58, 282, 108, 104, "luva"), "Belt": (176, 282, 108, 66, "cinto"),
         "Boots": (294, 282, 108, 104, "bota")}
SMALL_Y, SMALL_W, SMALL_H = 404, 58, 58
W, H = 460, 484


def score_color(n):
    return theme.GOOD if n >= 60 else "#f3b765" if n >= 40 else theme.BAD


class Choice:
    """A peça escolhida: tem o get/set e ["values"] de um Combobox, mas quem mostra é o boneco."""

    def __init__(self, changed):
        self.v, self.values, self.changed = ALL, [ALL], changed

    def get(self):
        return self.v

    def set(self, v):
        self.v = v
        self.changed()

    def __setitem__(self, k, v):
        self.values = list(v)

    def __getitem__(self, k):
        return self.values


class Doll(tk.Canvas):
    def __init__(self, page, parent):
        super().__init__(parent, bg=BG, highlightthickness=0, bd=0, width=10, height=10)
        self.page, self.app = page, page.app
        self.set, self.hot, self.ph, self.over, self._job = 1, [], {}, None, None
        self.bind("<Configure>", lambda e: self.later())
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", self._move)
        self.bind("<Leave>", lambda e: self._hover(None))

    def later(self):
        if self._job is None:
            self._job = self.after(30, self._run)

    def _run(self):
        self._job = None
        self.draw()

    def _hit(self, e):
        return next((h for h in reversed(self.hot) if h[0] <= e.x < h[2] and h[1] <= e.y < h[3]), None)

    def _move(self, e):
        self._hover(self._hit(e))

    def _hover(self, h):
        key = h[4] if h else None
        if key != self.over:
            self.over = key
            self.configure(cursor="hand2" if h and h[5] else "")
            self.page.hint.configure(text=h[6] if h else self.page.HINT)
            self.later()

    def _click(self, e):
        h = self._hit(e)
        if h and h[5]:
            h[5]()

    def _photo(self, im):
        p = ui.photo(im)
        self.ph[len(self.ph)] = p
        return p

    def draw(self):
        cw, ch = self.winfo_width(), self.winfo_height()
        if cw < 40 or ch < 40:
            return
        k = layout.scale(self)
        d = min(cw / W, ch / H, 1.25 * k)
        ox, oy = (cw - W * d) / 2, (ch - H * d) / 2
        self.delete("all")
        self.ph, self.hot = {}, []
        spots, sets = self.page.pieces(self.set)
        if self.set not in sets:
            self.set = 1
        small = ("Segoe UI", max(8, min(10, round(9 * d / k))))
        for i, n in enumerate(sets if len(sets) > 1 else []):       # conjunto de armas
            w, h = round(40 * d), round(30 * d)
            x, y = round(ox + (12 + 45 * i) * d), round(oy + 8 * d)
            on = n == self.set
            self.create_image(x, y, anchor="nw", image=self._photo(ui.nine("row_on" if on else "row", w, h, 0.7 * d)))
            self.create_text(x + w // 2, y + h // 2, text="I" * n, fill="#ffe2a6" if on else MUTED,
                             font=theme.title_font(max(8, round(10 * d / k)), False))
            self.hot.append((x, y, x + w, y + h, ("set", n), lambda n=n: self._pick_set(n),
                             f"Conjunto de armas {n}"))
        cur = self.app.scan_slot_cb.get()
        for p in spots:
            x, y, w, h = p["at"]
            x, y, w, h = round(ox + x * d), round(oy + y * d), round(w * d), round(h * d)
            on, dim = p["choice"] == cur and p["choice"], not p["choice"]
            over = self.over == p["key"] and not dim
            if on:
                g = round(9 * d)
                glow = ui.Image.new("L", (w + 4 * g, h + 4 * g), 0)
                glow.paste(120, (2 * g, 2 * g, w + 2 * g, h + 2 * g))
                glow = glow.filter(ImageFilter.GaussianBlur(g * 0.8))
                im = ui.Image.new("RGBA", glow.size, (226, 126, 40, 255))
                im.putalpha(glow)
                self.create_image(x - 2 * g, y - 2 * g, anchor="nw", image=self._photo(im))
            im = ui.nine("slot_on" if on else "slot", w, h, (0.95 if w > 70 * d else 0.66) * d,
                         1.45 if over and not on else 0.6 if dim else 1.0).copy()
            pic, own = p["image"], p["owned"]
            if pic is not None:
                m = round((9 if w > 70 * d else 6) * d)
                pic = pic.copy()
                f = min((w - 2 * m) / pic.width, (h - 2 * m) / pic.height, 1.15 * d)
                pic = pic.resize((max(1, round(pic.width * f)), max(1, round(pic.height * f))), ui.Image.LANCZOS)
                if not own:                                  # o que o guia pede e você ainda não tem: apagado
                    pic.putalpha(pic.getchannel("A").point(lambda v: v * 32 // 100))
                im.alpha_composite(pic, ((w - pic.width) // 2, (h - pic.height) // 2))
            else:
                s = max(12, round(min(w, h) * 0.42))
                im.alpha_composite(ui.glyph(p["glyph"], s, "#4e4636" if dim else "#8f8468"),
                                   ((w - s) // 2, (h - s) // 2))
            self.create_image(x, y, anchor="nw", image=self._photo(im))
            if p["score"] is not None:
                rx, ry = round(14 * min(k, d * 1.1)), round(10 * min(k, d * 1.1))
                bx, by = x + w - rx, y + h - ry
                self.create_oval(bx - rx, by - ry, bx + rx, by + ry, fill="#0b0907", outline="#6b5a38")
                self.create_text(bx, by, text=str(p["score"]), fill=score_color(p["score"]),
                                 font=("Segoe UI", max(8, min(10, round(9.5 * d / k))), "bold"))
            self.hot.append((x, y, x + w, y + h, p["key"],
                             (lambda c=p["choice"]: self.page.pick(c)) if p["choice"] else None, p["tip"]))
        for x, text in self.page.small_titles:
            self.create_text(ox + x * d, oy + (SMALL_Y + SMALL_H + 11) * d, text=text, fill=MUTED, font=small)

    def _pick_set(self, n):
        self.set = n
        # quem estava numa arma passa para a mesma posição do outro conjunto
        for p in self.page.pieces(n)[0]:
            if p["key"] in ("Weapon", "Offhand") and self.page.weapon_key == p["key"] and p["choice"]:
                self.page.pick(p["choice"])
                return
        self.draw()


class Cards(tk.Canvas):
    """Lista de anúncios em cartões. Tem o básico de um Treeview: insert, delete, get_children, item, selection."""

    def __init__(self, parent, icons, empty=""):
        super().__init__(parent, bg=BG, highlightthickness=0, bd=0, height=60, width=10, takefocus=1)
        self.icons, self.empty = icons, empty
        self.rows, self.order, self.sel, self.n = {}, [], None, 0
        self.ph, self._job = {}, None
        k = self.k = layout.scale(self)
        self.rh, self.gap = round(60 * k), round(5 * k)
        self.f_name = tkfont.Font(root=self, family=theme.TITLE_FONT[0], size=11, weight="bold")
        self.f_txt = tkfont.Font(root=self, family="Segoe UI", size=9)
        self.f_price = tkfont.Font(root=self, family="Segoe UI", size=10, weight="bold")
        self.f_score = tkfont.Font(root=self, family="Segoe UI", size=14, weight="bold")
        self.bind("<Configure>", lambda e: self.later())
        self.bind("<Button-1>", self._click)
        self.bind("<Double-1>", lambda e: self.identify_row(e.y) and self.event_generate("<<Open>>"))
        self.bind("<Return>", lambda e: self.sel and self.event_generate("<<Open>>"))
        self.bind("<Up>", lambda e: self._step(-1))
        self.bind("<Down>", lambda e: self._step(1))
        self.bind("<MouseWheel>", self._wheel)

    def insert(self, _parent, _index, values=(), tags=(), card=None):
        self.n += 1
        iid = f"I{self.n:03X}"
        self.rows[iid] = {"values": tuple(values), "tags": tuple(tags), "card": card or {}}
        self.order.append(iid)
        self.later()
        return iid

    def delete(self, *iids):
        """Linhas (I…) saem da lista; o resto são itens do próprio Canvas."""
        mine = [i for i in iids if i in self.rows]
        for i in mine:
            del self.rows[i]
        if mine:
            self.order = [i for i in self.order if i in self.rows]
            self.sel = self.sel if self.sel in self.rows else None
            self.later()
        rest = [i for i in iids if i not in mine]
        if rest:
            super().delete(*rest)

    def get_children(self, *_):
        return tuple(self.order)

    def item(self, iid, **_):
        return self.rows[iid]

    def selection(self):
        return (self.sel,) if self.sel else ()

    def selection_set(self, iid):
        if iid != self.sel:
            self.sel = iid
            self.later()
            self.event_generate("<<TreeviewSelect>>")

    def identify_row(self, y):
        i = int(self.canvasy(y) // (self.rh + self.gap))
        return self.order[i] if 0 <= i < len(self.order) else ""

    def _click(self, e):
        self.focus_set()
        iid = self.identify_row(e.y)
        if iid:
            self.selection_set(iid)

    def _step(self, d):
        if not self.order:
            return "break"
        i = self.order.index(self.sel) + d if self.sel else 0
        i = max(0, min(len(self.order) - 1, i))
        self.selection_set(self.order[i])
        y, total = i * (self.rh + self.gap), len(self.order) * (self.rh + self.gap)
        if not self.canvasy(0) <= y <= self.canvasy(0) + self.winfo_height() - self.rh:
            self.yview_moveto(max(0, y - self.winfo_height() // 2) / total)
        return "break"

    def _wheel(self, e):
        if len(self.order) * (self.rh + self.gap) > self.winfo_height():
            self.yview_scroll(-1 if e.delta > 0 else 1, "units")
        return "break"

    def later(self):
        if self._job is None:
            self._job = self.after(20, self._run)

    def _run(self):
        self._job = None
        self.draw()

    def _fit(self, text, font, room):
        if font.measure(text) <= room:
            return text
        lo, hi = 0, len(text)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if font.measure(text[:mid] + "…") <= room:
                lo = mid
            else:
                hi = mid - 1
        return text[:lo].rstrip(" ,·") + "…"

    def draw(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 60:
            return
        super().delete("all")
        z = lambda v: round(v * self.k)
        self.ph = {}

        def photo(key, make):
            if key not in self.ph:
                self.ph[key] = ui.photo(make())
            return self.ph[key]
        self.configure(yscrollincrement=self.rh + self.gap,
                       scrollregion=(0, 0, w, max(1, len(self.order) * (self.rh + self.gap))))
        if not self.order:
            self.create_text(w // 2, max(z(30), h // 2), text=self.empty, fill=MUTED, width=w - z(40),
                             justify="center", font=self.f_txt)
            return
        for i, iid in enumerate(self.order):
            r = self.rows[iid]
            c, y, on, gone = r["card"], i * (self.rh + self.gap), iid == self.sel, "gone" in r["tags"]
            self.create_image(0, y, anchor="nw", image=photo(("bg", on), lambda: ui.nine(
                "row_on" if on else "row", w, self.rh, 0.9 * self.k)))
            pic = self.icons.by_url(c.get("icon"))
            if pic is not None:
                def fit(pic=pic):
                    f = min(z(44) / pic.width, z(46) / pic.height)
                    return pic.resize((max(1, round(pic.width * f)), max(1, round(pic.height * f))),
                                      ui.Image.LANCZOS)
                self.create_image(z(34), y + self.rh // 2, image=photo(("pic", c["icon"]), fit))
            my, mid = y + self.rh // 2, z(11)
            self.create_text(w - z(14), my, anchor="e", text=str(c.get("score", "")), font=self.f_score,
                             fill=MUTED if gone else score_color(c.get("score", 0)))
            px = w - z(14) - max(z(34), self.f_score.measure("100")) - z(8)
            self.create_text(px, my - mid, anchor="e", text=c.get("price", ""), font=self.f_price,
                             fill=MUTED if gone else GOLD)
            self.create_text(px, my + mid, anchor="e", text=c.get("sub", ""), font=self.f_txt, fill=MUTED)
            room = px - max(self.f_price.measure(c.get("price", "")), self.f_txt.measure(c.get("sub", ""))) - z(74)
            name = self._fit(c.get("name", ""), self.f_name, room)
            t = self.create_text(z(64), my - mid, anchor="w", text=name, font=self.f_name,
                                 fill=MUTED if gone else c.get("color", FG))
            left = room - self.f_name.measure(name) - z(10)
            if c.get("where") and left > z(50):
                self.create_text(self.bbox(t)[2] + z(8), my - mid, anchor="w", font=self.f_txt,
                                 fill="#ffd58f" if "pick" in r["tags"] else MUTED,
                                 text=self._fit(c["where"], self.f_txt, left))
            self.create_text(z(64), my + mid, anchor="w", font=self.f_txt, fill=MUTED if gone else FG,
                             text=self._fit(c.get("what", ""), self.f_txt, room))


class BuyPage:
    HINT = "Clique numa peça para procurar. O número é a nota do que você usa hoje."

    def __init__(self, app, left, right, choices):
        """choices: as listas de opções que moram no main (moedas, ordens)."""
        self.app, self.weapon_key, self.small_titles = app, None, []
        app.scan_slot_cb = Choice(self._changed)
        # ---- boneco
        b = ttk.Button(left, text="Procurar para todas as peças", command=lambda: self.pick(ALL))
        b.pack(side="bottom", pady=(4, 0))
        self.hint = tk.Label(left, text=self.HINT, bg=BG, fg=MUTED, font=("Segoe UI", 9))
        layout.autowrap(self.hint).pack(side="bottom", fill="x", pady=(2, 0))
        self.hint.configure(justify="center", anchor="center", height=2)
        self.doll = Doll(self, left)
        self.doll.pack(fill="both", expand=True)
        # ---- lado direito: opções ou resultados
        head = tk.Frame(right, bg=BG)
        head.pack(fill="x", padx=(12, 12))
        self.btns = tk.Frame(head, bg=BG)
        self.btns.pack(side="right", anchor="n", pady=(6, 0))
        self.title = tk.Label(head, text="", bg=BG, fg=GOLD, font=theme.title_font(16), anchor="w", justify="left")
        layout.autowrap(self.title).pack(fill="x")
        self.sub = tk.Label(head, text="", bg=BG, fg=FG, font=("Segoe UI", 10))
        layout.autowrap(self.sub).pack(fill="x", pady=(1, 2))
        self.opts, self.res = tk.Frame(right, bg=BG), tk.Frame(right, bg=BG)
        self.back_btn = ttk.Button(self.btns, text="Mudar busca", command=self.show_options)
        self.see_btn = ttk.Button(self.btns, text="Ver resultados", command=self.show_results)
        app.stop_btn = ttk.Button(self.btns, text="Parar busca", command=app.stop_scan, state="disabled")
        self._options(choices)
        self._results(choices)
        self.mode = None
        self.show_options()

    # ---------------------------------------------------------------- opções
    def _options(self, ch):
        app, cfg = self.app, self.app.cfg
        app.scan_btn = ttk.Button(self.opts, text="Procurar", command=app.run_scan, style="Go.TButton")
        app.scan_btn.pack(side="bottom", pady=(6, 0))
        area = layout.ScrollFrame(self.opts, bg=BG)
        area.pack(fill="both", expand=True, padx=(12, 6))
        body = area.body

        def label(g, text):
            tk.Label(g, text=text, bg=BG, fg=MUTED).pack(side="left")
        self.def_box = tk.Frame(body, bg=BG)
        self.def_box.pack(fill="x")
        theme.section(self.def_box, "Defesa", first=True)
        fl = layout.Flow(self.def_box, bg=BG)
        fl.pack(fill="x")
        app.def_vars = {}
        for d in build_loader.DEF_TYPES:
            v = app.def_vars[d] = tk.BooleanVar(value=False)
            theme.check(fl.group(), text=build_loader.DEF_PT[d], variable=v, command=app._on_defence,
                        font=("Segoe UI", 10)).pack(side="left")
        self.def_anchor = tk.Frame(body, bg=BG)
        self.def_anchor.pack(fill="x")
        theme.section(body, "Preço e nível")
        fl = layout.Flow(body, bg=BG, vgap=7)
        fl.pack(fill="x")
        g = fl.group()
        label(g, "Até (ex)")
        app.budget_var = tk.StringVar(value=str(cfg.get("scan_budget_exalted", 10)))
        ttk.Entry(g, textvariable=app.budget_var, width=7).pack(side="left", padx=(6, 0))
        g = fl.group()
        label(g, "Pagar com")
        cur = ch["currencies"]
        app.cur_cb = ttk.Combobox(g, state="readonly", width=32, values=[n for n, _ in cur])
        app.cur_cb.set(next((n for n, v in cur if v == cfg.get("scan_currency")), cur[0][0]))
        app.cur_cb.pack(side="left", padx=(6, 0))
        # nível exigido pelo item: o mínimo corta bases de nível baixo (pouca armadura/evasão);
        # o máximo é o seu nível (segue o jogo pelo log)
        g = fl.group()
        label(g, "Nível de")
        app.minlevel_var = tk.StringVar(value=str(cfg.get("scan_min_level", "")))
        ttk.Entry(g, textvariable=app.minlevel_var, width=4).pack(side="left", padx=6)
        label(g, "até")
        app.level_var = tk.StringVar(value=str(cfg.get("char_level", "")))
        ttk.Entry(g, textvariable=app.level_var, width=4).pack(side="left", padx=(6, 0))
        g = fl.group()
        label(g, "Anúncios por peça")
        app.depth_cb = ttk.Combobox(g, state="readonly", width=4, values=["20", "40", "60", "100"])
        app.depth_cb.set(str(cfg.get("scan_depth", 20)))
        app.depth_cb.pack(side="left", padx=(6, 0))

        theme.section(body, "Opções")
        fl = layout.Flow(body, bg=BG)
        fl.pack(fill="x")

        def opt(text, key, default, **kw):
            v = tk.BooleanVar(value=bool(cfg.get(key, default)))
            c = theme.check(fl.group(), text=text, variable=v, font=("Segoe UI", 10), **kw)
            c.pack(side="left")
            return v, c
        # filtro da lista (não precisa procurar de novo): esconde o que deixa o personagem pior
        app.only_better_var, _ = opt("Só o que melhora meu personagem", "scan_only_better", False,
                                     command=app._on_only_better)
        app.keep_uniques_var, _ = opt("Manter os únicos que uso", "scan_keep_uniques", True)
        app.use_gear_var, _ = opt("Considerar meu equipamento", "scan_use_gear", True)
        app.pob_before_scan_var, _ = opt("Atualizar pelo PoB antes", "scan_update_pob", True)
        app.in_person_var, _ = opt("Incluir venda por mensagem", "scan_in_person", False)
        # joias para os espaços que o personagem tem na árvore (e dentro de itens), contados pelo PoB
        app.jewel_table = None                    # quanto cada mod de joia rende (para avaliar joia dropada)
        app.jewel_sockets = None                  # None = ainda não sabemos (PoB sem build)
        app.jewels_var, app.jewels_chk = opt("Buscar joias", "scan_jewels", True)

    # ---------------------------------------------------------------- resultados
    def _results(self, ch):
        app, cfg = self.app, self.app.cfg
        redraw = lambda _e=None: app.render_scan()

        def combo(g, text, width, values, value, cmd):
            tk.Label(g, text=text, bg=BG, fg=MUTED).pack(side="left")
            cb = ttk.Combobox(g, state="readonly", width=width, values=values)
            cb.set(value)
            cb.pack(side="left", padx=(6, 0))
            cb.bind("<<ComboboxSelected>>", lambda e: cmd())
            return cb
        f1 = layout.Flow(self.res, bg=BG)
        f1.pack(fill="x", padx=12, pady=(0, 6))
        app.sort_cb = combo(f1.group(), "Ordenar por", 15, list(ch["sorts"]), cfg.get("scan_sort", "Custo-benefício"),
                            app.render_scan)
        app.topn_cb = combo(f1.group(), "Mostrar por peça", 6, ["3", "5", "10", "Todos"], str(cfg.get("scan_top", "5")),
                            app.render_scan)
        g = f1.group()
        self.more_btn = ttk.Button(g, text="Mais filtros", command=self._toggle_more)
        self.more_btn.pack(side="left")
        self.more = layout.Flow(self.res, bg=BG, vgap=6)
        app.filter_slot_cb = combo(self.more.group(), "Peça", 18, ["Todos"], "Todos", app.render_scan)
        g = self.more.group()
        tk.Label(g, text="Nota de", bg=BG, fg=MUTED).pack(side="left")
        app.minscore_var = tk.StringVar(value=str(cfg.get("scan_min_score", 40)))
        app.maxscore_var = tk.StringVar(value="100")
        app.minprice_var, app.maxprice_var = tk.StringVar(value=""), tk.StringVar(value="")

        def num(g, var, spin):
            e = (ttk.Spinbox(g, from_=0, to=100, increment=5, textvariable=var, width=4, command=app.render_scan)
                 if spin else ttk.Entry(g, textvariable=var, width=6))
            e.pack(side="left", padx=6)
            e.bind("<KeyRelease>", redraw)
        num(g, app.minscore_var, True)
        tk.Label(g, text="até", bg=BG, fg=MUTED).pack(side="left")
        num(g, app.maxscore_var, True)
        g = self.more.group()
        tk.Label(g, text="Preço (ex) de", bg=BG, fg=MUTED).pack(side="left")
        num(g, app.minprice_var, False)
        tk.Label(g, text="até", bg=BG, fg=MUTED).pack(side="left")
        num(g, app.maxprice_var, False)
        pob_calc.FOCUS = cfg.get("scan_focus", "equilibrado")
        if pob_calc.FOCUS not in pob_calc.FOCUS_NAMES:
            pob_calc.FOCUS = "equilibrado"
        app.focus_cb = combo(self.more.group(), "Prioridade", 14, list(pob_calc.FOCUS_NAMES.values()),
                             pob_calc.FOCUS_NAMES[pob_calc.FOCUS], app._on_focus)
        theme.check(self.more.group(), text="Só o que melhora meu personagem", variable=app.only_better_var,
                    command=app._on_only_better).pack(side="left")

        # o detalhe fica preso embaixo e a lista usa toda a altura que sobra
        foot = tk.Frame(self.res, bg=BG)
        foot.pack(fill="x", side="bottom", padx=12)
        self.open_btn = ttk.Button(foot, text="Abrir no trade", style="Go.TButton", state="disabled",
                                   command=app.open_selected)
        self.open_btn.pack(side="bottom", pady=(4, 0))
        app.scan_detail = tk.Text(foot, bg=CARD, fg=FG, relief="flat", wrap="word", height=8, font=("Segoe UI", 9),
                                  padx=10, pady=6, highlightthickness=1, highlightbackground=theme.BRONZE)
        app.scan_detail.pack(fill="x", pady=(6, 0))
        app.scan_detail.tag_configure("name", font=theme.title_font(11))
        app.scan_detail.tag_configure("mod", foreground="#b3b9ff")
        mid = tk.Frame(self.res, bg=BG)
        mid.pack(fill="both", expand=True, padx=(12, 4))
        app.scan_tree = Cards(mid, app.icons)
        sb = ttk.Scrollbar(mid, orient="vertical", command=app.scan_tree.yview)

        def scrolled(a, b):
            sb.set(a, b)
            if float(a) <= 0 and float(b) >= 1:
                sb.pack_forget()
            elif not sb.winfo_manager():
                sb.pack(side="right", fill="y", before=app.scan_tree)
        app.scan_tree.configure(yscrollcommand=scrolled)
        app.scan_tree.pack(side="left", fill="both", expand=True)
        app.scan_tree.bind("<<Open>>", lambda e: app.open_selected())
        app.scan_tree.bind("<<TreeviewSelect>>", app._on_scan_select)
        layout.fit_rows(self.res, app.scan_detail, 0.2, 3, 10)

    def _toggle_more(self):
        if self.more.winfo_manager():
            self.more.pack_forget()
            self.more_btn.configure(text="Mais filtros")
        else:
            self.more.pack(fill="x", padx=12, pady=(0, 6), after=self.res.winfo_children()[0])
            self.more_btn.configure(text="Menos filtros")

    # ---------------------------------------------------------------- o que mostrar
    def show_options(self):
        self._mode("opts")

    def show_results(self):
        self._mode("res")

    def _mode(self, m):
        self.mode = m
        self.res.pack_forget()
        self.opts.pack_forget()
        (self.res if m == "res" else self.opts).pack(fill="both", expand=True)
        self.refresh()

    def pick(self, choice):
        self.app.scan_slot_cb.set(choice)
        if self.app._scan_stop is None:          # com uma busca andando, continua vendo os resultados dela
            self.show_options()

    def _changed(self):
        if hasattr(self, "mode"):
            self.refresh()

    def _model(self, choice):
        """A peça do guia dessa escolha (None = todas as peças ou joias dos espaços)."""
        if not self.app.profile:
            return None
        return next((bi for bi, c in self.app.scan_choices() if c == choice), None)

    def refresh(self):
        """Título, frase e botões conforme a peça escolhida e o que está na tela."""
        app = self.app
        choice = app.scan_slot_cb.get()
        bi = self._model(choice)
        slot = bi.slot if bi else "Jewel" if choice.startswith("Joias") else ""
        self.weapon_key = slot if slot in ("Weapon", "Offhand") else None
        busy = app._scan_stop is not None
        noun = NOUN.get(slot, "tudo")
        if bi and slot in ("Weapon", "Offhand", "Ring"):
            noun = bi.label.lower()
        have = self._equipped(bi) if bi else None
        if self.mode == "opts":
            self.title.configure(text=f"Procurar {noun}" if slot else "Procurar para todas as peças")
            if have:
                n = app.gear_scores.get(id(have))
                text = f"Você usa {have.display_name}" + (f", nota {n}." if n is not None else ".")
                if (have.rarity or "") == "Unique" and app.keep_uniques_var.get():
                    text += " É um único: desmarque \"Manter os únicos que uso\" para buscar troca."
            elif slot == "Jewel" and not bi:
                text = "Joias para os espaços livres da sua árvore, com os pesos do seu personagem."
            elif bi:
                text = ("Você não tem nada registrado aqui." if app.gear.all_slots else
                        "Carregue seu personagem em Personagem para comparar com o que você usa.")
            else:
                text = "Uma busca por peça do guia. O trade limita as buscas, então leva alguns minutos."
            self.sub.configure(text=text)
            app.scan_btn.configure(text=f"Procurar {noun}")
        else:
            total = len(app.scan_results)
            name = app.scan_what or "Resultados"
            self.title.configure(text=name)
            self.sub.configure(text=(app.scan_progress or "Procurando…") if busy else
                               f"{total} anúncio(s) que servem para a build. Duplo clique abre no trade." if total else
                               "Nada que sirva dentro do preço. Tente mudar a busca.")
        app.scan_tree.empty = ("Procurando… os anúncios aparecem aqui." if busy else
                               "Nenhum anúncio passou nos filtros." if app.scan_results else "Nenhum anúncio achado.")
        app.scan_tree.later()
        no_def = slot in NO_DEFENCE
        if no_def and self.def_box.winfo_manager():
            self.def_box.pack_forget()
        elif not no_def and not self.def_box.winfo_manager():
            self.def_box.pack(fill="x", before=self.def_anchor)
        for b, on in ((app.stop_btn, busy), (self.back_btn, self.mode == "res" and not busy),
                      (self.see_btn, self.mode == "opts" and (busy or bool(app.scan_results)))):
            b.pack_forget()
            if on:
                b.pack(side="right", padx=(6, 0))
        self.doll.later()

    # ---------------------------------------------------------------- peças do boneco
    def _equipped(self, bi):
        try:
            lst = self.app.gear.equipped_for(bi)
        except Exception:
            return None
        return lst[0] if lst else None

    def _piece(self, key, at, glyph, bi, choice, item=None):
        app = self.app
        it = item or (self._equipped(bi) if bi else None)
        if it is not None:
            uniq = it.rarity == "Unique"
            pic = app.icons.by_name((it.name if uniq else it.base) or it.base, it.slot or (bi.slot if bi else ""), uniq)
            tip = it.display_name + ("" if choice else " (o guia não pede nada aqui)")
        elif bi is not None:
            pic = app.icons.by_name(bi.unique or bi.base, bi.slot, bool(bi.unique))
            tip = f"{bi.label}: o guia pede {bi.unique or bi.base}"
        else:
            pic, tip = None, "O guia não pede nada aqui"
        score = app.gear_scores.get(id(it)) if it is not None else None
        if it is not None and it.rarity == "Unique" and not score:
            score = None                         # único que o guia não pede: a nota não diz se ele é bom
        return {"key": key, "at": at, "glyph": glyph, "choice": choice, "image": pic, "owned": it is not None,
                "score": score, "tip": tip}

    def pieces(self, weapon_set):
        """(peças para desenhar, conjuntos de armas que existem)"""
        app = self.app
        pairs = app.scan_choices() if app.profile else []
        by_inv = {bi.inventory_id: (bi, c) for bi, c in pairs}
        sets = sorted({int(i[-1]) for i in by_inv if i[:-1] in ("Weapon", "Offhand") and i[-1] in "123"}) or [1]
        if 1 not in sets:
            sets.insert(0, 1)
        n = weapon_set if weapon_set in sets else 1
        out = []
        for key, (x, y, w, h, glyph) in SPOTS.items():
            inv = f"{key}{n}" if key in ("Weapon", "Offhand") else key if key[-1].isdigit() else f"{key}1"
            bi, choice = by_inv.get(inv, (None, ""))
            item = None
            if bi is None:                       # você usa algo que o guia não pede: aparece, mas sem busca
                slot = inv[:-1]
                fake = build_loader.BuildItem(slot=slot, inventory_id=inv)
                item = self._equipped(fake)
                if key == "Ring3" and item is None:
                    continue
            out.append(self._piece(key, (x, y, w, h), glyph, bi, choice, item))
        # joias e charms: até 3 de cada
        jew = [(bi, c) for bi, c in pairs if bi.slot == "Jewel"]
        socks = app._sockets()
        mine = app.gear.items("Jewel") if app.gear.all_slots else []
        total = len(socks) if socks else max(len(jew), len(mine))
        groups = []
        if total:
            each = app._jewel_choice() if socks else None
            row = []
            for i in range(min(3, total)):
                bi, c = jew[i] if i < len(jew) else (None, "")
                row.append((f"Jewel{i}", "joia", bi, each or c, mine[i] if i < len(mine) else None))
            groups.append((f"Joias ({total})" if total > 3 else "Joias", row))
        ch = [(bi, c) for bi, c in pairs if bi.slot == "Charm"][:3]
        cm = app.gear.items("Charm") if app.gear.all_slots else []
        if ch or cm:
            row = []
            for i in range(min(3, max(len(ch), len(cm)))):
                bi, c = ch[i] if i < len(ch) else (None, "")
                row.append((f"Charm{i}", "charm", bi, c, cm[i] if i < len(cm) else None))
            groups.append(("Charms", row))
        width = sum(len(r) * 64 - 6 for _, r in groups) + 16 * max(0, len(groups) - 1)
        x, self.small_titles = (W - width) / 2, []
        for title, row in groups:
            self.small_titles.append((x + (len(row) * 64 - 6) / 2, title))
            for key, glyph, bi, c, item in row:
                out.append(self._piece(key, (x, SMALL_Y, SMALL_W, SMALL_H), glyph, bi, c, item))
                x += 64
            x += 10
        return out, sets

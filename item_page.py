"""Tela Item: o último item lido (o que ele tem, se serve e quanto vale) e os que vieram antes dele."""
import tkinter as tk
import webbrowser
from tkinter import ttk

import layout
import swap
import theme
import ui
from buy import score_color
from theme import BG, CARD, FG, GOLD, MUTED

RARITY = {"Unique": "#e08a48", "Rare": "#f5e67e", "Magic": "#9aa4ff", "Normal": FG, "Currency": "#d8c48f",
          "Gem": "#4fc4b5"}
KEEP = 12                               # itens lembrados enquanto o programa está aberto


def calm(text):
    """"VOCÊ JÁ USA (Amuleto)" -> "Você já usa (Amuleto)": os vereditos vêm em maiúsculas por causa da janelinha."""
    head, par, tail = text.partition("(")
    return (head.capitalize() if head.isupper() else head) + par + tail


class ItemPage:
    def __init__(self, app, parent, how_to):
        self.app, self.hist, self.raw, self.url, self.ph = app, [], None, "", {}
        self.empty = tk.Frame(parent, bg=BG)
        self.empty.pack(fill="both", expand=True)
        box = tk.Frame(self.empty, bg=BG)
        box.place(relx=0.5, rely=0.42, anchor="center", relwidth=0.8)
        tk.Label(box, text="Leia um item no jogo", bg=BG, fg=GOLD, font=theme.title_font(17)).pack()
        lb = tk.Label(box, text=how_to, bg=BG, fg=FG, font=("Segoe UI", 11))
        layout.autowrap(lb).pack(fill="x", pady=(10, 0))
        lb.configure(justify="center", anchor="center")

        self.full = tk.Frame(parent, bg=BG)
        self.full.columnconfigure(0, weight=5, uniform="c")
        self.full.columnconfigure(1, weight=7, uniform="c")
        self.full.rowconfigure(0, weight=1)
        left = tk.Frame(self.full, bg=BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        right = tk.Frame(self.full, bg=BG)
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        # o item, como a janelinha do jogo
        card = tk.Frame(left, bg=CARD, highlightthickness=1, highlightbackground=theme.BRONZE)
        card.pack(fill="x", padx=(10, 0), pady=(8, 0))
        self.name = tk.Label(card, bg="#2a2010", fg=GOLD, font=theme.title_font(14), pady=5)
        layout.autowrap(self.name).pack(fill="x")
        self.name.configure(justify="center", anchor="center")
        self.pic = tk.Label(card, bg=CARD, bd=0)
        self.pic.pack(pady=(6, 0))
        self.mods = tk.Label(card, bg=CARD, fg="#b3b9ff", font=("Segoe UI", 10), pady=6)
        layout.autowrap(self.mods).pack(fill="x")
        self.mods.configure(justify="center", anchor="center")
        self.hist_box = tk.Frame(left, bg=BG)
        self.hist_box.pack(fill="both", expand=True, padx=(10, 0))
        # o conselho
        top = tk.Frame(right, bg=BG)
        top.pack(fill="x", pady=(8, 0))
        self.score = tk.Label(top, bg=BG, font=("Segoe UI", 26, "bold"))
        self.score.pack(side="right", anchor="n", padx=(10, 12))
        self.verdict = tk.Label(top, bg=BG, fg=GOLD, font=theme.title_font(17))
        layout.autowrap(self.verdict).pack(fill="x")
        self.sub = tk.Label(top, bg=BG, fg=MUTED, font=("Segoe UI", 10))
        layout.autowrap(self.sub).pack(fill="x")
        self.bar = tk.Canvas(right, bg="#0b0907", height=6, highlightthickness=1, highlightbackground=theme.BRONZE)
        self.bar.pack(fill="x", pady=(8, 8), padx=(0, 12))
        self.bar.bind("<Configure>", lambda e: self._bar())
        self.price = tk.Label(right, bg=BG, fg=GOLD, font=("Segoe UI", 11, "bold"))
        layout.autowrap(self.price).pack(fill="x")
        btns = tk.Frame(right, bg=BG)
        btns.pack(side="bottom", pady=(6, 0))
        self.trade = ttk.Button(btns, text="Abrir no trade", style="Go.TButton", command=self._open)
        self.trade.pack()
        wrap = tk.Frame(right, bg=BG)
        wrap.pack(fill="both", expand=True, pady=(6, 0))
        self.txt = tk.Text(wrap, bg=CARD, fg=FG, relief="flat", wrap="word", font=("Segoe UI", 10), padx=12, pady=8,
                           height=4, highlightthickness=1, highlightbackground=theme.BRONZE, spacing1=2)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.txt.pack(fill="both", expand=True)
        for tag, c in (("+", theme.GOOD), ("-", theme.BAD), ("i", theme.INFO), ("h", GOLD)):
            self.txt.tag_configure(tag, foreground=c)
        self.n = 0

    def _bar(self):
        w = self.bar.winfo_width()
        self.bar.delete("all")
        if self.n:
            self.bar.create_rectangle(0, 0, int(w * self.n / 100), 9, fill=score_color(self.n), width=0)

    def _open(self):
        if self.url:
            webbrowser.open(self.url)

    def show(self, ev, price_text, url=""):
        """Mostra o item. O mesmo item de novo (agora com preço) só atualiza."""
        raw = ev.item.raw
        self.hist = [h for h in self.hist if h[0].item.raw != raw]
        self.hist.insert(0, (ev, price_text, url))
        del self.hist[KEEP:]
        self._draw(ev, price_text, url)

    def _draw(self, ev, price_text, url):
        it, app = ev.item, self.app
        if not self.full.winfo_manager():
            self.empty.pack_forget()
            self.full.pack(fill="both", expand=True)
        self.raw, self.url = it.raw, url
        two = it.name and it.base and it.name != it.base
        self.name.configure(text=(f"{it.name}\n{it.base}" if two else it.display_name or "(item)"),
                            fg=RARITY.get(it.rarity, GOLD))
        info = " · ".join(x for x in (it.item_class, f"nível {it.req_level}" if it.req_level else "",
                                      f"ilvl {it.item_level}" if it.item_level else "") if x)
        self.mods.configure(text="\n".join([info] + [m.text for m in it.mods]))
        self._picture()
        gear = it.is_equipment and app.profile
        self.n = ev.score if gear else 0
        self.score.configure(text=str(ev.score) if gear else "", fg=score_color(ev.score))
        v = ev.verdicts[0] if ev.verdicts else ("Analisando…", GOLD)
        self.verdict.configure(text=calm(v[0]), fg=v[1] if v[1] != "#555" else GOLD)
        rest = "  ·  ".join(calm(t) for t, _ in ev.verdicts[1:])
        self.sub.configure(text="  ·  ".join(x for x in (rest, f"modelo do guia: {ev.compare_to}" if gear and
                                                         ev.compare_to else "") if x))
        self._bar()
        self.price.configure(text=f"Preço: {price_text}")
        self.trade.configure(state="normal" if url else "disabled")
        t = self.txt
        t.configure(state="normal")
        t.delete("1.0", "end")
        sw = getattr(ev, "swap", None)
        if sw is not None:
            tag = {"good": "+", "mid": "i", "bad": "-", "info": "i"}
            t.insert("end", f"⇄ {sw.title}\n", tag[sw.level])
            for lv, text in swap.lines(sw):
                t.insert("end", f"   {text}\n", tag[lv])
            t.insert("end", "\n")
        for sign, text in ev.reasons:
            t.insert("end", {"+": "✔ ", "-": "✘ ", "i": "• "}[sign] + text + "\n", sign)
        t.configure(state="disabled")
        self._history()

    def _picture(self):
        """Imagem do item (chega depois: o main chama de novo quando baixar)."""
        if not self.hist:
            return
        ev = next((h[0] for h in self.hist if h[0].item.raw == self.raw), None)
        it = ev.item if ev else None
        pic = None
        if it is not None and it.is_equipment and it.slot:
            uniq = it.rarity == "Unique"
            pic = self.app.icons.by_name((it.name if uniq else it.base) or it.base, it.slot, uniq)
        if pic is None:
            self.pic.configure(image="")
            self.ph["pic"] = None
            return
        k = layout.scale(self.pic)
        f = min(130 * k / pic.width, (110 if self.app.root.winfo_height() > 760 * k else 64) * k / pic.height, k)
        self.ph["pic"] = ui.photo(pic.resize((max(1, round(pic.width * f)), max(1, round(pic.height * f))),
                                             ui.Image.LANCZOS))
        self.pic.configure(image=self.ph["pic"])

    def _history(self):
        for w in self.hist_box.winfo_children():
            w.destroy()
        old = [h for h in self.hist if h[0].item.raw != self.raw]
        if not old:
            return
        theme.section(self.hist_box, "Itens lidos antes")
        for ev, price, url in old:
            row = tk.Frame(self.hist_box, bg=BG, cursor="hand2")
            row.pack(fill="x")
            n = tk.Label(row, text=ev.score if ev.item.is_equipment and self.app.profile else "", bg=BG, width=4,
                         fg=score_color(ev.score), font=("Segoe UI", 10, "bold"), anchor="e")
            n.pack(side="right")
            a = tk.Label(row, text=ev.item.display_name or "(item)", bg=BG, fg=RARITY.get(ev.item.rarity, GOLD),
                         font=("Segoe UI", 10), anchor="w")
            a.pack(side="left", fill="x", expand=True)
            for wd in (row, n, a):
                wd.bind("<Button-1>", lambda e, h=(ev, price, url): self._draw(*h))

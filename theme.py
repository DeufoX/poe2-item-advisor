"""Tema visual: cores, fontes e os estilos do ttk, com as peças desenhadas de ui.py (assets/ui)."""
import tkinter as tk
from tkinter import font as tkfont, ttk

import layout
import ui

# ---- paleta ----
BG = ui.BG              # fundo dos painéis
CARD = "#0f0d0a"        # caixas dentro deles
PANEL2 = "#241d15"      # cabeçalhos
FG = "#e4dccb"          # texto
MUTED = "#a89c85"       # texto secundário
GOLD = "#e6c98a"        # títulos
BRONZE = "#66542f"      # molduras
BRONZE_HI = "#c9a35f"   # moldura acesa
SEL = "#4a2a14"         # seleção em tabelas
GOOD, BAD, INFO = "#8fc96a", "#e8735c", "#b3bcc8"
TITLE_FONT = ("Georgia", 12, "bold")       # apply() troca pela fonte de título do programa, se ela existir

_imgs = {}              # manter referências (senão o Tk apaga as imagens)


def title_font(size, bold=True):
    return (TITLE_FONT[0], size, "bold") if bold else (TITLE_FONT[0], size)


def _img(key, im):
    if key not in _imgs:
        _imgs[key] = ui.photo(im)
    return _imgs[key]


def _pushes(style, el, name, w, h, k, art, border, extra=()):
    """Elemento de botão com as imagens de cada estado (normal, mouse em cima, apertado, desligado)."""
    z = lambda v: max(1, round(v * k))
    make = lambda tag, **kw: _img((el, tag), ui.nine(art, z(w), z(h), name, **kw))
    style.element_create(el, "image", make("n"),
                         ("disabled", make("d", light=0.55, gray=True)), ("pressed", make("p", light=0.8)),
                         ("active", make("a", light=1.3)), *extra,
                         border=(z(border[0]), z(border[1])), padding=0, sticky="nsew")


def apply(root):
    global TITLE_FONT
    TITLE_FONT = (ui.title_family(root), 12, "bold")
    k = layout.scale(root)
    z = lambda v: max(1, round(v * k))
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    # ---- botões ----
    def button(name, el, art, art_k, w, h, border, fg, hi, font, padding):
        _pushes(style, el, art_k * k, w, h, k, art, border)
        style.layout(name, [(el, {"sticky": "nsew", "children": [
            ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
        style.configure(name, foreground=fg, background=BG, padding=padding, font=font, anchor="center")
        style.map(name, foreground=[("disabled", "#6f6554"), ("active", hi)], background=[])
    bold = ("Segoe UI", 9, "bold")
    button("TButton", "Poe.Button", "btn", 0.6, 60, 30, (13, 13), FG, "#ffe2a6", bold, (z(15), z(6)))
    # principal: vermelho, com as pontas
    button("Accent.TButton", "Poe.Accent", "hot", 0.6, 80, 34, (19, 16), "#ffeabd", "#fff6dc", bold,
           (z(26), z(9)))
    button("Go.TButton", "Poe.Go", "hot", 0.92, 120, 52, (29, 25), "#ffeabd", "#fff6dc", title_font(12),
           (z(42), z(14)))
    button("On.TButton", "Poe.On", "row_on", 0.8, 60, 30, (13, 13), "#dff0c4", "#f3ffdf", bold, (z(14), z(5)))

    # ---- campos (texto, listas, números) ----
    f_n = _img("field", ui.nine("field", z(40), z(26), 0.8 * k))
    f_f = _img("field_f", ui.nine("field", z(40), z(26), 0.8 * k, light=1.5))
    f_d = _img("field_d", ui.nine("field", z(40), z(26), 0.8 * k, light=0.6))
    style.element_create("Poe.field", "image", f_n, ("disabled", f_d), ("focus", f_f), ("active", f_f),
                         border=z(9), padding=(z(4), z(3)), sticky="nsew")
    style.layout("TEntry", [("Poe.field", {"sticky": "nsew", "children": [
        ("Entry.padding", {"sticky": "nsew", "children": [("Entry.textarea", {"sticky": "nsew"})]})]})])
    style.layout("TCombobox", [("Poe.field", {"sticky": "nsew", "children": [
        ("Combobox.downarrow", {"side": "right", "sticky": "ns"}),
        ("Combobox.padding", {"expand": "1", "sticky": "nsew", "children": [
            ("Combobox.textarea", {"sticky": "nsew"})]})]})])
    style.layout("TSpinbox", [("Poe.field", {"sticky": "nsew", "children": [
        ("null", {"side": "right", "sticky": "", "children": [
            ("Spinbox.uparrow", {"side": "top", "sticky": "e"}),
            ("Spinbox.downarrow", {"side": "bottom", "sticky": "e"})]}),
        ("Spinbox.padding", {"sticky": "nsew", "children": [("Spinbox.textarea", {"sticky": "nsew"})]})]})])
    pad = (z(6), z(3), z(3), z(3))
    for name in ("TEntry", "TCombobox", "TSpinbox"):
        style.configure(name, padding=pad)

    # ---- resto ----
    style.configure(".", background=BG, foreground=FG, fieldbackground=CARD, bordercolor=BRONZE,
                    lightcolor=PANEL2, darkcolor=BG, troughcolor=CARD, focuscolor=BRONZE)
    # altura da linha acompanha a letra (com o Windows em 125%/150% ela é maior)
    row = max(24, tkfont.nametofont("TkDefaultFont", root=root).metrics("linespace") + 8)
    style.configure("Treeview", background=CARD, foreground=FG, fieldbackground=CARD, rowheight=row,
                    bordercolor=BRONZE, borderwidth=1)
    style.map("Treeview", background=[("selected", SEL)], foreground=[("selected", GOLD)])
    style.configure("Treeview.Heading", background=PANEL2, foreground=GOLD, bordercolor=BRONZE,
                    relief="flat", font=title_font(9), padding=(z(4), z(4)))
    style.map("Treeview.Heading", background=[("active", "#2e251b")])
    style.configure("TCombobox", fieldbackground=CARD, background=CARD, foreground=FG, arrowcolor=GOLD,
                    arrowsize=z(13), bordercolor=CARD, lightcolor=CARD, darkcolor=CARD, selectbackground=CARD, selectforeground=GOLD)
    style.map("TCombobox", fieldbackground=[("readonly", CARD)], foreground=[("readonly", FG)],
              selectbackground=[("readonly", CARD)], selectforeground=[("readonly", GOLD)])
    style.configure("Vertical.TScrollbar", background=PANEL2, troughcolor=BG, bordercolor=BG, arrowcolor=BRONZE_HI)
    style.configure("Horizontal.TScrollbar", background=PANEL2, troughcolor=BG, bordercolor=BG, arrowcolor=BRONZE_HI)
    for bar in ("Vertical.TScrollbar", "Horizontal.TScrollbar"):      # lista que cabe inteira: barra apagada
        style.configure(bar, lightcolor=PANEL2, darkcolor=PANEL2, gripcount=0)
        style.map(bar, background=[("disabled", BG), ("active", "#4a3b26")], bordercolor=[("disabled", BG)],
                  lightcolor=[("disabled", BG)], darkcolor=[("disabled", BG)], arrowcolor=[("disabled", BG)],
                  troughcolor=[("disabled", BG)])
    style.configure("TSpinbox", fieldbackground=CARD, foreground=FG, arrowcolor=GOLD, background=CARD,
                    arrowsize=z(9), bordercolor=CARD, lightcolor=CARD, darkcolor=CARD)
    style.configure("TEntry", fieldbackground=CARD, foreground=FG, insertcolor=GOLD)
    style.configure("TCheckbutton", background=BG, foreground=FG, indicatorbackground=CARD,
                    indicatorforeground=GOLD)

    # lista aberta dos combobox e widgets tk clássicos
    root.option_add("*TCombobox*Listbox.background", CARD)
    root.option_add("*TCombobox*Listbox.foreground", FG)
    root.option_add("*TCombobox*Listbox.selectBackground", SEL)
    root.option_add("*TCombobox*Listbox.selectForeground", GOLD)
    root.option_add("*Checkbutton.selectColor", CARD)
    root.option_add("*Checkbutton.activeBackground", BG)
    root.option_add("*Checkbutton.activeForeground", GOLD)
    root.option_add("*Entry.insertBackground", GOLD)
    root.option_add("*Spinbox.insertBackground", GOLD)
    root.option_add("*Text.insertBackground", GOLD)
    return style


def button(parent, text="", command=None, accent=False, **kw):
    """Botão no estilo do jogo (aceita e ignora as opções de cor do tk.Button antigo)."""
    for k in ("bg", "fg", "relief", "activebackground", "activeforeground", "font", "padx", "pady", "bd"):
        kw.pop(k, None)
    return ttk.Button(parent, text=text, command=command, style="Accent.TButton" if accent else "TButton", **kw)


def check(parent, **kw):
    """Caixa de marcar com a gema que acende. Aceita as opções de tk.Checkbutton."""
    for o in ("selectcolor", "activebackground", "activeforeground"):
        kw.pop(o, None)
    bg = kw.pop("bg", BG)
    k = layout.scale(parent)
    off, on = _img("sock", ui.art("sock", 0.8 * k)), _img("sock_on", ui.art("sock_on", 0.8 * k))
    return tk.Checkbutton(parent, image=off, selectimage=on, compound="left", indicatoron=False, bg=bg,
                          selectcolor=bg, activebackground=bg, fg=kw.pop("fg", FG), activeforeground="#ffe2a6",
                          relief="flat", offrelief="flat", overrelief="flat", bd=0, highlightthickness=0,
                          cursor="hand2", padx=2, **kw)


def section(parent, text, first=False):
    """Título de seção com o fio dourado."""
    fr = tk.Frame(parent, bg=BG)
    fr.pack(fill="x", pady=(8 if first else 14, 6))
    tk.Label(fr, text=text, bg=BG, fg=GOLD, font=title_font(10)).pack(side="left")
    tk.Frame(fr, bg=BRONZE, height=1).pack(side="left", fill="x", expand=True, padx=(10, 0))
    return fr


def table(parent, columns, height=None):
    """Tabela (Treeview) com barra de rolagem e ordenação ao clicar no cabeçalho.
    columns: [(id, título, largura, "w"/"e")]. Guarde valores numéricos em tree.sortval[(iid, col)]."""
    fr = tk.Frame(parent, bg=BG)
    ids = [c[0] for c in columns]
    tv = ttk.Treeview(fr, columns=ids, show="headings", **({"height": height} if height else {}))
    sb = ttk.Scrollbar(fr, orient="vertical", command=tv.yview)
    tv.configure(yscrollcommand=sb.set)
    sb.pack(side="right", fill="y")
    tv.pack(side="left", fill="both", expand=True)
    tv.sortval = {}
    state = {"col": None, "rev": False}

    def sort(col):
        rev = state["rev"] = (not state["rev"]) if state["col"] == col else (col not in ("name", "item", "cat"))
        state["col"] = col

        def key(iid):
            v = tv.sortval.get((iid, col))
            if v is None:
                v = tv.set(iid, col)
                return (1, str(v).lower())
            return (0, v)
        items = sorted(tv.get_children(""), key=key, reverse=rev)
        for i, iid in enumerate(items):
            tv.move(iid, "", i)

    for cid, title, width, anchor in columns:
        tv.heading(cid, text=title, command=lambda c=cid: sort(c))
        tv.column(cid, width=width, anchor=anchor)
    layout.fit_columns(tv)
    tv.tag_configure("good", foreground=GOOD)
    tv.tag_configure("bad", foreground=BAD)
    tv.tag_configure("gold", foreground=GOLD)
    tv.tag_configure("muted", foreground=MUTED)
    return fr, tv


def label(parent, text="", muted=False, **kw):
    return tk.Label(parent, text=text, bg=kw.pop("bg", BG), fg=MUTED if muted else kw.pop("fg", FG), **kw)


def fmt_ex(v):
    if v is None:
        return "—"
    if v >= 1000:
        return f"{v:,.0f}".replace(",", ".")
    if v >= 10:
        return f"{v:.0f}"
    if v >= 1:
        return f"{v:.1f}"
    return f"{v:.2f}"

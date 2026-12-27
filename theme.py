"""Tema visual no estilo do HUD do PoE2: fundo preto-amarronzado, molduras de bronze, texto bege, títulos dourados.

Os botões e abas são imagens desenhadas aqui (com Pillow) e usadas pelo ttk como "9-slice":
a moldura fica fixa e o meio estica com o texto.
"""
import tkinter as tk
from tkinter import font as tkfont, ttk

import base64
import io

from PIL import Image, ImageDraw

import layout

# ---- paleta ----
BG = "#0e0c0a"          # fundo da janela
CARD = "#1a1612"        # painéis
PANEL2 = "#231d17"      # painéis destacados / cabeçalhos
FG = "#d9ccb4"          # texto
MUTED = "#8c7f6a"       # texto secundário
GOLD = "#e3c07a"        # títulos
BRONZE = "#7a5c33"      # molduras
BRONZE_HI = "#c9a35f"   # moldura acesa
RED = "#a3271f"         # destaque (botão principal)
SEL = "#4a2a1c"         # seleção em tabelas
GOOD, BAD, INFO = "#7fbf5a", "#d9634f", "#a7b4c2"
TITLE_FONT = ("Georgia", 12, "bold")

_imgs = []              # manter referências (senão o Tk apaga as imagens)


def _vgrad(w, h, top, bottom):
    im = Image.new("RGBA", (w, h))
    d = ImageDraw.Draw(im)
    for y in range(h):
        t = y / max(1, h - 1)
        c = tuple(int(top[i] * (1 - t) + bottom[i] * t) for i in range(3)) + (255,)
        d.line((0, y, w, y), fill=c)
    return im


def _hex(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _button(top, bottom, frame, inner, glow=None, w=48, h=30):
    im = _vgrad(w, h, _hex(top), _hex(bottom))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, w - 1, h - 1), outline=_hex(frame) + (255,), width=2)       # moldura de bronze
    d.rectangle((2, 2, w - 3, h - 3), outline=_hex(inner) + (255,), width=1)        # filete interno
    if glow:                                                                         # brilho no topo
        d.line((4, 3, w - 5, 3), fill=_hex(glow) + (255,), width=1)
    for x, y in ((0, 0), (w - 4, 0), (0, h - 4), (w - 4, h - 4)):                   # cantos reforçados
        d.rectangle((x, y, x + 3, y + 3), fill=_hex(frame) + (255,))
    return im


def _tab(top, bottom, frame, underline=None, w=40, h=28):
    im = _vgrad(w, h, _hex(top), _hex(bottom))
    d = ImageDraw.Draw(im)
    d.line((0, h - 1, 0, 0), fill=_hex(frame) + (255,), width=1)
    d.line((0, 0, w - 1, 0), fill=_hex(frame) + (255,), width=1)
    d.line((w - 1, 0, w - 1, h - 1), fill=_hex(frame) + (255,), width=1)
    if underline:
        d.rectangle((2, h - 3, w - 3, h - 1), fill=_hex(underline) + (255,))
    return im


def _tk(im):
    # PNG em memória lido pelo próprio Tk (sem o ImageTk do Pillow, que falha em pastas de caminho longo)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    p = tk.PhotoImage(data=base64.b64encode(buf.getvalue()))
    _imgs.append(p)
    return p


def apply(root):
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    # ---- botões ----
    normal = _tk(_button("#3a2f22", "#1c1610", BRONZE, "#2a2117", glow="#5a4730"))
    hover = _tk(_button("#4d3d29", "#261d14", BRONZE_HI, "#3a2d1e", glow="#8a6d42"))
    press = _tk(_button("#18130e", "#2a2118", BRONZE_HI, "#120e0a"))
    dis = _tk(_button("#1d1914", "#151210", "#3d3226", "#1a1612"))
    style.element_create("Poe.Button.border", "image", normal,
                         ("disabled", dis), ("pressed", press), ("active", hover),
                         border=6, sticky="nsew")
    style.layout("TButton", [("Poe.Button.border", {"sticky": "nsew", "children": [
        ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
    style.configure("TButton", foreground=FG, padding=(12, 5), font=("Segoe UI", 9, "bold"), anchor="center")
    style.map("TButton", foreground=[("disabled", "#5c5244"), ("active", GOLD)])

    # botão principal (vermelho com moldura dourada, como os botões de destaque do jogo)
    a_normal = _tk(_button("#7a1d17", "#3a0c09", BRONZE_HI, "#5a1510", glow="#b0453a"))
    a_hover = _tk(_button("#972820", "#4a110c", "#f0d08a", "#6e1a14", glow="#d06050"))
    a_press = _tk(_button("#3a0c09", "#6a1913", "#f0d08a", "#2a0806"))
    style.element_create("Poe.Accent.border", "image", a_normal,
                         ("disabled", dis), ("pressed", a_press), ("active", a_hover),
                         border=6, sticky="nsew")
    style.layout("Accent.TButton", [("Poe.Accent.border", {"sticky": "nsew", "children": [
        ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
    style.configure("Accent.TButton", foreground="#f3e2bd", padding=(14, 5), font=("Segoe UI", 9, "bold"))
    style.map("Accent.TButton", foreground=[("disabled", "#5c5244"), ("active", "#fff2d0")])

    # botão "ligado" (registro de equipamento)
    on = _tk(_button("#2f4a1f", "#16240e", "#9cc46a", "#24391a", glow="#5f8a3c"))
    style.element_create("Poe.On.border", "image", on, ("active", on), border=6, sticky="nsew")
    style.layout("On.TButton", [("Poe.On.border", {"sticky": "nsew", "children": [
        ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
    style.configure("On.TButton", foreground="#e6f3cf", padding=(12, 5), font=("Segoe UI", 9, "bold"))

    # ---- abas ----
    t_norm = _tk(_tab("#211b15", "#15110d", "#4a3a26"))
    t_hover = _tk(_tab("#2e251b", "#1a150f", BRONZE))
    t_sel = _tk(_tab("#3a2e20", "#1f1912", BRONZE_HI, underline=GOLD))
    style.element_create("Poe.Tab", "image", t_norm, ("selected", t_sel), ("active", t_hover),
                         border=(4, 4, 4, 4), sticky="nsew")
    style.layout("TNotebook.Tab", [("Poe.Tab", {"sticky": "nsew", "children": [
        ("Notebook.padding", {"side": "top", "sticky": "nsew", "children": [
            ("Notebook.label", {"side": "top", "sticky": ""})]})]})])
    style.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(6, 6, 6, 0))
    style.configure("TNotebook.Tab", foreground=MUTED, padding=(14, 6), font=("Georgia", 10))
    style.map("TNotebook.Tab", foreground=[("selected", GOLD), ("active", FG)])

    # ---- resto ----
    style.configure(".", background=BG, foreground=FG, fieldbackground=CARD, bordercolor=BRONZE,
                    lightcolor=PANEL2, darkcolor=BG, troughcolor=CARD, focuscolor=BRONZE)
    # altura da linha acompanha a letra (com o Windows em 125%/150% ela é maior)
    row = max(24, tkfont.nametofont("TkDefaultFont", root=root).metrics("linespace") + 8)
    style.configure("Treeview", background=CARD, foreground=FG, fieldbackground=CARD, rowheight=row,
                    bordercolor=BRONZE, borderwidth=1)
    style.map("Treeview", background=[("selected", SEL)], foreground=[("selected", GOLD)])
    style.configure("Treeview.Heading", background=PANEL2, foreground=GOLD, bordercolor=BRONZE,
                    relief="flat", font=("Georgia", 9, "bold"))
    style.map("Treeview.Heading", background=[("active", "#2e251b")])
    style.configure("TCombobox", fieldbackground=CARD, background=PANEL2, foreground=FG, arrowcolor=GOLD,
                    bordercolor=BRONZE, selectbackground=CARD, selectforeground=GOLD)
    style.map("TCombobox", fieldbackground=[("readonly", CARD)], foreground=[("readonly", FG)],
              selectbackground=[("readonly", CARD)], selectforeground=[("readonly", GOLD)])
    style.configure("Vertical.TScrollbar", background=PANEL2, troughcolor=BG, bordercolor=BG, arrowcolor=BRONZE_HI)
    style.configure("Horizontal.TScrollbar", background=PANEL2, troughcolor=BG, bordercolor=BG, arrowcolor=BRONZE_HI)
    style.configure("TSpinbox", fieldbackground=CARD, foreground=FG, arrowcolor=GOLD, background=PANEL2)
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

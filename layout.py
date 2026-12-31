"""Layout que se adapta ao tamanho da janela e ao zoom do Windows (100%, 125%, 150%…).

- Flow: linha de filtros que quebra para a linha de baixo quando não cabe, sem esconder nada.
- autowrap: texto que quebra na largura disponível.
- fit_columns: colunas da tabela divididas conforme a largura da tabela.
- fit_rows: quantas linhas uma tabela/caixa de texto pede, conforme a altura da aba.
- ScrollFrame: área com barra de rolagem que só aparece quando o conteúdo não cabe.
"""
import ctypes
import ctypes.wintypes as wt
import re
import tkinter as tk
from tkinter import font as tkfont, ttk

BG = "#17140f"


def scale(widget):
    """Zoom do Windows: 1.0 = 100%, 1.5 = 150%."""
    return max(1.0, widget.winfo_fpixels("1i") / 96)


class Flow(tk.Frame):
    """Grupos lado a lado, com quebra de linha. Use g = flow.group() e empacote rótulo + campo em g."""

    def __init__(self, parent, bg=BG, gap=14, vgap=5, **kw):
        super().__init__(parent, bg=bg, **kw)
        self._bg, self._vgap = bg, vgap
        self._gap = int(gap * scale(self))
        self._groups, self._job, self._last = [], None, None
        self.bind("<Configure>", lambda e: self._later())

    def group(self):
        g = tk.Frame(self, bg=self._bg)
        return self.add(g)

    def add(self, w):
        self._groups.append(w)
        w.bind("<Configure>", lambda e: self._later(), add="+")
        self._later()
        return w

    def _later(self):
        if self._job is None:
            self._job = self.after_idle(self._arrange)

    def _arrange(self):
        self._job = None
        pad = 2 * int(str(self["padx"])) if str(self["padx"]).isdigit() else 0
        width = self.winfo_width() - pad
        if width <= 1:
            return
        sizes = []
        for g in self._groups:
            kids = g.winfo_children()
            if len(kids) == 1 and isinstance(kids[0], tk.Label):
                lb, wrap = kids[0], max(100, width - 8)
                if int(str(lb["wraplength"])) != wrap:      # aviso solto mais largo que a janela: quebra
                    lb.configure(wraplength=wrap, justify="left")
                    self._later()                            # o tamanho novo só vale depois do Tk recalcular
                if not lb["text"]:                           # aviso vazio não ocupa lugar
                    sizes.append((0, 0))
                    continue
            sizes.append((g.winfo_reqwidth(), g.winfo_reqheight()))
        if self._last == (width, sizes):
            return
        self._last = (width, sizes)
        rows, x = [[]], 0
        for g, (w, h) in zip(self._groups, sizes):
            if w == 0:                              # continua colocado: assim avisa quando ganhar texto
                g.place(x=0, y=0)
                g.lower()
                continue
            if rows[-1] and x + w > width:
                rows.append([])
                x = 0
            rows[-1].append((g, x, w, h))
            x += w + self._gap
        y = 0
        for row in rows:
            if not row:
                continue
            rh = max(h for *_, h in row)
            for g, gx, w, h in row:
                g.place(x=gx, y=y + (rh - h) // 2)
            y += rh + self._vgap
        self.configure(height=max(1, y - self._vgap + 2 * int(str(self["pady"]) or 0)))


class Columns(tk.Frame):
    """Caixinhas em quantas colunas couberem na largura."""

    def __init__(self, parent, bg=BG):
        super().__init__(parent, bg=bg)
        self._items, self._job, self._last = [], None, None
        self.bind("<Configure>", lambda e: self._later())

    def clear(self):
        for w in self._items:
            w.destroy()
        self._items, self._last = [], None

    def add(self, w):
        self._items.append(w)
        self._last = None
        self._later()

    def _later(self):
        if self._job is None:
            self._job = self.after_idle(self._arrange)

    def _arrange(self):
        self._job = None
        width = self.winfo_width()
        if width <= 1 or not self._items or self._last == width:
            return
        self._last = width
        gap = int(24 * scale(self))
        widest = max(w.winfo_reqwidth() for w in self._items) + gap
        n = max(1, width // widest)
        per = -(-len(self._items) // n)
        for i, w in enumerate(self._items):
            w.grid(row=i % per, column=i // per, sticky="w", padx=(0, gap))


def autowrap(label, pad=4):
    """O texto do rótulo passa a quebrar na largura que ele tem (empacote com fill='x')."""
    label.configure(wraplength=600, justify="left", anchor="w")

    def on(e):
        w = max(120, e.width - pad)
        if int(str(label["wraplength"])) != w:
            label.configure(wraplength=w)
    label.bind("<Configure>", on, add="+")
    return label


def hide_when_short(area, widget, before, height=430):
    """Dica em texto cinza: some quando a aba está baixa demais, para sobrar espaço para a tabela."""
    info = {k: v for k, v in widget.pack_info().items() if k != "in"}
    limit = height * scale(area)

    def on(e):
        shown = widget.winfo_manager() == "pack"
        if e.height < limit and shown:
            widget.pack_forget()
        elif e.height >= limit and not shown:
            widget.pack(**({"before": before} if before else {}), **info)
    area.bind("<Configure>", on, add="+")


def fit_columns(tv, flex_from=150):
    """Divide a largura da tabela entre as colunas. As larguras atuais valem como proporção (a 100% de zoom);
    coluna larga (>= flex_from) cede ou ganha espaço, e as estreitas ficam do tamanho do título."""
    k = scale(tv)
    head = tkfont.Font(root=tv, font=ttk.Style(tv).lookup("Treeview.Heading", "font") or "TkDefaultFont")
    cols = list(tv["columns"])
    base, mini, flex = {}, {}, set()
    for c in cols:
        w = tv.column(c, "width")
        title = head.measure(tv.heading(c, "text")) + int(14 * k)
        base[c] = max(int(w * k), title)
        if w >= flex_from:
            flex.add(c)
            mini[c] = max(int(w * k * 0.45), title)
        else:
            mini[c] = title
        tv.column(c, stretch=False, minwidth=20)
    if not flex:
        flex.add(cols[-1])
    state = {"w": None}

    def on(e):
        avail = e.width - 4
        if avail == state["w"] or avail < 50:
            return
        state["w"] = avail
        width = dict(base)
        extra = avail - sum(width.values())
        if extra >= 0:
            total = sum(base[c] for c in flex)
            for c in flex:
                width[c] += int(extra * base[c] / total)
        else:
            for group in (flex, set(cols)):          # primeiro cedem as largas, depois todas
                need = sum(width.values()) - avail
                room = sum(width[c] - mini[c] for c in group)
                if need > 0 and room > 0:
                    f = min(1.0, need / room)
                    for c in group:
                        width[c] -= int((width[c] - mini[c]) * f)
            total = sum(width.values())
            if total > avail + len(cols):            # janela minúscula: divide por igual o aperto
                width = {c: int(w * avail / total) for c, w in width.items()}
        for c in cols:
            tv.column(c, width=width[c])
    tv.bind("<Configure>", on, add="+")


def fit_rows(area, widget, share, low, high, line=None):
    """Altura (em linhas) do widget = fatia `share` da altura da área, entre low e high."""
    if line is None:
        if isinstance(widget, ttk.Treeview):
            line = int(ttk.Style(widget).lookup("Treeview", "rowheight") or 24)
        else:
            line = tkfont.Font(root=widget, font=widget["font"]).metrics("linespace")
    widget.configure(height=low)

    def on(e):
        n = max(low, min(high, int(e.height * share / line)))
        if int(str(widget["height"])) != n:
            widget.configure(height=n)
    area.bind("<Configure>", on, add="+")


class ScrollFrame(tk.Frame):
    """Coloque os widgets em .body. A barra só aparece quando não cabe na altura."""

    def __init__(self, parent, bg=BG):
        super().__init__(parent, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0, height=10, width=10)
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.body = tk.Frame(self.canvas, bg=bg)
        self._win = self.canvas.create_window(0, 0, anchor="nw", window=self.body)
        self.canvas.bind("<Configure>", self._resized)
        self.body.bind("<Configure>", lambda e: self._update())
        self.bind_all("<MouseWheel>", self._wheel, add="+")

    def _resized(self, e):
        self.canvas.itemconfigure(self._win, width=e.width)
        self._update()

    def overflow(self):
        return self.body.winfo_reqheight() > self.canvas.winfo_height()

    def _update(self):
        self.canvas.configure(scrollregion=(0, 0, 1, self.body.winfo_reqheight()))
        # a barra ocupa sempre a mesma coluna; some só quando tudo cabe
        if self.overflow():
            self.bar.grid(row=0, column=1, sticky="ns")
        else:
            self.bar.grid_remove()
            self.canvas.yview_moveto(0)

    def _wheel(self, e):
        try:
            w = self.winfo_containing(e.x_root, e.y_root)
        except KeyError:                            # lista aberta de um menu: ela mesma rola
            return
        if w is None or not str(w).startswith(str(self)) or not self.overflow():
            return
        if w.winfo_class() in ("TSpinbox", "TCombobox", "Treeview", "Text", "Listbox"):
            return                                  # esses já usam a rodinha
        self.canvas.yview_scroll(-1 if e.delta > 0 else 1, "units")


# ---------------------------------------------------------------- tamanho e posição da janela
class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]


def work_area(root, x=None, y=None):
    """Área útil (sem a barra de tarefas) do monitor mais perto do ponto; sem ponto, do principal."""
    try:
        u = ctypes.WinDLL("user32")
        u.MonitorFromPoint.argtypes, u.MonitorFromPoint.restype = [wt.POINT, wt.DWORD], wt.HANDLE
        u.GetMonitorInfoW.argtypes = [wt.HANDLE, ctypes.POINTER(_MONITORINFO)]
        mi = _MONITORINFO(cbSize=ctypes.sizeof(_MONITORINFO))
        mon = u.MonitorFromPoint(wt.POINT(x or 0, y or 0), 1 if x is None else 2)
        if u.GetMonitorInfoW(mon, ctypes.byref(mi)):
            r = mi.rcWork
            return r.left, r.top, r.right - r.left, r.bottom - r.top
    except Exception:
        pass
    return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight() - 60


def monitor_at(x, y):
    """(esquerda, topo, direita, baixo) do monitor inteiro mais perto do ponto; None se o Windows falhar."""
    try:
        u = ctypes.WinDLL("user32")
        u.MonitorFromPoint.argtypes, u.MonitorFromPoint.restype = [wt.POINT, wt.DWORD], wt.HANDLE
        u.GetMonitorInfoW.argtypes = [wt.HANDLE, ctypes.POINTER(_MONITORINFO)]
        mi = _MONITORINFO(cbSize=ctypes.sizeof(_MONITORINFO))
        if u.GetMonitorInfoW(u.MonitorFromPoint(wt.POINT(int(x), int(y)), 2), ctypes.byref(mi)):
            r = mi.rcMonitor
            return r.left, r.top, r.right, r.bottom
    except Exception:
        pass
    return None


def clamp_geometry(root, geometry, frame=(16, 40)):
    """Ajusta 'LxA+X+Y' salvo para caber inteiro no monitor em que a janela estava (ou no mais próximo)."""
    m = re.fullmatch(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", geometry or "")
    if not m:
        return None
    w, h, x, y = map(int, m.groups())
    ax, ay, aw, ah = work_area(root, x + w // 2, y + h // 2)
    w, h = min(w, aw - frame[0]), min(h, ah - frame[1])
    x = max(ax, min(x, ax + aw - w - frame[0]))
    y = max(ay, min(y, ay + ah - h - frame[1]))
    return f"{w}x{h}+{x}+{y}"

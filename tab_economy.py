"""Aba Economia: câmbio das moedas principais e valor dos itens vendidos em quantidade."""
import threading
import tkinter as tk
import urllib.parse
import webbrowser
from tkinter import ttk

import economy
import layout
import theme
from theme import BG, CARD, FG, GOLD, MUTED


class EconomyTab:
    def __init__(self, app, parent):
        self.app = app
        self.rows = []
        top = layout.Flow(parent, bg=BG)
        top.pack(fill="x", pady=(6, 4))
        g = top.group()
        ttk.Button(g, text="↻ Atualizar preços", style="Accent.TButton", command=self.refresh).pack(side="left")
        g = top.group()
        self.info = theme.label(g, "", muted=True)
        self.info.pack(side="left")

        # câmbio
        box = tk.Frame(parent, bg=CARD, padx=10, pady=8, highlightthickness=1, highlightbackground=theme.BRONZE)
        box.pack(fill="x", pady=(0, 6))
        tk.Label(box, text="Câmbio (em Exalted)", bg=CARD, fg=GOLD, font=("Georgia", 11, "bold")).pack(anchor="w")
        self.store_lbl = tk.Label(box, text="", bg=CARD, fg=FG, font=("Segoe UI", 9, "bold"), justify="left")
        layout.autowrap(self.store_lbl).pack(fill="x", pady=(2, 4))
        fr, self.cx = theme.table(box, [("name", "Moeda", 180, "w"), ("ex", "Vale (ex)", 110, "e"),
                                        ("tip", "Conselho", 700, "w")], height=8)
        fr.pack(fill="x")
        layout.fit_rows(parent, self.cx, 0.28, 3, 8)

        # itens em quantidade
        flt = layout.Flow(parent, bg=BG)
        flt.pack(fill="x", pady=(2, 4))
        g = flt.group()
        theme.label(g, "Categoria:").pack(side="left")
        self.cat_cb = ttk.Combobox(g, state="readonly", width=22)
        self.cat_cb.pack(side="left", padx=(4, 0))
        self.cat_cb.bind("<<ComboboxSelected>>", lambda e: self.render())
        g = flt.group()
        theme.label(g, "Buscar:").pack(side="left")
        self.q_var = tk.StringVar()
        self.q_var.trace_add("write", lambda *a: self.render())
        tk.Entry(g, textvariable=self.q_var, width=22, bg=CARD, fg=FG, relief="flat").pack(side="left", padx=4)
        g = flt.group()
        theme.label(g, "Valor mínimo (ex):").pack(side="left")
        self.min_var = tk.StringVar(value=str(app.cfg.get("eco_min_ex", 0.3)))
        self.min_var.trace_add("write", lambda *a: self.render())
        tk.Entry(g, textvariable=self.min_var, width=6, bg=CARD, fg=FG, relief="flat").pack(side="left", padx=4)
        g = flt.group()
        theme.label(g, "Duplo clique abre a busca em lote no trade.", muted=True).pack(side="left")

        fr, self.tv = theme.table(parent, [("cat", "Categoria", 140, "w"), ("name", "Item", 260, "w"),
                                           ("ex", "Vale (ex)", 90, "e"), ("chaos", "Em Chaos", 90, "e"),
                                           ("p100", "100 unidades (ex)", 120, "e"),
                                           ("change", "7 dias (poe.ninja)", 120, "e"),
                                           ("adv", "O que fazer", 380, "w")], height=3)
        fr.pack(fill="both", expand=True)
        self.tv.bind("<Double-1>", self._open)
        self.loaded = False

    def on_show(self):
        if not self.loaded:
            self.refresh()

    def refresh(self):
        self.loaded = True
        self.info.configure(text="buscando preços no poe.ninja…")

        def work():
            try:
                self.app.pricer.load_ninja(force=True)
                rows = economy.rows_in_ex(self.app.pricer)
                cx = economy.exchange_summary(self.app.pricer)
                store = economy.best_store_of_value(self.app.pricer)
                self.app.q.put(("call", self._done, rows, cx, store, None))
            except Exception as e:
                self.app.q.put(("call", self._done, [], [], "", str(e)))
        threading.Thread(target=work, daemon=True).start()

    def _done(self, rows, cx, store, err):
        if err:
            self.info.configure(text=f"⚠ não consegui ler o poe.ninja: {err}")
            return
        self.rows = rows
        self.store_lbl.configure(text="💰 " + store)
        self.cx.delete(*self.cx.get_children())
        for r in cx:
            iid = self.cx.insert("", "end", values=(r["name"], theme.fmt_ex(r["ex"]), r["tip"]))
            self.cx.sortval[(iid, "ex")] = r["ex"]
        cats = sorted({r["cat_pt"] for r in rows})
        self.cat_cb["values"] = ["Todas"] + cats
        if not self.cat_cb.get():
            self.cat_cb.set("Todas")
        self.info.configure(text=f"{len(rows)} itens · 1 Divine = {theme.fmt_ex(self._div())} ex")
        self.render()

    def _div(self):
        r = next((r for r in self.rows if r["id"] == "divine"), None)
        return r["ex"] if r else None

    def render(self):
        tv = self.tv
        tv.delete(*tv.get_children())
        tv.sortval.clear()
        cat = self.cat_cb.get()
        q = self.q_var.get().strip().lower()
        try:
            mn = float(self.min_var.get().replace(",", "."))
            self.app.cfg["eco_min_ex"] = mn
        except ValueError:
            mn = 0
        for r in sorted(self.rows, key=lambda r: -r["ex"]):
            if cat not in ("", "Todas") and r["cat_pt"] != cat:
                continue
            if q and q not in r["name"].lower():
                continue
            if r["ex"] < mn:
                continue
            ch = r.get("change")
            tag = "gold" if r["ex"] >= 50 else ("good" if r["ex"] >= 3 else ("muted" if r["ex"] < 0.3 else ""))
            iid = tv.insert("", "end", values=(r["cat_pt"], r["name"], theme.fmt_ex(r["ex"]),
                                               theme.fmt_ex(r["chaos"]) if r["chaos"] else "—",
                                               theme.fmt_ex(r["ex"] * 100),
                                               "—" if ch is None else f"{ch:+.0f}%", r["advice"]), tags=(tag,))
            tv.sortval[(iid, "ex")] = r["ex"]
            tv.sortval[(iid, "chaos")] = r["chaos"] or 0
            tv.sortval[(iid, "p100")] = r["ex"] * 100
            tv.sortval[(iid, "change")] = ch if ch is not None else -1e9

    def _open(self, _e):
        sel = self.tv.selection()
        if not sel:
            return
        name = self.tv.set(sel[0], "name")
        r = next((r for r in self.rows if r["name"] == name), None)
        if not r:
            return
        import json
        league = urllib.parse.quote(self.app.cfg["league"])
        # busca em lote no site de trade: quem vende esse item recebendo Exalted (o poe.ninja usa os ids do trade)
        q = {"exchange": {"status": {"option": "online"}, "have": ["exalted"], "want": [r["id"]]}}
        webbrowser.open(f"https://www.pathofexile.com/trade2/exchange/poe2/{league}?q="
                        + urllib.parse.quote(json.dumps(q, separators=(",", ":"))))

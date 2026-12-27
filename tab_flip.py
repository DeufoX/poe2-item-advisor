"""Aba Revenda: anúncios bem abaixo do preço normal (para comprar e revender).

- Itens em lote (runas, essências, omens…): ofertas do câmbio do trade abaixo da cotação do poe.ninja.
- Únicos: o anúncio mais barato comparado com o preço dos próximos anúncios do mesmo único.
Só mostra; a compra é você quem faz no jogo.
"""
import statistics
import threading
import tkinter as tk
import webbrowser
from tkinter import ttk

import economy
import layout
import theme
from theme import BG, CARD, FG, GOLD, MUTED

MODES = ["Itens em lote (câmbio)", "Únicos (lista abaixo)"]


class FlipTab:
    def __init__(self, app, parent):
        self.app = app
        cfg = app.cfg
        self.stop_flag = False
        self.urls = {}
        r1 = layout.Flow(parent, bg=BG)
        r1.pack(fill="x", pady=(6, 2))
        g = r1.group()
        theme.label(g, "Procurar:").pack(side="left")
        self.mode_cb = ttk.Combobox(g, state="readonly", values=MODES, width=24)
        self.mode_cb.set(cfg.get("flip_mode", MODES[0]))
        self.mode_cb.pack(side="left", padx=(4, 0))
        g = r1.group()
        theme.label(g, "Desconto mínimo (%):").pack(side="left")
        self.disc_var = tk.StringVar(value=str(cfg.get("flip_disc", 25)))
        tk.Entry(g, textvariable=self.disc_var, width=5, bg=CARD, fg=FG, relief="flat").pack(side="left", padx=4)
        g = r1.group()
        theme.label(g, "Lucro mínimo (ex):").pack(side="left")
        self.profit_var = tk.StringVar(value=str(cfg.get("flip_profit", 5)))
        tk.Entry(g, textvariable=self.profit_var, width=5, bg=CARD, fg=FG, relief="flat").pack(side="left", padx=4)
        g = r1.group()
        theme.label(g, "Itens a olhar:").pack(side="left")
        self.n_var = tk.StringVar(value=str(cfg.get("flip_n", 12)))
        ttk.Spinbox(g, from_=3, to=40, textvariable=self.n_var, width=4).pack(side="left", padx=4)
        g = r1.group()
        self.btn = ttk.Button(g, text="🔎 Procurar barganhas", style="Accent.TButton", command=self.run)
        self.btn.pack(side="left", padx=0)
        g = r1.group()
        ttk.Button(g, text="Parar", command=self.stop).pack(side="left")

        r2 = layout.Flow(parent, bg=BG)
        r2.pack(fill="x", pady=2)
        g = r2.group()
        theme.label(g, "Lote: valor entre").pack(side="left")
        self.vmin = tk.StringVar(value=str(cfg.get("flip_vmin", 3)))
        tk.Entry(g, textvariable=self.vmin, width=6, bg=CARD, fg=FG, relief="flat").pack(side="left", padx=4)
        theme.label(g, "e").pack(side="left")
        self.vmax = tk.StringVar(value=str(cfg.get("flip_vmax", 400)))
        tk.Entry(g, textvariable=self.vmax, width=6, bg=CARD, fg=FG, relief="flat").pack(side="left", padx=4)
        theme.label(g, "ex (os mais negociados primeiro)").pack(side="left")
        g = r2.group()
        theme.label(g, "Únicos:").pack(side="left")
        self.uniq_var = tk.StringVar(value=cfg.get("flip_uniques", ""))
        tk.Entry(g, textvariable=self.uniq_var, width=60, bg=CARD, fg=FG, relief="flat").pack(
            side="left", padx=4, fill="x", expand=True)
        layout.autowrap(theme.label(parent, "Únicos: nomes separados por vírgula (os únicos da sua build entram sozinhos). "
                            "Confira os valores dos mods antes de comprar: um único barato pode ter mods ruins. "
                            "Duplo clique abre os anúncios no site.", muted=True)).pack(fill="x")
        self.status = theme.label(parent, "")
        layout.autowrap(self.status).pack(fill="x", pady=(2, 4))
        fr, self.tv = theme.table(parent, [("name", "Item", 260, "w"), ("pay", "Anunciado (ex)", 110, "e"),
                                           ("normal", "Preço normal (ex)", 120, "e"), ("disc", "Desconto", 80, "e"),
                                           ("stock", "Qtd.", 60, "e"), ("profit", "Lucro possível (ex)", 130, "e"),
                                           ("seller", "Vendedor", 200, "w"), ("note", "", 280, "w")], height=3)
        fr.pack(fill="both", expand=True)
        self.tv.bind("<Double-1>", self._open)

    def _num(self, var, default):
        try:
            return float(var.get().replace(",", "."))
        except ValueError:
            return default

    def stop(self):
        self.stop_flag = True

    def run(self):
        c = self.app.cfg
        c.update({"flip_mode": self.mode_cb.get(), "flip_disc": self._num(self.disc_var, 25),
                  "flip_profit": self._num(self.profit_var, 5), "flip_n": int(self._num(self.n_var, 12)),
                  "flip_vmin": self._num(self.vmin, 3), "flip_vmax": self._num(self.vmax, 400),
                  "flip_uniques": self.uniq_var.get()})
        self.tv.delete(*self.tv.get_children())
        self.tv.sortval.clear()
        self.urls.clear()
        self.stop_flag = False
        self.btn.state(["disabled"])
        target = self._bulk if self.mode_cb.get() == MODES[0] else self._uniques
        threading.Thread(target=target, args=(dict(c),), daemon=True).start()

    def _say(self, text):
        self.app.q.put(("call", self.status.configure, {"text": text}))

    def _row(self, name, pay, normal, stock, seller, url, note=""):
        self.app.q.put(("call", self._add, name, pay, normal, stock, seller, url, note))

    def _add(self, name, pay, normal, stock, seller, url, note):
        disc = (1 - pay / normal) * 100 if normal else 0
        profit = (normal - pay) * max(1, stock)
        tag = "gold" if profit >= 50 else "good"
        iid = self.tv.insert("", "end", tags=(tag,), values=(
            name, theme.fmt_ex(pay), theme.fmt_ex(normal), f"{disc:.0f}%", stock or "",
            theme.fmt_ex(profit), seller, note))
        for col, v in (("pay", pay), ("normal", normal), ("disc", disc), ("stock", stock), ("profit", profit)):
            self.tv.sortval[(iid, col)] = v
        self.urls[iid] = url

    def _end(self, text):
        self.btn.state(["!disabled"])
        self.status.configure(text=text)

    # ---------------------------------------------------------------- lote
    def _bulk(self, c):
        p = self.app.pricer
        found = 0
        try:
            rows = [r for r in economy.rows_in_ex(p) if c["flip_vmin"] <= r["ex"] <= c["flip_vmax"]
                    and r["id"] not in ("exalted", "divine")]
            rows.sort(key=lambda r: -(r.get("volume") or 0))
            rows = rows[:c["flip_n"]]
            for i, r in enumerate(rows, 1):
                if self.stop_flag:
                    break
                self._say(f"[{i}/{len(rows)}] olhando {r['name']} (cotação {theme.fmt_ex(r['ex'])} ex)… "
                          f"o câmbio do trade só deixa ~6 buscas por minuto")
                offers, url = p.exchange_offers(r["id"])
                if len(offers) < 4:
                    continue
                # preço normal: o menor entre a cotação do poe.ninja e o que os outros vendedores pedem
                asks = statistics.median(o["unit"] for o in offers[1:8])
                normal = min(r["ex"], asks)
                for o in offers[:5]:
                    disc = (1 - o["unit"] / normal) * 100
                    stock = min(o["stock"] or 1, 100)
                    profit = (normal - o["unit"]) * stock
                    if disc >= c["flip_disc"] and profit >= c["flip_profit"]:
                        note = ("desconto enorme: confira antes (erro do vendedor ou anúncio velho)" if disc > 50
                                else "compre no câmbio e revenda pelo preço normal")
                        self._row(r["name"], o["unit"], normal, stock, o["char"] or o["account"], url, note)
                        found += 1
            self.app.q.put(("call", self._end, f"Pronto: {found} barganha(s) em {len(rows)} itens olhados."
                            + ("" if found else " Tente desconto menor ou outra faixa de valor.")))
        except Exception as e:
            self.app.q.put(("call", self._end, f"⚠ Parou: {e}  ({found} encontrada(s) até aqui)"))

    # ---------------------------------------------------------------- únicos
    def _uniques(self, c):
        p = self.app.pricer
        names = [n.strip() for n in c.get("flip_uniques", "").split(",") if n.strip()]
        prof = self.app.profile
        if prof is not None:
            names += [bi.unique for items in prof.by_slot.values() for bi in items if bi.unique]
        seen, uniq = set(), []
        for n in names:
            if n.lower() not in seen:
                seen.add(n.lower())
                uniq.append(n)
        uniq = uniq[:c["flip_n"]]
        if not uniq:
            self.app.q.put(("call", self._end, "Escreva nomes de únicos (separados por vírgula) ou escolha uma "
                                               "build com únicos."))
            return
        found = 0
        try:
            for i, name in enumerate(uniq, 1):
                if self.stop_flag:
                    break
                self._say(f"[{i}/{len(uniq)}] olhando {name}…")
                res = p.price_unique(name)
                lst = getattr(res, "listings", None) or []
                if len(lst) < 4:
                    continue
                normal = statistics.median(lst[1:6])
                low = lst[0]
                disc = (1 - low / normal) * 100 if normal else 0
                if disc >= c["flip_disc"] and normal - low >= c["flip_profit"]:
                    self._row(name, low, normal, 1, "", res.url, f"{res.count} anúncios · confira os mods")
                    found += 1
            self.app.q.put(("call", self._end, f"Pronto: {found} barganha(s) em {len(uniq)} únicos olhados."))
        except Exception as e:
            self.app.q.put(("call", self._end, f"⚠ Parou: {e}  ({found} encontrada(s) até aqui)"))

    def _open(self, _e):
        sel = self.tv.selection()
        if sel and self.urls.get(sel[0]):
            webbrowser.open(self.urls[sel[0]])

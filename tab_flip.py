"""Aba Revenda: o que comprar para revender com lucro.

- Casa de Câmbio: itens que saem baratos pagos em Exalted e valem mais vendidos em Divine (ou o contrário),
  com quantas unidades faltam para lucrar 1 Divine. Preços do poe.ninja, sem login (ver flips.py).
- Únicos: o anúncio mais barato comparado com o preço dos próximos anúncios do mesmo único.
Só mostra; a compra é você quem faz no jogo.
"""
import math
import statistics
import threading
import tkinter as tk
import webbrowser
from tkinter import ttk
from urllib.parse import quote

import economy
import flips
import layout
import theme
from theme import BAD, BG, CARD, FG, GOLD, GOOD, MUTED

MODES = ["Casa de Câmbio", "Únicos (lista abaixo)"]
CUR = {"exalted": "ex", "divine": "div"}
HINT_EX = ("Compre e venda na Casa de Câmbio do jogo (Currency Exchange). Os preços são a média do dia no poe.ninja, não "
           "as ofertas abertas: clique numa linha, digite embaixo o preço que aparece no jogo e teste com 1 unidade "
           "antes de comprar o lote. O câmbio também cobra ouro. Pior dia = o menor ganho dos últimos 4 dias; Por dia = "
           "quantas unidades são negociadas. O botão Câmbio do site abre o trade no navegador e pede o seu login.")
HINT_UN = ("Únicos: nomes separados por vírgula (os únicos da sua build entram sozinhos). Confira os valores dos mods "
           "antes de comprar: um único barato pode ter mods ruins. Duplo clique abre os anúncios no site.")


def fmt_div(v):
    """Valor em Divine com casas suficientes para ler um item barato."""
    s = f"{v:.0f}" if v >= 100 else f"{v:.2f}" if v >= 0.1 else f"{v:.4f}"
    return (s.rstrip("0").rstrip(".") if "." in s else s).replace(".", ",")


def fmt_cur(v, cur):
    return f"{fmt_div(v) if cur == 'divine' else theme.fmt_ex(v)} {CUR[cur]}"


def number(text):
    """'206', '206,5', '206.5' ou '1.443,5' -> número; None se não der para ler."""
    t = text.strip().replace(" ", "")
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    try:
        v = float(t)
    except ValueError:
        return None
    return v if v > 0 and math.isfinite(v) else None


class FlipTab:
    def __init__(self, app, parent):
        self.app = app
        cfg = app.cfg
        self.stop_flag = False
        self.running = False
        self.urls = {}
        self.rows = {}
        r1 = layout.Flow(parent, bg=BG)
        r1.pack(fill="x", pady=(6, 2))
        g = r1.group()
        theme.label(g, "Procurar:").pack(side="left")
        self.mode_cb = ttk.Combobox(g, state="readonly", values=MODES, width=20)
        self.mode_cb.set(cfg.get("flip_mode") if cfg.get("flip_mode") in MODES else MODES[0])
        self.mode_cb.pack(side="left", padx=(4, 0))
        self.mode_cb.bind("<<ComboboxSelected>>", lambda _e: self._show_mode())
        g = r1.group()
        self.btn = ttk.Button(g, text="🔎 Procurar", style="Accent.TButton", command=self.run)
        self.btn.pack(side="left", padx=0)
        g = r1.group()
        ttk.Button(g, text="Parar", command=self.stop).pack(side="left")
        g = r1.group()
        ttk.Button(g, text="Câmbio do site ↗", command=self._open_exchange).pack(side="left")

        def entry(flow, text, key, default, width=6):
            g = flow.group()
            theme.label(g, text).pack(side="left")
            var = tk.StringVar(value=str(cfg.get(key, default)))
            tk.Entry(g, textvariable=var, width=width, bg=CARD, fg=FG, relief="flat").pack(side="left", padx=4)
            return var

        self.opts = tk.Frame(parent, bg=BG)
        self.opts.pack(fill="x", pady=2)
        # opções da Casa de Câmbio
        self.f_ex = layout.Flow(self.opts, bg=BG)
        self.gain_var = entry(self.f_ex, "Ganho mínimo (%):", "flip_gain", 20, 5)
        self.vmin = entry(self.f_ex, "Valor (ex) de", "flip_vmin", 3)
        self.vmax = entry(self.f_ex, "até", "flip_vmax", 400)
        g = self.f_ex.group()
        theme.label(g, "Itens a olhar:").pack(side="left")
        self.look_var = tk.StringVar(value=str(cfg.get("flip_look", 60)))
        ttk.Spinbox(g, from_=10, to=150, increment=10, textvariable=self.look_var, width=5).pack(side="left", padx=4)
        # opções dos únicos
        self.f_un = layout.Flow(self.opts, bg=BG)
        self.disc_var = entry(self.f_un, "Desconto mínimo (%):", "flip_disc", 25, 5)
        self.profit_var = entry(self.f_un, "Lucro mínimo (ex):", "flip_profit", 5, 5)
        g = self.f_un.group()
        theme.label(g, "Itens a olhar:").pack(side="left")
        self.n_var = tk.StringVar(value=str(cfg.get("flip_n", 12)))
        ttk.Spinbox(g, from_=3, to=40, textvariable=self.n_var, width=4).pack(side="left", padx=4)
        self.uniq_var = entry(self.f_un, "Únicos:", "flip_uniques", "", 60)

        self.hint = theme.label(parent, HINT_EX, muted=True)
        layout.autowrap(self.hint).pack(fill="x")
        self.status = theme.label(parent, "")
        layout.autowrap(self.status).pack(fill="x", pady=(2, 4))
        layout.hide_when_short(parent, self.hint, self.status)

        self.body = tk.Frame(parent, bg=BG)
        self.body.pack(fill="both", expand=True)
        self.t_ex, self.tv_ex = theme.table(self.body, [
            ("name", "Item", 210, "w"), ("buy", "Compra", 80, "e"), ("sell", "Venda", 90, "e"),
            ("gain", "Ganho", 70, "e"), ("worst", "Pior dia", 80, "e"),
            ("limit", "Pague até", 90, "e"), ("lot", "Para lucrar 1 Divine", 330, "w"),
            ("day", "Por dia", 80, "e")], height=3)
        self.tv_ex.bind("<<TreeviewSelect>>", self._picked)
        self.t_un, self.tv = theme.table(self.body, [
            ("name", "Item", 260, "w"), ("pay", "Anunciado (ex)", 110, "e"), ("normal", "Preço normal (ex)", 120, "e"),
            ("disc", "Desconto", 80, "e"), ("profit", "Lucro possível (ex)", 130, "e"), ("note", "", 280, "w")], height=3)
        self.tv.bind("<Double-1>", self._open)

        # conferência com o preço que está no jogo
        self.f_chk = tk.Frame(self.body, bg=BG)
        fl = layout.Flow(self.f_chk, bg=BG)
        fl.pack(fill="x", pady=(6, 2))
        g = fl.group()
        self.chk_name = theme.label(g, "Conferir no jogo: clique numa linha da tabela", fg=GOLD)
        self.chk_name.pack(side="left")
        g = fl.group()
        theme.label(g, "1 unidade custa").pack(side="left")
        self.ex_var = tk.StringVar()
        tk.Entry(g, textvariable=self.ex_var, width=8, bg=CARD, fg=FG, relief="flat").pack(side="left", padx=4)
        theme.label(g, "ex").pack(side="left")
        g = fl.group()
        theme.label(g, "1 Divine dá").pack(side="left")
        self.per_var = tk.StringVar()
        tk.Entry(g, textvariable=self.per_var, width=8, bg=CARD, fg=FG, relief="flat").pack(side="left", padx=4)
        theme.label(g, "unidades").pack(side="left")
        self.chk = theme.label(self.f_chk, "")
        layout.autowrap(self.chk).pack(fill="x", pady=(0, 4))
        self.picked = None
        for v in (self.ex_var, self.per_var):
            v.trace_add("write", lambda *_a: self._check())
        self._show_mode()

    def _show_mode(self):
        ex = self.mode_cb.get() == MODES[0]
        for w in (self.f_ex, self.f_un, self.t_ex, self.t_un, self.f_chk):
            w.pack_forget()
        (self.f_ex if ex else self.f_un).pack(fill="x")
        self.hint.configure(text=HINT_EX if ex else HINT_UN)
        if ex:
            self.f_chk.pack(side="bottom", fill="x")
        (self.t_ex if ex else self.t_un).pack(fill="both", expand=True)
        if not self.running:
            self.status.configure(text="")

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
                  "flip_gain": self._num(self.gain_var, 20), "flip_look": int(self._num(self.look_var, 60)),
                  "flip_vmin": self._num(self.vmin, 3), "flip_vmax": self._num(self.vmax, 400),
                  "flip_uniques": self.uniq_var.get()})
        exchange = self.mode_cb.get() == MODES[0]
        tv = self.tv_ex if exchange else self.tv
        tv.delete(*tv.get_children())
        tv.sortval.clear()
        if exchange:
            self.rows.clear()
        else:
            self.urls.clear()
        self.stop_flag = False
        self.running = True
        self.btn.state(["disabled"])
        target = self._exchange if exchange else self._uniques
        threading.Thread(target=target, args=(dict(c),), daemon=True).start()

    def _say(self, text):
        self.app.q.put(("call", self.status.configure, {"text": text}))

    def _row(self, name, pay, normal, url, note=""):
        self.app.q.put(("call", self._add, name, pay, normal, url, note))

    def _add(self, name, pay, normal, url, note):
        disc = (1 - pay / normal) * 100 if normal else 0
        profit = normal - pay
        iid = self.tv.insert("", "end", tags=("gold" if profit >= 50 else "good",), values=(
            name, theme.fmt_ex(pay), theme.fmt_ex(normal), f"{disc:.0f}%", theme.fmt_ex(profit), note))
        for col, v in (("pay", pay), ("normal", normal), ("disc", disc), ("profit", profit)):
            self.tv.sortval[(iid, col)] = v
        self.urls[iid] = url

    def _end(self, text):
        self.running = False
        self.btn.state(["!disabled"])
        self.status.configure(text=text)

    # ---------------------------------------------------------------- Casa de Câmbio
    def _exchange(self, c):
        try:
            self._say("Lendo os preços no poe.ninja…")
            rows = economy.rows_in_ex(self.app.pricer)
            if not rows:
                raise RuntimeError("o poe.ninja não respondeu. Tente de novo daqui a pouco.")
            found, seen, failed, busy = flips.find(
                self.app.pricer, rows, c["flip_vmin"], c["flip_vmax"], c["flip_look"], c["flip_gain"],
                lambda i, n: self._say(f"[{i}/{n}] comparando os preços em Exalted e em Divine…"),
                lambda: self.stop_flag)
            self.app.q.put(("call", self._fill, found))
            text = f"{'Parado' if self.stop_flag else 'Pronto'}: {len(found)} oportunidade(s) em {seen} itens."
            if found:
                text += f" 1 Divine = {found[0]['div_ex']:.0f} ex agora."
            elif not self.stop_flag and not busy:
                text += " Tente um ganho menor ou outra faixa de valor."
            if failed:
                text += f" Sem cotação para {failed}."
            if busy:
                text += f" ⚠ Lista incompleta: {busy}"
            self.app.q.put(("call", self._end, text))
        except Exception as e:
            self.app.q.put(("call", self._end, f"⚠ Parou: {e}"))

    @staticmethod
    def lot_text(e, lot=None):
        n, cost, back, _ = lot or e["lot"]
        sell = "divine" if e["buy"] == "exalted" else "exalted"
        return f"{n} un.: paga {fmt_cur(cost, e['buy'])}, vende por {fmt_cur(back, sell)}"

    def _fill(self, found):
        for e in found:
            pay, sell = ("ex", "div") if e["buy"] == "exalted" else ("div", "ex")
            other = "divine" if e["buy"] == "exalted" else "exalted"
            falling = e["trend"] < -0.10
            iid = self.tv_ex.insert("", "end", tags=("muted" if falling else "good",), values=(
                e["name"], fmt_cur(e[pay], e["buy"]), fmt_cur(e[sell], other), f"{e['gain'] * 100:.0f}%",
                f"{e['worst'] * 100:.0f}%", fmt_cur(e["limit"], e["buy"]),
                self.lot_text(e) + (" · caindo: venda no mesmo dia" if falling else ""), f"{e['per_day']:,.0f}".replace(",", ".")))
            rate = e["div_ex"]
            for col, v in (("buy", e["ex"] if pay == "ex" else e["div"] * rate),
                           ("sell", e["div"] * rate if sell == "div" else e["ex"]), ("gain", e["gain"]),
                           ("worst", e["worst"]), ("limit", e["limit"] * (1 if pay == "ex" else rate)),
                           ("lot", e["lot"][1] * (1 if pay == "ex" else rate)), ("day", e["per_day"])):
                self.tv_ex.sortval[(iid, col)] = v
            self.rows[iid] = e

    def _picked(self, _e=None):
        sel = self.tv_ex.selection()
        e = self.rows.get(sel[0]) if sel else None
        if not e:
            return
        self.picked = None                          # os dois campos mudam juntos: confere uma vez só
        self.chk_name.configure(text=f"Conferir no jogo: {e['name']}")
        self.ex_var.set(f"{e['ex']:.2f}".rstrip("0").rstrip(".").replace(".", ","))
        self.per_var.set(f"{1 / e['div']:.3f}".rstrip("0").rstrip(".").replace(".", ","))
        self.picked = e
        self._check()

    def _check(self):
        e = self.picked
        if not e:
            return
        ex, per = number(self.ex_var.get()), number(self.per_var.get())
        if not ex or not per:
            self.chk.configure(text="Digite os dois preços que aparecem no jogo.", fg=MUTED)
            return
        g = flips.gain(e["buy"], ex, 1 / per, e["div_ex"])
        lot = flips.lot(e["buy"], ex, 1 / per, e["div_ex"])
        if g >= 0.10 and lot:
            self.chk.configure(text=f"✔ Vale: ganho de {g * 100:.0f}%. {self.lot_text(e, lot)}.", fg=GOOD)
        elif g > 0:
            self.chk.configure(text=f"Ganho de só {g * 100:.0f}%: não compensa o ouro e a espera.", fg=GOLD)
        else:
            self.chk.configure(text=f"✖ Não vale: você perderia {-g * 100:.0f}%.", fg=BAD)

    def _open_exchange(self):
        webbrowser.open(f"https://pathofexile2.com/trade/exchange/poe2/{quote(self.app.pricer.league)}")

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
                    self._row(name, low, normal, res.url, f"{res.count} anúncios · confira os mods")
                    found += 1
            self.app.q.put(("call", self._end, f"Pronto: {found} barganha(s) em {len(uniq)} únicos olhados."))
        except Exception as e:
            self.app.q.put(("call", self._end, f"⚠ Parou: {e}  ({found} encontrada(s) até aqui)"))

    def _open(self, _e):
        sel = self.tv.selection()
        if sel and self.urls.get(sel[0]):
            webbrowser.open(self.urls[sel[0]])

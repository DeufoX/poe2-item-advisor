"""Aba Sessão: ganho por hora, mapas feitos, tempo por mapa e quanto valeu o que você avaliou em cada um."""
import time
import tkinter as tk
from tkinter import filedialog, ttk

import client_log
import layout
import theme
from theme import BG, CARD, FG, GOLD, MUTED


def _dur(sec):
    sec = int(sec)
    h, m = divmod(sec // 60, 60)
    return f"{h}h{m:02d}" if h else f"{m} min"


class SessionTab:
    def __init__(self, app, parent):
        self.app = app
        cfg = app.cfg
        self.items = []                            # (quando, nome, valor ex)
        start = cfg.get("session_start") or 0
        if time.time() - start > 16 * 3600:        # sessão velha: começa outra
            start = time.time()
            cfg["session_start"] = start
        self.items = [tuple(x) for x in cfg.get("session_items", []) if x[0] >= start]
        self.log = client_log.ClientLog(cfg.get("client_log", ""))
        self.log.start(start)

        top = layout.Flow(parent, bg=BG)
        top.pack(fill="x", pady=(6, 4))
        g = top.group()
        ttk.Button(g, text="▶ Nova sessão", style="Accent.TButton", command=self.new_session).pack(side="left")
        g = top.group()
        ttk.Button(g, text="Escolher Client.txt…", command=self.pick_log).pack(side="left")
        g = top.group()
        self.path_lbl = theme.label(g, "", muted=True)
        self.path_lbl.pack(side="left")

        box = tk.Frame(parent, bg=CARD, padx=12, pady=8, highlightthickness=1, highlightbackground=theme.BRONZE)
        box.pack(fill="x", pady=(2, 6))
        self.head = tk.Label(box, text="", bg=CARD, fg=GOLD, font=("Georgia", 12, "bold"), justify="left")
        layout.autowrap(self.head).pack(fill="x")
        self.sub = tk.Label(box, text="", bg=CARD, fg=FG, justify="left")
        layout.autowrap(self.sub).pack(fill="x", pady=(2, 6))

        bal = layout.Flow(box, bg=CARD)
        bal.pack(fill="x")
        g = bal.group()
        tk.Label(g, text="Saldo no começo (ex):", bg=CARD, fg=FG).pack(side="left")
        self.b0 = tk.StringVar(value=str(cfg.get("session_bal0", "")))
        tk.Entry(g, textvariable=self.b0, width=9, bg=BG, fg=FG, relief="flat").pack(side="left", padx=4)
        g = bal.group()
        tk.Label(g, text="Saldo agora (ex):", bg=CARD, fg=FG).pack(side="left")
        self.b1 = tk.StringVar(value=str(cfg.get("session_bal1", "")))
        tk.Entry(g, textvariable=self.b1, width=9, bg=BG, fg=FG, relief="flat").pack(side="left", padx=4)
        g = bal.group()
        self.gain_lbl = tk.Label(g, text="", bg=CARD, fg=theme.GOOD, font=("Segoe UI", 10, "bold"))
        self.gain_lbl.pack(side="left")
        for v in (self.b0, self.b1):
            v.trace_add("write", lambda *a: self.render())
        hint = layout.autowrap(tk.Label(box, bg=CARD, fg=MUTED, text=(
            "Saldo = tudo o que você tem convertido em Exalted (aba Economia ajuda a converter). O ganho dos "
            "mapas abaixo é a soma dos itens que você avaliou com o botão do mouse enquanto estava neles.")))
        hint.pack(fill="x", pady=(6, 0))
        layout.hide_when_short(parent, hint, None)

        tk.Label(parent, text="Por tipo de mapa / área", bg=BG, fg=GOLD, font=("Georgia", 10, "bold")).pack(anchor="w")
        fr, self.agg = theme.table(parent, [("name", "Mapa / área", 240, "w"), ("n", "Vezes", 60, "e"),
                                            ("avg", "Tempo médio", 100, "e"), ("val", "Valor médio (ex)", 120, "e"),
                                            ("rate", "Ex por hora", 100, "e"), ("deaths", "Mortes", 70, "e"),
                                            ("note", "", 300, "w")], height=6)
        fr.pack(fill="x", pady=(2, 6))
        layout.fit_rows(parent, self.agg, 0.2, 2, 6)
        tk.Label(parent, text="Cada mapa / área desta sessão", bg=BG, fg=GOLD,
                 font=("Georgia", 10, "bold")).pack(anchor="w")
        fr, self.tv = theme.table(parent, [("when", "Início", 70, "w"), ("name", "Mapa / área", 220, "w"),
                                           ("lvl", "Nível", 60, "e"), ("kind", "Tipo", 90, "w"),
                                           ("time", "Tempo dentro", 100, "e"), ("deaths", "Mortes", 70, "e"),
                                           ("n", "Itens avaliados", 110, "e"), ("val", "Valor (ex)", 90, "e"),
                                           ("best", "Melhor item", 320, "w")], height=3)
        fr.pack(fill="both", expand=True)
        self.render()
        app.root.after(3000, self._tick)
        app.root.after(6000, lambda: app.on_game_log(self.log))     # ao abrir: etapa/ato/nível pelo log

    # ---------------------------------------------------------------- dados
    def note_item(self, item, value_ex):
        """Chamado quando um item avaliado recebe preço."""
        if value_ex is None:
            return
        name = item.display_name or item.base or "(item)"
        self.items.append((time.time(), name, float(value_ex)))
        self.app.cfg["session_items"] = [list(x) for x in self.items[-500:]]
        self.render()

    def new_session(self):
        now = time.time()
        self.app.cfg["session_start"] = now
        self.app.cfg["session_items"] = []
        self.items = []
        self.b0.set(self.b1.get())
        self.log.start(now)
        self.render()

    def pick_log(self):
        p = filedialog.askopenfilename(title="Client.txt do Path of Exile 2 (pasta logs da instalação)",
                                       filetypes=[("Client.txt", "Client.txt"), ("Texto", "*.txt")])
        if p:
            self.app.cfg["client_log"] = p
            self.log = client_log.ClientLog(p)
            self.log.start(self.app.cfg.get("session_start") or time.time())
            self.render()

    def _tick(self):
        try:
            if self.log.poll():
                self.render()
                self.app.on_game_log(self.log)
            else:
                self._render_head()
        except Exception:
            pass
        self.app.root.after(3000, self._tick)

    # ---------------------------------------------------------------- tela
    def _balance(self):
        try:
            a = float(self.b0.get().replace(",", "."))
            b = float(self.b1.get().replace(",", "."))
            self.app.cfg["session_bal0"], self.app.cfg["session_bal1"] = a, b
            return b - a
        except ValueError:
            return None

    def _render_head(self):
        start = self.app.cfg.get("session_start") or time.time()
        played = time.time() - start
        tot = self.log.totals()
        maps = [r for r in self.log.runs() if r.kind == "mapa"]
        inside = tot.get("mapa", 0) + tot.get("campanha", 0) + tot.get("endgame", 0) + tot.get("outro", 0)
        idle = tot.get("hideout", 0) + tot.get("cidade", 0)
        cur = self.log.current()
        where = (client_log.pretty_map(cur.code) if cur and cur.kind == "mapa" else (cur.name or cur.code)) \
            if cur else "—"
        valued = sum(v for _, _, v in self.items)
        self.head.configure(text=f"Sessão desde {time.strftime('%H:%M', time.localtime(start))} · {_dur(played)}"
                                 f" · agora em: {where}")
        lvl = self.log.level
        self.sub.configure(text=(
            f"Mapas feitos: {len(maps)}"
            + (f" (média {_dur(sum(r.inside for r in maps) / len(maps))} por mapa)" if maps else "")
            + f" · Tempo matando: {_dur(inside)} · Em hideout/cidade: {_dur(idle)}"
            + (f" ({idle / max(1, inside + idle) * 100:.0f}% do tempo)" if inside + idle > 60 else "")
            + f" · Mortes: {len(self.log.deaths)}"
            + f"\nItens avaliados com preço: {len(self.items)} · somam ≈ {theme.fmt_ex(valued)} ex"
            + (f" · {lvl[0]} nível {lvl[2]}" if lvl else "")))
        gain = self._balance()
        if gain is not None and played > 300:
            self.gain_lbl.configure(text=f"Ganho: {gain:+.0f} ex · {gain / (played / 3600):+.0f} ex/hora",
                                    fg=theme.GOOD if gain >= 0 else theme.BAD)
        else:
            self.gain_lbl.configure(text="(preencha os dois saldos para ver o ganho por hora)", fg=MUTED)
        self.path_lbl.configure(text=f"Log do jogo: {self.log.path}" if self.log.path else
                                "⚠ Não achei o Client.txt do jogo: clique em \"Escolher Client.txt…\"")

    def render(self):
        self._render_head()
        runs = self.log.runs(self.items)
        tv = self.tv
        tv.delete(*tv.get_children())
        tv.sortval.clear()
        for r in reversed(runs):
            best = max(r.items, key=lambda x: x[1]) if r.items else None
            tag = "gold" if r.value >= 50 else ("good" if r.value >= 5 else ("muted" if not r.items else ""))
            iid = tv.insert("", "end", tags=(tag,), values=(
                time.strftime("%H:%M", time.localtime(r.first)), r.name, r.level, r.kind, _dur(r.inside),
                r.deaths or "", len(r.items) or "", theme.fmt_ex(r.value) if r.items else "",
                f"{best[0]} ({theme.fmt_ex(best[1])} ex)" if best else ""))
            tv.sortval[(iid, "time")] = r.inside
            tv.sortval[(iid, "val")] = r.value
            tv.sortval[(iid, "lvl")] = r.level
            tv.sortval[(iid, "when")] = r.first
        # agregado por nome
        agg = {}
        for r in runs:
            a = agg.setdefault(r.name, {"n": 0, "t": 0.0, "v": 0.0, "d": 0, "kind": r.kind})
            a["n"] += 1
            a["t"] += r.inside
            a["v"] += r.value
            a["d"] += r.deaths
        self.agg.delete(*self.agg.get_children())
        self.agg.sortval.clear()
        rates = {k: (a["v"] / (a["t"] / 3600) if a["t"] > 60 else 0) for k, a in agg.items()}
        best_rate = max(rates.values(), default=0)
        for name, a in sorted(agg.items(), key=lambda kv: -rates[kv[0]]):
            rate = rates[name]
            note = "o que mais rendeu" if rate and rate == best_rate and a["v"] > 0 else ""
            iid = self.agg.insert("", "end", tags=("good",) if note else (), values=(
                name, a["n"], _dur(a["t"] / a["n"]), theme.fmt_ex(a["v"] / a["n"]),
                theme.fmt_ex(rate), a["d"] or "", note))
            self.agg.sortval[(iid, "rate")] = rate
            self.agg.sortval[(iid, "val")] = a["v"] / a["n"]
            self.agg.sortval[(iid, "n")] = a["n"]
            self.agg.sortval[(iid, "avg")] = a["t"] / a["n"]

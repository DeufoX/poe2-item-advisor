"""Aba Filtro de loot: gera 'PoE2 Advisor.filter' com os destaques do programa por cima do seu filtro."""
import threading
import tkinter as tk
from tkinter import ttk

import layout
import loot_filter
import pob_reader
import sale_prices
import theme
from theme import BG, CARD, FG, GOLD


class FilterTab:
    def __init__(self, app, parent):
        self.app = app
        cfg = app.cfg
        area = layout.ScrollFrame(parent, bg=BG)       # tela baixa: rola em vez de cortar a legenda
        area.pack(fill="both", expand=True)
        parent = area.body
        box = tk.Frame(parent, bg=CARD, padx=12, pady=10, highlightthickness=1, highlightbackground=theme.BRONZE)
        box.pack(fill="x", pady=(8, 6))
        tk.Label(box, text="Filtro de loot do PoE2 Advisor", bg=CARD, fg=GOLD,
                 font=("Georgia", 12, "bold")).pack(anchor="w")
        layout.autowrap(tk.Label(box, bg=CARD, fg=FG, text=(
            "Cria os filtros na pasta do jogo: o filtro que você já usa (ex.: NeverSink) com os destaques do "
            "programa por cima (o que vale dinheiro ou serve pra sua build). São dois arquivos: \"PoE2 Advisor\" "
            "(geral) e \"PoE2 Advisor - Classe\" (ex.: Duelist), que também esconde o equipamento fraco para a "
            "classe da build escolhida lá em cima."))).pack(fill="x", pady=(4, 8))
        self.base_lbl = tk.Label(box, text="", bg=CARD, fg=theme.MUTED, justify="left")
        layout.autowrap(self.base_lbl).pack(fill="x")

        opt = layout.Flow(parent, bg=BG)
        opt.pack(fill="x", pady=4)
        g = opt.group()
        theme.label(g, "Destacar moedas e itens que valem a partir de (ex):").pack(side="left")
        self.min_var = tk.StringVar(value=str(cfg.get("filter_min_ex", 2)))
        tk.Entry(g, textvariable=self.min_var, width=6, bg=CARD, fg=FG, relief="flat").pack(side="left", padx=6)
        self.craft_var = tk.BooleanVar(value=cfg.get("filter_craft", True))
        g = opt.group()
        tk.Checkbutton(g, text="Bases brancas que vendem; sem preço ainda, ilvl", variable=self.craft_var, bg=BG, fg=FG,
                       selectcolor=CARD, activebackground=BG).pack(side="left", padx=0)
        self.ilvl_var = tk.StringVar(value=str(cfg.get("filter_craft_ilvl", 80)))
        ttk.Spinbox(g, from_=60, to=82, textvariable=self.ilvl_var, width=4).pack(side="left", padx=4)
        self.build_var = tk.BooleanVar(value=cfg.get("filter_build", True))
        g = opt.group()
        tk.Checkbutton(g, text="Bases e únicos da build", variable=self.build_var, bg=BG, fg=FG,
                       selectcolor=CARD, activebackground=BG).pack(side="left", padx=0)
        self.cur_var = tk.BooleanVar(value=cfg.get("filter_currency", True))
        g = opt.group()
        tk.Checkbutton(g, text="Nunca esconder currency", variable=self.cur_var, bg=BG, fg=FG,
                       selectcolor=CARD, activebackground=BG).pack(side="left", padx=0)
        self.wis_var = tk.BooleanVar(value=cfg.get("filter_hide_wisdom", True))
        g = opt.group()
        tk.Checkbutton(g, text=f"Esconder Scroll of Wisdom (nível {loot_filter.WISDOM_LEVEL}+)", variable=self.wis_var,
                       bg=BG, fg=FG, selectcolor=CARD, activebackground=BG).pack(side="left", padx=0)
        self.class_var = tk.BooleanVar(value=cfg.get("filter_by_class", True))
        g = opt.group()
        tk.Checkbutton(g, text="Arquivo à parte por classe (esconde equipamento fraco)", variable=self.class_var,
                       bg=BG, fg=FG, selectcolor=CARD, activebackground=BG).pack(side="left", padx=0)
        self.strict_var = tk.BooleanVar(value=cfg.get("filter_strict", False))
        g = opt.group()
        tk.Checkbutton(g, text="Modo restrito: esconder arma e armadura barata (só no arquivo da classe)",
                       variable=self.strict_var, bg=BG, fg=FG, selectcolor=CARD, activebackground=BG).pack(
            side="left", padx=0)
        self.auto_var = tk.BooleanVar(value=cfg.get("filter_auto", True))
        g = opt.group()
        tk.Checkbutton(g, text="Atualizar sozinho ao abrir o programa", variable=self.auto_var, bg=BG, fg=FG,
                       selectcolor=CARD, activebackground=BG).pack(side="left", padx=0)

        row = layout.Flow(parent, bg=BG)
        row.pack(fill="x", pady=8)
        g = row.group()
        self.btn = ttk.Button(g, text="⚙ Gerar / atualizar filtro", style="Accent.TButton", command=self.generate)
        self.btn.pack(side="left")
        self.res = tk.Label(parent, text="", bg=BG, fg=FG, anchor="w", justify="left")
        layout.autowrap(self.res).pack(fill="x")

        legend = tk.Frame(parent, bg=CARD, padx=12, pady=10)
        legend.pack(fill="x", pady=(4, 0))
        tk.Label(legend, text="Como fica no chão", bg=CARD, fg=GOLD, font=("Georgia", 10, "bold")).pack(anchor="w")
        for bg, fg, txt in (("#c81414", "#ffffff", "Fundo vermelho + estrela vermelha no mapa: vale 1 Divine ou mais"),
                            ("#d70096", "#ffffff", "Fundo rosa + estrela rosa: vale 10 ex ou mais"),
                            ("#8c0096", "#ffe1ff", "Fundo roxo + círculo roxo: vale o mínimo escolhido acima (ou 10+ de uma barata)"),
                            ("#5a0064", "#ffbeff", "Fundo roxo escuro, sem som: currency, runa, idol ou essência barata"),
                            ("#14280f", "#d9ccb4", "Borda VERDE: serve para você (base da sua build, rara ou para craft)"),
                            ("#14280f", "#af6025", "Borda VERDE + estrela verde: único que a sua build usa"),
                            ("#0a282d", "#96ffff", "Borda ciano + losango ciano: base branca/mágica para vender"),
                            ("#be550a", "#ffffff", "Fundo laranja + estrela laranja: único que pode valer; identifique"),
                            ("#1e0f05", "#af6025", "Borda marrom, sem som: único barato, bom para desencantar")):
            tk.Label(legend, text="  " + txt + "  ", bg=bg, fg=fg, font=("Segoe UI", 9, "bold")).pack(
                anchor="w", pady=1)
        layout.autowrap(tk.Label(parent, bg=BG, fg=theme.MUTED, text=(
            "No jogo: Opções → Jogo → Filtro de itens → escolha \"PoE2 Advisor - Classe\" (a do personagem que vai "
            "jogar) ou o \"PoE2 Advisor\" geral. Depois de gerar de novo, clique em Recarregar (o jogo não recarrega "
            "sozinho). O filtro da classe nunca esconde únicos, joias, anéis, amuletos, cintos, itens com qualidade "
            "ou soquetes extras nem raros de tier alto. Se trocar o filtro base no jogo, escolha o novo filtro lá, "
            "gere aqui de novo e volte para o do programa."))).pack(fill="x", pady=8)
        self._last_cls = None
        self.show_base()
        if self.auto_var.get() and loot_filter.generated_files():
            app.root.after(8000, lambda: self.generate(quiet=True))
            app.root.after(20000, self._start_prices)

    def show_base(self):
        p, name = loot_filter.current_filter_file()
        self.base_lbl.configure(text=f"Filtro base: {name}" if p else
                                "Filtro base: nenhum encontrado (o filtro terá só os destaques do programa)")

    def _save_opts(self):
        c = self.app.cfg
        try:
            c["filter_min_ex"] = float(self.min_var.get().replace(",", "."))
        except ValueError:
            pass
        try:
            c["filter_craft_ilvl"] = int(self.ilvl_var.get())
        except ValueError:
            pass
        c["filter_craft"], c["filter_build"], c["filter_auto"] = (self.craft_var.get(), self.build_var.get(),
                                                                   self.auto_var.get())
        c["filter_currency"], c["filter_by_class"] = self.cur_var.get(), self.class_var.get()
        c["filter_hide_wisdom"], c["filter_strict"] = self.wis_var.get(), self.strict_var.get()
        return {"min_ex": c.get("filter_min_ex", 2), "craft": c["filter_craft"],
                "craft_ilvl": c.get("filter_craft_ilvl", 80), "build": c["filter_build"],
                "currency": c["filter_currency"], "by_class": c["filter_by_class"],
                "hide_wisdom": c["filter_hide_wisdom"], "sell_ex": c.get("sell_threshold_exalted", 5),
                # sem o arquivo da classe não há o que esconder: as bases continuam como estavam
                "strict": c["filter_strict"] and c["filter_by_class"]}

    def _start_prices(self):
        """Preços das bases e dos únicos em segundo plano; ao terminar, o filtro é gerado de novo com eles."""
        app = self.app
        sale_prices.start(app.pricer, float(app.cfg.get("sell_threshold_exalted", 5)),
                          busy=lambda: getattr(app, "_scan_stop", None) is not None,
                          on_done=lambda n: app.q.put(("call", self._prices_done, n)))

    def _prices_done(self, n):
        if n and self.auto_var.get() and loot_filter.generated_files():
            self.generate(quiet=True)

    def class_changed(self):
        """Trocou de build: se for de outra classe, gera o arquivo dela também."""
        cls = pob_reader.base_class(getattr(self.app, "build_class", ""))
        if (self._last_cls and cls and cls != self._last_cls and self.auto_var.get() and self.class_var.get()
                and loot_filter.generated_files()):
            self.generate(quiet=True)

    def generate(self, quiet=False):
        opts = self._save_opts()
        self.btn.state(["disabled"])
        self.res.configure(text="gerando…", fg=FG)
        app = self.app
        ch = getattr(app.gear, "pob_char", None)
        cls = pob_reader.base_class(getattr(app, "build_class", ""))
        self._last_cls = cls
        lvl = app.cfg.get("char_level")
        if ch and (not cls or pob_reader.same_class(cls, ch.class_name, ch.ascendancy)):
            lvl = getattr(ch, "level", None) or lvl      # o personagem do PoB é o desta build
        try:
            lvl = int(lvl)
        except (TypeError, ValueError):
            lvl = None
        profile, stages = app.profile, list(app.guides.get(app.guide_cb.get(), []))

        def work():
            try:
                files, info, base = loot_filter.write(app.pricer, profile, lvl, opts, cls=cls, stages=stages)
                names = " e ".join(f'"{p.stem}"' for p in files)
                app.q.put(("call", self._done, True, f"✔ Filtro salvo: {names}. " + "; ".join(info), quiet))
            except Exception as e:
                app.q.put(("call", self._done, False, f"⚠ Não consegui gerar o filtro: {e}", quiet))
        threading.Thread(target=work, daemon=True).start()

    def _done(self, ok, text, quiet):
        self.btn.state(["!disabled"])
        self.res.configure(text=text, fg=theme.GOOD if ok else theme.BAD)
        self.show_base()
        if not quiet:
            self.app.set_status(text + ("  No jogo: Opções → Jogo → Filtro → Recarregar." if ok else ""))

"""PoE2 Item Advisor — passe o mouse no item, aperte o atalho e veja se presta para a sua build.

Fluxo: atalho (Ctrl+D) -> o programa manda Ctrl+Alt+C pro jogo -> o PoE2 copia o item ->
o programa lê a área de transferência -> compara com a build do Mobalytics -> busca preço -> mostra.
Também funciona se você mesmo apertar Ctrl+C em cima do item.
"""
import ctypes
import ctypes.wintypes
import json
import os
import re
import queue
import sys
import threading
import time
import tkinter as tk
import traceback
import webbrowser
from pathlib import Path
from tkinter import ttk, messagebox

import build_loader
import campaign_hint
import gear as gearmod
import pob_reader
import pob_auto
import client_log
import craft_coach
import craft_proc
import weapon_dps
import weapon_roles
import jewels
import pob_calc
import rewards
import swap
import updater
import vendor_regex
import encounters
import evaluator
import guide_fetch
import item_parser
import layout
from build_loader import BuildProfile, SLOT_PT
from item_parser import CLASS_TO_CATEGORY, WEAPON_CLASSES
from pricing import Pricer, PriceError, ScanStopped

try:
    import keyboard  # atalhos globais
except Exception:  # pragma: no cover
    keyboard = None
try:
    import ocr
    import ground_reader
    if not ocr.AVAILABLE:
        ground_reader = None
except Exception:  # pragma: no cover
    ground_reader = None

from paths import DATA as HERE, RES, FROZEN
CONFIG_PATH = HERE / "config.json"
DEFAULT_CONFIG = {
    "league": "Conquerors of Wraeclast",
    "build_folder": str(build_loader.DEFAULT_DIR),
    "guide": "",
    "stage": "",
    "hotkey": "ctrl+d",
    "mouse_button": "x2",
    "read_ground_items": True,
    # Ctrl+C simples: com Alt o PoE2 mexe nos nomes dos itens no chão e a cópia falha
    "copy_keys": "ctrl+alt+c",      # cópia avançada: traz tier, prefixo/sufixo e faixa de cada mod
    "only_when_game_focused": True,
    "watch_clipboard": True,
    "sell_threshold_exalted": 5,
    "good_score": 55,
    "overlay_seconds": 25,
    "scan_budget_exalted": 10,
    "char_level": "",
    "trade_status": "securable",
    "user_agent": "poe2-item-advisor/0.1 (ferramenta pessoal)",
}

import theme
from theme import BG, FG, MUTED, CARD, GOLD, BRONZE, PANEL2
MOUSE_CHOICES = [("Lateral da frente (X2)", "x2"), ("Lateral de trás (X1)", "x"),
                 ("Botão do meio (rodinha)", "middle"), ("Nenhum (só teclado)", "")]
CURRENCY_CHOICES = [("Qualquer moeda (valor em Exalted)", None), ("Exalted ou Divine", "exalted_divine"),
                    ("Só Exalted", "exalted"), ("Só Divine", "divine"), ("Só Chaos", "chaos"),
                    ("Só Regal", "regal"), ("Só Alchemy", "alch"), ("Só Vaal", "vaal"),
                    ("Só Annulment", "annul"), ("Só Augmentation", "aug"), ("Só Transmutation", "transmute")]
def _replaces(ev, slot):
    """Anéis e armas: qual item seu sai se você comprar este.
    Com o PoB é o slot em que ele rende mais; sem o PoB, o seu item mais fraco do slot."""
    if slot not in ("Weapon", "Offhand") and gearmod.MULTI_SLOTS.get(slot, 1) < 2:
        return ""
    ps = getattr(ev, "pob_slot", None) if getattr(ev, "pob", None) else None
    if ps:
        where = evaluator.POB_SLOT_PT.get(ps.get("slot"), ps.get("slot") or "")
        name = (ps.get("replacing") or "").split(",")[0].strip()
        if slot in ("Weapon", "Offhand", "Ring"):
            return f"sai {name}" if name else "vazio hoje"      # a posição já está no nome do slot
        return f"{where} · sai {name}" if name else where
    return f"sai {ev.current_name}" if getattr(ev, "current_name", "") else ""


def _replaced_text(ev):
    """Onde o item entra no SEU equipamento e o que sai (pelo PoB, senão pela comparação da nota)."""
    ps = getattr(ev, "pob_slot", None) if getattr(ev, "pob", None) else None
    if ps:
        where = evaluator.POB_SLOT_PT.get(ps.get("slot"), ps.get("slot") or "")
        name = (ps.get("replacing") or "").split(",")[0].strip()
        return f"{where}, no lugar de {name}" if name else f"{where} (vazio hoje)"
    return f"no lugar de {ev.current_name}" if getattr(ev, "current_name", "") else ""


def _improves(ev):
    """O item deixa o personagem melhor do que está? Com o PoB: a conta dele (dano, vida, resistências)
    sai positiva. Sem o PoB: nota maior que a do item que você usa no slot. Slot vazio: melhora."""
    if getattr(ev, "pob", None):
        return (getattr(ev, "pob_gain", 0) or 0) > 1
    cur = getattr(ev, "current_score", None)
    return cur is None or ev.score > cur + 3


def _by_message(listing):
    """Anúncio sem compra instantânea: o vendedor precisa estar online e você manda mensagem (whisper).
    Compra instantânea sempre tem a taxa em ouro ("fee"); venda por mensagem não tem."""
    return not listing.get("fee")


def _scan_choice(bi):
    """Nome da posição na lista "Slot" do Scan (armas e anéis já têm número: "Arma 1", "Anel 2")."""
    if bi.slot == "Charm":
        return f"{bi.label}: {bi.unique or bi.base}"      # no guia todos os charms têm o mesmo número
    return f"{bi.label} ({bi.inventory_id})" if bi.slot == "Jewel" else bi.label


SCAN_SORTS = {
    "Custo-benefício": (lambda r: r["cb"], True),
    "Nota": (lambda r: (r["ev"].score, -(r["exalted"] or 1e9)), True),
    "Preço": (lambda r: r["exalted"] if r["exalted"] is not None else 1e9, False),
    "Nível": (lambda r: r["ev"].item.req_level or 0, False),
    "Slot": (lambda r: (gearmod.pos_order(r["bi"]), r["bi"].label), False),
    "Item": (lambda r: r["ev"].item.display_name, False),
    "Vendedor": (lambda r: (r["listing"].get("account") or {}).get("name", "").lower(), False),
    "Compra": (lambda r: (_by_message(r["listing"]), r["exalted"] if r["exalted"] is not None else 1e9), False),
    "Ganho (PoB)": (lambda r: getattr(r["ev"], "pob_gain", None) if getattr(r["ev"], "pob", None) else -1e9, True),
    "Dano (DPS)": (lambda r: (getattr(r["ev"], "pob_dps_pct", 0) if getattr(r["ev"], "pob", None) else
                              (getattr(r["ev"], "dps", None).total if getattr(r["ev"], "dps", None) else -1)), True),
}
RARITY_COLOR = {"Unique": "#d47b35", "Rare": "#f2e27a", "Magic": "#8f9cff",
                "Normal": "#d9ccb4", "Currency": "#b9a77a", "Gem": "#3fb3a5"}
REASON_COLOR = {"+": theme.GOOD, "-": theme.BAD, "i": theme.INFO}

# slot da build -> categoria do trade (para a lista de compras)
SLOT_CATEGORY = {"Helm": "armour.helmet", "BodyArmour": "armour.chest", "Gloves": "armour.gloves",
                 "Boots": "armour.boots", "Amulet": "accessory.amulet", "Ring": "accessory.ring",
                 "Belt": "accessory.belt", "Charm": "flask.charm", "Jewel": "jewel"}
FAMILY_CATEGORY = {"staff": "weapon.staff", "quarterstaff": "weapon.warstaff", "wand": "weapon.wand",
                   "sceptre": "weapon.sceptre", "bow": "weapon.bow", "crossbow": "weapon.crossbow",
                   "spear": "weapon.spear", "flail": "weapon.flail", "dagger": "weapon.dagger",
                   "claw": "weapon.claw", "talisman": "weapon.talisman", "focus": "armour.focus",
                   "shield": "armour.shield", "buckler": "armour.buckler", "quiver": "armour.quiver"}


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    if CONFIG_PATH.exists():
        try:
            cfg.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
            if not cfg.get("copy_keys_v2"):           # a cópia avançada (Ctrl+Alt+C) passou a ser o padrão
                cfg["copy_keys"], cfg["copy_keys_v2"] = "ctrl+alt+c", True
        except Exception:
            pass
    return cfg


def save_config(cfg):
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")


def cursor_pos():
    pt = ctypes.wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def clipboard_seq():
    try:
        return ctypes.windll.user32.GetClipboardSequenceNumber()
    except Exception:
        return None


def game_focused():
    try:
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        buf = ctypes.create_unicode_buffer(256)
        ctypes.windll.user32.GetWindowTextW(hwnd, buf, 256)
        return "Path of Exile" in buf.value
    except Exception:
        return True


class Overlay:
    """Janelinha sem borda, sempre por cima, perto do mouse."""

    def __init__(self, app):
        self.app = app
        self.win = None
        self.hide_job = None
        self.pos = None
        self.current_raw = None
        self.last = None                 # (ev, texto do preço, link) da última janelinha, para o atalho
        self.panel = None                # recompensas, monstro de essência ou baú (no lugar de last)

    def toggle(self):
        """Atalho: esconde a janelinha, ou mostra de novo a última avaliação."""
        if self.win is not None:
            self.close()
        elif self.panel:
            self.show_panel(self.panel, keep_pos=True)
        elif self.last:
            self.show(*self.last, keep_pos=True)

    def _pin_toggle(self):
        cfg = self.app.cfg
        cfg["overlay_pinned"] = not cfg.get("overlay_pinned")
        if cfg["overlay_pinned"] and self.win is not None:
            cfg["overlay_pos"] = [self.win.winfo_x(), self.win.winfo_y()]
        self.pin_btn.configure(text="📌 Fixada" if cfg["overlay_pinned"] else "📌 Fixar aqui")

    def _craft_toggle(self):
        """Liga/desliga o avaliador de craft; ligado, vale também para os próximos itens copiados."""
        self.app.cfg["overlay_craft"] = not self.app.cfg.get("overlay_craft")
        save_config(self.app.cfg)
        if self.last:
            self.show(*self.last, keep_pos=True)

    def _drag_start(self, e):
        self._drag = (e.x_root - self.win.winfo_x(), e.y_root - self.win.winfo_y())

    def _drag_move(self, e):
        if self.win is not None and getattr(self, "_drag", None):
            x, y = e.x_root - self._drag[0], e.y_root - self._drag[1]
            self.win.geometry(f"+{x}+{y}")
            self.pos = (x, y)
            if self.app.cfg.get("overlay_pinned"):
                self.app.cfg["overlay_pos"] = [x, y]

    def close(self, *_):
        if self.win is not None:
            self.win.destroy()
            self.win = None

    def _frame(self):
        """Janelinha nova e vazia, sem borda; devolve a área do conteúdo."""
        self.close()
        w = tk.Toplevel(self.app.root)
        self.win = w
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        try:
            w.attributes("-alpha", 0.96)
        except tk.TclError:
            pass
        w.configure(bg=theme.BRONZE_HI)
        mid = tk.Frame(w, bg=BG)
        mid.pack(padx=1, pady=1)
        inner = tk.Frame(mid, bg=BRONZE)
        inner.pack(padx=2, pady=2)
        body = tk.Frame(inner, bg=BG, padx=12, pady=10)
        body.pack(padx=1, pady=1)
        return body

    def _title(self, body, title):
        title.pack(anchor="w")
        for wd in (title, body):                       # arraste pelo título (ou pelo fundo) para mudar de lugar
            wd.bind("<ButtonPress-1>", self._drag_start)
            wd.bind("<B1-Motion>", self._drag_move)
        tk.Frame(body, bg=BRONZE, height=1).pack(fill="x", pady=(4, 2))

    def show(self, ev, price_text="buscando preço…", price_url="", keep_pos=False):
        self.last, self.panel = (ev, price_text, price_url), None
        body = self._frame()
        it = ev.item

        title = tk.Label(body, text=it.display_name or "(item)", bg=BG, fg=RARITY_COLOR.get(it.rarity, GOLD),
                         font=theme.TITLE_FONT, wraplength=440, justify="left", cursor="fleur")
        self._title(body, title)
        sub = f"{it.item_class} · {it.rarity}"
        if it.item_level:
            sub += f" · ilvl {it.item_level}"
        if it.req_level:
            sub += f" · req. nível {it.req_level}"
        tk.Label(body, text=sub, bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w")

        row = tk.Frame(body, bg=BG)
        row.pack(anchor="w", pady=(8, 4))
        for text, color in ev.verdicts or [("ANALISANDO…", "#555")]:
            tk.Label(row, text=f" {text} ", bg=color, fg="#111", font=("Segoe UI", 10, "bold")).pack(
                side="left", padx=(0, 6))

        if it.is_equipment and self.app.profile:
            bar = tk.Frame(body, bg=BG)
            bar.pack(anchor="w", fill="x", pady=(2, 2))
            tk.Label(bar, text=f"Serve pra build: {ev.score}/100", bg=BG, fg=FG,
                     font=("Segoe UI", 9, "bold")).pack(side="left")
            c = tk.Canvas(bar, width=160, height=10, bg=PANEL2, highlightthickness=1,
                          highlightbackground=BRONZE)
            c.pack(side="left", padx=8)
            col = theme.GOOD if ev.score >= 55 else (GOLD if ev.score >= 30 else theme.BAD)
            c.create_rectangle(0, 0, int(160 * ev.score / 100), 10, fill=col, width=0)
            if ev.compare_to:
                tk.Label(body, text=f"Modelo do guia: {ev.compare_to}", bg=BG, fg=MUTED,
                         font=("Segoe UI", 8)).pack(anchor="w")

        coach_on = craft_coach.allowed_item(it) and self.app.cfg.get("overlay_craft")
        sw = getattr(ev, "swap", None)
        if sw is not None and not coach_on:                 # substitui alguma das armas/anéis que você usa?
            col = {"good": theme.GOOD, "mid": GOLD, "bad": theme.BAD, "info": MUTED}
            box = tk.Frame(body, bg=CARD, padx=8, pady=5, highlightthickness=1, highlightbackground=col[sw.level])
            box.pack(anchor="w", fill="x", pady=(6, 2))
            tk.Label(box, text=f"⇄ {sw.title}", bg=CARD, fg=col[sw.level], font=("Segoe UI", 10, "bold"),
                     wraplength=440, justify="left").pack(anchor="w")
            for lv, text in swap.lines(sw):
                tk.Label(box, text=text, bg=CARD, fg=col[lv], font=("Segoe UI", 9), wraplength=440,
                         justify="left").pack(anchor="w")

        self.price_lbl = tk.Label(body, text=f"💰 {price_text}", bg=BG, fg=GOLD,
                                  font=("Segoe UI", 10, "bold"), wraplength=440, justify="left")
        self.price_lbl.pack(anchor="w", pady=(6, 4))

        if coach_on:                       # avaliador de craft no lugar dos motivos (que seguem na aba Como usar)
            adv = self.app.coach(ev)
            col = {"good": theme.GOOD, "mid": GOLD, "bad": theme.BAD, "info": MUTED}
            box = tk.Frame(body, bg=CARD, padx=8, pady=6, highlightthickness=1,
                           highlightbackground=col[adv.level] if adv else BRONZE)
            box.pack(anchor="w", fill="x")
            tk.Label(box, text=f"⚒ {adv.title}" if adv else "⚒ Calculando o craft (na primeira vez de cada base leva uns 10 s)…", bg=CARD,
                     fg=col[adv.level] if adv else MUTED, font=("Segoe UI", 10, "bold"), wraplength=440,
                     justify="left").pack(anchor="w")
            for lv, text in (adv.lines if adv else []):
                tk.Label(box, text=text, bg=CARD, fg=col[lv], font=("Segoe UI", 9), wraplength=440,
                         justify="left").pack(anchor="w")
        elif ev.reasons:
            box = tk.Frame(body, bg=CARD, padx=8, pady=6, highlightthickness=1, highlightbackground="#3a2e20")
            box.pack(anchor="w", fill="x")
            reasons = [r for r in ev.reasons if sw is None or not r[1].startswith("Path of Building")]
            for sign, text in reasons[:14]:
                mark = {"+": "✔", "-": "✘", "i": "•"}[sign]
                tk.Label(box, text=f"{mark} {text}", bg=CARD, fg=REASON_COLOR[sign],
                         font=("Segoe UI", 9), wraplength=440, justify="left").pack(anchor="w")

        btns = tk.Frame(body, bg=BG)
        btns.pack(anchor="w", pady=(8, 0))
        self.trade_btn = theme.button(btns, text="Abrir no trade", accent=True, state="disabled")
        self.trade_btn.pack(side="left")
        if craft_coach.allowed_item(it):
            theme.button(btns, text="Ver avaliação" if coach_on else "⚒ Avaliar craft",
                         command=self._craft_toggle).pack(side="left", padx=(6, 0))
        theme.button(btns, text="Fechar", command=self.close).pack(side="left", padx=6)
        self.pin_btn = theme.button(btns, text="📌 Fixada" if self.app.cfg.get("overlay_pinned") else "📌 Fixar aqui",
                                    command=self._pin_toggle)
        self.pin_btn.pack(side="left")
        tk.Label(body, text=f"{self.app.cfg.get('overlay_toggle_key', 'ctrl+alt+h').upper()}: esconder/mostrar"
                 + (" · usou uma currency? Copie o item de novo" if coach_on else ""),
                 bg=BG, fg=MUTED, font=("Segoe UI", 8)).pack(anchor="w", pady=(4, 0))
        if price_url:
            self.set_url(price_url)
        self._place(keep_pos)

    def show_panel(self, p, keep_pos=False):
        """Conselho lido da tela (encounters.Panel): recompensas da expedição, monstro de essência ou baú."""
        self.last, self.panel, self.current_raw = None, p, None
        body = self._frame()
        col = {"good": theme.GOOD, "mid": GOLD, "bad": theme.BAD, "info": MUTED, "": FG}
        self._title(body, tk.Label(body, text=p.title, bg=BG, fg=GOLD, font=theme.TITLE_FONT, cursor="fleur"))
        tk.Label(body, text=f" {p.head} ", bg=col[p.level], fg="#111", font=("Segoe UI", 10, "bold"),
                 wraplength=440, justify="left").pack(anchor="w", pady=(8, 2))
        if p.sub:
            tk.Label(body, text=p.sub, bg=BG, fg=GOLD, font=("Segoe UI", 10, "bold"), wraplength=440,
                     justify="left").pack(anchor="w", pady=(2, 4))
        if p.rows:
            box = tk.Frame(body, bg=CARD, padx=8, pady=6, highlightthickness=1, highlightbackground="#3a2e20")
            box.pack(anchor="w", fill="x")
            box.columnconfigure(0, weight=1)
            for i, (text, value, note, lv) in enumerate(p.rows):
                for c, (t, side) in enumerate(((text, "w"), (value, "e"), (note, "w"))):
                    tk.Label(box, text=t, bg=CARD, fg=col[lv], font=("Segoe UI", 9, "bold" if lv == "good" else "normal")
                             ).grid(row=i, column=c, sticky=side, padx=(0 if c == 0 else 12, 0))
        for lv, text in p.notes:
            tk.Label(body, text=text, bg=BG, fg=col[lv], font=("Segoe UI", 9), wraplength=440, justify="left").pack(
                anchor="w", pady=(4, 0))
        btns = tk.Frame(body, bg=BG)
        btns.pack(anchor="w", pady=(8, 0))
        theme.button(btns, text="Fechar", command=self.close).pack(side="left")
        self.pin_btn = theme.button(btns, text="📌 Fixada" if self.app.cfg.get("overlay_pinned") else "📌 Fixar aqui",
                                    command=self._pin_toggle)
        self.pin_btn.pack(side="left", padx=6)
        tk.Label(body, text=f"Preços do poe.ninja · {self.app.cfg.get('overlay_toggle_key', 'ctrl+alt+h').upper()}: "
                            "esconder/mostrar", bg=BG, fg=MUTED, font=("Segoe UI", 8)).pack(anchor="w", pady=(4, 0))
        self._place(keep_pos)

    def _place(self, keep_pos):
        """Põe a janelinha perto do mouse (ou onde ela foi fixada) e marca a hora de sumir."""
        root, w = self.app.root, self.win
        w.update_idletasks()
        sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
        ww, wh = w.winfo_width(), w.winfo_height()
        pinned = self.app.cfg.get("overlay_pinned") and self.app.cfg.get("overlay_pos")
        if pinned:
            x, y = self.app.cfg["overlay_pos"]
            x, y = min(max(0, x), sw - 60), min(max(0, y), sh - 60)
        elif keep_pos and self.pos:
            x, y = self.pos
            y = min(y, sh - wh - 40)
        else:
            x, y = root.winfo_pointerxy()
            x = x + 24 if x + 24 + ww < sw else x - ww - 24
            y = min(max(10, y - wh // 3), sh - wh - 40)
        self.pos = (x, y)
        w.geometry(f"+{x}+{y}")
        if self.hide_job:
            root.after_cancel(self.hide_job)
        secs = int(self.app.cfg.get("overlay_seconds", 25))
        if secs > 0:
            self.hide_job = root.after(secs * 1000, self.close)

    def set_price(self, text, url="", verdicts=None):
        if self.win is None:
            return
        self.price_lbl.configure(text=f"💰 {text}")
        if self.last:
            self.last = (self.last[0], text, url or self.last[2])
        if url:
            self.set_url(url)

    def set_url(self, url):
        self.trade_btn.configure(state="normal", command=lambda: webbrowser.open(url))


class App:
    def __init__(self):
        self.cfg = load_config()
        self.root = tk.Tk()
        self.root.title("PoE2 Item Advisor")
        self.root.configure(bg=BG)
        try:
            self.root.iconbitmap(default=str(RES / "assets" / "icone.ico"))   # vale também para as janelinhas
        except Exception:
            pass
        self.q = queue.Queue()
        self.guides = {}
        self._fetching, self._fetch_stop, self._link_win = False, threading.Event(), None   # build pelo link
        self.profile = None
        self.last_clip = clipboard_seq()   # ignora o que já estava copiado ao abrir
        self.items_seen = 0
        self.pricer = Pricer(self.cfg["league"], self.cfg["user_agent"], self.cfg.get("trade_status", "securable"))
        self.overlay = Overlay(self)
        self.campaign = campaign_hint.CampaignHint(self)
        self.gear = gearmod.Gear(HERE / "meu_equipamento.json")
        import craft

        def _cur_ex(name):                     # preço de moeda em ex, sem acessar a rede (usa o que já carregou)
            v, ex = self.pricer.ninja_by_name.get(name.lower()), self.pricer.ninja_by_id.get("exalted")
            return v / ex if v is not None and ex else None
        craft.PRICE = _cur_ex
        self.calc = pob_calc.PobCalc()
        self._calc_busy = self._calc_again = False
        evaluator.POB_HOOK = self._pob_hook
        self.recording = False
        self.shopping_rows = {}
        self._build_ui()
        self._fit_window()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.reload_builds()
        threading.Thread(target=self._warmup, daemon=True).start()
        self._register_hotkey()
        self.root.after(100, self._pump)
        self.root.after(400, self._watch_clipboard)
        self.refresh_pob_list()
        if self.gear.pob_file is not None:
            self._guess_act()
            self._load_resist_fields()
            self.refresh_gear()
            self._update_pob_label()
        self.root.after(1500, self._auto_pick_pob)
        self.root.after(4000, self._watch_pob)
        self._upd_busy = False
        self._swap_last = (None, None)
        self._coach = (None, None)
        self.craft = craft_proc.CraftProc()
        if FROZEN:
            threading.Thread(target=updater.cleanup, daemon=True).start()
            if self.cfg.get("check_updates", True):
                self.root.after(6000, lambda: self.check_update(quiet=True))

    # ------------------------------------------------------------------ UI
    def _fit_window(self):
        """Abre como você deixou da última vez, mas sempre dentro da tela em que está."""
        self.root.update_idletasks()
        k = layout.scale(self.root)
        ax, ay, aw, ah = layout.work_area(self.root)
        self.root.minsize(min(int(920 * k), aw - 16), min(int(620 * k), ah - 40))
        w, h = min(int(1360 * k), aw - 16), min(int(820 * k), ah - 40)
        centre = f"{w}x{h}+{ax + (aw - w) // 2}+{ay + max(0, (ah - h) // 2 - 20)}"
        self.root.geometry(layout.clamp_geometry(self.root, self.cfg.get("window_geometry")) or centre)
        if self.cfg.get("window_zoomed"):
            self.root.state("zoomed")

    def _on_close(self):
        self._closing = True
        for part in (self.craft, self.calc):
            try:
                part.stop()
            except Exception:
                pass
        try:
            state = self.root.state()
            if state != "iconic":                  # minimizada: vale o que já estava guardado
                self.cfg["window_zoomed"] = state == "zoomed"
            if state == "normal":
                self.cfg["window_geometry"] = self.root.geometry()
            save_config(self.cfg)
        finally:
            self.root.destroy()

    def _build_ui(self):
        theme.apply(self.root)

        top = tk.Frame(self.root, bg=BG, padx=10, pady=8)
        top.pack(fill="x")
        top = layout.Flow(top, bg=BG, vgap=6)      # quebra de linha sozinho em janela estreita
        top.pack(fill="x")

        def check(g, text, var, cmd):
            tk.Checkbutton(g, text=text, variable=var, bg=BG, fg=FG, selectcolor=CARD, activebackground=BG,
                           command=cmd).pack(side="left", padx=(0, 4))
        g = top.group()
        tk.Label(g, text="Build:", bg=BG, fg=FG).pack(side="left")
        self.guide_cb = ttk.Combobox(g, state="readonly", width=44)
        self.guide_cb.pack(side="left", padx=(4, 0))
        self.guide_cb.bind("<<ComboboxSelected>>", lambda e: self._on_guide())
        g = top.group()
        tk.Label(g, text="Etapa:", bg=BG, fg=FG).pack(side="left")
        self.stage_cb = ttk.Combobox(g, state="readonly", width=28)
        self.stage_cb.pack(side="left", padx=(4, 0))
        self.stage_cb.bind("<<ComboboxSelected>>", lambda e: self._on_stage())
        g = top.group()
        ttk.Button(g, text="Recarregar", command=self.reload_builds).pack(side="left")
        ttk.Button(g, text="Pasta…", command=self.choose_build_folder).pack(side="left", padx=(6, 0))
        ttk.Button(g, text="Link da build…", command=self.ask_build_link).pack(side="left", padx=(6, 0))
        g = top.group()
        self.follow_var = tk.BooleanVar(value=self.cfg.get("follow_game", True))
        check(g, "Seguir o jogo (etapa, ato e nível pelo log)", self.follow_var,
              lambda: self.cfg.__setitem__("follow_game", self.follow_var.get()))
        g = top.group()
        self.campaign_var = tk.BooleanVar(value=self.cfg.get("campaign_hint", True))
        check(g, "Avisar bônus da campanha no mapa", self.campaign_var,
              lambda: self.cfg.__setitem__("campaign_hint", self.campaign_var.get()))
        g = top.group()
        tk.Label(g, text="Liga:", bg=BG, fg=FG).pack(side="left")
        self.league_var = tk.StringVar(value=self.cfg["league"])
        e = ttk.Entry(g, textvariable=self.league_var, width=26)
        e.pack(side="left", padx=(4, 0))
        e.bind("<FocusOut>", lambda ev: self._on_league())
        e.bind("<Return>", lambda ev: self._on_league())
        g = top.group()
        tk.Label(g, text="Vender no trade a partir de (ex):", bg=BG, fg=FG).pack(side="left")
        self.thr_var = tk.StringVar(value=str(self.cfg["sell_threshold_exalted"]))
        t = ttk.Entry(g, textvariable=self.thr_var, width=6)
        t.pack(side="left", padx=(4, 0))
        t.bind("<FocusOut>", lambda ev: self._on_threshold())
        g = top.group()
        tk.Label(g, text="Botão do mouse (com ele em cima do item):", bg=BG, fg=FG).pack(side="left")
        self.mouse_cb = ttk.Combobox(g, state="readonly", width=24, values=[n for n, _ in MOUSE_CHOICES])
        cur = next((n for n, v in MOUSE_CHOICES if v == self.cfg.get("mouse_button", "x2")), MOUSE_CHOICES[0][0])
        self.mouse_cb.set(cur)
        self.mouse_cb.pack(side="left", padx=(4, 0))
        self.mouse_cb.bind("<<ComboboxSelected>>", lambda e: self._on_mouse_choice())
        g = top.group()
        tk.Label(g, text="Defesa:", bg=BG, fg=FG).pack(side="left")
        self.def_vars = {}
        for d in build_loader.DEF_TYPES:
            v = tk.BooleanVar(value=False)
            self.def_vars[d] = v
            check(g, build_loader.DEF_PT[d], v, self._on_defence)

        nb = ttk.Notebook(self.root)
        nb.pack(fill="both", expand=True, padx=10, pady=(0, 6))
        layout.fit_tabs(nb)

        # --- aba último item
        tab1 = tk.Frame(nb, bg=BG)
        nb.add(tab1, text="Como usar")
        self.last_txt = tk.Text(tab1, bg=CARD, fg=FG, relief="flat", wrap="word", font=("Segoe UI", 10),
                                padx=10, pady=8)
        self.last_txt.pack(fill="both", expand=True)
        for k, c in REASON_COLOR.items():
            self.last_txt.tag_configure(k, foreground=c)
        self.last_txt.tag_configure("h", foreground=GOLD, font=("Segoe UI", 12, "bold"))
        self.last_txt.tag_configure("v", foreground=GOLD, font=("Segoe UI", 10, "bold"))
        mb = next((n for n, v in MOUSE_CHOICES if v and v == self.cfg.get("mouse_button")), None)
        hk = (f"o botão {mb.split(' (')[0].lower()} do mouse, ou " if mb else "") + self.cfg["hotkey"].upper()
        self._show_intro(hk)

        # --- aba lista de compras
        tab2 = tk.Frame(nb, bg=BG)
        nb.add(tab2, text="Compras")
        bar = layout.Flow(tab2, bg=BG)
        bar.pack(fill="x", pady=4)
        g = bar.group()
        ttk.Button(g, text="Buscar preços no trade", command=self.fetch_shopping_prices, style="Accent.TButton").pack(side="left")
        g = bar.group()
        tk.Label(g, text="Duplo clique numa linha abre a busca no site de trade.", bg=BG,
                 fg=MUTED).pack(side="left")
        cols = ("slot", "item", "mods", "preco")
        self.tree = ttk.Treeview(tab2, columns=cols, show="headings")
        for c, txt, wdt in (("slot", "Slot", 165), ("item", "Item", 190), ("mods", "Mods que a build pede", 340),
                            ("preco", "Preço", 160)):
            self.tree.heading(c, text=txt)
            self.tree.column(c, width=wdt, anchor="w")
        layout.fit_columns(self.tree)
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", self._open_row)

        # --- aba scan do mercado
        tab4 = tk.Frame(nb, bg=BG)
        nb.add(tab4, text="Scan")
        r1 = layout.Flow(tab4, bg=BG)
        r1.pack(fill="x", pady=(6, 2))
        g = r1.group()
        tk.Label(g, text="Slot:", bg=BG, fg=FG).pack(side="left")
        self.scan_slot_cb = ttk.Combobox(g, state="readonly", width=22)
        self.scan_slot_cb.pack(side="left", padx=(4, 0))
        g = r1.group()
        tk.Label(g, text="Pagar com:", bg=BG, fg=FG).pack(side="left")
        self.cur_cb = ttk.Combobox(g, state="readonly", width=30, values=[n for n, _ in CURRENCY_CHOICES])
        self.cur_cb.set(next((n for n, v in CURRENCY_CHOICES if v == self.cfg.get("scan_currency")),
                             CURRENCY_CHOICES[0][0]))
        self.cur_cb.pack(side="left", padx=(4, 0))
        g = r1.group()
        tk.Label(g, text="Orçamento por item:", bg=BG, fg=FG).pack(side="left")
        self.budget_var = tk.StringVar(value=str(self.cfg.get("scan_budget_exalted", 10)))
        ttk.Entry(g, textvariable=self.budget_var, width=7).pack(side="left", padx=(4, 0))
        # nível exigido pelo item: o mínimo corta bases de nível baixo (pouca armadura/evasão);
        # o máximo é o seu nível (segue o jogo pelo log)
        g = r1.group()
        tk.Label(g, text="Nível do item:", bg=BG, fg=FG).pack(side="left")
        self.minlevel_var = tk.StringVar(value=str(self.cfg.get("scan_min_level", "")))
        ttk.Entry(g, textvariable=self.minlevel_var, width=4).pack(side="left", padx=(4, 2))
        tk.Label(g, text="a", bg=BG, fg=FG).pack(side="left")
        self.level_var = tk.StringVar(value=str(self.cfg.get("char_level", "")))
        ttk.Entry(g, textvariable=self.level_var, width=4).pack(side="left", padx=(2, 0))
        g = r1.group()
        tk.Label(g, text="Anúncios por slot:", bg=BG, fg=FG).pack(side="left")
        self.depth_cb = ttk.Combobox(g, state="readonly", width=5, values=["20", "40", "60", "100"])
        self.depth_cb.set(str(self.cfg.get("scan_depth", 20)))
        self.depth_cb.pack(side="left", padx=(4, 0))
        g = r1.group()
        self.scan_btn = ttk.Button(g, text="🔎 Escanear mercado", command=self.run_scan, style="Accent.TButton")
        self.scan_btn.pack(side="left")
        self.stop_btn = ttk.Button(g, text="⏹ Parar busca", command=self.stop_scan, state="disabled")
        self.stop_btn.pack(side="left", padx=(6, 0))
        r3 = layout.Flow(tab4, bg=BG)              # opções da busca
        r3.pack(fill="x", pady=(0, 2))
        self.use_gear_var = tk.BooleanVar(value=bool(self.cfg.get("scan_use_gear", True)))
        g = r3.group()
        tk.Checkbutton(g, text="Considerar meu equipamento", variable=self.use_gear_var, bg=BG, fg=FG,
                       selectcolor=CARD, activebackground=BG, activeforeground=FG).pack(side="left")
        self.pob_before_scan_var = tk.BooleanVar(value=bool(self.cfg.get("scan_update_pob", True)))
        g = r3.group()
        tk.Checkbutton(g, text="Atualizar pelo PoB antes", variable=self.pob_before_scan_var, bg=BG, fg=FG,
                       selectcolor=CARD, activebackground=BG, activeforeground=FG).pack(side="left")
        self.in_person_var = tk.BooleanVar(value=bool(self.cfg.get("scan_in_person", False)))
        g = r3.group()
        tk.Checkbutton(g, text="Incluir venda por mensagem (não instantânea)", variable=self.in_person_var,
                       bg=BG, fg=FG, selectcolor=CARD, activebackground=BG,
                       activeforeground=FG).pack(side="left")
        self.keep_uniques_var = tk.BooleanVar(value=bool(self.cfg.get("scan_keep_uniques", True)))
        g = r3.group()
        tk.Checkbutton(g, text="Manter os únicos que uso (não busca troca para eles)",
                       variable=self.keep_uniques_var, bg=BG, fg=FG, selectcolor=CARD, activebackground=BG,
                       activeforeground=FG).pack(side="left")

        # joias para os espaços que o personagem tem na árvore (e dentro de itens), contados pelo PoB
        self.jewel_table = None                    # quanto cada mod de joia rende (para avaliar joia dropada)
        self.jewel_sockets = None                  # None = ainda não sabemos (PoB sem build)
        self.jewels_var = tk.BooleanVar(value=bool(self.cfg.get("scan_jewels", True)))
        g = r3.group()
        self.jewels_chk = tk.Checkbutton(g, text="Buscar joias", variable=self.jewels_var, bg=BG, fg=FG,
                                         selectcolor=CARD, activebackground=BG, activeforeground=FG)
        self.jewels_chk.pack(side="left")

        r2 = layout.Flow(tab4, bg=BG)              # filtros da tabela (não precisa escanear de novo)
        r2.pack(fill="x", pady=(2, 4))
        g = r2.group()
        tk.Label(g, text="Filtros →  Slot:", bg=BG, fg=FG).pack(side="left")
        self.filter_slot_cb = ttk.Combobox(g, state="readonly", width=18, values=["Todos"])
        self.filter_slot_cb.set("Todos")
        self.filter_slot_cb.pack(side="left", padx=(4, 0))
        self.filter_slot_cb.bind("<<ComboboxSelected>>", lambda e: self.render_scan())
        g = r2.group()
        tk.Label(g, text="Nota:", bg=BG, fg=FG).pack(side="left")
        self.minscore_var = tk.StringVar(value=str(self.cfg.get("scan_min_score", 40)))
        ms = ttk.Spinbox(g, from_=0, to=100, increment=5, textvariable=self.minscore_var, width=4,
                         command=self.render_scan)
        ms.pack(side="left", padx=(4, 2))
        ms.bind("<KeyRelease>", lambda e: self.render_scan())
        tk.Label(g, text="a", bg=BG, fg=FG).pack(side="left")
        self.maxscore_var = tk.StringVar(value="100")
        xs = ttk.Spinbox(g, from_=0, to=100, increment=5, textvariable=self.maxscore_var, width=4,
                         command=self.render_scan)
        xs.pack(side="left", padx=(2, 0))
        xs.bind("<KeyRelease>", lambda e: self.render_scan())
        g = r2.group()
        tk.Label(g, text="Preço (ex):", bg=BG, fg=FG).pack(side="left")
        self.minprice_var = tk.StringVar(value="")
        np_ = ttk.Entry(g, textvariable=self.minprice_var, width=6)
        np_.pack(side="left", padx=(4, 2))
        np_.bind("<KeyRelease>", lambda e: self.render_scan())
        tk.Label(g, text="a", bg=BG, fg=FG).pack(side="left")
        self.maxprice_var = tk.StringVar(value="")
        mp = ttk.Entry(g, textvariable=self.maxprice_var, width=6)
        mp.pack(side="left", padx=(2, 0))
        mp.bind("<KeyRelease>", lambda e: self.render_scan())
        g = r2.group()
        tk.Label(g, text="Mostrar por slot:", bg=BG, fg=FG).pack(side="left")
        self.topn_cb = ttk.Combobox(g, state="readonly", width=6, values=["3", "5", "10", "Todos"])
        self.topn_cb.set(str(self.cfg.get("scan_top", "5")))
        self.topn_cb.pack(side="left", padx=(4, 0))
        self.topn_cb.bind("<<ComboboxSelected>>", lambda e: self.render_scan())
        g = r2.group()
        tk.Label(g, text="Ordenar por:", bg=BG, fg=FG).pack(side="left")
        self.sort_cb = ttk.Combobox(g, state="readonly", width=16, values=list(SCAN_SORTS))
        self.sort_cb.set(self.cfg.get("scan_sort", "Custo-benefício"))
        self.sort_cb.pack(side="left", padx=(4, 0))
        self.sort_cb.bind("<<ComboboxSelected>>", lambda e: self.render_scan())
        # filtro da tabela (não precisa escanear de novo): esconde o que deixa o personagem pior
        self.only_better_var = tk.BooleanVar(value=bool(self.cfg.get("scan_only_better", False)))
        g = r2.group()
        tk.Checkbutton(g, text="Só o que melhora meu personagem", variable=self.only_better_var,
                       command=self._on_only_better, bg=BG, fg=FG, selectcolor=CARD, activebackground=BG,
                       activeforeground=FG).pack(side="left")
        g = r2.group()
        tk.Label(g, text="Prioridade:", bg=BG, fg=FG).pack(side="left")
        pob_calc.FOCUS = self.cfg.get("scan_focus", "equilibrado")
        if pob_calc.FOCUS not in pob_calc.FOCUS_NAMES:
            pob_calc.FOCUS = "equilibrado"
        self.focus_cb = ttk.Combobox(g, state="readonly", width=14, values=list(pob_calc.FOCUS_NAMES.values()))
        self.focus_cb.set(pob_calc.FOCUS_NAMES[pob_calc.FOCUS])
        self.focus_cb.pack(side="left", padx=(4, 6))
        self.focus_cb.bind("<<ComboboxSelected>>", lambda e: self._on_focus())
        g = r2.group()
        tk.Label(g, text="(Sobrevivência: pesa mais o EHP do PoB, isto é vida, armadura, evasão e resistências, "
                          "e menos o DPS)", bg=BG, fg=MUTED).pack(side="left", padx=0)
        hint = layout.autowrap(tk.Label(
            tab4, bg=BG, fg=MUTED,
            text="Clique no cabeçalho de uma coluna para ordenar. Duplo clique abre o anúncio no site: "
                 "compra instantânea = saquinho verde (Travel to Hideout); venda por mensagem = a mensagem "
                 "para o vendedor já fica copiada, é só colar no chat do jogo (Enter, Ctrl+V, Enter)."))
        hint.pack(fill="x")
        scols = ("slot", "item", "nota", "dano", "preco", "ex", "cb", "req", "compra", "vendedor")
        self.scan_tree = ttk.Treeview(tab4, columns=scols, show="headings", height=3)
        for c, txt, wdt in (("slot", "Slot", 250), ("item", "Item", 230), ("nota", "Nota", 50),
                            ("dano", "O que muda (PoB)", 260),
                            ("preco", "Preço anunciado", 130), ("ex", "Em Exalted", 85),
                            ("cb", "Nota por ex", 85), ("req", "Nível", 50), ("compra", "Compra", 95),
                            ("vendedor", "Vendedor", 170)):
            self.scan_tree.heading(c, text=txt, command=lambda col=c: self._sort_by_column(col))
            self.scan_tree.column(c, width=wdt, anchor="w")
        self.scan_tree.tag_configure("gone", foreground=MUTED)      # anúncio que já saiu do site
        self.scan_tree.tag_configure("pick", foreground=GOLD)       # joia sugerida para um espaço
        layout.fit_columns(self.scan_tree)
        self.scan_tree.bind("<Double-1>", self._open_scan_row)
        self.scan_tree.bind("<<TreeviewSelect>>", self._on_scan_select)
        self.scan_detail = tk.Text(tab4, bg=CARD, fg=FG, relief="flat", wrap="word", height=8,
                                   font=("Segoe UI", 9), padx=8, pady=6)
        # o detalhe fica preso embaixo e a tabela usa toda a altura que sobra
        self.scan_detail.pack(fill="x", side="bottom", pady=(4, 0))
        self.scan_tree.pack(fill="both", expand=True)
        layout.fit_rows(tab4, self.scan_detail, 0.24, 4, 10)
        layout.hide_when_short(tab4, hint, self.scan_tree)
        for k, c in REASON_COLOR.items():
            self.scan_detail.tag_configure(k, foreground=c)
        self.scan_rows = {}
        self.scan_results = []
        self.scan_sort_col = None

        # --- aba meu equipamento
        # --- abas de dinheiro: revenda, economia, filtro de loot, sessão
        import tab_economy
        import tab_filter
        import tab_flip
        import tab_session
        t_flip = tk.Frame(nb, bg=BG)
        nb.add(t_flip, text="Revenda")
        self.flip_tab = tab_flip.FlipTab(self, t_flip)
        t_eco = tk.Frame(nb, bg=BG)
        nb.add(t_eco, text="Economia")
        self.eco_tab = tab_economy.EconomyTab(self, t_eco)
        t_flt = tk.Frame(nb, bg=BG)
        nb.add(t_flt, text="Filtro")
        self.filter_tab = tab_filter.FilterTab(self, t_flt)
        t_ses = tk.Frame(nb, bg=BG)
        nb.add(t_ses, text="Sessão")
        self.session_tab = tab_session.SessionTab(self, t_ses)

        def _tab_changed(_e):
            if nb.select() == str(t_eco):
                self.eco_tab.on_show()
        nb.bind("<<NotebookTabChanged>>", _tab_changed)

        tab5 = tk.Frame(nb, bg=BG)
        nb.add(tab5, text="Equipamento")
        g1 = layout.Flow(tab5, bg=BG)
        g1.pack(fill="x", pady=(8, 4))
        g = g1.group()
        self.rec_btn = theme.button(g, text="📌 Registrar equipamento: DESLIGADO", command=self.toggle_recording)
        self.rec_btn.pack(side="left")
        g = g1.group()
        ttk.Button(g, text="Limpar equipamento", command=self.clear_gear).pack(side="left")
        hint5 = layout.autowrap(tk.Label(
            tab5, bg=BG, fg=MUTED,
            text="Ligue o registro, abra a tela do personagem no jogo, passe o mouse em cada item que você "
                 "está usando e clique o botão do mouse. Depois desligue. (Anéis: registre os dois.)"))
        hint5.pack(fill="x")
        pobf = layout.Flow(tab5, bg=CARD, padx=8, pady=6)
        pobf.pack(fill="x", pady=(8, 2))
        g = pobf.group()
        tk.Label(g, text="Ou pelo Path of Building (PoE2):", bg=CARD, fg=FG,
                 font=("Segoe UI", 9, "bold")).pack(side="left")
        self.pob_cb = ttk.Combobox(g, state="readonly", width=46)
        self.pob_cb.pack(side="left", padx=6)
        g = pobf.group()
        ttk.Button(g, text="Usar este personagem", command=self.use_pob).pack(side="left")
        ttk.Button(g, text="↻", width=3, command=self.refresh_pob_list).pack(side="left", padx=4)
        g = pobf.group()
        self.pob_update_btn = ttk.Button(g, text="🔄 Atualizar (abre o PoB e importa)", command=self.update_pob,
                                         style="Accent.TButton")
        self.pob_update_btn.pack(side="left")
        g = pobf.group()
        ttk.Button(g, text="Como importar?", command=self.pob_help).pack(side="left")
        g = pobf.group()
        tk.Label(g, text="Você está no:", bg=CARD, fg=FG).pack(side="left")
        self.act_choices = [("Cálculo do PoB", None)] + [(l, n) for l, n, _ in pob_reader.ACTS]
        self.act_cb = ttk.Combobox(g, state="readonly", width=20, values=[l for l, _ in self.act_choices])
        self.act_cb.pack(side="left", padx=4)
        self.act_cb.bind("<<ComboboxSelected>>", lambda e_: self._on_act())
        self.pob_lbl = tk.Label(tab5, text="", bg=BG, fg="#8fa8ff", anchor="w", justify="left")
        layout.autowrap(self.pob_lbl).pack(fill="x")
        cf = layout.Flow(tab5, bg=BG)
        cf.pack(fill="x", pady=(4, 0))
        g = cf.group()
        tk.Label(g, text="Cálculo do PoB — habilidade principal:", bg=BG, fg=FG).pack(side="left")
        self.skill_cb = ttk.Combobox(g, state="readonly", width=38)
        self.skill_cb.pack(side="left", padx=6)
        self.skill_cb.bind("<<ComboboxSelected>>", lambda e_: self._on_skill())
        g = cf.group()
        self.calc_lbl = tk.Label(g, text="", bg=BG, fg=MUTED, anchor="w")
        self.calc_lbl.pack(side="left", fill="x")
        g2 = layout.Flow(tab5, bg=BG)
        g2.pack(fill="x", pady=(10, 2))
        g = g2.group()
        tk.Label(g, text="Resistências atuais (tela do personagem):", bg=BG, fg=FG).pack(side="left")
        self.res_vars = {}
        for e in gearmod.ELEMENTS:
            g = g2.group()
            tk.Label(g, text=gearmod.PT[e] + ":", bg=BG, fg=FG).pack(side="left")
            v = tk.StringVar(value="" if self.gear.total(e) is None else f"{self.gear.total(e):.0f}")
            ent = ttk.Entry(g, textvariable=v, width=5)
            ent.pack(side="left", padx=(3, 0))
            ent.bind("<FocusOut>", lambda ev_: self.save_resists())
            ent.bind("<Return>", lambda ev_: self.save_resists())
            self.res_vars[e] = v
        g = g2.group()
        tk.Label(g, text="Meta de Caos:", bg=BG, fg=FG).pack(side="left")
        self.chaos_target_var = tk.StringVar(value=str(self.gear.targets.get("chaos", 0)))
        ct = ttk.Entry(g, textvariable=self.chaos_target_var, width=5)
        ct.pack(side="left", padx=(3, 0))
        ct.bind("<FocusOut>", lambda ev_: self.save_resists())
        ct.bind("<Return>", lambda ev_: self.save_resists())
        g = g2.group()
        tk.Label(g, text="Spirit que falta:", bg=BG, fg=FG).pack(side="left")
        self.spirit_var = tk.StringVar(value="" if self.gear.spirit_need is None else f"{self.gear.spirit_need:.0f}")
        sp = ttk.Entry(g, textvariable=self.spirit_var, width=5)
        sp.pack(side="left", padx=(3, 0))
        sp.bind("<FocusOut>", lambda ev_: self.save_resists())
        sp.bind("<Return>", lambda ev_: self.save_resists())
        g = g2.group()
        self.spirit_lbl = tk.Label(g, text="", bg=BG, fg=MUTED)
        self.spirit_lbl.pack(side="left")
        self.gear_summary = tk.Label(tab5, text="", bg=BG, fg=GOLD, anchor="w", font=("Segoe UI", 10, "bold"))
        layout.autowrap(self.gear_summary).pack(fill="x", pady=(4, 6))
        gcols = ("slot", "item", "res", "nota")
        self.gear_tree = ttk.Treeview(tab5, columns=gcols, show="headings", height=3)
        for c, txt, wdt in (("slot", "Slot", 135), ("item", "Item", 320), ("res", "Resistências", 260),
                            ("nota", "Nota pra build", 110)):
            self.gear_tree.heading(c, text=txt)
            self.gear_tree.column(c, width=wdt, anchor="w")
        layout.fit_columns(self.gear_tree)
        self.gear_tree.pack(fill="both", expand=True)
        layout.hide_when_short(tab5, hint5, pobf)

        # --- aba regex para vendedores
        tab6 = tk.Frame(nb, bg=BG)
        nb.add(tab6, text="Regex")
        v1 = layout.Flow(tab6, bg=BG)
        v1.pack(fill="x", pady=(8, 4))
        g = v1.group()
        tk.Label(g, text="Slot:", bg=BG, fg=FG).pack(side="left")
        self.rx_slot_cb = ttk.Combobox(g, state="readonly", width=16)
        self.rx_slot_cb.pack(side="left", padx=(4, 0))
        self.rx_slot_cb.bind("<<ComboboxSelected>>", lambda e_: self._regex_refresh_terms())
        g = v1.group()
        tk.Label(g, text="Movimento mínimo nas botas (%):", bg=BG, fg=FG).pack(side="left")
        self.rx_move_var = tk.StringVar(value=str(self.cfg.get("regex_move_min", 10)))
        mv = ttk.Spinbox(g, from_=0, to=35, increment=5, textvariable=self.rx_move_var, width=4,
                         command=self._regex_refresh_terms)
        mv.pack(side="left", padx=(4, 0))
        mv.bind("<KeyRelease>", lambda e_: self._regex_refresh_terms())
        g = v1.group()
        ttk.Button(g, text="📋 Copiar", command=self._regex_copy).pack(side="left")
        g = v1.group()
        self.rx_count = tk.Label(g, text="", bg=BG, fg=MUTED)
        self.rx_count.pack(side="left")
        layout.autowrap(tk.Label(
            tab6, bg=BG, fg=MUTED,
            text="No vendedor, clique na caixa de busca, cole (Ctrl+V) e os itens com QUALQUER um dos "
                 "termos ficam destacados. Resistências: só entram as que ainda faltam no seu equipamento. "
                 "Desmarque o que não quiser.")).pack(fill="x")
        self.rx_note = tk.Label(tab6, text="", bg=BG, fg=GOLD, anchor="w", justify="left")
        layout.autowrap(self.rx_note).pack(fill="x")
        self.rx_out = tk.Entry(tab6, font=("Consolas", 12), bg=CARD, fg=GOLD, relief="flat",
                               readonlybackground=CARD, state="readonly")
        self.rx_out.pack(fill="x", pady=8, ipady=6)
        rx_area = layout.ScrollFrame(tab6, bg=BG)
        rx_area.pack(fill="both", expand=True)
        self.rx_box = layout.Columns(rx_area.body, bg=BG)
        self.rx_box.pack(fill="x")
        self._rx_off = set(self.cfg.get("regex_off", []))
        self._rx_terms = []

        # --- aba como instalar (tutorial)
        tab7 = tk.Frame(nb, bg=BG)
        nb.add(tab7, text="Como instalar")
        tt = tk.Text(tab7, bg=CARD, fg=FG, relief="flat", wrap="word", font=("Consolas", 10), padx=12, pady=10)
        sb = ttk.Scrollbar(tab7, orient="vertical", command=tt.yview)
        tt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        tt.pack(fill="both", expand=True)
        import tutorial
        tt.insert("1.0", tutorial.TEXT)
        tt.configure(state="disabled")

        # --- aba gemas
        tab3 = tk.Frame(nb, bg=BG)
        nb.add(tab3, text="Gemas")
        self.gems_txt = tk.Text(tab3, bg=CARD, fg=FG, relief="flat", wrap="word", font=("Segoe UI", 10),
                                padx=10, pady=8)
        self.gems_txt.pack(fill="both", expand=True)
        nb.insert("end", tab7)                     # "Como instalar" por último

        foot = tk.Frame(self.root, bg=BG)
        self.upd_btn = tk.Button(foot, text=f"⬇ Atualizar programa (v{updater.VERSION})", command=self.check_update,
                                 bg=CARD, fg=GOLD, activebackground=BG, activeforeground=GOLD, relief="flat", bd=0,
                                 padx=8, pady=0, cursor="hand2", font=("Segoe UI", 9))
        self.upd_btn.pack(side="right", padx=(6, 12), anchor="s")
        self.status = tk.Label(foot, text="", bg=BG, fg=MUTED, anchor="w", justify="left", padx=10)
        # preso embaixo e reservado antes das abas: se o conteúdo não couber, as abas encolhem, não o rodapé
        foot.pack(fill="x", side="bottom", pady=(0, 6), before=nb)
        self.status.pack(fill="x", side="left", expand=True)
        # mensagem longa quebra linha em vez de sumir na borda da janela
        self.status.bind("<Configure>", lambda e: self.status.configure(wraplength=max(200, e.width - 24)))

    def set_status(self, text):
        # aviso (⚠) em vermelho, sucesso (✔) em verde: dá para ver de longe se algo deu errado
        fg = theme.BAD if text.startswith("⚠") else theme.GOOD if text.startswith("✔") else MUTED
        self.status.configure(text=text, fg=fg)

    TAB_SUMMARY = [
        ("Como usar", "estas instruções; depois que você pega um item, mostra aqui a avaliação completa dele (serve pra build?, preço, "
                        "potencial de craft e o porquê)."),
        ("Compras", "o que comprar para a etapa atual da build, slot por slot, com busca no trade."),
        ("Scan", "procura no mercado itens baratos que melhoram o seu equipamento atual "
                 "(filtros de slot, nota e preço; mostra quanto de DPS a arma aumenta)."),
        ("Revenda", "mostra o que comprar na Casa de Câmbio e revender com lucro, e únicos abaixo do preço normal."),
        ("Economia", "quanto vale cada moeda, runa, essência etc. em Exalted/Chaos e o que fazer com ela "
                     "(vender sozinha, juntar em lote ou largar)."),
        ("Filtro", "gera o filtro de loot \"PoE2 Advisor\" (geral) e um da sua classe, que esconde equipamento fraco; "
                   "destaca o que vale dinheiro, bases de craft e itens da build, e nunca esconde currency."),
        ("Sessão", "lê o log do jogo: tempo por mapa, mortes, tempo parado e ganho por hora."),
        ("Equipamento", "o que você está usando agora: puxa do Path of Building (botão \"Atualizar\") "
                           "ou registra passando o mouse em cada item; mostra resistências e DPS. Em \"Spirit que falta\" "
                           "a nota e o Scan passam a procurar peitoral/amuleto com Spirit."),
        ("Regex", "texto pronto para colar na busca dos vendedores NPC e achar itens bons para a build."),
        ("Gemas", "as gemas e suportes que o guia usa em cada etapa."),
        ("Como instalar", "o tutorial completo: instalar o PoB, onde salvar a build e cada opção do programa."),
    ]

    def _show_intro(self, hk):
        t = self.last_txt
        t.configure(state="normal")
        t.delete("1.0", "end")
        t.insert("end", "Como usar\n", "h")
        t.insert("end", "1. Deixe o PoE2 em 'Tela cheia em janela' (Windowed Fullscreen).\n"
                        f"2. Passe o mouse em cima de um item e aperte {hk}  (ou Ctrl+C).\n"
                        "    Use " + self.cfg.get("copy_keys", "ctrl+alt+c").upper()
                        + " para ler também os tiers dos mods.\n"
                        "3. Aparece a janelinha com: serve pra build?, preço e o que fazer.\n"
                        "    Arraste pelo título, \"📌 Fixar aqui\" guarda o lugar, "
                        + self.cfg.get("overlay_toggle_key", "ctrl+alt+h").upper()
                        + " esconde/mostra.\n\n"
                        "Escolha acima a build e a etapa (Act 1…Endgame). Com \"Seguir o jogo\" marcado, "
                        "o nível, o ato e a etapa da campanha mudam sozinhos.\n"
                        "Em \"Defesa\" marque Armadura, Evasão e/ou Escudo de energia: só bases com o que você "
                        "marcou são recomendadas (marcando dois vêm as só de um, as só do outro e as mistas).\n\n")
        t.insert("end", "O que tem em cada aba\n", "h")
        for name, desc in self.TAB_SUMMARY:
            t.insert("end", f"•  {name}: ", "v")
            t.insert("end", desc + "\n")
        t.configure(state="disabled")

    def _set_last(self, text, tag=None):
        self.last_txt.configure(state="normal")
        self.last_txt.delete("1.0", "end")
        self.last_txt.insert("end", text, tag)
        self.last_txt.configure(state="disabled")

    # ------------------------------------------------------------------ builds
    def choose_build_folder(self):
        """Escolher à mão a pasta dos arquivos .build (se não estiverem na pasta do jogo)."""
        from tkinter import filedialog
        cur = Path(self.cfg.get("build_folder") or build_loader.DEFAULT_DIR)
        start = cur if cur.exists() else build_loader.DEFAULT_DIR.parent if build_loader.DEFAULT_DIR.parent.exists() \
            else Path.home()
        d = filedialog.askdirectory(parent=self.root, initialdir=str(start),
                                    title="Pasta com os arquivos .build da build (ex.: ...\\Path of Exile 2\\BuildPlanner)")
        if not d:
            return
        self.cfg["build_folder"] = str(Path(d))
        save_config(self.cfg)
        self.reload_builds()
        if self.guides:
            self.set_status(f"✔ {len(self.guides)} build(s) encontrada(s) em {d}.")

    # ---- build pelo link do guia
    def _stage_link(self):
        st = next((s for s in self.guides.get(self.guide_cb.get(), []) if s.name == self.stage_cb.get()), None)
        return st.link if st else ""

    def ask_build_link(self):
        """Janela para colar o link do guia: o programa baixa as etapas e atualiza a pasta das builds."""
        if self._link_win and self._link_win.winfo_exists():
            self._link_win.lift()
            return
        win = self._link_win = tk.Toplevel(self.root)
        win.title("Link da build")
        win.configure(bg=BG, padx=14, pady=12)
        win.transient(self.root)
        tk.Label(win, text="Cole o link do guia. O programa baixa todas as etapas e atualiza os arquivos.",
                 bg=BG, fg=FG, font=("Segoe UI", 10, "bold")).pack(anchor="w")
        var = tk.StringVar(value=self._stage_link())
        try:
            clip = self.root.clipboard_get().strip()
            if guide_fetch.site_of(clip)[0] in ("mobalytics", "maxroll"):
                var.set(clip)
        except tk.TclError:
            pass
        ent = ttk.Entry(win, textvariable=var, width=84)
        ent.pack(fill="x", pady=8)
        camp = self.cfg.get("skip_campaign")
        if camp is None:
            camp = guide_fetch.has_campaign(self.cfg["build_folder"]) is False
        skip = tk.BooleanVar(value=camp)
        tk.Checkbutton(win, text="Só o endgame (sem as etapas de campanha)", variable=skip, bg=BG, fg=FG,
                       selectcolor=CARD, activebackground=BG).pack(anchor="w")
        tk.Label(win, text="Se o site não deixar baixar direto (é comum), eu abro o guia no navegador: clique em "
                           "\"Download Build File\" que eu pego o arquivo da pasta Downloads.\nSuas joias são mantidas e "
                           "os arquivos antigos ficam guardados em cache\\builds_backup.", bg=BG, fg=MUTED, justify="left", wraplength=600).pack(anchor="w", pady=6)

        # andamento e resultado ficam aqui: no rodapé o recálculo do PoB passaria por cima
        self._link_msg = tk.Label(win, text="", bg=BG, fg=FG, justify="left", wraplength=600,
                                  font=("Segoe UI", 10, "bold"))
        self._link_msg.pack(anchor="w", pady=(0, 6))

        def ok(_=None):
            if self._fetching:
                return
            site, url = guide_fetch.site_of(var.get())
            if not site:
                self._link_say("⚠ Isso não parece um link. Copie o endereço da página do guia (começa com https://).")
                return
            self.cfg["skip_campaign"] = skip.get()
            save_config(self.cfg)
            self.fetch_build(site, url, skip.get())

        def close():
            self._fetch_stop.set()
            win.destroy()
        bf = tk.Frame(win, bg=BG)
        bf.pack(fill="x")
        self._link_btn = ttk.Button(bf, text="Baixar e atualizar", command=ok)
        self._link_btn.pack(side="right")
        ttk.Button(bf, text="Fechar", command=close).pack(side="right", padx=6)
        ent.bind("<Return>", ok)
        win.bind("<Escape>", lambda e: close())
        win.protocol("WM_DELETE_WINDOW", close)
        ent.focus_set()
        ent.selection_range(0, "end")

    def _link_say(self, text):
        self.set_status(text)
        if self._link_win and self._link_win.winfo_exists():
            self._link_msg.configure(text=text)
            self._link_btn.configure(state="disabled" if self._fetching else "normal")

    def fetch_build(self, site, url, skip):
        self._fetching, self._fetch_stop = True, threading.Event()
        folder, say = self.cfg["build_folder"], lambda t: self.q.put(("call", self._link_say, t))
        stop = self._fetch_stop

        def work():
            res, err, missing = None, "", 0
            try:
                files = {}
                if site == "mobalytics":
                    say("Baixando a build do Mobalytics…")
                    try:
                        files, missing = guide_fetch.from_mobalytics(url)
                    except guide_fetch.FetchError as e:
                        say(f"{str(e).capitalize()}. Abri o guia: clique em \"Download Build File\" que eu pego o "
                            "arquivo da pasta Downloads (espero 10 minutos).")
                else:
                    say("Abri a página no navegador: clique em baixar o arquivo .build que eu pego da pasta Downloads "
                        "(espero 10 minutos; para desistir, feche a janelinha).")
                if not files:
                    since = time.time()
                    webbrowser.open(url)
                    files = guide_fetch.wait_download(guide_fetch.downloads_dir(), since, stop.is_set)
                if files:
                    res = guide_fetch.install(files, folder, HERE / "cache", skip)
                elif not stop.is_set():
                    err = "não apareceu nenhum arquivo de build na pasta Downloads."
            except guide_fetch.FetchError as e:
                err = str(e)
            except Exception as e:
                with open(HERE / "cache" / "erros.txt", "a", encoding="utf-8") as f:
                    f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + "link da build\n" + traceback.format_exc() + "\n")
                err = f"{type(e).__name__}. Detalhes em cache\\erros.txt."
            self.q.put(("call", self._fetch_done, res, err, missing))
        threading.Thread(target=work, daemon=True).start()

    def _fetch_done(self, res, err, missing):
        self._fetching = False
        if err:
            self._link_say(f"⚠ Link da build: {err}")
        if not res:
            return
        self.reload_builds()
        guide = next((g for g, sts in self.guides.items() if any(s.link in res["links"] for s in sts)), None)
        if guide and guide != self.guide_cb.get():
            self.guide_cb.set(guide)
            self._on_guide(keep_stage=True)
        n = res["new"] + res["changed"] + res["same"]
        parts = [f"{res['new']} nova(s)" if res["new"] else "", f"{res['changed']} atualizada(s)" if res["changed"] else "",
                 f"{res['same']} já estava(m) igual(is)" if res["same"] else "",
                 f"{res['gone']} antiga(s) retirada(s), com cópia em cache" if res["gone"] else ""]
        self._link_say(f"✔ Build atualizada: {n} etapa(s): " + ", ".join(p for p in parts if p) + "."
                        + (f" {missing} gema(s)/nó(s) novos que o seu PoB ainda não conhece ficaram de fora: "
                           "atualize o PoB." if missing else ""))

    def reload_builds(self):
        folder = Path(self.cfg["build_folder"])
        self.guides = build_loader.discover(folder)
        if not self.guides and folder != build_loader.DEFAULT_DIR:
            # pasta guardada errada (ex.: versões antigas não sabiam do Documentos no OneDrive): tenta a do jogo
            found = build_loader.discover(build_loader.DEFAULT_DIR)
            if found:
                self.guides, self.cfg["build_folder"] = found, str(build_loader.DEFAULT_DIR)
                save_config(self.cfg)
        names = list(self.guides.keys())
        self.guide_cb["values"] = names
        if not names:
            self.set_status(f"⚠ Nenhum arquivo .build encontrado em {self.cfg['build_folder']} (nem nas subpastas). "
                            "Salve o arquivo da build nessa pasta ou clique em \"Pasta…\" e escolha onde ele está.")
            return
        saved = (self.cfg.get("guide") or "").strip()
        guide = self.cfg.get("guide") if self.cfg.get("guide") in names else None
        if guide is None and saved:
            # o nome do guia muda quando o arquivo é atualizado ("[1.0] Flash" -> "[1.0] Flash Step Eviscerate Duel"):
            # acha o mesmo guia pelo começo do nome ou pela etapa guardada
            cand = [n for n in names if n.strip().startswith(saved) or saved.startswith(n.strip())]
            cand = cand or [n for n in names if any(st.name == self.cfg.get("stage") for st in self.guides[n])]
            guide = cand[0] if len(cand) == 1 else None
        guide = guide or names[0]
        self.guide_cb.set(guide)
        self._on_guide(keep_stage=True)

    def _on_guide(self, keep_stage=False):
        guide = self.guide_cb.get()
        stages = self.guides.get(guide, [])
        self.stage_cb["values"] = [s.name for s in stages]
        names = [s.name for s in stages]
        if keep_stage and self.cfg.get("stage") in names:
            self.stage_cb.set(self.cfg["stage"])
        elif names:
            self.stage_cb.set(names[0])
        self.cfg["guide"] = guide
        self._on_stage()

    def _on_stage(self):
        guide = self.guide_cb.get()
        stage = next((s for s in self.guides.get(guide, []) if s.name == self.stage_cb.get()), None)
        if not stage:
            return
        chosen = self.cfg.get("defence_by_guide", {}).get(guide.strip())
        self.profile = BuildProfile.from_stage(stage, None if chosen is None else set(chosen))
        for d, v in getattr(self, "def_vars", {}).items():
            v.set(d in self.profile.defences)
        self.cfg["stage"] = stage.name
        save_config(self.cfg)
        changed = self._scan_stop is not None and self._scan_for != (guide, stage.name)
        if changed:
            self.stop_scan()             # a busca em andamento é da outra build
        self._fill_shopping()
        self._fill_gems(stage)
        self._regex_refresh_terms()
        self._scan_slot_choices()
        self.refresh_gear()
        self.set_status(f"Build carregada: {guide} — {stage.name}  ({stage.ascendancy})  ·  "
                        f"defesa: {build_loader.def_names(self.profile.defences) or 'qualquer uma'}"
                        + ("  ·  ⏹ Parei a busca que era da outra build; escaneie de novo." if changed else ""))
        self.build_class = stage.ascendancy
        if hasattr(self, "calc_lbl"):
            self.root.after(100, self._reload_calc)
        if hasattr(self, "pob_cb"):
            self.root.after(300, self._auto_pick_pob)
        if hasattr(self, "filter_tab"):
            self.root.after(1500, self.filter_tab.class_changed)

    # ------------------------------------------------------------------ atualização do programa
    def check_update(self, quiet=False):
        """Procura versão nova no GitHub. quiet: ao abrir, só avisa no botão, sem janela."""
        if self._upd_busy:
            return
        self._upd_busy = True
        if not quiet:
            self.upd_btn.configure(state="disabled")
            self.set_status("Procurando versão nova…")

        def work():
            try:
                info, err = updater.latest(), ""
            except Exception as e:
                info, err = None, str(e)
            self.q.put(("call", self._update_found, info, err, quiet))
        threading.Thread(target=work, daemon=True).start()

    def _update_found(self, info, err, quiet):
        self._upd_busy = False
        self.upd_btn.configure(state="normal")
        if updater.is_newer(info):
            self.upd_btn.configure(text=f"⬇ Instalar a versão nova ({info['version']})", bg=GOLD, fg=BG)
        if quiet:
            return
        if err:
            self.set_status(f"⚠ Atualização: {err}.")
        elif not info:
            self.set_status("Ainda não há versão publicada no GitHub.")
        elif not updater.is_newer(info):
            self.set_status(f"✔ Você já está na versão mais nova ({updater.VERSION}).")
        elif not FROZEN:
            self.set_status(f"Há a versão {info['version']}; rodando pelo código, baixe pela página.")
            webbrowser.open(info["page"])
        else:
            notes = info["notes"][:900]
            if messagebox.askyesno("Atualizar programa",
                                   f"Versão nova: {info['version']}  (a sua é {updater.VERSION})\n\n"
                                   + (notes + "\n\n" if notes else "")
                                   + f"Baixar ({info['size'] / 1048576:.0f} MB) e instalar agora? O programa fecha e "
                                     "reabre sozinho. Suas configurações e seu equipamento são mantidos."):
                self._install_update(info)

    def _install_update(self, info):
        self._upd_busy = True
        self.upd_btn.configure(state="disabled")

        def progress(pct, last=[-1]):
            if pct != last[0]:
                last[0] = pct
                self.q.put(("call", self.set_status, f"Baixando a versão {info['version']}: {pct}%"))

        def work():
            try:
                exe, err = updater.download(info, progress), ""
            except Exception as e:
                exe, err = None, str(e)
            self.q.put(("call", self._update_ready, exe, err))
        threading.Thread(target=work, daemon=True).start()

    def _update_ready(self, exe, err):
        if not err:
            try:
                self.set_status("Instalando: o programa vai fechar e reabrir…")
                updater.start_apply(exe)
                self._on_close()
                return
            except Exception as e:
                err = str(e)
        self._upd_busy = False
        self.upd_btn.configure(state="normal")
        self.set_status(f"⚠ Atualização: {err}.")

    def _on_defence(self):
        """Caixas Armadura / Evasão / Escudo de energia: vale para esta build (guardado por build)."""
        guide = self.guide_cb.get()
        if not guide:
            return
        chosen = [d for d, v in self.def_vars.items() if v.get()]
        self.cfg.setdefault("defence_by_guide", {})[guide.strip()] = chosen
        self._on_stage()

    # ------------------------------------------------------------------ regex para vendedor
    def _regex_profile(self):
        """Etapa usada no regex. Etapas de leveling às vezes não listam mods (só a arma):
        aí usa a próxima etapa do mesmo guia que tenha mods."""
        def has_mods(st):
            return any(bi.mods for bi in st.items if bi.slot not in ("Flask", "Charm", "Jewel"))
        cur = self.profile.stage
        if has_mods(cur):
            return self.profile, ""
        guide = self.guide_cb.get()
        stages = self.guides.get(guide, [])
        i = next((k for k, s in enumerate(stages) if s.name == cur.name), -1)
        for s in stages[i + 1:] + stages[:max(i, 0)][::-1]:
            if has_mods(s):
                chosen = self.cfg.get("defence_by_guide", {}).get(guide.strip())
                prof = BuildProfile.from_stage(s, None if chosen is None else set(chosen))
                return prof, (f"A etapa \"{cur.name}\" do guia não lista mods de itens; "
                              f"usando os da etapa \"{s.name}\".")
        return self.profile, (f"O guia não lista mods de itens na etapa \"{cur.name}\" "
                              f"(nem nas outras); só entram as resistências que faltam.")

    def _regex_refresh_terms(self):
        if not self.profile or not hasattr(self, "rx_box"):
            return
        prof, note = self._regex_profile()
        self.rx_note.configure(text=note)
        slots = []
        for bi in prof.stage.items:
            if bi.slot not in ("Flask", "Charm", "Jewel") and bi.slot not in slots:
                slots.append(bi.slot)
        names = ["Todos os slots"] + [SLOT_PT.get(s_, s_) for s_ in slots]
        self.rx_slot_cb["values"] = names
        if self.rx_slot_cb.get() not in names:
            self.rx_slot_cb.set("Todos os slots")
        sel = self.rx_slot_cb.get()
        slot = None if sel == "Todos os slots" else slots[names.index(sel) - 1]
        try:
            move = int(float(self.rx_move_var.get() or 0))
        except ValueError:
            move = 0
        self.cfg["regex_move_min"] = move
        gear = self.gear if self.gear.has_resists else None
        self._rx_terms = vendor_regex.terms_for(prof, gear, slot, move or None)
        self.rx_box.clear()
        self._rx_vars = []
        for t in self._rx_terms:
            t.on = t.pattern not in self._rx_off
            v = tk.BooleanVar(value=t.on)
            cb = tk.Checkbutton(self.rx_box, text=f"{t.label}   ({t.why})   →  {t.pattern}", variable=v,
                                bg=BG, fg=FG, selectcolor=CARD, activebackground=BG, activeforeground=FG,
                                anchor="w", command=lambda t_=t, v_=v: self._regex_toggle(t_, v_))
            self.rx_box.add(cb)
            self._rx_vars.append(v)
        self._regex_update()

    def _regex_toggle(self, term, var):
        term.on = var.get()
        (self._rx_off.discard if term.on else self._rx_off.add)(term.pattern)
        self.cfg["regex_off"] = sorted(self._rx_off)
        save_config(self.cfg)
        self._regex_update()

    def _regex_update(self):
        text, left = vendor_regex.build_regex(self._rx_terms)
        self.rx_out.configure(state="normal")
        self.rx_out.delete(0, "end")
        self.rx_out.insert(0, text)
        self.rx_out.configure(state="readonly")
        msg = f"{len(text)}/{vendor_regex.LIMIT} caracteres"
        if left:
            msg += " · não couberam: " + ", ".join(t.label for t in left)
        self.rx_count.configure(text=msg, fg=theme.BAD if left else MUTED)

    def _regex_copy(self):
        text = self.rx_out.get()
        if text:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.set_status("Regex copiado. No vendedor: clique na busca e Ctrl+V.")

    def _fill_gems(self, stage):
        self.gems_txt.configure(state="normal")
        self.gems_txt.delete("1.0", "end")
        for sk in stage.skills:
            self.gems_txt.insert("end", f"{sk['name']}\n")
            if sk["supports"]:
                self.gems_txt.insert("end", "    + " + ", ".join(sk["supports"]) + "\n")
        if stage.link:
            self.gems_txt.insert("end", f"\nGuia: {stage.link}\n")
        self.gems_txt.configure(state="disabled")

    def _fill_shopping(self):
        self.tree.delete(*self.tree.get_children())
        self.shopping_rows = {}
        if not self.profile:
            return
        for bi in self.profile.stage.items:
            if bi.slot == "Flask":
                continue
            name = f"ÚNICO: {bi.unique}" if bi.unique else bi.base
            mods = "; ".join(m.text for m in bi.mods)
            iid = self.tree.insert("", "end", values=(bi.label, name, mods, ""))
            self.shopping_rows[iid] = {"bi": bi, "url": ""}

    def _category_for(self, bi):
        if bi.slot in SLOT_CATEGORY:
            return SLOT_CATEGORY[bi.slot]
        fam = item_parser.weapon_family(bi.base or bi.unique or "")
        if fam in FAMILY_CATEGORY:
            return FAMILY_CATEGORY[fam]
        if fam in ("sword", "axe", "mace"):
            try:
                return self.pricer.resolve_weapon_category(bi.base, fam)
            except Exception:
                return None
        return None

    def fetch_shopping_prices(self):
        rows = list(self.shopping_rows.items())

        def work():
            for iid, row in rows:
                bi = row["bi"]
                self.q.put(("tree", iid, "buscando…", ""))
                try:
                    res = self.pricer.search_for_build_item(bi, self._category_for(bi),
                                                            self.profile.defences if self.profile else None)
                    if res.exalted is not None:
                        txt = f"{self.pricer.fmt(res.exalted)} ({res.count})"
                    else:
                        txt = f"sem anúncios ({res.count})"
                    self.q.put(("tree", iid, txt, res.url))
                except PriceError as e:
                    # sem preço, mas o duplo clique ainda abre a busca no navegador
                    self.q.put(("tree", iid, "sem preço", e.url))
                    self.q.put(("status", str(e)))
                except Exception as e:
                    self.q.put(("tree", iid, "erro", ""))
                    self.q.put(("status", f"Erro: {e}"))
            self.q.put(("status", "Lista de compras atualizada. Duplo clique abre a busca no trade."))

        self.set_status("Buscando preços (o trade limita as buscas, pode levar ~1 min)…")
        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------------ scan do mercado
    # ------------------------------------------------------------------ meu equipamento
    def toggle_recording(self):
        self.recording = not self.recording
        if self.recording:
            self.rec_btn.configure(text="📌 Registrar equipamento: LIGADO (clique nos itens equipados)",
                                   style="On.TButton")
            self.set_status("Registro ligado: no jogo, passe o mouse em cada item equipado e clique o botão do mouse.")
        else:
            self.rec_btn.configure(text="📌 Registrar equipamento: DESLIGADO", style="TButton")
            self.set_status("Registro desligado.")

    # ---- Path of Building
    def refresh_pob_list(self):
        self.pob_files = pob_reader.find_build_files()
        vals = [f"{p.stem}   ({time.strftime('%d/%m %H:%M', time.localtime(p.stat().st_mtime))})"
                for p in self.pob_files]
        self.pob_cb["values"] = vals
        if vals:
            cur = next((i for i, p in enumerate(self.pob_files) if p == self.gear.pob_file), 0)
            self.pob_cb.current(cur)
        else:
            self.pob_cb.set("nenhuma build do PoB encontrada")
        self._update_pob_label()

    def _update_pob_label(self):
        if self.gear.pob_file is not None and hasattr(self, "calc_lbl"):
            self.root.after(50, self._reload_calc)
        self.act_cb.set(next(l for l, n in self.act_choices if n == self.gear.act))
        if self.gear.pob_file is not None:
            self.pob_lbl.configure(text=f"✔ Usando o PoB: {self.gear.pob_info}. Resistências com "
                                        f"{'; '.join(self.gear.pob_notes)}.\n   Confira com a tela do personagem no "
                                        f"jogo (tecla C). Quando você reimportar e salvar no PoB, o programa atualiza "
                                        f"sozinho.")
        else:
            self.pob_lbl.configure(text="")

    # ---- cálculo do PoB (sem janela): DPS/vida/resistências com cada item
    def _pob_hook(self, item, slot=None, role=None):
        if not self.calc.loaded:
            return None
        # build com arma de munição e arma de granadas: cada uma é medida com a habilidade que dispara
        sk = self.calc.skill_for(role) if role else None
        res = self.calc.compare(item_parser.to_pob_text(item), timeout=0.5, slot=slot,
                                skill=sk["index"] if sk else None)
        if res and sk:
            res["skill_name"] = sk["name"]
        return res

    def _reload_calc(self):
        if self.gear.pob_file is None or not self.calc.available:
            return
        if self._calc_busy:
            self._calc_again = True
            return
        self._calc_busy = True
        stage = getattr(self.profile, "stage", None) if self.profile else None
        hints = [sk["name"] for sk in (stage.skills if stage else [])]
        pen = next((p_ for _, n_, p_ in pob_reader.ACTS if n_ == self.gear.act), None)
        path, forced = Path(self.gear.pob_file), self.cfg.get("pob_skill", "")

        def work():
            try:
                info = dict(self.calc.ensure(path, hints, forced, pen))
                try:
                    socks = info["jewel_sockets"] = self.calc.jewel_sockets()
                    if socks:
                        jewels.label_sockets(socks)
                        info["jewel_table"] = self.calc.jewel_mods(jewels.reference(socks)["slot"])
                except Exception:
                    traceback.print_exc()          # sem os espaços de joia o resto continua valendo
                self.q.put(("calcready", info, None))
            except Exception as e:
                self.q.put(("calcready", None, str(e)))
        threading.Thread(target=work, daemon=True).start()

    def _on_calc_ready(self, info, err):
        self._calc_busy = False
        if self._calc_again:
            self._calc_again = False
            self._reload_calc()
            return
        if err or not info:
            self.calc_lbl.configure(text=f"(cálculo do PoB indisponível: {err})")
            return
        if self.cfg.get("overlay_craft"):
            threading.Thread(target=self.craft.warm, daemon=True).start()
        socks = info.get("jewel_sockets")
        self.jewel_sockets = jewels.label_sockets(socks) if socks is not None else None
        self.jewel_table = info.get("jewel_table")
        self._refresh_jewel_option()
        skills = info.get("skills") or []
        self._skill_names = [e["name"] for e in skills]
        self.skill_cb["values"] = [f"{e['name']}  ({e['dps']:.0f} DPS)" for e in skills]
        cur = next((i for i, e in enumerate(skills) if e["name"] == info.get("skill")), None)
        if cur is not None:
            self.skill_cb.current(cur)
        st = info.get("stats") or {}
        res = pob_calc.resists_from(st)
        if res:
            self.gear.resists = res
            act_lbl = next((l_ for l_, n_, _ in pob_reader.ACTS if n_ == self.gear.act), None)
            self.gear.pob_notes = [f"calculadas pelo PoB" + (f" com a penalidade do {act_lbl}" if act_lbl else "")
                                   + (" e as missões da campanha (o PoB não importou nenhuma)"
                                      if info.get("quests") else "")]
            self.gear.save()
            self._load_resist_fields()
        self.refresh_gear()
        if self.gear.pob_file is not None:
            self.pob_lbl.configure(text=f"✔ Usando o PoB: {self.gear.pob_info}. Resistências "
                                        f"{'; '.join(self.gear.pob_notes)}. Confira com a tela do personagem (C).")
        missing = self._guide_skills_missing(skills)
        self.calc_lbl.configure(text=f"{info.get('skill')}: {st.get('dps', 0):.0f} DPS · Vida {st.get('life', 0):.0f}"
                                     f" — os itens são avaliados pelo cálculo do PoB"
                                     + (f"\n⚠ O guia usa {', '.join(missing)}, que não está(ão) no seu PoB: o dano "
                                        f"calculado é o das gemas que você usa hoje. Se já trocou no jogo, clique "
                                        f"em Atualizar." if missing else ""),
                                fg=theme.BAD if missing else FG)
        self._regex_refresh_terms()                        # resistências que faltam mudaram
        if not getattr(self, "scan_progress", None):      # com o scan rodando, o rodapé fica com o progresso dele
            self.set_status("Cálculo do PoB pronto · " + self.gear.summary())

    def _guide_skills_missing(self, pob_skills):
        """Habilidades principais do guia (etapa atual) que não aparecem nas gemas do PoB."""
        if self.profile is None:
            return []
        have = {(e.get("name") or "").lower() for e in pob_skills}
        if not have:
            return []
        out = []
        for sk in self.profile.stage.skills[:4]:
            n = (sk.get("name") or "").strip()
            if n and n.lower() not in have and len(sk.get("supports") or []) >= 2:   # gema principal (com suportes)
                out.append(n)
        return out[:3]

    # ------------------------------------------------------------------ seguir o jogo (log)
    def on_game_log(self, log):
        """O log do jogo mudou: atualiza nível, ato (penalidade de resistência) e etapa do guia."""
        self.campaign.on_log(log)
        if not self.cfg.get("follow_game", True):
            return
        if log.level and hasattr(self, "level_var"):
            lvl = str(log.level[2])
            pc = getattr(self.gear, "pob_char", None) if self.gear.pob_file is not None else None
            # o último "is now level" pode ser de outro personagem seu
            mine = not pc or not pc.class_name or log.level[1] in (pc.class_name, pc.ascendancy)
            if mine and self.level_var.get() != lvl:
                self.level_var.set(lvl)
                self.cfg["char_level"] = lvl
        cur = log.current()
        act = log.current_act()
        endgame = act is None and any(v.kind in ("mapa", "endgame") for v in log.visits[-10:])
        if act is None and not endgame:
            return
        # penalidade de resistência
        want_act = self.gear.real_act(99 if endgame else min(act, 6))
        if self.gear.pob_file is not None and self.gear.act != want_act:
            self.gear.set_act(want_act)
            lbl = next((l for l, n in self.act_choices if n == want_act), None)
            if lbl and hasattr(self, "act_cb"):
                self.act_cb.set(lbl)
            self._load_resist_fields()
            self.refresh_gear()
            self._update_pob_label()
        # etapa do guia: só troca entre etapas de ato (as de endgame você escolhe)
        stages = self.guides.get(self.guide_cb.get(), [])
        cur_stage = next((s for s in stages if s.name == self.stage_cb.get()), None)
        if cur_stage is None or cur_stage.order >= 20:
            return
        if endgame:
            target = next((s for s in sorted(stages, key=lambda s: s.order) if s.order >= 20), None)
        else:
            lvl = log.level[2] if log.level else None

            def fits(st):
                n = st.name.lower()
                m = re.search(r"(?:level|lvl|n[íi]vel)\s*(\d+)\s*(?:-|–|a|to)\s*(\d+)", n)
                if m:   # Maxroll: "Level 1-22"
                    return lvl is not None and int(m.group(1)) <= lvl <= int(m.group(2))
                if "act" in n or "ato" in n:   # Mobalytics: "Act 3", "Act 5 / 6"
                    return act in [int(x) for x in re.findall(r"\d+", n)]
                return False
            camp = [s for s in stages if s.order < 20]
            target = next((s for s in camp if fits(s)), None)
            if target is None:
                # etapa geral de campanha ("Shield Wall Campaign"), sem ato nem nível no nome
                target = next((s for s in camp if not re.search(r"\bact|\bato|level|lvl|n[íi]vel", s.name.lower())),
                              None)
        if target is not None and target.name != cur_stage.name:
            self.stage_cb.set(target.name)
            self._on_stage()
            self.set_status(f"Etapa trocada sozinha para \"{target.name}\" (pelo log do jogo: "
                            f"{'endgame' if endgame else f'Ato {act}'}).")

    def _on_skill(self):
        i = self.skill_cb.current()
        names = getattr(self, "_skill_names", [])
        if 0 <= i < len(names):
            self.cfg["pob_skill"] = names[i]
            save_config(self.cfg)
            self._reload_calc()

    def _guess_act(self):
        """O PoB calcula com a penalidade de Endgame (-60%) se ninguém mudar. Na campanha isso deixa as
        resistências 30-60% mais baixas do que no jogo: chuta o ato pela etapa da build escolhida."""
        ch = getattr(self.gear, "pob_char", None)
        if self.gear.act is not None or ch is None or ch.pob_penalty != -60 or (ch.level or 0) >= 65:
            return
        m = re.match(r"\s*act\s*(\d)", self.stage_cb.get() or "", re.I)
        act = int(m.group(1)) if m else None
        if act is None and ch.level:
            act = 1 if ch.level < 16 else 2 if ch.level < 30 else 3 if ch.level < 42 else 4 if ch.level < 52 else 5
        self.gear.set_act(act)

    def _on_act(self):
        act = next(n for l, n in self.act_choices if l == self.act_cb.get())
        self.gear.set_act(act)
        self._load_resist_fields()
        self.refresh_gear()
        self._update_pob_label()
        self.set_status("Resistências: " + self.gear.summary())

    def use_pob(self):
        idx = self.pob_cb.current()
        if idx < 0 or idx >= len(getattr(self, "pob_files", [])):
            self.pob_help()
            return
        try:
            ch = self.gear.use_pob(self.pob_files[idx])
        except Exception as e:
            messagebox.showerror("Path of Building", f"Não consegui ler essa build: {e}")
            return
        n = sum(len(v) for v in ch.items.values())
        self._guess_act()
        if not n:
            messagebox.showwarning("Path of Building", "Essa build não tem itens equipados. No PoB, importe o "
                                                       "personagem com 'Items' marcado e salve.")
        self._load_resist_fields()
        self.refresh_gear()
        self._update_pob_label()
        self.set_status(f"PoB carregado: {n} itens equipados · " + self.gear.summary())

    def _load_resist_fields(self):
        for e, v in self.res_vars.items():
            t = self.gear.total(e)
            v.set("" if t is None else f"{t:.0f}")

    # ---- escolhe sozinho a build do PoB pela classe
    def _auto_pick_pob(self, ask=True):
        cls = pob_reader.base_class(getattr(self, "build_class", ""))
        if not cls or not self.cfg.get("pob_auto_class", True) or getattr(self, "_asking_pob", False):
            return
        files = pob_reader.find_build_files()
        cands = pob_reader.files_for_class(cls, files)
        memo = self.cfg.setdefault("pob_by_class", {}).get(cls, {})
        paths = sorted(str(p) for p, _ in cands)
        if not cands:
            ch = getattr(self.gear, "pob_char", None)
            if ch and not pob_reader.same_class(cls, ch.class_name, ch.ascendancy):
                self.set_status(f"⚠ O PoB carregado é de {ch.class_name}, mas a build é de {cls.title()}. "
                                f"Clique em \"Atualizar\" (aba Equipamento) para criar a build {cls.title()} no PoB.")
            return
        if len(cands) == 1:
            chosen = cands[0][0]
        elif memo.get("file") in paths and memo.get("known") == paths:
            chosen = Path(memo["file"])          # já perguntei com esses mesmos personagens
        elif not ask:
            return
        else:
            self._asking_pob = True
            try:
                chosen = self._ask_pob_choice(cls, cands, memo.get("file"))
            finally:
                self._asking_pob = False
            if chosen is None:
                memo = {"file": memo.get("file"), "known": paths}
                self.cfg["pob_by_class"][cls] = memo
                save_config(self.cfg)
                return
        self.cfg["pob_by_class"][cls] = {"file": str(chosen), "known": paths}
        save_config(self.cfg)
        if self.gear.pob_file is None or Path(self.gear.pob_file) != Path(chosen):
            self.refresh_pob_list()
            idx = next((i for i, p in enumerate(self.pob_files) if p == Path(chosen)), None)
            if idx is not None:
                self.pob_cb.current(idx)
                self.use_pob()
                self.set_status(f"PoB: usando {Path(chosen).stem} (mesma classe da build: {cls.title()}). "
                                + self.gear.summary())

    def _ask_pob_choice(self, cls, cands, current=None):
        win = tk.Toplevel(self.root)
        win.title("Qual personagem?")
        win.configure(bg=BG, padx=14, pady=12)
        win.transient(self.root)
        win.grab_set()
        tk.Label(win, text=f"Achei {len(cands)} personagens {cls.title()} no Path of Building.\n"
                           f"Qual deles você está jogando com essa build?", bg=BG, fg=FG, justify="left",
                 font=("Segoe UI", 10, "bold")).pack(anchor="w")
        lb = tk.Listbox(win, width=70, height=min(8, len(cands)), bg=CARD, fg=FG, selectbackground="#3b6b3f",
                        font=("Segoe UI", 10), activestyle="none")
        lb.pack(pady=8, fill="x")
        for i, (p, info) in enumerate(cands):
            when = time.strftime("%d/%m %H:%M", time.localtime(p.stat().st_mtime))
            lb.insert("end", f"{p.stem}  —  nível {info['level']} {info['ascendancy'] or info['class']}"
                             f"  (salvo {when})")
            if current and str(p) == current:
                lb.selection_set(i)
        if not lb.curselection():
            lb.selection_set(0)
        res = {"v": None}

        def ok(_=None):
            sel = lb.curselection()
            res["v"] = cands[sel[0]][0] if sel else None
            win.destroy()
        lb.bind("<Double-Button-1>", ok)
        bf = tk.Frame(win, bg=BG)
        bf.pack(fill="x")
        ttk.Button(bf, text="Usar este", command=ok).pack(side="right")
        ttk.Button(bf, text="Agora não", command=win.destroy).pack(side="right", padx=6)
        tk.Label(win, text="Só pergunto de novo se aparecer outro personagem dessa classe.", bg=BG, fg=MUTED
                 ).pack(anchor="w", pady=(6, 0))
        win.update_idletasks()
        win.geometry(f"+{self.root.winfo_rootx() + 120}+{self.root.winfo_rooty() + 120}")
        self.root.wait_window(win)
        return res["v"]

    def _watch_pob(self):
        self._pob_tick = getattr(self, "_pob_tick", 0) + 1
        if self._pob_tick % 4 == 0:              # a cada ~16 s vê se apareceu outro personagem no PoB
            try:
                self._auto_pick_pob()
            except Exception:
                traceback.print_exc()
        try:
            if self.gear.pob_changed():
                self.gear.use_pob(self.gear.pob_file)
                self._load_resist_fields()
                self.refresh_gear()
                self._update_pob_label()
                self.set_status("Path of Building atualizado: equipamento e resistências recarregados. · "
                                + self.gear.summary())
        except Exception:
            traceback.print_exc()
        self.root.after(4000, self._watch_pob)

    def update_pob(self, then=None):
        if self.pob_update_btn.instate(["disabled"]):
            return False                              # já está atualizando
        self._pob_then = then
        if self.gear.pob_file is None:
            self.refresh_pob_list()
            self._auto_pick_pob()
        if self.gear.pob_file is None:
            if then:
                return False
            messagebox.showinfo("Atualizar pelo PoB", "Primeiro escolha a build do PoB (e importe o personagem "
                                                     "nela uma vez, com o login da sua conta).")
            return
        ch = getattr(self.gear, "pob_char", None)
        # palavras aceitas na lista de personagens do PoB: classe + ascendências dela ("Sorceress", "Stormweaver"…)
        expect = tuple(x for x in ((ch.class_name, ch.ascendancy) if ch else ()) if x and x != "None")
        if ch and ch.class_name:
            expect = tuple(dict.fromkeys(expect + pob_reader.class_terms(ch.class_name)))
        build = Path(self.gear.pob_file)
        # o guia é de outra classe (ex.: PoB com a Duelist e o guia de Sorceress): usa/cria o arquivo da classe
        gcls = pob_reader.base_class(getattr(self, "build_class", ""))
        if gcls and ch and not pob_reader.same_class(gcls, ch.class_name, ch.ascendancy):
            cands = pob_reader.files_for_class(gcls)
            memo = self.cfg.get("pob_by_class", {}).get(gcls, {}).get("file")
            created = self.cfg.setdefault("pob_created", [])
            expect = pob_reader.class_terms(gcls)
            if cands:
                build = next((p for p, _ in cands if str(p) == memo), cands[0][0])
            elif memo and memo in created and Path(memo).exists():
                build = Path(memo)          # a build que o programa criou antes (importou o personagem errado)
            else:
                try:
                    build = pob_reader.new_build_file(build, gcls)
                except Exception as e:
                    traceback.print_exc()
                    messagebox.showerror("Atualizar pelo PoB", f"Não consegui criar a build da {gcls.title()} "
                                                              f"no PoB: {e}")
                    return
                created.append(str(build))
                self.cfg.setdefault("pob_by_class", {})[gcls] = {"file": str(build), "known": []}
                save_config(self.cfg)
                self.set_status(f"Criei '{build.stem}' no PoB para a {gcls.title()}; importando o personagem…")
            if str(build) in created:
                # deixa o personagem certo já escolhido no PoB: o nome vem do log do jogo
                who = client_log.last_character_of(expect, self.cfg.get("client_log", ""))
                if who:
                    try:
                        pob_reader.set_import_character(build, who)
                    except Exception:
                        traceback.print_exc()
        self._pob_target, self._pob_class = build, gcls
        me = ctypes.windll.user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
        self.pob_update_btn.state(["disabled"])
        self.set_status("Atualizando pelo PoB… não mexa no mouse por uns segundos.")

        def work():
            try:
                pob_auto.update_character(build, expect_class=expect, back_hwnd=me,
                                          log=lambda m: self.q.put(("status", "PoB: " + m)))
                self.q.put(("pobdone", True, ""))
            except pob_auto.PobAutoError as e:
                self.q.put(("pobdone", False, str(e)))
            except Exception as e:
                traceback.print_exc()
                self.q.put(("pobdone", False, f"erro inesperado: {e}"))
        threading.Thread(target=work, daemon=True).start()

    def pob_help(self):
        messagebox.showinfo("Como importar no Path of Building", (
            "1. Instale o Path of Building Community (PoE2) — github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2\n"
            "2. Abra, clique em 'New', depois em 'Import/Export Build'.\n"
            "3. Em 'Import from website', faça login com a sua conta (login oficial da GGG, no navegador).\n"
            "4. Escolha a liga e o personagem e clique 'Import' com 'Items' marcado (passivas também, se quiser).\n"
            "5. Salve a build (Ctrl+S) com um nome.\n"
            "6. Aqui, clique ↻, escolha a build e 'Usar este personagem'.\n\n"
            "Quando trocar de equipamento no jogo: no PoB, importe de novo e salve — este programa recarrega sozinho."))

    def clear_gear(self):
        if messagebox.askyesno("Limpar equipamento", "Apagar a lista de itens equipados registrados?"):
            self.gear.clear()
            self.refresh_gear()
            self._update_pob_label()

    def save_resists(self):
        for e, v in self.res_vars.items():
            txt = v.get().strip().replace("%", "").replace(",", ".")
            try:
                self.gear.resists[e] = float(txt)
            except ValueError:
                self.gear.resists.pop(e, None)
        try:
            self.gear.targets["chaos"] = int(float(self.chaos_target_var.get() or 0))
        except ValueError:
            pass
        txt = self.spirit_var.get().strip()
        try:
            self.gear.spirit_need = max(0.0, float(txt.replace(",", "."))) if txt else None
        except ValueError:
            pass
        self.gear.save()
        self.refresh_gear()

    def refresh_gear(self):
        if not hasattr(self, "gear_tree"):
            return
        self.gear_summary.configure(text="Resistências: " + self.gear.summary() + (
            f" · Spirit: faltam {self.gear.spirit_need:.0f}" if self.gear.spirit_need else ""))
        pc = getattr(self.gear, "pob_char", None) if self.gear.pob_file is not None else None
        res = getattr(pc, "spirit_reserved", None)
        self.spirit_lbl.configure(text=(f"(no PoB suas gemas reservam {res:.0f}; deixe vazio se não falta)"
                                        if res else "(deixe vazio se não falta)"))
        self.gear_tree.delete(*self.gear_tree.get_children())
        order = ["Weapon", "Offhand", "Helm", "BodyArmour", "Gloves", "Boots", "Amulet", "Ring", "Belt", "Charm"]
        swap = list(getattr(self.gear, "swap_items", []) or []) if self.gear.pob_file is not None else []
        set3 = list(getattr(self.gear, "set3_items", []) or []) if self.gear.pob_file is not None else []
        last_w = next((s_ for s_ in ("Offhand", "Weapon") if s_ in self.gear.all_slots), None)

        extra_note = "  (só o Scan compara com esta)"

        def row(label, it, note=""):
            res = gearmod.item_resists(it)
            rtxt = ", ".join(f"{gearmod.PT[e]} {v:+.0f}%" for e, v in res.items() if v) or "—"
            nota = evaluator.evaluate(it, self.profile).score if self.profile else ""
            self.gear_tree.insert("", "end", values=(label, it.display_name + note, rtxt, nota))

        for slot in sorted(self.gear.all_slots, key=lambda s_: order.index(s_) if s_ in order else 99):
            for it in self.gear.items(slot):
                # com PoB: conjunto 1 = o que está na mão; cada arma aparece na posição dela
                label = evaluator.POB_SLOT_PT.get(getattr(it, "pob_slot", ""), "") if slot in (
                    "Weapon", "Offhand", "Ring") else ""
                label = label or SLOT_PT.get(slot, slot)
                row(label, it)
            if slot == last_w:
                # conjuntos 2 e 3 logo abaixo da arma (armas e mão secundária/escudo de cada conjunto)
                for it in swap + set3:
                    row(evaluator.POB_SLOT_PT.get(it.pob_slot, it.pob_slot), it, extra_note)
        if last_w is None:
            for it in swap + set3:
                row(evaluator.POB_SLOT_PT.get(it.pob_slot, it.pob_slot), it, extra_note)
        self._scan_slot_choices()        # as posições de arma do scan dependem do que você usa

    def _scan_slot_choices(self):
        if not self.profile or not hasattr(self, "scan_slot_cb"):
            return
        vals = ["Todos os slots"] + [_scan_choice(bi) for bi in self.gear.scan_items(self.profile.stage.items)]
        if self._sockets():
            vals.append(self._jewel_choice())
        old = self.scan_slot_cb.get()
        self.scan_slot_cb["values"] = vals
        if old not in vals:
            self.scan_slot_cb.set(vals[-1] if old.startswith("Joias (") and self._sockets() else vals[0])

    def _sockets(self):
        """Espaços de joia do personagem do PoB em uso (vazio se não há PoB ou nenhum espaço)."""
        return (self.jewel_sockets or []) if self.gear.pob_file is not None else []

    def _jewel_choice(self):
        return f"Joias ({jewels.describe(self._sockets())})"

    def _refresh_jewel_option(self):
        known = self.jewel_sockets is not None and self.gear.pob_file is not None
        self.jewels_chk.configure(text=f"Buscar joias ({jewels.describe(self._sockets())})" if known
                                  else "Buscar joias")
        self._scan_slot_choices()

    _scan_stop = None                    # Event da busca em andamento (None = nenhuma)
    _scan_for = None                     # (guia, etapa) dessa busca
    scan_progress = None                 # texto do rodapé enquanto ela roda

    def _scan_started(self, stop):
        self._scan_stop = stop
        self._scan_for = (self.guide_cb.get(), self.stage_cb.get())
        self.scan_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")

    def _scan_ended(self):
        self._scan_stop = None
        self.scan_progress = None
        self.scan_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")

    def stop_scan(self):
        """Para a busca na hora. O que já foi achado continua na tabela; a thread antiga termina sozinha e o
        que ela ainda mandar é ignorado (o Event dela não é mais o da busca atual)."""
        stop, where = self._scan_stop, self.scan_progress
        if stop is None:
            return
        stop.set()
        self._scan_ended()
        if getattr(self, "_pob_then", None):
            # ainda na atualização pelo PoB: ela termina (senão o PoB ficaria aberto pela metade), mas não escaneia
            self._pob_then = None
            self.set_status("⏹ Busca cancelada. O PoB termina de atualizar o personagem e a busca não começa.")
            return
        self.render_scan()
        n = len(self.scan_results)
        self.set_status(f"⏹ Busca parada{f' em: {where}' if where else ''}. "
                        + (f"{n} anúncio(s) achados até aqui continuam na tabela." if n else "Nenhum anúncio até aqui."))

    def _scan_after_pob(self, stop, again):
        if self._scan_stop is not stop:
            return                       # o usuário parou enquanto o PoB atualizava
        self._scan_ended()
        self.run_scan(skip_pob=not again)

    def _wrong_character(self):
        """(classe da build, personagem do PoB) quando não são da mesma classe; senão None."""
        cls = pob_reader.base_class(getattr(self, "build_class", ""))
        pc = getattr(self.gear, "pob_char", None) if self.gear.pob_file is not None else None
        if not cls or not pc or not pc.class_name or pob_reader.same_class(cls, pc.class_name, pc.ascendancy):
            return None
        return cls.title(), pc

    def run_scan(self, skip_pob=False):
        if not self.profile or self._scan_stop is not None:
            return
        self.cfg["scan_update_pob"] = self.pob_before_scan_var.get()
        self.cfg["scan_in_person"] = self.in_person_var.get()
        if (not skip_pob and self.use_gear_var.get() and self.pob_before_scan_var.get()
                and self.gear.pob_file is not None):
            # primeiro atualiza o personagem pelo PoB; quando terminar, o scan segue sozinho
            stop = threading.Event()
            self._scan_started(stop)
            if self.pob_update_btn.instate(["disabled"]):
                # o PoB já está atualizando: espera terminar (e atualiza de novo se era o personagem de outra build)
                cls = pob_reader.base_class(getattr(self, "build_class", ""))
                other = getattr(self, "_pob_class", cls) != cls
                self._pob_then = lambda ok: self._scan_after_pob(stop, other)
                self.set_status("Scan: esperando o PoB terminar a atualização que já está em andamento…")
                return
            self.set_status("Scan: primeiro atualizando seu personagem pelo PoB…")
            self.update_pob(then=lambda ok: self._scan_after_pob(stop, False))
            if not self.pob_update_btn.instate(["disabled"]) and self._scan_stop is stop:
                self._pob_then = None              # a atualização nem começou: escaneia com o que tem
                self._scan_after_pob(stop, False)
            return
        if self.use_gear_var.get() and self._wrong_character():
            self._auto_pick_pob(ask=False)         # acabou de trocar de build: usa o arquivo do PoB da classe dela
            wrong = self._wrong_character()
            if wrong and not messagebox.askyesno(
                    "Build e personagem diferentes",
                    f"A build escolhida é de {wrong[0]}, mas o personagem carregado do PoB é "
                    f"{wrong[1].class_name} (nível {wrong[1].level}).\n\nAs notas e os ganhos sairiam errados. "
                    f"Escanear assim mesmo?", default="no", icon="warning"):
                self.set_status(f"Busca não iniciada: escolha a build do seu personagem ({wrong[1].class_name}) lá em "
                                f"cima, ou clique Atualizar na aba Equipamento para carregar o de {wrong[0]}.")
                return
        try:
            budget = float(self.budget_var.get().replace(",", ".")) if self.budget_var.get().strip() else None
        except ValueError:
            budget = None
        level = self.level_var.get().strip()
        level = int(level) if level.isdigit() else None
        pc = getattr(self.gear, "pob_char", None) if self.use_gear_var.get() and self.gear.pob_file is not None else None
        if level and pc and (pc.level or 0) > level:
            level = pc.level         # você já passou do nível que estava escrito: não esconde o que já pode usar
            self.level_var.set(str(level))
        min_level = self.minlevel_var.get().strip()
        min_level = int(min_level) if min_level.isdigit() and int(min_level) > 0 else None
        if min_level and level and min_level > level:
            min_level = level        # mínimo acima do seu nível não acharia nada que você possa usar
            self.minlevel_var.set(str(level))
        currency = dict(CURRENCY_CHOICES).get(self.cur_cb.get())
        depth = int(self.depth_cb.get() or 20)
        self.cfg.update({"scan_budget_exalted": budget or "", "char_level": level or "",
                         "scan_min_level": min_level or "",
                         "scan_currency": currency, "scan_depth": depth})
        save_config(self.cfg)
        self.scan_results = []
        self.render_scan()
        stop = threading.Event()
        self._scan_started(stop)
        profile = self.profile
        use_gear = self.use_gear_var.get()
        self.cfg["scan_use_gear"] = use_gear
        gear = self.gear if use_gear else None
        in_person = self.in_person_var.get()
        choice = self.scan_slot_cb.get()
        every = choice.startswith("Todos")
        slots = [bi for bi in self.gear.scan_items(profile.stage.items) if every or choice == _scan_choice(bi)]
        want_jewels = self.jewels_var.get()
        self.cfg["scan_jewels"] = want_jewels
        sockets = self._sockets()
        if every and (sockets or not want_jewels):
            # com os espaços contados pelo PoB, uma busca só para todos troca as "Joia" do guia
            slots = [bi for bi in slots if bi.slot != "Jewel" or (bi.unique and want_jewels)]
        guide_jewels = [bi for bi in profile.stage.items if bi.slot == "Jewel" and not bi.unique]
        keep = self.keep_uniques_var.get()
        self.cfg["scan_keep_uniques"] = keep
        kept = []
        if keep and gear is not None:
            for bi in list(slots):
                names = gear.locked_unique(bi)
                if names:
                    slots.remove(bi)
                    kept.append(f"{bi.label} ({', '.join(names)})")
        if sockets and (choice == self._jewel_choice() or (every and want_jewels)):
            free = jewels.usable(sockets, keep)
            if free:
                slots.append(jewels.build_item(free))
            else:
                kept.append("Joias (todos os espaços têm joia única)")
        self.scan_kept = kept
        if not slots:
            self._scan_ended()
            self.set_status("Nada para escanear: nesse(s) slot(s) você usa únicos ("
                            + "; ".join(kept) + "). Desmarque \"Manter os únicos que uso\" para buscar troca.")
            return

        errors = []        # (slot, motivo): vão para o resumo no fim, senão somem atrás do próximo aviso
        progress = {"text": ""}
        pc = getattr(gear, "pob_char", None) if gear is not None and gear.pob_file is not None else None
        who = f" para {pc.class_name} nv {pc.level}" if pc and pc.class_name else ""

        def put(*msg):
            self.q.put(("scan", stop, msg))        # a tela ignora se esta busca já foi parada

        def check():
            if stop.is_set():
                raise ScanStopped()

        def on_wait(seconds):
            until = time.strftime("%H:%M:%S", time.localtime(time.time() + seconds))
            put("status", f"{progress['text']} · aguardando o limite de buscas do trade "
                          f"(~{int(seconds)}s, volta às {until}); não é erro, é só a fila do site.")

        def work():
            self.pricer.rl.local.notify, self.pricer.rl.local.stop = on_wait, stop
            try:
                scan_slots()
            except ScanStopped:
                pass                               # a tela já foi avisada por quem parou
            except Exception as e:
                traceback.print_exc()
                errors.append(("Scan", f"erro inesperado: {e}"))
            finally:
                put("scandone", errors, len(slots))

        def scan_jewels(bi):
            """Uma busca para todos os espaços de joia, com os pesos do seu personagem."""
            self._wait_calc(stop=stop)
            check()
            socks = self.calc.jewel_sockets()
            if not socks:
                raise PriceError("o cálculo do PoB não está carregado; sem ele não sei o que vale para você")
            socks = jewels.usable(jewels.label_sockets(socks), keep)
            if not socks:
                raise PriceError("nenhum espaço de joia livre para trocar")
            table = self.calc.jewel_mods(jewels.reference(socks)["slot"])
            if not table:
                raise PriceError("o cálculo do PoB está ocupado; escaneie de novo")
            weights = jewels.Weights(table, guide_jewels)
            weights.radius = jewels.radius_ids(self.calc, socks)      # Time-Lost, para os espaços da árvore
            if not weights.searches():
                raise PriceError("nenhum mod de joia muda o cálculo do seu personagem")
            rows = self.pricer.scan_jewels(weights, budget, limit=depth, price_currency=currency,
                                           status="available" if in_person else None)
            batch = []
            for r in rows:
                check()
                it = item_parser.from_trade_json(r["item"], "jewel")
                ev = jewels.evaluate(it, weights, socks, self.calc)
                if ev.score <= 0:
                    continue
                ex = r["exalted"]
                batch.append({"bi": bi, "ev": ev, "listing": r["listing"], "listing_item": r["item"],
                              "exalted": ex, "sockets": socks,
                              "cb": ev.score / max(ex, 0.05) if ex is not None else 0.0,
                              "url": r["url"], "query": r["query"]})
            put("scanbatch", batch)

        def scan_slots():
            for n, bi in enumerate(slots, 1):
                check()
                progress["text"] = f"Escaneando{who}: {bi.label} ({n}/{len(slots)})" + (
                    f" · ⚠ {len(errors)} slot(s) com erro" if errors else "")
                put("progress", progress["text"])
                put("status", progress["text"] + "… o trade limita as buscas; "
                              "com muitos slots/anúncios isso leva alguns minutos.")
                try:
                    if bi.inventory_id == "JewelSockets":
                        scan_jewels(bi)
                        continue
                    cat = self._category_for(bi)
                    pos = gear.pob_position(bi) if gear is not None else None
                    if gear is not None and bi.slot in ("Weapon", "Offhand"):
                        # sua arma atual: espada/machado/maça de 1 ou 2 mãos (pergunta ao trade uma vez, fica em cache)
                        for cur_w in (gear.equipped_for(bi) if pos else gear.items("Weapon")):
                            fam_w = item_parser.weapon_family(cur_w.base or "")
                            if fam_w in ("sword", "axe", "mace"):
                                c_w = self.pricer.resolve_weapon_category(cur_w.base, fam_w)
                                if c_w and item_parser.CATEGORY_TO_CLASS.get(c_w):
                                    cur_w.item_class = item_parser.CATEGORY_TO_CLASS[c_w]
                    needs, sp_need, cur, min_dps = None, 0, None, None
                    if gear is not None:
                        if pos:
                            cur = next(iter(gear.equipped_for(bi)), None)
                        else:
                            cur = gear.replaced_item(bi.slot,
                                                     score_fn=lambda it: evaluator.evaluate(it, profile).score)
                        if gear.has_resists:
                            needs = gear.for_position(bi).need_without(bi.slot, cur)
                            for e, v in gearmod.item_resists(gearmod.only_runes(cur)).items():
                                if e in needs:       # a runa da sua peça vai também na nova
                                    needs[e] = max(0.0, needs[e] - v)
                        if bi.slot in gearmod.SPIRIT_SLOTS:
                            sp_need = gear.spirit_need_without(cur)
                    if bi.slot in ("Weapon", "Offhand") and cur is not None and not any("spell" in m.key for m in bi.mods):
                        mine = weapon_dps.weapon_dps(cur)
                        # folga: a sua conta com qualidade e runas, e a do anúncio quase sempre vem sem
                        min_dps = mine.total * 0.85 if mine else None
                    url, total, rows, query = self.pricer.scan_slot(bi, cat, budget, level, limit=depth,
                                                                    price_currency=currency, resist_needs=needs,
                                                                    spirit_need=sp_need, min_level=min_level,
                                                                    status="available" if in_person else None,
                                                                    defences=profile.defences, min_dps=min_dps,
                                                                    ammo=bool(weapon_roles.blocked(profile, gear, bi)))
                except ScanStopped:
                    raise
                except Exception as e:
                    if not isinstance(e, PriceError):
                        traceback.print_exc()
                    errors.append((bi.label, str(e)))
                    put("status", f"⚠ {bi.label}: {e}")
                    if self.pricer.rl.remaining_block():
                        rest = [b.label for b in slots[n:]]
                        if rest:
                            errors.append(("não escaneados", ", ".join(rest)))
                        break          # trade em pausa: não adianta tentar os outros slots
                    continue
                batch = []
                for r in rows:
                    check()
                    it = item_parser.from_trade_json(r["item"], cat)
                    bdef = build_loader.defence_types(" ".join(it.properties))
                    if not bi.unique and bdef and profile.defences and bdef - profile.defences:
                        continue   # base com uma defesa que você não marcou (pura ou mista)
                    ev = evaluator.evaluate(it, profile, gear, target=bi)
                    if bi.model_from:
                        ev.reasons.append(("i", f"O guia não define {bi.label}; usei o modelo de {bi.model_from}."))
                    if bi.unique and (it.name or "").lower() == bi.unique.lower():
                        ev.score = 100
                    if ev.score <= 0 or getattr(ev, "few_charms", False):
                        continue
                    ex = r["exalted"]
                    batch.append({"bi": bi, "ev": ev, "listing": r["listing"], "listing_item": r["item"], "exalted": ex,
                                  "cb": ev.score / max(ex, 0.05) if ex is not None else 0.0,
                                  "url": r.get("url") or url, "query": r.get("query") or query})
                put("scanbatch", batch)

        self.scan_progress = "Escaneando…" + (f" (mantidos, únicos que você usa: {'; '.join(kept)})" if kept else "")
        threading.Thread(target=work, daemon=True).start()

    def _wait_calc(self, limit=60, stop=None):
        """Espera o PoB terminar de carregar o arquivo atual (o "Atualizar" acabou de trocar o personagem)."""
        end = time.time() + limit
        while time.time() < end and not (stop is not None and stop.is_set()):
            f = self.gear.pob_file
            try:
                if f is None or (self.calc.error and not self._calc_busy) or (not self._calc_busy and self.calc.loaded
                                 and self.calc.loaded[1] == Path(f).stat().st_mtime):
                    return
            except OSError:
                pass
            time.sleep(0.2)

    def _scan_summary(self, errors, n_slots):
        """Fim do scan: o resultado e, se houve, o que deu errado (pausa do trade, erro de busca)."""
        total = len(self.scan_results)
        head = (f"{total} anúncio(s) que servem pra build" if total
                else "nada que sirva pra build dentro do orçamento")
        if not errors:
            if not total:
                self.set_status(f"✔ Scan terminado ({n_slots} slot(s)): {head}.")
            return            # com resultados, o render_scan já mostrou o resumo dos filtros
        failed = [s for s, _ in errors if s != "não escaneados"]
        block = self.pricer.rl.remaining_block()
        if block:
            why = (f"o trade está em pausa ({self.pricer.rl.block_reason}) por mais ~{max(1, round(block / 60))} min. "
                   f"Isso é o limite do site, não um banimento: espere e escaneie de novo.")
        else:
            errs = [(s, m) for s, m in errors if s != "não escaneados"]
            why = "; ".join(f"{s}: {m}" for s, m in errs[:3]) + (" …" if len(errs) > 3 else "")
        skipped = next((m for s, m in errors if s == "não escaneados"), "")
        self.set_status(f"⚠ Scan terminado com problema: {head}; {len(failed)} de {n_slots} slot(s) falharam"
                        + (f" e {len(skipped.split(', '))} ficaram sem escanear" if skipped else "")
                        + f". Motivo: {why}")

    def _on_focus(self):
        """Prioridade mudou: refaz o ganho do PoB dos anúncios já escaneados (não precisa escanear de novo)."""
        rev = {v: k for k, v in pob_calc.FOCUS_NAMES.items()}
        pob_calc.FOCUS = rev.get(self.focus_cb.get(), "equilibrado")
        self.cfg["scan_focus"] = pob_calc.FOCUS
        save_config(self.cfg)
        for r in self.scan_results:
            ev = r["ev"]
            if getattr(ev, "pob", None):
                ev.pob_slot = (jewels.best_socket if r.get("sockets") else pob_calc.best_slot)(ev.pob)
                ev.pob_gain = pob_calc.gain(ev.pob, ev.pob_slot)
                ev.pob_summary = pob_calc.summary(ev.pob, ev.pob_slot)
        self.render_scan()

    def _on_only_better(self):
        self.cfg["scan_only_better"] = self.only_better_var.get()
        save_config(self.cfg)
        self.render_scan()

    def _sort_by_column(self, col):
        names = {"nota": "Nota", "dano": "Ganho (PoB)", "ex": "Preço", "preco": "Preço", "cb": "Custo-benefício",
                 "req": "Nível", "slot": "Slot", "item": "Item", "vendedor": "Vendedor", "compra": "Compra"}
        self.sort_cb.set(names.get(col, "Custo-benefício"))
        self.render_scan()

    def render_scan(self):
        self.scan_tree.delete(*self.scan_tree.get_children())
        self.scan_rows = {}
        try:
            min_score = int(float(self.minscore_var.get() or 0))
        except ValueError:
            min_score = 0
        def num(var, conv=float):
            try:
                t = var.get().replace(",", ".").strip()
                return conv(float(t)) if t else None
            except ValueError:
                return None
        max_price, min_price = num(self.maxprice_var), num(self.minprice_var)
        max_score = num(self.maxscore_var, int)
        only_better = self.only_better_var.get()
        # opções do filtro de slot: os slots que vieram no scan
        slot_name = lambda r_: r_["bi"].label
        present = [name for _, name in sorted({(gearmod.pos_order(r["bi"]), slot_name(r))
                                               for r in self.scan_results})]
        self.filter_slot_cb["values"] = ["Todos"] + present
        want_slot = self.filter_slot_cb.get()
        if want_slot not in present:
            want_slot = "Todos"
            self.filter_slot_cb.set("Todos")
        top = self.topn_cb.get()
        top = None if top == "Todos" else int(top or 5)
        sort_name = self.sort_cb.get() or "Custo-benefício"
        key, reverse = SCAN_SORTS.get(sort_name, SCAN_SORTS["Custo-benefício"])
        self.cfg.update({"scan_min_score": min_score, "scan_top": self.topn_cb.get(), "scan_sort": sort_name})

        rows = [r for r in self.scan_results if r["ev"].score >= min_score
                and (max_score is None or r["ev"].score <= max_score)
                and (want_slot == "Todos" or slot_name(r) == want_slot)
                and (max_price is None or (r["exalted"] is not None and r["exalted"] <= max_price))
                and (min_price is None or (r["exalted"] is not None and r["exalted"] >= min_price))]
        # contagens para o rodapé explicar por que sumiu item
        n_filtered = len(rows)
        if only_better:
            rows = [r for r in rows if _improves(r["ev"])]
        n_worse = n_filtered - len(rows)
        # joias: a melhor para cada espaço (entre as que passaram nos filtros)
        jrows = [r for r in rows if r.get("sockets")]
        picks = jewels.assign(jrows, jrows[0]["sockets"]) if jrows else {}
        # limite por slot: fica com os melhores de cada slot pelo critério escolhido
        n_cut = 0
        if top:
            by_slot = {}
            for r in sorted(rows, key=key, reverse=reverse):
                by_slot.setdefault(r["bi"].inventory_id, []).append(r)
            before = len(rows)
            # as joias sugeridas para os espaços aparecem sempre, mesmo além do limite
            rows = [r for lst in by_slot.values() for i, r in enumerate(lst) if i < top or id(r) in picks]
            n_cut = before - len(rows)
        rows.sort(key=key, reverse=reverse)
        fmt = self.pricer.fmt
        for r in rows:
            ev, listing = r["ev"], r["listing"]
            price = listing.get("price") or {}
            ptxt = f'{price.get("amount", "?")} {price.get("currency", "")}'
            dps, dcur = getattr(ev, "dps", None), getattr(ev, "dps_cur", None)
            rep = _replaces(ev, r["bi"].slot)
            sock = r["pick"] = picks.get(id(r))
            what = ev.pob_summary if getattr(ev, "pob", None) else weapon_dps.compare(dps, dcur)
            if sock:
                # o ganho mostrado é o do espaço sugerido, não o do espaço em que ela rende mais
                what = pob_calc.summary(ev.pob, next(s for s in ev.pob["slots"] if s["slot"] == sock["slot"]))
                rep = f"★ {sock['label']}" + (f" · sai {sock['holds']}" if sock["holds"] else " · vazio hoje")
            iid = self.scan_tree.insert("", "end", values=(
                f'{r["bi"].label} ({rep})' if rep else r["bi"].label, ev.item.display_name, ev.score,
                what, ptxt,
                fmt(r["exalted"]) if r["exalted"] is not None else "?",
                f'{r["cb"]:.0f}' if r["exalted"] is not None else "?",
                ev.item.req_level or "", "saiu" if r.get("gone") else
                "mensagem" if _by_message(listing) else "instantânea",
                (listing.get("account") or {}).get("name", "")),
                tags=("gone",) if r.get("gone") else ("pick",) if sock else ())
            self.scan_rows[iid] = r
        shown, total = len(rows), len(self.scan_results)
        if getattr(self, "scan_progress", None):
            # scan ainda rodando: não troca o aviso de progresso pelo resumo
            self.set_status(f"{self.scan_progress}… {total} anúncio(s) que servem até agora.")
        elif total:
            filt = [f"nota {min_score}–{max_score if max_score is not None else 100}",
                    f"prioridade {pob_calc.FOCUS_NAMES.get(pob_calc.FOCUS, '').lower()}"]
            if want_slot != "Todos":
                filt.insert(0, want_slot)
            if only_better:
                filt.append("só o que melhora")
            if min_price is not None or max_price is not None:
                filt.append(f"preço {min_price or 0:g}–{format(max_price, 'g') if max_price is not None else '∞'} ex")
            hidden = []
            if total - n_filtered:
                hidden.append(f"{total - n_filtered} pela nota/preço/slot")
            if n_worse:
                hidden.append(f"{n_worse} que não melhoram seu personagem")
            if n_cut:
                hidden.append(f"{n_cut} além dos {top} melhores de cada slot (\"Mostrar por slot\": Todos para ver)")
            self.set_status(f"Scan: mostrando {shown} de {total} anúncios ({', '.join(filt)}, ordenado por "
                            f"{sort_name.lower()})" + (f". Escondidos: {'; '.join(hidden)}." if hidden else ".")
                            + (jewels.pick_note(len(picks), len(jrows[0]["sockets"])) if picks else "")
                            + (f" Não buscados (únicos que você usa): {'; '.join(self.scan_kept)}."
                               if getattr(self, "scan_kept", None) else ""))

    def _on_scan_select(self, _e):
        sel = self.scan_tree.selection()
        row = self.scan_rows.get(sel[0]) if sel else None
        t = self.scan_detail
        t.configure(state="normal")
        t.delete("1.0", "end")
        if row:
            ev = row["ev"]
            rep = _replaced_text(ev)
            sock = row.get("pick")
            if sock:
                rep = f"★ {sock['where']}" + (f", no lugar de {sock['holds']}" if sock["holds"] else " (vazio hoje)")
            t.insert("end", f"{ev.item.display_name} — nota {ev.score}/100"
                            + (f" · no seu equipamento: {rep}" if rep else "")
                            + (f" · a nota compara com o modelo do guia ({ev.compare_to})" if ev.compare_to else "")
                            + "\n")
            if getattr(ev, "dps", None):
                d = ev.dps
                t.insert("end", f"   Dano: {d.short()} · {d.aps:.2f} ataques/s · crítico {d.crit:.1f}%"
                                + (f" · sua arma: {ev.dps_cur.total:.0f} DPS" if getattr(ev, "dps_cur", None) else "")
                                + "\n")
            for m in ev.item.mods:
                t.insert("end", f"   {m.text}\n")
            for sign, text in ev.reasons:
                t.insert("end", {"+": "✔ ", "-": "✘ ", "i": "• "}[sign] + text + "\n", sign)
        t.configure(state="disabled")

    def _open_scan_row(self, e):
        row = self.scan_rows.get(self.scan_tree.identify_row(e.y))
        if not row or self.scan_tree.identify_region(e.x, e.y) == "heading":
            return
        account = (row["listing"].get("account") or {}).get("name")
        name = row["ev"].item.display_name
        whisper = row["listing"].get("whisper") if _by_message(row["listing"]) else None
        note = ""
        if whisper:
            # venda por mensagem: deixa a mensagem pronta para colar no chat do jogo
            self.root.clipboard_clear()
            self.root.clipboard_append(whisper)
            note = (" 📋 Mensagem para o vendedor copiada: no jogo, Enter → Ctrl+V → Enter. "
                    "Ele precisa estar online e aceitar a troca.")
        self.set_status(f"Conferindo se {name} ainda está à venda…")

        def work():
            if not account:
                self.q.put(("open", row["url"]))
                return
            try:
                url, pos, total = self.pricer.find_listing(row["query"], row["listing_item"], account)
            except Exception as ex:
                traceback.print_exc()
                self.q.put(("status", f"⚠ Não consegui abrir o anúncio: {ex}"))
                return
            if pos is None:
                self.q.put(("call", self._listing_gone, row))
                return
            price = row["listing"].get("price") or {}
            ptxt = f"{price.get('amount', '?')} {price.get('currency', '')}"
            where = (f"é o {pos}º da lista, por {ptxt}" if total > 1 else f"por {ptxt}")
            if pos == 0:
                where = f"só os itens parecidos de {account}; se a lista vier vazia, ele já foi vendido"
            self.q.put(("open", url))
            self.q.put(("status", f"Abri o anúncio de {name} no site: {where}.{note}"))

        threading.Thread(target=work, daemon=True).start()

    def _listing_gone(self, row):
        """O anúncio saiu do site depois do scan: não abre uma lista com outros itens; marca a linha."""
        row["gone"] = True
        self.render_scan()
        self.set_status(f"⚠ {row['ev'].item.display_name} não está mais à venda (vendido, retirado ou mudou de preço). "
                        f"Marquei a linha com \"saiu\"; escolha outro ou escaneie de novo.")

    def _open_row(self, _e):
        sel = self.tree.selection()
        if sel and self.shopping_rows.get(sel[0], {}).get("url"):
            webbrowser.open(self.shopping_rows[sel[0]]["url"])

    # ------------------------------------------------------------------ config
    def _on_league(self):
        lg = self.league_var.get().strip()
        if lg and lg != self.cfg["league"]:
            self.cfg["league"] = lg
            self.pricer.league = lg
            self.pricer.ninja_time = 0
            save_config(self.cfg)
            threading.Thread(target=self._warmup, daemon=True).start()

    def _on_threshold(self):
        try:
            self.cfg["sell_threshold_exalted"] = float(self.thr_var.get().replace(",", "."))
            save_config(self.cfg)
        except ValueError:
            pass

    def _warmup(self):
        try:
            self.q.put(("status", "Baixando dados do trade e preços do poe.ninja…"))
            self.pricer.load_static()
            self.pricer.load_ninja(force=True)
            d = self.pricer.divine_in_ex
            self.q.put(("status", f"Pronto. 1 Divine ≈ {d:.0f} Exalted na liga {self.pricer.league}."
                        if d else "Pronto (sem câmbio do poe.ninja para essa liga)."))
        except Exception as e:
            self.q.put(("status", f"Falha ao baixar dados: {e}"))

    # ------------------------------------------------------------------ captura do item
    def _register_hotkey(self):
        if keyboard is None:
            self.set_status("Biblioteca 'keyboard' ausente: use Ctrl+C no item.")
            return
        try:
            keyboard.add_hotkey(self.cfg["hotkey"], self._on_hotkey)
        except Exception as e:
            self.set_status(f"Não consegui registrar o atalho {self.cfg['hotkey']}: {e}")
        try:
            keyboard.add_hotkey(self.cfg.get("overlay_toggle_key", "ctrl+alt+h"),
                                lambda: self.q.put(("call", self.overlay.toggle)))
        except Exception:
            pass
        self._register_mouse()

    def _register_mouse(self):
        """Olha o botão escolhido 100 vezes por segundo. (Um gancho do Windows faria cada movimento do mouse
        esperar por este programa: bastava ele estar ocupado para o mouse engasgar.)"""
        if getattr(self, "_mouse_thread", None) is None:
            state = ctypes.windll.user32.GetAsyncKeyState

            def watch():
                was = None                         # (botão, estava apertado)
                while not getattr(self, "_closing", False):
                    vk = {"middle": 0x04, "x": 0x05, "x2": 0x06}.get(self.cfg.get("mouse_button", ""))
                    down = bool(vk and state(vk) & 0x8000)
                    if down and was == (vk, False):
                        threading.Thread(target=self._on_hotkey, daemon=True).start()
                    was = (vk, down)
                    time.sleep(0.01)
            self._mouse_thread = threading.Thread(target=watch, daemon=True)
            self._mouse_thread.start()

    def _on_mouse_choice(self):
        self.cfg["mouse_button"] = dict(MOUSE_CHOICES).get(self.mouse_cb.get(), "x2")
        save_config(self.cfg)
        self._register_mouse()
        self.set_status(f"Gatilho do mouse: {self.mouse_cb.get()}")

    def _on_hotkey(self):
        if self.cfg.get("only_when_game_focused", True) and not game_focused():
            return
        # print da tela já no clique: se for item no chão (o jogo não copia), lemos o quadro dele
        shot = None
        if ground_reader is not None and self.cfg.get("read_ground_items", True):
            try:
                shot = (ocr.grab_screen(), cursor_pos())
            except Exception:
                shot = None
        time.sleep(0.03)
        token = self.items_seen
        keyboard.send(self.cfg.get("copy_keys", "ctrl+alt+c"))
        self.q.put(("copycheck", token, shot))

    def _watch_clipboard(self):
        try:
            if self.cfg.get("watch_clipboard", True):
                # o número de sequência muda a cada cópia, mesmo que o texto seja igual
                seq = clipboard_seq()
                if seq != self.last_clip:
                    self.last_clip = seq
                    try:
                        clip = self.root.clipboard_get()
                    except tk.TclError:
                        clip = ""
                    if item_parser.is_item_text(clip):
                        self.items_seen += 1
                        self.handle_item_text(clip)
        except Exception:
            traceback.print_exc()
        self.root.after(250, self._watch_clipboard)

    def _after_copy(self, token, shot):
        if self.items_seen != token:
            return              # o jogo copiou: item do inventário/baú, já tratado
        if not shot:
            self._copy_failed()
            return
        guide = self.guide_cb.get()

        def work():
            lines = None
            try:                                   # recompensas da expedição, monstro de essência ou baú?
                lines = ocr.read_lines(shot[0])
                names = rewards.names_of(self.pricer)
                found = rewards.read_screen(shot[0], lines, names)
                panel = rewards.panel(rewards.price(found, self.pricer), self.campaign.track.boons(guide)) if found else \
                    encounters.find(shot[0], lines, shot[1], names, self.pricer)
                if panel:
                    self.q.put(("call", self._show_panel, panel))
                    return
            except Exception:
                traceback.print_exc()              # segue para a leitura do item no chão
            try:
                item = ground_reader.read_item(shot[0], shot[1], self.pricer.stat_index.keys(), self.pricer.bases,
                                               debug_path=HERE / "cache" / "ultima_leitura.txt", lines=lines)
            except Exception as e:
                with open(HERE / "cache" / "erros.txt", "a", encoding="utf-8") as f:
                    f.write(f"{time.strftime('%H:%M:%S')} leitura do chão: {e!r}\n{traceback.format_exc()}\n")
                item = None
            if item is not None and item.name and item.name != "?":
                item.from_ocr = True
                self.q.put(("ocritem", item))
            else:
                self.q.put(("copyfail",))

        threading.Thread(target=work, daemon=True).start()

    def _show_panel(self, panel):
        self.overlay.show_panel(panel)
        self.set_status(f"{panel.title}: {panel.head}")

    def _copy_failed(self):
        self.overlay.close()
        self.set_status("O jogo não copiou nenhum item. No chão, deixe o mouse em cima do NOME do item "
                        "(o rótulo) até o quadro dele aparecer e clique de novo.")
        try:
            tip = tk.Toplevel(self.root)
            tip.overrideredirect(True)
            tip.attributes("-topmost", True)
            tk.Label(tip, text="Não peguei o item — passe o mouse em cima do nome dele e clique de novo",
                     bg="#3a2a2a", fg="#f0c0c0", font=("Segoe UI", 9), padx=8, pady=4).pack()
            x, y = self.root.winfo_pointerxy()
            tip.geometry(f"+{x + 20}+{y + 20}")
            self.root.after(2200, tip.destroy)
        except tk.TclError:
            pass

    def _evaluate(self, item):
        """Avalia o item copiado e diz se você já usa ele ou se substitui alguma das suas armas/anéis."""
        ev = self._evaluate_item(item)
        try:
            ev.worn = swap.worn(item, self.gear)
            if ev.worn:
                ev.reasons = [("i", f"Você está usando este item: {ev.worn}.")] + [
                    r for r in ev.reasons if not r[1].startswith(("Path of Building", "Esse é um item que você já"))]
            else:
                # a avaliação roda de novo quando o preço chega: não mede tudo outra vez
                key = (item.raw, self.calc.loaded, id(self.profile), pob_calc.FOCUS)
                if self._swap_last[0] != key or self._swap_last[1] is None:
                    self._swap_last = (key, swap.report(item, self.profile, self.gear, self.calc))
                ev.swap = self._swap_last[1]
        except Exception:
            traceback.print_exc()                  # sem a comparação por arma o resto continua valendo
        return ev

    def coach(self, ev):
        """Parecer do craft desse item; None enquanto calcula (a janelinha é redesenhada quando fica pronto)."""
        key = (ev.item.raw, self.calc.loaded, id(self.profile), pob_calc.FOCUS)
        if self._coach[0] == key:
            return self._coach[1]
        self._coach = (key, None)
        item, profile, gear = ev.item, self.profile, self.gear

        def check():
            if self._coach[0] != key:              # já copiou outro item: larga esta conta
                raise craft_coach.Stale

        def work():
            try:
                adv = self.craft.advise(item, profile, gear, self.calc, check)
            except craft_coach.Stale:
                return
            except Exception as e:
                traceback.print_exc()
                adv = craft_coach.Advice("mid", f"Não consegui avaliar o craft: {e}")
            self.q.put(("call", self._coach_ready, key, adv))
        threading.Thread(target=work, daemon=True).start()
        return None

    def _coach_ready(self, key, adv):
        if self._coach[0] != key:
            return
        self._coach = (key, adv)
        o = self.overlay
        if o.win is not None and o.last and o.last[0].item.raw == key[0] and self.cfg.get("overlay_craft"):
            o.show(*o.last, keep_pos=True)

    def _evaluate_item(self, item):
        """Joia: testa em cada espaço que você tem, com os pesos do seu personagem."""
        socks = self._sockets()
        if item.slot == "Jewel" and not item.unidentified and self.profile:
            if socks and self.jewel_table and self.calc.loaded:
                try:
                    guide = [bi for bi in self.profile.stage.items if bi.slot == "Jewel" and not bi.unique]
                    return jewels.evaluate_drop(item, jewels.Weights(self.jewel_table, guide), socks, self.calc)
                except Exception:
                    traceback.print_exc()          # cai na avaliação pelo modelo do guia
            ev = evaluator.evaluate(item, self.profile, self.gear)
            if self.jewel_sockets is not None and not socks and self.gear.pob_file is not None:
                ev.reasons.insert(0, ("i", "Seu personagem no PoB não tem nenhum espaço de joia."))
            return ev
        return evaluator.evaluate(item, self.profile, self.gear)

    def handle_item_text(self, text):
        self.handle_item(item_parser.parse(text, self.pricer.bases))

    def handle_item(self, item):
        if self.recording and item.is_equipment and not getattr(item, "from_ocr", False):
            was_pob = self.gear.pob_file is not None
            slot = self.gear.register(item)
            if was_pob:
                self._update_pob_label()
            if slot:
                self.set_status(f"📌 Registrado como equipado: {SLOT_PT.get(slot, slot)} — {item.display_name}")
                self.refresh_gear()
        ev = self._evaluate(item)
        # veredito provisório (sem preço) para a janelinha aparecer na hora
        evaluator.decide(ev, None, self.cfg)
        self.overlay.current_raw = item.raw
        self.overlay.show(ev)
        self._show_last(ev, "buscando preço…")
        threading.Thread(target=self._price_worker, args=(item,), daemon=True).start()

    def _price_worker(self, item):
        value, text, url = None, "", ""
        try:
            if item.rarity == "Unique":
                res = self.pricer.price_unique(item.name, item.base)
                value, url = res.exalted, res.url
                text = self._res_text(res)
            elif (item.rarity == "Rare" or (item.rarity == "Magic" and item.slot == "Jewel")) \
                    and item.is_equipment and not item.unidentified:
                res = self.pricer.price_rare(item)
                value, url = res.exalted, res.url
                text = self._res_text(res)
            elif not item.is_equipment:
                unit = self.pricer.ninja_value(item.name)
                if unit is not None:
                    value = unit * max(1, item.stack)
                    text = f"{self.pricer.fmt(unit)} cada" + (
                        f" · pilha de {item.stack}: {self.pricer.fmt(value)}" if item.stack > 1 else "") + " (poe.ninja)"
                else:
                    res = self.pricer.price_by_type(item.name)
                    value, url = res.exalted, res.url
                    text = self._res_text(res)
            else:
                import craft
                c = craft.potential(item)
                if c.worth_pricing and item.base:
                    res = self.pricer.price_craft_base(item, c.good_mods)
                    value, url = res.exalted, res.url
                    text = "Bases parecidas: " + self._res_text(res)
                else:
                    text = (f"Potencial de craft {c.score}/100: base comum, quase nunca vale algo no trade."
                            if c.score or c.reasons else "Mágico/normal: quase nunca vale algo no trade.")
        except PriceError as e:
            text = f"Sem preço: {e}"
            url = e.url or url
        except Exception as e:
            text = f"Erro ao buscar preço: {e}"
            traceback.print_exc()
        self.q.put(("priced", item, value, text, url))

    def _res_text(self, res):
        if res.exalted is None:
            return f"Nenhum anúncio parecido encontrado ({res.note}). Provavelmente vale pouco."
        extra = f" · mais barato {self.pricer.fmt(res.low)}" if res.low is not None else ""
        return f"≈ {self.pricer.fmt(res.exalted)}{extra}  ({res.count} anúncios — {res.note})"

    def _show_last(self, ev, price_text):
        t = self.last_txt
        t.configure(state="normal")
        t.delete("1.0", "end")
        t.insert("end", (ev.item.display_name or "(item)") + "\n", "h")
        t.insert("end", f"{ev.item.item_class} · {ev.item.rarity}\n\n")
        t.insert("end", "  ".join(v for v, _ in ev.verdicts) + "\n", "v")
        if ev.item.is_equipment and self.profile:
            t.insert("end", f"Serve pra build: {ev.score}/100   (modelo do guia: {ev.compare_to})\n"
                            if ev.compare_to else f"Serve pra build: {ev.score}/100\n")
        t.insert("end", f"Preço: {price_text}\n\n", "v")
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

    # ------------------------------------------------------------------ fila de eventos
    def _pump(self):
        try:
            while True:
                msg = self.q.get_nowait()
                kind = msg[0]
                if kind == "scan":                         # recado de uma busca: ignora se ela já foi parada
                    if msg[1] is not self._scan_stop:
                        continue
                    msg = msg[2]
                    kind = msg[0]
                if kind == "status":
                    self.set_status(msg[1])
                elif kind == "call":                       # abas novas: função a rodar na thread da tela
                    try:
                        msg[1](*msg[2:])
                    except Exception:
                        traceback.print_exc()
                elif kind == "tree":
                    _, iid, txt, url = msg
                    if iid in self.shopping_rows:
                        vals = list(self.tree.item(iid, "values"))
                        vals[3] = txt
                        self.tree.item(iid, values=vals)
                        if url:
                            self.shopping_rows[iid]["url"] = url
                elif kind == "progress":
                    self.scan_progress = msg[1]
                elif kind == "scanbatch":
                    self.scan_results.extend(msg[1])
                    self.render_scan()
                elif kind == "calcready":
                    self._on_calc_ready(msg[1], msg[2])
                elif kind == "pobdone":
                    self.pob_update_btn.state(["!disabled"])
                    ok, why = msg[1], msg[2]
                    if ok:
                        try:
                            target = getattr(self, "_pob_target", None)
                            if (getattr(self, "_pob_class", "")
                                    != pob_reader.base_class(getattr(self, "build_class", ""))):
                                target = None     # trocou de build no meio: fica com o personagem da build atual
                            if target is not None and Path(target) != Path(self.gear.pob_file):
                                # build nova/de outra classe: passa a usar ela e lembra para essa classe
                                self.refresh_pob_list()
                                idx = next((i for i, p in enumerate(self.pob_files) if p == Path(target)), None)
                                if idx is not None:
                                    self.pob_cb.current(idx)
                                gc = pob_reader.base_class(getattr(self, "build_class", ""))
                                if gc:
                                    self.cfg.setdefault("pob_by_class", {})[gc] = {
                                        "file": str(target),
                                        "known": sorted(str(p) for p, _ in pob_reader.files_for_class(gc))}
                                    save_config(self.cfg)
                            self.gear.use_pob(target or self.gear.pob_file)
                            gc = pob_reader.base_class(getattr(self, "build_class", ""))
                            pc = getattr(self.gear, "pob_char", None)
                            # (com o scan esperando, quem avisa é ele, antes de buscar)
                            if (gc and pc and not getattr(self, "_pob_then", None)
                                    and not pob_reader.same_class(gc, pc.class_name, pc.ascendancy)):
                                self.root.after(200, lambda pc=pc, gc=gc: messagebox.showwarning(
                                    "Atualizar pelo PoB",
                                    f"O PoB importou um personagem {pc.class_name} (nível {pc.level}), mas a build é "
                                    f"de {gc.title()}.\n\nNo PoB, em Import/Export Build, escolha o personagem "
                                    f"{gc.title()} na lista uma vez e clique Atualizar de novo."))
                            self._load_resist_fields()
                            self.refresh_gear()
                            self._update_pob_label()
                        except Exception:
                            traceback.print_exc()
                        area = None
                        try:
                            area = client_log.last_area_change(self.cfg.get("client_log", ""))
                        except Exception:
                            pass
                        self.set_status("✔ Personagem atualizado pelo PoB · " + self.gear.summary() + (
                            f"  ·  Item novo não apareceu? O jogo só manda seus itens ao site quando você troca de "
                            f"área (última troca: {area}). Troque de área e clique Atualizar de novo." if area else ""))
                    else:
                        self.set_status("⚠ Não consegui atualizar pelo PoB: " + why)
                        then = getattr(self, "_pob_then", None)
                        messagebox.showwarning("Atualizar pelo PoB", "Não consegui atualizar: " + why +
                                               "\n\n(A última tela do PoB foi salva em cache\\pob_auto_ultima_tela.png)"
                                               + ("\n\nO scan vai usar o equipamento da última atualização."
                                                  if then else ""))
                    then, self._pob_then = getattr(self, "_pob_then", None), None
                    if then:
                        self.root.after(100, lambda: then(ok))
                elif kind == "scandone":
                    self._scan_ended()
                    save_config(self.cfg)
                    self.render_scan()
                    self._scan_summary(msg[1] if len(msg) > 1 else [], msg[2] if len(msg) > 2 else 0)
                elif kind == "copycheck":
                    tok, shot = msg[1], msg[2]
                    self.root.after(600, lambda t=tok, sh=shot: self._after_copy(t, sh))
                elif kind == "ocritem":
                    self.handle_item(msg[1])
                elif kind == "copyfail":
                    self._copy_failed()
                elif kind == "open":
                    webbrowser.open(msg[1])
                elif kind == "priced":
                    _, item, value, text, url = msg
                    ev = self._evaluate(item)
                    evaluator.decide(ev, value, self.cfg)
                    if self.overlay.current_raw == item.raw and self.overlay.win is not None:
                        self.overlay.show(ev, text, url, keep_pos=True)
                    self._show_last(ev, text)
                    if getattr(self, "session_tab", None) is not None:
                        self.session_tab.note_item(item, value)
        except queue.Empty:
            pass
        self.root.after(100, self._pump)

    def run(self):
        self.root.mainloop()


def _setup_crash_log():
    """Sem console (pythonw) os erros sumiriam: grava tudo em cache/erros.txt e cache/queda.txt."""
    import faulthandler
    (HERE / "cache").mkdir(exist_ok=True)
    errf = open(HERE / "cache" / "erros.txt", "a", encoding="utf-8", buffering=1)
    if sys.stderr is None or not sys.stderr.isatty():
        sys.stderr = errf
    if sys.stdout is None:
        sys.stdout = errf
    errf.write(f"\n===== programa aberto {time.strftime('%d/%m %H:%M:%S')} =====\n")
    crash = open(HERE / "cache" / "queda.txt", "a", encoding="utf-8", buffering=1)
    crash.write(f"\n===== {time.strftime('%d/%m %H:%M:%S')} =====\n")
    faulthandler.enable(crash, all_threads=True)       # falhas graves (que derrubam o processo)

    def hook(exc_type, exc, tb):
        errf.write("Erro não tratado:\n" + "".join(traceback.format_exception(exc_type, exc, tb)))
    sys.excepthook = hook
    threading.excepthook = lambda a: hook(a.exc_type, a.exc_value, a.exc_traceback)
    return errf, crash


if __name__ == "__main__":
    if len(sys.argv) > 4 and sys.argv[1] == "--apply-update":   # .exe novo trocando a versão antiga
        updater.apply_main(sys.argv[2:])
        os._exit(0)
    if len(sys.argv) > 2 and sys.argv[1] == "--pob-worker":     # .exe rodando como processo do cálculo do PoB
        try:
            from pob_engine import worker
            worker.main(sys.argv[2])
        except BaseException:                 # nunca mostrar janela de erro: registra e sai (o programa avisa)
            import traceback
            try:
                (HERE / "cache").mkdir(exist_ok=True)
                with open(HERE / "cache" / "erros.txt", "a", encoding="utf-8") as f:
                    f.write("\n[cálculo do PoB]\n" + traceback.format_exc())
            except Exception:
                pass
        os._exit(0)
    if len(sys.argv) > 1 and sys.argv[1] == "--craft-worker":   # .exe rodando como processo do avaliador de craft
        try:
            craft_proc.main()
        except BaseException:
            try:
                with open(HERE / "cache" / "erros.txt", "a", encoding="utf-8") as f:
                    f.write("\n[avaliador de craft]\n" + traceback.format_exc())
            except Exception:
                pass
        os._exit(0)
    _logs = _setup_crash_log()
    try:
        # identidade própria na barra de tarefas (mostra o ícone do programa, não o do Python)
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("poe2.item.advisor")
    except Exception:
        pass
    try:
        # coordenadas em pixels reais (para o print da tela bater com a posição do mouse)
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
    app = App()
    app.root.report_callback_exception = lambda et, e, tb: sys.excepthook(et, e, tb)
    app.run()
    sys.stderr.write(f"programa fechado normalmente {time.strftime('%H:%M:%S')}\n")

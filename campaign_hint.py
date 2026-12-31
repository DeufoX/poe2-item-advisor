"""Aviso pequeno perto do minimapa com os bônus permanentes do mapa (campaign.py). Só aparece com o jogo na frente."""
import ctypes
import ctypes.wintypes
import time
import tkinter as tk

import campaign
import encounters
import layout
import theme
import ui
from theme import BG, BRONZE, CARD, FG, GOLD, MUTED

MAP_K = 0.28            # largura do minimapa (canto de cima à direita), em relação à altura da tela
MAX_RATIO = 2.4         # em tela mais larga que isso (32:9) o jogo desenha no meio, com faixas pretas dos lados
WRAP = 330
BOON_SECS = 20          # o lembrete da Expedição só fica no começo do mapa


def game_rect():
    """(esquerda, topo, direita, baixo) da imagem do jogo, sem as faixas pretas, se ele estiver na frente."""
    u = ctypes.windll.user32
    u.GetForegroundWindow.restype = ctypes.c_void_p
    hwnd = ctypes.c_void_p(u.GetForegroundWindow())
    buf = ctypes.create_unicode_buffer(256)
    u.GetWindowTextW(hwnd, buf, 256)
    if not buf.value.startswith("Path of Exile"):
        return None
    r, p = ctypes.wintypes.RECT(), ctypes.wintypes.POINT(0, 0)
    if not u.GetClientRect(hwnd, ctypes.byref(r)) or not u.ClientToScreen(hwnd, ctypes.byref(p)):
        return None
    bar = max(0, int(r.right - r.bottom * MAX_RATIO) // 2)
    return p.x + bar, p.y, p.x + r.right - bar, p.y + r.bottom


class CampaignHint:
    def __init__(self, app):
        self.app = app
        self.track = campaign.Tracker(app.cfg)
        self.win = None
        self.key = None                      # o que está desenhado
        self.closed = None                   # visita em que você fechou o aviso
        self.told = set()                    # Modo Remote Play: o que a janelinha já mostrou por mapa
        self.boons_off = False               # fechou o lembrete da Expedição: só volta ao reabrir o programa
        self.log = None
        app.root.after(2500, self._tick)

    def on_log(self, log):
        self.log = log
        self.track.feed(log, self.app.guide_cb.get())

    def _tick(self):
        try:
            self.refresh(game_rect())
        except Exception as e:                       # o aviso nunca derruba o programa
            print(f"[campanha] {type(e).__name__}: {e}")
        self.app.root.after(700, self._tick)

    def refresh(self, rect):
        """Mostra, redesenha ou esconde conforme o mapa, a build e o jogo estar na frente."""
        cur = self.log.current() if self.log else None
        if rect is None or cur is None or not self.app.cfg.get("campaign_hint", True):
            return self.hide()
        guide = self.app.guide_cb.get()
        stages = self.app.guides.get(guide, [])
        quests = next((s.quests for s in stages if s.quests), None)
        asc = next((s.ascendancy for s in stages if s.ascendancy), "")
        prof = self.app.profile
        boons = cur.kind in ("mapa", "endgame")
        if boons:
            title, hints = self.track.boon_hints(guide) if self._boon_time(cur) else ("", [])
        else:
            title, hints = self.track.hints(cur.code, guide, quests, asc, prof.defence if prof else "")
        if not hints or self.closed == cur.start:
            return self.hide()
        if self.app.cfg.get("remote_play") and not boons:
            told = (cur.code, tuple(h.id for h in hints))
            if told not in self.told and time.time() - cur.start >= 2:
                self.told.add(told)                  # uma vez por mapa: a janelinha tira o teclado do jogo
                return self.app.overlay.show_panel(self.panel(title, hints))
        key = (title, tuple(hints), rect)
        if self.win is None or key != self.key:
            self.key = key
            self._draw(title, hints, rect, cur)

    def panel(self, title, hints):
        """O aviso no formato da janelinha: no Steam Remote Play o do minimapa não é transmitido."""
        one = len(hints) == 1
        return encounters.Panel(
            title, " · ".join(h.gain for h in hints), "good",
            notes=[("info" if one else "", h.text if one else f"{h.gain}: {h.text}") for h in hints],
            actions=[("✔ Peguei" if one else f"✔ Peguei: {h.gain}", lambda rid=h.id: self._done(rid)) for h in hints],
            source="Aparece uma vez por mapa")

    def here(self):
        """Painel com o que há neste mapa da campanha; None se não há nada."""
        cur = self.log.current() if self.log else None
        if cur is None or cur.kind in ("mapa", "endgame"):
            return None
        guide = self.app.guide_cb.get()
        stages = self.app.guides.get(guide, [])
        title, hints = self.track.hints(cur.code, guide, next((s.quests for s in stages if s.quests), None),
                                        next((s.ascendancy for s in stages if s.ascendancy), ""),
                                        self.app.profile.defence if self.app.profile else "")
        return self.panel(title, hints) if hints else None

    def _boon_time(self, cur):
        """Começo de um mapa novo onde o Remnant de 10 runas pode sair (voltar pelo portal não conta)."""
        if self.boons_off or cur.level < campaign.BOON_LEVEL or time.time() - cur.start > BOON_SECS:
            return False
        return not any(v is not cur and (v.code, v.seed) == (cur.code, cur.seed) for v in self.log.visits)

    def hide(self):
        if self.win is not None:
            self.win.destroy()
            self.win = None

    def _close(self, cur):
        self.closed = cur.start
        self.boons_off = self.boons_off or cur.kind in ("mapa", "endgame")
        self.hide()

    def _done(self, rid):
        self.track.mark(self.app.guide_cb.get(), rid)
        self.key = None
        self.hide()                                  # o próximo _tick redesenha com o que sobrou

    def _draw(self, title, hints, rect, cur):
        self.hide()
        w = self.win = tk.Toplevel(self.app.root)
        w.withdraw()
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.attributes("-alpha", 0.92)
        frame = ui.ornate(w, layout.scale(self.app.root), 13)
        body = tk.Frame(frame, bg=BG, padx=4)
        body.pack()
        head = tk.Frame(body, bg=BG, cursor="fleur")
        head.pack(fill="x")
        lbl = tk.Label(head, text=title, bg=BG, fg=GOLD, font=theme.title_font(10), cursor="fleur")
        lbl.pack(side="left")
        x = tk.Label(head, text="✕", bg=BG, fg=MUTED, font=("Segoe UI", 9), cursor="hand2", padx=4)
        x.pack(side="right")
        x.bind("<Button-1>", lambda e: self._close(cur))
        for wd in (head, lbl):
            wd.bind("<ButtonPress-1>", self._drag_start)
            wd.bind("<B1-Motion>", self._drag_move)
            wd.bind("<ButtonRelease-1>", lambda e: self._drag_end(rect))
        for h in hints:
            box = tk.Frame(body, bg=CARD, padx=7, pady=4, highlightthickness=1,
                           highlightbackground=GOLD if h.must else BRONZE)
            box.pack(fill="x", pady=(4, 0))
            ok = tk.Label(box, text="✔ Peguei", bg=CARD, fg=theme.GOOD, font=("Segoe UI", 8, "bold"), cursor="hand2")
            ok.pack(side="right", anchor="n", padx=(8, 0))
            ok.bind("<Button-1>", lambda e, rid=h.id: self._done(rid))
            tk.Label(box, text=("★ " if h.must else "") + h.gain, bg=CARD, fg=theme.GOOD, justify="left",
                     font=("Segoe UI", 10, "bold"), wraplength=WRAP - 70).pack(anchor="w")
            tk.Label(box, text=h.text, bg=CARD, fg=FG, justify="left", font=("Segoe UI", 9),
                     wraplength=WRAP - 70).pack(anchor="w")
            if h.note:
                tk.Label(box, text=f"Escolha: {h.note}", bg=CARD, fg=MUTED, justify="left", font=("Segoe UI", 8),
                         wraplength=WRAP - 70).pack(anchor="w")
        w.update_idletasks()
        frame.draw()
        left, top, right, bottom = rect
        off = self.app.cfg.get("campaign_pos") or [int((bottom - top) * MAP_K), 10]    # da borda direita e do topo
        px = min(max(left, right - off[0] - w.winfo_reqwidth()), right - 40)
        py = min(max(top, top + off[1]), bottom - 40)
        w.geometry(f"+{px}+{py}")
        self._no_focus(w)
        w.deiconify()

    @staticmethod
    def _no_focus(w):
        """Clicar em "Peguei" não pode tirar o teclado do jogo (WS_EX_NOACTIVATE)."""
        u = ctypes.windll.user32
        hwnd = u.GetParent(w.winfo_id()) or w.winfo_id()
        u.SetWindowLongW(hwnd, -20, u.GetWindowLongW(hwnd, -20) | 0x08000000)

    def _drag_start(self, e):
        self._drag = (e.x_root - self.win.winfo_x(), e.y_root - self.win.winfo_y())

    def _drag_move(self, e):
        if self.win is not None:
            self.win.geometry(f"+{e.x_root - self._drag[0]}+{e.y_root - self._drag[1]}")

    def _drag_end(self, rect):
        if self.win is not None:
            self.app.cfg["campaign_pos"] = [rect[2] - self.win.winfo_x() - self.win.winfo_width(),
                                            self.win.winfo_y() - rect[1]]

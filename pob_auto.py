"""Atualiza o personagem no Path of Building clicando nos botões do próprio PoB.

Quem baixa o personagem é o PoB, com o login dele: este programa só faz os cliques que você faria
(Import/Export Build -> Passive Tree and Jewels -> Items and Skills -> Ctrl+S). O PoB desenha a própria
interface, então os botões são achados lendo a tela da janela dele com o OCR do Windows.
"""
import ctypes
import ctypes.wintypes as wt
import difflib
import os
import re
import subprocess
import time
from pathlib import Path

from PIL import Image, ImageGrab

import ocr

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
gdi32 = ctypes.windll.gdi32

SW_RESTORE, SW_MINIMIZE = 9, 6
from paths import DOCUMENTS as _DOCS
SETTINGS = _DOCS / "Path of Building (PoE2)" / "Settings.xml"
from paths import CACHE as _CACHE
DEBUG_IMG = _CACHE / "pob_auto_ultima_tela.png"


class PobAutoError(Exception):
    pass


# ------------------------------------------------------------------ achar / abrir o PoB
def pob_exe():
    try:
        import winreg
        for hive, base in ((winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
                           (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
                           (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall")):
            try:
                root = winreg.OpenKey(hive, base)
            except OSError:
                continue
            for i in range(winreg.QueryInfoKey(root)[0]):
                try:
                    k = winreg.OpenKey(root, winreg.EnumKey(root, i))
                    name = winreg.QueryValueEx(k, "DisplayName")[0]
                    if "Path of Building" in name and "PoE2" in name:
                        loc = Path(winreg.QueryValueEx(k, "InstallLocation")[0].strip('"'))
                        exes = sorted(loc.glob("Path of Building*.exe"))
                        if exes:
                            return exes[0]
                except OSError:
                    continue
    except Exception:
        pass
    p = Path(os.environ.get("APPDATA", "")) / "Path of Building Community (PoE2)" / "Path of Building-PoE2.exe"
    return p if p.exists() else None


def _exe_of(hwnd):
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = kernel32.OpenProcess(0x1000, False, pid.value)       # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        n = wt.DWORD(1024)
        kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n))
        return buf.value
    finally:
        kernel32.CloseHandle(h)


def _title(hwnd):
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def all_pob_windows():
    """Janelas principais de todos os PoB abertos: [(área, hwnd, título)]."""
    found = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            t = _title(hwnd)
            if "Path of Building" in t and "Path of Building" in Path(_exe_of(hwnd)).name:
                r = wt.RECT()
                user32.GetClientRect(hwnd, ctypes.byref(r))
                if (r.right >= 640 and r.bottom >= 400) or user32.IsIconic(hwnd):
                    found.append((r.right * r.bottom, hwnd, t))
        return True
    user32.EnumWindows(cb, 0)
    return found


def close_window(hwnd, wait=8.0):
    """Fecha como o X da janela. Retorna True se fechou (com algo sem salvar, o PoB pergunta e fica aberto)."""
    user32.PostMessageW(hwnd, 0x0010, 0, 0)          # WM_CLOSE
    end = time.time() + wait
    while time.time() < end:
        if not user32.IsWindow(hwnd):
            return True
        time.sleep(0.3)
    return not user32.IsWindow(hwnd)


def close_old_sessions(keep_hint="", log=print):
    """Com mais de um PoB aberto, fecha os outros e fica com o da build (pelo título) ou o maior."""
    wins = all_pob_windows()
    if len(wins) <= 1:
        return 0
    keep = next((w for w in wins if keep_hint and keep_hint.lower() in w[2].lower()), max(wins))
    closed = 0
    for w in wins:
        if w[1] != keep[1]:
            if close_window(w[1]):
                closed += 1
            else:
                log(f"Um PoB antigo ('{w[2]}') não fechou: deve ter algo sem salvar nele.")
    if closed:
        log(f"Fechei {closed} PoB antigo(s) que estava(m) aberto(s).")
    return closed


def find_pob_window():
    found = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            if "Path of Building" in buf.value and "Path of Building" in Path(_exe_of(hwnd)).name:
                r = wt.RECT()
                user32.GetClientRect(hwnd, ctypes.byref(r))
                if r.right >= 640 and r.bottom >= 400:          # ignora a janelinha de abertura
                    found.append((r.right * r.bottom, hwnd))
        return True
    user32.EnumWindows(cb, 0)
    return max(found)[1] if found else None


def set_last_build(build: Path):
    """Com o PoB fechado: faz ele abrir já nesta build (o PoB reabre a última build do Settings.xml).
    Só a parte <Mode> é trocada; o resto do arquivo (inclusive o login) fica como está."""
    if not SETTINGS.exists():
        return
    txt = SETTINGS.read_text(encoding="utf-8")
    want = str(build).replace("\\", "/")
    m = re.search(r"<Mode\b[^>]*>.*?</Mode>", txt, re.S)
    if m and want in m.group(0):
        return
    esc = want.replace("&", "&amp;").replace('"', "&quot;").replace("'", "&apos;")
    name = build.stem.replace("&", "&amp;").replace('"', "&quot;").replace("'", "&apos;")
    block = f'<Mode mode="BUILD">\n\t\t<Arg string="{esc}"/>\n\t\t<Arg string="{name}"/>\n\t</Mode>'
    if m:
        txt = txt[:m.start()] + block + txt[m.end():]
    else:
        return
    SETTINGS.write_text(txt, encoding="utf-8")


def _focus(hwnd):
    """Traz a janela pra frente. Retorna True se conseguiu."""
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
        time.sleep(0.3)
    if user32.GetForegroundWindow() == hwnd:
        return True
    fg = user32.GetForegroundWindow()
    me = kernel32.GetCurrentThreadId()
    other = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    target = user32.GetWindowThreadProcessId(hwnd, None)
    # truque do Alt + juntar a fila de entrada: o Windows só deixa trocar a janela da frente nessas condições
    user32.keybd_event(0x12, 0, 0, 0)
    user32.keybd_event(0x12, 0, 2, 0)
    for t in {other, target} - {me, 0}:
        user32.AttachThreadInput(me, t, True)
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        user32.SetActiveWindow(hwnd)
    finally:
        for t in {other, target} - {me, 0}:
            user32.AttachThreadInput(me, t, False)
    time.sleep(0.35)
    return user32.GetForegroundWindow() == hwnd


def _capture(hwnd):
    """Imagem da área da janela, mesmo que outra janela esteja por cima (PrintWindow)."""
    r = wt.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(r))
    w, h = r.right, r.bottom
    hdc = user32.GetDC(hwnd)
    mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    old = gdi32.SelectObject(mdc, bmp)
    try:
        ok = user32.PrintWindow(hwnd, mdc, 3)            # PW_CLIENTONLY | PW_RENDERFULLCONTENT

        class BIH(ctypes.Structure):
            _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                        ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                        ("x", wt.LONG), ("y", wt.LONG), ("c1", wt.DWORD), ("c2", wt.DWORD)]
        bi = BIH(ctypes.sizeof(BIH), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        buf = ctypes.create_string_buffer(w * h * 4)
        gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
        img = Image.frombuffer("RGB", (w, h), buf, "raw", "BGRX", 0, 1)
    finally:
        gdi32.SelectObject(mdc, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mdc)
        user32.ReleaseDC(hwnd, hdc)
    if not ok:
        img = ImageGrab.grab(bbox=_client_rect(hwnd), all_screens=True)
    return img


def _client_rect(hwnd):
    r = wt.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(r))
    pt = wt.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return pt.x, pt.y, pt.x + r.right, pt.y + r.bottom


# ------------------------------------------------------------------ ler a tela e clicar
def _norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


class Screen:
    def __init__(self, hwnd):
        self.hwnd = hwnd
        self.rect = _client_rect(hwnd)
        self.img = _capture(hwnd)
        self.words = ocr.read_words(self.img)
        self.text = " ".join(w.text for w in self.words)

    def has(self, phrase):
        return _norm(phrase) in _norm(self.text)

    def find(self, phrase, case=False, below=None, within=None):
        """Acha a frase em palavras seguidas da mesma linha. Retorna (x, y) na tela ou None."""
        target = phrase if case else _norm(phrase)
        lines = {}
        for w in self.words:
            lines.setdefault(w.line, []).append(w)
        best = None
        for ws in lines.values():
            for i in range(len(ws)):
                acc = ""
                for j in range(i, min(i + 6, len(ws))):
                    acc += ws[j].text if case else _norm(ws[j].text)
                    if case:
                        ok = re.sub(r"\W", "", acc) == re.sub(r"\W", "", target)
                    else:
                        ok = acc == target or (len(target) > 6 and
                                               difflib.SequenceMatcher(None, acc, target).ratio() >= 0.88)
                    if ok:
                        x1, y1 = ws[i].x, min(w.y for w in ws[i:j + 1])
                        x2 = ws[j].x + ws[j].w
                        y2 = max(w.y + w.h for w in ws[i:j + 1])
                        cy = (y1 + y2) / 2
                        if below is not None and (cy <= below or (within and cy > below + within)):
                            continue
                        if best is None or (below is not None and cy < best[1]):
                            best = ((x1 + x2) / 2, cy)
        if best is None:
            return None
        return self.rect[0] + best[0], self.rect[1] + best[1]

    def y_of(self, phrase):
        p = self.find(phrase)
        return None if p is None else p[1] - self.rect[1]


_CUR_HWND = {"h": None}


def _click(x, y):
    h = _CUR_HWND["h"]
    if h and not _focus(h):
        raise PobAutoError("o Windows não deixou trazer o PoB pra frente para clicar. Clique na janela do PoB "
                           "uma vez e tente de novo.")
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.08)
    user32.mouse_event(0x0002, 0, 0, 0, 0)   # left down
    time.sleep(0.05)
    user32.mouse_event(0x0004, 0, 0, 0, 0)   # left up
    time.sleep(0.25)


def _need(pos, what):
    if pos is None:
        raise PobAutoError(f"não achei '{what}' na tela do PoB.")
    return pos


def _enter():
    h = _CUR_HWND["h"]
    if h and not _focus(h):
        raise PobAutoError("o Windows não deixou trazer o PoB pra frente. Clique na janela do PoB e tente de novo.")
    user32.keybd_event(0x0D, 0, 0, 0)
    time.sleep(0.05)
    user32.keybd_event(0x0D, 0, 2, 0)
    time.sleep(0.3)


def _ctrl_s():
    h = _CUR_HWND["h"]
    if h:
        _focus(h)
    user32.keybd_event(0x11, 0, 0, 0)
    user32.keybd_event(0x53, 0, 0, 0)
    time.sleep(0.05)
    user32.keybd_event(0x53, 0, 2, 0)
    user32.keybd_event(0x11, 0, 2, 0)


def _wait(hwnd, cond, timeout, every=0.8):
    end = time.time() + timeout
    sc = None
    while time.time() < end:
        hwnd = find_pob_window() or hwnd
        _CUR_HWND["h"] = hwnd
        sc = Screen(hwnd)
        r = cond(sc)
        if r:
            return sc, r
        time.sleep(every)
    return sc, None


ERRORS = {
    "Requests are being sent too fast": "o site da GGG pediu pra esperar um pouco (muitas consultas). Tente de novo em 1 minuto.",
    "Account profile is private": "o perfil da conta está privado.",
    "Error retrieving character list": "o PoB não conseguiu baixar a lista de personagens. Tente de novo.",
    "Error importing character data": "o PoB não conseguiu baixar o personagem. Tente de novo.",
    "Failed to retrieve character data": "o PoB não conseguiu baixar o personagem. Tente de novo.",
    "Sign-in is required": "o PoB pediu login de novo.",
}


def _error_in(sc):
    for k, msg in ERRORS.items():
        if sc.has(k):
            return msg
    return None


# ------------------------------------------------------------------ o fluxo
_LVL = r"\b[lI1|][vV][lI1|]\s*\d+"     # "lvl 27" (o OCR às vezes lê "Ivl"/"IvI")


def _lines(sc):
    out = {}
    for w in sc.words:
        out.setdefault(w.line, []).append(w)
    return out


def _char_line(sc):
    """A linha do personagem escolhido ("Nome: lvl 50 Duelist ..."): (texto, palavras)."""
    for ln, ws in sorted(_lines(sc).items(), key=lambda kv: min(w.y for w in kv[1])):
        t = " ".join(w.text for w in ws)
        if re.search(_LVL, t, re.I):
            return t, ws
    return "", []


def _is_class(text, terms):
    t = _norm(text)
    return any(c and _norm(c) in t for c in terms)


def _pick_character(hwnd, words, terms):
    """Abre a lista de personagens do PoB e clica no primeiro da classe pedida. Retorna a tela nova ou None."""
    if not words:
        return None
    rect = _client_rect(hwnd)
    y0 = sum(w.y + w.h / 2 for w in words) / len(words)
    x0 = (min(w.x for w in words) + max(w.x + w.w for w in words)) / 2
    _click(rect[0] + x0, rect[1] + y0)                       # abre a lista
    time.sleep(0.8)
    sc = Screen(hwnd)
    for ws in sorted(_lines(sc).values(), key=lambda ws: min(w.y for w in ws)):
        t = " ".join(w.text for w in ws)
        cy = sum(w.y + w.h / 2 for w in ws) / len(ws)
        if abs(cy - y0) < 6 or not re.search(_LVL, t, re.I) or not _is_class(t, terms):
            continue
        cx = (min(w.x for w in ws) + max(w.x + w.w for w in ws)) / 2
        _click(rect[0] + cx, rect[1] + cy)
        time.sleep(0.8)
        return Screen(hwnd)
    user32.keybd_event(0x1B, 0, 0, 0)                        # Esc: fecha a lista sem escolher
    user32.keybd_event(0x1B, 0, 2, 0)
    time.sleep(0.4)
    return Screen(hwnd)


def update_character(build: Path, expect_class=(), log=print, back_hwnd=None, close_after=True):
    """Abre o PoB nesta build, importa árvore + itens do personagem e salva. Lança PobAutoError se travar."""
    build = Path(build)
    mtime0 = build.stat().st_mtime if build.exists() else 0
    cur = user32.GetCursorPos
    old = wt.POINT()
    cur(ctypes.byref(old))
    sc = None
    try:
        close_old_sessions(build.stem, log)
        hwnd = find_pob_window()
        if hwnd is not None and " - " in _title(hwnd) and build.stem.lower() not in _title(hwnd).lower():
            # PoB aberto em OUTRA build (ex.: Duelist e agora é a Sorceress): fecha e reabre na certa
            log(f"O PoB está aberto em outra build; reabrindo em '{build.stem}'…")
            if not close_window(hwnd):
                raise PobAutoError("o PoB está aberto em outra build e tem algo sem salvar. Salve ou feche o PoB "
                                   "e clique Atualizar de novo.")
            time.sleep(1.0)
            hwnd = None
        if hwnd is None:
            exe = pob_exe()
            if exe is None:
                raise PobAutoError("não achei o Path of Building (PoE2) instalado.")
            set_last_build(build)
            log("Abrindo o Path of Building…")
            subprocess.Popen([str(exe)], cwd=str(exe.parent))
            end = time.time() + 60
            while hwnd is None and time.time() < end:
                time.sleep(0.5)
                hwnd = find_pob_window()
            if hwnd is None:
                raise PobAutoError("o Path of Building não abriu.")
            time.sleep(1.5)
        _focus(hwnd)

        # 1) tela da build aberta (com o botão Import/Export Build)
        log("Esperando o PoB carregar a build…")

        def build_open(s):
            if s.has("Character import status") or s.has("Character Import"):
                return "aberta"                           # já está na tela de importação
            return s.find("Import/Export Build")
        sc, pos = _wait(hwnd, build_open, 60)
        if not pos:
            if sc is not None and sc.has(build.stem) and (sc.has("Open") or sc.has("New")):
                p = sc.find(build.stem)
                if p:                                    # está na lista de builds: abre a build
                    _click(*p)
                    _click(*p)
                    sc, pos = _wait(hwnd, lambda s: s.find("Import/Export Build"), 30)
            if not pos:
                raise PobAutoError("não achei o botão 'Import/Export Build' no PoB.")
        if not sc.has(build.stem):
            log(f"Aviso: não vi o nome '{build.stem}' na tela do PoB; confira se é a build certa.")
        if pos != "aberta":
            _click(*pos)

        # 2) login / lista de personagens
        log("Abrindo a importação de personagem…")

        def ready(s):
            if _error_in(s):
                return "erro"
            if s.find("Items and Skills") and s.has("Choose character") and not s.has("Retrieving character list"):
                return "select"
            if s.find("Start", case=True) and s.has("To start importing"):
                return "start"
            return None
        sc, st = _wait(hwnd, ready, 15)
        if st is None and sc is not None and sc.has("Authorize with Path of Exile"):
            raise PobAutoError("o login do PoB venceu. No PoB, clique em 'Authorize with Path of Exile', faça o login "
                               "no navegador e depois clique Atualizar de novo.")
        if st == "start":
            _click(*_need(sc.find("Start", case=True), "Start"))
            log("Baixando a lista de personagens…")
            sc, st = _wait(hwnd, ready, 30)
        if st == "erro":
            raise PobAutoError(_error_in(sc))
        if st != "select":
            raise PobAutoError("a lista de personagens do PoB não apareceu.")

        # confere se o personagem escolhido no PoB é da classe certa; se não for, escolhe na lista
        if expect_class:
            line, words = _char_line(sc)
            if line and not _is_class(line, expect_class):
                log("Escolhendo o personagem da classe certa na lista do PoB…")
                sc = _pick_character(hwnd, words, expect_class) or sc
                line, _ = _char_line(sc)
                if line and not _is_class(line, expect_class):
                    raise PobAutoError(f"o PoB está com outro personagem selecionado ({line.strip()}) e não achei um "
                                       f"de {'/'.join(expect_class[:2])} na lista. Escolha o personagem certo na "
                                       f"lista do PoB uma vez e clique Atualizar de novo.")

        # 3) árvore de passivas (pede confirmação se já tem árvore)
        log("Importando a árvore de passivas…")
        stale = {"v": sc.has("Passive tree and jewels successfully imported")}   # mensagem de uma importação antiga
        if sc.has("will overwrite your current tree"):
            _enter()                                   # confirmação que já estava aberta
            stale["v"] = False
        else:
            _click(*_need(sc.find("Passive Tree and Jewels"), "Passive Tree and Jewels"))

        def tree_done(s):
            if _error_in(s):
                return "erro"
            if s.has("Retrieving character data"):
                stale["v"] = False
            if s.has("Passive tree and jewels successfully imported") and not stale["v"]:
                return "ok"
            if s.has("will overwrite your current tree"):
                return "confirm"                      # janelinha de confirmação: Enter = Import
            return None
        sc, st = _wait(hwnd, tree_done, 30)
        if st == "confirm":
            _enter()
            stale["v"] = False
            sc, st = _wait(hwnd, lambda s: "erro" if _error_in(s) else
                           ("ok" if s.has("Passive tree and jewels successfully imported") else None), 30)
        if st == "erro":
            raise PobAutoError(_error_in(sc))
        if st != "ok":
            raise PobAutoError("a importação da árvore não terminou.")

        # 4) itens e gemas
        log("Importando itens e gemas…")
        sc2 = Screen(hwnd)
        _click(*_need(sc2.find("Items and Skills") or sc.find("Items and Skills"), "Items and Skills"))
        sc, st = _wait(hwnd, lambda s: "erro" if _error_in(s) else
                       ("ok" if (s.has("Items and skills successfully imported")
                                 or s.has("Items and skills imported, but")) else None), 40)
        if st == "erro":
            raise PobAutoError(_error_in(sc))
        if st != "ok":
            raise PobAutoError("a importação dos itens não terminou.")

        # 5) salvar
        log("Salvando a build no PoB…")
        _ctrl_s()
        end = time.time() + 10
        while time.time() < end and (not build.exists() or build.stat().st_mtime == mtime0):
            time.sleep(0.3)
        if build.stat().st_mtime == mtime0:
            _focus(hwnd)
            _ctrl_s()
            time.sleep(2)
            if build.stat().st_mtime == mtime0:
                raise PobAutoError("o PoB importou mas não salvou o arquivo (Ctrl+S). Salve no PoB.")
        hwnd = _CUR_HWND["h"] or hwnd
        if close_after:
            if close_window(hwnd):
                log("PoB fechado.")
            else:
                user32.ShowWindow(hwnd, SW_MINIMIZE)
        else:
            user32.ShowWindow(hwnd, SW_MINIMIZE)
        return True
    except PobAutoError:
        if sc is not None:
            try:
                DEBUG_IMG.parent.mkdir(exist_ok=True)
                sc.img.save(DEBUG_IMG)
            except Exception:
                pass
        raise
    finally:
        user32.SetCursorPos(old.x, old.y)
        if back_hwnd:
            try:
                _focus(back_hwnd)
            except Exception:
                pass

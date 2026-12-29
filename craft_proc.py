"""Roda o avaliador de craft (craft_coach) num processo separado, com prioridade abaixo do normal.

A conta é pesada. Dentro do programa ela segurava o Python, e o mouse e a tela do PC engasgavam junto.
O programa manda o item e responde às perguntas do outro processo (PoB, preços, "ainda é esse item?").
As mensagens são objetos do pickle nos canais stdin/stdout, só entre os nossos dois processos.
"""
import os
import pickle
import subprocess
import sys
import threading
import traceback

import craft
import craft_coach
import pob_calc
from paths import CACHE, FROZEN, RES

LOW = 0x08000000 | 0x00004000          # sem janela + prioridade abaixo do normal (o jogo vem primeiro)


class Dead(Exception):
    """O processo do craft não abriu ou fechou no meio."""


class CraftProc:
    """Lado do programa."""

    def __init__(self):
        self.proc, self.lock, self.closed = None, threading.Lock(), False

    def _start(self):
        if self.proc and self.proc.poll() is None:
            return
        cmd = [sys.executable, "--craft-worker"]
        if not FROZEN:
            exe = sys.executable
            if exe.lower().endswith("pythonw.exe"):
                exe = exe[:-len("pythonw.exe")] + "python.exe"
            cmd = [exe, "-c", "import craft_proc; craft_proc.main()"]
        CACHE.mkdir(exist_ok=True)
        with open(CACHE / "craft_log.txt", "w", encoding="utf-8") as log:
            self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log,
                                         cwd=None if FROZEN else str(RES), creationflags=LOW)

    def warm(self):
        """Deixa o processo aberto, para a primeira conta não esperar por ele."""
        with self.lock:
            try:
                if not self.closed:
                    self._start()
            except OSError:
                pass                       # advise() tenta de novo

    def _send(self, msg):
        pickle.dump(msg, self.proc.stdin, -1)
        self.proc.stdin.flush()

    def advise(self, item, profile, gear, calc, check=lambda: None):
        """Como craft_coach.advise, mas a conta roda no outro processo."""
        with self.lock:                    # uma conta por vez: a antiga larga sozinha quando você copia outro item
            check()
            try:
                return self._advise(item, profile, gear, calc, check)
            except (Dead, OSError, EOFError, pickle.PickleError):
                self._kill()
                if self.closed:
                    raise craft_coach.Stale
                traceback.print_exc()
        return craft_coach.advise(item, profile, gear, calc, check)      # sem o processo: faz a conta aqui mesmo

    def _advise(self, item, profile, gear, calc, check):
        self._start()
        self._send((item, profile, gear, calc.loaded, calc.info, pob_calc.FOCUS))
        stale = None
        while True:
            try:
                kind, data = pickle.load(self.proc.stdout)
            except EOFError:
                raise Dead("o processo do craft fechou")
            if kind == "done":
                return data
            if kind == "stale":
                raise stale or craft_coach.Stale()
            if kind == "error":
                raise RuntimeError(data)
            try:
                if kind == "check":
                    check()
                    out = (True, None)
                elif kind == "price":
                    out = (True, craft_coach.price(data))
                else:
                    out = (True, getattr(calc, data[0])(*data[1], **data[2]))
            except craft_coach.Stale as e:
                stale, out = e, (None, None)
            except Exception as e:
                out = (False, str(e))
            self._send(out)

    def _kill(self):
        p, self.proc = self.proc, None
        try:
            if p and p.poll() is None:
                p.kill()
        except Exception:
            pass

    def stop(self):
        self.closed = True
        self._kill()


# ---------------------------------------------------------------- lado do processo separado
class _Calc:
    """Faz de conta que é o PobCalc: as perguntas vão para o programa, que tem o PoB aberto."""

    def __init__(self, ask, loaded, info):
        self.ask, self.loaded, self.info = ask, loaded, info

    skill_for = pob_calc.PobCalc.skill_for

    def compare(self, *a, **k):
        return self.ask("calc", ("compare", a, k))

    def jewel_sockets(self, *a, **k):
        return self.ask("calc", ("jewel_sockets", a, k))

    def jewel_batch(self, *a, **k):
        return self.ask("calc", ("jewel_batch", a, k))


def _streams():
    """Canais em binário; o resto que alguém imprimir vai para o log, para não estragar as mensagens."""
    if sys.stdin is not None and sys.stdout is not None:
        i, o = sys.stdin.buffer, sys.stdout.buffer
    else:                                  # .exe sem console: o Python não liga os canais sozinho
        import ctypes
        import msvcrt
        k = ctypes.windll.kernel32
        k.GetStdHandle.restype = ctypes.c_void_p
        i, o = (os.fdopen(msvcrt.open_osfhandle(k.GetStdHandle(n), fl | os.O_BINARY), mode)
                for n, fl, mode in ((-10, os.O_RDONLY, "rb"), (-11, os.O_WRONLY, "wb")))
    sys.stdout = sys.stderr if sys.stderr is not None else open(os.devnull, "w", encoding="utf-8")
    return i, o


def main():
    inp, out = _streams()

    def send(*msg):
        pickle.dump(msg, out, -1)
        out.flush()

    def ask(kind, data=None):
        send(kind, data)
        ok, res = pickle.load(inp)
        if ok is None:
            raise craft_coach.Stale
        if not ok:
            raise RuntimeError(res)
        return res

    while True:
        try:
            item, profile, gear, loaded, info, focus = pickle.load(inp)
        except EOFError:                   # o programa fechou
            return
        pob_calc.FOCUS = focus
        prices = {}

        def price(name):
            if name not in prices:
                prices[name] = ask("price", name)
            return prices[name]
        craft.PRICE = price
        try:
            send("done", craft_coach.advise(item, profile, gear, _Calc(ask, loaded, info), lambda: ask("check")))
        except craft_coach.Stale:
            send("stale", None)
        except (EOFError, OSError):
            return
        except Exception as e:
            traceback.print_exc()
            send("error", str(e) or type(e).__name__)

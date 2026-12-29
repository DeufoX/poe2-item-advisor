"""Cálculo do Path of Building para o item: 'equipar isso dá +X% de DPS, +Y de vida...'.

Roda o PoB sem janela num processo separado (pob_engine/worker.py) com a sua build do PoB carregada.
"""
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
POB_DIR = Path(os.environ.get("APPDATA", "")) / "Path of Building Community (PoE2)"

STAT_PT = {"dps": "DPS", "life": "Vida", "es": "Escudo de energia", "mana": "Mana", "ehp": "EHP",
           "fire": "Res. Fogo", "cold": "Res. Frio", "lightning": "Res. Raio", "chaos": "Res. Caos",
           "armour": "Armadura", "evasion": "Evasão", "spirit": "Espírito"}


class PobCalc:
    def __init__(self):
        self.proc = None
        self.lock = threading.Lock()
        self.loaded = None          # (arquivo, mtime)
        self.info = {}
        self.error = ""

    @property
    def available(self):
        return (POB_DIR / "lua51.dll").exists() and (POB_DIR / "Launch.lua").exists()

    def _start(self):
        if self.proc and self.proc.poll() is None:
            return
        from paths import FROZEN
        if FROZEN:                                    # .exe: o próprio programa vira o processo do PoB
            cmd = [sys.executable, "--pob-worker", str(POB_DIR)]
        else:
            exe = Path(sys.executable)
            if exe.name.lower() == "pythonw.exe":
                exe = exe.with_name("python.exe")
            cmd = [str(exe), "-u", str(HERE / "pob_engine" / "worker.py"), str(POB_DIR)]
        from paths import CACHE
        CACHE.mkdir(exist_ok=True)
        self._errlog = open(CACHE / "pob_calc_log.txt", "w", encoding="utf-8")
        self.proc = subprocess.Popen(cmd,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self._errlog,
                                     text=True, encoding="utf-8", errors="replace", cwd=str(POB_DIR),
                                     creationflags=0x08004000)       # sem janela, prioridade abaixo do normal
        first = self._read()
        if not first.get("ok"):
            raise RuntimeError(first.get("error", "o cálculo do PoB não iniciou"))
        self.loaded = None

    def _read(self):
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise RuntimeError("o processo do PoB fechou")
            i = line.find("@@")          # mensagens do PoB podem grudar antes da resposta na mesma linha
            if i >= 0:
                return json.loads(line[i + 2:])

    def _ask(self, req):
        self.proc.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()
        return self._read()

    def ensure(self, xml_path, skills=(), forced_skill="", penalty=None):
        """Garante o PoB carregado com essa build (recarrega se o arquivo mudou)."""
        xml_path = Path(xml_path)
        key = (str(xml_path), xml_path.stat().st_mtime, tuple(skills), forced_skill or "", penalty)
        with self.lock:
            try:
                self._start()
                if self.loaded != key:
                    r = self._ask({"cmd": "load", "xml_path": str(xml_path), "skills": list(skills),
                                   "skill": forced_skill or "", "penalty": penalty})
                    if not r.get("ok"):
                        raise RuntimeError(r.get("error"))
                    self.info, self.loaded, self.error = r, key, ""
                return self.info
            except Exception as e:
                self.error = str(e)
                self.stop()
                raise

    def skill_for(self, kind):
        """Grupo de gemas do guia que essa arma dispara ("ammo" ou "grenade"): o escolhido por você ou o de maior DPS."""
        lst = [s for s in (self.info or {}).get("skills") or [] if s.get("kind") == kind and s.get("guide")]
        main = (self.info or {}).get("skill")
        return max(lst, key=lambda s: (s["name"] == main, s.get("dps") or 0), default=None)

    def compare(self, raw, timeout=1.0, slot=None, skill=None):
        """Resultado do PoB para o item: {'base': stats, 'slots': [{'slot','replacing','stats'}]}.
        slot: compara só nesse slot do PoB ("Weapon 2", "Weapon 1 Swap"...), com o conjunto de armas dele.
        skill: número do grupo de gemas para medir (None = a habilidade principal)."""
        if not self.lock.acquire(timeout=timeout):
            return None                                   # o PoB está ocupado (carregando a build)
        try:
            if not self.loaded or not self.proc:
                return None
            r = self._ask({"cmd": "compare", "raw": raw, "slot": slot or "", "skill": skill})
        finally:
            self.lock.release()
        if not r.get("ok"):
            raise RuntimeError(r.get("error", "falhou"))
        return r

    def _query(self, req, timeout):
        """Pergunta ao PoB já carregado; None se ele estiver ocupado ou sem build."""
        if not self.lock.acquire(timeout=timeout):
            return None
        try:
            if not self.loaded or not self.proc:
                return None
            r = self._ask(req)
        finally:
            self.lock.release()
        if not r.get("ok"):
            raise RuntimeError(r.get("error", "falhou"))
        return r

    def jewel_sockets(self, timeout=30):
        """Espaços de joia do personagem (árvore e itens), com o que há em cada um. None: PoB sem build."""
        r = self._query({"cmd": "jewel_sockets"}, timeout)
        return None if r is None else list(r.get("sockets") or [])

    def jewel_mods(self, slot, timeout=30):
        """O que cada mod de joia muda no personagem: {'base': stats, 'mods': [...]}."""
        return self._query({"cmd": "jewel_mods", "slot": slot}, timeout)

    def compare_sockets(self, raw, slots, timeout=10):
        """Como compare(), mas nos espaços de joia pedidos."""
        return self._query({"cmd": "compare_sockets", "raw": raw, "slots": list(slots)}, timeout)

    def jewel_batch(self, slot, raws, timeout=30, size=10):
        """Várias joias, uma por vez, no mesmo espaço: {'base': stats, 'stats': [stats]}. Vai em lotes pequenos, para
        a tela conseguir usar o PoB no meio."""
        out = {"base": None, "stats": []}
        for i in range(0, len(raws), size):
            r = self._query({"cmd": "jewel_batch", "slot": slot, "raws": raws[i:i + size]}, timeout)
            if r is None:
                return None
            out["base"] = r["base"]
            out["stats"] += r["stats"]
        return out

    def stop(self):
        try:
            if self.proc and self.proc.poll() is None:
                self.proc.stdin.write('{"cmd": "quit"}\n')
                self.proc.stdin.flush()
                self.proc.wait(3)
        except Exception:
            try:
                self.proc.kill()
            except Exception:
                pass
        self.proc, self.loaded = None, None


# prioridade do scan/da nota: (ganho, perda) por parte da conta
FOCUS = "equilibrado"
FOCUS_NAMES = {"equilibrado": "Equilibrado", "sobrevivencia": "Sobrevivência", "dano": "Dano"}
_WEIGHTS = {
    #               dps          vida+escudo   resist.       EHP (vida, armadura, evasão, resist., bloqueio...)
    #                                                        velocidade de movimento
    "equilibrado":   ((1.0, 1.6), (0.5, 1.0), (0.3, 0.45), (0.0, 0.0), (0.4, 0.7)),
    "sobrevivencia": ((0.35, 0.8), (0.3, 0.6), (0.4, 0.5), (1.0, 1.3), (0.3, 0.6)),
    "dano":          ((1.0, 1.3), (0.25, 0.8), (0.15, 0.4), (0.0, 0.0), (0.4, 0.7)),
}


def gain(res, slot, focus=None):
    """Um número só para comparar o item com o que você usa: % de DPS, % de vida/escudo e resistências
    (só o que fica abaixo do teto conta) e velocidade de movimento; em "Sobrevivência" também o EHP do PoB.

    Perder pesa mais que ganhar: cair 10% de DPS não se paga com +30% de uma resistência
    (antes a resistência compensava tudo e item que tira dano aparecia como bom)."""
    if not slot:
        return 0.0
    w_dps, w_life, w_res, w_ehp, w_mov = _WEIGHTS.get(focus or FOCUS, _WEIGHTS["equilibrado"])
    b, n = slot.get("base") or res.get("base") or {}, slot["stats"]

    def pct(k):
        bv, nv = b.get(k) or 0, n.get(k) or 0
        return (nv / bv - 1) * 100 if bv else 0

    def weigh(v, w):
        return w[0] * v if v >= 0 else w[1] * v
    dps = weigh(pct("dps"), w_dps)
    # vida + escudo como um total só: 36 de escudo num personagem de vida seria "-100% de escudo"
    pool_b = (b.get("life") or 0) + (b.get("es") or 0)
    pool_n = (n.get("life") or 0) + (n.get("es") or 0)
    life = weigh((pool_n / pool_b - 1) * 100 if pool_b else 0, w_life)
    res_gain = 0.0
    for k in ("fire", "cold", "lightning", "chaos"):
        res_gain += weigh((n.get(k) or 0) - (b.get(k) or 0), w_res)
    ehp = weigh(pct("ehp"), w_ehp) if w_ehp != (0.0, 0.0) else 0.0
    return dps + life + res_gain + ehp + weigh(pct("movement"), w_mov)


def best_slot(res):
    """Slot onde o item rende mais (anéis: compara os dois)."""
    slots = res.get("slots") or []
    if not slots:
        return None
    return max(slots, key=lambda s: gain(res, s))


def deltas(res, slot=None):
    """Diferenças importantes: {'dps': (antes, depois, %), 'life': ..., ...}."""
    slot = slot or best_slot(res)
    if not slot:
        return {}
    b, n = slot.get("base") or res.get("base") or {}, slot["stats"]
    out = {}
    for k in ("dps", "movement", "life", "es", "ehp", "fire", "cold", "lightning", "chaos", "mana", "spirit",
              "armour", "evasion"):
        bv, nv = b.get(k), n.get(k)
        if bv is None or nv is None:
            continue
        if abs(nv - bv) < 0.5:
            continue
        pct = (nv / bv - 1) * 100 if bv else None
        out[k] = (bv, nv, pct)
    return out


def surround_text(four):
    """"boss sozinho +4%, cercado -14%", dos quatro DPS de um slot com mod "while Surrounded"; "" se dá no mesmo."""
    if not four or not four[0] or not four[2]:
        return ""
    boss, full = (four[1] / four[0] - 1) * 100, (four[3] / four[2] - 1) * 100
    return f"boss sozinho {boss:+.0f}%, cercado {full:+.0f}%" if abs(boss - full) >= 1 else ""


def summary(res, slot=None, fine=False):
    """Texto curto tipo 'DPS +18% · Vida +45 · Res. Raio +20'. fine: uma casa decimal no DPS (joia rende pouco)."""
    slot = slot or best_slot(res)
    d = deltas(res, slot)
    parts, both = [], surround_text((slot or {}).get("surround"))
    if both and "dps" not in d:
        parts.append(f"DPS +0% ({both})")
    for k, (bv, nv, pct) in d.items():
        if k == "dps":
            parts.append(f"DPS {pct:+.{int(fine)}f}%" + (f" ({both})" if both else "") if pct is not None else f"DPS {nv - bv:+.0f}")
        elif k == "movement":
            parts.append(f"Movimento {pct if pct is not None else nv - bv:+.0f}%")
        elif k in ("fire", "cold", "lightning", "chaos"):
            parts.append(f"{STAT_PT[k]} {nv - bv:+.0f}%")
        elif k in ("life", "es", "mana", "spirit"):
            parts.append(f"{STAT_PT[k]} {nv - bv:+.0f}")
        elif k == "ehp" and pct is not None and abs(pct) >= 1:
            parts.append(f"EHP {pct:+.0f}%")
    if FOCUS == "sobrevivencia":       # o EHP vem logo depois do DPS
        parts.sort(key=lambda p_: 0 if p_.startswith(("DPS", "EHP")) else 1)
    return " · ".join(parts[:6]) or "sem mudança"


def resists_from(stats):
    """Resistências totais (com o que passa do teto) a partir do cálculo do PoB."""
    out = {}
    for e in ("fire", "cold", "lightning", "chaos"):
        if stats.get(e) is not None:
            out[e] = float(stats[e]) + float(stats.get(e + "_over") or 0)
    return out

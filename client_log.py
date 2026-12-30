"""Leitura do log do jogo (Client.txt): áreas visitadas, mapas, mortes e nível do personagem.

Só leitura do arquivo que o próprio jogo escreve (como outras ferramentas permitidas fazem); nada é enviado ao jogo.
"""
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

_TS = r"^(\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2})"
RE_GEN = re.compile(_TS + r'.*Generating level (\d+) area "([^"]+)"(?: with seed (\d+))?')
RE_SCENE = re.compile(_TS + r".*\[SCENE\] Set Source \[([^\]]+)\]")
RE_LEVEL = re.compile(_TS + r".*\] : (\S+) \(([^)]+)\) is now level (\d+)")
RE_POINTS = re.compile(_TS + r".*\] : You have received 2 Weapon Set Passive Skill Points")
RE_SLAIN = re.compile(_TS + r".*\] : (\S+) has been slain")


def find_log(custom=""):
    """Acha o Client.txt: caminho escolhido, bibliotecas da Steam ou instalação da GGG."""
    if custom and Path(custom).is_file():
        return Path(custom)
    cands = []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            steam = Path(winreg.QueryValueEx(k, "SteamPath")[0])
        libs = [steam]
        vdf = steam / "steamapps" / "libraryfolders.vdf"
        if vdf.exists():
            libs += [Path(p.replace("\\\\", "\\")) for p in
                     re.findall(r'"path"\s+"([^"]+)"', vdf.read_text(encoding="utf-8", errors="ignore"))]
        cands += [lib / "steamapps" / "common" / "Path of Exile 2" / "logs" / "Client.txt" for lib in libs]
    except Exception:
        pass
    for pf in (os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
               os.environ.get("ProgramFiles", r"C:\Program Files")):
        cands.append(Path(pf) / "Grinding Gear Games" / "Path of Exile 2" / "logs" / "Client.txt")
    found = [c for c in cands if c.is_file()]
    return max(found, key=lambda p: p.stat().st_mtime) if found else None


def area_kind(code, level):
    c = code.lower()
    if c.startswith("hideout"):
        return "hideout"
    if "town" in c:
        return "cidade"
    if c.startswith("map"):
        return "mapa"
    if re.match(r"(c_)?g\d+_", c) or re.match(r"p\d+_", c):
        return "campanha"
    if level >= 65:
        return "endgame"
    return "outro"


def act_of(code):
    m = re.match(r"(?:c_)?g(\d+)_", code.lower())
    return int(m.group(1)) if m else None


def pretty_map(code):
    """'MapVaalCity' -> 'Vaal City'."""
    s = re.sub(r"^Map", "", code)
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s) or code


@dataclass
class Visit:
    code: str
    level: int
    seed: str
    start: float
    end: float = 0.0
    name: str = ""
    kind: str = ""


@dataclass
class Run:
    """Um mapa (ou área) do começo ao fim: soma o tempo dentro, mesmo saindo para o hideout e voltando."""
    code: str
    name: str
    level: int
    kind: str
    seed: str
    first: float
    inside: float = 0.0
    deaths: int = 0
    items: list = field(default_factory=list)      # (nome, valor ex)

    @property
    def value(self):
        return sum(v for _, v in self.items)


def _ts(s):
    return time.mktime(time.strptime(s, "%Y/%m/%d %H:%M:%S"))


class ClientLog:
    def __init__(self, custom_path=""):
        self.path = find_log(custom_path)
        self.pos = 0
        self.visits = []
        self.deaths = []           # timestamps
        self.points = []           # (quando, código do mapa) dos 2 pontos de passiva das missões
        self.level = None          # (personagem, classe, nível, quando)
        self.since = time.time()

    def start(self, since, backlog_bytes=12_000_000):
        """Começa a ler a partir de 'since' (lendo o fim do arquivo para recuperar a sessão)."""
        self.since = since
        self.visits, self.deaths, self.points = [], [], []
        if not self.path:
            return
        size = self.path.stat().st_size
        self.pos = max(0, size - backlog_bytes)
        self.poll(skip_partial=self.pos > 0)

    def poll(self, skip_partial=False):
        """Lê as linhas novas. Devolve True se algo mudou."""
        if not self.path:
            return False
        try:
            size = self.path.stat().st_size
            if size < self.pos:            # o jogo recriou o arquivo
                self.pos = 0
            if size == self.pos:
                return False
            with open(self.path, "rb") as f:
                f.seek(self.pos)
                data = f.read(size - self.pos)
            self.pos = size
        except OSError:
            return False
        lines = data.decode("utf-8", errors="ignore").splitlines()
        if skip_partial and lines:
            lines = lines[1:]
        changed = False
        for line in lines:
            if "Generating level" in line:
                m = RE_GEN.match(line)
                if m:
                    t = _ts(m.group(1))
                    if self.visits and not self.visits[-1].end:
                        self.visits[-1].end = t
                    lvl, code = int(m.group(2)), m.group(3)
                    if t >= self.since:
                        self.visits.append(Visit(code, lvl, m.group(4) or "", t, kind=area_kind(code, lvl)))
                        changed = True
            elif "[SCENE] Set Source" in line:
                m = RE_SCENE.match(line)
                if m and self.visits and m.group(2) != "(null)" and not self.visits[-1].name:
                    self.visits[-1].name = m.group(2)
            elif "is now level" in line:
                m = RE_LEVEL.match(line)
                if m:
                    self.level = (m.group(2), m.group(3), int(m.group(4)), _ts(m.group(1)))
                    changed = True
            elif "Weapon Set Passive Skill Points" in line:
                m = RE_POINTS.match(line)
                if m and self.visits and _ts(m.group(1)) >= self.since:
                    self.points.append((_ts(m.group(1)), self.visits[-1].code))
                    changed = True
            elif "has been slain" in line:
                m = RE_SLAIN.match(line)
                if m and _ts(m.group(1)) >= self.since:
                    self.deaths.append(_ts(m.group(1)))
                    changed = True
        return changed

    def current(self):
        return self.visits[-1] if self.visits else None

    def current_act(self):
        """Ato atual pela última área de campanha (None se estiver no endgame)."""
        for v in reversed(self.visits):
            a = act_of(v.code)
            if a:
                return a
            if v.kind in ("mapa", "endgame"):
                return None
        return None

    def runs(self, items=()):
        """Junta as visitas em 'runs' (mapa/área com a mesma seed) e distribui itens e mortes pelo tempo."""
        now = time.time()
        runs, by_key = [], {}
        spans = []           # (início, fim, run) só das partes dentro do mapa/área
        for v in self.visits:
            if v.kind in ("hideout", "cidade"):
                continue
            key = (v.code, v.seed)
            r = by_key.get(key)
            if r is None:
                name = pretty_map(v.code) if v.kind == "mapa" else (v.name or v.code)
                r = Run(v.code, name, v.level, v.kind, v.seed, v.start)
                by_key[key] = r
                runs.append(r)
            end = v.end or now
            r.inside += max(0.0, end - v.start)
            spans.append((v.start, end, r))
        for t in self.deaths:
            for a, b, r in spans:
                if a <= t <= b:
                    r.deaths += 1
                    break
        for t, name, value in items:
            # o item avaliado conta para a última área em que você esteve até aquele momento
            best = None
            for a, b, r in spans:
                if a <= t:
                    best = r
            if best is not None:
                best.items.append((name, value))
        return runs

    def totals(self):
        now = time.time()
        tot = {"hideout": 0.0, "cidade": 0.0, "mapa": 0.0, "campanha": 0.0, "endgame": 0.0, "outro": 0.0}
        for v in self.visits:
            tot[v.kind] = tot.get(v.kind, 0.0) + max(0.0, (v.end or now) - v.start)
        return tot


def last_area_change(custom="", tail_bytes=3_000_000):
    """Hora ("HH:MM") da última troca de área no log, ou None.
    O jogo só grava os itens no servidor (de onde o PoB importa) quando você troca de área."""
    path = find_log(custom)
    if path is None:
        return None
    last = None
    try:
        with open(path, "rb") as f:
            size = f.seek(0, 2)
            f.seek(max(0, size - tail_bytes))
            for raw in f:
                if b"Generating level" in raw:
                    m = RE_GEN.match(raw.decode("utf-8", "replace").rstrip())
                    if m:
                        last = m.group(1)
    except OSError:
        return None
    return last[11:16] if last else None


def last_character_of(terms, custom="", tail_bytes=40_000_000):
    """Nome do personagem mais recente (pelo log) cuja classe/ascendência está em terms.
    Ex.: terms=("Sorceress", "Stormweaver") -> "Renave_CW". None se não achar."""
    path = find_log(custom)
    if path is None:
        return None
    want = {t.lower() for t in terms if t}
    name = None
    try:
        with open(path, "rb") as f:
            size = f.seek(0, 2)
            f.seek(max(0, size - tail_bytes))
            for raw in f:
                if b"is now level" not in raw:
                    continue
                m = RE_LEVEL.match(raw.decode("utf-8", "replace").rstrip())
                if m and m.group(3).lower() in want:
                    name = m.group(2)
    except OSError:
        return None
    return name

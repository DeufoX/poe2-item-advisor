"""DPS da arma (dano por segundo do ataque básico da arma, sem árvore nem gemas).

- Item do trade / copiado do jogo: usa as propriedades que o jogo mostra (já com mods, qualidade e runas).
- Item vindo do PoB (sem essas propriedades): dano base do tipo de arma (dados do próprio PoB instalado)
  + mods locais + qualidade.
"""
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from paths import DATA as HERE
CACHE = HERE / "cache" / "weapon_bases.json"
POB_DATA = Path(os.environ.get("APPDATA", "")) / "Path of Building Community (PoE2)" / "Data" / "Bases"
WEAPON_FILES = ("sword", "axe", "mace", "dagger", "claw", "bow", "crossbow", "spear", "flail", "staff",
                "wand", "sceptre", "talisman")
ELEMENTS = ("fire", "cold", "lightning", "chaos")

_bases = None


def bases():
    """{nome da base: {pmin, pmax, crit, aps, req}} lido dos arquivos do PoB (guardado em cache)."""
    global _bases
    if _bases is not None:
        return _bases
    data = {}
    if POB_DATA.exists():
        for f in WEAPON_FILES:
            p = POB_DATA / f"{f}.lua"
            if not p.exists():
                continue
            txt = p.read_text(encoding="utf-8", errors="ignore")
            for block in re.split(r"\nitemBases\[", txt):
                name = re.search(r'name = "([^"]+)"', block)
                w = re.search(r"weapon = \{([^}]*)\}", block)
                if not (name and w):
                    continue
                vals = dict(re.findall(r"(\w+) = ([\d.]+)", w.group(1)))
                req = re.search(r"req = \{[^}]*level = (\d+)", block)
                data[name.group(1)] = {"pmin": float(vals.get("PhysicalMin", 0)), "pmax": float(vals.get("PhysicalMax", 0)),
                                       "crit": float(vals.get("CritChanceBase", 5)),
                                       "aps": float(vals.get("AttackRateBase", 1)),
                                       "req": int(req.group(1)) if req else None}
        if data:
            CACHE.parent.mkdir(exist_ok=True)
            CACHE.write_text(json.dumps(data, indent=0), encoding="utf-8")
    if not data and CACHE.exists():
        data = json.loads(CACHE.read_text(encoding="utf-8"))
    _bases = data
    return data


@dataclass
class Dps:
    phys: float
    ele: float          # fogo + frio + raio
    chaos: float
    aps: float
    crit: float
    source: str         # "jogo" (propriedades) ou "base+mods"

    @property
    def total(self):
        return self.phys + self.ele + self.chaos

    def short(self):
        parts = [f"{self.total:.0f} DPS"]
        if self.ele or self.chaos:
            parts.append(f"(físico {self.phys:.0f} + elemental {self.ele + self.chaos:.0f})")
        return " ".join(parts)


def _ranges_avg(text):
    return sum((float(a) + float(b)) / 2 for a, b in re.findall(r"(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)", text or ""))


def _num(text):
    m = re.search(r"(\d+(?:\.\d+)?)", text or "")
    return float(m.group(1)) if m else None


def from_properties(props: dict):
    phys = ele = chaos = 0.0
    aps = crit = None
    for k, v in props.items():
        kl = re.sub(r"[\[\]|]", " ", k).lower()
        if "attacks per second" in kl:
            aps = _num(v)
        elif "critical" in kl and "chance" in kl:
            crit = _num(v)
        elif kl.strip().endswith("damage"):
            if "physical" in kl:
                phys += _ranges_avg(v)
            elif "chaos" in kl:
                chaos += _ranges_avg(v)
            elif any(e in kl for e in ("elemental", "fire", "cold", "lightning")):
                ele += _ranges_avg(v)
    if not aps or not (phys or ele or chaos):
        return None
    return Dps(phys * aps, ele * aps, chaos * aps, aps, crit or 0, "jogo")


def from_base_and_mods(item):
    b = bases().get(item.base or "")
    if not b:
        return None
    add_phys = inc_phys = inc_as = add_crit = 0.0
    add = {e: 0.0 for e in ELEMENTS}
    for m in item.mods:
        k = (m.key or "").replace(" (local)", "")
        v = m.value or 0
        if k == "adds # to # physical damage":
            add_phys += v
        elif k == "#% increased physical damage":
            inc_phys += v
        elif k == "#% increased attack speed":
            inc_as += v
        elif k == "#% to critical hit chance":
            add_crit += v
        else:
            mm = re.fullmatch(r"adds # to # (fire|cold|lightning|chaos) damage", k)
            if mm:
                add[mm.group(1)] += v
    q = (item.quality or 0)
    phys = ((b["pmin"] + b["pmax"]) / 2 + add_phys) * (1 + (inc_phys + q) / 100)
    aps = b["aps"] * (1 + inc_as / 100)
    ele = add["fire"] + add["cold"] + add["lightning"]
    return Dps(phys * aps, ele * aps, add["chaos"] * aps, aps, b["crit"] + add_crit, "base+mods")


def weapon_dps(item):
    """DPS da arma ou None se não for arma (ou faltar dado)."""
    cls = (item.item_class or "").lower()
    weaponish = any(w in cls for w in ("sword", "axe", "mace", "dagger", "claw", "bow", "spear", "flail", "staff",
                                       "staves", "wand", "sceptre", "talisman", "quarterstav"))
    if not weaponish and (item.base or "") not in bases():
        return None
    return from_properties(item.properties or {}) or from_base_and_mods(item)


def compare(new, cur):
    """Texto curto: '+35% (148 → 200 DPS)'."""
    if not new:
        return ""
    if not cur or cur.total <= 0:
        return new.short()
    d = (new.total / cur.total - 1) * 100
    return f"{d:+.0f}% ({cur.total:.0f} → {new.total:.0f} DPS)"

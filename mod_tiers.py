"""Tier de cada mod pela base do item, com os dados de mods do Path of Building instalado.

Diz "2º melhor de 9 possíveis nesta base" sem depender de como o jogo numera os tiers.
Acha o tier pelo nome do afixo (cópia avançada, Ctrl+Alt+C) ou, sem ele, pelo valor do mod.
"""
import json
import os
import re
from pathlib import Path

from modtext import normalize

from paths import DATA as HERE
CACHE = HERE / "cache" / "mod_tiers.json"
POB_DATA = Path(os.environ.get("APPDATA", "")) / "Path of Building Community (PoE2)" / "Data"

_mods = None
_tags = None
_abyss = None
_LINE = re.compile(r'^\s*\["([^"]+)"\] = \{ type = "(Prefix|Suffix)", affix = "([^"]*)", (.*?), statOrder = .*?'
                   r'level = (\d+), group = "([^"]+)", weightKey = \{([^}]*)\}, weightVal = \{([^}]*)\}')


def _avg_text(t):
    """'+(10-19) to maximum Life' -> ('# to maximum life', 10, 19)."""
    m = re.search(r"\((-?[\d.]+)-(-?[\d.]+)\)", t)
    if m:
        lo, hi = float(m.group(1)), float(m.group(2))
    else:                                   # tier de valor fixo (ex.: "25% increased Movement Speed")
        n = re.search(r"-?\d+(?:\.\d+)?", t)
        lo = hi = float(n.group(0)) if n else None
    flat = re.sub(r"\((-?[\d.]+)-(-?[\d.]+)\)", lambda x: x.group(1), t)
    key, _ = normalize(flat)
    return key, lo, hi


def mods():
    global _mods
    if _mods is not None:
        return _mods
    data = []
    src = POB_DATA / "ModItem.lua"
    if src.exists():
        for line in src.read_text(encoding="utf-8", errors="ignore").splitlines():
            m = _LINE.match(line)
            if not m:
                continue
            texts = re.findall(r'"([^"]*)"', m.group(4))
            lines = [_avg_text(t) for t in texts]
            data.append({"id": m.group(1), "type": m.group(2).lower(), "affix": m.group(3), "texts": texts,
                         "keys": [k for k, _, _ in lines], "ranges": [(lo, hi) for _, lo, hi in lines],
                         "level": int(m.group(5)), "group": m.group(6),
                         "wk": re.findall(r'"([^"]+)"', m.group(7)),
                         "wv": [int(float(x)) for x in re.findall(r"-?[\d.]+", m.group(8))]})
        if data:
            CACHE.parent.mkdir(exist_ok=True)
            CACHE.write_text(json.dumps(data), encoding="utf-8")
    if not data and CACHE.exists():
        data = json.loads(CACHE.read_text(encoding="utf-8"))
    _mods = data
    return data


def abyss_mods():
    """Mods que só saem no Well of Souls (Ulaman, Amanamu, Kurgal), no mesmo formato de mods()."""
    global _abyss
    if _abyss is None:
        src, _abyss = POB_DATA / "ModVeiled.lua", []
        for line in src.read_text(encoding="utf-8", errors="ignore").splitlines() if src.exists() else []:
            m = _LINE.match(line)
            if m:
                texts = re.findall(r'"([^"]*)"', m.group(4))
                _abyss.append({"id": m.group(1), "type": m.group(2).lower(), "affix": m.group(3), "texts": texts,
                               "keys": [_avg_text(t)[0] for t in texts], "level": int(m.group(5)),
                               "group": m.group(6), "wk": re.findall(r'"([^"]+)"', m.group(7)),
                               "wv": [int(float(x)) for x in re.findall(r"-?[\d.]+", m.group(8))]})
    return _abyss


def base_tags(base):
    global _tags
    if _tags is None:
        _tags = {}
        bdir = POB_DATA / "Bases"
        if bdir.exists():
            for p in bdir.glob("*.lua"):
                txt = p.read_text(encoding="utf-8", errors="ignore")
                for block in re.split(r"\nitemBases\[", txt):
                    n = re.search(r'\bname = "([^"]+)"', block)
                    t = re.search(r"tags = \{([^}]*)\}", block)
                    if n and t:
                        _tags[n.group(1)] = set(re.findall(r"(\w+) = true", t.group(1)))
    return _tags.get(base or "", set())


def _weight(entry, tags):
    for k, v in zip(entry["wk"], entry["wv"]):
        if k in tags:
            return v
    return 0


def find_entry(mod, base):
    """O mod do PoB que corresponde a este mod do item (pelo nome do afixo ou pelo valor)."""
    tags = base_tags(base)
    key = (mod.key or "").replace(" (local)", "")
    cands = [e for e in mods() if key in [k.replace(" (local)", "") for k in e["keys"]]
             and (not mod.affix or mod.affix not in ("prefix", "suffix") or e["type"] == mod.affix)]
    if tags:
        cands = [e for e in cands if _weight(e, tags) > 0]
    if mod.affix_name:
        named = [e for e in cands if e["affix"].lower() == mod.affix_name.lower()]
        if named:
            return named[0]
    if mod.value is None:
        return None
    v = abs(mod.value)
    for e in cands:
        i = [k.replace(" (local)", "") for k in e["keys"]].index(key)
        lo, hi = e["ranges"][i]
        if lo is not None and min(abs(lo), abs(hi)) - 0.01 <= v <= max(abs(lo), abs(hi)) + 0.01:
            return e
    return None


def rank(mod, base, ilvl=None):
    """(posição, total, melhor_possível_no_ilvl) — posição 1 = melhor tier que essa base pode ter."""
    e = find_entry(mod, base)
    if not e:
        return None
    tags = base_tags(base)
    fam = [x for x in mods() if x["group"] == e["group"] and x["type"] == e["type"]
           and (not tags or _weight(x, tags) > 0)]
    levels = sorted({x["level"] for x in fam}, reverse=True)
    pos = levels.index(e["level"]) + 1
    best_here = None
    if ilvl:
        ok = [lv for lv in levels if lv <= ilvl]
        best_here = levels.index(ok[0]) + 1 if ok else None
    return pos, len(levels), best_here


def annotate(item):
    """Preenche mod.rank / mod.ranks nos mods explícitos do item."""
    for m in item.mods:
        if m.kind not in ("explicit", "fractured", "desecrated", "crafted"):
            continue
        try:
            r = rank(m, item.base, item.item_level)
        except Exception:
            r = None
        if r:
            m.rank, m.ranks = r[0], r[1]
            m.best_for_ilvl = r[2]
    return item

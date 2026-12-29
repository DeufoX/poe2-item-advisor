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
_jewels = None
_emotions = None
_limited = None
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


def is_jewel(base):
    return "jewel" in base_tags(base)


def jewel_mods():
    """Mods de joia, no mesmo formato de mods(). Nas Time-Lost o texto diz a que passivas do raio o mod se aplica."""
    global _jewels
    if _jewels is None:
        src, _jewels = POB_DATA / "ModJewel.lua", []
        for line in src.read_text(encoding="utf-8", errors="ignore").splitlines() if src.exists() else []:
            m = _LINE.match(line)
            if not m:
                continue
            texts = re.findall(r'"([^"]*)"', m.group(4))
            node = re.search(r"nodeType = (\d)", line)
            if node:
                full = re.findall(r'"([^"]*)"', line.partition("tradeHashes = ")[2])
                who = "Small" if node.group(1) == "1" else "Notable"
                texts = full if len(full) == len(texts) else [f"{who} Passive Skills in Radius also grant {t}" for t in texts]
            lines = [_avg_text(t) for t in texts]
            _jewels.append({"id": m.group(1), "hash": re.findall(r"\[(\d+)\] = \{", line.partition("tradeHashes = ")[2]), "type": m.group(2).lower(), "affix": m.group(3), "texts": texts,
                            "keys": [k for k, _, _ in lines], "ranges": [(lo, hi) for _, lo, hi in lines],
                            "level": int(m.group(5)), "group": m.group(6),
                            "wk": re.findall(r'"([^"]+)"', m.group(7)),
                            "wv": [int(float(x)) for x in re.findall(r"-?[\d.]+", m.group(8))]})
    return _jewels


def emotions(base):
    """[(nome, [mod possível])] das Liquid Emotions que funcionam nesta joia: tiram um mod ao acaso e garantem este."""
    global _emotions
    if _emotions is None:
        src, _emotions = POB_DATA / "LiquidEmotions.lua", []
        for line in src.read_text(encoding="utf-8", errors="ignore").splitlines() if src.exists() else []:
            m = re.search(r'name = "([^"]+)", radiusJewel = (true|false)', line)
            if m:
                _emotions.append((m.group(1), m.group(2) == "true",
                                  {c: re.findall(r'\["(?:Prefix|Suffix)"\] = "([^"]+)"', body)
                                   for c, body in re.findall(r'\["(Ruby|Emerald|Sapphire|Diamond)"\] = \{([^{}]*)\}', line)}))
    color, radius = (base or "").split()[-1:], "radius_jewel" in base_tags(base)
    by_id = {e["id"]: e for e in jewel_mods()}
    out = []
    for name, rad, table in _emotions:
        got = [by_id[i] for i in table.get(color[0] if color else "", []) if i in by_id]
        if rad == radius and got:
            out.append((name, got))
    return out


def limited_runes(lines):
    """Runas/soul cores com limite de 1 por personagem entre estas linhas de item: {nome}."""
    global _limited
    if _limited is None:
        src, one, free = POB_DATA / "ModRunes.lua", {}, set()
        for m in re.finditer(r'(?ms)^\t\["([^"]+)"\] = \{(.*?)^\t\},', src.read_text(encoding="utf-8", errors="ignore")
                             if src.exists() else ""):
            for body in re.findall(r'(?ms)^\t\t\["[^"]+"\] = \{(.*?)^\t\t\},', m.group(2)):
                texts = re.findall(r'^\t\t\t\t"([^"]+)",', body, re.M)
                if "limit = 1," in body:
                    one.update((t.lower(), m.group(1)) for t in texts)
                else:
                    free.update(t.lower() for t in texts)
        _limited = {t: n for t, n in one.items() if t not in free}
    clean = (re.sub(r"\{[^}]*\}|\(\w+\)\s*$", "", x).strip().lower() for x in lines)
    return {_limited[x] for x in clean if x in _limited}


def mods_for(base):
    return jewel_mods() if is_jewel(base) else mods()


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
    cands = [e for e in mods_for(base) if key in [k.replace(" (local)", "") for k in e["keys"]]
             and (not mod.affix or mod.affix not in ("prefix", "suffix") or e["type"] == mod.affix)]
    if tags and not is_jewel(base):        # emotion põe na joia mods que não saem sozinhos (peso 0)
        cands = [e for e in cands if _weight(e, tags) > 0]
    elif tags:
        cands = sorted(cands, key=lambda e: _weight(e, tags) <= 0)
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
    e = None if is_jewel(base) else find_entry(mod, base)      # mod de joia só tem um tier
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

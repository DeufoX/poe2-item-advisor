"""Potencial de craft: o item serve de base para craftar (ou vender para quem crafta)?

Olha a base (comparada com as outras do mesmo tipo, pelos dados do Path of Building instalado), o nível do
item (ilvl: quanto maior, mais fortes os mods que podem rolar), os mods bons que já tem, o espaço livre
para mods novos, qualidade e soquetes.
"""
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from paths import DATA as HERE
CACHE = HERE / "cache" / "all_bases.json"
POB_DATA = Path(os.environ.get("APPDATA", "")) / "Path of Building Community (PoE2)" / "Data" / "Bases"

# mods que quase todo mundo procura (valem dinheiro em qualquer build)
VALUABLE = [
    (r"# to maximum life", "Vida"),
    (r"#% to (fire|cold|lightning|chaos) resistance", "Resistência"),
    (r"#% to all elemental resistances", "Todas as resistências"),
    (r"#% increased movement speed", "Velocidade de movimento"),
    (r"# to level of all .*skills?", "+Nível de skills"),
    (r"#% increased physical damage", "% Dano físico"),
    (r"adds # to # (physical|fire|cold|lightning) damage( to attacks)?", "Dano adicionado"),
    (r"#% increased attack speed", "Velocidade de ataque"),
    (r"#% increased cast speed", "Velocidade de conjuração"),
    (r"#% (to|increased) critical (hit chance|damage bonus)", "Crítico"),
    (r"# to spirit", "Espírito"),
    (r"# to maximum energy shield", "Escudo de energia"),
    (r"#% increased (energy shield|armour|evasion rating|armour and evasion|armour and energy shield|"
     r"evasion and energy shield)", "Defesa %"),
    (r"#% increased spell damage", "Dano de feitiço"),
    (r"#% increased rarity of items found", "Raridade"),
    (r"#% to all attributes|# to all attributes", "Todos os atributos"),
]

_bases = None


def all_bases():
    """{nome: {type, sub, req}} de todos os arquivos de base do PoB (com cache)."""
    global _bases
    if _bases is not None:
        return _bases
    data = {}
    if POB_DATA.exists():
        for p in POB_DATA.glob("*.lua"):
            txt = p.read_text(encoding="utf-8", errors="ignore")
            for block in re.split(r"\nitemBases\[", txt):
                name = re.search(r'\bname = "([^"]+)"', block)
                typ = re.search(r'\btype = "([^"]+)"', block)
                if not (name and typ):
                    continue
                sub = re.search(r'\bsubType = "([^"]+)"', block)
                req = re.search(r"req = \{[^}]*level = (\d+)", block)
                imp = re.search(r'\bimplicit = "([^"]*)"', block)
                data[name.group(1)] = {"type": typ.group(1), "sub": sub.group(1) if sub else "",
                                       "req": int(req.group(1)) if req else 0,
                                       "imp": imp.group(1).replace("\\n", "\n") if imp else "",
                                       "hidden": "hidden = true" in block}
        if data:
            CACHE.parent.mkdir(exist_ok=True)
            CACHE.write_text(json.dumps(data), encoding="utf-8")
    if not data and CACHE.exists():
        data = json.loads(CACHE.read_text(encoding="utf-8"))
    _bases = data
    return data


def base_rank(base):
    """(posição, total, melhores) da base entre as do mesmo tipo/subtipo, pelo nível exigido."""
    b = all_bases().get(base or "")
    if not b:
        return None
    same = [(n, x["req"]) for n, x in all_bases().items()
            if x["type"] == b["type"] and x["sub"] == b["sub"] and not x.get("hidden")]
    same.sort(key=lambda t: -t[1])
    reqs = sorted({r for _, r in same}, reverse=True)
    pos = reqs.index(b["req"]) + 1 if b["req"] in reqs else len(reqs)
    return pos, len(reqs), [n for n, r in same if r == reqs[0]], b


def valuable_mods(item):
    out = []
    for m in item.mods:
        if m.kind not in ("explicit", "fractured", "desecrated", "crafted"):
            continue
        k = (m.key or "").replace(" (local)", "")
        for rx, label in VALUABLE:
            if re.fullmatch(rx, k):
                out.append((m, label))
                break
    return out


@dataclass
class Craft:
    score: int = 0
    reasons: list = field(default_factory=list)
    good_mods: list = field(default_factory=list)   # Mods que valem
    open_slots: int = 0
    worth_pricing: bool = False                     # vale buscar o preço da base no trade


def tier_txt(m):
    if getattr(m, "rank", None):
        return f"{m.rank}º de {m.ranks} tiers"
    return f"T{m.tier}" if m.tier else ""


def _mod_pts(m):
    """Quanto o mod procurado vale, pelo tier (1º = melhor possível nessa base)."""
    r = getattr(m, "rank", None)
    if r is None:
        return 8                      # sem saber o tier: valor médio
    if r <= 2:
        return 16
    if r <= 3:
        return 10
    if r <= 5:
        return 5
    return 1


def potential(item):
    import mod_tiers
    mod_tiers.annotate(item)
    c = Craft()
    if not item.is_equipment or item.rarity not in ("Normal", "Magic", "Rare"):
        return c
    if item.corrupted:
        c.reasons.append(("-", "Corrompido: não dá pra craftar mais nada nele."))
        return c
    if item.unidentified:
        c.reasons.append(("i", "Não identificado: identifique para ver os mods."))
        return c

    pts = 0
    ilvl = item.item_level or 0
    # nível do item: define quais mods podem rolar (82 é o máximo)
    if ilvl >= 82:
        pts += 40
        c.reasons.append(("+", f"Nível do item {ilvl}: pode rolar todos os mods mais fortes."))
    elif ilvl >= 75:
        pts += 32
        c.reasons.append(("+", f"Nível do item {ilvl}: rola quase todos os mods fortes (o máximo é 82)."))
    elif ilvl >= 65:
        pts += 20
        c.reasons.append(("i", f"Nível do item {ilvl}: bom para mapas iniciais; os melhores mods pedem 75+."))
    elif ilvl >= 45:
        pts += 8
        c.reasons.append(("i", f"Nível do item {ilvl}: só mods médios — base de campanha."))
    else:
        c.reasons.append(("-", f"Nível do item {ilvl or '?'}: baixo, só mods fracos podem rolar."))

    # base comparada com as outras do mesmo tipo
    br = base_rank(item.base)
    if br and br[3]["type"] in ("Ring", "Amulet", "Belt"):
        pts += 10                       # joias: o que muda entre bases é o implícito, não o nível
        c.reasons.append(("i", f"Base {item.base}: em {br[3]['type']} o valor depende do implícito, não do nível."))
    elif br:
        pos, total, best, b = br
        tipo = b["type"] + (f" ({b['sub']})" if b["sub"] else "")
        if pos == 1:
            pts += 25
            c.reasons.append(("+", f"Base {item.base}: a melhor de {tipo}."))
        elif pos <= 2:
            pts += 18
            c.reasons.append(("+", f"Base {item.base}: a 2ª melhor de {tipo} (a melhor: {best[0]})."))
        elif pos <= 4:
            pts += 8
            c.reasons.append(("i", f"Base {item.base}: {pos}ª de {total} em {tipo} (a melhor: {best[0]})."))
        else:
            c.reasons.append(("-", f"Base {item.base}: {pos}ª de {total} em {tipo} — base fraca para craft "
                                   f"(a melhor: {best[0]})."))

    # mods e espaço livre
    import craft_coach
    explicit = craft_coach.affixes(item)          # mod de duas linhas (físico + accuracy) conta como um
    if item.unrevealed:
        explicit.append(craft_coach.Affix(item.unrevealed.replace("?", ""), "?", []))    # ainda escondido, mas ocupa lugar
    c.good_mods = valuable_mods(item)
    maxm = {"Normal": 0, "Magic": 2, "Rare": 6}[item.rarity]
    c.open_slots = max(0, maxm - len(explicit))
    ng = len(c.good_mods)
    # prefixos/sufixos livres (a cópia avançada diz qual é qual)
    side = maxm // 2
    np_ = sum(1 for m in explicit if m.side == "prefix")
    ns_ = sum(1 for m in explicit if m.side == "suffix")
    free_txt = ""
    if item.rarity != "Normal" and np_ + ns_ == len(explicit) and explicit:
        free_txt = f" ({max(0, side - np_)} prefixo(s) e {max(0, side - ns_)} sufixo(s) livres)"
    gm_txt = ", ".join(f"{l}" + (f" [{tier_txt(m)}]" if tier_txt(m) else "") for m, l in c.good_mods)
    tier_pts = sum(_mod_pts(m) for m, _ in c.good_mods)
    top = [m for m, _ in c.good_mods if getattr(m, "rank", None) and m.rank <= 2]
    if item.rarity == "Normal":
        pts += 12
        c.reasons.append(("i", "Branco: base limpa (Transmutation → Augmentation → Regal → Exalted)."))
    elif item.rarity == "Magic":
        if ng:
            pts += tier_pts
            c.reasons.append(("+" if tier_pts >= 10 else "i",
                              f"Mágico com {ng} mod(s) procurado(s): {gm_txt} — dá pra Regal e continuar."))
        if c.open_slots:
            c.reasons.append(("i", f"{c.open_slots} espaço(s) livre(s) para Augmentation{free_txt}."))
    else:
        if ng and c.open_slots >= 1:
            pts += 4 + tier_pts
            c.reasons.append(("+" if tier_pts >= 20 else "i",
                              f"Raro com {ng} mod(s) procurado(s): {gm_txt}; {c.open_slots} espaço(s) livre(s) "
                              f"para Exalted{free_txt}."))
        elif ng:
            pts += tier_pts
            c.reasons.append(("+" if tier_pts >= 30 else "i", f"Raro com {ng} mod(s) procurado(s): {gm_txt}; "
                                                               f"sem espaço livre."))
        elif c.open_slots:
            c.reasons.append(("i", f"{c.open_slots} espaço(s) livre(s){free_txt}, mas nenhum mod procurado."))
    if top:
        c.reasons.append(("+", f"{len(top)} mod(s) procurado(s) no tier máximo ou quase — é isso que vale dinheiro."))
    if (item.quality or 0) >= 20:
        pts += 5
        c.reasons.append(("+", "Qualidade 20%."))
    if item.sockets:
        pts += 3 * item.sockets
        c.reasons.append(("i", f"{item.sockets} soquete(s)."))
    c.score = max(0, min(100, pts))
    c.worth_pricing = c.score >= 55
    if c.score >= 35:
        cost = finish_cost(item, len(explicit))
        if cost:
            c.reasons.append(("i", f"Completar o craft custa ≈ {cost[0]:.1f} ex em moedas ({cost[1]}, preço do "
                                   f"poe.ninja). Compare com o preço de itens prontos antes de gastar."))
    return c


# preço de uma moeda em Exalted (o programa liga isso no poe.ninja ao abrir)
PRICE = None


def finish_cost(item, n_explicit):
    """Custo aproximado (ex) de levar o item até raro com 6 mods: Transmutation/Augmentation/Regal/Exalted."""
    if PRICE is None:
        return None
    steps = []
    if item.rarity == "Normal":
        steps = [("Orb of Transmutation", 1), ("Orb of Augmentation", 1), ("Regal Orb", 1), ("Exalted Orb", 3)]
    elif item.rarity == "Magic":
        if n_explicit < 2:
            steps.append(("Orb of Augmentation", 1))
        steps += [("Regal Orb", 1), ("Exalted Orb", 3)]
    elif item.rarity == "Rare":
        free = max(0, 6 - n_explicit)
        if free:
            steps = [("Exalted Orb", free)]
    total, parts = 0.0, []
    for name, n in steps:
        v = PRICE(name)
        if v is None:
            return None
        total += v * n
        parts.append(f"{n}× {name.replace('Orb of ', '').replace(' Orb', '')}")
    return (total, " + ".join(parts)) if parts else None

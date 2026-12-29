"""Lê o texto que o PoE2 coloca na área de transferência (Ctrl+C / Ctrl+Alt+C sobre o item)."""
import re
from dataclasses import dataclass, field

from modtext import normalize, mod_suffix, clean_line

SEP = "--------"

# Item Class do jogo -> slot da build (inventory_id sem o número)
CLASS_TO_SLOT = {
    "Helmets": "Helm", "Body Armours": "BodyArmour", "Gloves": "Gloves", "Boots": "Boots",
    "Amulets": "Amulet", "Rings": "Ring", "Belts": "Belt",
    "Shields": "Offhand", "Foci": "Offhand", "Quivers": "Offhand", "Bucklers": "Offhand",
    "Life Flasks": "Flask", "Mana Flasks": "Flask", "Charms": "Charm",
    "Jewels": "Jewel",
}
WEAPON_CLASSES = {
    "Claws", "Daggers", "One Hand Swords", "One Hand Axes", "One Hand Maces", "Spears", "Flails",
    "Two Hand Swords", "Two Hand Axes", "Two Hand Maces", "Quarterstaves", "Talismans",
    "Bows", "Crossbows", "Wands", "Sceptres", "Staves", "Traps",
}
# Item Class -> categoria do site de trade
CLASS_TO_CATEGORY = {
    "Claws": "weapon.claw", "Daggers": "weapon.dagger", "One Hand Swords": "weapon.onesword",
    "One Hand Axes": "weapon.oneaxe", "One Hand Maces": "weapon.onemace", "Spears": "weapon.spear",
    "Flails": "weapon.flail", "Two Hand Swords": "weapon.twosword", "Two Hand Axes": "weapon.twoaxe",
    "Two Hand Maces": "weapon.twomace", "Quarterstaves": "weapon.warstaff", "Talismans": "weapon.talisman",
    "Bows": "weapon.bow", "Crossbows": "weapon.crossbow", "Wands": "weapon.wand",
    "Sceptres": "weapon.sceptre", "Staves": "weapon.staff", "Traps": "weapon.trap",
    "Helmets": "armour.helmet", "Body Armours": "armour.chest", "Gloves": "armour.gloves",
    "Boots": "armour.boots", "Quivers": "armour.quiver", "Shields": "armour.shield",
    "Foci": "armour.focus", "Bucklers": "armour.buckler",
    "Amulets": "accessory.amulet", "Belts": "accessory.belt", "Rings": "accessory.ring",
    "Jewels": "jewel", "Life Flasks": "flask.life", "Mana Flasks": "flask.mana", "Charms": "flask.charm",
}

# palavra-chave da base -> "família" de arma (para comparar com a arma da build)
WEAPON_FAMILIES = [
    ("quarterstaff", "quarterstaff"), ("quarterstaves", "quarterstaff"),
    ("crossbow", "crossbow"), ("cannon", "crossbow"), ("bow", "bow"),
    ("staff", "staff"), ("staves", "staff"),
    ("wand", "wand"), ("sceptre", "sceptre"), ("spear", "spear"), ("flail", "flail"),
    ("sword", "sword"), ("blade", "sword"), ("sabre", "sword"), ("axe", "axe"),
    ("mace", "mace"), ("hammer", "mace"), ("maul", "mace"), ("club", "mace"),
    ("dagger", "dagger"), ("claw", "claw"), ("talisman", "talisman"),
    ("focus", "focus"), ("foci", "focus"), ("shield", "shield"), ("buckler", "buckler"),
    ("quiver", "quiver"),
]


def weapon_family(text: str):
    t = text.lower()
    for kw, fam in WEAPON_FAMILIES:
        if kw in t:
            return fam
    return None


@dataclass
class Mod:
    text: str          # texto limpo
    key: str           # chave normalizada
    value: float | None
    kind: str          # explicit / implicit / rune / enchant / ...
    tier: int | None = None
    affix: str | None = None   # prefix / suffix
    affix_name: str | None = None   # nome do afixo na cópia avançada, ex.: "Hale"
    roll: tuple | None = None       # (mínimo, máximo) da faixa desse tier, ex.: (60, 79)
    rank: int | None = None         # 1 = o melhor tier possível nessa base (calculado com os dados do PoB)
    ranks: int | None = None        # quantos tiers existem nessa base


@dataclass
class Item:
    raw: str
    item_class: str = ""
    rarity: str = ""
    name: str = ""
    base: str = ""
    item_level: int | None = None
    req_level: int | None = None
    quality: int = 0
    sockets: int = 0
    rune_count: int = 0              # runas encaixadas (só vem no arquivo do PoB)
    stack: int = 1
    corrupted: bool = False
    unidentified: bool = False
    unrevealed: str | None = None    # osso usado e mod ainda escondido: prefix / suffix / ?
    mods: list = field(default_factory=list)
    properties: dict = field(default_factory=dict)

    @property
    def slot(self):
        if self.item_class in WEAPON_CLASSES:
            return "Weapon"
        return CLASS_TO_SLOT.get(self.item_class)

    @property
    def category(self):
        return CLASS_TO_CATEGORY.get(self.item_class)

    @property
    def is_equipment(self):
        return self.slot is not None

    @property
    def explicits(self):
        return [m for m in self.mods if m.kind == "explicit"]

    @property
    def display_name(self):
        if self.name and self.base and self.name != self.base:
            return f"{self.name} ({self.base})"
        return self.name or self.base


_PROP = re.compile(r"^([A-Za-z' ]+):\s*(.+)$")


def is_item_text(text: str) -> bool:
    return bool(text) and text.lstrip().startswith("Item Class:") and "Rarity:" in text


def parse(text: str, known_bases=None) -> Item:
    text = text.replace("\r\n", "\n").strip()
    item = Item(raw=text)
    sections = [[l.strip() for l in s.strip().split("\n") if l.strip()]
                for s in text.split(SEP)]
    sections = [s for s in sections if s]
    if not sections:
        return item

    # ---- cabeçalho ----
    head = sections[0]
    names = []
    for line in head:
        if line.startswith("Item Class:"):
            item.item_class = line.split(":", 1)[1].strip()
        elif line.startswith("Rarity:"):
            item.rarity = line.split(":", 1)[1].strip()
        else:
            names.append(line)
    if len(names) >= 2:
        item.name, item.base = names[0], names[1]
    elif names:
        item.name = names[0]
        item.base = _guess_base(names[0], item.rarity, known_bases)

    # ---- corpo ----
    pending_tier = None
    pending_affix = None
    pending_name = None
    pending_kind = None
    after_item_level = False
    for sec in sections[1:]:
        sec_has_mods = False
        pending_tier = pending_affix = pending_name = pending_kind = None
        for line in sec:
            low = line.lower()
            if line.startswith("{"):
                head_txt = re.sub(r'"[^"]*"', "", line)          # sem o nome do mod, que pode ter qualquer palavra
                a = (re.search(r"\b(Prefix|Suffix)\b", head_txt, re.I)
                     or re.search(r"\b(Implicit|Unique|Desecrated)\b", head_txt, re.I))
                k = re.search(r"\b(Implicit|Desecrated|Fractured|Crafted)\b", head_txt, re.I)
                pending_kind = k.group(1).lower() if k else None      # nem sempre a linha traz "(implicit)" no fim
                t = re.search(r"(?:Tier|Rank):\s*(\d+)", line, re.I)
                n = re.search(r'"([^"]+)"', line)
                pending_affix = a.group(1).lower() if a else None
                pending_tier = int(t.group(1)) if t else None
                pending_name = n.group(1) if n else None
                continue
            if low == "corrupted":
                item.corrupted = True
                continue
            if low == "unidentified":
                item.unidentified = True
                continue
            if low.startswith("item level:"):
                item.item_level = _int(line)
                after_item_level = True
                continue
            if low.startswith("requires:"):
                lvl = re.search(r"Level\s*(\d+)", line)
                if lvl:
                    item.req_level = int(lvl.group(1))
                continue
            if low.startswith("requirements:"):
                continue
            if low.startswith("stack size:"):
                m = re.search(r"([\d,.]+)\s*/", line)
                if m:
                    item.stack = int(m.group(1).replace(",", "").replace(".", ""))
                continue
            if low.startswith("sockets:"):
                item.sockets = line.count("S")
                continue
            if low.startswith(("note:", "place into an allocated")):      # preço / texto de ajuda das joias
                continue
            if _UNREVEALED.search(low):             # osso já usado, mod ainda escondido (Well of Souls)
                side = re.search(r"\b(prefix|suffix)\b", low)
                item.unrevealed = (side.group(1) if side else pending_affix if pending_affix in ("prefix", "suffix")
                                   else None) or item.unrevealed or "?"
                continue
            pm = _PROP.match(line)
            if pm and not after_item_level and not _looks_like_mod(line):
                k, v = pm.group(1).strip(), pm.group(2).strip()
                item.properties[k] = v
                if k.lower() == "quality":
                    item.quality = _int(v) or 0
                if k.lower() == "level" and item.req_level is None and "Requires" in sec[0]:
                    item.req_level = _int(v)
                continue
            if not after_item_level:
                # antes do "Item Level" só existem propriedades/requisitos
                continue
            suffix = mod_suffix(line)
            kind = suffix if suffix else pending_kind or "explicit"
            if kind == "unmet":
                kind = "explicit"
            key, value = normalize(line)
            rr = re.search(r"(-?\d+(?:\.\d+)?)\((-?\d+(?:\.\d+)?)-(-?\d+(?:\.\d+)?)\)", line)
            item.mods.append(Mod(text=clean_line(line), key=key, value=value, kind=kind,
                                 tier=pending_tier, affix=pending_affix, affix_name=pending_name,
                                 roll=(float(rr.group(2)), float(rr.group(3))) if rr else None))
            # mods duplos (um cabeçalho, duas linhas) ficam com o mesmo cabeçalho até o próximo "{"
            sec_has_mods = True
        _ = sec_has_mods

    if not item.is_equipment:
        item.unrevealed = None             # o texto do osso também fala do Well of Souls
    if item.unrevealed:                    # a linha do mod escondido vem embaralhada, sem número nenhum
        hid = [m for m in item.mods if m.kind == "desecrated" and m.value is None]
        if item.unrevealed == "?" and hid and hid[0].affix in ("prefix", "suffix"):
            item.unrevealed = hid[0].affix
        item.mods = [m for m in item.mods if m not in hid]

    # texto de "flavour" de únicos costuma vir por último e sem números; descarta linhas sem número
    # que parecem frase (só para únicos, para não poluir a análise)
    if item.rarity == "Unique":
        item.mods = [m for m in item.mods if m.value is not None or len(m.text.split()) <= 6]
    return item


# "Take this item to the Well of Souls to reveal the Desecrated Modifier", "Unrevealed ... Modifier"
_UNREVEALED = re.compile(r"well of souls|\bunrevealed\b|^desecrated( prefix| suffix)?( modifier)?( \(desecrated\))?$")


def _looks_like_mod(line: str) -> bool:
    return bool(re.search(r"\d", line)) and not re.match(r"^(Quality|Armour|Evasion Rating|Energy Shield|"
                                                       r"Physical Damage|Elemental Damage|Fire Damage|Cold Damage|"
                                                       r"Lightning Damage|Chaos Damage|Critical Hit Chance|"
                                                       r"Attacks per Second|Reload Time|Block chance|Spirit|"
                                                       r"Level|Str|Dex|Int|Lasts|Consumes|Currently has|"
                                                       r"Recovers|Charm Slots|Limited to|Radius|Weapon Range|"
                                                       r"Cost|Cast Time|Requires)\b", line)


def _int(s):
    m = re.search(r"-?\d+", s.replace(",", ""))
    return int(m.group(0)) if m else None


def _guess_base(name, rarity, known_bases):
    """Itens mágicos têm uma linha só: 'Prefixo Base of Sufixo'. Acha a base conhecida mais longa."""
    if rarity != "Magic":
        return name
    if not known_bases:                    # o trade não respondeu: as bases do PoB servem
        import craft
        known_bases = craft.all_bases()
    best = ""
    for b in known_bases:
        if b in name and len(b) > len(best):
            best = b
    return best or name


CATEGORY_TO_CLASS = {v: k for k, v in CLASS_TO_CATEGORY.items()}


def from_trade_json(j: dict, category: str | None = None) -> Item:
    """Converte um item que veio do site de trade (fetch) no mesmo formato do item copiado do jogo."""
    from modtext import strip_tags

    item = Item(raw=j.get("id", ""))
    item.rarity = j.get("rarity", "") or ""
    item.name = j.get("name", "") or j.get("typeLine", "")
    item.base = j.get("baseType", "") or j.get("typeLine", "")
    item.item_level = j.get("ilvl")
    item.item_class = CATEGORY_TO_CLASS.get(category or "", "")
    item.corrupted = bool(j.get("corrupted"))
    item.unidentified = not j.get("identified", True)
    for p in j.get("properties", []) or []:
        name = strip_tags(p.get("name", ""))
        vals = p.get("values") or []
        item.properties[name] = ", ".join(str(v[0]) for v in vals if v) if vals else ""
        if name.lower() == "quality":
            item.quality = _int(item.properties[name]) or 0
    for r in j.get("requirements", []) or []:
        if strip_tags(r.get("name", "")).lower() == "level" and r.get("values"):
            item.req_level = _int(r["values"][0][0])
    item.sockets = len(j.get("sockets") or [])
    groups = (("implicitMods", "implicit"), ("runeMods", "rune"), ("enchantMods", "enchant"),
              ("fracturedMods", "fractured"), ("desecratedMods", "desecrated"),
              ("explicitMods", "explicit"), ("craftedMods", "crafted"))
    for field_name, kind in groups:
        for m in j.get(field_name, []) or []:
            text = m.get("description", "") if isinstance(m, dict) else str(m)
            text = strip_tags(text)
            for line in text.split("\n"):
                if not line.strip():
                    continue
                key, value = normalize(line)
                item.mods.append(Mod(text=clean_line(line), key=key, value=value, kind=kind))
    return item


_KIND_SUFFIX = {"implicit": " (implicit)", "rune": " (rune)", "enchant": " (enchant)",
                "fractured": " (fractured)", "desecrated": " (desecrated)", "crafted": " (crafted)"}


def to_pob_text(item: "Item") -> str:
    """Texto do item no formato que o jogo copia (e o Path of Building entende)."""
    raw = item.raw or ""
    if raw.startswith("Item Class:") or raw.startswith("Rarity:"):
        return raw                                      # copiado do jogo: usa o original
    lines = []
    if item.item_class:
        lines.append(f"Item Class: {item.item_class}")
    rarity = (item.rarity or "Rare").title()
    lines.append(f"Rarity: {rarity}")
    if rarity in ("Rare", "Unique") and item.name and item.name != item.base:
        lines.append(item.name)
        lines.append(item.base)
    else:
        lines.append(item.name or item.base)
    lines.append("--------")
    if item.properties.get("Radius"):                      # Time-Lost: sem o raio o PoB não aplica nada
        lines += [f"Radius: {item.properties['Radius']}", "--------"]
    if item.quality:
        lines += [f"Quality: +{item.quality}% (augmented)", "--------"]
    if item.req_level:
        lines += [f"Requires: Level {item.req_level}", "--------"]
    if item.sockets:
        lines += ["Sockets: " + " ".join("S" * item.sockets), "--------"]
    if item.item_level:
        lines += [f"Item Level: {item.item_level}", "--------"]
    for m in item.mods:
        lines.append(m.text + _KIND_SUFFIX.get(m.kind, ""))
    if item.corrupted:
        lines += ["--------", "Corrupted"]
    return "\n".join(lines)

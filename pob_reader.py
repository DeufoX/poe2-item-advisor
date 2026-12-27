"""Lê o personagem importado no Path of Building (PoE2).

No PoB: Import/Export Build -> login na conta (login oficial da GGG) -> importa o personagem -> Salvar.
O arquivo .xml fica em Documentos\\Path of Building (PoE2)\\Builds. Daqui tiramos:
  - os itens equipados (com os mods exatos)
  - as resistências e a vida que o PoB calcula (já com passivas e penalidade de ato)
"""
import os
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

import item_parser
from item_parser import Item, Mod, weapon_family, CATEGORY_TO_CLASS
from modtext import normalize, clean_line

from paths import DOCUMENTS as _DOCS
POB_DIR = _DOCS / "Path of Building (PoE2)"   # Documentos de verdade (pode estar no OneDrive)

# slot do PoB -> (slot do programa, Item Class do jogo)
SLOT_MAP = {
    "Helmet": ("Helm", "Helmets"), "Body Armour": ("BodyArmour", "Body Armours"), "Gloves": ("Gloves", "Gloves"),
    "Boots": ("Boots", "Boots"), "Amulet": ("Amulet", "Amulets"), "Ring 1": ("Ring", "Rings"),
    "Ring 2": ("Ring", "Rings"), "Ring 3": ("Ring", "Rings"), "Belt": ("Belt", "Belts"),
    "Weapon 1": ("Weapon", None), "Weapon 2": ("Weapon", None),
}
# segundo conjunto de armas (swap): só aparece na lista, não conta na nota nem nas resistências
SWAP_SLOTS = {"Weapon 1 Swap": "Weapon 1", "Weapon 2 Swap": "Weapon 2"}
# terceiro conjunto de armas (Duelista Master at Arms): idem, só aparece na lista
SET3_SLOTS = {"Weapon 1 Set 3": "Weapon 1", "Weapon 2 Set 3": "Weapon 2"}
OFFHAND_CLASS = {"shield": "Shields", "buckler": "Bucklers", "focus": "Foci", "quiver": "Quivers"}
FAMILY_CLASS = {"staff": "Staves", "quarterstaff": "Quarterstaves", "wand": "Wands", "sceptre": "Sceptres",
                "bow": "Bows", "crossbow": "Crossbows", "spear": "Spears", "flail": "Flails", "dagger": "Daggers",
                "claw": "Claws", "talisman": "Talismans", "sword": "One Hand Swords", "axe": "One Hand Axes",
                "mace": "One Hand Maces"}
# penalidade de resistência elemental por ato (mesma lista do PoB2)
ACTS = [("Ato 1", 1, 0), ("Ato 2", 2, -10), ("Ato 3", 3, -20), ("Ato 4", 4, -30), ("Ato 5 / Interlúdios", 5, -40),
        ("Ato 6", 6, -50), ("Endgame (mapas)", 99, -60)]
# missões que dão resistência fixa: (ato, nome da opção no PoB, elemento, valor)
RESIST_QUESTS = [(1, "questAct 1ClearfellBeira", "cold", 10, "Beira (Ato 1)"),
                 (2, "questAct 2Spires of DesharSisters of Garukhan Shrine", "lightning", 10,
                  "Irmãs de Garukhan (Ato 2)"),
                 (3, "questAct 3Jiquani's MachinariumBlackjaw", "fire", 10, "Blackjaw (Ato 3)")]
STAT_MAP = {"fire": "FireResist", "cold": "ColdResist", "lightning": "LightningResist", "chaos": "ChaosResist"}


@dataclass
class PobCharacter:
    file: Path
    level: int | None = None
    class_name: str = ""
    ascendancy: str = ""
    resists: dict = field(default_factory=dict)      # total, sem cortar no teto (ex.: 92 = 17 acima)
    pob_penalty: int = -60                           # penalidade que o PoB usou no cálculo
    quests_done: set = field(default_factory=set)    # opções de missão marcadas no PoB
    life: float | None = None
    items: dict = field(default_factory=dict)        # slot -> [Item]
    swap_items: list = field(default_factory=list)   # armas do conjunto II
    set3_items: list = field(default_factory=list)   # armas do conjunto III (Master at Arms)
    spirit_reserved: float | None = None             # Spirit que as gemas do PoB reservam


def find_build_files(folder: Path | None = None):
    """Todos os .xml de build do PoB, mais recente primeiro."""
    folders = []
    if folder:
        folders.append(Path(folder))
    base = POB_DIR
    # o PoB deixa escolher outra pasta de builds (Settings.xml)
    try:
        st = ET.parse(base / "Settings.xml").getroot()
        for node in st.iter():
            bp = node.attrib.get("buildPath")
            if bp:
                folders.append(Path(bp))
    except Exception:
        pass
    folders.append(base / "Builds")
    seen, files = set(), []
    for f in folders:
        if f.exists():
            for p in f.rglob("*.xml"):
                if p not in seen:
                    seen.add(p)
                    files.append(p)
    return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)


_TAG = re.compile(r"\{[^}]*\}")
_RANGE_TAG = re.compile(r"\{range:([\d.]+)\}")
_RANGE = re.compile(r"\((-?[\d.]+)-(-?[\d.]+)\)")


def _resolve_ranges(line):
    """'{range:0.5}+(20-30)% to Fire Resistance' -> '+25% to Fire Resistance'"""
    m = _RANGE_TAG.search(line)
    r = float(m.group(1)) if m else 0.5
    line = _TAG.sub("", line)

    def pick(mm):
        a, b = float(mm.group(1)), float(mm.group(2))
        v = a + (b - a) * r
        return str(int(round(v))) if abs(v - round(v)) < 1e-6 or abs(v) >= 10 else f"{v:.1f}"
    return _RANGE.sub(pick, line).strip()


def parse_pob_item(raw: str, pob_slot: str) -> Item | None:
    lines = [l.strip() for l in raw.strip().splitlines() if l.strip()]
    if not lines or not lines[0].lower().startswith("rarity:"):
        return None
    item = Item(raw="POB\n" + raw.strip())
    item.rarity = lines[0].split(":", 1)[1].strip().title()
    rest = lines[1:]
    # nome/base: raro e único têm 2 linhas; normal/mágico 1
    if item.rarity in ("Rare", "Unique") and len(rest) >= 2:
        item.name, item.base = rest[0], rest[1]
        rest = rest[2:]
    elif rest:
        item.name = item.base = rest[0]
        rest = rest[1:]
    n_impl = 0
    i = 0
    while i < len(rest):
        l = rest[i]
        i += 1
        if l.startswith("Implicits:"):
            n_impl = int(re.sub(r"\D", "", l) or 0)
            break
        k, _, v = l.partition(":")
        k = k.strip()
        if k == "Quality":
            item.quality = int(re.sub(r"\D", "", v) or 0)
        elif k == "LevelReq":
            item.req_level = int(re.sub(r"\D", "", v) or 0)
        elif k == "Item Level":
            item.item_level = int(re.sub(r"\D", "", v) or 0)
        elif k in ("Armour", "Evasion", "Energy Shield", "Spirit", "Charm Slots"):
            item.properties["Evasion Rating" if k == "Evasion" else k] = v.strip()
        elif k == "Sockets":
            item.sockets = v.count("S")
        elif k == "Rune" and v.strip() != "None":
            item.rune_count += 1
    mods = rest[i:]
    for j, l in enumerate(mods):
        low = l.lower()
        if low in ("corrupted", "twice corrupted", "mirrored", "sanctified"):
            item.corrupted = item.corrupted or "corrupted" in low
            continue
        if "{disabled}" in l:
            continue
        kind = "implicit" if j < n_impl else "explicit"
        if "{rune}" in l:
            kind = "rune"
        elif "{enchant}" in l:
            kind = "enchant"
        elif "{desecrated}" in l:
            kind = "desecrated"
        elif "{fractured}" in l:
            kind = "fractured"
        text = _resolve_ranges(l)
        if not text:
            continue
        key, value = normalize(text)
        item.mods.append(Mod(text=clean_line(text), key=key, value=value, kind=kind))

    slot, cls = SLOT_MAP.get(pob_slot, (None, None))
    if slot == "Weapon":
        fam = weapon_family(item.base) or ""
        if pob_slot == "Weapon 2" and fam in OFFHAND_CLASS:
            cls = OFFHAND_CLASS[fam]
        else:
            cls = FAMILY_CLASS.get(fam, "One Hand Swords")
            # espada/machado/maça de 1 ou 2 mãos: usa o que o trade já respondeu para essa base
            try:
                import json as _json
                from paths import CACHE as _CACHE
                cache = _CACHE / "weapon_categories.json"
                cat = _json.loads(cache.read_text(encoding="utf-8")).get(item.base) if cache.exists() else None
                if cat and CATEGORY_TO_CLASS.get(cat):
                    cls = CATEGORY_TO_CLASS[cat]
            except Exception:
                pass
    item.item_class = cls or ""
    return item


def load_character(path: Path) -> PobCharacter:
    root = ET.parse(path).getroot()
    ch = PobCharacter(file=path)
    build = root.find("Build")
    if build is not None:
        ch.level = int(build.attrib.get("level", 0) or 0) or None
        ch.class_name = build.attrib.get("className", "")
        ch.ascendancy = build.attrib.get("ascendClassName", "")
        stats = {ps.attrib.get("stat"): ps.attrib.get("value") for ps in build.findall("PlayerStat")}

        def num(k):
            try:
                return float(stats[k])
            except (KeyError, TypeError, ValueError):
                return None
        for e, st in STAT_MAP.items():
            v = num(st)
            if v is not None:
                ch.resists[e] = v + (num(st + "OverCap") or 0)
        ch.life = num("Life")
        sp, free = num("Spirit"), num("SpiritUnreserved")
        if sp is not None and free is not None:
            ch.spirit_reserved = max(0.0, sp - free)

    cfg = root.find("Config")
    if cfg is not None:
        sets = cfg.findall("ConfigSet")
        act = cfg.attrib.get("activeConfigSet", "1")
        cs = next((c for c in sets if c.attrib.get("id") == act), sets[0] if sets else cfg)
        for inp in cs.findall("Input"):
            name = inp.attrib.get("name", "")
            if name == "resistancePenalty":
                try:
                    ch.pob_penalty = int(float(inp.attrib.get("number", -60)))
                except ValueError:
                    pass
            elif name.startswith("quest") and inp.attrib.get("boolean") == "true":
                ch.quests_done.add(name)

    items_node = root.find("Items")
    if items_node is None:
        return ch
    raw_by_id = {it.attrib.get("id"): (it.text or "") for it in items_node.findall("Item")}
    active = items_node.attrib.get("activeItemSet", "1")
    sets = items_node.findall("ItemSet")
    item_set = next((s for s in sets if s.attrib.get("id") == active), sets[0] if sets else items_node)
    slots = item_set.findall("Slot") or items_node.findall("Slot")
    for sl in slots:
        name, iid = sl.attrib.get("name", ""), sl.attrib.get("itemId", "0")
        extra = SWAP_SLOTS.get(name) or SET3_SLOTS.get(name)
        if extra and iid not in ("0", ""):
            it = parse_pob_item(raw_by_id.get(iid, ""), extra)
            if it is not None and it.slot:
                it.pob_slot = name
                (ch.swap_items if name in SWAP_SLOTS else ch.set3_items).append(it)
            continue
        if name not in SLOT_MAP or iid in ("0", ""):
            continue
        it = parse_pob_item(raw_by_id.get(iid, ""), name)
        if it is None or not it.slot:
            continue
        it.pob_slot = name
        ch.items.setdefault(it.slot, []).append(it)
    return ch


def adjust_resists(ch: PobCharacter, act_num: int | None):
    """Refaz as resistências do PoB para o ato em que você está.
    Retorna (resists, notas). act_num None = usar exatamente o que o PoB calculou."""
    if act_num is None:
        return dict(ch.resists), [f"cálculo do PoB (penalidade {ch.pob_penalty}%)"]
    pen = next(p for _, n, p in ACTS if n == act_num)
    res = {e: v - ch.pob_penalty + (pen if e != "chaos" else 0) if e != "chaos" else v
           for e, v in ch.resists.items()}
    notes = [f"penalidade do {next(l for l, n, _ in ACTS if n == act_num)} ({pen}%)"]
    added = []
    for q_act, key, elem, val, label in RESIST_QUESTS:
        if q_act < act_num and key not in ch.quests_done and elem in res:
            res[elem] += val
            added.append(f"{label} +{val}% {elem}")
    if added:
        notes.append("contando missões feitas: " + ", ".join(added))
    return res, notes


def quick_info(path: Path):
    """Só o cabeçalho <Build ...> (classe, ascendência, nível), sem ler o arquivo todo."""
    try:
        for _, el in ET.iterparse(path, events=("start",)):
            if el.tag == "Build":
                a = el.attrib
                return {"class": a.get("className", ""), "ascendancy": a.get("ascendClassName", ""),
                        "level": int(a.get("level", 0) or 0)}
    except Exception:
        pass
    return None


def base_class(name: str) -> str:
    """'Duelist1' (Mobalytics) -> 'duelist'."""
    return re.sub(r"[\d_\s]+$", "", name or "").strip().lower()


def files_for_class(cls: str, files=None):
    """Builds do PoB do mesmo personagem-classe da build (compara classe ou ascendência)."""
    out = []
    if not base_class(cls):
        return out
    for p in files if files is not None else find_build_files():
        info = quick_info(p)
        if info and same_class(cls, info["class"], info["ascendancy"]):
            out.append((p, info))
    return out


def same_class(cls: str, class_name: str, ascendancy: str = "") -> bool:
    """A classe do guia ('Sorceress1', 'Stormweaver'...) é a mesma do personagem? Vale classe base ou
    qualquer ascendência dela."""
    want = {t.lower() for t in class_terms(cls)}
    return bool(want & {(class_name or "").lower(), (ascendancy or "").lower()} - {"", "none"})


# ascendências de cada classe: a lista de personagens do PoB às vezes mostra a ascendência no lugar da classe
ASCENDANCIES = {
    "warrior": ["Titan", "Warbringer", "Smith of Kitava"],
    "sorceress": ["Stormweaver", "Chronomancer", "Disciple of Varashta"],
    "witch": ["Infernalist", "Blood Mage", "Lich", "Abyssal Lich"],
    "ranger": ["Deadeye", "Pathfinder"],
    "huntress": ["Amazon", "Spirit Walker", "Ritualist"],
    "monk": ["Invoker", "Acolyte of Chayula", "Martial Artist"],
    "mercenary": ["Witchhunter", "Gemling Legionnaire", "Tactician"],
    "druid": ["Oracle", "Shaman"],
    "duelist": ["Master at Arms", "Knight"],
    "shadow": ["Assassin", "Infiltrator"],
}


_TREE_ASC = None


def _tree_ascendancies():
    """Classes e ascendências lidas da árvore de passivas do próprio PoB (TreeData/<versão>/tree.lua),
    assim ascendência nova de patch entra sozinha. Se não achar, usa a lista ASCENDANCIES."""
    global _TREE_ASC
    if _TREE_ASC is not None:
        return _TREE_ASC
    _TREE_ASC = {}
    roots = [Path(os.environ.get("APPDATA", "")) / "Path of Building Community (PoE2)"]
    try:
        import pob_auto
        exe = pob_auto.pob_exe()
        if exe:
            roots.insert(0, exe.parent)
    except Exception:
        pass
    for root in roots:
        td = root / "TreeData"
        if not td.is_dir():
            continue
        vers = sorted((d for d in td.iterdir() if (d / "tree.lua").exists() and re.match(r"\d+_\d+$", d.name)),
                      key=lambda d: tuple(int(x) for x in d.name.split("_")))
        if not vers:
            continue
        try:
            asc, inside = [], False
            with open(vers[-1] / "tree.lua", encoding="utf-8", errors="replace") as f:
                for line in f:
                    if not inside:
                        inside = line.strip() == "classes={"
                        continue
                    if re.match(r"^\t?\}", line):          # fim do bloco de classes
                        break
                    m = re.match(r"^(\t+)name=\"([^\"]+)\"", line)
                    if not m:
                        continue
                    if len(m.group(1)) >= 5:                  # ascendência (mais funda)
                        asc.append(m.group(2))
                    else:                                     # a classe vem depois das ascendências dela
                        _TREE_ASC[m.group(2).lower()] = asc
                        asc = []
        except OSError:
            continue
        if _TREE_ASC:
            break
    return _TREE_ASC


def class_terms(cls: str):
    """Palavras que identificam a classe na lista de personagens: classe base + todas as ascendências dela
    ('Sorceress', 'Stormweaver', 'Chronomancer', ...). Aceita também uma ascendência ('Stormweaver')."""
    c = base_class(cls)
    if not c:
        return ()
    table = {**ASCENDANCIES, **_tree_ascendancies()}
    if c not in table:                                    # veio a ascendência: acha a classe dela
        c = next((k for k, v in table.items() if c in (a.lower() for a in v)), c)
    return tuple(dict.fromkeys([c.title()] + table.get(c, [])))


def new_build_file(template: Path, cls: str) -> Path:
    """Cria 'Builds\\<Classe>.xml' para outra classe, a partir de uma build que já existe (para o PoB abrir e
    importar o personagem nela). Fica só a estrutura: sem itens, gemas, notas e sem o último personagem
    importado — o PoB pede para escolher o personagem e o programa escolhe o da classe certa."""
    c = base_class(cls).title()
    folder = Path(template).parent
    path = folder / f"{c}.xml"
    n = 2
    while path.exists():
        path = folder / f"{c} {n}.xml"
        n += 1
    tree = ET.parse(template)
    root = tree.getroot()
    b = root.find("Build")
    if b is not None:
        b.set("className", c)
        b.set("ascendClassName", "None")
        b.set("level", "1")
        for ps in list(b.findall("PlayerStat")):
            b.remove(ps)
    imp = root.find("Import")
    if imp is not None:
        for k in ("lastCharacterHash", "lastAccountHash"):
            imp.attrib.pop(k, None)
    items = root.find("Items")
    if items is not None:
        for ch in list(items):
            items.remove(ch)
        items.set("activeItemSet", "1")
        ET.SubElement(items, "ItemSet", {"id": "1", "title": "Default", "weaponSet": "1"})
    skills = root.find("Skills")
    if skills is not None:
        for ch in list(skills):
            skills.remove(ch)
        skills.set("activeSkillSet", "1")
        ET.SubElement(skills, "SkillSet", {"id": "1"})
    notes = root.find("Notes")
    if notes is not None:
        notes.text = ""
    tree.write(path, encoding="UTF-8", xml_declaration=True)
    return path


def set_import_character(path: Path, name: str):
    """Deixa o personagem 'name' já escolhido na importação do PoB (o PoB guarda o sha1 do nome em
    <Import lastCharacterHash>). Mexe só nesse atributo; o resto do arquivo fica igual."""
    import hashlib
    h = hashlib.sha1(name.encode("utf-8")).hexdigest()
    txt = Path(path).read_text(encoding="utf-8")
    m = re.search(r"<Import\b[^>]*?/?>", txt)
    if not m:
        return False
    tag = m.group(0)
    if "lastCharacterHash=" in tag:
        new = re.sub(r'lastCharacterHash="[^"]*"', f'lastCharacterHash="{h}"', tag)
    else:
        new = tag.replace("<Import", f'<Import lastCharacterHash="{h}"', 1)
    Path(path).write_text(txt[:m.start()] + new + txt[m.end():], encoding="utf-8")
    return True

"""Itens no chão: o PoE2 não deixa copiar (Ctrl+C) item do chão, mas mostra o quadro dele na tela.

Aqui a gente tira um print, lê com o OCR do Windows, acha o rótulo embaixo do mouse, acha o quadro
com o mesmo nome e transforma o texto num Item (corrigindo erros de leitura pelos mods conhecidos).
"""
import difflib
import re

import ocr
from item_parser import Item, Mod
from modtext import normalize, clean_line

# linha de "tipo" que o quadro mostra logo abaixo do nome -> Item Class do jogo
CLASS_LINE = {
    "buckler": "Bucklers", "shield": "Shields", "focus": "Foci", "quiver": "Quivers",
    "helmet": "Helmets", "body armour": "Body Armours", "gloves": "Gloves", "boots": "Boots",
    "amulet": "Amulets", "ring": "Rings", "belt": "Belts", "jewel": "Jewels", "charm": "Charms",
    "life flask": "Life Flasks", "mana flask": "Mana Flasks",
    "bow": "Bows", "crossbow": "Crossbows", "wand": "Wands", "sceptre": "Sceptres", "staff": "Staves",
    "quarterstaff": "Quarterstaves", "spear": "Spears", "flail": "Flails", "dagger": "Daggers",
    "claw": "Claws", "talisman": "Talismans", "trap": "Traps",
    "one hand sword": "One Hand Swords", "two hand sword": "Two Hand Swords",
    "one hand axe": "One Hand Axes", "two hand axe": "Two Hand Axes",
    "one hand mace": "One Hand Maces", "two hand mace": "Two Hand Maces",
}
PROP_KEYS = ("quality", "armour", "evasion rating", "energy shield", "block chance", "physical damage",
             "elemental damage", "fire damage", "cold damage", "lightning damage", "chaos damage",
             "critical hit chance", "attacks per second", "reload time", "spirit", "weapon range",
             "charm slots", "lasts", "consumes", "recovers", "limited to", "radius")
SKIP = ("grants skill", "corrupted", "unidentified", "mirrored", "right click", "place into")


def _merge_rows(lines):
    """Junta pedaços na mesma altura ("EVASION RATING:" + "92")."""
    lines = sorted(lines, key=lambda l: (round(l.cy / 6), l.x))
    out = []
    for l in lines:
        if out:
            p = out[-1]
            if abs(p.cy - l.cy) < max(p.h, l.h) * 0.5 and 0 <= l.x - (p.x + p.w) < 60:
                p.text = f"{p.text} {l.text}"
                p.w = l.x + l.w - p.x
                continue
        out.append(ocr.Line(l.text, l.x, l.y, l.w, l.h))
    return sorted(out, key=lambda l: l.y)


def _clean(text):
    text = re.sub(r"^\W*\[\w*\]\s*", "", text)          # ícone lido como "[2]"
    text = text.replace("—", "-").replace("–", "-").replace("’", "'")
    text = re.sub(r"(?<=\d)\s+%", "%", text)
    return text.strip()


def _same(a, b):
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio() >= 0.8


def _rarity_from_color(img, line):
    """Cor do nome no quadro: branco=Normal, azul=Magic, amarelo=Rare, laranja=Unique."""
    box = (int(line.x), int(line.y), int(line.x + line.w), int(line.y + line.h))
    px = list(img.convert("RGB").crop(box).getdata())
    bright = sorted(px, key=lambda p: sum(p), reverse=True)[: max(5, len(px) // 8)]
    r = sum(p[0] for p in bright) / len(bright)
    g = sum(p[1] for p in bright) / len(bright)
    b = sum(p[2] for p in bright) / len(bright)
    if b > r + 35 and b > g + 10:
        return "Magic"
    if r > 150 and g > 130 and b < g - 50 and abs(r - g) < 60:
        return "Rare"
    if r > 150 and g < r - 45 and b < g:
        return "Unique"
    if abs(r - b) < 40 and abs(r - g) < 40:
        return "Normal"
    return "Rare"


def find_tooltip(lines, cursor):
    """Acha o rótulo debaixo do mouse e o quadro com o mesmo nome. Retorna (linhas do quadro, cabeçalho)."""
    cx, cy = cursor
    label = None
    for l in lines:
        if l.x - 12 <= cx <= l.x + l.w + 12 and l.y - 10 <= cy <= l.y + l.h + 10:
            label = l
            break
    if label is None:
        near = sorted(lines, key=lambda l: abs(l.cx - cx) + abs(l.cy - cy) * 2)
        if near and abs(near[0].cx - cx) < near[0].w / 2 + 40 and abs(near[0].cy - cy) < 40:
            label = near[0]
    header = None
    if label is not None:
        twins = [l for l in lines if l is not label and _same(l.text, label.text)]
        if twins:
            header = max(twins, key=lambda l: abs(l.cy - label.cy) + abs(l.cx - label.cx))
    if header is None:
        # sem rótulo: procura o bloco que tem "Requires"
        req = [l for l in lines if l.text.lower().startswith("requires")]
        if not req:
            return [], None
        anchor = req[0]
        above = [l for l in lines if l.y < anchor.y and abs(l.cx - anchor.cx) < 200 and anchor.y - l.y < 220]
        header = min(above, key=lambda l: l.y) if above else anchor

    # o texto do quadro é todo centralizado: só entram linhas com o mesmo centro do nome
    tol = max(30, header.h * 2)
    block = [header]
    last = header
    for l in sorted((l for l in lines if l.y > header.y), key=lambda l: l.y):
        if abs(l.cx - header.cx) > tol:
            continue
        if l.y - (last.y + last.h) > max(45, last.h * 2.6):
            break
        block.append(l)
        last = l
    return block, header


def read_item(img, cursor, stat_keys=(), known_bases=(), debug_path=None, lines=None):
    lines = _merge_rows(ocr.read_lines(img) if lines is None else lines)
    block, header = find_tooltip(lines, cursor)
    if debug_path:
        # guarda só o texto lido (não a imagem) para entender falhas
        with open(debug_path, "w", encoding="utf-8") as f:
            f.write(f"tela {img.size} mouse {cursor}\n--- linhas lidas ---\n")
            f.writelines(f"{int(l.x)},{int(l.y)} {int(l.w)}x{int(l.h)}  {l.text}\n" for l in lines)
            f.write("--- quadro escolhido ---\n" + "\n".join(l.text for l in block) + "\n")
    if not block:
        return None
    texts = [_clean(l.text) for l in block]
    item = Item(raw="OCR\n" + "\n".join(texts))
    item.rarity = _rarity_from_color(img, header)

    # cabeçalho (1 ou 2 linhas) até a linha de tipo ("Buckler", "Ring"…)
    cls_idx = None
    for i, t in enumerate(texts[:4]):
        if i == 0:
            continue
        hit = difflib.get_close_matches(t.lower(), CLASS_LINE.keys(), n=1, cutoff=0.75)
        if hit:
            texts[i] = hit[0]
            cls_idx = i
            break
    if cls_idx is not None:
        item.item_class = CLASS_LINE[texts[cls_idx].lower()]
        head = texts[:cls_idx]
        body = texts[cls_idx + 1:]
    else:
        n_head = 2 if item.rarity in ("Rare", "Unique") else 1
        head, body = texts[:n_head], texts[n_head:]
    head = [h.title() for h in head] or ["?"]
    item.name = head[0]
    item.base = head[1] if len(head) > 1 else head[0]
    if known_bases and item.rarity in ("Normal", "Rare", "Unique"):
        # corrige erro de leitura na base ("Bloodletting Dagcer" -> "Bloodletting Dagger")
        fix = difflib.get_close_matches(item.base, list(known_bases), n=1, cutoff=0.8)
        if fix:
            if item.name == item.base:
                item.name = fix[0]
            item.base = fix[0]
    if item.rarity == "Magic" and known_bases:
        hits = [b for b in known_bases if b.lower() in item.name.lower()]
        if hits:
            item.base = max(hits, key=len)
    if not item.item_class:
        item.item_class = _guess_class(item.base)

    stat_keys = list(stat_keys)
    body = _join_wrapped(body, stat_keys)
    for t in body:
        low = t.lower()
        if not t or any(low.startswith(s) for s in SKIP):
            continue
        if low.startswith("requires"):
            m = re.search(r"level\s*(\d+)", low)
            if m:
                item.req_level = int(m.group(1))
            continue
        if low.startswith("item level"):
            m = re.search(r"(\d+)", low)
            item.item_level = int(m.group(1)) if m else None
            continue
        pm = re.match(r"^([a-z' ]+):\s*(.+)$", low)
        if pm and pm.group(1).strip() in PROP_KEYS:
            k = pm.group(1).strip().title()
            item.properties[k] = pm.group(2)
            if k == "Quality":
                item.quality = int(re.sub(r"\D", "", pm.group(2)) or 0)
            continue
        key, value = normalize(t)
        if stat_keys and key not in stat_keys:
            fix = difflib.get_close_matches(key, stat_keys, n=1, cutoff=0.82)
            if fix:
                key = fix[0]
        item.mods.append(Mod(text=clean_line(t), key=key, value=value, kind="explicit"))
    return item


def _guess_class(base):
    b = base.lower()
    for word, cls in (("ring", "Rings"), ("amulet", "Amulets"), ("belt", "Belts"), ("buckler", "Bucklers"),
                      ("shield", "Shields"), ("focus", "Foci"), ("quiver", "Quivers"), ("charm", "Charms"),
                      ("gloves", "Gloves"), ("gauntlets", "Gloves"), ("mitts", "Gloves"), ("wraps", "Gloves"),
                      ("boots", "Boots"), ("sandals", "Boots"), ("greaves", "Boots"), ("sabatons", "Boots"),
                      ("shoes", "Boots"), ("helm", "Helmets"), ("hood", "Helmets"), ("cap", "Helmets"),
                      ("circlet", "Helmets"), ("crown", "Helmets"), ("mask", "Helmets"), ("tiara", "Helmets"),
                      ("quarterstaff", "Quarterstaves"), ("crossbow", "Crossbows"), ("bow", "Bows"),
                      ("staff", "Staves"), ("wand", "Wands"), ("sceptre", "Sceptres"), ("spear", "Spears"),
                      ("dagger", "Daggers"), ("claw", "Claws"), ("flail", "Flails"), ("talisman", "Talismans"),
                      ("robe", "Body Armours"), ("vest", "Body Armours"), ("armour", "Body Armours"),
                      ("coat", "Body Armours"), ("plate", "Body Armours"), ("garb", "Body Armours"),
                      ("jacket", "Body Armours"), ("mail", "Body Armours")):
        if word in b:
            return cls
    return ""


def _best_ratio(text, stat_keys):
    key, _ = normalize(text)
    hit = difflib.get_close_matches(key, stat_keys, n=1, cutoff=0.6)
    return difflib.SequenceMatcher(None, key, hit[0]).ratio() if hit else 0.0


def _join_wrapped(body, stat_keys):
    """Mods compridos quebram em 2 linhas no quadro; junta quando o texto inteiro bate melhor com um mod."""
    if not stat_keys:
        return body
    out, i = [], 0
    while i < len(body):
        cur = body[i]
        nxt = body[i + 1] if i + 1 < len(body) else None
        low = cur.lower()
        is_text = not low.startswith(("requires", "item level")) and not re.match(r"^[a-z' ]+:\s", low)
        if nxt and is_text and not nxt.lower().startswith(("requires", "item level")):
            joined = f"{cur} {nxt}"
            ends_open = re.search(r"\b(on|to|of|with|for|and|the|a|an|in|by|per|while|from|as|your)$", low)
            if ends_open or _best_ratio(joined, stat_keys) > max(_best_ratio(cur, stat_keys), _best_ratio(nxt, stat_keys)) + 0.05:
                out.append(joined)
                i += 2
                continue
        out.append(cur)
        i += 1
    return out

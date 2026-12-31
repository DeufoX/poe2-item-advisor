"""O que você usa hoje: itens equipados (registrados com o botão do mouse) e resistências atuais.

Com isso a avaliação sabe quanto de cada resistência ainda falta para o teto (75%) e quanto um item
realmente acrescenta quando entra no lugar do que você usa.
"""
import copy
import dataclasses
import json
import re
from pathlib import Path

import item_parser

ELEMENTS = ("fire", "cold", "lightning", "chaos")
PT = {"fire": "Fogo", "cold": "Frio", "lightning": "Raio", "chaos": "Caos"}
MULTI_SLOTS = {"Ring": 2, "Weapon": 2, "Charm": 3}

_RES = re.compile(r"^#% to (all elemental resistances|"
                  r"(fire|cold|lightning|chaos)(?: and (fire|cold|lightning|chaos))? resistances?)$")


def mod_elements(key: str):
    """'#% to fire and cold resistances' -> ['fire', 'cold']; outros mods -> []"""
    m = _RES.match(key)
    if not m:
        return []
    if m.group(1) == "all elemental resistances":
        return ["fire", "cold", "lightning"]
    return [e for e in (m.group(2), m.group(3)) if e]


ENDGAME_LEVEL = 70      # com esse nível a campanha já acabou


def only_runes(item):
    """Uma cópia do item só com os mods das runas dele (None se não tem runa)."""
    mods = [m for m in getattr(item, "mods", None) or [] if m.kind == "rune"]
    if not mods:
        return None
    out = copy.copy(item)
    out.mods = mods
    return out


def max_sockets(item):
    """Soquetes que o item tem ou ainda pode ganhar com Artificer's Orb: 2 em peitoral e arma de duas mãos, 1 no resto.
    Corrompido não muda mais."""
    if item.corrupted:
        return item.sockets
    big = item.slot == "BodyArmour" or bool(re.match(r"Two Hand|Bows|Crossbows|Quarterstaves|Staves|Warstaves|Talismans",
                                                    item.item_class or ""))
    return max(item.sockets, 2 if big else 1)


def with_runes(item, current):
    """(item, explicação): o item sem as runas que vieram nele e com as da peça que você usa hoje, se couberem.
    Runa se compra à parte: sem isso a peça sem runa perde para a sua só por causa dela, e a que vem com runa
    parece melhor do que é."""
    own, mine = only_runes(item), only_runes(current)
    if item.rarity == "Unique" or current is None or item.slot != current.slot or not (own or mine):
        return item, None
    runes, note = [], ("i", "As runas que vieram nele não contam na comparação: a sua peça não usa runa.")
    if mine:
        n = getattr(current, "rune_count", 0) or current.sockets or 1
        room = min(n, max_sockets(item))
        names = ", ".join(m.text for m in mine.mods if not m.text.startswith("Bonded")) or "runas"
        if room >= n:
            runes = list(mine.mods)
            add = n - item.sockets
            note = ("i", f"Comparado com as suas runas nele ({names}): "
                         + (f"cabem nos {item.sockets} soquete(s) que ele tem." if add <= 0 else
                            f"ele tem {item.sockets} soquete(s), falta abrir {add} com Artificer's Orb."))
        else:
            for m in mine.mods if room else ():
                text = re.sub(r"\d+(?:\.\d+)?", lambda x: f"{float(x[0]) * room / n:.4g}", m.text)
                runes.append(dataclasses.replace(m, text=text, value=m.value * room / n if m.value is not None else None))
            note = ("-", f"Não cabem todas as suas runas ({names}): só {room} de {n}, e "
                         + ("item corrompido não ganha soquete." if item.corrupted else "ele não aceita mais soquetes."))
    out = copy.copy(item)
    out.mods = [m for m in item.mods if m.kind != "rune"] + runes
    if runes:
        out.sockets = max(item.sockets, 1)
    raw = item.raw or ""
    if raw.startswith(("Item Class:", "Rarity:")):         # copiado do jogo: troca as linhas de runa no próprio texto
        lines = [x for x in raw.splitlines() if not x.rstrip().endswith("(rune)")]
        at = next((i for i, x in enumerate(lines) if x.startswith("Item Level:")), None)
        if at is not None:
            lines[at + 1:at + 1] = ["--------"] + [m.text + " (rune)" for m in runes] if runes else []
        out.raw = "\n".join(lines)
    return out, note


def item_resists(item):
    out = dict.fromkeys(ELEMENTS, 0.0)
    if item is None:
        return out
    for m in item.mods:
        if m.value is None:
            continue
        for e in mod_elements(m.key):
            out[e] += m.value
    return out


SPIRIT_SLOTS = ("BodyArmour", "Amulet")      # onde o "+# to Spirit" aparece (fora cetros)


def item_spirit(item):
    """Spirit que o item dá: mods "+# to Spirit" e a propriedade Spirit da base (cetros)."""
    if item is None:
        return 0.0
    total = sum(m.value for m in item.mods if m.key == "# to spirit" and m.value)
    try:
        total += float(str(item.properties.get("Spirit", "")).split()[0].lstrip("+"))
    except (ValueError, IndexError):
        pass
    return total


# posição do guia (inventory_id) -> slot do PoB
# (a ordem é a do scan: Arma 1, Mão secundária 1, Arma 2, Mão secundária 2, Arma 3, Mão secundária 3)
WEAPON_POS = {"Weapon1": "Weapon 1", "Offhand1": "Weapon 2", "Weapon2": "Weapon 1 Swap", "Offhand2": "Weapon 2 Swap",
              "Weapon3": "Weapon 1 Set 3", "Offhand3": "Weapon 2 Set 3"}
RING_POS = {"Ring1": "Ring 1", "Ring2": "Ring 2", "Ring3": "Ring 3"}
SLOT_POS = {**WEAPON_POS, **RING_POS}        # posições comparadas uma a uma com o que você usa nelas
_POS_ORDER = {inv: i for i, inv in enumerate(WEAPON_POS)}


def pos_order(bi):
    """Ordem das posições: armas por conjunto primeiro, o resto depois."""
    return _POS_ORDER.get(getattr(bi, "inventory_id", ""), len(_POS_ORDER))


class Gear:
    def __init__(self, path: Path):
        self.path = path
        self.slots = {}          # slot -> [texto do item copiado]
        self.resists = {}        # elemento -> valor atual (tela do personagem)
        self.targets = {"fire": 75, "cold": 75, "lightning": 75, "chaos": 0}
        self._items = {}
        self.pob_file = None     # quando vem do Path of Building
        self.pob_info = ""
        self.pob_notes = []
        self.act = None          # ato atual (1..6, 99 = endgame); None = usar o cálculo do PoB
        self.spirit_need = None  # quanto de Spirit falta (None = não estou acompanhando)
        self.load()

    # ---------------------------------------------------------------- persistência
    def load(self):
        if not self.path.exists():
            return
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return
        self.slots = d.get("slots", {})
        self.resists = {k: float(v) for k, v in d.get("resists", {}).items() if v not in ("", None)}
        self.targets.update(d.get("targets", {}))
        self.act = d.get("act")
        self.spirit_need = d.get("spirit_need")
        self._items = {}
        if d.get("pob_file") and Path(d["pob_file"]).exists():
            try:
                self.use_pob(Path(d["pob_file"]), save=False)
            except Exception:
                self.pob_file = None

    def save(self):
        self.path.write_text(json.dumps({"slots": self.slots, "resists": self.resists, "targets": self.targets,
                                         "pob_file": str(self.pob_file) if self.pob_file else None,
                                         "act": self.act, "spirit_need": self.spirit_need},
                                        indent=1, ensure_ascii=False), encoding="utf-8")

    # ---------------------------------------------------------------- Path of Building
    def use_pob(self, path: Path, save=True):
        """Usa o personagem importado no PoB: itens equipados + resistências calculadas pelo PoB."""
        import pob_reader
        ch = pob_reader.load_character(path)
        self.pob_file = path
        self.slots = {}
        self._items = dict(ch.items)
        self.swap_items = list(ch.swap_items)
        self.set3_items = list(getattr(ch, "set3_items", []))
        self.pob_char = ch
        self.act = self.real_act(self.act)
        if ch.resists:
            self.resists, self.pob_notes = pob_reader.adjust_resists(ch, self.act)
        self.pob_mtime = path.stat().st_mtime
        lvl = f"nível {ch.level} " if ch.level else ""
        self.pob_info = f"{path.stem} — {lvl}{ch.ascendancy or ch.class_name}".strip()
        if save:
            self.save()
        return ch

    def real_act(self, act):
        """A penalidade de resistência é do progresso do personagem, não da área: quem já está no endgame e passa
        por uma área da campanha continua com -60%."""
        ch = getattr(self, "pob_char", None) if self.pob_file is not None else None
        return 99 if act not in (None, 99) and ch and (ch.level or 0) >= ENDGAME_LEVEL else act

    def set_act(self, act):
        act = self.act = self.real_act(act)
        if self.pob_file is not None and getattr(self, "pob_char", None) and self.pob_char.resists:
            import pob_reader
            self.resists, self.pob_notes = pob_reader.adjust_resists(self.pob_char, act)
        self.save()

    def stop_pob(self):
        self.pob_file, self.pob_info, self._items = None, "", {}
        self.swap_items = []
        self.set3_items = []
        self.save()

    def release(self):
        """Solta o personagem do PoB (é de outra classe): sem itens nem resistências até haver um da classe certa."""
        self.stop_pob()
        self.slots, self.resists = {}, {}
        self.save()

    def pob_changed(self):
        try:
            return self.pob_file is not None and self.pob_file.stat().st_mtime != getattr(self, "pob_mtime", None)
        except OSError:
            return False

    # ---------------------------------------------------------------- equipamento
    def items(self, slot):
        if self.pob_file is not None:
            return self._items.get(slot, [])
        if slot not in self._items:
            self._items[slot] = [item_parser.parse(t) for t in self.slots.get(slot, [])]
        return self._items[slot]

    def register(self, item):
        """Guarda o item como equipado no slot dele. Anéis/armas guardam 2 (o mais antigo sai)."""
        slot = item.slot
        if not slot or item.raw.startswith("OCR"):
            return None
        if self.pob_file is not None:      # registro manual substitui o PoB
            self.stop_pob()
        lst = [t for t in self.slots.get(slot, []) if t != item.raw]
        lst.append(item.raw)
        self.slots[slot] = lst[-MULTI_SLOTS.get(slot, 1):]
        self._items.pop(slot, None)
        self.save()
        return slot

    def clear(self):
        self.slots, self._items = {}, {}
        self.pob_file, self.pob_info = None, ""
        self.save()

    @property
    def all_slots(self):
        return list(self._items.keys()) if self.pob_file is not None else list(self.slots.keys())

    @property
    def has_resists(self):
        return any(e in self.resists for e in ELEMENTS)

    def equipped_for(self, bi):
        """O que você usa hoje na posição desse item do guia (armas: a mão e o conjunto certos)."""
        pos = SLOT_POS.get(getattr(bi, "inventory_id", ""))
        if pos and self.pob_file is not None:
            pool = [it for lst in self._items.values() for it in lst]
            pool += list(getattr(self, "swap_items", []) or []) + list(getattr(self, "set3_items", []) or [])
            return [it for it in pool if getattr(it, "pob_slot", "") == pos]
        return list(self.items(bi.slot))

    def pob_position(self, bi):
        """Slot do PoB dessa posição do guia (armas e anéis, e só com a build do PoB carregada)."""
        return SLOT_POS.get(getattr(bi, "inventory_id", "")) if self.pob_file is not None else None

    def for_position(self, bi):
        """Este equipamento com o conjunto de armas da posição na mão: as resistências da tela são as do
        conjunto 1, então sai o que as armas dele dão e entra o que as do conjunto da posição dão."""
        pos = self.pob_position(bi)
        if not pos or pos in ("Weapon 1", "Weapon 2") or pos in RING_POS.values():
            return self
        pool = [it for lst in self._items.values() for it in lst]
        out = [it for it in pool if getattr(it, "pob_slot", "") in ("Weapon 1", "Weapon 2")]
        inn = getattr(self, "swap_items" if pos.endswith("Swap") else "set3_items", None) or []
        g = copy.copy(self)
        g.resists = dict(self.resists)
        for sign, lst in ((-1, out), (1, inn)):
            for it in lst:
                for e, v in item_resists(it).items():
                    if e in g.resists:
                        g.resists[e] += sign * v
        return g

    def scan_items(self, stage_items):
        """Posições do guia na ordem do scan. Arma que você usa numa posição que o guia não define (o arquivo
        dele não tem o conjunto 3) entra com o modelo da arma do mesmo tipo que o guia pede em outra posição."""
        items = [bi for bi in stage_items if bi.slot != "Flask"]
        have = {bi.inventory_id for bi in items}
        for inv in WEAPON_POS:
            if inv in have or self.pob_file is None:
                continue
            slot = inv[:-1]
            cur = [it for it in self.equipped_for(type("P", (), {"inventory_id": inv, "slot": slot}))
                   if it.slot == "Weapon"]
            if not cur:
                continue
            fam = item_parser.weapon_family(cur[0].base or "")
            models = [bi for bi in items if bi.slot in ("Weapon", "Offhand") and bi.mods and not bi.model_from
                      and item_parser.weapon_family(bi.base or "") == fam]
            if models:
                m = min(models, key=lambda bi: (bi.slot != slot, pos_order(bi)))
                items.append(dataclasses.replace(m, slot=slot, inventory_id=inv, model_from=m.label))
        rings = [bi for bi in items if bi.slot == "Ring"]
        if rings and self.pob_file is not None:
            # anel que você usa numa posição que o guia não define (ex.: terceiro anel)
            for inv in RING_POS:
                if inv not in have and self.equipped_for(type("P", (), {"inventory_id": inv, "slot": "Ring"})):
                    m = next((r for r in rings if r.mods), rings[-1])
                    items.append(dataclasses.replace(m, slot="Ring", inventory_id=inv, unique="", model_from=m.label))
        return sorted(items, key=pos_order)

    def locked_unique(self, bi):
        """Nomes dos únicos que você usa nessa posição, se TUDO o que está nela é único (senão vazio)."""
        cur = self.equipped_for(bi)
        if cur and all((it.rarity or "").lower() == "unique" for it in cur):
            return [it.name or it.base for it in cur]
        return []

    def replaced_item(self, slot, score_fn=None):
        """Qual item equipado sairia: o pior do slot (anéis: o anel mais fraco)."""
        lst = self.items(slot)
        if not lst:
            return None
        if len(lst) == 1 or score_fn is None:
            return lst[0]
        return min(lst, key=score_fn)

    # ---------------------------------------------------------------- resistências
    def total(self, e):
        return self.resists.get(e)

    def spirit_need_without(self, replaced=None):
        """Spirit que o slot precisa dar: o que falta + o que o item atual já dá (ele sairia)."""
        if not self.spirit_need and not item_spirit(replaced):
            return 0.0
        return max(0.0, float(self.spirit_need or 0)) + item_spirit(replaced)

    def need_without(self, slot, replaced=None):
        """Quanto de cada resistência o slot precisa dar, tirando o item atual dele."""
        old = item_resists(replaced)
        out = {}
        for e in ELEMENTS:
            t = self.total(e)
            if t is None:
                continue
            out[e] = max(0.0, self.targets[e] - (t - old[e]))
        return out

    def resist_effect(self, item, replaced=None):
        """Para cada elemento: (quanto o item dá, quanto disso conta até o teto, quanto você perde)."""
        new, old = item_resists(item), item_resists(replaced)
        out = {}
        for e in ELEMENTS:
            t = self.total(e)
            if t is None:
                continue
            target = self.targets[e]
            base = t - old[e]                     # resistência sem o item atual do slot
            useful = max(0.0, min(target, base + new[e]) - min(target, base))
            lost = max(0.0, min(target, t) - min(target, base + new[e]))
            out[e] = (new[e], useful, lost, base + new[e])
        return out

    def summary(self):
        parts = []
        for e in ELEMENTS:
            t = self.total(e)
            if t is None:
                continue
            falta = max(0, self.targets[e] - t)
            parts.append(f"{PT[e]} {t:.0f}%" + (f" (falta {falta:.0f})" if falta else " ✔"))
        return " · ".join(parts) if parts else "resistências não informadas"

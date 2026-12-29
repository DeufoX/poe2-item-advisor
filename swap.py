"""O item copiado substitui alguma das armas (ou anéis) que você usa?

Mede no Path of Building o item em cada posição, do jeito que está e também "terminado" (20% de qualidade e a
mesma runa da arma que sai): sem isso uma arma sem runa parece pior só porque a sua já está pronta.
"""
import re
from dataclasses import dataclass, field

import evaluator
import gear as gearmod
import item_parser
import mod_tiers
import pob_calc
import weapon_roles
from build_loader import SLOT_PT

GOOD, MID, BAD = "good", "mid", "bad"
MIN_GAIN = 3                          # abaixo disso é empate
_PLURAL = {"Weapon": "nenhuma das suas armas", "Offhand": "nada na sua mão secundária", "Ring": "nenhum dos seus anéis"}


@dataclass
class Row:
    where: str                        # "Mão secundária 1"
    name: str                         # o que sai
    gain: float
    text: str
    finish: str = ""                  # "20% de qualidade e a mesma runa"
    finish_gain: float | None = None
    finish_text: str = ""
    warn: str = ""                    # runa com limite de 1 que já está em outra peça sua

    @property
    def level(self):
        if self.gain > MIN_GAIN:
            return GOOD
        return MID if self.finish_gain is not None and self.finish_gain > MIN_GAIN else BAD


@dataclass
class Swap:
    level: str
    title: str
    rows: list
    kept: list = field(default_factory=list)      # únicos que a build usa: não entram na conta


def _pool(gear):
    if gear is None:
        return []
    out = [it for s in gear.all_slots for it in gear.items(s)]
    if gear.pob_file is not None:
        out += list(getattr(gear, "swap_items", []) or []) + list(getattr(gear, "set3_items", []) or [])
    return out


def _mods(item):
    return {m.text.lower() for m in item.mods if m.kind not in ("rune", "enchant", "implicit")}


def worn(item, gear):
    """Onde você usa este mesmo item ("Mão secundária 1"), ou "". O PoB e o jogo escrevem o item de jeitos
    diferentes, então compara nome, base, nível e mods."""
    if not item.is_equipment or item.unidentified or item.slot in ("Jewel", "Flask"):
        return ""
    mine = _mods(item)
    for it in _pool(gear):
        if (it.name or "").lower() != (item.name or "").lower() or it.slot != item.slot:
            continue
        if it.item_level and item.item_level and it.item_level != item.item_level:
            continue
        theirs = _mods(it)
        small = min(len(mine), len(theirs))
        if small and len(mine & theirs) < 0.6 * small:
            continue
        return evaluator.POB_SLOT_PT.get(getattr(it, "pob_slot", ""), "") or SLOT_PT.get(it.slot, it.slot)
    return ""


def finished(item, cur):
    """(texto do item com 20% de qualidade e as runas de `cur`, o que foi posto); (None, "") se não muda nada."""
    if item.corrupted or item.slot != cur.slot or item.slot not in ("Weapon", "Offhand"):
        return None, ""
    text, done = item_parser.to_pob_text(item).replace("\r\n", "\n"), []
    if item.quality < 20:
        if re.search(r"^Quality:", text, re.M):
            text = re.sub(r"^Quality:.*$", "Quality: +20% (augmented)", text, count=1, flags=re.M)
        else:
            text = text.replace("--------\n", "--------\nQuality: +20% (augmented)\n--------\n", 1)
        done.append("20% de qualidade")
    has = any(m.kind == "rune" for m in item.mods) or "(rune)" in text
    runes = [re.sub(r"\{[^}]*\}", "", ln).strip() for ln in (cur.raw or "").splitlines() if "{rune}" in ln]
    if runes and not has and re.search(r"^Item Level:.*$", text, re.M):
        head = "" if re.search(r"^Sockets:", text, re.M) else "Sockets: S S\n--------\n"
        body = "\n--------\n" + "\n".join(r + " (rune)" for r in runes)
        text = re.sub(r"^Item Level:.*$", lambda m: head + m.group(0) + body, text, count=1, flags=re.M)
        done.append("a mesma runa" if item.sockets else "a mesma runa (precisa de soquete)")
    return (text, " e ".join(done)) if done else (None, "")


def rune_lines(item):
    return [x for x in (item.raw or "").splitlines() if "{rune}" in x or x.rstrip().endswith("(rune)")] \
        or [m.text for m in item.mods if m.kind == "rune"]


def clash(lines, out, gear):
    """Aviso se uma runa destas, com limite de 1, já está em outra peça sua que continua equipada (`out` é a que sai)."""
    mine = mod_tiers.limited_runes(lines)
    for it in _pool(gear) if mine else ():
        same = mine & mod_tiers.limited_runes(rune_lines(it)) if it is not out else None
        if same:
            many = len(same) > 1
            return f"Cuidado: {' e '.join(sorted(same))} {'têm' if many else 'tem'} limite de 1 no personagem e já " \
                   f"{'estão' if many else 'está'} em {it.name or it.base}. Repetir a runa desativa os itens."
    return ""


def without_limited(text):
    """O item sem as runas de limite 1 (e sem os bônus "Bonded" delas), para medir o que dá para usar de verdade."""
    return "\n".join(x for x in text.splitlines() if not ("(rune)" in x or "{rune}" in x)
                     or not (mod_tiers.limited_runes([x]) or "Bonded:" in x))


def report(item, profile, gear, calc):
    """Swap com uma linha por posição, ou None se não dá para comparar (sem o PoB, tipo de item sem várias posições)."""
    if gear is None or gear.pob_file is None or not calc.loaded or profile is None or item.unidentified \
            or item.slot not in ("Weapon", "Offhand", "Ring"):
        return None
    stage = profile.stage.items
    guide_pos = {gearmod.SLOT_POS.get(bi.inventory_id) for bi in stage}
    target = {gearmod.SLOT_POS.get(bi.inventory_id): bi for bi in gear.scan_items(stage)}
    order = list(gearmod.SLOT_POS.values())
    mine = sorted((it for it in _pool(gear) if getattr(it, "pob_slot", "") in order and it.slot == item.slot),
                  key=lambda it: order.index(it.pob_slot))
    rows, kept = [], []
    for cur in mine:
        pos, bi = cur.pob_slot, target.get(cur.pob_slot)
        where, name = evaluator.POB_SLOT_PT.get(pos, pos), (cur.name or cur.base)
        if (cur.rarity or "").lower() == "unique" and (name.lower() in profile.uniques or pos not in guide_pos):
            kept.append(f"{where} ({name})")
            continue
        if weapon_roles.no_ammo(item) and weapon_roles.blocked(profile, gear, bi):
            rows.append(Row(where, name, -100.0, "não dispara munição"))
            continue
        role = weapon_roles.role(profile, gear, bi)
        sk = calc.skill_for(role) if role else None

        def measure(text):
            res = calc.compare(text, timeout=0.5, slot=pos, skill=sk["index"] if sk else None)
            if not res or not res.get("slots"):
                return None
            s = res["slots"][0]
            return pob_calc.gain(res, s), pob_calc.summary(res, s)
        warn = clash(rune_lines(item), cur, gear)
        text = item_parser.to_pob_text(item)
        got = measure(without_limited(text) if warn else text)
        if got is None:
            continue
        row = Row(where, name, *got, warn=warn and warn + " A conta acima é sem ela" + ("s." if "têm" in warn else "."))
        if row.gain <= MIN_GAIN:
            text, what = finished(item, cur)
            more = measure(text) if text else None
            if more and more[0] > row.gain + 1:
                row.finish, (row.finish_gain, row.finish_text) = what, more
                row.warn = row.warn or ("a mesma runa" in what and clash(rune_lines(cur), cur, gear)) or ""
        rows.append(row)
    if not rows:
        return None
    best = max(rows, key=lambda r: ({GOOD: 2, MID: 1, BAD: 0}[r.level], r.gain if r.level != MID else r.finish_gain))
    if best.level == GOOD:
        title = f"Troque: {best.where}, sai {best.name}"
    elif best.level == MID:
        title = f"Ainda não. Com {best.finish}, ganha de {best.name} ({best.where})"
    else:
        title = f"Não substitui {_PLURAL[item.slot]}"
    return Swap(best.level, title, rows, kept)


def lines(sw):
    """[(nível, texto)] para mostrar na tela."""
    out = []
    for r in sw.rows:
        out.append((r.level, f"{r.where} (sai {r.name}): {r.text}"))
        if r.finish:
            out.append((GOOD if r.finish_gain > MIN_GAIN else BAD, f"      com {r.finish.split(' (')[0]}: {r.finish_text}"))
    out += [("bad", w) for w in dict.fromkeys(r.warn for r in sw.rows if r.warn)]
    if sw.kept:
        out.append(("info", "Únicos da build, sem comparar: " + ", ".join(sw.kept)))
    return out

"""Compara o item com a build e decide: usar, vender no trade, desencantar ou vender no NPC."""
import re
from dataclasses import dataclass, field

from build_loader import BuildProfile, SLOT_PT, defence_types, def_names, same_defence
from item_parser import Item, weapon_family
from modtext import base_key, is_resist, friendly
import weapon_roles
import gear as gearmod

# --- decisões ---
USE = "USAR / GUARDAR"
TRADE = "VENDER NO TRADE"
DISENCHANT = "DESENCANTAR"
SALVAGE = "SALVAGE (bancada)"
VENDOR = "VENDER NO NPC"
KEEP = "GUARDAR (moeda)"
CRAFT = "BASE DE CRAFT"
IMPROVE = "MELHORAR E USAR"


@dataclass
class Evaluation:
    item: Item
    score: int = 0                      # 0..100: quanto serve para a build
    verdicts: list = field(default_factory=list)   # [(decisão, cor)]
    reasons: list = field(default_factory=list)    # linhas de explicação ("+" bom, "-" ruim, "i" info)
    price_text: str = ""
    price_url: str = ""
    compare_to: str = ""                # qual item da build foi usado na comparação
    current_score: int | None = None    # nota do item que você usa hoje nesse slot
    current_name: str = ""


def _closest(build_items, item: Item):
    """Escolhe o item da build (do mesmo slot) que mais se parece com o item copiado."""
    best, best_hits = None, -1
    keys = {base_key(m.key) for m in item.mods}
    for bi in build_items:
        hits = sum(1 for m in bi.mods if base_key(m.key) in keys)
        if bi.base and bi.base.lower() == item.base.lower():
            hits += 2
        if hits > best_hits:
            best, best_hits = bi, hits
    return best


# Cálculo do Path of Building (main.py liga isto quando a build do PoB está carregada):
# função(item, slot do PoB ou None) -> {'base': stats, 'slots': [...]} ou None
POB_HOOK = None
POB_SLOT_PT = {"Weapon 1": "Arma 1", "Weapon 2": "Mão secundária 1",
               "Weapon 1 Swap": "Arma 2", "Weapon 2 Swap": "Mão secundária 2",
               "Weapon 1 Set 3": "Arma 3", "Weapon 2 Set 3": "Mão secundária 3", "Helmet": "Elmo", "Body Armour": "Peitoral",
               "Gloves": "Luvas", "Boots": "Botas", "Amulet": "Amuleto", "Ring 1": "Anel 1", "Ring 2": "Anel 2",
               "Ring 3": "Anel 3", "Belt": "Cinto"}


def _add_craft(ev, item):
    """Potencial de craft (base, ilvl, mods procurados, espaço livre)."""
    import craft
    ev.craft = None
    if not item.is_equipment or item.rarity not in ("Normal", "Magic", "Rare") or getattr(item, "from_ocr", False) \
            and not item.item_level:
        return
    c = craft.potential(item)
    ev.craft = c
    if c.score <= 0 and not c.reasons:
        return
    head = "bom" if c.score >= 55 else ("médio" if c.score >= 35 else "baixo")
    ev.reasons.append(("+" if c.score >= 55 else "i", f"Potencial de craft: {c.score}/100 ({head})."))
    for sign, text in c.reasons:
        ev.reasons.append((sign, "   " + text))


def _pob_compare(ev, item, pos=None, role=None):
    """Pergunta ao PoB o que muda equipando o item (pos: só nesse slot; role: "ammo"/"grenade" = o que essa arma
    dispara). Retorna True se conseguiu."""
    ev.pob = None
    if POB_HOOK is None or not item.is_equipment or item.slot in (None, "Flask", "Charm", "Jewel"):
        return False
    try:
        res = POB_HOOK(item, pos, role)
    except Exception:
        return False
    if not res or not res.get("slots"):
        return False
    import pob_calc
    slot = pob_calc.best_slot(res)
    g = pob_calc.gain(res, slot)
    d = pob_calc.deltas(res, slot)
    ev.pob, ev.pob_slot, ev.pob_gain = res, slot, g
    ev.pob_summary = pob_calc.summary(res, slot)
    ev.pob_dps_pct = d.get("dps", (0, 0, 0))[2] or 0.0
    where = POB_SLOT_PT.get(slot["slot"], slot["slot"])
    rep_ = slot.get("replacing") or ""
    skill = f" ({res['skill_name']})" if res.get("skill_name") else ""
    head = f"Path of Building{skill}: equipando em {where}" + (f" no lugar de {rep_.split(',')[0]}" if rep_ else "")
    if g > 3:
        bonus = int(min(20, g / 2))
        ev.score = min(100, ev.score + bonus)
        ev.reasons.insert(0, ("+", f"{head}: {ev.pob_summary} (+{bonus} na nota)."))
    elif g < -3:
        loss = int(min(30, -g))
        ev.score = max(0, ev.score - loss)
        ev.reasons.insert(0, ("-", f"{head}: {ev.pob_summary} (-{loss} na nota)."))
    else:
        ev.reasons.insert(0, ("i", f"{head}: {ev.pob_summary}."))
    return True


MIN_CHARM_SLOTS = 2                   # cinto com menos que isso não serve


def charm_slots(item):
    """Espaços de charm do cinto; None quando o texto não diz."""
    prop = re.search(r"\d+", str(item.properties.get("Charm Slots", "")))
    if prop:
        return int(prop.group(0))
    vals = [m.value for m in item.mods if re.search(r"charm slots?( \(global\))?$", m.key) and m.value]
    return int(sum(vals)) if vals else None


def evaluate(item: Item, profile: BuildProfile | None, gear=None, compare=True, target=None) -> Evaluation:
    """_evaluate + a regra dos cintos: com menos de 2 espaços de charm não serve (o PoB não conta isso)."""
    ev = _evaluate(item, profile, gear, compare, target)
    # base branca/mágica que o guia pede: é para craftar, não para o Salvage
    ev.build_base = (profile is not None and item.rarity in ("Normal", "Magic") and not item.corrupted
                     and (item.item_level or 0) >= 65
                     and any(bi.base == item.base and not bi.unique for bi in profile.stage.items))
    if ev.build_base:
        ev.reasons = [("+", f"   Base {item.base}: é a que o guia pede.") if "base fraca para craft" in r[1] else r
                      for r in ev.reasons]
    if item.slot == "Belt" and profile is not None and not item.unidentified and item.rarity != "Unique":
        n = charm_slots(item)
        if n is not None and n < MIN_CHARM_SLOTS:
            ev.score = min(ev.score, 20)
            ev.reasons.insert(0, ("-", f"Só {n} espaço de charm: o cinto precisa ter pelo menos {MIN_CHARM_SLOTS}."))
            ev.few_charms = True
        elif n is not None:
            ev.reasons.append(("+", f"{n} espaços de charm."))
    return ev


def _evaluate(item: Item, profile: BuildProfile | None, gear=None, compare=True, target=None) -> Evaluation:
    """Nota do item para a build. Com `gear` (seu equipamento/resistências) a nota considera o teto de 75%
    e compara com o item que você usa hoje no mesmo slot.
    target: posição do guia que está sendo procurada (scan); para armas a comparação é só com o que
    você usa nela (Arma 1, Mão secundária 1, Arma 2...)."""
    if item.is_equipment:
        try:
            import mod_tiers
            mod_tiers.annotate(item)              # tier de cada mod (antes de montar as explicações)
        except Exception:
            pass
    if profile is not None and item.slot == "Weapon" and not item.unidentified:
        if target is None:
            target = weapon_roles.position_for(item, profile, gear)      # besta dropada: qual das duas armas
        cannon = weapon_roles.no_ammo(item)
        if cannon and target is None and weapon_roles.guide_skills(profile, weapon_roles.AMMO):
            # sem o PoB não há a arma das granadas para comparar: nada de comparar com a da munição
            ev = _evaluate_core(item, profile, None, None)
            ev.reasons.insert(0, ("i", weapon_roles.only_grenades(profile)))
            if not weapon_roles.guide_skills(profile, weapon_roles.GRENADE):
                ev.score = 0
            _add_craft(ev, item)
            return ev
        why = cannon and weapon_roles.blocked(profile, gear, target)
        if why:
            ev = Evaluation(item=item)
            ev.reasons.append(("-", why))
            _add_craft(ev, item)
            return ev
    if gear is None or not item.is_equipment or profile is None:
        ev = _evaluate_core(item, profile, None, None, target)
        if not (compare and _pob_compare(ev, item)):
            _weapon_damage(ev, item, None)
        _add_craft(ev, item)
        return ev
    pos = gear.pob_position(target)
    if pos:
        gear = gear.for_position(target)
    core = lambda it, rep_: _evaluate_core(it, profile, gear, rep_, target if pos else None)
    if pos:
        current = next(iter(gear.equipped_for(target)), None)
    else:
        current = gear.replaced_item(item.slot, score_fn=lambda it: core(it, it).score) if item.slot else None
    if current is not None and current.raw == item.raw:
        current = None
        ev = core(item, item)
        ev.reasons.insert(0, ("i", "Esse é um item que você já está usando."))
        return ev
    # as runas não contam: compara com as suas na peça nova (se couberem)
    same, rune_note = gearmod.with_runes(item, current)
    ev = core(same, current)
    ev.item = item
    if rune_note:
        ev.reasons.append(rune_note)
    # antes da comparação: a nota já conta o dano (pelo PoB, se a build dele estiver carregada)
    role = weapon_roles.role(profile, gear, target) if pos else None
    if not (compare and _pob_compare(ev, same, pos, role)):
        _weapon_damage(ev, item, current if compare else None)
    if compare and current is not None:
        cur = core(current, current)
        ev.current_score, ev.current_name = cur.score, current.display_name
        diff = ev.score - cur.score
        sign = "+" if diff > 3 else ("-" if diff < -3 else "i")
        txt = "melhor" if diff > 3 else ("pior" if diff < -3 else "parecido")
        dn, dc = getattr(ev, "dps", None), getattr(ev, "dps_cur", None)
        pob_worse = getattr(ev, "pob", None) and item.slot == "Weapon" and getattr(ev, "pob_dps_pct", 0) < -5
        if pob_worse or (dn and dc and dc.total > 0 and dn.total < dc.total * 0.95):
            sign, txt = "-", "pior: dá menos dano"
            ev.current_score = max(cur.score, ev.score)      # não sugerir trocar por uma arma mais fraca
        if not getattr(ev, "pob", None):              # com o PoB, a linha dele já diz o que é trocado
          ev.reasons.insert(0, (sign, f"Comparado ao que você usa ({current.display_name}, nota {cur.score}): "
                                    f"{txt}" + ("." if "dano" in txt else f" ({diff:+d}).")))
    _add_craft(ev, item)
    return ev


def _weapon_damage(ev, item, current):
    """Arma: calcula o DPS e compara com a sua arma atual. Menos dano tira pontos; mais dano dá um bônus."""
    import weapon_dps
    ev.dps = ev.dps_cur = None
    if item.slot != "Weapon" or not item.is_equipment:
        return
    try:
        new = weapon_dps.weapon_dps(item)
        cur = weapon_dps.weapon_dps(current) if current is not None else None
    except Exception:
        return
    ev.dps, ev.dps_cur = new, cur
    if not new:
        return
    if not cur or cur.total <= 0:
        ev.reasons.insert(0, ("i", f"Dano da arma: {new.short()} ({new.aps:.2f} ataques/s)."))
        return
    d = (new.total / cur.total - 1) * 100
    if d < -5:
        loss = int(min(30, -d))
        ev.score = max(0, ev.score - loss)
        ev.reasons.insert(0, ("-", f"Dano da arma: {d:.0f}% em relação à sua ({cur.total:.0f} → {new.total:.0f} DPS). "
                                   f"Mesmo com mods bons, dá MENOS dano (-{loss} na nota)."))
    elif d > 5:
        gain = int(min(15, d / 3))
        ev.score = min(100, ev.score + gain)
        ev.reasons.insert(0, ("+", f"Dano da arma: +{d:.0f}% em relação à sua ({cur.total:.0f} → {new.total:.0f} DPS)."))
    else:
        ev.reasons.insert(0, ("i", f"Dano da arma: parecido com a sua ({cur.total:.0f} → {new.total:.0f} DPS)."))


def _evaluate_core(item: Item, profile, gear, replaced, wanted_bi=None) -> Evaluation:
    ev = Evaluation(item=item)
    if getattr(item, "from_ocr", False):
        ev.reasons.append(("i", "Item no chão: lido da tela. Confira os números; para ter certeza, pegue o item "
                                "e clique de novo no inventário."))
    if not item.is_equipment or profile is None:
        return ev
    if item.unidentified:
        ev.reasons.append(("i", "Item não identificado — identifique (Scroll of Wisdom) para avaliar os mods."))
        return ev

    # ---------- único ----------
    if item.rarity == "Unique":
        bi = profile.uniques.get((item.name or "").lower())
        if bi:
            ev.score = 100
            ev.compare_to = f"{bi.label}: {bi.unique}"
            ev.reasons.append(("+", f"É o único que a build usa no slot {bi.label} ({bi.unique})!"))
            if bi.level_from > 1:
                ev.reasons.append(("i", f"A build passa a usar a partir do nível {bi.level_from}."))
        else:
            ev.reasons.append(("i", "Esse único não faz parte da build — vale pelo preço de mercado."))
        return ev

    slot_items = profile.by_slot.get(item.slot, [])
    if item.slot == "Weapon" and not slot_items:
        slot_items = profile.by_slot.get("Offhand", [])
    target = _closest(slot_items, item) if slot_items else None
    if wanted_bi is not None and wanted_bi.slot in ("Weapon", "Offhand"):
        target = wanted_bi             # scan: o modelo é o da posição procurada, não o mais parecido

    # Arma de outro tipo? (ex.: arco numa build de cajado)
    if item.slot in ("Weapon", "Offhand") and target and target.base:
        fam_item = weapon_family(item.item_class) or weapon_family(item.base)
        fam_build = weapon_family(target.base)
        if fam_item and fam_build and fam_item != fam_build:
            ev.reasons.append(("-", f"Tipo de arma diferente: a build usa {target.base} ({fam_build}), "
                                    f"este é {item.item_class}."))
            ev.score = 0
            return ev

    if target is None:
        if target is None and not profile.by_slot.get(item.slot):
            ev.reasons.append(("i", f"A build não define nada para {SLOT_PT.get(item.slot, item.slot)}."))
        return ev

    if target.unique:
        ev.compare_to = f"{target.label}: único {target.unique}"
        ev.reasons.append(("i", f"Nesse slot a build usa o único {target.unique}; um raro só serve até você comprá-lo."))
    else:
        ev.compare_to = f"{target.label}: {target.base}"

    if target.base and item.base and target.base.lower() == item.base.lower():
        ev.reasons.append(("+", f"Mesma base que a build pede ({target.base})."))

    want_slot = {base_key(m.key): m for m in target.mods}
    item_keys = {}
    for m in item.mods:
        item_keys.setdefault(base_key(m.key), m)

    # resistências: quanto do item realmente conta até o teto, dado o que você já tem
    effect = gear.resist_effect(item, replaced) if gear is not None and gear.has_resists else {}

    def res_factor(key):
        els = [e for e in gearmod.mod_elements(key) if e in effect and effect[e][0] > 0]
        if not els:
            return 1.0, ""
        n = sum(effect[e][0] for e in els)
        u = sum(effect[e][1] for e in els)
        f = u / n if n else 1.0
        if f >= 0.99:
            return 1.0, ""
        nomes = "/".join(gearmod.PT[e] for e in els)
        if f <= 0.01:
            return 0.0, f"  (mas {nomes} já está no teto: não conta)"
        return f, f"  (só {u:.0f}% conta: passa do teto de {nomes})"

    points = 0.0
    # Bater 4 dos mods que a build pede no slot (+ algo extra) já é um item excelente;
    # as listas do Mobalytics costumam ter 6+ mods "ideais" que nenhum drop terá todos.
    max_points = 3.0 * min(len(want_slot), 4) + 1.0
    # 1) mods que a build quer NESTE slot
    covered = set()                # mods do guia atendidos por um equivalente
    twins = set()                  # mods de defesa que valem pelo do guia (base pura no lugar da mista, ou o contrário)
    for k, bm in want_slot.items():
        weight = 3.0
        im = item_keys.get(k)
        if not im:
            same = next((x for x in same_defence(k, getattr(profile, "defences", ()))
                         if x in item_keys and x not in want_slot and x not in twins), None)
            if not same:
                continue
            twins.add(same)
            covered.add(k)
            im = item_keys[same]
        f, note = res_factor(k)
        if bm.value and im.value:
            ratio = abs(im.value) / abs(bm.value)
            got = weight * min(1.2, ratio) * f
            tag = "ótimo" if ratio >= 0.9 else ("ok" if ratio >= 0.6 else "fraco")
            ev.reasons.append(("+" if f > 0 else "-",
                               f"{_lbl(im)}  →  a build quer {bm.text} ({tag}, {ratio:.0%} do alvo){note}"))
        else:
            got = weight * f
            ev.reasons.append(("+" if f > 0 else "-", f"{_lbl(im)}  →  a build quer esse mod aqui{note}"))
        points += got

    # 2) mods que a build usa em OUTROS slots ou que são sempre úteis
    for k, im in item_keys.items():
        if k in want_slot or k in twins or im.kind not in ("explicit", "implicit", "rune", "fractured", "desecrated"):
            continue
        w = profile.wanted.get(k)
        f, note = res_factor(k)
        dt = defence_types(k)
        want_def = getattr(profile, "defences", set())
        if not w and dt and want_def:
            if dt & want_def:
                points += 0.6
                ev.reasons.append(("+", f"{_lbl(im)}  →  {def_names(dt & want_def)}, a defesa que você marcou"))
            else:
                ev.reasons.append(("-", f"{_lbl(im)}  →  {def_names(dt)}, defesa que você não marcou"))
            continue
        if w:
            got = (1.0 if w["count"] >= 2 else 0.6) * f
            points += got
            onde = ", ".join(sorted(SLOT_PT.get(s, s) for s in w["slots"]))
            ev.reasons.append(("+" if f > 0 else "-", f"{_lbl(im)}  →  a build usa esse atributo em: {onde}{note}"))
        elif is_resist(k):
            if effect and f > 0:
                # falta resistência: vale mais que "sempre ajuda"
                points += 1.5 * f
                ev.reasons.append(("+", f"{_lbl(im)}  →  ajuda a fechar o que falta de resistência{note}"))
            elif effect:
                ev.reasons.append(("-", f"{_lbl(im)}{note}"))
            else:
                points += 0.8
                ev.reasons.append(("+", f"{_lbl(im)}  →  resistência sempre ajuda a fechar o cap de 75%"))
        elif "movement speed" in k and item.slot == "Boots":
            points += 2
            ev.reasons.append(("+", f"{_lbl(im)}  →  velocidade de movimento é essencial nas botas"))
        elif "to maximum life" in k:
            points += 0.8
            ev.reasons.append(("+", f"{_lbl(im)}  →  vida é sempre útil"))
        elif im.kind == "explicit" and not (im.key == "# to spirit" and gear is not None
                                            and (getattr(gear, "spirit_need", None) or 0) > 0):
            ev.reasons.append(("-", f"{_lbl(im)}  →  não ajuda a build"))

    # 3) defesa da base (armadura / evasão / escudo de energia, ou mista) — elmo, peito, luvas, botas, escudo
    if item.slot in ("Helm", "BodyArmour", "Gloves", "Boots", "Offhand"):
        base_def = defence_types(" ".join(item.properties.keys()))
        want_def = getattr(profile, "defences", set())
        if base_def and want_def:
            good, bad = base_def & want_def, base_def - want_def
            if good and not bad:
                points += 1.0
                ev.reasons.append(("+", f"Base de {def_names(base_def)}: a defesa que você marcou."))
            elif good:
                # parte da defesa da base vai para um tipo que você não marcou: é defesa desperdiçada
                points -= 1.0
                ev.reasons.append(("-", f"Base mista ({def_names(base_def)}): a parte de {def_names(bad)} "
                                        f"você não marcou; uma base de {def_names(good)} rende mais."))
            else:
                points -= 2.0
                ev.reasons.append(("-", f"Base de {def_names(base_def)}; você marcou {def_names(want_def)}."))

    # Spirit: só conta se você preencheu "Spirit que falta" na aba Equipamento
    if gear is not None and getattr(gear, "spirit_need", None) is not None:
        new_sp, old_sp = gearmod.item_spirit(item), gearmod.item_spirit(replaced)
        need_sp = gear.spirit_need_without(replaced)
        if item.slot in gearmod.SPIRIT_SLOTS and gear.spirit_need > 0:
            max_points += 1.5
            if new_sp > 0:
                part = min(1.0, new_sp / need_sp) if need_sp else 1.0
                points += 1.5 * part
                ev.reasons.append(("+", f"+{new_sp:.0f} de Spirit → você precisa de {need_sp:.0f} neste slot "
                                        f"({'cobre tudo' if part >= 1 else f'cobre {part * 100:.0f}%'})."))
            else:
                ev.reasons.append(("i", f"Sem Spirit: faltam {gear.spirit_need:.0f} de Spirit "
                                        f"(peitoral e amuleto podem ter \"+# to Spirit\")."))
        if old_sp > new_sp:
            lost = old_sp - new_sp
            points -= 1.5 * min(1.0, lost / 30)
            ev.reasons.append(("-", f"Trocando, você perde {lost:.0f} de Spirit do item atual "
                                    f"(alguma gema pode ficar sem Spirit)."))

    # trocar o item atual pode derrubar uma resistência que hoje está no teto
    for e, (_n, _u, lost, new_total) in effect.items():
        if lost >= 1:
            points -= lost / 8
            ev.reasons.append(("-", f"Trocando, você perde {lost:.0f}% de {gearmod.PT[e]} "
                                    f"(ficaria em {new_total:.0f}%, abaixo de {gear.targets[e]}%)."))
    # missing mods do slot (os mais importantes)
    missing = [bm.text for k, bm in want_slot.items() if k not in item_keys and k not in covered]
    if missing:
        ev.reasons.append(("i", "Faltam (pela build): " + "; ".join(missing[:4]) + ("…" if len(missing) > 4 else "")))

    if max_points <= 0:
        max_points = 6.0
    ev.score = max(0, min(100, round(points / max_points * 100)))
    return ev


def decide(ev: Evaluation, value_ex: float | None, cfg: dict, pricer=None):
    """Junta avaliação + preço e define o(s) veredito(s)."""
    item = ev.item
    sell_min = float(cfg.get("sell_threshold_exalted", 5))
    good = int(cfg.get("good_score", 55))

    if item.rarity in ("Currency",) or item.item_class in ("Stackable Currency", "Omen", "Socketable",
                                                           "Distilled Emotions", "Essences", "Runes"):
        ev.verdicts.append((KEEP, "#e7c35a"))
        return ev

    if item.rarity == "Gem" or "Gem" in item.item_class:
        if value_ex and value_ex >= sell_min:
            ev.verdicts.append((TRADE, "#e7c35a"))
        else:
            ev.verdicts.append((VENDOR, "#9a9a9a"))
        return ev

    if item.slot == "Jewel" and item.unidentified:
        ev.verdicts.append(("IDENTIFICAR", "#6fb7ff"))
        return ev

    if getattr(ev, "worn", ""):           # nunca mandar vender o que está equipado
        ev.verdicts.append((f"VOCÊ JÁ USA ({ev.worn})", "#4fd16b"))
        return ev

    sw = getattr(ev, "swap", None)        # comparado com cada arma/anel que você usa
    better = ev.current_score is None or ev.score > ev.current_score + 3
    if sw is not None:
        use = sw.level == "good"
    else:
        use = item.is_equipment and ev.score >= good and better
    if getattr(ev, "jewel_use", False) or use:
        ev.verdicts.append((USE, "#4fd16b"))
    elif sw is not None and sw.level == "mid":
        ev.verdicts.append((IMPROVE, "#c9d36b"))

    if value_ex is not None and value_ex >= sell_min:
        if getattr(ev, "build_base", False):       # dá para vender assim ou craftar: quem decide é o avaliador
            ev.verdicts.append((CRAFT, "#e79a4a"))
            ev.reasons.append(("i", "Dá para vender assim ou craftar para você: veja o ⚒ Avaliar craft antes de decidir."))
        ev.verdicts.append((TRADE, "#e7c35a"))
        return ev
    if ev.verdicts:        # serve para a build e não vale muito -> usar
        return ev

    c = getattr(ev, "craft", None)
    if getattr(ev, "build_base", False):
        ev.verdicts.append((CRAFT, "#e79a4a"))
        ev.reasons.append(("i", "É a base que a sua build pede: clique em ⚒ Avaliar craft antes de se desfazer dela."))
        return ev
    if c is not None and c.score >= 55:
        ev.verdicts.append((CRAFT, "#e79a4a"))
        ev.reasons.append(("i", "Boa base: guarde para craftar ou anuncie como base (veja o preço de bases "
                                "parecidas acima). Na dúvida, não desencante."))
        return ev

    # Não serve e não vale: o que fazer com o lixo
    if item.rarity == "Unique":
        ev.verdicts.append((DISENCHANT, "#b58cff"))
        ev.reasons.append(("i", "Único barato: desencante no vendedor ou venda no NPC."))
    elif item.rarity == "Rare":
        ev.verdicts.append((DISENCHANT, "#b58cff"))
        ev.reasons.append(("i", "Raro sem valor: desencante no vendedor (rende fragmentos de Regal)."))
    elif item.rarity == "Magic":
        if item.quality or item.sockets:
            ev.verdicts.append((SALVAGE, "#6fb7ff"))
            ev.reasons.append(("i", "Tem qualidade/soquete: a bancada de Salvage devolve fragmentos de moeda."))
        else:
            ev.verdicts.append((DISENCHANT, "#b58cff"))
            ev.reasons.append(("i", "Mágico sem valor: desencante (fragmentos de Transmutation) ou venda no NPC."))
    else:
        if item.quality or item.sockets:
            ev.verdicts.append((SALVAGE, "#6fb7ff"))
            ev.reasons.append(("i", "Base normal com qualidade/soquete: vale mais na bancada de Salvage."))
        else:
            ev.verdicts.append((VENDOR, "#9a9a9a"))
    return ev


def _lbl(m):
    """Texto do mod + tier: posição entre os tiers possíveis nessa base (1º = melhor), pelos dados do PoB."""
    if getattr(m, "rank", None):
        return f"{m.text} ({m.rank}º de {m.ranks} tiers)"
    return f"{m.text} (T{m.tier})" if m.tier else m.text

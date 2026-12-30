"""Avaliador de craft: a cada currency usada, vale continuar neste item ou é melhor começar outra base?

1. Mede no Path of Building quanto cada mod possível nesta base rende no SEU personagem (Model).
2. Simula o resto do craft muitas vezes, para cada próximo passo (transmutar, augment, essência, exalted, osso).
3. Compara "ex por acerto" de continuar com o de recomeçar numa base branca igual. Acerto = o item pronto
   (20% de qualidade e a mesma runa) ganhar da arma/peça que você usa.

O jogo não publica o peso dos mods: a conta supõe a mesma chance para cada família de mod, então é estimativa.
"""
import random
import re
from dataclasses import dataclass, field, replace

import craft
import evaluator
import gear as gearmod
import mod_tiers
import pob_calc
import weapon_roles
from build_loader import defence_types, def_names
from modtext import base_key

GO, STOP, DONE, INFO = "good", "bad", "good", "mid"
SAMPLES = 1000
EX_PER_GAIN = 2.0                     # quanto vale pagar por cada ponto de ganho a mais no item pronto
MIN_CHANCE = 0.05                     # menos que isso não vale nem com currency barata
MIN_GAIN = 3
GOOD = 8                              # ganho a partir do qual um mod é bom
OPTIONS = 3                           # opções que o Well of Souls mostra
ECHOES = "Omen of Abyssal Echoes"
EXTRA = "PrefixSuffixAllowed"          # Potent Liquid Contempt
# nível mínimo de mod de cada orb (poe2db, dezembro de 2026)
MIN_LEVEL = {"Greater Orb of Transmutation": 44, "Perfect Orb of Transmutation": 70,
             "Greater Orb of Augmentation": 44, "Perfect Orb of Augmentation": 70,
             "Greater Regal Orb": 35, "Perfect Regal Orb": 50, "Greater Exalted Orb": 35, "Perfect Exalted Orb": 50,
             "Greater Chaos Orb": 35, "Perfect Chaos Orb": 50, "Ancient": 40}
BONE = {"Weapon": "Preserved Jawbone", "Quiver": "Preserved Jawbone", "Ring": "Preserved Collarbone",
        "Amulet": "Preserved Collarbone", "Belt": "Preserved Collarbone"}         # o resto (armadura): Rib
SWAP_ESSENCES = ("Essence of Hysteria", "Essence of Delirium", "Essence of Horror", "Essence of Insanity",
                 "Essence of the Abyss", "Essence of the Breach", "Essence of the Sanguar", "Bloodbound Essence")
# Essências e Alloys põem um mod "crafted", e cada item só pode ter um (o jogo recusa a segunda).
# Verisium: tira um mod ao acaso e garante este (poe2db, dezembro de 2026); tipo de base -> mod no PoB
_MARTIAL = ("One Hand Sword", "One Hand Axe", "One Hand Mace", "Two Hand Sword", "Two Hand Axe", "Two Hand Mace", "Spear",
            "Bow", "Warstaff", "Dagger", "Crossbow", "Flail", "Talisman")
_CASTER = ("Staff", "Wand", "Sceptre")
_each = lambda types, mod: dict.fromkeys(types, mod)
ALLOYS = {
    "Sovereign Alloy": {**_each(_MARTIAL + _CASTER, "AlloyEffectOfSocketedAugments1"),
                        **_each(("Helmet", "Body Armour", "Gloves", "Boots", "Shield", "Focus"), "AlloyLocalWardIncreasePercent1"),
                        **_each(("Ring", "Amulet", "Belt"), "AlloyEffectOfResistanceMods1")},
    "Celestial Alloy": {**_each(("Staff", "Wand"), "AlloySpellLevelManaHybrid1"), **_each(_MARTIAL, "AlloyAccuracyCritChanceHybrid1")},
    "Transcendent Alloy": {"Staff": "AlloyCastSpeedDamageAsExtraColdHybrid1",
                           **_each(("Wand", "Focus"), "AlloyCastSpeedDamageAsExtraColdHybridOneHand1"),
                           **_each(_MARTIAL, "AlloyAttributeIncreasedLocalPhysicalDamageHybrid1")},
    "The Runefather's Alloy": {**_each(("One Hand Mace", "Two Hand Mace"), "AlloyRetainGlory1"), "Warstaff": "AlloyBellLimit1",
                               "Spear": "AlloyMeleeStrikeRange1", "Talisman": "AlloyLightningDamageIgnites1"},
    "The Runebinder's Alloy": {"Staff": "AlloyNaturesArchon1", "Wand": "AlloyElementalSkillLimit1",
                               "Sceptre": "AlloyPuppeteerStacks1", "Crossbow": "AlloyBallistaLimit1", "Bow": "AlloyMarkEffect"},
    "Runic Alloy": {"Ring": "AlloyMaximumRunicWard1", "Amulet": "AlloyMaximumRunicWardPercent1", "Belt": "AlloyRunicWardRechargeRate1"},
    "Adaptive Alloy": {"Staff": "AlloyDamageAsExtraFireTwoHandWhileMissingRunicWard1",
                       "Wand": "AlloyDamageAsExtraFireWhileMissingRunicWard1", "Gloves": "AlloyAttackSpeedIfMissingWardRecently1"},
    "Protective Alloy": {**_each(_MARTIAL + _CASTER, "AlloyMaximumRunicWardWeapon1"), "Belt": "AlloyRecoverRunicWardOnCharmUse1",
                         "Shield": "AlloyRunicWardOnBlock1"},
    "Expansive Alloy": {"Gloves": "AlloyRemnantPickupRange1", "Body Armour": "AlloyPresenceAreaOfEffect1",
                        "Helmet": "AlloyManaCostEfficiency1", "Boots": "AlloyTemporaryMinionSkillLimit1"},
    "Swift Alloy": {"Gloves": "AlloyCastSpeedGloves1", "Ring": "AlloyAttackSpeedRing1",
                    **_each(("Shield", "Focus"), "AlloyTotemPlacementSpeed1")},
    "Cyclonic Alloy": {"Body Armour": "AlloyReducedSlowPotency1", "Boots": "AlloySkillEffectDuration1",
                       "Gloves": "AlloyDamagingAilmentDuration1", "Helmet": "AlloyArchonDuration1"},
    "Prismatic Alloy": {"Gloves": "AlloyElementalPenetration1", **_each(_MARTIAL, "AlloyAilmentMagnitude1"),
                        **_each(("Staff", "Wand", "Focus"), "AlloyExposureEffect1"),
                        "Sceptre": "AlloyMinionDamagingAilmentMagnitude1"},
    "Mystic Alloy": {"Helmet": "AlloySpellAreaOfEffect1", "Gloves": "AlloyAttackAreaOfEffect1", "Boots": "AlloySpiritOnBoots1",
                     "Quiver": "AlloyChanceToChain1", **_each(_CASTER, "AlloyMaximumElementalInfusions1")},
}
# Forgemark (liga Conquerors): VOCÊ escolhe o mod que sai; no Reforging Bench ele vira outro ao acaso, fraturado.
# Não funciona em item que já tem mod fraturado. (nome, nível mínimo do mod, item level máximo)
_IRON = (("Crimson Iron", 1, 64), ("Sanguine Iron", 35, 100), ("Sovereign Iron", 50, 100))
_GOLD = (("Vermilion Gold", 1, 64), ("Auric Gold", 35, 100), ("Eternal Gold", 50, 100))
_HIDE = (("Scarlet Hide", 1, 64), ("Incurable Hide", 35, 100), ("Undying Hide", 50, 100))
FORGE = {"Weapon": _IRON, "Quiver": _IRON, "Ring": _GOLD, "Amulet": _GOLD}          # armadura e cinto: _HIDE
MIN_LEVEL.update({n: lv for t in (_IRON, _GOLD, _HIDE) for n, lv, _m in t})
# omens que garantem um mod do lorde entre as opções do Well of Souls (só arma e joalheria)
LORDS = {"Omen of the Sovereign": "Ulaman", "Omen of the Liege": "Amanamu", "Omen of the Blackblooded": "Kurgal"}
_VALUES = (0.1, 0.3, 0.5, 0.7, 0.9)
_NO_QUALITY = ("Rings", "Amulets", "Belts", "Jewels")
_STATS = ("dps", "life", "es", "ehp", "fire", "cold", "lightning", "chaos", "mana", "spirit", "movement")
_RANGE = re.compile(r"\((-?[\d.]+)-(-?[\d.]+)\)")
_ELE = ("fire", "cold", "lightning")
_RES, _POOL = ("fire", "cold", "lightning", "chaos"), ("life", "es")
_ADDS = re.compile(r"^adds ([\d.]+) to ([\d.]+) (physical|fire|cold|lightning) damage$", re.I)
_PINC = re.compile(r"^([\d.]+)% increased physical damage$", re.I)


_ONE_CRAFTED = " (o jogo recusa se o item já levou essência ou Alloy)"


class Stale(Exception):
    """O item mudou no meio da conta."""


def price(name):
    try:
        return craft.PRICE(name) if craft.PRICE else None
    except Exception:
        return None


# ---------------------------------------------------------------- mods possíveis na base
@dataclass
class Family:
    side: str                     # prefix / suffix
    group: str
    tiers: list                   # [(nível, [textos])], do melhor para o pior
    keys: set
    lord: str = ""                # Ulaman / Amanamu / Kurgal (só no Well of Souls)

    def allowed(self, min_level):
        """Tiers que o orb pode dar. Família toda abaixo do mínimo: continua saindo, no melhor tier dela."""
        return [t for t in self.tiers if t[0] >= min_level] or self.tiers[:1]


def families(base, ilvl):
    tags, out = mod_tiers.base_tags(base), {}
    for e in mod_tiers.mods_for(base):
        if e["level"] > ilvl or mod_tiers._weight(e, tags) <= 0:
            continue
        f = out.setdefault((e["type"], e["group"]), Family(e["type"], e["group"], [], set()))
        f.tiers.append((e["level"], e.get("texts") or []))
        f.keys |= {base_key(k) for k in e["keys"]}
    for f in out.values():
        f.tiers.sort(key=lambda t: -t[0])
    return out


def abyss_families(base, ilvl):
    """Mods exclusivos do Well of Souls que podem sair nesta base."""
    tags, out = mod_tiers.base_tags(base), {}
    for e in mod_tiers.abyss_mods():
        if e["level"] <= ilvl and mod_tiers._weight(e, tags) > 0:
            out[(e["type"], e["group"])] = Family(e["type"], e["group"], [(e["level"], e["texts"])],
                                                  {base_key(k) for k in e["keys"]},
                                                  next((x for x in LORDS.values() if x in e["affix"]), ""))
    return out


# condições que o PoB não liga sozinho: mede o mod sem elas e avisa que depende
_COND = re.compile(r" (while Surrounded|if you have used a skill from Ready Stance Recently|"
                   r"while at least \d+ Buried Blades are in your Presence|while you have a Totem)$", re.I)


_HALF = re.compile(r" while Surrounded$", re.I)   # comum no mapa, raro em boss: conta pela metade
_WHEN = (("surrounded", "cercado de inimigos"), ("ready stance", "logo depois de usar skill em Ready Stance"),
         ("buried blades", "com 5 Buried Blades perto"), ("totem", "com um totem ativo"))


def roll(texts, t=0.5):
    """Textos do tier com os números no ponto t (0..1) da faixa."""
    def num(m):
        a, b = float(m.group(1)), float(m.group(2))
        v = a + (b - a) * t
        return f"{v:.2f}".rstrip("0").rstrip(".") if any("." in g for g in m.groups()) else str(round(v))
    return [_RANGE.sub(num, x) for x in texts]


@dataclass
class Affix:
    side: str
    group: str
    lines: list
    desecrated: bool = False
    fractured: bool = False
    crafted: bool = False         # veio de essência ou Alloy: o jogo só aceita um por item
    level: int = 1                # nível do mod (para o Omen of Whittling)
    eff: tuple = field(default=None, repr=False, compare=False)       # efeito já calculado (Model.effect)


def affixes(item):
    """Os mods do item agrupados: um mod de duas linhas (físico + accuracy) é um só."""
    out, last, fams = [], None, None
    for m in item.mods:
        if m.kind not in ("explicit", "fractured", "desecrated", "crafted"):
            continue
        e = mod_tiers.find_entry(m, item.base)
        key = (m.key or "").replace(" (local)", "")
        same = last and last[0] is not None and e is not None and last[0]["id"] == e["id"] and key not in last[1]
        if same:
            out[-1].lines.append(m.text)
            last[1].add(key)
            continue
        side = m.affix if m.affix in ("prefix", "suffix") else (e["type"] if e else "")
        group = e["group"] if e else "?" + key
        if e is None:                      # sem o nome do afixo e com valor fora da tabela: acha a família pelo texto
            fams = fams or families(item.base, 100)
            f = next((f for f in fams.values() if f.keys == {base_key(key)} and side in ("", f.side)), None)
            if f:
                side, group = f.side, f.group
        out.append(Affix(side, group, [m.text], m.kind == "desecrated", m.kind == "fractured",
                         m.kind == "crafted" or m.affix_name in ("Verisium", "of the Stars", "Essences", "of the Essence",
                                                                           "Delirious", "of Delirium")))
        last = (e, {key})
    return out


# ---------------------------------------------------------------- quanto cada mod rende no personagem
class Model:
    """Aproxima a conta do PoB para uma base numa posição: ~40 cálculos de verdade, depois é instantâneo."""
    GOOD, MIN_GAIN, STEP, EX_PER_GAIN, CAP = GOOD, MIN_GAIN, 1, EX_PER_GAIN, 3      # joia usa outros (craft_jewel)
    DUO = None                    # DPS de hoje e desta base sem mods, [boss, cercado], se um dos dois usa "cercado"
    MORE = 1                      # quanto o item que já ganha precisa melhorar para valer continuar
    ONE_CRAFTED = _ONE_CRAFTED

    def __init__(self, item, cur, pos, calc, skill=None, check=lambda: None):
        self.base, self.ilvl = item.base, item.item_level or 0
        self.calc, self.pos, self.skill, self.check = calc, pos, skill, check
        self.fam = families(item.base, self.ilvl)
        self.abyss = {k: f for k, f in abyss_families(item.base, self.ilvl).items() if k not in self.fam}
        self.weapon = item.slot == "Weapon"
        runes = [re.sub(r"\{[^}]*\}", "", ln).strip() for ln in (cur.raw or "").splitlines() if "{rune}" in ln] \
            if cur is not None and cur.slot == item.slot and item.slot in ("Weapon", "Offhand") else []
        self.runes = runes
        self.cls = item.item_class
        self.implicits = [m.text for m in item.mods if m.kind == "implicit"]
        self.empty = self.ask([])
        self.cur, self.fast, self.DUO = self._base, (None,), self._duo
        self.essences = self._essences()
        self._measure()
        ctx = [Affix("prefix", "ctx", self.ctx)] if self.ctx else []
        rank = sorted(((self.gain(ctx + [Affix(f.side, f.group, roll(f.tiers[0][1], 1.0))]), i, f)
                       for i, f in enumerate(self.fam.values())), key=lambda x: (-x[0], x[1]))
        self.top = {s: [Affix(f.side, f.group, roll(f.tiers[0][1], 1.0)) for _g, _i, f in rank if f.side == s][:6]
                    for s in ("prefix", "suffix")}

    def _essences(self):
        """[(nome, "up" mágico→raro / "swap" troca um mod do raro, Family, textos)] das essências desta base."""
        src = mod_tiers.POB_DATA / "Essence.lua"
        b = craft.all_bases().get(self.base) or {}
        typ = "Warstaff" if b.get("sub") == "Warstaff" else b.get("type", "")
        self.extra = {}                    # mods que só a essência dá
        if not src.exists() or not typ:
            return []
        by_id, out = {e["id"]: e for e in mod_tiers.mods()}, []
        for name, mods in re.findall(r'name = "([^"]+)".*?mods = \{([^}]*)\}', src.read_text(encoding="utf-8", errors="ignore")):
            mid = re.search(r'\["' + re.escape(typ) + r'"\] = "([^"]+)"', mods)
            e = by_id.get(mid.group(1)) if mid else None
            if not e or not e.get("texts") or e["type"] not in ("prefix", "suffix"):
                continue
            key = (e["type"], e["group"])
            f = self.fam.get(key) or self.extra.get(key)
            if f is None:
                f = self.extra[key] = Family(*key, [(e["level"], e["texts"])], {base_key(k) for k in e["keys"]})
            out.append((name, "swap" if name.startswith("Perfect ") or name in SWAP_ESSENCES else "up", f, e["texts"]))
        for name, table in ALLOYS.items():
            e = by_id.get(table.get(typ))
            if e:
                key = (e["type"], e["group"])
                f = self.extra.setdefault(key, Family(*key, [(e["level"], e["texts"])], {base_key(k) for k in e["keys"]}))
                out.append((name, "swap", f, e["texts"]))
        return out

    def prepare(self, affs):
        return affs

    def learn(self, affs):
        """Mede os mods do item que não estão entre os possíveis da base (essência antiga, liga passada...)."""
        for a in affs:
            rest = [x for x in a.lines if not self._damage(x)]
            if rest and (a.side, a.group) not in self.unit:
                self.unit[(a.side, a.group)] = self._unit(rest)

    def text(self, lines, base=None, implicits=None):
        out = [f"Item Class: {self.cls}", "Rarity: Rare", "Teste Craft", base or self.base, "--------"]
        if self.cls not in _NO_QUALITY:
            out += ["Quality: +20% (augmented)", "--------", "Sockets: S S", "--------"]
        out += [f"Item Level: {max(self.ilvl, 1)}", "--------"]
        if self.runes:
            out += [r + " (rune)" for r in self.runes] + ["--------"]
        imp = self.implicits if implicits is None else implicits
        if imp:
            out += [i + " (implicit)" for i in imp] + ["--------"]
        return "\n".join(out + list(lines))

    def ask(self, lines, **k):
        self.check()
        res = self.calc.compare(self.text(lines, **k), timeout=8, slot=self.pos, skill=self.skill)
        if not res or not res.get("slots"):
            raise RuntimeError("o PoB não respondeu")
        s = res["slots"][0]
        self._base = s.get("base") or res["base"]
        four = s.get("surround")
        self._duo = [float(x or 0) for x in four] if four else None
        return {k_: float(s["stats"].get(k_) or 0) for k_ in _STATS}

    def _measure(self):
        d0 = self.empty["dps"]
        self.pbase = self.pflat = 0.0
        self.ele = dict.fromkeys(_ELE, 0.0)
        if self.weapon and d0 > 0:
            self.pbase = (self.ask(["100% increased Physical Damage"])["dps"] - d0)          # base física em DPS
            self.pflat = (self.ask(["Adds 50 to 50 Physical Damage"])["dps"] - d0) / 50
            for e in _ELE:
                self.ele[e] = (self.ask([f"Adds 50 to 50 {e.title()} Damage"])["dps"] - d0) / 50
        # os outros mods multiplicam o dano: medidos numa arma já com físico, como vai ficar no fim
        self.ctx = ["130% increased Physical Damage", "Adds 25 to 40 Physical Damage"] if self.pbase > 0 else []
        ref = self.ask(self.ctx) if self.ctx else self.empty
        self.unit = {}                # família -> (valor medido, fator de DPS, {stat: soma})
        self.ref = ref
        for key, f in [*self.fam.items(), *self.extra.items(), *self.abyss.items()]:
            rest = [x for x in roll(f.tiers[0][1]) if not self._damage(x)]
            if rest:
                self.unit[key] = self._unit(rest)

    def _unit(self, rest):
        """(tamanho, multiplicador de DPS, somas nos outros stats) do mod."""
        if any(_HALF.search(x) for x in rest):
            size, mult, add = self._unit([_HALF.sub("", x) for x in rest])
            return size, 1 + (mult - 1) / 2, {k: v / 2 for k, v in add.items()}
        got, ref = self.ask(self.ctx + rest), self.ref
        add = {k: got[k] - ref[k] for k in _STATS if k != "dps" and abs(got[k] - ref[k]) > 0.01}
        return self._size(rest), got["dps"] / ref["dps"] if ref["dps"] > 0 else 1.0, add

    def _damage(self, line):
        """(tipo, valor) das linhas que somam direto no dano da arma; None para as outras."""
        if not self.weapon or self.pbase <= 0:
            return None
        m = _PINC.match(line)
        if m:
            return "pinc", float(m.group(1)) / 100
        m = _ADDS.match(line)
        if m:
            return m.group(3).lower(), (float(m.group(1)) + float(m.group(2))) / 2
        return None

    @staticmethod
    def _size(lines):
        n = re.search(r"\d+(?:\.\d+)?", lines[0]) if lines else None
        return float(n.group(0)) if n else 1.0

    def duel(self, affs):
        """DPS contra um boss sozinho e cercado de inimigos, quando a sua arma ou esta tem mod de "cercado"."""
        half = [a for a in affs if any(_HALF.search(x) for x in a.lines)]
        if not self.DUO and not half:
            return []
        b1, e1, b2, e2 = self.DUO or [self.cur["dps"], self.empty["dps"]] * 2
        mid = (e1 + e2) / 2
        if not mid:
            return []
        new, full = self.stats([a for a in affs if a not in half])["dps"], 1.0
        for a in half:
            full *= 1 + 2 * ((a.eff or self.effect(a))[3] - 1)
        txt = pob_calc.surround_text([b1, new * e1 / mid, b2, new * full * e2 / mid])
        return [("mid", f"DPS contra {txt}. A conta usa a média dos dois.")] if txt else []

    def hint(self, a):
        """Explicação própria para um mod que não se mede sozinho."""
        return ""

    def summary(self, res, slot=None):
        return pob_calc.summary(res, slot)

    def stats(self, affs):
        """Resultado previsto do personagem com esse conjunto de mods (e o acabamento)."""
        out = dict(self.empty)
        inc = flat = ele = 0.0
        mult = 1.0
        for a in affs:
            i, f, e, m, add = a.eff or self.effect(a)
            inc += i
            flat += f
            ele += e
            mult *= m
            for k, v in add:
                out[k] += v
        fixed = self.empty["dps"] - self.pbase
        out["dps"] = max(0.0, fixed + (self.pbase + self.pflat * flat) * (1 + inc) + ele) * mult
        return out

    def effect(self, a):
        """(físico %, físico fixo, elemental em DPS, multiplicador, somas nos outros stats) do mod; guardado nele."""
        inc = flat = ele = 0.0
        mult, add, rest = 1.0, (), []
        for ln in a.lines:
            d = self._damage(ln)
            if d is None:
                rest.append(ln)
            elif d[0] == "pinc":
                inc += d[1]
            elif d[0] == "physical":
                flat += d[1]
            else:
                ele += d[1] * self.ele[d[0]]
        u = self.unit.get((a.side, a.group))
        if rest and u and u[0]:
            r = min(1.5, self._size(rest) / u[0])
            mult = max(0.05, u[1]) ** r
            add = tuple((k, v * r) for k, v in u[2].items())
        a.eff = (inc, flat, ele, mult, add)
        return a.eff

    def gain(self, affs):
        """pob_calc.gain(base = o que você usa) feito direto aqui: é chamado centenas de milhares de vezes."""
        w = pob_calc._WEIGHTS.get(pob_calc.FOCUS) or pob_calc._WEIGHTS["equilibrado"]
        if self.fast[0] is not w:
            b, e = self.cur, self.empty
            self.fast = (w, b["dps"], b["life"] + b["es"], e["life"] + e["es"], b["ehp"], e["ehp"],
                         sum((d if d >= 0 else 0) * w[2][0] + (d if d < 0 else 0) * w[2][1]
                             for d in (e[k] - b[k] for k in _RES)), e["dps"] - self.pbase, b["movement"], e["movement"])
        _w, dps0, pool0, pool, ehp0, ehp, res, fixed, mov0, mov = self.fast
        inc = flat = ele = 0.0
        mult, more = 1.0, None
        for a in affs:
            i, f, e, m, add = a.eff or self.effect(a)
            inc += i
            flat += f
            ele += e
            mult *= m
            for k, v in add:
                if k in _POOL:
                    pool += v
                elif k == "ehp":
                    ehp += v
                elif k == "movement":
                    mov += v
                elif k in _RES:
                    more = more or {}
                    more[k] = more.get(k, 0.0) + v
        out = 0.0
        if dps0:
            d = (max(0.0, fixed + (self.pbase + self.pflat * flat) * (1 + inc) + ele) * mult / dps0 - 1) * 100
            out += d * w[0][d < 0]
        if pool0:
            d = (pool / pool0 - 1) * 100
            out += d * w[1][d < 0]
        if ehp0:
            d = (ehp / ehp0 - 1) * 100
            out += d * w[3][d < 0]
        if mov0:
            d = (mov / mov0 - 1) * 100
            out += d * w[4][d < 0]
        if more:
            res = 0.0
            for k in _RES:
                d = self.empty[k] + more.get(k, 0.0) - self.cur[k]
                res += d * w[2][d < 0]
        return out + res

    def best(self, st):
        """O melhor ganho que ainda dá para ter, enchendo o item com os melhores mods."""
        have = {a.group for a in st.affs}
        extra = []
        for side in ("prefix", "suffix"):
            extra += [x for x in self.top[side] if x.group not in have][:st.free(side)]
        return self.gain(st.affs + extra)

    def value(self, key, have=()):
        """(ganho, texto) da família no melhor tier do ilvl, em cima do que o item já tem."""
        f = self.fam[key]
        ctx = [Affix("prefix", "ctx", self.ctx)] if self.ctx and not have else list(have)
        a, b = self.stats(ctx), self.stats(ctx + [Affix(f.side, f.group, roll(f.tiers[0][1]))])
        s = {"base": a, "stats": b}
        return pob_calc.gain({"base": a}, s), self.summary({"base": a}, s)


# ---------------------------------------------------------------- currencies de craft
@dataclass
class State:
    rarity: str
    affs: list
    cap: int = 3                  # prefixos e sufixos de um raro (joia: 2)

    def free(self, side):
        n = self.cap if self.rarity == "Rare" else 1
        for a in self.affs:
            if a.side == side:
                n -= 1
            elif a.group == EXTRA:         # "+1 Suffix Modifier allowed" é um prefixo, e vice-versa
                n += 1
        return n if n > 0 else 0

    @property
    def open(self):
        return self.free("prefix") + self.free("suffix")

    def copy(self):
        return State(self.rarity, list(self.affs), self.cap)


@dataclass(frozen=True)
class Move:
    """Uma currency (com o omen, se tiver) usada no item."""
    kind: str                     # trans / alch / aug / regal / ess / exalt / bone / perfect / forge / chaos / annul / putrid
    name: str
    side: str = ""                # lado forçado pelo omen
    omen: str = ""
    how: str = ""                 # greater (2 mods) / echoes / lowest / desecrated / nome do lorde

    @property
    def cost(self):
        c, o = price(self.name), price(self.omen) if self.omen else 0.0
        return None if c is None or o is None else c + o

    @property
    def label(self):
        t = (self.omen + " + " if self.omen else "") + self.name
        return t + (" no Well of Souls" if self.kind == "bone" else " + Reforging Bench" if self.kind == "forge" else "")


def _moves(slot, ilvl):
    """Todas as currencies que mexem nos mods deste tipo de item, por etapa, só as que têm preço."""
    if slot == "Jewel":
        import craft_jewel
        return craft_jewel.moves()
    both = lambda a, b: ((a, "prefix"), (b, "suffix"))
    bone = BONE.get(slot, "Preserved Rib").split()[1]
    bones = [f"Preserved {bone}", f"Ancient {bone}"] + ([f"Gnawed {bone}"] if ilvl <= 64 else [])
    ex = ("Exalted Orb", "Greater Exalted Orb", "Perfect Exalted Orb")
    out = {
        "start": [Move("trans", n) for n in ("Orb of Transmutation", "Greater Orb of Transmutation",
                                             "Perfect Orb of Transmutation")] + [Move("alch", "Orb of Alchemy")]
        + [Move("alch", "Orb of Alchemy", s, o) for o, s in both("Omen of Sinistral Alchemy", "Omen of Dextral Alchemy")],
        "aug": [Move("aug", n) for n in ("Orb of Augmentation", "Greater Orb of Augmentation",
                                         "Perfect Orb of Augmentation")],
        "rare": [Move("regal", n) for n in ("Regal Orb", "Greater Regal Orb", "Perfect Regal Orb")]
        + [Move("regal", "Greater Regal Orb", s, o) for o, s in both("Omen of Sinistral Coronation",
                                                                     "Omen of Dextral Coronation")],
        "exalt": [Move("exalt", n) for n in ex]
        + [Move("exalt", n, "", "Omen of Greater Exaltation", "greater") for n in ex[1:]]
        + [Move("exalt", n, s, o) for n in ex[1:] for o, s in both("Omen of Sinistral Exaltation",
                                                                   "Omen of Dextral Exaltation")],
        "bone": [Move("bone", n) for n in bones]
        + [Move("bone", bones[0], s, o) for o, s in both("Omen of Sinistral Necromancy", "Omen of Dextral Necromancy")]
        + [Move("bone", bones[0], "", ECHOES, "echoes")]
        + [Move("bone", bones[0], "", o, lord) for o, lord in LORDS.items() if slot in BONE and slot != "Quiver"],
        "fix": [Move("annul", "Orb of Annulment")]
        + [Move("annul", "Orb of Annulment", s, o) for o, s in both("Omen of Sinistral Annulment",
                                                                    "Omen of Dextral Annulment")]
        + [Move("annul", "Orb of Annulment", "", "Omen of Light", "desecrated")]
        + [Move("chaos", n) for n in ("Chaos Orb", "Greater Chaos Orb", "Perfect Chaos Orb")]
        + [Move("chaos", "Greater Chaos Orb", s, o) for o, s in both("Omen of Sinistral Erasure",
                                                                     "Omen of Dextral Erasure")]
        + [Move("chaos", "Greater Chaos Orb", "", "Omen of Whittling", "lowest")]
        + [Move("forge", n) for n, _lv, top in FORGE.get(slot, _HIDE) if ilvl <= top],
    }
    return {k: [m for m in v if m.cost is not None] for k, v in out.items()}


@dataclass(frozen=True)
class Plan:
    """Um caminho: o que usar em cada etapa do craft."""
    start: Move = None
    aug: Move = None              # None = não usa
    rare: Move = None
    emo: Move = None              # joia: emotion usada logo que vira rara (a que muda o limite de mods)
    exalt: Move = None
    exalt_n: int = 6              # quantos exalted no máximo (0 = para antes de encher)
    bone: Move = None
    fix: Move = None              # conserto no fim: tira um mod ruim


class Sim:
    """Simula os caminhos e procura o melhor a partir do estado do item."""

    def __init__(self, model, slot, rng):
        self.m, self.rng = model, rng
        self.fams, self.abyss = list(model.fam.values()), list(model.abyss.values())
        self.moves = _moves(slot, model.ilvl)
        self.made, self.cost, self.pools, self.lords = {}, {}, {}, {}
        up, perfect = [], []
        for name, kind, f, texts in model.essences:
            g = model.gain([Affix("prefix", "ctx", model.ctx), Affix(f.side, f.group, roll(texts))])
            mv = Move("ess" if kind == "up" else "perfect", name)
            if mv.cost is not None:
                (up if kind == "up" else perfect).append((g, mv, f, texts))
        base = model.gain([Affix("prefix", "ctx", model.ctx)]) if model.ctx else model.gain([])
        self.ess = {}
        for _g, mv, f, texts in up + perfect:                    # emotion pode ter duas saídas (prefixo ou sufixo)
            self.ess.setdefault(mv.name, []).append((f, texts))
        self.moves["emo"] = []
        if slot == "Jewel":
            self.moves["emo"] = [mv for _g, mv, f, _t in perfect if f.group == EXTRA][:1]
            keep = {mv: g for g, mv, f, _t in perfect if f.group != EXTRA and (g > base + model.STEP or f.group.startswith("Local"))}
            self.moves["fix"] += sorted(keep, key=lambda x: -keep[x])
            perfect = []
        up = [x for x in up if x[0] > base + 1]
        up = [x for x in up if not any(y[0] >= x[0] and y[1].cost < x[1].cost for y in up)]      # pior e mais cara: fora
        self.moves["rare"] += [x[1] for x in sorted(up, key=lambda x: -x[0])[:8]]
        for _g, mv, f, _t in sorted((x for x in perfect if x[0] > base + 1), key=lambda x: -x[0])[:8]:
            opts = [mv, Move("perfect", mv.name, "prefix", "Omen of Sinistral Crystallisation"),
                    Move("perfect", mv.name, "suffix", "Omen of Dextral Crystallisation")]
            self.moves["fix"] += [x for x in opts if x.cost is not None]

        # omen do lorde só entra se algum mod dele render na build (senão empata com o osso puro)
        ctx = [Affix("prefix", "ctx", model.ctx)] if model.ctx else []
        lords = {f.lord for f in self.abyss
                 if model.gain(ctx + [Affix(f.side, f.group, roll(f.tiers[0][1]))]) >= base + model.GOOD / 2}
        self.moves["bone"] = [x for x in self.moves["bone"] if x.omen not in LORDS or x.how in lords]

    # ---- sorteios
    def pool(self, st, side="", fams=None):
        ok = tuple(s for s in ("prefix", "suffix") if (not side or side == s) and st.free(s) > 0)
        src = self.fams if fams is None else fams
        key = (id(src), ok, frozenset(a.group for a in st.affs))
        got = self.pools.get(key)
        if got is None:                    # a lista de origem fica guardada junto: o id dela não pode ser reusado
            got = self.pools[key] = (src, [f for f in src if f.side in ok and f.group not in key[2]])
        return got[1]

    def draw(self, st, min_level, side="", fams=None):
        pool = self.pool(st, side, fams)
        if not pool:
            return None
        rnd = self.rng.random              # int(random * n): bem mais rápido que choice()
        f = pool[int(rnd() * len(pool))]
        k = (f.side, f.group, min_level)
        if k not in self.made:             # os mods são criados uma vez (5 valores por tier) e reaproveitados
            self.made[k] = [[Affix(f.side, f.group, roll(texts, v), level=lv) for v in _VALUES]
                            for lv, texts in f.allowed(min_level)]
        tiers = self.made[k]
        vals = tiers[int(rnd() * len(tiers))]
        return vals[int(rnd() * len(vals))]

    def essence_mod(self, name, st=None):
        """O mod garantido (com duas saídas, uma que caiba no item)."""
        if name not in self.made:
            self.made[name] = [[Affix(f.side, f.group, roll(texts, v), fractured=f.group == EXTRA, crafted=True,
                                      level=f.tiers[0][0]) for v in _VALUES] for f, texts in self.ess[name]]
        opts = self.made[name]
        if len(opts) > 1:
            opts = [self.rng.choice([o for o in opts if st is None or st.free(o[0].side)] or opts)]
        return self.rng.choice(opts[0])

    def add(self, st, min_level, side=""):
        a = self.draw(st, min_level, side)
        if a:
            st.affs.append(a)

    def removable(self, st, mv):
        """Mods que esta currency pode tirar."""
        out = [a for a in st.affs if not a.fractured and mv.side in ("", a.side)]
        if mv.how == "desecrated":
            out = [a for a in out if a.desecrated]
        elif mv.how == "lowest" and out:
            low = min(a.level for a in out)
            out = [a for a in out if a.level == low]
        if mv.kind == "perfect":           # precisa sobrar lugar para o mod garantido
            fs = [f for f, _t in self.ess[mv.name]]
            if any(a.crafted or a.group == f.group for a in st.affs for f in fs):
                return []                  # "This item already has a crafted Mod"
            if not any(st.free(f.side) for f in fs):
                out = [a for a in out if any(a.side == f.side for f in fs)]
        elif mv.kind == "putrid" and (st.open or len(out) < len(st.affs)):
            return []                      # só com a joia cheia; o que é fraturado ficaria
        elif mv.kind == "bone":
            out = [a for a in out if not a.desecrated]
        elif mv.kind == "forge":           # você escolhe: sai o que rende menos
            out = [] if any(a.fractured for a in st.affs) else [a for a in out if not a.desecrated]
            if out:
                out = [max(out, key=lambda a: self.m.gain([x for x in st.affs if x is not a]))]
        return out

    def desecrate(self, st, mv):
        """Osso + Well of Souls: opções do mesmo lado, fica a melhor. Item cheio perde um mod ao acaso."""
        if not st.open:
            out = self.removable(st, mv)
            if not out:
                return
            st.affs.remove(self.rng.choice(out))
        sides = [s for s in ("prefix", "suffix") if st.free(s) and mv.side in ("", s)]
        if not sides:
            return
        s = self.rng.choice(sides)
        self.reveal(st, MIN_LEVEL.get(mv.name.split()[0], 1), s, mv.how)

    def reveal(self, st, min_level, side, how=""):
        """3 opções no Well of Souls, fica a melhor: uma exclusiva do abismo (foi assim nas revelações vistas) e as
        outras comuns. echoes: se nenhuma for boa, troca as 3 uma vez. Nome do lorde: a do abismo é dele."""
        now = self.m.gain(st.affs)
        if how not in self.lords:
            self.lords[how] = [f for f in self.abyss if f.lord == how] or self.abyss
        lord = self.lords[how]
        for again in (how == "echoes", False):
            opts = [self.draw(st, min_level, side, lord if i == 0 and self.pool(st, side, lord) else None)
                    for i in range(OPTIONS)]
            opts = [(self.m.gain(st.affs + [o]), i, o) for i, o in enumerate(opts) if o]
            if not opts:
                return
            g, _i, best = max(opts)
            if not again or g - now >= self.m.GOOD:
                st.affs.append(replace(best, desecrated=True))
                return

    def step(self, st, mv):
        """Usa uma currency no item; devolve o custo."""
        lv = MIN_LEVEL.get(mv.name, 1)
        if mv.kind == "trans":
            st.rarity = "Magic"
            self.add(st, lv)
        elif mv.kind == "alch":
            st.rarity = "Rare"
            for i in range(4):
                self.add(st, 1, mv.side if i < 3 else "")
        elif mv.kind == "aug":
            self.add(st, lv)
        elif mv.kind == "regal":
            st.rarity = "Rare"
            self.add(st, lv, mv.side)
        elif mv.kind == "ess":
            st.rarity = "Rare"
            st.affs.append(self.essence_mod(mv.name))
        elif mv.kind == "exalt":
            for _ in range(2 if mv.how == "greater" else 1):
                self.add(st, lv, mv.side)
        elif mv.kind == "bone":
            self.desecrate(st, mv)
        elif mv.kind == "putrid":
            if self.removable(st, mv):
                self.putrefy(st)
        else:                              # perfect / forge / chaos / annul: tira um mod
            out = self.removable(st, mv)
            if out:
                gone = self.rng.choice(out)
                st.affs.remove(gone)
                if mv.kind == "chaos":
                    self.add(st, lv)
                elif mv.kind == "forge":
                    a = self.draw(st, lv, gone.side)
                    if a:
                        st.affs.append(replace(a, fractured=True))
                elif mv.kind == "perfect":
                    st.affs.append(self.essence_mod(mv.name, st))
        c = self.cost.get(mv)
        if c is None:
            c = self.cost[mv] = mv.cost
        return c

    def putrefy(self, st):
        """Omen of Putrefaction + osso: todos os mods viram mods escondidos (3 opções em cada um) e o item corrompe."""
        sides = [a.side for a in st.affs]
        st.affs.clear()
        for s in sides:
            self.reveal(st, 1, s)

    def ess_ok(self, st, mv):
        f = self.ess[mv.name][0][0]
        return f.group not in {a.group for a in st.affs} and sum(1 for a in st.affs if a.side == f.side) < 3

    def fix_worth(self, st, mv):
        """Ganho médio de usar este conserto agora, e a chance de piorar."""
        out = self.removable(st, mv)
        if not out:
            return 0.0, 0.0
        now, vals = self.m.gain(st.affs), []
        for _ in range(12 if mv.kind == "putrid" else 0):
            s = st.copy()
            self.putrefy(s)
            vals.append(self.m.gain(s.affs))
        for a in out if mv.kind != "putrid" else ():
            left = [x for x in st.affs if x is not a]
            if mv.kind == "perfect":
                s = State(st.rarity, left, st.cap)
                vals += [self.m.gain(left + [self.essence_mod(mv.name, s)]) for _ in range(min(3, len(self.ess[mv.name]) * 2 - 1))]
            elif mv.kind == "annul":
                vals.append(self.m.gain(left))
            else:
                s = State("Rare", left, st.cap)
                for _ in range(12 if mv.kind == "forge" else 3):
                    n = self.draw(s, MIN_LEVEL.get(mv.name, 1), a.side if mv.kind == "forge" else "")
                    vals.append(self.m.gain(left + ([n] if n else [])))
        return sum(vals) / len(vals) - now, sum(1 for v in vals if v < now - self.m.STEP) / len(vals)

    def next(self, st, plan, used):
        """Próxima currency do plano neste item (None = pronto)."""
        if st.rarity == "Normal":
            return plan.start
        if st.rarity == "Magic":
            if st.open and plan.aug and "aug" not in used:
                return plan.aug
            if plan.rare and (plan.rare.kind != "ess" or self.ess_ok(st, plan.rare)):
                return plan.rare
            return next((m for m in self.moves["rare"] if m.kind == "regal"), None)
        if plan.emo and "emo" not in used and self.removable(st, plan.emo):
            return plan.emo
        if st.open:
            if plan.bone and "bone" not in used and not any(a.desecrated for a in st.affs) \
                    and (not plan.bone.side or st.free(plan.bone.side)):
                return plan.bone
            if plan.exalt and used.count("exalt") < plan.exalt_n:
                x = plan.exalt
                if x.side and not st.free(x.side) or x.how == "greater" and st.open < 2:
                    return Move("exalt", x.name)
                return x
        if plan.fix and "fix" not in used and self.fix_worth(st, plan.fix)[0] > plan.fix.cost / self.m.EX_PER_GAIN:
            return plan.fix
        return None

    def play(self, st, plan):
        """Um craft inteiro com o plano; devolve o custo."""
        used, cost = [], 0.0
        self.used = used
        for _ in range(14):
            mv = self.next(st, plan, used)
            if mv is None:
                break
            cost += self.step(st, mv)
            used.append("fix" if mv is plan.fix else "emo" if mv is plan.emo else mv.kind)
            if mv.kind == "putrid":        # corrompeu: acabou
                break
            # nem com os melhores mods nos lugares que faltam ganharia: larga (só com o item já raro)
            if st.rarity == "Rare" and not plan.fix and self.hopeless(st):
                break
        return cost

    def hopeless(self, st):
        return self.m.best(st) <= self.m.MIN_GAIN

    def run(self, st, plan, n=SAMPLES):
        """Result do plano: chance de acerto, custo médio e personagem médio nos acertos."""
        self.rng.seed(7)                   # mesma sorte para todos os planos: a comparação fica justa e estável
        wins, total, acc, worth, fixed = 0, 0.0, dict.fromkeys(_STATS, 0.0), 0.0, 0
        for _ in range(n):
            s = st.copy()
            total += self.play(s, plan)
            fixed += "fix" in self.used
            after = self.m.stats(s.affs)
            g = pob_calc.gain({"base": self.m.cur}, {"base": self.m.cur, "stats": after})
            if g > self.m.MIN_GAIN:
                wins += 1
                worth += g
                for k in _STATS:
                    acc[k] += after[k]
        return Result(plan, wins / n, total / n, {k: v / wins for k, v in acc.items()} if wins else None,
                      worth / wins if wins else 0.0, fixed / n)

    # ---- procura do melhor caminho
    def search(self, st, check=lambda: None):
        """Testa as currencies de cada etapa e refina as melhores combinações; [Result] do melhor para o pior."""
        mv = self.moves
        pick = lambda stage, name: next((m for m in mv[stage] if m.name == name and not m.omen), None)
        plan = Plan(start=pick("start", "Greater Orb of Transmutation") or next(iter(mv["start"]), None),
                    aug=pick("aug", "Greater Orb of Augmentation"),
                    rare=pick("rare", "Greater Regal Orb") or next(iter(mv["rare"]), None),
                    exalt=pick("exalt", "Greater Exalted Orb") or next(iter(mv["exalt"]), None),
                    bone=next(iter(mv["bone"]), None))
        if st.rarity == "Normal" and not plan.start or st.rarity != "Rare" and not plan.rare:
            return []
        seen = {}

        def score(p, n=140):
            check()
            if (p, n) not in seen:
                seen[p, n] = self.run(st, p, n)
            return seen[p, n]
        stages = [("rare", mv["rare"])] if st.rarity != "Rare" else []
        stages += [("emo", [None] + mv["emo"])] if mv["emo"] else []
        stages += [("bone", [None] + mv["bone"]), ("exalt", mv["exalt"]), ("exalt_n", [0, 1, 2, 3, 6]),
                   ("fix", [None] + mv["fix"])]
        if st.rarity != "Rare" and st.free("prefix") + st.free("suffix"):
            stages.append(("aug", [None] + mv["aug"]))
        if st.rarity == "Normal":
            stages.append(("start", mv["start"]))

        def climb(seed, stages):
            beam = [score(seed)]
            for _round in range(2):
                for attr, opts in stages:
                    cand = {r.plan: r for r in beam}
                    for r in beam[:2]:
                        for o in opts:
                            p = _with(r.plan, attr, o)
                            cand[p] = score(p)
                    beam = _rank(list(cand.values()), self.m.EX_PER_GAIN)[:3]
            return beam
        found = climb(plan, stages)
        # só cabe um mod crafted: testa também guardar essa vaga para a essência Perfect do fim
        late = [m for m in mv["fix"] if m.kind == "perfect"] if self.m.CAP == 3 else []
        if st.rarity != "Rare" and late and plan.rare.kind == "regal":
            seed = _rank([score(_with(plan, "fix", m)) for m in late], self.m.EX_PER_GAIN)[0].plan
            keep = {"rare": [m for m in mv["rare"] if m.kind == "regal"], "fix": late}
            found += climb(seed, [(a, keep.get(a, o)) for a, o in stages])
        return _rank([score(p, SAMPLES) for p in dict.fromkeys(r.plan for r in found)], self.m.EX_PER_GAIN)

    def first(self, st, plan):
        """O que usar agora neste item, seguindo o plano."""
        self.rng.seed(7)
        return self.next(st, plan, [])


@dataclass
class Result:
    plan: Plan
    p: float                      # chance de acerto
    cost: float                   # custo médio até o fim
    stats: dict                   # personagem médio nos acertos
    worth: float                  # ganho médio nos acertos
    fixed: float = 1.0            # em quantos dos crafts o conserto do fim foi usado

    @property
    def per(self):
        return self.cost / self.p if self.p else float("inf")


def _with(plan, attr, val):
    return Plan(**{**{k: getattr(plan, k) for k in plan.__dataclass_fields__}, attr: val})


def _rank(res, rate=EX_PER_GAIN):
    """O mais barato por acerto primeiro, a não ser que pagar um pouco mais deixe o item bem melhor."""
    if not res:
        return []
    first = min(res, key=lambda r: (r.per, r.cost))
    ok = lambda r: r is first or (r.p and r.p >= first.p - 0.03
                                  and r.per - first.per <= rate * (r.worth - first.worth))
    net = lambda r: rate * r.worth - r.per if r.p else float("-inf")
    return sorted(res, key=lambda r: (not ok(r), -net(r)))


_PUTRID = "refaz todos os mods (em cada um você escolhe entre 3 no Well of Souls) e corrompe a joia"


def _gives(sim, name):
    return " ou ".join(_name(None, t) for _f, t in sim.ess[name])


def _path(sim, st, plan):
    """O caminho em passos, do ponto em que o item está."""
    out = []

    def add(mv, when=""):
        if mv:
            out.append(f"{len(out) + 1}. {mv.label} ({_ex(mv.cost)}){when}")
    if st.rarity == "Normal":
        add(plan.start)
    alch = st.rarity == "Normal" and plan.start.kind == "alch"
    if st.rarity != "Rare" and not alch:
        if plan.aug and (st.rarity == "Normal" or st.open):
            add(plan.aug)
        add(plan.rare, ", que garante " + _gives(sim, plan.rare.name) if plan.rare.kind == "ess" else "")
    full = st.rarity == "Rare" and not st.open or alch and sim.m.CAP == 2         # Alchemy já enche a joia
    if plan.emo and not any(a.crafted for a in st.affs):
        add(plan.emo, ": tira um mod e garante " + _gives(sim, plan.emo.name))
    if not full or plan.emo:
        if plan.bone and not any(a.desecrated for a in st.affs):
            add(plan.bone, ": fique com a melhor das opções")
        if plan.exalt and plan.exalt_n:
            add(plan.exalt, " até encher" if plan.exalt_n >= 4 else f", no máximo {plan.exalt_n}x")
    if plan.fix:
        what = {"perfect": "tira um mod e garante ", "chaos": "troca um mod", "annul": "tira um mod",
                "forge": "marque o pior mod, que vira outro ao acaso (fraturado)",
                "putrid": _PUTRID}[plan.fix.kind]
        if plan.fix.kind == "perfect":
            what += _gives(sim, plan.fix.name) + (sim.m.ONE_CRAFTED if st.rarity == "Rare" else "")
        add(plan.fix, f": {what}" + ("" if full and not alch else ", se tiver sobrado mod ruim"))
    return out


# ---------------------------------------------------------------- parecer
@dataclass
class Advice:
    level: str
    title: str
    lines: list = field(default_factory=list)          # [(nível, texto)]


def allowed_item(item):
    return (item.is_equipment and item.rarity in ("Normal", "Magic", "Rare") and not item.unidentified
            and item.slot not in ("Flask", "Charm") and not getattr(item, "from_ocr", False))


def _positions(item, profile, gear):
    """[(slot do PoB, item que você usa lá)] onde este item poderia entrar."""
    import swap
    stage = profile.stage.items
    guide_pos = {gearmod.SLOT_POS.get(bi.inventory_id) for bi in stage}
    kind = lambda base: (craft.all_bases().get(base or "") or {}).get("type")
    mine = kind(item.base)
    asked = {gearmod.SLOT_POS.get(bi.inventory_id): kind(bi.base) for bi in stage if bi.base}
    out = []
    for it in swap._pool(gear):
        pos = getattr(it, "pob_slot", "")
        if it.slot != item.slot or pos not in evaluator.POB_SLOT_PT:
            continue
        if item.slot in ("Weapon", "Offhand") and mine not in (kind(it.base), asked.get(pos)):
            continue                       # varinha para quem usa espada
        if (it.rarity or "").lower() == "unique" and ((it.name or "").lower() in profile.uniques
                                                      or (pos in gearmod.SLOT_POS.values() and pos not in guide_pos)):
            continue
        out.append((pos, it))
    return out


def _ex(v):
    return f"{v:.0f} ex" if v >= 10 else f"{v:.1f} ex"


def _wanted(profile, item):
    """Mods que o guia pede para esse tipo de item."""
    fam = evaluator.weapon_family(item.item_class)
    out = set()
    for bi in profile.stage.items:
        if bi.unique or bi.slot not in ((item.slot, "Offhand") if item.slot == "Weapon" else (item.slot,)):
            continue
        if item.slot == "Weapon" and bi.base and fam and evaluator.weapon_family(bi.base) not in (None, "", fam):
            continue
        out |= {base_key(m.key) for m in bi.mods}
    return out


_cache = {}          # (base, ilvl, posição, build do PoB) -> Model / custo de recomeçar


def advise(item, profile, gear, calc, check=lambda: None):
    """Parecer do craft (Advice). Demora ~2 s na primeira vez de cada base; roda fora da tela."""
    if item.corrupted:
        return Advice(STOP, "Corrompido: não dá para craftar mais nada nele.")
    if gear is None or gear.pob_file is None or not calc.loaded or profile is None:
        return Advice(INFO, "Para avaliar o craft, carregue o seu personagem do PoB em Personagem.")
    if item.slot == "Jewel":
        return _advise_jewel(item, profile, calc, check)
    n = evaluator.charm_slots(item) if item.slot == "Belt" else None
    if n is not None and n < evaluator.MIN_CHARM_SLOTS:
        return Advice(STOP, f"Não use esta base: só {n} espaço de charm, e o cinto precisa de {evaluator.MIN_CHARM_SLOTS}.")
    other = defence_types(" ".join(item.properties)) - set(profile.defences or ())
    if profile.defences and other:
        return Advice(STOP, "Não é base para a sua build: a defesa dela (" + def_names(other) + ") não é a que você usa.")
    where = _positions(item, profile, gear)
    if not where:
        return Advice(STOP, "Não é base para a sua build: você não usa esse tipo de item (ou usa um único no lugar).")
    if not families(item.base, item.item_level or 0):
        return Advice(INFO, f"Não achei os mods da base {item.base} nos dados do PoB.")

    # posição: onde uma peça igual rende mais (nas armas duplas, em geral a mão mais fraca)
    models = []
    for pos, cur in where:
        key = (item.base, item.item_level, tuple(m.text for m in item.mods if m.kind == "implicit"), pos, calc.loaded)
        if key not in _cache:
            bi = next((b for b in gear.scan_items(profile.stage.items)
                       if gearmod.SLOT_POS.get(b.inventory_id) == pos), None)
            role = weapon_roles.role(profile, gear, bi) if item.slot == "Weapon" else None
            sk = calc.skill_for(role) if role else None
            if len(_cache) > 40:
                _cache.clear()
            _cache[key] = Model(item, cur, pos, calc, sk["index"] if sk else None, check)
        _cache[key].calc, _cache[key].check = calc, check       # medições guardadas, mas o "ainda é esse item?" é o de agora
        models.append((_cache[key], cur, key))
    m, cur, key = max(models, key=lambda x: x[0].gain([Affix("prefix", "ctx", x[0].ctx)]))
    place = evaluator.POB_SLOT_PT.get(m.pos, m.pos)
    return _judge(item, profile, gear, m, key, cur.name or cur.base, place, check)


def _advise_jewel(item, profile, calc, check):
    import craft_jewel
    if not mod_tiers.is_jewel(item.base) or not families(item.base, 100):
        return Advice(INFO, f"Não achei os mods da joia {item.base} nos dados do PoB.")
    free, socks = craft_jewel.place(item, calc)
    if not free:
        return Advice(STOP, "Não há espaço para esta joia no seu personagem: " + (
            "Time-Lost só entra na árvore, e lá não há espaço livre." if any(not s["tree"] for s in socks) else
            "todos os espaços têm joia única." if socks else "o PoB não mostra nenhum espaço de joia."))
    m, s, key = craft_jewel.choose(item, free, calc, check, _cache)
    adv = _judge(item, profile, None, m, key, s["holds"] or "um espaço vazio", s["where"], check)
    if item.rarity == "Normal" and adv.level != INFO:
        adv.lines += craft_jewel.colors(item, m, _cache)
    return adv


def _judge(item, profile, gear, m, key, rival, place, check):
    """O parecer, com o modelo da posição em que o item entraria."""
    affs = m.prepare(affixes(item))
    m.learn(affs)
    st = State(item.rarity, affs, m.CAP)
    sim = Sim(m, item.slot, random.Random(7))
    wanted = _wanted(profile, item)
    now = m.gain(affs)
    lines = []
    if affs:
        np_, ns_ = (sum(1 for a in affs if a.side == s) + (getattr(item, "unrevealed", None) == s)
                    for s in ("prefix", "suffix"))
        lp, ls = ((1 if item.rarity == "Magic" else m.CAP) + sum(1 for a in affs if a.group == EXTRA and a.side == o)
                  for o in ("suffix", "prefix"))
        lines.append(("info", f"Prefixos {np_}/{lp} · Sufixos {ns_}/{ls}"))
        for a in affs:
            others = [x for x in affs if x is not a]
            s = {"base": m.stats(others), "stats": m.stats(affs)}
            g = pob_calc.gain({}, s)
            guide = any(base_key(k) in wanted for k in _keys(a, m))
            note = m.hint(a) or m.summary({}, s) if abs(g) >= m.STEP or m.hint(a) else ("o guia pede; o PoB não conta" if guide
                                                              else "não rende nada na sua build")
            if any(_HALF.search(x) for x in a.lines):
                note += " em média (dobro disso cercado de inimigos, nada em boss sozinho)"
            lines.append(("good" if g >= m.GOOD else "mid" if g >= m.STEP or guide or m.hint(a) else "bad", f"{' / '.join(a.lines)}: {note}"))

    if st.rarity == "Rare":
        lines += m.duel(affs)
    summary_now = m.summary({}, {"base": m.cur, "stats": m.stats(affs)})
    ready = "" if m.cls in _NO_QUALITY else ", já com 20% de qualidade" + (" e a mesma runa" if m.runes else "")
    tail = [("info", f"Acerto = ganhar de {rival} ({place}){ready}. Chances estimadas: o jogo não publica o peso dos mods.")]
    if not sim.moves["rare"] or not sim.moves["exalt"]:
        return Advice(INFO, "Sem o preço das currencies (poe.ninja) não dá para fazer a conta agora.", lines)

    if st.rarity == "Rare" and not st.open and not getattr(item, "unrevealed", None):          # cheio: só dá para trocar mod
        wins, best = now > m.MIN_GAIN, None
        for mv in sim.moves["fix"] + ([] if any(a.desecrated for a in affs) else sim.moves["bone"]):
            sim.rng.seed(7)
            g, worse = sim.fix_worth(st, mv)
            net = g - mv.cost / m.EX_PER_GAIN
            if net > 0 and (best is None or net > best[0]):
                best = (net, mv, g, worse)
        head = Advice(DONE, f"Pronta, e ganha de {rival} ({place}): {summary_now}") if wins else \
            Advice(STOP, f"Pare: não cabe mais mod e não ganha de {rival} ({place}): {summary_now}")
        if best:
            _n, mv, g, worse = best
            r = sim.run(st, Plan(exalt=sim.moves["exalt"][0], fix=mv) if mv.kind != "bone" else Plan(fix=mv))
            if not wins and r.p >= MIN_CHANCE:
                head = Advice(GO, f"Última tentativa: {mv.label} ({_ex(mv.cost)})")
                lines.append(("info", f"Hoje não ganha de {rival} ({place}): {summary_now}."))
            what = "troca o mod que você escolher (o pior) por outro ao acaso" if mv.kind == "forge" else _PUTRID if mv.kind == "putrid" else "tira um mod" + (f" e garante {_gives(sim, mv.name)}{m.ONE_CRAFTED}" if mv.kind == "perfect" else
                                    "" if mv.kind == "annul" else " e põe outro")
            if wins or r.p >= MIN_CHANCE:
                lines.append(("good" if worse < 0.35 else "mid",
                              ("Dá para melhorar: " if wins else "") + f"{mv.label} ({_ex(mv.cost)}) {what}. "
                              f"Na média melhora; chance de piorar: {_pct(worse)}."))
        head.lines = lines + (_finish_note(m, rival) if wins else [("info", "Veja o preço acima antes de se desfazer dela.")])
        return head

    # recomeçar numa branca igual: o parâmetro para continuar ou parar
    check()
    fresh_key = ("fresh",) + key
    if fresh_key not in _cache:
        _cache[fresh_key] = next(iter(sim.search(State("Normal", []), check)), None)
    fresh = _cache[fresh_key]
    if getattr(item, "unrevealed", None):
        return _reveal_advice(item, m, sim, st, fresh, f"{rival} ({place})", wanted, lines, check)
    res = [fresh] if st.rarity == "Normal" and fresh else sim.search(st, check)
    if not res:
        return Advice(INFO, "Sem o preço das currencies (poe.ninja) não dá para fazer a conta agora.", lines)
    top = res[0]
    mv = sim.first(st, top.plan)
    if fresh and fresh.p:
        again = f"uma branca igual acerta {_pct(fresh.p)}, com ≈ {_ex(fresh.per)} por acerto"
    else:
        again = "uma branca igual quase nunca acerta"
    wins = now > m.MIN_GAIN and st.rarity == "Rare"
    if wins and (mv is None or top.worth <= now + m.MORE):
        return Advice(DONE, f"Já ganha de {rival} ({place}): {summary_now}",
                      lines + [("info", "Pode parar aqui: o que falta não compensa o preço.")] + _finish_note(m, rival))
    if mv is None:
        head = Advice(STOP, f"Pare: o que falta não compensa para ganhar de {rival} ({place})")
        head.lines = lines + [("info", f"Hoje: {summary_now}. Para comparar: {again}.")] + tail
        return head
    if top.p < MIN_CHANCE and (st.rarity == "Normal" or not fresh or fresh.p < MIN_CHANCE):
        head = Advice(STOP, f"Não compensa craftar: só {_pct(top.p)} de chance de ganhar da sua")
        lines.append(("bad", f"Ganhar de {rival} ({place}) custaria ≈ {_ex(top.per)}. Compre pronta em Comprar." if top.p else
                      f"Nenhum final simulado ganhou de {rival} ({place}). Compre pronta em Comprar."))
    elif top.p < MIN_CHANCE:
        head = Advice(STOP, "Pare aqui: quase sem chance de ganhar da sua")
        lines.append(("bad", f"Mesmo terminando ({_ex(top.cost)}), {_pct(top.p)} de chance; {again}."))
    elif st.rarity != "Normal" and not wins and fresh and top.per - m.EX_PER_GAIN * top.worth > \
            (fresh.per - m.EX_PER_GAIN * fresh.worth) + 0.15 * fresh.per:
        head = Advice(STOP, "Pare aqui: sai mais barato começar outra branca")
        lines.append(("bad", f"Continuar: {_pct(top.p)} de chance, ≈ {_ex(top.per)} por acerto. Já {again}."))
    else:
        head = Advice(GO, f"Já ganha da sua. Próximo: {mv.label} ({_ex(mv.cost)})" if wins else
                      f"Vale tentar: {mv.label} ({_ex(mv.cost)})")
        if wins:
            lines.append(("good", f"Hoje já ganha de {rival} ({place}): {summary_now}."))
        avg = m.summary({}, {"base": m.cur, "stats": top.stats})
        lines.append(("good", f"{_pct(top.p)} de chance de acerto; acertando, em média {avg}. Até o fim ≈ {_ex(top.cost)}."))
        lines.append(("info", "Melhor caminho entre todas as currencies:"))
        lines += [("good" if i == 0 else "mid", "   " + s) for i, s in enumerate(_path(sim, st, top.plan if top.fixed >= 0.05 else _with(top.plan, "fix", None)))]
        if top.plan.bone and top.plan.bone.how != "echoes" and not any(a.desecrated for a in st.affs):
            lines += _echoes_note(sim, st, top.plan, fresh)
        if st.rarity != "Normal":
            lines.append(("info", f"Para comparar: {again}."))
        lines += _hopes(m, sim, st, mv, wanted)
        if not wins:
            lines.append(("info", f"Se em Comprar houver uma melhor que a sua por menos de {_ex(top.per)}, compre pronta."))
    head.lines = lines + tail
    if st.rarity == "Normal" and gear is not None:
        head.lines += _better_bases(item, m, gear, wanted) + _ilvl_note(item, m)
    return head


def _echoes_note(sim, st, plan, fresh, hidden=None):
    """Vale usar o omen que dá um reroll das opções do Well of Souls? hidden = lado do mod já escondido no item."""
    cost = price(ECHOES)
    if cost is None:
        return []

    def play(echoes):
        sim.rng.seed(7)
        good = worth = 0.0
        n = SAMPLES
        for _ in range(n):
            s = st.copy()
            if hidden is None:
                sim.play(s, _with(plan, "bone", replace(plan.bone, omen=ECHOES, side="", how="echoes") if echoes
                                  else plan.bone))
            else:
                sides = [x for x in ("prefix", "suffix") if hidden in (x, "?") and s.free(x)]
                if sides:
                    before = sim.m.gain(s.affs)
                    sim.reveal(s, 1, sim.rng.choice(sides), "echoes" if echoes else "")
                    good += sim.m.gain(s.affs) - before >= sim.m.GOOD
                sim.play(s, plan)
            worth += max(0.0, sim.m.gain(s.affs))
        return good / n, worth / n
    (g0, w0), (g1, w1) = play(False), play(True)
    ok = sim.m.EX_PER_GAIN * (w1 - w0) >= cost
    odds = f"a chance de vir um mod bom vai de {_pct(g0)} para {_pct(g1)}" if hidden is not None else \
        f"em média o item sai {max(0.0, w1 - w0):.0f}% melhor"
    txt = f"{ECHOES} ({_ex(cost)}) dá um reroll das opções: {odds}. "
    if ok:
        return [("good", txt + "Vale: ative antes de revelar.")]
    n = int(cost / fresh.per) if fresh and fresh.p and fresh.per else 0
    return [("mid", txt + ("Não compensa: com esse valor dá para fazer do zero "
                           f"≈ {n} que ganham da sua." if n >= 2 else "Não compensa pelo preço."))]


def _reveal_advice(item, m, sim, st, fresh, rival, wanted, lines, check):
    """Osso já usado e mod escondido: o que escolher no Well of Souls."""
    side = item.unrevealed if item.unrevealed in ("prefix", "suffix") else ""
    pool = sim.pool(st, side, sim.fams + sim.abyss)
    base = m.stats(st.affs)
    rows, cond = [], []

    def val(a):
        s = {"base": base, "stats": m.stats(st.affs + [a])}
        return pob_calc.gain({"base": base}, s), m.summary({"base": base}, s)
    for f in pool:
        top = Affix(f.side, f.group, roll(f.tiers[0][1], 1.0))
        g, txt = val(top)
        low = val(Affix(f.side, f.group, roll(f.tiers[-1][1], 0.0)))[0]
        half = any(_HALF.search(x) for x in top.lines)
        if g >= m.STEP:
            if half:
                full = m._unit([_HALF.sub("", x) for x in top.lines])[1]
                txt = f"DPS {(full - 1) * 100:+.0f}% cercado de inimigos, nada em boss sozinho"
            rows.append((g, low, txt, f))
        elif any(_COND.search(x) for x in top.lines):
            check()
            u = m._unit([_COND.sub("", x) for x in top.lines])
            if u[1] >= 1 + m.GOOD / 100:
                cond.append((u[1], f))
    rows.sort(key=lambda r: -r[0])
    good = [r for r in rows if r[0] >= m.GOOD]
    cond.sort(key=lambda c: -c[0])
    head = Advice(GO, "Revele no Well of Souls e escolha nesta ordem:" if good else
                  "Revele no Well of Souls: nenhum mod possível rende muito na sua build")
    out = []
    for g, low, txt, f in good[:6]:
        weak = "" if _COND.search(f.tiers[0][1][0]) else "bom em qualquer tier" if low >= m.GOOD else "só com número alto" if len(f.tiers) > 1 else ""
        out.append(("good", f"   {_name(f)}: {txt}" + (f" ({weak})" if weak else "")))
    if not good:
        out += [("mid", f"   {_name(f)}: {txt} (pouco)") for _g, _low, txt, f in rows[:3]]
    for x, f in cond[:3]:
        c = _COND.search(f.tiers[0][1][0]).group(1).lower()
        when = next((pt for k, pt in _WHEN if k in c), "com a condição ativa")
        out.append(("mid", f"   {_name(f)}: DPS {(x - 1) * 100:+.0f}%, mas só {when}"))
    known = {id(r[3]) for r in good} | {id(f) for _x, f in cond}
    guide = [f for f in pool if id(f) not in known and f_wanted(f, wanted)]
    if guide:
        out.append(("mid", "   O guia também pede: " + "; ".join(_name(f) for f in guide[:3])))
    bad = [f for f in pool if id(f) not in known and f not in guide and not any(r[3] is f for r in rows)]
    if bad:
        out.append(("bad", "   Não rendem: " + "; ".join(_name(f) for f in bad[:4]) + ("…" if len(bad) > 4 else "")))
    check()
    res = sim.search(st, check)
    plan = _with(res[0].plan, "bone", None) if res else None
    if plan:
        out += _echoes_note(sim, st, plan, fresh, hidden=side or "?")
        if plan.exalt and plan.exalt_n:
            out.append(("info", f"Depois de revelar: {plan.exalt.label} ({_ex(plan.exalt.cost)}) até encher. "
                                "Copie o item de novo para refazer a conta."))
    head.lines = lines[:1] + out + [("info", f"Comparado com {rival}. Chances estimadas: o jogo não publica o peso dos mods.")]
    return head


def _pct(p):
    return "menos de 1%" if 0 < p < 0.01 else f"{p * 100:.0f}%"


def _keys(a, m):
    f = m.fam.get((a.side, a.group))
    return f.keys if f else ()


def _finish_note(m, rival):
    if m.cls in _NO_QUALITY:
        return []
    return [("info", "Falta o acabamento: 20% de qualidade" + (" e a mesma runa da sua." if m.runes else "."))] + _limit_note(m, rival)


def _limit_note(m, rival):
    """A mesma runa só cabe aqui se a peça que a usa sair: algumas têm limite de 1 no personagem."""
    names = sorted(mod_tiers.limited_runes(m.runes))
    return [("bad", f"{' e '.join(names)}: limite de 1 no personagem. Só coloque nesta se {rival} sair do equipamento; "
                    "com a mesma runa em duas peças o jogo desativa os itens.")] if names else []


def _name(f, texts=None):
    """Nome curto da família, com o valor do melhor tier: "+4 to Level of all Melee Skills"."""
    return " / ".join(roll(texts or f.tiers[0][1], 1.0))


def _hopes(m, sim, st, mv, wanted):
    """O que torcer para vir no próximo passo."""
    if mv.kind in ("ess", "perfect", "annul"):
        return []
    s = State("Magic" if mv.kind == "trans" else "Rare" if mv.kind in ("regal", "alch") else st.rarity, st.affs)
    pool = sim.pool(s, mv.side)
    vals = sorted(((*m.value((f.side, f.group), st.affs), f) for f in pool), key=lambda x: -x[0])
    good = [v for v in vals if v[0] >= m.GOOD]
    guide = [v for v in vals if v[0] < m.GOOD and f_wanted(v[2], wanted)]
    out = [("info", f"Torça por um destes ({len(good)} de {len(pool)} tipos possíveis):")] if good else []
    out += [("good", f"   {_name(f)}: {txt}") for _g, txt, f in good[:6]]
    if guide:
        out.append(("mid", "   O guia também pede: " + "; ".join(_name(f) for _g, _t, f in guide[:3])))
    if not good:
        out.append(("bad", "Nenhum mod que pode vir agora rende muito na sua build."))
    return out


def f_wanted(f, wanted):
    return f.keys <= wanted


def _ilvl_note(item, m):
    """Mods bons que só rolam com item level maior."""
    more = []
    for k, f in families(item.base, 100).items():
        have = m.fam.get(k)
        if f.tiers and (have is None or f.tiers[0][0] > have.tiers[0][0]) and have and m.value(k)[0] >= m.GOOD:
            more.append((f.tiers[0][0], _name(f)))
    if not more:
        return []
    return [("info", "Com item level maior também rola: " + "; ".join(f"{n} (ilvl {lv})" for lv, n in sorted(more)[:3]) + ".")]


def _better_bases(item, m, gear, wanted):
    """Outras bases do mesmo tipo que rendem mais no personagem, com os mesmos mods bons."""
    key = ("bases",) + (item.base, m.pos, m.calc.loaded)
    if key not in _cache:
        b = craft.all_bases().get(item.base) or {}
        lvl = getattr(getattr(gear, "pob_char", None), "level", None) or 100
        same = [(n, x) for n, x in craft.all_bases().items() if x["type"] == b.get("type") and x["sub"] == b.get("sub")
                and not x.get("hidden") and x["req"] <= lvl and mod_tiers.base_tags(n)]
        same = sorted(same, key=lambda t: -t[1]["req"])[:10]
        vals = sorted(((m.value(k)[0], k) for k in m.fam), reverse=True)
        pack = [ln for g, k in vals[:3] if g > 0 for ln in roll(m.fam[k].tiers[0][1])]
        rows = []
        for n, x in [(item.base, b)] + [t for t in same if t[0] != item.base]:
            imp = [ln for ln in roll([x.get("imp") or ""])[0].split("\n") if ln]
            s = m.ask(pack, base=n, implicits=imp)
            rows.append((pob_calc.gain({}, {"base": m.cur, "stats": s}), n, s))
        _cache[key] = rows
    rows = _cache[key]
    mine = rows[0]
    better = sorted((r for r in rows[1:] if r[0] > mine[0] + 2), key=lambda r: -r[0])[:3]
    if not better:
        return [("good", f"Base {item.base}: nenhuma outra do mesmo tipo rende mais no seu personagem.")]
    txt = "; ".join(f"{n} ({m.summary({}, {'base': mine[2], 'stats': s})})" for _g, n, s in better)
    return [("mid", f"Bases que rendem mais que {item.base}, com os mesmos mods: {txt}."
                    + (" O guia pede esta pelo implícito, que o PoB não conta." if m.implicits else ""))]

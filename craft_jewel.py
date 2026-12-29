"""Craft de joia: as regras que mudam no avaliador (craft_coach).

Joia rara leva 2 prefixos + 2 sufixos, os mods têm um tier só (não adianta orb Greater/Perfect), o osso é o
Preserved Cranium e no lugar das essências entram as Liquid Emotions (Ancient nas Time-Lost).
"""
import re
from types import SimpleNamespace

import craft_coach as cc
import jewels
import mod_tiers
import pob_calc
from modtext import base_key

BASIC = ("Ruby", "Emerald", "Sapphire")
BOOST = {"LocalPrefixEffect": "prefix", "LocalSuffixEffect": "suffix"}      # Ferocity: aumenta os mods do outro lado
PUTREFACTION = "Omen of Putrefaction"


def moves():
    """Currencies que funcionam em joia, por etapa (só as que têm preço)."""
    M = cc.Move
    both = lambda kind, name, a, b: [M(kind, name, "prefix", a), M(kind, name, "suffix", b)]
    ex, cr = "Exalted Orb", "Preserved Cranium"
    out = {
        "start": [M("trans", "Orb of Transmutation"), M("alch", "Orb of Alchemy")],
        "aug": [M("aug", "Orb of Augmentation")],
        "rare": [M("regal", "Regal Orb")] + both("regal", "Regal Orb", "Omen of Sinistral Coronation",
                                                 "Omen of Dextral Coronation"),
        "exalt": [M("exalt", ex), M("exalt", ex, "", "Omen of Greater Exaltation", "greater")]
        + both("exalt", ex, "Omen of Sinistral Exaltation", "Omen of Dextral Exaltation"),
        "bone": [M("bone", cr)] + both("bone", cr, "Omen of Sinistral Necromancy", "Omen of Dextral Necromancy")
        + [M("bone", cr, "", cc.ECHOES, "echoes")],
        "fix": [M("annul", "Orb of Annulment")]
        + both("annul", "Orb of Annulment", "Omen of Sinistral Annulment", "Omen of Dextral Annulment")
        + [M("annul", "Orb of Annulment", "", "Omen of Light", "desecrated"), M("chaos", "Chaos Orb")]
        + both("chaos", "Chaos Orb", "Omen of Sinistral Erasure", "Omen of Dextral Erasure")
        + [M("putrid", cr, "", PUTREFACTION)],
    }
    return {k: [m for m in v if m.cost is not None] for k, v in out.items()}


def radius_line(item):
    """["Radius: Small"] das Time-Lost; vazio nas comuns. O raio aumentado por mod já vem do mod."""
    if any(m.text.startswith("Upgrades Radius") for m in getattr(item, "mods", ())):
        return ["Radius: Small"]
    size = item.properties.get("Radius") or ("Small" if "radius_jewel" in mod_tiers.base_tags(item.base) else "")
    return [f"Radius: {size}"] if size else []


def size_of(lines):
    """"Large" nas linhas do mod "Upgrades Radius to Large"; "" nos outros mods."""
    m = re.match(r"Upgrades Radius to (.+)$", lines[0]) if lines else None
    return m.group(1) if m else ""


class JewelModel(cc.Model):
    """O mesmo modelo do equipamento, medido dentro de um espaço de joia."""
    GOOD, MIN_GAIN, STEP, EX_PER_GAIN, CAP = 2.0, 1.0, 0.3, 25.0, 2      # joia rende pouco: cada ponto vale mais
    MORE = 0.1
    ONE_CRAFTED = " (o jogo recusa se a joia já levou uma Liquid Emotion)"

    def __init__(self, item, cur, pos, calc, skill=None, check=lambda: None):
        self.base, self.ilvl, self.cls = item.base, item.item_level or 0, "Jewels"
        self.calc, self.pos, self.skill, self.check = calc, pos, skill, check
        self.radius = radius_line(item)
        self.fam = cc.families(item.base, 100)
        self.abyss = {k: f for k, f in cc.abyss_families(item.base, 100).items() if k not in self.fam}
        self.weapon, self.runes, self.implicits, self.ctx = False, [], [], []
        self.pbase = self.pflat = 0.0
        self.ele = dict.fromkeys(cc._ELE, 0.0)
        self.extra, self.essences = {}, []
        for name, mods in mod_tiers.emotions(item.base):
            for e in mods:
                key = (e["type"], e["group"])
                f = self.fam.get(key) or self.extra.setdefault(
                    key, cc.Family(*key, [(e["level"], e["texts"])], {base_key(k) for k in e["keys"]}))
                self.essences.append((name, "swap", f, e["texts"]))
        todo = {}
        for key, f in [*self.fam.items(), *self.extra.items(), *self.abyss.items()]:
            todo.setdefault(key, cc.roll(f.tiers[0][1]))
        got = self.batch([[]] + list(todo.values()))
        self.empty = self.ref = got[0]
        self.cur, self.fast = self._base, (None,)
        self.unit, self.sizes = {}, {}
        for (key, lines), s in zip(todo.items(), got[1:]):
            self.unit[key] = self._pack(lines, s)
        # Time-Lost: o raio maior não rende sozinho, ele muda quanto valem os outros mods. Mede tudo de novo em cada raio
        self.growth = [f for f in self.fam.values() if size_of(f.tiers[0][1])]
        if self.radius:
            for f in [*self.growth, *self.extra.values()]:
                up = cc.roll(f.tiers[0][1])
                name = size_of(up)
                if name and name not in self.sizes:
                    rest = [(k, x) for k, x in todo.items() if not size_of(x)]
                    got = self.batch([up] + [up + x for _k, x in rest])
                    self.sizes[name] = {k: self._pack(x, s, got[0]) for (k, x), s in zip(rest, got[1:])}
                    self.ups = {**getattr(self, "ups", {}), name: up}
        self.tops = {name: self._top([cc.Affix("prefix", "?raio", up)]) for name, up in getattr(self, "ups", {}).items()}
        self.top = self._top([])

    def _top(self, base):
        rank = sorted(((self.gain(base + [cc.Affix(f.side, f.group, cc.roll(f.tiers[0][1], 1.0))]), i, f)
                       for i, f in enumerate(self.fam.values()) if f not in self.growth), key=lambda x: (-x[0], x[1]))
        return {s: [cc.Affix(f.side, f.group, cc.roll(f.tiers[0][1], 1.0)) for _g, _i, f in rank if f.side == s][:6]
                for s in ("prefix", "suffix")}

    def best(self, st):
        """Como no equipamento, mas experimenta também cada raio que ainda cabe na joia."""
        have, free = {a.group for a in st.affs}, {s: st.free(s) for s in ("prefix", "suffix")}
        size = next((size_of(a.lines) for a in st.affs if size_of(a.lines)), "")
        tries = [([], self.tops.get(size, self.top), free)]
        if not size and free["prefix"]:
            tries += [([cc.Affix("prefix", "?raio", self.ups[n])], self.tops[n], {**free, "prefix": free["prefix"] - 1})
                      for n in {size_of(f.tiers[0][1]) for f in self.growth}]
        return max(self.gain(st.affs + up + [x for s in ("prefix", "suffix")
                                             for x in [t for t in top[s] if t.group not in have][:n[s]]])
                   for up, top, n in tries)

    def text(self, lines, base=None, implicits=None):
        return "\n".join([f"Item Class: {self.cls}", "Rarity: Rare", "Teste Craft", base or self.base, "--------"]
                         + (self.radius + ["--------"] if self.radius else [])
                         + [f"Item Level: {max(self.ilvl, 1)}", "--------"] + [x.strip() for x in lines])

    def batch(self, packs):
        self.check()
        r = self.calc.jewel_batch(self.pos, [self.text(p) for p in packs])
        if not r or len(r["stats"]) != len(packs):
            raise RuntimeError("o PoB não respondeu")
        self._base = r["base"]
        return [{k: float(s.get(k) or 0) for k in cc._STATS} for s in r["stats"]]

    def ask(self, lines, **k):
        return self.batch([lines])[0]

    def _pack(self, lines, got, ref=None):
        ref = ref or self.ref
        add = {k: got[k] - ref[k] for k in cc._STATS if k != "dps" and abs(got[k] - ref[k]) > 0.01}
        return self._size(lines), got["dps"] / ref["dps"] if ref["dps"] > 0 else 1.0, add

    def _unit(self, rest):
        return self._pack(rest, self.ask(rest))

    def prepare(self, affs):
        """Na joia com o mod da Ferocity o jogo já mostra os números aumentados: volta ao valor sem o aumento."""
        for b in affs:
            side = BOOST.get(b.group)
            if side:
                k = 1 + self._size(b.lines) / 100
                self.learn([a for a in affs if a.side != side])
                for a in affs:
                    if a.side == side:
                        plain = cc.replace(a, lines=[re.sub(r"\d+(?:\.\d+)?", lambda n: f"{float(n.group()) / k:.2f}", x)
                                                     for x in a.lines])
                        self.learn([plain])
                        a.eff = self.effect(plain)
        return affs

    def learn(self, affs):
        super().learn(affs)
        for a in affs:                     # mod fora da lista desta base: mede nos outros raios também
            for name, unit in self.sizes.items():
                if (a.side, a.group) not in unit and not size_of(a.lines):
                    ref, got = self.batch([self.ups[name], self.ups[name] + a.lines])
                    unit[(a.side, a.group)] = self._pack(a.lines, got, ref)

    def _sized(self, a, name):
        """O mod valendo no raio `name` (guardado nele)."""
        kept = a.__dict__.setdefault("_sized", {})
        if (id(self), name) not in kept:
            u = self.sizes[name].get((a.side, a.group))
            r = min(1.5, self._size(a.lines) / u[0]) if u and u[0] else 0
            eff = (0.0, 0.0, 0.0, max(0.05, u[1]) ** r, tuple((k, v * r) for k, v in u[2].items())) if u else (0.0, 0.0, 0.0, 1.0, ())
            kept[id(self), name] = SimpleNamespace(eff=eff)
        return kept[id(self), name]

    def boosted(self, affs):
        """Com o mod da Ferocity na joia, os mods do outro lado valem 40-60% mais (o PoB não faz essa conta).
        Nas Time-Lost, usa o valor de cada mod no raio que a joia tem."""
        for b in affs if self.sizes else ():
            name = size_of(b.lines)
            if name in self.sizes:
                return [self._sized(a, name) for a in affs]
        for b in affs:
            side = BOOST.get(b.group)
            if side:
                k = 1 + self._size(b.lines) / 100
                return [SimpleNamespace(eff=self._scale(a, k)) if a.side == side else a for a in affs]
        return affs

    def _scale(self, a, k):
        i, f, e, m, add = a.eff or self.effect(a)
        return i * k, f * k, e * k, m ** k, tuple((n, v * k) for n, v in add)

    def stats(self, affs):
        return super().stats(self.boosted(affs))

    def gain(self, affs):
        return super().gain(self.boosted(affs))

    def hint(self, a):
        return "aumenta o raio: conta junto com os outros mods" if size_of(a.lines) else ""

    def summary(self, res, slot=None):
        return pob_calc.summary(res, slot, fine=True)

    def ideal(self):
        """Ganho da melhor joia comum possível nesta base: 2 prefixos e 2 sufixos."""
        return self.best(cc.State("Rare", [], self.CAP))


def place(item, calc):
    """(espaço, joia que está nele, todos os espaços) onde esta joia entraria; erro em texto se não houver."""
    socks = calc.jewel_sockets()
    if socks is None:
        raise RuntimeError("o PoB não respondeu")
    jewels.label_sockets(socks)
    radius = "radius_jewel" in mod_tiers.base_tags(item.base)
    free = [s for s in jewels.usable(socks) if s["tree"] or not radius]
    mine = [s for s in socks if s["holds"] and s["holds"] == item.name and (item.rarity or "") == "Rare"]
    if mine:
        return mine, socks                 # já está usando esta joia
    return free, socks


def choose(item, socks, calc, check, cache):
    """O modelo do espaço em que vale mais colocar a joia: o vazio, ou o da joia que faz menos falta. Nas Time-Lost
    o lugar decide quanto cada mod rende, então mede todos os espaços da árvore."""
    radius = "radius_jewel" in mod_tiers.base_tags(item.base)
    if not radius and len(socks) > 1:
        loss = []
        blank = SimpleNamespace(base=item.base, item_level=item.item_level, properties=item.properties)
        for s in socks:
            check()
            r = calc.jewel_batch(s["slot"], [JewelModel.text(SimpleNamespace(cls="Jewels", base=blank.base, radius=[],
                                                                            ilvl=blank.item_level or 1), [])])
            if not r:
                raise RuntimeError("o PoB não respondeu")
            loss.append((pob_calc.gain({}, {"base": r["base"], "stats": r["stats"][0]}), not s["holds"], s))
        socks = [max(loss, key=lambda x: x[:2])[2]]
    best = None
    for s in socks:
        key = (item.base, tuple(radius_line(item)), s["slot"], calc.loaded)
        if key not in cache:
            if len(cache) > 40:
                cache.clear()
            cache[key] = JewelModel(item, None, s["slot"], calc, None, check)
        m = cache[key]
        m.calc, m.check = calc, check
        if best is None or m.ideal() > best[0].ideal():
            best = (m, s, key)
    return best


def colors(item, m, cache):
    """Qual cor de joia tem os melhores mods para o personagem."""
    if item.base not in BASIC:
        return []
    key = ("cores", m.pos, m.calc.loaded, pob_calc.FOCUS)
    if key not in cache:
        rows = []
        for b in BASIC:
            k = (b, (), m.pos, m.calc.loaded)
            if k not in cache:
                cache[k] = JewelModel(SimpleNamespace(base=b, item_level=m.ilvl, properties={}), None, m.pos, m.calc,
                                      None, m.check)
            x = cache[k]
            rows.append((x.ideal(), b, x.summary({}, {"base": x.cur, "stats": x.stats(x.top["prefix"][:2]
                                                                                    + x.top["suffix"][:2])})))
        cache[key] = sorted(rows, reverse=True)
    rows = cache[key]
    mine = next(r for r in rows if r[1] == item.base)
    if rows[0][0] - mine[0] < 1:
        return [("good", f"{item.base} é a melhor cor para a sua build (joia perfeita: {mine[2]}).")]
    return [("mid", f"{rows[0][1]} rende mais que {item.base} na sua build. Joia perfeita: {rows[0][1]} {rows[0][2]}; "
                    f"{item.base} {mine[2]}.")]

"""Avaliador de craft: a cada currency usada, vale continuar neste item ou é melhor começar outra base?

1. Mede no Path of Building quanto cada mod possível nesta base rende no SEU personagem (Model).
2. Simula o resto do craft muitas vezes, para cada próximo passo (transmutar, augment, essência, exalted, osso).
3. Compara "ex por acerto" de continuar com o de recomeçar numa base branca igual. Acerto = o item pronto
   (20% de qualidade e a mesma runa) ganhar da arma/peça que você usa.

O jogo não publica o peso dos mods: a conta supõe a mesma chance para cada família de mod, então é estimativa.
"""
import random
import re
from dataclasses import dataclass, field

import craft
import evaluator
import gear as gearmod
import mod_tiers
import pob_calc
import weapon_roles
from build_loader import defence_types, def_names
from modtext import base_key

GO, STOP, DONE, INFO = "good", "bad", "good", "mid"
SAMPLES = 1500
MIN_CHANCE = 0.05                     # menos que isso não vale nem com currency barata
MIN_GAIN = 3
# nível mínimo de mod de cada orb (poe2db, dezembro de 2026)
MIN_LEVEL = {"Greater Orb of Transmutation": 44, "Perfect Orb of Transmutation": 70,
             "Greater Orb of Augmentation": 44, "Perfect Orb of Augmentation": 70,
             "Greater Regal Orb": 35, "Perfect Regal Orb": 50, "Greater Exalted Orb": 35}
BONE = {"Weapon": "Preserved Jawbone", "Quiver": "Preserved Jawbone", "Ring": "Preserved Collarbone",
        "Amulet": "Preserved Collarbone", "Belt": "Preserved Collarbone"}         # o resto (armadura): Rib
_NO_QUALITY = ("Rings", "Amulets", "Belts")
_STATS = ("dps", "life", "es", "ehp", "fire", "cold", "lightning", "chaos", "mana", "spirit")
_RANGE = re.compile(r"\((-?[\d.]+)-(-?[\d.]+)\)")
_ELE = ("fire", "cold", "lightning")
_ADDS = re.compile(r"^adds ([\d.]+) to ([\d.]+) (physical|fire|cold|lightning) damage$", re.I)
_PINC = re.compile(r"^([\d.]+)% increased physical damage$", re.I)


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

    def allowed(self, min_level):
        """Tiers que o orb pode dar. Família toda abaixo do mínimo: continua saindo, no melhor tier dela."""
        return [t for t in self.tiers if t[0] >= min_level] or self.tiers[:1]


def families(base, ilvl):
    tags, out = mod_tiers.base_tags(base), {}
    for e in mod_tiers.mods():
        if e["level"] > ilvl or mod_tiers._weight(e, tags) <= 0:
            continue
        f = out.setdefault((e["type"], e["group"]), Family(e["type"], e["group"], [], set()))
        f.tiers.append((e["level"], e.get("texts") or []))
        f.keys |= {base_key(k) for k in e["keys"]}
    for f in out.values():
        f.tiers.sort(key=lambda t: -t[0])
    return out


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
        out.append(Affix(side, group, [m.text], m.kind == "desecrated", m.kind == "fractured"))
        last = (e, {key})
    return out


# ---------------------------------------------------------------- quanto cada mod rende no personagem
class Model:
    """Aproxima a conta do PoB para uma base numa posição: ~40 cálculos de verdade, depois é instantâneo."""

    def __init__(self, item, cur, pos, calc, skill=None, check=lambda: None):
        self.base, self.ilvl = item.base, item.item_level or 0
        self.calc, self.pos, self.skill, self.check = calc, pos, skill, check
        self.fam = families(item.base, self.ilvl)
        self.weapon = item.slot == "Weapon"
        runes = [re.sub(r"\{[^}]*\}", "", ln).strip() for ln in (cur.raw or "").splitlines() if "{rune}" in ln] \
            if cur is not None and cur.slot == item.slot and item.slot in ("Weapon", "Offhand") else []
        self.runes = runes
        self.cls = item.item_class
        self.implicits = [m.text for m in item.mods if m.kind == "implicit"]
        self.empty = self.ask([])
        self.cur = self._base
        self._measure()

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
        for key, f in self.fam.items():
            lines = roll(f.tiers[0][1])
            rest = [x for x in lines if not self._damage(x)]
            if not rest:
                continue
            got = self.ask(self.ctx + rest)
            add = {k: got[k] - ref[k] for k in _STATS if k != "dps" and abs(got[k] - ref[k]) > 0.01}
            mult = got["dps"] / ref["dps"] if ref["dps"] > 0 else 1.0
            self.unit[key] = (self._size(rest), mult, add)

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

    def stats(self, affs):
        """Resultado previsto do personagem com esse conjunto de mods (e o acabamento)."""
        out = dict(self.empty)
        inc = flat = ele = 0.0
        mult = 1.0
        for a in affs:
            rest = []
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
                mult *= max(0.05, u[1]) ** r
                for k, v in u[2].items():
                    out[k] += v * r
        fixed = self.empty["dps"] - self.pbase
        out["dps"] = max(0.0, fixed + (self.pbase + self.pflat * flat) * (1 + inc) + ele) * mult
        return out

    def gain(self, affs):
        s = {"base": self.cur, "stats": self.stats(affs)}
        return pob_calc.gain({"base": self.cur}, s)

    def value(self, key, have=()):
        """(ganho, texto) da família no melhor tier do ilvl, em cima do que o item já tem."""
        f = self.fam[key]
        ctx = [Affix("prefix", "ctx", self.ctx)] if self.ctx and not have else list(have)
        a, b = self.stats(ctx), self.stats(ctx + [Affix(f.side, f.group, roll(f.tiers[0][1]))])
        s = {"base": a, "stats": b}
        return pob_calc.gain({"base": a}, s), pob_calc.summary({"base": a}, s)


# ---------------------------------------------------------------- simulação
@dataclass
class State:
    rarity: str
    affs: list

    def free(self, side):
        cap = {"Normal": 1, "Magic": 1, "Rare": 3}[self.rarity]
        return max(0, cap - sum(1 for a in self.affs if a.side == side))

    @property
    def open(self):
        return self.free("prefix") + self.free("suffix")


class Sim:
    def __init__(self, model, slot, rng):
        self.m, self.rng = model, rng
        self.fams = list(model.fam.values())
        self.bone = BONE.get(slot, "Preserved Rib")
        self.allowed = {}
        self.essences = self._essences()

    def _essences(self):
        """Greater Essences que dão um mod útil nesta base: [(custo, nome, Family, textos)], a de maior ganho antes."""
        src = mod_tiers.POB_DATA / "Essence.lua"
        typ = (craft.all_bases().get(self.m.base) or {}).get("type", "")
        if not src.exists() or not typ:
            return []
        by_id, out = {e["id"]: e for e in mod_tiers.mods()}, []
        for name, mods in re.findall(r'name = "(Greater Essence[^"]+)".*?mods = \{([^}]*)\}',
                                     src.read_text(encoding="utf-8", errors="ignore")):
            mid = re.search(r'\["' + re.escape(typ) + r'"\] = "([^"]+)"', mods)
            e = by_id.get(mid.group(1)) if mid else None
            cost = price(name)
            if not e or cost is None or not e.get("texts") or (e["type"], e["group"]) not in self.m.fam:
                continue
            f = self.m.fam[(e["type"], e["group"])]
            g = self.m.gain([Affix("prefix", "ctx", self.m.ctx), Affix(f.side, f.group, roll(e["texts"]))])
            out.append((g, cost, name, f, e["texts"]))
        out.sort(key=lambda x: -x[0])
        return [x[1:] for x in out]

    def essence_for(self, st):
        have = {a.group for a in st.affs}
        cap = 3
        for cost, name, f, texts in self.essences:
            if f.group not in have and sum(1 for a in st.affs if a.side == f.side) < cap:
                return cost, name, f, texts
        return None

    def pool(self, st, side=None):
        have = {a.group for a in st.affs}
        ok = {s for s in ("prefix", "suffix") if (side in (None, s)) and st.free(s) > 0}
        return [f for f in self.fams if f.side in ok and f.group not in have]

    def draw(self, st, min_level, side=None):
        pool = self.pool(st, side)
        if not pool:
            return None
        f = self.rng.choice(pool)
        k = (f.side, f.group, min_level)
        if k not in self.allowed:
            self.allowed[k] = f.allowed(min_level)
        return Affix(f.side, f.group, roll(self.rng.choice(self.allowed[k])[1], self.rng.random()))

    def add(self, st, min_level, side=None):
        a = self.draw(st, min_level, side)
        if a:
            st.affs.append(a)

    def desecrate(self, st, side=None):
        """Osso + Well of Souls: três opções do mesmo lado, fica a melhor."""
        sides = [s for s in ("prefix", "suffix") if st.free(s) and side in (None, s)]
        if not sides:
            return
        s = self.rng.choice(sides)
        opts = [o for o in (self.draw(st, 1, s) for _ in range(3)) if o]
        if opts:
            best = max(opts, key=lambda o: self.m.gain(st.affs + [o]))
            best.desecrated = True
            st.affs.append(best)

    def step(self, st, name, side=None):
        """Aplica uma currency; devolve o custo."""
        if "Transmutation" in name:
            st.rarity = "Magic"
            self.add(st, MIN_LEVEL[name])
        elif "Augmentation" in name:
            self.add(st, MIN_LEVEL[name])
        elif "Regal" in name:
            st.rarity = "Rare"
            self.add(st, MIN_LEVEL[name])
        elif name.startswith("Greater Essence"):
            st.rarity = "Rare"
            _c, _n, f, texts = next(x for x in self.essences if x[1] == name)
            st.affs.append(Affix(f.side, f.group, roll(texts, self.rng.random())))
        elif "Exalted" in name:
            self.add(st, MIN_LEVEL[name], side)
        else:
            self.desecrate(st, side)
        return price(name) or 0.0

    def finish(self, st):
        """Termina do jeito barato e devolve o custo."""
        cost = 0.0
        while st.rarity != "Rare" or st.open:
            if st.rarity == "Normal":
                cost += self.step(st, "Greater Orb of Transmutation")
            elif st.rarity == "Magic" and st.open:
                cost += self.step(st, "Greater Orb of Augmentation")
            elif st.rarity == "Magic":
                e = self.essence_for(st)
                cost += self.step(st, e[1] if e else "Greater Regal Orb")
            elif not any(a.desecrated for a in st.affs) and price(self.bone) is not None:
                cost += self.step(st, self.bone)
            else:
                before = len(st.affs)
                cost += self.step(st, "Greater Exalted Orb")
                if len(st.affs) == before:
                    break
        return cost

    def run(self, st, moves, n=SAMPLES):
        """(chance de acerto, custo médio até o fim, personagem médio nos acertos)."""
        self.rng.seed(7)                   # mesma sorte para todas as opções: a comparação fica justa e estável
        wins, total, acc = 0, 0.0, dict.fromkeys(_STATS, 0.0)
        for _ in range(n):
            s = State(st.rarity, list(st.affs))
            c = sum(self.step(s, name, side) for name, side, _omen in moves)
            c += sum(price(o) or 0.0 for _n, _s, o in moves if o) + self.finish(s)
            total += c
            after = self.m.stats(s.affs)
            if pob_calc.gain({"base": self.m.cur}, {"base": self.m.cur, "stats": after}) > MIN_GAIN:
                wins += 1
                for k in _STATS:
                    acc[k] += after[k]
        return wins / n, total / n, {k: v / wins for k, v in acc.items()} if wins else None

    def options(self, st):
        """Próximos passos possíveis: [(texto, [(currency, lado, omen)], custo do passo)]."""
        out = []

        def opt(label, *moves):
            costs = [price(m[0]) for m in moves] + [price(m[2]) for m in moves if m[2]]
            if all(c is not None for c in costs):
                out.append((label, list(moves), sum(costs)))
        if st.rarity == "Normal":
            for q in ("Greater", "Perfect"):
                opt(f"{q} Orb of Transmutation", (f"{q} Orb of Transmutation", None, None))
        elif st.rarity == "Magic":
            if st.open:
                for q in ("Greater", "Perfect"):
                    opt(f"{q} Orb of Augmentation", (f"{q} Orb of Augmentation", None, None))
            e = self.essence_for(st)
            if e:
                opt(e[1], (e[1], None, None))
            opt("Greater Regal Orb", ("Greater Regal Orb", None, None))
        elif st.open:
            both = st.free("prefix") and st.free("suffix")
            opt("Greater Exalted Orb", ("Greater Exalted Orb", None, None))
            if both:
                opt("Omen of Sinistral Exaltation + Greater Exalted Orb (vem prefixo)",
                    ("Greater Exalted Orb", "prefix", "Omen of Sinistral Exaltation"))
                opt("Omen of Dextral Exaltation + Greater Exalted Orb (vem sufixo)",
                    ("Greater Exalted Orb", "suffix", "Omen of Dextral Exaltation"))
            if not any(a.desecrated for a in st.affs):
                opt(f"{self.bone} + Well of Souls", (self.bone, None, None))
        return out


# ---------------------------------------------------------------- parecer
@dataclass
class Advice:
    level: str
    title: str
    lines: list = field(default_factory=list)          # [(nível, texto)]


def allowed_item(item):
    return (item.is_equipment and item.rarity in ("Normal", "Magic", "Rare") and not item.unidentified
            and item.slot not in ("Jewel", "Flask", "Charm") and not getattr(item, "from_ocr", False))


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
        return Advice(INFO, "Para avaliar o craft, carregue o seu personagem do PoB na aba Equipamento.")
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
        models.append((_cache[key], cur, key))
    m, cur, key = max(models, key=lambda x: x[0].gain([Affix("prefix", "ctx", x[0].ctx)]))
    place = evaluator.POB_SLOT_PT.get(m.pos, m.pos)
    rival = cur.name or cur.base

    affs = affixes(item)
    st = State(item.rarity, affs)
    sim = Sim(m, item.slot, random.Random(7))
    wanted = _wanted(profile, item)
    now = m.gain(affs)
    lines = []
    if affs:
        np_, ns_ = (sum(1 for a in affs if a.side == s) for s in ("prefix", "suffix"))
        cap = 1 if item.rarity == "Magic" else 3
        lines.append(("info", f"Prefixos {np_}/{cap} · Sufixos {ns_}/{cap}"))
        for a in affs:
            others = [x for x in affs if x is not a]
            s = {"base": m.stats(others), "stats": m.stats(affs)}
            g = pob_calc.gain({}, s)
            guide = any(base_key(k) in wanted for k in _keys(a, m))
            note = pob_calc.summary({}, s) if abs(g) >= 1 else ("o guia pede; o PoB não conta" if guide
                                                              else "não rende nada na sua build")
            lines.append(("good" if g >= 8 else "mid" if g >= 1 or guide else "bad", f"{' / '.join(a.lines)}: {note}"))

    summary_now = pob_calc.summary({}, {"base": m.cur, "stats": m.stats(affs)})
    if st.rarity == "Rare" and not st.open:
        if now > MIN_GAIN:
            return Advice(DONE, f"Pronta, e ganha de {rival} ({place}): {summary_now}", lines + _finish_note(m))
        return Advice(STOP, f"Pare: não cabe mais mod e não ganha de {rival} ({place}): {summary_now}",
                      lines + [("info", "Veja o preço acima antes de se desfazer dela.")])

    # recomeçar numa branca igual: o parâmetro para continuar ou parar
    check()
    fresh_key = ("fresh",) + key
    if fresh_key not in _cache:
        fs, best = State("Normal", []), None
        for label, moves, cost in sim.options(fs):
            p, c, _ = sim.run(fs, moves)
            r = (c / p if p else float("inf"), label, p, c)
            best = min(best, r) if best else r
        _cache[fresh_key] = best
    fresh = _cache[fresh_key]
    res = []
    for label, moves, cost in sim.options(st):
        check()
        p, c, top = sim.run(st, moves)
        res.append((c / p if p else float("inf"), label, moves, cost, p, c, top))
    if not res:
        return Advice(INFO, "Sem o preço das currencies (poe.ninja) não dá para fazer a conta agora.", lines)
    res.sort(key=lambda r: r[0])
    per, label, moves, cost, p, total, top = res[0]

    ready = "" if m.cls in _NO_QUALITY else ", já com 20% de qualidade" + (" e a mesma runa" if m.runes else "")
    tail = [("info", f"Acerto = ganhar de {rival} ({place}){ready}. Chances estimadas: o jogo não publica o peso dos mods.")]
    if fresh and fresh[2]:
        again = f"uma branca igual acerta {_pct(fresh[2])}, com ≈ {_ex(fresh[0])} por acerto"
    else:
        again = "uma branca igual quase nunca acerta"
    if now > MIN_GAIN and st.rarity == "Rare":
        head = Advice(GO, f"Já ganha de {rival} ({place}): {summary_now}")
        lines.append(("info", f"Ainda cabe {st.open} mod(s). Próximo: {label} ({_ex(cost)}). Mod novo não tira os que já tem."))
        head.lines = lines + _hopes(m, sim, st, moves, wanted) + tail
        return head
    if p < MIN_CHANCE and (st.rarity == "Normal" or not fresh or fresh[2] < MIN_CHANCE):
        head = Advice(STOP, f"Não compensa craftar: só {_pct(p)} de chance de ganhar da sua")
        lines.append(("bad", f"Ganhar de {rival} ({place}) custaria ≈ {_ex(per)}. Compre pronta pelo Scan." if p else
                      f"Nenhum final simulado ganhou de {rival} ({place}). Compre pronta pelo Scan."))
    elif p < MIN_CHANCE:
        head = Advice(STOP, "Pare aqui: quase sem chance de ganhar da sua")
        lines.append(("bad", f"Mesmo terminando ({_ex(total)}), {_pct(p)} de chance; {again}."))
    elif st.rarity != "Normal" and fresh and per > fresh[0] * 1.15:
        head = Advice(STOP, "Pare aqui: sai mais barato começar outra branca")
        lines.append(("bad", f"Continuar: {_pct(p)} de chance, ≈ {_ex(per)} por acerto. Já {again}."))
    else:
        head = Advice(GO, f"Vale tentar: {label} ({_ex(cost)})")
        for r in res[:3]:                 # o melhor custo primeiro; os outros para quem quer gastar mais por um final melhor
            if r[4] < 0.004 or (r is not res[0] and r[0] > 12 * per):
                continue
            avg = pob_calc.summary({}, {"base": m.cur, "stats": r[6]})
            lines.append(("good" if r is res[0] else "info",
                          f"{r[1]} ({_ex(r[3])}): {_pct(r[4])} de chance de acerto; acertando, em média {avg}. "
                          f"Até o fim ≈ {_ex(r[5])}."))
        if st.rarity != "Normal":
            lines.append(("info", f"Para comparar: {again}."))
        lines += _hopes(m, sim, st, moves, wanted)
        lines.append(("info", f"Se o Scan tiver uma melhor que a sua por menos de {_ex(per)}, compre pronta."))
    head.lines = lines + tail
    if st.rarity == "Normal":
        head.lines += _better_bases(item, m, gear, wanted) + _ilvl_note(item, m)
    return head


def _pct(p):
    return "menos de 1%" if 0 < p < 0.01 else f"{p * 100:.0f}%"


def _keys(a, m):
    f = m.fam.get((a.side, a.group))
    return f.keys if f else ()


def _finish_note(m):
    if m.cls in _NO_QUALITY:
        return []
    return [("info", "Falta o acabamento: 20% de qualidade" + (" e a mesma runa da sua." if m.runes else "."))]


def _name(f, texts=None):
    """Nome curto da família, com o valor do melhor tier: "+4 to Level of all Melee Skills"."""
    return " / ".join(roll(texts or f.tiers[0][1], 1.0))


def _hopes(m, sim, st, moves, wanted):
    """O que torcer para vir no próximo passo."""
    name, side, _omen = moves[0]
    if name.startswith("Greater Essence"):
        return [("info", "A essência garante o mod: " + _name(None, next(x for x in sim.essences if x[1] == name)[3]) + ".")]
    s = State("Magic" if st.rarity == "Normal" else "Rare" if "Regal" in name else st.rarity, st.affs)
    pool = sim.pool(s, side)
    vals = sorted(((*m.value((f.side, f.group), st.affs), f) for f in pool), key=lambda x: -x[0])
    good = [v for v in vals if v[0] >= 8]
    guide = [v for v in vals if v[0] < 8 and f_wanted(v[2], wanted)]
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
        if f.tiers and (have is None or f.tiers[0][0] > have.tiers[0][0]) and have and m.value(k)[0] >= 8:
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
    txt = "; ".join(f"{n} ({pob_calc.summary({}, {'base': mine[2], 'stats': s})})" for _g, n, s in better)
    return [("mid", f"Bases que rendem mais que {item.base}, com os mesmos mods: {txt}."
                    + (" O guia pede esta pelo implícito, que o PoB não conta." if m.implicits else ""))]

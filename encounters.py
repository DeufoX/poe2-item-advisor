"""Monstro preso por essências e baú (strongbox): vale abrir assim ou jogar uma currency antes?

O programa lê a janelinha que o jogo mostra (OCR da tela, no mesmo botão dos itens) e faz a conta com os preços do
poe.ninja. Não clica em nada.

As chances da Vaal Orb no monstro de essência são da comunidade (Game Rant/Maxroll, patch 0.5), não oficiais. Para o
baú não há chance publicada: o conselho é por regra (tipo do baú e modificadores).
"""
import base64
import difflib
import math
import re
import statistics
from dataclasses import dataclass, field

from PIL import Image

import ground_reader
import ocr


@dataclass
class Panel:
    """O que a janelinha mostra (Overlay.show_panel)."""
    title: str
    head: str
    level: str = "good"                             # good / mid / bad / info
    sub: str = ""
    rows: list = field(default_factory=list)        # (texto, valor, nota, nível)
    notes: list = field(default_factory=list)       # (nível, texto)
    actions: list = field(default_factory=list)     # (texto do botão, o que faz)
    source: str = "Preços do poe.ninja"


def ex(v):
    """Valor curto em Exalted, com uma casa quando é baixo."""
    return f"{v:,.0f} ex".replace(",", ".") if abs(v) >= 10 else f"{v:.1f} ex".replace(".", ",")


def _clean(text):
    return re.sub(r"\s+", " ", text.replace("’", "'")).strip(" .,'\"*•")


# ------------------------------------------------------------------ monstro de essência
ESSENCE = re.compile(r"\bessence of\b", re.I)
CORRUPTED = ("Essence of Hysteria", "Essence of Delirium", "Essence of Horror", "Essence of Insanity")
NOT_NORMAL = CORRUPTED + ("Essence of the Abyss", "Essence of the Breach", "Essence of the Sanguar")
FREE, REROLL, ADD, NOTHING, UPGRADE = 0.35, 0.35, 0.25, 0.04, 0.01      # Vaal Orb: estimativa da comunidade
NEXT = {"Lesser": "", "": "Greater"}


# ícones que o jogo põe embaixo do monstro (12x12 RGB): dizem o que ainda dá para usar
ICONS = {
    "exalted": (
        "Tkk7T0c7Vk1BWlJCXllIcmtWXFVAWlNBXlg/XFY9U008VU09LSgeGBYSHh4YKyQcp52D2dK8koh1W04/KCccGx0WGBcSPTssJiEZ"
        "FhUQHBwWdHBeoJiIvLGToIpnlYJehXVbJCMbExIONDEoIh0WNjQrv7idmo16dWpOVk86n45rjnlddmVKcWhUPzsvLikhJyAafnZf"
        "rJ2Ce21VZVdAdmVNSkU1t6mBp5ZyoIpnUEY0LSYcJh4YMzErhnljY1Q4RjgiRzslRT4rW086mopaYVI3bls0KCIaLicehHdcbmtf"
        "WlVGQzklJiEZMywfRzwncV4/W0YoRDkpIB0VLighRDwvQzUiKSwnIiMfGxgTOC0eRzokZl1IWEktRjwrGRcTHxkUNi8jSTwoJCMY"
        "NisYPDIbRTsrWk46ZFU2Xk04ExQOGBUTGxYRISIcMjcxOjcvKSUYNSwecmNGbV9KODIlEhMNCgoIFxQQHBYSDAwKDhANLS0pSkpE"
        "QkA9NzQrNC4oCwwJCwsICQkHExENFhQNCwsGDQ0IDAwHFhcSEA4KCQoGDAsIDQwJDQwJDg0KEQ8L"),
    "vaal": (
        "TEk3TUg4U04+W1RCW1M/WE46XFVAWlM/X1hCXlZAU005Uk45LCcdGhcSNB8XSzgrPiIabjshdFAwMiUeSDYtJB4YGRcSPTotJSIY"
        "VB8azFFCkko4yj4075t23WFCjy8kx2NWvkIlNRgRNDAmKB4Wvj82tj40dCwk5lhD43pI+Kls00Itsl5K8F4+qC8lLSggUD81pD0u"
        "pEo7Ww4NaB4UtWtGkUItpUMrsV5KyVc9ylRDLiUfR0EydT0xm003dSQhfygc1Vw5tUo2u0c0vW5Sky4bs3JXKCIaYldLukMzkjs0"
        "Ww4HUxANfCUanjkokjgjokk2t047zW5THh4VKiEhZx8idy4mMg0IPAwIQRILOwsGRAsLgSwjbTcsgiwgGBcSHxkVSRwmMRMOchoV"
        "VxYRUhYMWx0RYh4YGwoGUhANMxIPFhcRGxURPh8iq09JbywjiCoijjgjnzQnfDswrF87hy0lCgsKFBMQGxURCwwKVicrWDAlKhgR"
        "MxUPJA8MQScoXighFxAMCAoIEA8MGRMNDAwHDg4JCwwHDAwIDg0KCgoHCwoHCwsGDAwGDQwHEA8K"),
    "alchemy": (
        "TEg5ODQlQz4vSUUzSEMvRkAuSUMyS0M0TkU3RUAuQTsuQj8uOzcrFBQPKyofUEg9Wk07v7OSf3JWPjsyFxYTGxoWFRMQKScgNTAk"
        "KCUdbWVPT0QwXk87eWRBrZl1dm9dZmlkGhoXFhQRJCEbNCsgNzQqMiocQzYqWUsxinJObF1CTD4ub2NJPTQoFhQSIRwZNi4jKykh"
        "NTIkU0s5V0gyfmlIkn9emIBcbV1FVFFDFhQSIBwYOC8kOTgtIyUfOjYsgWxLiXFLbl08lW8+wJ9nYldHLzAuHBoWLiYcLywlNjIk"
        "OjIncV9Af2lEWEUwY04wdFo1hGtDNDEmFxURMiogJCUfTUxIMS4lRDcnZFQ9ZVA2TTojOyoTQTAWISIgEhEOLSUdExQRTk5SYWJj"
        "GxYMMCkgUUApRzkmMyYZRDckIScpDw4NKyMbDQ0LGxsYLzM2UVhdT0pJRDIhJx4UJB4SJSIYDg0JDw0NKSQbCwoJCwsJDAwKGh4f"
        "OD0/QkRIJywvISAbCQsICQgGCgkIKSUYFRMOFxQOFhQPFRQQFBQOERAOERANEhIPFRIMFRMNExIN"),
    "regal": (
        "QTssPDYpRD4vSkM0SEEyR0EyTEMySkM0SkQ2RkAzQDssSEEyKCUcFhUUQUVeRFuEY2yZamiLW1lfT0Y9OzcuGBgTEhMMPDUrIyAX"
        "R0teYXKWVWR9cYCjdXWSl4V+rJ1+tKCCdWBHFhURMywlIx8XVl1/eJfcVXKiYHOXcHZ/fHZ8kINxnI1zo4pnSDstLykfJCIXUFl0"
        "X4/SYJDZVWB2c2VXiX5nd2pPbFxEVUc2bF08LCceIyEZZHaVTnKkMDVKRFp0a2NdQTcgmoJUjWpCXEYoTkIrIyAYIh8deJDFSWuk"
        "VHevTlVuZFxmTD8mTzwgU0AlUkEnKiUZHhwWISAeYXaoS26dWYnCSVR1T1Z+alc/eFs0Y1I6cF47GhcQFxYSHx4fUGqdNVeFMFJ2"
        "Ji85OT1NRzkmalQyXVA1YlI1DQ0JFxQSGxUTGSA1HSk7GxwnFhITJR8aRDQhVkQpV0YrHhwTCgsGFxMSGhcSCgkHCwwHCwwHCwwH"
        "DQ0MGxsXPjQkQTUjCwsJCQkFEg4LHRoPFBMOFhMOFhMNFhMNFBMPEA8LEhIOEhINExIMFRUOFhMQ")}
ICON_SIZE, ICON_DOWN, ICON_SIDE = 52 / 563, 54.5 / 563, 31.5 / 563      # em relação à largura da frase do monstro


def _norm(raw):
    m = sum(raw) / len(raw)
    d = [v - m for v in raw]
    s = math.sqrt(sum(v * v for v in d)) or 1
    return [v / s for v in d]


_ICONS = {k: _norm(base64.b64decode(v)) for k, v in ICONS.items()}


def _scores(img, cx, cy, size):
    """{ícone: semelhança} do quadradinho com centro em (cx, cy)."""
    box = tuple(round(v) for v in (cx - size / 2, cy - size / 2, cx + size / 2, cy + size / 2))
    if box[0] < 0 or box[1] < 0 or box[2] > img.width or box[3] > img.height:
        return {}
    px = _norm(img.crop(box).resize((12, 12), Image.BOX).tobytes())
    return {name: sum(a * b for a, b in zip(px, tpl)) for name, tpl in _ICONS.items()}


def read_icons(img, mark, floor=0.72):
    """{'exalted', 'vaal'} que aparecem embaixo da frase do monstro (um no meio, ou dois lado a lado)."""
    w, found, img = mark.w, {}, img.convert("RGB")
    for side in (0, -1, 1):
        for dx in (-0.006, 0, 0.006):
            for dy in (-0.008, -0.004, 0, 0.004, 0.008):
                for n, v in _scores(img, mark.cx + w * (side * ICON_SIDE + dx), mark.cy + w * (ICON_DOWN + dy),
                                    w * ICON_SIZE).items():
                    found[n] = max(found.get(n, 0), v)
    return {n for n, v in found.items() if v >= floor} & {"exalted", "vaal"}


def read_box_icons(img, b, ui, floor=0.72):
    """Ícones embaixo do quadro do baú. ui: tamanho da interface (1 = tela de 1440 de altura)."""
    size, img = 52 * ui, img.convert("RGB")
    found = {}
    for side in (0, -31.5, 31.5):                    # um no meio, ou dois lado a lado
        best = (0, 0, 0)
        for dy in range(26, 100, 4):                 # procura descendo a partir da última linha...
            for dx in range(-20, 21, 4):             # (a leitura às vezes sai um pouco torta)
                x, y = b.last.cx + (side + dx) * ui, b.last.cy + dy * ui
                best = max(best, (max(_scores(img, x, y, size).values(), default=0), x, y))
        if best[0] < 0.4:
            continue
        for k in (0.96, 1, 1.04):                    # ...e acerta a posição onde ficou mais parecido
            for dx in (-2, 0, 2):
                for dy in (-3, -1.5, 0, 1.5, 3):
                    for n, v in _scores(img, best[1] + dx * ui, best[2] + dy * ui, size * k).items():
                        found[n] = max(found.get(n, 0), v)
    return {n for n, v in found.items() if v >= floor}


def tier(name):
    first = name.split()[0]
    return "Corrupted" if name in CORRUPTED else first if first in ("Lesser", "Greater", "Perfect") else ""


def read_essences(lines, names):
    """(essências, já corrompido, frase do monstro) do monstro preso; ([], False, None) se a tela não mostra um."""
    mark = next((l for l in lines if _is_mark(l.text)), None)
    if mark is None:
        return [], False, None
    known = {n: o for n, o in names.items() if ESSENCE.search(n)}
    found, corrupted = [], False
    for l in sorted(lines, key=lambda l: l.y):
        if not mark.y - mark.h * 22 < l.y < mark.y + mark.h * 6 or abs(l.cx - mark.cx) > mark.w * 0.6:
            continue
        t = _clean(l.text).lower()
        if t == "corrupted":
            corrupted = True
        elif l.y < mark.y and ESSENCE.search(t):
            hit = t if t in known else next(iter(difflib.get_close_matches(t, known, 1, 0.86)), None)
            if hit and tier(known[hit]).lower() in ("", "corrupted", t.split()[0]):
                found.append(known[hit])
    return found, corrupted, mark


def _is_mark(text):
    """ "The monster is imprisoned by powerful Essences." (itálico: o OCR erra algumas letras)."""
    t = re.sub(r"[^a-z ]", "", text.lower())
    return "powerful essence" in t and difflib.SequenceMatcher(
        None, t, "the monster is imprisoned by powerful essences").ratio() > 0.7


def essence_pools(pricer):
    """{tier: [valor de cada essência]}; Corrupted = as quatro que saem da Vaal Orb."""
    pools = {}
    for r in pricer.ninja_rows:
        if r["cat"] == "Essences" and ESSENCE.search(r["name"]) and (r["name"] not in NOT_NORMAL or r["name"] in CORRUPTED):
            v = pricer.ninja_value(r["name"])
            if v and (r.get("volume") or 0) / r["div"] >= 5:       # quase sem venda: o preço não é real
                pools.setdefault(tier(r["name"]), []).append(v)
    return pools


def essence_math(values, pools, exalt, vaal):
    """Ganho médio (já sem o custo) de usar Exalted e de usar Vaal Orb. values: [(tier, valor)]."""
    mean = {t: statistics.mean(v) for t, v in pools.items() if v}
    now = sum(v for _, v in values)
    new = [v for t in ("Greater", "Perfect") for v in pools.get(t, [])]      # a que entra pode ser das duas
    extra = statistics.mean(new) if new else 0
    reroll = sum(mean.get(t, v) for t, v in values) - now
    up = 0
    greater = [v for t, v in values if t == "Greater"]
    if greater:
        up = mean.get("Corrupted", 0) - min(greater)
    elif any(t in NEXT for t, _ in values):
        up = sum(mean.get(NEXT[t], v) - v for t, v in values if t in NEXT)
    return {"now": now, "exalt": extra - exalt, "exalt_typical": statistics.median(new or [0]),
            "vaal": REROLL * reroll + ADD * extra + UPGRADE * up - vaal, "reroll": reroll}


def essence_panel(found, corrupted, pricer, icons=None):
    """icons: o que read_icons achou ({'exalted', 'vaal'}); None = não deu para olhar."""
    pricer.load_ninja()
    values = [(tier(n), pricer.ninja_value(n) or 0) for n in found]
    exalt, vaal = pricer.ninja_value("Exalted Orb") or 1, pricer.ninja_value("Vaal Orb")
    pools = essence_pools(pricer)
    rows = sorted(((n, ex(v) if v else "sem preço", "", "good" if v >= 10 else "info" if v < 1 else "")
                   for n, (_, v) in zip(found, values)), key=lambda r: -pricer_value(pricer, r[0]))
    now = sum(v for _, v in values)
    p = Panel("Monstro de essência", "", sub=f"As essências valem {ex(now)}", rows=rows)
    if corrupted:
        p.head = "PODE ABRIR: já está corrompido"
        return p
    if not pools.get("Greater") or not vaal:
        p.head, p.level = "SEM PREÇO AGORA: não dá para fazer a conta", "info"
        return p
    if icons is not None and not icons:
        p.head = "ABRA ASSIM"
        p.notes.append(("info", "Não há ícone de currency embaixo do monstro: não dá para usar mais nada nele."))
        return p
    m = essence_math(values, pools, exalt, vaal)
    can_ex, can_vaal = (icons is None or "exalted" in icons), (icons is None or "vaal" in icons)
    use_ex, use_vaal = can_ex and m["exalt"] > exalt * 0.25, can_vaal and m["vaal"] > vaal * 0.25
    if use_ex:                                           # um passo por vez: a Vaal Orb tranca o monstro
        p.head = "JOGUE UM EXALTED"
        p.notes.append(("good", f"Exalted ({ex(exalt)}): entra mais uma essência. Na média vale "
                                f"{ex(m['exalt'] + exalt)}, mas metade vale menos de {ex(m['exalt_typical'])}."
                        + ("" if icons else " Só dá se o ícone do Exalted aparecer embaixo do monstro.")))
        p.notes.append(("info", "Depois aperte o botão de novo: ele diz se vale a Vaal Orb com as essências novas."
                        if can_vaal else "Depois pode abrir."))
        return p
    if use_vaal:
        p.head, p.level = "JOGUE A VAAL ORB", "mid"      # aposta: dá lucro na média, não em cada monstro
        p.notes.append(("mid", f"Vaal Orb ({ex(vaal)}): lucro médio de ~{ex(m['vaal'])}, mas é aposta."
                        + (" As essências são baratas, então você tem pouco a perder se elas trocarem."
                           if m["reroll"] > 0 else "")))
        if any(t == "Greater" for t, _ in values) and pools.get("Corrupted"):
            p.notes.append(("info", "Raro (~1%): uma Greater vira corrompida (média de "
                                    f"{ex(statistics.mean(pools['Corrupted']))})."))
        p.notes.append(("info", "Ela pode soltar o monstro na hora (~35%): as essências continuam suas, só fique pronto "
                                "para a luta."))
        p.notes.append(("info", "Chances da Vaal Orb: estimativa da comunidade, não oficial. Não quer apostar? Abra assim."))
        return p
    p.head = "ABRA ASSIM"
    if can_vaal:
        p.notes.append(("bad", "Não corrompa: a Vaal Orb pode trocar essas essências por outras mais baratas."
                        if m["reroll"] < 0 else f"Vaal Orb ({ex(vaal)}) não se paga aqui."))
    return p


def pricer_value(pricer, name):
    return pricer.ninja_value(name) or 0


# ------------------------------------------------------------------ baú (strongbox)
N = r"[\d(][\d()\-—–. ]*"
# "Armourer's Strongbox"; identificado, o nome ganha os afixos: "Frosted Armourer's Strongbox of Ascendance"
BOX = re.compile(r"^([a-z' -]*?)\bstrongbox( of [a-z' -]+)?$", re.I)
KINDS = ("researcher", "arcane", "armourer", "blacksmith", "jeweller", "gemcutter", "cartographer", "ornate", "large")
IMPLICIT = re.compile(r"^gu.{2,8}?\d+\)?(?:packs?|of)(?!.*(?:magic|rare))", re.I)          # (sem os espaços)     # todo baú tem: não é modificador
GOOD = [        # sufixos que rendem: (texto do jogo, explicação)
    (N + r"%? more quantity of contained", "mais quantidade de itens"),
    (N + r"%? more rarity of contained", "mais raridade nos itens"),
    (r"contains " + N + r" ?additional unique", "traz únicos a mais"),
    (r"contains " + N + r" ?additional exceptional", "traz bases excepcionais"),
    (r"contains " + N + r" ?additional runes?\b", "traz runa a mais"),
    (r"contains " + N + r" ?additional djinn baryas?", "traz Djinn Barya a mais"),
    (r"contains " + N + r" ?additional inscribed ultimatums?", "traz Inscribed Ultimatum a mais"),
    (r"contains " + N + r" ?additional unusual tablets?", "traz tablets a mais"),
    (r"\+?" + N + r" ?chest l[ei]v", "itens de nível maior"),
]
# segunda linha de um modificador que já foi contado: mostra, mas não conta de novo
SECOND = [(r"^\D?(1[0-9il]|[il]\d|20)\s?(?:%|96) more rarity", "um pouco mais de raridade", "good"),   # vem com uma armadilha
          (r"rarity of items dropped", "monstros largam itens mais raros", "good"),
          (r"effectiveness of strongbox", "monstros mais fortes", "danger")]
MEH = [r"contains identified items", r"contained items have .*(quality|sockets)"]
DANGER = [(r"^explodes", "explode ao abrir"), (r"detonates nearby corpses", "explode os corpos em volta"),
          (r"ice nova", "solta Ice Nova"), (r"freezes you", "congela você"), (r"firestorm", "solta Firestorm"),
          (r"ignites you", "põe fogo em você"), (r"volatile crags", "solta pedras que explodem"),
          (r"lightning storms", "solta tempestade de raio"), (r"chaos barr\w+", "solta projéteis de caos"),
          (r"caustic ground", "deixa chão venenoso"), (r"^cursed by|winter hags", "maldição das Winter Hags"),
          (r"hex curse", "amaldiçoa você"), (r"rogue exiles?", "vem com um Rogue Exile"),
          (r"stream of monsters", "vem muito monstro"), (r"packs of rare monsters", "vem com monstros raros")]
PREFIX = [r"summons skeletons", r"^guarded\b", r"packs? .{0,12}monsters", r"revives nearby", r"contained non-unique", r"contained magic and rare",
          r"precursor tablets?", r"chance to be upgraded", r"guarding rare monsters"]
PLAIN = [(r"summons skeletons", "invoca esqueletos"), (r"packs? .{0,4}magic monsters", "vem com monstros mágicos"),
         (r"packs? .{0,4}monsters", "vem com mais monstros"), (r"camou?flaged monsters", "vem com monstros escondidos"),
         (r"revives nearby", "revive os monstros em volta"), (r"guarding rare monsters", "monstros raros mais fortes"),
         (r"precursor tablets?", "traz um Precursor Tablet a mais"), (r"chance to be upgraded", "chance de melhorar orbs"),
         (r"contains identified", "itens já identificados"), (r"items have .*quality", "itens com qualidade"),
         (r"items have .*sockets", "itens com mais sockets"), (r"contained", "limita o tipo de item")]
RICH = ("researcher",)                               # larga currency
FAIR = ("ornate", "cartographer")
LATIN = {"researcher": "currency", "ornate": "itens mais raros", "cartographer": "waystones"}


@dataclass
class Box:
    name: str
    kind: str
    rarity: str
    good: list = field(default_factory=list)
    danger: list = field(default_factory=list)
    plain: list = field(default_factory=list)        # nem bom nem perigoso
    lines: int = 0                   # linhas lidas no quadro
    unknown: int = 0
    prefixes: int = 0
    suffixes: int = 0
    corrupted: bool = False
    title: object = None             # linha do nome na tela
    last: object = None              # última linha do quadro
    icons: object = None             # currencies que o jogo deixa usar (read_box_icons); None = não olhou
    unidentified: bool = False       # falta identificar: há modificador escondido

    @property
    def mods(self):
        return self.prefixes + self.suffixes + self.unknown


def _under(l, cursor):
    return l.x - 8 <= cursor[0] <= l.x + l.w + 8 and l.y - 6 <= cursor[1] <= l.y + l.h + 6


def read_box(lines, cursor, rarity_of=lambda l: "Normal"):
    """O baú perto do mouse, ou None."""
    titles = [l for l in lines if BOX.match(_clean(l.text)) and abs(l.cx - cursor[0]) < max(l.w, l.h * 30)
              and abs(l.cy - cursor[1]) < l.h * 25]
    if not titles:
        return None
    title = min(titles, key=lambda l: abs(l.cy - cursor[1]) + abs(l.cx - cursor[0]))
    if any(_under(l, cursor) for l in lines if l is not title and not BOX.match(_clean(l.text))
           and abs(l.cx - title.cx) > title.h * 3):
        return None                                  # o mouse está em outro rótulo: é um item no chão
    before, of = BOX.match(_clean(title.text)).groups()
    words = [w.removesuffix("'s") for w in before.lower().split()]
    kind = next((k for w in reversed(words) for k in difflib.get_close_matches(w, KINDS, 1, 0.8)), "")
    b = Box(title=title, name=_clean(title.text).title().replace("'S", "'s"), kind=kind, rarity="Normal")
    last, first = title, True
    for l in sorted((l for l in lines if l.y > title.y), key=lambda l: l.y):
        if abs(l.cx - title.cx) > title.h * 3.6:
            continue
        if l.y - (last.y + last.h) > max(45, last.h * 3.2):
            break
        prev, last = last, l
        b.lines += 1
        t = _clean(re.sub(r"[iIl1]\)", "d", l.text)).lower()
        t = re.sub(r"[o0°]/[o0]", "%", t)            # o OCR lê D como I)
        if t == "corrupted":
            b.corrupted = True
            continue
        if difflib.SequenceMatcher(None, t, "unidentified").ratio() > 0.85:
            b.unidentified = True
            continue
        good = next((why for rx, why in GOOD if re.search(rx, t)), None)
        extra = re.match(r"contains " + N + r" ?additional (.+)", t)
        if extra and not good and "precursor" not in t:      # prêmio que não está na lista: diz qual é
            good = f"traz a mais: {extra[extra.lastindex].title()}"
        bad = next((why for rx, why in DANGER if re.search(rx, t)), None)
        packs = re.search(r"(\d+)\)?\s*(?:packs?\b|of\b)(?!.*(magic|rare))", t) if t.startswith("gu") else None
        if packs:                                    # o baú já vem com alguns; o modificador soma mais
            bad = f"{'vem com' if first else 'mais'} {packs[1]} grupos de monstros"
        # "first" só cai na linha dos monstros: texto do cenário atrás do quadro pode vir antes dela
        if bad:
            b.danger.append(bad)
        implicit = first and IMPLICIT.match(t.replace(" ", ""))
        first = first and not implicit
        if implicit:
            continue
        second = next(((why, lv) for rx, why, lv in SECOND if re.search(rx, t)), None)
        if second:
            getattr(b, second[1]).append(second[0])
            continue
        if good:
            b.good.append(good)
            b.suffixes += 1
            continue
        if any(re.search(rx, t) for rx in MEH):
            b.suffixes += 1
        elif bad or any(re.search(rx, t) for rx in PREFIX):
            b.prefixes += 1
        elif abs(l.cx - title.cx) > title.h * 0.6 or len(t) < 8 or l.y - prev.y > title.h * 3:
            continue                                 # texto solto do cenário
        else:
            b.unknown += 1                           # modificador novo ou mal lido: mostra como está no jogo
        if not bad:
            b.plain.append(next((why for rx, why in PLAIN if re.search(rx, t)), t))
    b.last = last
    text = " ".join(re.sub(r"[o0°]/[o0]", "%", _clean(l.text).lower()) for l in lines if title.y < l.y <= last.y)
    both = [re.search(rx, text) for rx in (r"(\d{2,3}?)\s?(?:%|96) more rarity",
                                                r"(\d{2,3}?)\s?(?:%|96) increased rarity of items dropped")]
    if all(both) and int(both[0][1]) > int(both[1][1]) + 45:
        b.suffixes += 1                              # o jogo soma na mesma linha: são dois modificadores de raridade
    if b.mods <= 2 and (of or len(words) > bool(kind)):      # o nome de um baú mágico conta os afixos dele
        b.suffixes = max(b.suffixes, bool(of))
        b.prefixes = max(b.prefixes, len(words) > bool(kind))
    color = rarity_of(title)
    b.rarity = "Rare" if b.mods > 2 or (b.mods and color == "Rare") else "Magic" if b.mods else \
        color if color in ("Magic", "Rare") else "Normal"
    return b


def read_box_screen(img, lines, cursor, ui=None):
    """Acha o baú nas linhas já lidas e lê de novo só o quadro dele, para não faltar modificador."""
    ui = ui or img.height / 1440
    b = read_box(lines, cursor, lambda l: ground_reader._rarity_from_color(img, l))
    if b is None:
        return None
    t = b.title
    x, y = max(0, int(t.cx - t.h * 22)), max(0, int(t.y - t.h * 2))
    crop = img.crop((x, y, min(img.width, int(t.cx + t.h * 22)), min(img.height, int(t.y + t.h * 24))))
    again = read_box(ocr.read_lines(crop), (t.cx - x, t.cy - y), lambda l: ground_reader._rarity_from_color(crop, l))
    if again and again.kind == b.kind and again.lines >= b.lines:
        again.corrupted |= b.corrupted
        again.unidentified |= b.unidentified
        again.icons = read_box_icons(crop, again, ui)
        return again
    b.icons = read_box_icons(img, b, ui)
    return b


def box_panel(b, price):
    """price(nome) -> valor em Exalted ou None."""
    def cost(name):
        v = price(name)
        return f"{name} ({ex(v)})" if v else name
    what = LATIN.get(b.kind)
    p = Panel(b.name, "ABRA ASSIM", sub={"Normal": "Normal, sem modificadores", "Magic": "Mágico",
                                         "Rare": "Raro"}[b.rarity] + (" · corrompido" if b.corrupted else "")
              + (" · não identificado" if b.unidentified else ""))
    if b.mods and not b.unidentified:
        p.sub += f" · {b.mods} modificador" + ("es" if b.mods > 1 else "")
    p.rows = [(t[0].upper() + t[1:], tag, "", lv) for found, tag, lv in (
        (b.good, "bom", "good"), (b.danger, "cuidado", "bad"), (b.plain, "neutro", "info")) for t in dict.fromkeys(found)]
    if b.corrupted:
        p.notes.append(("info", "Corrompido: não aceita mais currency."))
    elif b.unidentified and (b.kind in RICH or b.kind in FAIR):
        p.head = "USE UM SCROLL OF WISDOM"
        p.notes.append(("good", "Não identificado: há modificador escondido, e o jogo só deixa jogar outra currency "
                                "depois de identificar. Depois aperte o botão de novo."))
    elif b.unidentified:
        p.notes.append(("info", "Não identificado: um Scroll of Wisdom só mostra o modificador escondido. Nesse tipo "
                                "de baú não compensa gastar currency, então dá para abrir direto."))
    elif b.kind in RICH:
        p.level = "good"
        if b.rarity == "Normal":
            p.head = f"JOGUE {cost('Orb of Alchemy').upper()}"
            p.notes.append(("good", "É o baú que larga currency: o que mais compensa. Depois aperte o botão de novo."))
        elif b.rarity == "Magic" and not b.good:
            p.head = f"JOGUE {cost('Orb of Alchemy').upper()}"
            p.notes.append(("good", "É o baú que larga currency, e este não tem nenhum modificador bom: o Alchemy troca "
                                    "tudo por 4 novos. Depois aperte o botão de novo."))
        elif b.rarity == "Magic" and b.mods < 2:
            p.head = f"JOGUE {cost('Orb of Augmentation').upper()}"
            p.notes.append(("good", "Já tem modificador bom e falta um. Depois use Regal e aperte o botão de novo."))
        elif b.rarity == "Magic":
            p.head = f"JOGUE {cost('Regal Orb').upper()}"
            p.notes.append(("good", "Mantém o que é bom, vira raro e ganha mais um modificador. Depois aperte o botão de novo."))
        elif "exalted" in (b.icons or ()) or b.mods < 6:                 # já vimos baú com 7 modificadores
            p.head = f"JOGUE {cost('Exalted Orb').upper()}"
            p.notes.append(("good", "Ainda cabe modificador" + (
                ". As armadilhas já estão cheias: o próximo deve ser um dos que rendem."
                if b.prefixes >= 3 and not b.unknown else ": pode vir um dos que rendem ou uma armadilha.")
                + " Depois aperte o botão de novo."
                + ("" if "exalted" in (b.icons or ()) else " Se o ícone dele não aparecer embaixo do baú, abra assim.")))
        else:
            p.notes.append(("info", "O ícone do Exalted não aparece embaixo do baú: ele já está cheio (ou você está sem "
                                    "Exalted)."))
    elif b.kind in FAIR:
        if b.rarity == "Normal":
            p.head = f"JOGUE {cost('Orb of Transmutation').upper()}"
            p.notes.append(("good", f"Baú de {what}: vale gastar pouco. Depois aperte o botão de novo."))
        elif b.rarity == "Magic" and b.mods < 2 and not b.good:
            p.head = f"JOGUE {cost('Orb of Augmentation').upper()}"
            p.notes.append(("good", "Barato, e pode vir mais quantidade ou raridade."))
        else:
            p.notes.append(("info", f"Baú de {what}: não compensa gastar Regal, Exalted ou Vaal nele."))
    elif b.kind or not b.good:
        p.notes.append(("info", "Esse tipo de baú raramente paga a currency gasta. Guarde para o Researcher's Strongbox."))
    if not b.corrupted:
        p.notes.append(("info", "Conselho por regra de guias da comunidade; não há chance oficial para baús."))
    return p


def find(img, lines, cursor, names, pricer):
    """Panel do monstro de essência ou do baú que está na tela; None se não há nenhum dos dois."""
    found, corrupted, mark = read_essences(lines, names)
    if found:
        return essence_panel(found, corrupted, pricer, read_icons(img, mark))
    b = read_box_screen(img, lines, cursor)
    if b is None:                                    # o fundo às vezes atrapalha a leitura da tela inteira
        r = img.height
        x, y = max(0, int(cursor[0] - r * 0.45)), max(0, int(cursor[1] - r * 0.4))
        near = img.crop((x, y, min(img.width, int(cursor[0] + r * 0.45)), min(img.height, int(cursor[1] + r * 0.1))))
        b = read_box_screen(near, ocr.read_lines(near), (cursor[0] - x, cursor[1] - y), img.height / 1440)
    if b:
        pricer.load_ninja()
        return box_panel(b, pricer.ninja_value)
    return None

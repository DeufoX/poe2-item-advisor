"""Bônus permanentes da campanha: o que tem em cada mapa, como pegar e qual opção escolher.

O mapa atual vem do log do jogo (client_log). Lista das recompensas: poe2db.tw (Quest e páginas de cada área, 1.0).
Onde há escolha, vale a do guia ("advisor_quests" no arquivo da build); sem ela, a mais usada numa amostra de
personagens do poe.ninja (30/12/2026). O site recusa consulta de programa, por isso a amostra vem pronta aqui.
"""
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Reward:
    id: str
    act: int
    place: str              # nome do mapa, como aparece no jogo
    areas: tuple            # códigos do log onde se pega
    how: str                # o que fazer
    gain: str               # o que ganha ("" quando é escolha)
    must: bool = False      # Espírito e pontos de passiva: não dá para repor com item
    near: tuple = ()        # mapas de onde sai o caminho para este (opcional)
    town: str = ""          # entrega na cidade: com quem falar
    points: tuple = ()      # onde o log escreve que você recebeu os 2 pontos
    options: tuple = ()     # (nome no jogo, efeito)


PTS = "2 pontos de passiva"
REWARDS = (
    Reward("beira", 1, "Clearfell", ("G1_2",), "Mate Beira of the Rotten Pack e use o item que ela deixa",
           "+10% de resistência a frio"),
    Reward("crowbell", 1, "Hunting Grounds", ("G1_11",), "Mate The Crowbell", PTS, True, points=("G1_11",)),
    Reward("king", 1, "Freythorn", ("G1_12",), "Mate The King in the Mists e use o crânio que ele deixa",
           "+30 de Espírito", True, near=("G1_11",)),
    Reward("lute", 1, "Ogham Farmlands", ("G1_13_1",), "Ache a cabana da Una e pegue o Una's Lute", PTS, True,
           town="Una", points=("G1_town", "G1_13_1")),
    Reward("candlemass", 1, "Ogham Manor", ("G1_15",), "Mate Candlemass e use o item que ele deixa",
           "+20 de vida máxima"),
    Reward("kabala", 2, "Keth", ("G2_4_1",), "Mate Kabala, Constrictor Queen", PTS, True, points=("G2_4_1",)),
    Reward("relic", 2, "Valley of the Titans", ("G2_6",),
           "Ponha uma Clan Relic no altar perto do waypoint. A Sun fica em The Bone Pits; a Kabala, na região de Keth",
           "", True, near=("G2_5_2", "G2_4_1", "G2_4_2", "G2_4_3"),
           options=(("Kabala Clan Relic", "+1 espaço de charm e 30% mais cargas de charm"),
                    ("Sun Clan Relic", "+1 espaço de charm e 30% mais duração de charm"))),
    Reward("letter", 2, "Deshar", ("G2_8",), "Ache a Final Letter no Fallen Dekhara", PTS, True,
           town="Shambrin", points=("G2_town", "G2_8")),
    Reward("garukhan", 2, "The Spires of Deshar", ("G2_9_2",), "Clique no altar Sisters of Garukhan",
           "+10% de resistência a raio"),
    Reward("silverfist", 3, "Jungle Ruins", ("G3_3",), "Mate Mighty Silverfist", PTS, True, points=("G3_3",)),
    Reward("venom", 3, "The Venom Crypts", ("G3_4",), "Ache a origem do veneno dos Orok", "", near=("G3_3",),
           town="Servi",
           options=(("Venom Draught of Stone", "25% mais limite de atordoamento"),
                    ("Venom Draught of the Veil", "30% mais limite de ailment elemental"),
                    ("Venom Draught of Clarity", "25% mais regeneração de mana"))),
    Reward("blackjaw", 3, "Jiquani's Machinarium", ("G3_6_1",), "Mate Blackjaw, the Remnant e use The Flame Core",
           "+10% de resistência a fogo"),
    Reward("ignagduk", 3, "The Azak Bog", ("G3_7",), "Mate Ignagduk, the Bog Witch e use o crânio que ela deixa",
           "+30 de Espírito", True, near=("G3_2_2",)),
    Reward("heart", 3, "Aggorat", ("G3_16",),
           "Pegue o Sacrificial Heart (cai de Vaal Goliath), ponha no altar e use a adaga", PTS, True,
           points=("G3_16",)),
    Reward("omniphobia", 4, "Journey's End", ("G4_2_2",),
           "Solte Freya Hartlin (precisa dos Verisium Spikes) e mate Omniphobia", PTS, True, town="Tujen",
           points=("G4_town", "G4_2_2")),
    Reward("shark", 4, "Whakapanu Island", ("G4_3_1",), "Mate Great White One e pegue a Shark Fin", "",
           town="Kaimana (no cais, em frente ao navio)",
           options=(("Kaom's Lesson", "30% mais armadura, evasão e escudo de energia"),
                    ("Rakiata's Lesson", "15% da armadura contra dano elemental, deflexão igual a 12% da evasão "
                                         "e recarga do escudo 12% mais rápida"))),
    Reward("navali", 4, "Eye of Hinekora", ("G4_4_1",), "Preste homenagem no Silent Hall (Navali's Rest)",
           "5% mais mana máxima"),
    Reward("tawhoa", 4, "Halls of the Dead", ("G4_4_2",), "Complete o Tawhoa's Test", "", options=(
        ("Dexterity Tattoo of Tawhoa", "+5 de Destreza"),
        ("Lightning Tattoo of Tawhoa", "+5% de resistência a raio"))),
    Reward("tasalio", 4, "Halls of the Dead", ("G4_4_2",), "Complete o Tasalio's Test", "", options=(
        ("Intelligence Tattoo of Tasalio", "+5 de Inteligência"),
        ("Cold Tattoo of Tasalio", "+5% de resistência a frio"))),
    Reward("ngamahu", 4, "Halls of the Dead", ("G4_4_2",), "Complete o Ngamahu's Test", "", options=(
        ("Strength Tattoo of Ngamahu", "+5 de Força"),
        ("Fire Tattoo of Ngamahu", "+5% de resistência a fogo"))),
    Reward("yama", 4, "Trial of the Ancestors", ("G4_4_2", "G4_4_3"),
           "Mate Yama The White, entre no Trial of the Ancestors e fale com Navali no topo", PTS, True,
           points=("G4_4_3", "G4_4_2")),
    Reward("justice", 4, "Abandoned Prison", ("G4_5_1",),
           "Pegue a Chapel Key, abra The Chapel e use a Goddess of Justice", "", near=("G4_5_2",), options=(
               ("Goddess of Justice (vida)", "frascos recuperam 30% mais vida"),
               ("Goddess of Justice (mana)", "frascos recuperam 30% mais mana"))),
    Reward("vial", 5, "The Cisterns", ("G5_3_1",), "Desentupa a Waterwheel", "5% mais vida máxima",
           town="Elwynian"),
    Reward("thrax", 5, "The Grand Arena", ("G5_6",), "Mate Thrax, Cyclops of Trarthus", PTS, True, near=("G5_5",),
           town="Cedrus", points=("G5_town", "G5_6")),
    Reward("blight", 5, "Blighted Crypt", ("G5_8_2",), "Mate Heart of the Blight e use o crânio que fica",
           "+40 de Espírito", True, near=("G5_8_1",)),
    Reward("armando", 5, "Den of Pleasure", ("G5_4",), "Mate Armando, the Showman no Theater of Flesh", PTS, True,
           near=("G5_10", "G5_12"), points=("G5_4",)),
    Reward("oriana", 6, "Oriana's Dream", ("G6_5",), "Mate Oriana, the Fractured", PTS, True, points=("G6_5",)),
    Reward("beast", 6, "Nexus of Nightmare", ("G6_6_2",), "Mate The Beast", PTS, True,
           points=("G6_6_2", "G_Endgame_Town")),
)
BY_ID = {r.id: r for r in REWARDS}

# bônus permanentes da Expedição (endgame): Verisium Remnant com 10 runas, área 78+. Da melhor para a menos urgente.
# O "place" é o nome do item na lista de recompensas do Remnant.
BOONS = (
    Reward("vorana", 7, "Vorana's Boon", (), "", "+5% de todas as resistências elementais"),
    Reward("medved", 7, "Medved's Boon", (), "", "5% mais vida máxima e 5% mais mana máxima"),
    Reward("olroth", 7, "Olroth's Boon", (), "", "1 ponto de passiva de conjunto de armas"),
    Reward("uhtred", 7, "Uhtred's Boon", (), "", "+10 de Espírito"),
)
BOON_LEVEL = 78

# quantos personagens da amostra escolheram cada opção (na ordem de "options")
SAMPLE = {
    "Monk3": ("Acolyte of Chayula", {"relic": (2, 3), "venom": (2, 1, 2), "shark": (5, 0), "tawhoa": (1, 4),
                                     "tasalio": (1, 4), "ngamahu": (1, 4), "justice": (3, 1)}),
    "Duelist1": ("Master at Arms", {"relic": (2, 2), "venom": (1, 3, 0), "shark": (4, 0), "tawhoa": (2, 2),
                                    "tasalio": (2, 2), "ngamahu": (3, 1), "justice": (4, 0)}),
    "Warrior2": ("Warbringer", {"relic": (4, 0), "venom": (3, 1, 0), "shark": (3, 1), "tawhoa": (2, 2),
                                "tasalio": (3, 1), "ngamahu": (2, 2), "justice": (4, 0)}),
    "Sorceress1": ("Stormweaver", {"relic": (2, 2), "venom": (0, 1, 3), "shark": (3, 1), "tawhoa": (1, 3),
                                   "tasalio": (0, 4), "ngamahu": (1, 3), "justice": (1, 3)}),
    "Mercenary3": ("Gemling Legionnaire", {"relic": (3, 1), "venom": (2, 1, 1), "shark": (3, 1), "tawhoa": (0, 4),
                                           "tasalio": (1, 3), "ngamahu": (1, 3), "justice": (3, 1)}),
}


def choose(rid, quests=None, ascendancy="", defence=""):
    """(índice da opção, de onde veio) para uma recompensa com escolha."""
    r = BY_ID[rid]
    want = (quests or {}).get(rid)
    if want:
        i = next((i for i, (name, _) in enumerate(r.options) if name.lower() == str(want).lower()), None)
        if i is not None:
            return i, "pelo guia"
    if ascendancy in SAMPLE:
        who, counts = SAMPLE[ascendancy][0], SAMPLE[ascendancy][1][rid]
    else:
        who, counts = "de várias classes", tuple(map(sum, zip(*(c[rid] for _, c in SAMPLE.values()))))
    top = max(counts)
    tied = [i for i, n in enumerate(counts) if n == top]
    best = tied[0]
    if len(tied) > 1:                       # empate: resistência nas tatuagens; mana para quem usa escudo de energia
        if rid in ("tawhoa", "tasalio", "ngamahu"):
            best = 1
        elif rid == "venom" and defence == "energy shield" and 2 in tied:
            best = 2
    return best, f"{top} de {sum(counts)} {who} no poe.ninja" + (" (empate)" if len(tied) > 1 else "")


@dataclass(frozen=True)
class Hint:
    id: str
    must: bool
    text: str               # o que fazer
    gain: str               # o que ganha
    note: str = ""          # de onde veio a escolha


class Tracker:
    """O que já foi pego, por build. Fica no config.json ("campaign")."""

    def __init__(self, cfg):
        self.cfg = cfg

    def state(self, guide):
        return self.cfg.setdefault("campaign", {}).setdefault(guide or "-", {"done": [], "seen": []})

    def mark(self, guide, rid):
        st = self.state(guide)
        if rid not in st["done"]:
            st["done"].append(rid)
            if BY_ID.get(rid) and BY_ID[rid].points:      # clicou antes de o jogo avisar dos pontos
                st["hand"] = rid

    @staticmethod
    def _earned(st, code):
        """De qual recompensa são os 2 pontos que o jogo acabou de dar no mapa "code"; None se já estava marcada.
        O livro do chefe pode ser usado depois, em outro mapa: só vale o que fica em mapa já visitado."""
        left = [r for r in REWARDS if r.points and r.id not in st["done"] and set(r.areas) & set(st["seen"] + [code])]
        here = next((r for r in left if code in r.areas), None)
        hand = BY_ID.get(st.pop("hand", ""))
        if here or hand:
            return here
        act = code[:2] if re.match(r"G\d", code) else ""
        return next((r for r in left if code in r.points), None) \
            or next((r for r in reversed(left) if not act or r.areas[0][:2] == act), None)

    def feed(self, log, guide):
        """Anota o que é novo no log: mapas visitados e pontos recebidos. Personagem novo (The Riverbank) zera."""
        since = self.cfg.get("campaign_ts", 0)
        news = [(v.start, 0, v.code) for v in log.visits if v.start > since]
        news += [(t, 1, code) for t, code in log.points if t > since]
        for t, kind, code in sorted(news):
            st = self.state(guide)
            if kind == 0:
                if code == "G1_1":
                    st["done"], st["seen"] = [], []
                    st.pop("hand", None)
                if code not in st["seen"] and re.match(r"G\d", code):
                    st["seen"].append(code)
            else:
                r = self._earned(st, code)
                if r:
                    st["done"].append(r.id)
            self.cfg["campaign_ts"] = t

    def boons(self, guide):
        """Bônus da Expedição que ainda faltam."""
        done = self.state(guide)["done"]
        return [b for b in BOONS if b.id not in done]

    def boon_hints(self, guide):
        return "Se tiver Expedição: Remnant de 10 runas", [Hint(b.id, False, b.place, b.gain) for b in self.boons(guide)]

    def hints(self, code, guide, quests=None, ascendancy="", defence="", limit=5):
        """(título, [Hint]) para o mapa atual. Na cidade: o que ficou para trás ou falta entregar neste ato."""
        st = self.state(guide)
        left = [r for r in REWARDS if r.id not in st["done"]]

        def make(r, text):
            if not r.options:
                return Hint(r.id, r.must, text, r.gain)
            i, why = choose(r.id, quests, ascendancy, defence)
            return Hint(r.id, r.must, text, f"{r.options[i][0]}: {r.options[i][1]}", why)

        m = re.match(r"G(\d)_town", code or "")
        if m:
            rows = [r for r in left if r.act == int(m[1]) and set(r.areas) & set(st["seen"])]
            return "Ficou para trás neste ato?", [
                make(r, f"{r.place}: {r.how[0].lower()}{r.how[1:]}" + (f"; fale com {r.town}" if r.town else ""))
                for r in sorted(rows, key=lambda r: not r.must)[:limit]]
        here = [make(r, r.how + (f". Depois, na cidade, fale com {r.town}" if r.town else ""))
                for r in left if code in r.areas]
        here += [make(r, f"{r.place} (perto daqui): {r.how[0].lower()}{r.how[1:]}") for r in left if code in r.near]
        return "Bônus permanente neste mapa", here[:limit]

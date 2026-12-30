"""Lê os arquivos .build que o Mobalytics exporta para Documentos\\My Games\\Path of Exile 2\\BuildPlanner."""
import dataclasses
import json
import os
from collections import Counter
import re
from dataclasses import dataclass, field
from pathlib import Path

from modtext import normalize

from paths import DOCUMENTS as _DOCS
DEFAULT_DIR = _DOCS / "My Games" / "Path of Exile 2" / "BuildPlanner"   # Documentos de verdade (pode estar no OneDrive)

DEF_TYPES = ("armour", "evasion", "energy shield")
DEF_PT = {"armour": "Armadura", "evasion": "Evasão", "energy shield": "Escudo de energia"}


def defence_types(text: str) -> set:
    """Tipos de defesa citados num mod ou nas propriedades de uma base ("Armour", "Evasion Rating"...).
    Mods mistos ("armour and evasion") trazem os dois. "Quebrar armadura" é ataque, não defesa."""
    t = (text or "").lower()
    if "break" in t or "ignore" in t or "penetrat" in t:
        return set()
    return {d for d in DEF_TYPES if d in t}


# o mesmo mod de defesa em bases puras e mistas: o jogo escreve um texto para cada tipo de base
_SAME_DEF = (("#% increased armour", "#% increased evasion rating", "#% increased energy shield",
              "#% increased armour and evasion", "#% increased armour and energy shield",
              "#% increased evasion and energy shield", "#% increased armour, evasion and energy shield"),
             ("# to armour", "# to evasion rating"))


def same_defence(key: str, defences) -> list:
    """Mods equivalentes a este nas outras bases que você marcou: com Armadura + Evasão, "armour and evasion"
    também vale como "armour" (base só de armadura) ou "evasion rating" (base só de evasão)."""
    key = key.replace(" (local)", "")
    group = next((g for g in _SAME_DEF if key in g), ())
    return [k for k in group if k != key and defence_types(k) <= set(defences or ())]


def def_names(types) -> str:
    return " + ".join(DEF_PT[d] for d in DEF_TYPES if d in types)


SLOT_PT = {
    "Weapon": "Arma", "Offhand": "Mão secundária", "Helm": "Elmo", "BodyArmour": "Peitoral",
    "Gloves": "Luvas", "Boots": "Botas", "Amulet": "Amuleto", "Ring": "Anel", "Belt": "Cinto",
    "Flask": "Frasco", "Charm": "Amuleto de cinto (Charm)", "Jewel": "Joia",
}


@dataclass
class BuildMod:
    text: str
    key: str
    value: float | None


@dataclass
class BuildItem:
    slot: str                 # Weapon / Helm / Ring ...
    inventory_id: str         # Weapon1 / Ring2 ...
    base: str = ""
    unique: str = ""
    mods: list = field(default_factory=list)
    level_from: int = 1
    model_from: str = ""      # posição que o guia não define: de onde veio o modelo ("Arma 1")

    @property
    def label(self):
        """"Arma 1", "Mão secundária 2" (o número é o conjunto de armas), "Anel 1", "Anel 2"; outros sem número."""
        name = SLOT_PT.get(self.slot, self.slot)
        n = self.inventory_id[len(self.slot):] if self.slot in ("Weapon", "Offhand", "Ring") else ""
        return f"{name} {n}".strip()


@dataclass
class BuildStage:
    file: Path
    name: str            # nome do estágio ("Act 3", "Endgame - Spark Swap")
    guide: str           # nome do guia (parte depois do " - ")
    link: str
    ascendancy: str
    items: list = field(default_factory=list)
    skills: list = field(default_factory=list)
    order: int = 0
    json_guide: str = ""  # nome do guia gravado dentro do arquivo
    quests: dict = field(default_factory=dict)   # recompensas da campanha que o guia manda escolher (campaign.py)

    @property
    def title(self):
        return f"{self.name}"


_HEADERS = re.compile(r"^(stat priority|priority|notes?|recommended|optional|ideal|affixes|mods?|prefixes|suffixes)"
                      r"\s*:?$", re.I)


def _strip_markup(t: str) -> str:
    """Tira a formatação que o Maxroll grava no texto: "<rgb(200,103,110)>{<b>{Slim Mace}}" -> "Slim Mace"."""
    prev = None
    while prev != t:
        prev = t
        t = re.sub(r"<[^<>{}]*>\{([^{}]*)\}", r"\1", t)
    t = re.sub(r"<[^<>]*>", "", t)
    return t.replace("{", "").replace("}", "").strip()


def _clean_base(t: str) -> str:
    # "Slim Mace (Str Base)" -> "Slim Mace"
    return re.sub(r"\s*\([^)]*\bbase\)\s*$", "", t, flags=re.I).strip()


def _slot_of(inventory_id: str) -> str:
    return re.sub(r"\d+$", "", inventory_id)


def _stage_order(stage_name: str) -> int:
    s = stage_name.lower()
    m = re.search(r"act\s*(\d+)", s)
    if m:
        return int(m.group(1))
    if re.search(r"level|lvl", s):
        return 1          # Maxroll: "Level 1-22", "Leveling"
    if "campaign" in s and "swap" in s:
        return 7          # troca de skill no fim da campanha: depois dos atos
    if re.search(r"campaign|campanha", s):
        return 2          # Maxroll: "Shield Wall Campaign"
    if "early endgame" in s or "pre " in s:
        return 20
    if "swap" in s:
        return 22         # "Endgame Eviscerate Swap": antes do investimento médio
    if "mid" in s:
        return 25
    if "endgame" in s:
        return 30
    return 28   # etapas sem "Act" (ex.: "Eviscerate Swap") costumam ser de endgame


def _gem_name(gem_id: str) -> str:
    n = gem_id.rsplit("/", 1)[-1]
    n = re.sub(r"^(SkillGem|SupportGem)", "", n)
    n = re.sub(r"Two$", " II", n)
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", n)


def _clean(t: str) -> str:
    """Conserta nomes quebrados: acento salvo errado ("CampanhÃ£" -> "Campanhã"), "�", lixo invisível."""
    t = t or ""
    if any(c in t for c in "ÃÂâð"):
        for enc in ("cp1252", "latin-1"):
            try:
                t = t.encode(enc).decode("utf-8")
                break
            except (UnicodeEncodeError, UnicodeDecodeError):
                pass
    t = t.replace("\ufffd", "")
    t = "".join(c for c in t if c.isprintable() and not ("\ue000" <= c <= "\uf8ff"))
    return re.sub(r"\s+", " ", t).strip()


def _read_json(path: Path):
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return json.loads(raw.decode(enc))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
    return json.loads(raw.decode("utf-8", errors="replace"))


def _split_name(full: str):
    """"Endgame - CoA Comet - [1.0] SPARK COMET" -> ("Endgame - CoA Comet", "[1.0] SPARK COMET")."""
    full = re.sub(r"\s+[–—|]\s+", " - ", full)
    if " - [" in full:
        stage_name, _, guide = full.partition(" - [")
        guide = "[" + guide
    else:
        stage_name, _, guide = full.partition(" - ")
    return stage_name.strip(), guide.strip()


def load_stage(path: Path) -> BuildStage:
    data = _read_json(path)
    # O nome que aparece no programa é o NOME DO ARQUIVO: quem renomeia o arquivo vê o nome novo.
    # O nome gravado dentro do arquivo só serve de reserva para o nome do guia.
    json_full = _clean(data.get("name") or "") or _clean(path.stem)
    shown = _clean(path.stem) or json_full
    # arquivo com o nome que o site gravou: usa o nome de dentro (tem "/" e emoji que o arquivo perde)
    if re.sub(r"[^0-9a-z]", "", shown.lower()) == re.sub(r"[^0-9a-z]", "", json_full.lower()):
        shown = json_full
    stage_name, guide = _split_name(shown)
    _, json_guide = _split_name(json_full)
    stage = BuildStage(file=path, name=stage_name or shown, guide=guide,
                       link=data.get("link", ""), ascendancy=data.get("ascendancy", ""),
                       json_guide=json_guide or json_full)
    stage.order = _stage_order(stage.name)
    # "advisor_quests": {"venom": "Venom Draught of Clarity"...}, acrescentado pelo programa (o formato não tem isso)
    q = data.get("advisor_quests")
    stage.quests = q if isinstance(q, dict) else {}
    # "advisor_jewels": joias que o programa acrescenta ao arquivo (o formato do site não tem joia)
    jewels = [dict(j, inventory_id=j.get("inventory_id") or f"Jewel{i}")
              for i, j in enumerate(data.get("advisor_jewels") or [], 1) if isinstance(j, dict)]
    for slot in list(data.get("inventory_slots", [])) + jewels:
        inv = slot.get("inventory_id", "")
        bi = BuildItem(slot=_slot_of(inv), inventory_id=inv,
                       unique=slot.get("unique_name", "") or "",
                       level_from=(slot.get("level_interval") or [1])[0])
        text = slot.get("additional_text") or ""
        lines = [_strip_markup(l) for l in text.split("\n")]
        lines = [l for l in lines if l and not re.fullmatch(r"[-=_*~ ]{3,}", l) and not _HEADERS.match(l)]
        if lines:
            bi.base = _clean_base(lines[0])
            for l in lines[1:]:
                l = re.sub(r"^\d+\.\s*", "", l)
                l = re.sub(r"\s*\((local|global)\)", "", l, flags=re.I).strip()
                if not l:
                    continue
                key, value = normalize(l)
                bi.mods.append(BuildMod(text=l, key=key, value=value))
        stage.items.append(bi)
    for sk in data.get("skills", []):
        stage.skills.append({
            "name": _gem_name(sk.get("id", "")),
            "supports": [_gem_name(s.get("id", "")) for s in sk.get("support_skills", [])],
        })
    return stage


def discover(folder: Path = DEFAULT_DIR):
    """Retorna {guia: [estágios ordenados]}."""
    guides: dict[str, list[BuildStage]] = {}
    by_link: dict[str, list[BuildStage]] = {}
    if not folder.exists():
        return guides
    # subpastas também (cada build numa pasta), até 3 níveis abaixo
    files = [p for pat in ("*.build", "*/*.build", "*/*/*.build", "*/*/*/*.build") for p in folder.glob(pat)]
    for p in sorted(set(files)):
        try:
            st = load_stage(p)
        except Exception as e:  # arquivo quebrado não derruba o programa
            print(f"[build] erro lendo {p.name}: {e}")
            continue
        # O nome que o Mobalytics grava vem cortado em algumas etapas ("[1.0] F"),
        # então agrupamos pelo link do guia, que é o mesmo em todas.
        by_link.setdefault(st.link or st.guide or st.json_guide, []).append(st)
    for stages in by_link.values():
        # "Guia - Etapa" (ordem invertida, ex.: "Shield Wall Warbringer - Endgame"): a parte que muda é a etapa
        if len(stages) > 1 and len({s.name for s in stages}) == 1 and len({s.guide for s in stages}) == len(stages):
            for st in stages:
                st.name, st.guide = st.guide, st.name
                st.order = _stage_order(st.name)
        named = [s.guide for s in stages if s.guide]
        if named:
            # o nome mais usado nos arquivos (o Mobalytics corta alguns: "[1.0] F"); empate: o mais longo
            cnt = Counter(named)
            title = max(cnt, key=lambda g: (cnt[g], len(g)))
        else:
            # arquivos renomeados sem " - Guia" ("Shield Wall Leveling", "Shield Wall Endgame"):
            # o nome da build é o começo comum dos nomes; se não houver, o nome do primeiro arquivo
            words = [s.name.split() for s in stages]
            common = []
            for ws in zip(*words):
                if len({w.lower() for w in ws}) != 1:
                    break
                common.append(ws[0])
            title = " ".join(common).strip(" -–") if len(stages) > 1 else ""
            title = title or stages[0].name
        while title in guides:
            title += " "
        stages.sort(key=lambda s: (s.order, s.name))
        guides[title] = stages
    return guides


@dataclass
class BuildProfile:
    """O que a build quer, consolidado para a avaliação."""
    stage: BuildStage
    by_slot: dict           # slot -> [BuildItem]
    wanted: dict            # chave do mod -> {"count": n, "max": valor, "slots": set()}
    uniques: dict           # nome do único -> BuildItem
    defence: str            # "energy shield" / "evasion" / "armour" (o que o arquivo da build mais cita)
    defences: set = field(default_factory=set)   # tipos marcados nas caixas (vazio = qualquer um)

    @staticmethod
    def detect_defence(stage: BuildStage) -> str:
        score = {d: 0 for d in DEF_TYPES}
        for it in stage.items:
            for m in it.mods:
                for d in defence_types(m.key):
                    score[d] += 1
        return max(score, key=score.get) if any(score.values()) else "vida"

    @classmethod
    def from_stage(cls, stage: BuildStage, defences=None):
        """defences: tipos de defesa escolhidos (set). None = adivinha pelo arquivo da build.
        Mods de defesa de um tipo que você não marcou saem da build (busca, nota, regex...)."""
        detected = cls.detect_defence(stage)
        if defences is None:
            defences = {detected} if detected in DEF_TYPES else set()
        defences = set(defences)
        if defences:
            items = []
            for it in stage.items:
                mods = [m for m in it.mods if not (defence_types(m.key) and not defence_types(m.key) & defences)]
                items.append(dataclasses.replace(it, mods=mods))
            stage = dataclasses.replace(stage, items=items)
        by_slot, wanted, uniques = {}, {}, {}
        for it in stage.items:
            by_slot.setdefault(it.slot, []).append(it)
            if it.unique:
                uniques[it.unique.lower()] = it
            for m in it.mods:
                w = wanted.setdefault(m.key, {"count": 0, "max": 0.0, "slots": set()})
                w["count"] += 1
                w["slots"].add(it.slot)
                if m.value is not None:
                    w["max"] = max(w["max"], abs(m.value))
        return cls(stage=stage, by_slot=by_slot, wanted=wanted, uniques=uniques, defence=detected,
                   defences=defences)

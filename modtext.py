"""Normalização de texto de modificadores do PoE2.

Transforma "+142 to maximum Mana" em uma chave "# to maximum mana" + valor 142,
para conseguir comparar mods do item copiado, da build e do site de trade.
"""
import re

_NUM = r"[+-]?\d+(?:\.\d+)?"
# Faixas do Ctrl+Alt+C: "+52(45-59)" ou "12(10—15)"
_RANGE = re.compile(r"\((?:-?\d+(?:\.\d+)?)\s*[-–—]\s*(?:-?\d+(?:\.\d+)?)\)")
_TAG = re.compile(r"\[([^\]|]+)\|([^\]]+)\]|\[([^\]]+)\]")
_SUFFIX = re.compile(
    r"\s*\((implicit|rune|crafted|enchant|fractured|desecrated|augmented|veiled|mutated|unmet|corrupted)\)\s*$",
    re.I,
)


def strip_tags(text: str) -> str:
    """'[Flask|Flasks]' -> 'Flasks', '[Armour]' -> 'Armour' (formato da API do trade)."""
    return _TAG.sub(lambda m: m.group(2) or m.group(3), text)


def mod_suffix(line: str):
    m = _SUFFIX.search(line)
    return m.group(1).lower() if m else None


def clean_line(line: str) -> str:
    line = _RANGE.sub("", line)
    line = _SUFFIX.sub("", line)
    return strip_tags(line).strip()


def normalize(line: str):
    """Retorna (chave, valor) de uma linha de mod. valor = média dos números (ou None)."""
    text = clean_line(line)
    nums = [float(n) for n in re.findall(_NUM, text)]
    key = re.sub(_NUM, "#", text)
    key = key.replace("+#", "#")
    negative = False
    if " reduced " in f" {key} ":
        key = key.replace("reduced", "increased")
        negative = True
    if " less " in f" {key} ":
        key = key.replace(" less ", " more ")
        negative = True
    key = re.sub(r"\s+", " ", key).strip().lower()
    value = None
    if nums:
        value = sum(abs(n) for n in nums) / len(nums)
        if negative or (nums[0] < 0 and len(nums) == 1):
            value = -value
    return key, value


def base_key(key: str) -> str:
    """Remove '(local)' para comparar mods locais e globais como o mesmo atributo."""
    return key.replace(" (local)", "").strip()


# ---------- Categorias "genéricas" que quase toda build quer ----------
RESIST = ("to fire resistance", "to cold resistance", "to lightning resistance",
          "to chaos resistance", "to all elemental resistances")


def is_resist(key: str) -> bool:
    return any(r in key for r in RESIST)


def friendly(key: str) -> str:
    """Rótulo curto em português para algumas chaves comuns (para as explicações)."""
    table = {
        "# to maximum life": "Vida",
        "# to maximum mana": "Mana",
        "# to maximum energy shield": "Escudo de Energia",
        "# to spirit": "Spirit",
        "#% increased movement speed": "Velocidade de movimento",
        "#% increased cast speed": "Velocidade de conjuração",
        "#% increased attack speed": "Velocidade de ataque",
        "#% increased spell damage": "Dano de magia",
        "#% increased physical damage": "Dano físico",
    }
    if key in table:
        return table[key]
    if is_resist(key):
        return "Resistência"
    return key

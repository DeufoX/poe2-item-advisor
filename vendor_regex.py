"""Gera o texto de busca (regex) para a caixa de pesquisa dos vendedores NPC do PoE2.

O jogo aceita regex entre aspas; "|" separa opções (destaca itens com QUALQUER um dos termos).
Limite de 250 caracteres por busca.
"""
import re
from dataclasses import dataclass

LIMIT = 250

# chave normalizada do mod -> (nome em português, trecho curto que aparece no texto do item)
KNOWN = [
    (r"# to maximum life", "Vida", "maximum li"),
    (r"#% increased maximum life", "Vida %", "d maximum li"),
    (r"# to maximum mana", "Mana", "maximum ma"),
    (r"# to maximum energy shield", "Escudo de energia", "maximum en"),
    (r"#% to fire resistance", "Res. Fogo", "fire res"),
    (r"#% to cold resistance", "Res. Frio", "cold res"),
    (r"#% to lightning resistance", "Res. Raio", "ning res"),
    (r"#% to chaos resistance", "Res. Caos", "chaos res"),
    (r"#% to all elemental resistances", "Todas as res.", "all ele"),
    (r"#% increased physical damage", "% Dano físico", "d phys"),
    (r"adds # to # physical damage( to attacks)?", "Dano físico adicionado", r"\d phys"),
    (r"adds # to # fire damage( to attacks)?", "Dano de fogo adicionado", r"\d fire"),
    (r"adds # to # cold damage( to attacks)?", "Dano de frio adicionado", r"\d cold"),
    (r"adds # to # lightning damage( to attacks)?", "Dano de raio adicionado", r"\d light"),
    (r"#% increased attack speed", "Velocidade de ataque", "attack sp"),
    (r"#% increased cast speed", "Velocidade de conjuração", "cast sp"),
    (r"#% increased movement speed", "Velocidade de movimento", "movem"),
    (r"# to strength", "Força", "to str"),
    (r"# to dexterity", "Destreza", "to dex"),
    (r"# to intelligence", "Inteligência", "to int"),
    (r"# to all attributes", "Todos os atributos", "all attr"),
    (r"#% increased armour and evasion", "Armadura e evasão %", "armour and ev"),
    (r"#% increased armour and energy shield", "Armadura e escudo %", "armour and en"),
    (r"#% increased evasion and energy shield", "Evasão e escudo %", "evasion and en"),
    (r"# to armour", "Armadura", "to armour"),
    (r"#% increased armour", "Armadura %", "d armour"),
    (r"# to evasion rating", "Evasão", "to evasion"),
    (r"#% increased evasion rating", "Evasão %", "d evasion"),
    (r"#% increased energy shield", "Escudo de energia %", "d energy"),
    (r"#% to critical hit chance", "Chance de crítico", "critical hit ch"),
    (r"#% increased critical hit chance", "Chance de crítico %", "critical hit ch"),
    (r"#% increased critical damage bonus", "Dano crítico", "critical dam"),
    (r"# to spirit", "Espírito", "spirit"),
    (r"#% increased rarity of items found", "Raridade", "rarity"),
    (r"# to accuracy rating", "Precisão", "accuracy"),
    (r"#% increased flask life recovery rate", "Recuperação do frasco", "flask life"),
    (r"# life regeneration per second", "Regeneração de vida", "life regen"),
    (r"gain # life per enemy killed", "Vida por abate", "life per enemy"),
]

PT_ELEM = {"fire": ("Res. Fogo", "fire res"), "cold": ("Res. Frio", "cold res"),
           "lightning": ("Res. Raio", "ning res"), "chaos": ("Res. Caos", "chaos res")}


@dataclass
class Term:
    label: str
    pattern: str
    priority: float
    why: str = ""
    on: bool = True


def _known(key):
    for rx, label, pat in KNOWN:
        if re.fullmatch(rx, key):
            return label, pat
    return None


def _fallback(key):
    """Mod desconhecido: últimas palavras do texto (sem números)."""
    words = [w for w in re.sub(r"[#%+]", " ", key).split() if w not in ("to", "increased", "reduced", "of", "the", "a")]
    if not words:
        return None
    pat = " ".join(words[-2:])[:14]
    return key.replace("#", "X"), pat


def at_least(n: int) -> str:
    """Regex para números >= n (1..99), ex.: 15 -> (1[5-9]|[2-9]\\d)."""
    n = max(1, min(99, int(n)))
    if n < 10:
        return rf"([{n}-9]|\d\d)"
    t, o = divmod(n, 10)
    parts = [f"{t}[{o}-9]" if o else f"{t}\\d"]
    if t < 9:
        parts.append(f"[{t + 1}-9]\\d" if t + 1 < 9 else "9\\d")
    return "(" + "|".join(parts) + ")"


def terms_for(profile, gear=None, slot=None, move_min=None):
    """Termos sugeridos para a build (todos os slots ou um só)."""
    from gear import mod_elements
    items = [bi for bi in profile.stage.items if bi.slot not in ("Flask", "Charm", "Jewel")
             and (slot is None or bi.slot == slot)]
    seen, out = {}, []

    # resistências: só as que ainda faltam (com o seu equipamento) — senão as que a build pede
    needs = {}
    if gear is not None and gear.has_resists:
        for e in PT_ELEM:
            t = gear.total(e)
            if t is not None:
                needs[e] = max(0.0, gear.targets.get(e, 75) - t)
    for bi in items:
        for m in bi.mods:
            elems = mod_elements(m.key)
            if elems:
                for e in elems:
                    if e in PT_ELEM and (not needs or needs.get(e, 0) >= 1):
                        lab, pat = PT_ELEM[e]
                        why = f"faltam {needs[e]:.0f}%" if needs else "a build pede"
                        if pat not in seen:
                            seen[pat] = Term(lab, pat, 90 + (needs.get(e, 0) / 10), why)
                continue
            k = _known(m.key) or _fallback(m.key)
            if not k:
                continue
            label, pat = k
            if pat == "movem" and move_min:
                pat = at_least(move_min) + "% inc.*movem"
                label = f"Movimento ≥ {move_min}%"
            prio = 50 + 10 * profile.wanted.get(m.key, {}).get("count", 1)
            if pat in ("maximum li",):
                prio = 95
            if "movem" in pat:
                prio = 92
            if pat in seen:
                seen[pat].priority = max(seen[pat].priority, prio)
            else:
                seen[pat] = Term(label, pat, prio, f"{bi.label}")
    for t in seen.values():
        out.append(t)
    out.sort(key=lambda t: -t.priority)
    return out


def build_regex(terms, limit=LIMIT):
    """Junta os termos ligados em "a|b|c" dentro do limite. Retorna (texto, termos que ficaram de fora)."""
    used, left = [], []
    for t in terms:
        if not t.on:
            continue
        cand = '"' + "|".join(x.pattern for x in used + [t]) + '"'
        if len(cand) <= limit:
            used.append(t)
        else:
            left.append(t)
    text = '"' + "|".join(x.pattern for x in used) + '"' if used else ""
    return text, left

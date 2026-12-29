"""Gera um filtro de loot: destaques do programa por cima do filtro que você já usa (ex.: NeverSink).

Os blocos do programa vêm primeiro (no PoE o primeiro bloco que bate decide como o item aparece) e depois
vem o filtro escolhido no jogo, inteiro. O que o programa destaca:
  1. moedas/fragmentos/runas/essências etc. pelo preço do poe.ninja (3 níveis; vermelho, rosa e roxo, para não
     confundir com mágico, raro e único), e as baratas na mesma cor;
  2. em verde, só o que serve para a sua build: bases que ela usa (raras, e brancas/mágicas para craft) e os
     únicos que ela pede;
  3. para vender: bases brancas/mágicas que valem no trade (ciano) e únicos que podem valer (laranja). Os preços
     vêm de sale_prices.py. Único barato continua aparecendo (desencanta em Chance Shard).
Além disso:
  - nenhuma currency fica escondida (menos o Scroll of Wisdom no endgame, se a opção estiver ligada): os blocos do filtro base que escondiam moeda, runa, essência, omen etc.
    passam a mostrar em letra pequena (ouro, waystones e gemas continuam como o filtro base decidiu);
  - "PoE2 Advisor - <Classe>.filter" é um arquivo à parte para a classe da build: também esconde o equipamento
    fraco (tipo que a classe não usa, base antiga). Únicos, joias, anéis, amuletos, cintos, itens excepcionais
    (qualidade/soquetes) e raros de tier alto nunca são escondidos por ele.
Só entram nomes que existem no jogo (conferidos nas listas oficiais do site de trade), para o filtro não dar erro.
"""
import json
import re
from pathlib import Path

from paths import CACHE

from paths import DOCUMENTS as _DOCS
POE_DOCS = _DOCS / "My Games" / "Path of Exile 2"
OUT_NAME = "PoE2 Advisor"

# categorias do poe.ninja cujo nome é o próprio "BaseType" do item no chão
NINJA_CATS = {"Currency", "Fragments", "Runes", "Essences", "Ritual", "Breach", "Delirium", "Expedition",
              "Abyss", "SoulCores", "Idols", "Verisium", "Forgemarks", "LineageSupportGems"}


def _valid_names():
    names = set()
    try:
        st = json.loads((CACHE / "trade_static.json").read_text(encoding="utf-8"))["result"]
        names |= {e["text"] for g in st for e in g["entries"] if e.get("text")}
    except Exception:
        pass
    uniques = {}
    try:
        it = json.loads((CACHE / "trade_items.json").read_text(encoding="utf-8"))["result"]
        for g in it:
            for e in g["entries"]:
                if e.get("type"):
                    names.add(e["type"])
                if e.get("name") and (e.get("flags") or {}).get("unique"):
                    uniques.setdefault(e["name"].lower(), set()).add(e["type"])
    except Exception:
        pass
    return names, uniques


def is_ours(name):
    """Um dos filtros gerados pelo programa: o geral ou o de uma classe."""
    n = re.sub(r"\.filter$", "", name)
    return n == OUT_NAME or n.startswith(OUT_NAME + " - ")


def class_file_name(cls):
    """'duelist' -> 'PoE2 Advisor - Duelist'."""
    return f"{OUT_NAME} - {re.sub(r'[^A-Za-z ]', '', cls).strip().title()}"


def generated_files():
    return [p for p in POE_DOCS.glob(OUT_NAME + "*.filter") if is_ours(p.name)]


def current_filter_file():
    """O filtro escolhido no jogo (Opções → Jogo → Filtro de itens)."""
    ini = POE_DOCS / "poe2_production_Config.ini"
    try:
        txt = ini.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return None, ""
    m = re.search(r"^item_filter=(.+)$", txt, re.M)
    if not m:
        return None, ""
    name = m.group(1).strip()
    if is_ours(name):
        name = _last_base()
        if not name:
            return None, ""
    for p in (POE_DOCS / "OnlineFilters" / name, POE_DOCS / name, POE_DOCS / (name + ".filter")):
        if p.is_file():
            return p, _filter_title(p, name)
    return None, name


def _filter_title(p, fallback):
    try:
        with open(p, encoding="utf-8", errors="ignore") as f:
            for _ in range(5):
                line = f.readline()
                if line.startswith("#name:"):
                    return line[6:].strip()
    except Exception:
        pass
    return fallback


def _last_base():
    try:
        return json.loads((CACHE / "filtro_base.json").read_text(encoding="utf-8")).get("base")
    except Exception:
        return None


def _q(names):
    return " ".join('"' + n.replace('"', "") + '"' for n in sorted(names))


def _block(comment, conds, style, action="Show"):
    lines = [f"{action} # PoE2 Advisor: {comment}"] + ["\t" + c for c in conds] + ["\t" + s for s in style]
    return "\n".join(lines) + "\n"


STYLE_T1 = ["SetFontSize 45", "SetTextColor 255 255 255 255", "SetBorderColor 255 255 255 255",
            "SetBackgroundColor 200 20 20 255", "PlayAlertSound 6 300", "PlayEffect Red", "MinimapIcon 0 Red Star"]
# do nível 2 para baixo tudo é rosa/roxo: azul, amarelo e laranja são as cores de mágico, raro e único
STYLE_T2 = ["SetFontSize 42", "SetTextColor 255 255 255 255", "SetBorderColor 255 255 255 255",
            "SetBackgroundColor 215 0 150 255", "PlayAlertSound 1 250", "PlayEffect Pink",
            "MinimapIcon 1 Pink Star"]
STYLE_T3 = ["SetFontSize 40", "SetTextColor 255 225 255 255", "SetBorderColor 255 120 255 255",
            "SetBackgroundColor 140 0 150 255", "PlayAlertSound 2 200", "PlayEffect Purple",
            "MinimapIcon 2 Purple Circle"]
STYLE_T4 = ["SetFontSize 36", "SetTextColor 255 190 255 255", "SetBorderColor 190 80 200 255",
            "SetBackgroundColor 90 0 100 245"]
STYLE_CRAFT = ["SetFontSize 40", "SetTextColor 150 255 255 255", "SetBorderColor 0 220 220 255",
               "SetBackgroundColor 10 40 45 240", "PlayAlertSound 5 200", "PlayEffect Cyan",
               "MinimapIcon 1 Cyan Diamond"]
STYLE_BUILD = ["SetFontSize 40", "SetBorderColor 120 230 90 255", "SetBackgroundColor 20 40 15 240",
               "PlayAlertSound 4 150", "PlayEffect Green", "MinimapIcon 2 Green Triangle"]
# o verde é só do que serve para a build; branca/mágica fica com a cor do texto do jogo
STYLE_BUILD_CRAFT = STYLE_BUILD
STYLE_SELL_UNIQUE = ["SetFontSize 44", "SetTextColor 255 255 255 255", "SetBorderColor 255 255 255 255",
                     "SetBackgroundColor 190 85 10 255", "PlayAlertSound 3 250", "PlayEffect Orange",
                     "MinimapIcon 0 Orange Star"]
STYLE_UNIQUE = ["SetFontSize 36", "SetTextColor 175 96 37 255", "SetBorderColor 175 96 37 255",
                "SetBackgroundColor 30 15 5 235"]
STYLE_BUILD_UNIQUE = ["SetFontSize 44", "SetTextColor 175 96 37 255", "SetBorderColor 120 230 90 255",
                      "SetBackgroundColor 20 40 15 255", "PlayAlertSound 6 250", "PlayEffect Green",
                      "MinimapIcon 0 Green Star"]


# moeda que o filtro base escondia: aparece, mas discreta e sem som
STYLE_PLAIN = ["SetFontSize 32", "SetTextColor 225 150 225 255", "SetBorderColor 110 50 120 255",
               "SetBackgroundColor 35 0 42 220"]
STYLE_HIDE = ["SetFontSize 18", "SetBorderColor 0 0 0 0", "SetBackgroundColor 20 20 0 0", "DisableDropSound True"]

# no endgame ninguém mais precisa pegar; abaixo deste nível o pergaminho continua aparecendo
WISDOM, WISDOM_LEVEL = "Scroll of Wisdom", 65

# tipo de base (PoB) -> nome da classe no filtro
WEAPON_CLASS = {
    "One Hand Sword": "One Hand Swords", "Two Hand Sword": "Two Hand Swords", "One Hand Mace": "One Hand Maces",
    "Two Hand Mace": "Two Hand Maces", "Bow": "Bows", "Crossbow": "Crossbows", "Spear": "Spears",
    "Dagger": "Daggers", "Wand": "Wands", "Sceptre": "Sceptres", "Staff": "Staves", "Warstaff": "Quarterstaves",
    "Talisman": "Talismans", "Trap": "Traps", "Quiver": "Quivers", "Focus": "Foci"}
SHIELD_CLASS = {"Armour": "Tower Shields", "Evasion": "Bucklers", "Armour/Evasion": "Targes",
                "Armour/Energy Shield": "Crest Shields"}
WEAPONS = set(WEAPON_CLASS.values()) | set(SHIELD_CLASS.values())
ARMOURS = {"Body Armours", "Boots", "Gloves", "Helmets"}
EQUIPMENT = WEAPONS | ARMOURS | {"Amulets", "Rings", "Belts", "Jewels", "Charms", "Life Flasks", "Mana Flasks",
                                 "Flasks"}
BASE_DEF = {"armour": "BaseArmour", "evasion": "BaseEvasion", "energy shield": "BaseEnergyShield"}
_HEAD = re.compile(r"^\s*(Show|Hide|Minimal)\b", re.I)
_STYLE = re.compile(r"^\s*(Set\w+|Play\w+|CustomAlertSound\w*|MinimapIcon|DisableDropSound|EnableDropSound)\b", re.I)


def _values(line):
    q = re.findall(r'"([^"]*)"', line)
    return q or line.split()[1:]


def _hides_currency(lines):
    """O bloco Hide esconde moeda (e não só equipamento, waystone, gema ou ouro)?"""
    classes, bases, rarity = [], [], False
    for ln in lines[1:]:
        s = ln.strip()
        if re.match(r"Class\b", s):
            classes += [v for v in _values(re.sub(r"==|=", " ", s)) if v]
        elif re.match(r"BaseType\b", s):
            bases += [v for v in _values(re.sub(r"==|=", " ", s)) if v]
        elif re.match(r"(Rarity|WaystoneTier|GemLevel)\b", s):
            rarity = True
    if bases and all(b.strip().lower() == "gold" or re.match(r"Uncut|Waystone", b) for b in bases):
        return False
    if classes:
        kept = {c.lower() for c in EQUIPMENT} | {"waystones", "skill gems", "support gems", "relics", "gold"}
        return not all(any(c.lower() in k for k in kept) for c in classes)
    if bases:
        import craft
        equip = craft.all_bases()
        return not all(b in equip or re.match(r"Uncut|Waystone", b) or b.lower() == "gold" for b in bases)
    return not rarity               # sem classe, base nem raridade: esconde tudo o que sobrou


def show_all_currency(text):
    """Filtro base com os blocos que escondiam moeda passando a mostrar. Devolve (texto, quantos mudou)."""
    lines, out, n, i = text.splitlines(), [], 0, 0
    while i < len(lines):
        m = _HEAD.match(lines[i])
        if not m or m.group(1).lower() != "hide":
            out.append(lines[i])
            i += 1
            continue
        j = i + 1                   # o bloco vai até a linha em branco, comentário solto ou próximo bloco
        while j < len(lines) and lines[j].strip() and not lines[j].lstrip().startswith("#") \
                and not _HEAD.match(lines[j]):
            j += 1
        block = lines[i:j]
        if _hides_currency(block):
            n += 1
            conds = [ln for ln in block[1:] if not _STYLE.match(ln)]
            if any(re.match(r"\s*(Class|BaseType)\b", ln) for ln in conds):
                out.append(re.sub(r"Hide", "Show", block[0], count=1, flags=re.I))
                out += conds + ["\t" + s for s in STYLE_PLAIN]
            else:                   # "esconde todo o resto": mostra a moeda antes e mantém o bloco
                out += _block("moeda nunca some", ['Class == "Stackable Currency" "Augment" "Omen"'] + [
                    c.strip() for c in conds], STYLE_PLAIN).splitlines() + [""] + block
        else:
            out += block
        i = j
    return "\n".join(out) + "\n", n


def free_green(text):
    """Filtro base sem verde nos equipamentos (passa a ciano): no programa o verde é só do que serve para a build.
    Mexe só em bloco com Rarity, então missão e moeda ficam como estão."""
    def paint(m):
        r, g, b = int(m[2]), int(m[3]), int(m[4])
        return f"{m[1]}{r} {g} {g}" if g > r + 40 and g > b + 40 else m[0]
    out = []
    for block in re.split(r"(?m)^(?=\s*(?:Show|Hide|Minimal)\b)", text):
        if re.search(r"(?m)^\s*Rarity\b", block):
            block = re.sub(r"(?m)^(\s*Set(?:Text|Border|Background)Color\s+)(\d+)\s+(\d+)\s+(\d+)", paint, block)
            block = re.sub(r"(?m)^(\s*(?:PlayEffect|MinimapIcon\s+\d)\s+)Green\b", r"\1Cyan", block)
        out.append(block)
    return "".join(out)


def _base_kind(name):
    """(classe no filtro, tipos de defesa) de uma base."""
    import craft
    b = craft.all_bases().get(name or "")
    if not b:
        return None, set()
    defs = {d for d in BASE_DEF if d in b.get("sub", "").lower()}
    if b["type"] == "Shield":
        return SHIELD_CLASS.get(b.get("sub", "")), defs
    if b["type"] == "Staff" and b.get("sub") == "Warstaff":
        return "Quarterstaves", defs
    kind = WEAPON_CLASS.get(b["type"]) or {"Body Armour": "Body Armours", "Helmet": "Helmets"}.get(
        b["type"], b["type"])
    return kind, defs


def used_kinds(stages, defences=()):
    """Tipos de arma e de defesa que o guia usa, somando todas as etapas (para não esconder o da próxima)."""
    _, uniques = _valid_names()
    weapons, defs = set(), set()
    for st in stages:
        for it in st.items:
            if it.slot not in ("Weapon", "Offhand", "BodyArmour", "Helm", "Gloves", "Boots"):
                continue
            names = {it.base} | (uniques.get(it.unique.lower(), set()) if it.unique else set())
            for n in names:
                kind, d = _base_kind(n)
                if kind in WEAPONS:
                    weapons.add(kind)
                elif kind in ARMOURS and not it.unique:
                    defs |= d
    return weapons, set(defences) | defs        # só some o que você não marcou e o guia também não usa


STRICT_ILVL = 82                    # modo restrito: só a base branca/mágica do nível máximo costuma valer


def weak_blocks(stages, defences=(), char_level=None, strict=False):
    """Blocos que escondem o equipamento fraco para a classe. Vêm depois dos destaques do programa."""
    import craft
    valid, _ = _valid_names()
    weapons, defs = used_kinds(stages, defences)
    out, info = [], []
    # item excepcional (qualidade/soquetes) e de tier alto continua aparecendo
    plain = ["Quality 0", "Sockets <= 1", "Corrupted False", f"UnidentifiedItemTier <= {4 if strict else 3}"]
    low_rare = ["Rarity Rare", "Identified False"]

    def hide(comment, conds):
        for rar in (["Rarity Normal Magic"], low_rare):
            out.append(_block(comment, rar + plain + conds, STYLE_HIDE, "Hide"))
    if strict:                      # o que sobrou de arma e armadura comum: quase sempre vale 1 ex ou menos
        hide("modo restrito: equipamento comum", [f"Class == {_q(WEAPONS | ARMOURS)}"])
        info.append("modo restrito: arma e armadura só aparecem se forem da build, de tier 5, com qualidade/soquetes "
                    "extras ou base branca que vende")
        return out, info
    if weapons:                     # sem saber as armas da build, não esconde nenhuma
        other = WEAPONS - weapons
        hide("arma que a classe não usa", [f"Class == {_q(other)}"])
        info.append("esconde armas fracas que não são " + ", ".join(sorted(weapons)))
    if defs:
        for d in sorted(set(BASE_DEF) - defs):
            hide(f"defesa que a build não usa ({d})", [f"Class == {_q(ARMOURS)}", f"{BASE_DEF[d]} > 0"])
        info.append("esconde armaduras fracas que não são de " + "/".join(sorted(defs)))
    if char_level and int(char_level) >= 30:
        cut = int(char_level) - 25
        old = {n for n, b in craft.all_bases().items() if n in valid and not b.get("hidden")
               and 0 < b["req"] <= cut and _base_kind(n)[0] in WEAPONS | ARMOURS}
        if old:
            hide(f"base antiga (nível {cut} ou menos)", [f"BaseType == {_q(old)}"])
            info.append(f"esconde bases de nível {cut} ou menos")
    return out, info


def exchange_names(pricer, base_txt=""):
    """Tudo que se troca no Currency Exchange (menos waystones e gemas, que têm cores próprias).
    A lista do site tem nomes que não existem como item, e um deles faria o jogo recusar o filtro inteiro:
    só entra o que também está no poe.ninja ou no filtro base."""
    try:
        st = json.loads((CACHE / "trade_static.json").read_text(encoding="utf-8"))["result"]
    except Exception:
        return set()
    names = {e["text"] for g in st if g["id"] not in ("Waystones", "UncutGems", "LineageSupportGems")
             for e in g["entries"] if e.get("text")}
    base = {n for ln in base_txt.splitlines() if re.match(r"\s*BaseType\b", ln) for n in _values(ln)}
    real = base | {r["name"] for r in pricer.ninja_rows if r["cat"] in NINJA_CATS}
    return names & real | {n for n in base if re.fullmatch(r"[A-Z][\w' ]+ Shard", n)}


def build_blocks(pricer, profile=None, char_level=None, opts=None, base_txt=""):
    """Blocos do programa e um resumo do que entrou."""
    opts = opts or {}
    valid, uniques = _valid_names()
    out, info = [], []
    no_wisdom = bool(opts.get("hide_wisdom", True) and char_level and int(char_level) >= WISDOM_LEVEL)
    if no_wisdom:                   # antes de todos: no filtro vale o primeiro bloco que bate
        out.append(_block("Scroll of Wisdom no endgame", [f'BaseType == "{WISDOM}"'], STYLE_HIDE, "Hide"))
        info.append("Scroll of Wisdom escondido")
    pricer.load_ninja()
    ex = pricer.ninja_by_id.get("exalted")
    t1, t2, t3 = set(), set(), set()
    min_ex = float(opts.get("min_ex", 2))
    for r in pricer.ninja_rows if ex else []:
        if r["cat"] not in NINJA_CATS or r["name"] not in valid:
            continue
        v = r["div"] / ex
        if r["div"] >= 1:
            t1.add(r["name"])
        elif v >= 10:
            t2.add(r["name"])
        elif v >= min_ex:
            t3.add(r["name"])
    for names, style, txt in ((t1, STYLE_T1, "vale 1 Divine ou mais"), (t2, STYLE_T2, "vale 10 ex ou mais"),
                              (t3, STYLE_T3, f"vale {min_ex:g} ex ou mais")):
        if names:
            out.append(_block(txt, [f"BaseType == {_q(names)}"], style))
            info.append(f"{len(names)} itens que {txt.replace('vale', 'valem', 1)}")
    if opts.get("currency", True):
        rest = exchange_names(pricer, base_txt) - t1 - t2 - t3 - ({WISDOM} if no_wisdom else set())
        if rest:
            out.append(_block("currency barata em pilha", ["StackSize >= 10", f"BaseType == {_q(rest)}"], STYLE_T3))
            out.append(_block("currency barata", [f"BaseType == {_q(rest)}"], STYLE_T4))
            info.append(f"{len(rest)} currencies baratas com a mesma cor das outras (rosa/roxo)")

    if profile is not None and opts.get("build", True):
        bases, ubases = set(), set()
        for items in profile.by_slot.values():
            for bi in items:
                if bi.unique:
                    ubases |= {t for t in uniques.get(bi.unique.lower(), ()) if t in valid}
                elif bi.base and bi.base in valid and not re.search(r"Flask|Charm", bi.base):
                    bases.add(bi.base)              # frascos e charms nunca são raros
        if ubases:
            out.append(_block("base de um único que a build usa", ["Rarity Unique", f"BaseType == {_q(ubases)}"],
                              STYLE_BUILD_UNIQUE))
            info.append(f"{len(ubases)} únicos da build")
        gear = {b for b in bases if _base_kind(b)[0] in WEAPONS | ARMOURS}
        if gear:
            low = STRICT_ILVL if opts.get("strict") else 75
            out.append(_block(f"base da build para craft (ilvl {low}+)",
                              ["Rarity Normal Magic", f"ItemLevel >= {low}", f"BaseType == {_q(gear)}"],
                              STYLE_BUILD_CRAFT))
            info.append(f"{len(gear)} bases da build para craft (brancas/mágicas, ilvl {low}+)")
        if bases:
            conds = ["Rarity Rare", f"BaseType == {_q(bases)}"]
            if char_level:
                conds.insert(1, f"ItemLevel >= {max(1, int(char_level) - 8)}")
            out.append(_block("base que a build usa (rara)", conds, STYLE_BUILD))
            info.append(f"{len(bases)} bases da build (raras)")
    # daqui para baixo é o que não é da build: serve para vender
    import sale_prices
    sell_ex = float(opts.get("sell_ex", 5))
    priced, asked, good_u, cheap_u = sale_prices.sellable(pricer.league, sell_ex)
    good_u, cheap_u = good_u & valid, cheap_u & valid
    if good_u:
        out.append(_block(f"único que pode valer {sell_ex:g} ex ou mais", ["Rarity Unique", f"BaseType == {_q(good_u)}"],
                          STYLE_SELL_UNIQUE))
        info.append(f"{len(good_u)} bases com único que pode valer {sell_ex:g} ex ou mais")
    out.append(_block("único barato: vira Chance Shard ao desencantar", ["Rarity Unique"], STYLE_UNIQUE))

    if opts.get("craft", True):
        import craft
        best = set()
        groups = {}
        for name, b in craft.all_bases().items():
            if b.get("hidden") or b["type"] in ("Ring", "Amulet", "Belt", "Jewel", "Flask", "Charm") \
                    or name not in valid:
                continue
            groups.setdefault((b["type"], b.get("sub", "")), []).append((b.get("req") or 0, name))
        for lst in groups.values():
            lst.sort(reverse=True)
            top = lst[0][0]
            best |= {n for req, n in lst[:2] if req >= top - 10}
        best -= asked                   # estas já têm preço: só entram se venderem
        for low in sorted(set(priced.values())):
            names = {n for n, lv in priced.items() if lv == low and n in valid}
            if names:
                out.append(_block(f"base branca que vende por {sell_ex:g} ex ou mais (ilvl {low}+)",
                                  ["Rarity Normal Magic", f"ItemLevel >= {low}", f"BaseType == {_q(names)}"],
                                  STYLE_CRAFT))
        if asked:
            info.append(f"{len(priced)} de {len(asked)} bases brancas consultadas vendem por {sell_ex:g} ex ou mais")
        ilvl = max(int(opts.get("craft_ilvl", 80)), STRICT_ILVL if opts.get("strict") else 0)
        if best:
            out.append(_block(f"base de craft de topo (ilvl {ilvl}+)",
                              ["Rarity Normal Magic", f"ItemLevel >= {ilvl}", f"BaseType == {_q(best)}"],
                              STYLE_CRAFT))
            info.append(f"{len(best)} bases de topo ainda sem preço (ilvl {ilvl}+)")

    return out, info


def write(pricer, profile=None, char_level=None, opts=None, out_dir=None, cls="", stages=()):
    """Escreve 'PoE2 Advisor.filter' (geral) e, com a classe, 'PoE2 Advisor - <Classe>.filter' na pasta do jogo.
    Devolve (arquivos escritos, resumo, nome do filtro base)."""
    opts = opts or {}
    base_path, base_name = current_filter_file()
    base_txt = base_path.read_text(encoding="utf-8", errors="ignore") if base_path else ""
    blocks, info = build_blocks(pricer, profile, char_level, opts, base_txt)
    if base_path:
        try:
            (CACHE / "filtro_base.json").write_text(json.dumps({"base": base_path.name}), encoding="utf-8")
        except Exception:
            pass
    if opts.get("currency", True) and base_txt:
        base_txt, n = show_all_currency(base_txt)
        other = "outra " if "Scroll of Wisdom escondido" in info else ""
        info.append(f"nenhuma {other}currency escondida" + (f" ({n} blocos do filtro base ajustados)" if n else ""))

    if opts.get("build", True):
        base_txt = free_green(base_txt)

    def save(name, extra, note):
        head = ("#===============================================================\n"
                f"# {name} — gerado pelo programa (preços do poe.ninja e a sua build){note}\n"
                f"# Filtro base: {base_name or 'nenhum (só os blocos do programa; o resto aparece normal)'}\n"
                "# Gere de novo no programa para atualizar preços; no jogo: Opções → Jogo → Filtro → Recarregar.\n"
                "#===============================================================\n\n")
        out = Path(out_dir or POE_DOCS) / (name + ".filter")
        tmp = out.with_suffix(".tmp")
        tmp.write_text(head + "\n".join(blocks + extra) + "\n" + base_txt, encoding="utf-8")
        tmp.replace(out)                # troca de uma vez: o jogo nunca lê um arquivo pela metade
        return out
    files = [save(OUT_NAME, [], "")]
    if cls and opts.get("by_class", True):
        extra, more = weak_blocks(stages, profile.defences if profile else (), char_level, opts.get("strict"))
        files.append(save(class_file_name(cls), extra, f"\n# Classe: {cls.title()} (esconde o equipamento fraco)"))
        info += more
    return files, info, base_name

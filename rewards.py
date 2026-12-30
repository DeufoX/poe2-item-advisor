"""Listas de recompensa na tela (ex.: Runeshape Combinations, da expedição): qual opção vale mais.

O jogo não copia essas linhas. O programa lê a tela que já tirou no clique, reconhece as linhas "1x Nome" alinhadas
à direita, uma embaixo da outra, e coloca o preço do poe.ninja. Não clica em nada.
"""
import difflib
import re
from dataclasses import dataclass

import campaign
import encounters
import ocr

LINE = re.compile(r"^\W*([0-9lIiOo|]{1,3})\s*[xX×]\s+(.{3,})$")
TIERS = ("lesser", "greater", "perfect", "ancient", "warding", "refined")
SLOW = 5                # menos vendas por dia que isso = demora a vender


@dataclass
class Reward:
    qty: int
    name: str
    y: float = 0
    unit: float | None = None       # valor de 1 unidade em Exalted
    per_day: float | None = None    # unidades negociadas por dia

    @property
    def total(self):
        return None if self.unit is None else self.unit * self.qty

    @property
    def slow(self):
        return self.per_day is not None and self.per_day < SLOW


def _qty(text):
    n = re.sub(r"[lIi|]", "1", text).replace("O", "0").replace("o", "0")
    return max(1, int(n))


def _tiers(name):
    words = name.lower().split()
    return {t for t in TIERS if t in words}


def match_name(text, names):
    """Nome oficial para o texto lido (names: {minúsculo: oficial}); None se não parece item conhecido."""
    t = re.sub(r"\s+", " ", text.replace("’", "'").replace("`", "'")).strip(" .,_-|/)(").lower()
    if t in names:
        return names[t]
    for hit in difflib.get_close_matches(t, names, n=4, cutoff=0.86):
        if _tiers(hit) == _tiers(t):            # "Greater Body Rune" nunca vira "Body Rune"
            return names[hit]
    return None


def read_screen(img, lines, names):
    """Procura a lista nas linhas já lidas da tela; achando, lê de novo só o painel, para não faltar nenhuma."""
    found = _read(lines, names)
    if not found:
        return []
    ys = [l.cy for l, _ in found]
    step = min(b - a for a, b in zip(ys, ys[1:]))
    left = min(l.x for l, _ in found) - step * 2
    right = max(l.x + l.w for l, _ in found) + step
    box = (max(0, int(left)), max(0, int(ys[0] - step * 4.5)), min(img.width, int(right)),
           min(img.height, int(ys[-1] + step * 4.5)))
    again = _read(ocr.read_lines(img.crop(box)), names)
    return [r for _, r in (again if len(again) >= len(found) else found)]


def read(lines, names):
    """Opções da lista, de cima para baixo; [] se a tela não mostra uma lista dessas."""
    return [r for _, r in _read(lines, names)]


def _read(lines, names):
    cand = []
    for l in lines:
        m = LINE.match(l.text.strip())
        if m:
            cand.append((l, _qty(m.group(1)), m.group(2)))
    best = []
    for ref, _, _ in cand:
        right = ref.x + ref.w
        col = sorted((c for c in cand if abs(c[0].x + c[0].w - right) <= max(6, ref.h * 0.6)), key=lambda c: c[0].y)
        if len(col) > len(best):
            best = col
    out = []
    for l, qty, text in best:
        name = match_name(text, names)
        out.append((name is not None, l, Reward(qty, name or text.strip(), l.cy)))
    # rótulos soltos no chão também podem ter "2x": a lista tem linhas igualmente espaçadas e nomes conhecidos
    if sum(ok for ok, _, _ in out) < 2 or not _even([r.y for _, _, r in out]):
        return []
    return [(l, r) for _, l, r in out]


def _even(ys):
    """Espaços entre as linhas iguais (ou múltiplos, se uma linha do meio não foi lida)."""
    gaps = [b - a for a, b in zip(ys, ys[1:])]
    step = min(gaps, default=0)
    return step > 4 and all(abs(g / step - round(g / step)) <= 0.2 and g / step < 4.3 for g in gaps)


def names_of(pricer):
    names = {n.lower(): n for n in pricer.trade_currency_names.values() if n}
    names.update({r["name"].lower(): r["name"] for r in pricer.ninja_rows})
    names.update({b.place.lower(): b.place for b in campaign.BOONS})
    return names


def price(rewards, pricer):
    """Coloca o preço e a procura em cada opção."""
    pricer.load_ninja()
    ex = pricer.ninja_by_id.get("exalted")
    rows = {r["name"].lower(): r for r in pricer.ninja_rows}
    for r in rewards:
        r.unit = pricer.ninja_value(r.name)
        row = rows.get(r.name.lower())
        if r.unit and row and ex and row.get("volume") is not None:
            r.per_day = row["volume"] / ex / r.unit
    return rewards


def ranking(rewards):
    """Da mais cara para a mais barata; sem preço fica no fim."""
    return sorted(rewards, key=lambda r: (r.total is None, -(r.total or 0), r.y))


def panel(found, missing=campaign.BOONS):
    """A janelinha da lista: qual pegar e o preço de cada opção. Bônus permanente que falta ("missing") ganha de tudo."""
    pick = best(found)
    boons = {b.place: b for b in campaign.BOONS}
    want = next((b for b in missing if any(r.name == b.place for r in found)), None)
    if want or any(r.name in boons for r in found):
        rows = [(r.name, boons[r.name].gain, "" if boons[r.name] in missing else "você já tem",
                 "good" if boons[r.name] is want else "info") for r in found if r.name in boons]
        rows += [(f"{r.qty}x {r.name}", "sem preço" if r.total is None else encounters.ex(r.total), "",
                  "good" if not want and r is pick else "") for r in ranking(found) if r.name not in boons]
        if want:
            return encounters.Panel("Qual recompensa pegar", f"PEGUE: {want.place}", "good",
                                    f"Bônus permanente: {want.gain}", rows, [
                                        ("mid", "São 9 ondas de monstros. No fim: Shatter Remnant, pegue o item e clique "
                                                "nele com o botão direito; sem isso o bônus não conta."),
                                        ("info", "Já tem esse? Marque \"Peguei\" no aviso do começo do mapa.")])
        found = [r for r in found if r.name not in boons]
        head = f"PEGUE: {pick.qty}x {pick.name}" if pick else "NENHUMA TEM PREÇO NO POE.NINJA"
        return encounters.Panel("Qual recompensa pegar", head, "good" if pick else "info",
                                f"Vale {encounters.ex(pick.total)}" if pick else "", rows)
    rows = [(f"{r.qty}x {r.name}", "sem preço" if r.total is None else encounters.ex(r.total),
             "vende devagar" if r.slow else "",
             "good" if r is pick else "info" if r.total is None or r.slow else "") for r in ranking(found)]
    return encounters.Panel("Qual recompensa pegar", f"PEGUE: {pick.qty}x {pick.name}" if pick
                            else "NENHUMA TEM PREÇO NO POE.NINJA", "good" if pick else "info",
                            f"Vale {encounters.ex(pick.total)}" if pick else "", rows)


def best(rewards):
    """A opção para pegar: a mais cara que vende bem; uma parada só ganha se valer o triplo. None se nada tem preço."""
    order = [r for r in ranking(rewards) if r.total]
    if not order:
        return None
    sells = next((r for r in order if not r.slow), None)
    return sells if sells and order[0].total < sells.total * 3 else order[0]

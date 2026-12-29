"""Joias para os espaços que o personagem tem (árvore de passivas e itens com espaço de joia).

O PoB diz quais espaços existem, o que há em cada um e quanto cada mod de joia muda no personagem.
Com isso saem duas buscas no trade (3 dos 10 melhores mods; 2 dos 5 melhores), e cada joia achada é
testada em todos os espaços.
"""
import re

import evaluator
import mod_tiers
import pob_calc
from build_loader import BuildItem
from item_parser import to_pob_text
from modtext import base_key, normalize

MAX_FILTERS = 10            # sem login o trade recusa busca com mods demais
GUIDE_SHARE = 0.25          # mod que o guia pede e o PoB não calcula vale 1/4 do melhor mod
CRAFT_SHARE = 0.5           # cor que chega a metade da melhor já serve de base de craft
MIN_GAIN = 0.05             # abaixo disso o mod não muda nada que se note


def label_sockets(sockets):
    """Nomes para mostrar ("Árvore 1, perto de X", "Arma 1 · Torment Fang"); também ensina ao evaluator."""
    n = 0
    for s in sockets:
        if s.get("tree"):
            n += 1
            s["label"] = f"Árvore {n}"
            s["where"] = s["label"] + (f", perto de {s['near']}" if s.get("near") else "")
        else:
            parent = (s.get("parent") or "").split(",")[0]
            slot = evaluator.POB_SLOT_PT.get(s.get("parentSlot"), s.get("parentSlot") or "Item")
            s["label"] = f"{slot}, dentro de {parent}" if parent else slot
            s["where"] = s["label"]
        s["holds"] = (s.get("item") or "").split(",")[0]
        evaluator.POB_SLOT_PT[s["slot"]] = s["label"]
    return sockets


def usable(sockets, keep_uniques=True):
    """Espaços que entram na busca (com "Manter os únicos que uso", joia única fica onde está)."""
    return [s for s in sockets if not (keep_uniques and (s.get("rarity") or "").upper() in ("UNIQUE", "RELIC"))]


def describe(sockets):
    """"3 espaços: 2 vazios"."""
    n = len(sockets)
    if not n:
        return "nenhum espaço"
    empty = sum(1 for s in sockets if not s["holds"])
    txt = f"{n} espaço{'s' if n > 1 else ''}"
    return txt + (f", {empty} vazio{'s' if empty > 1 else ''}" if empty else ", todos ocupados")


class Weights:
    """Quanto vale cada mod de joia para este personagem (em % de ganho por ponto do mod)."""

    def __init__(self, table, guide_items=(), focus=None):
        base = {"base": table["base"]}
        self.by_key = {}            # chave do mod -> {"id", "per", "gain", "text", "bases", "kind", "guide"}
        guide = {base_key(m.key) for bi in guide_items for m in bi.mods}
        for m in table["mods"]:
            key = base_key(normalize(m["text"])[0])
            g = pob_calc.gain(base, {"stats": m["stats"]}, focus)
            old = self.by_key.get(key)
            if old is None or g > old["gain"]:
                self.by_key[key] = {"id": f"explicit.stat_{m['hash']}", "gain": g, "value": abs(m["value"]),
                                    "text": m["text"], "bases": m["bases"], "kind": m["kind"],
                                    "guide": key in guide, "calc": g > MIN_GAIN}
        top = max((w["gain"] for w in self.by_key.values()), default=0)
        for w in self.by_key.values():
            if not w["calc"] and w["guide"] and w["gain"] > -MIN_GAIN:
                w["gain"] = max(1.0, top * GUIDE_SHARE)
            w["per"] = w["gain"] / w["value"] if w["gain"] > MIN_GAIN else 0.0
        self.best = sorted((w for w in self.by_key.values() if w["per"] > 0), key=lambda w: -w["gain"])
        # joia rara: até 2 prefixos + 2 sufixos, todos da mesma base
        self.ideal, self.by_base = 0.0, {}
        for b in ("Ruby", "Emerald", "Sapphire"):
            mine = [w for w in self.best if b in w["bases"]]
            tot = sum(sum(w["gain"] for w in [w for w in mine if w["kind"] == k][:2]) for k in ("Prefix", "Suffix"))
            self.by_base[b] = tot
            self.ideal = max(self.ideal, tot)

    def searches(self):
        """Buscas para o trade: [(ids dos mods, quantos exigir)], da mais exigente para a mais aberta."""
        ids = [w["id"] for w in self.best[:MAX_FILTERS]]
        out = []
        if len(ids) >= 4:
            out.append((ids, 3))
        if ids:
            top = ids[:5]
            out.append((top, min(2, len(top))))
        return out


LARGE = ["Upgrades Radius to Large", "25% reduced Effect of Small Passive Skills in Radius"]


def radius_ids(calc, sockets, top=6):
    """Mods de Time-Lost que mais rendem nos espaços da árvore (com raio grande), para a busca: ids do trade."""
    def mid(t):
        return re.sub(r"\((-?[\d.]+)-(-?[\d.]+)\)", lambda m: m.group(2), t)
    mods = {}
    for e in mod_tiers.jewel_mods():
        if len(e["hash"]) == 1 and any("radius" in k and v > 0 for k, v in zip(e["wk"], e["wv"])):
            mods.setdefault(e["hash"][0], [mid(t) for t in e["texts"]])
    head = ["Item Class: Jewels", "Rarity: Rare", "Teste", "Time-Lost Emerald", "--------", "Radius: Large", "--------",
            "Item Level: 80", "--------"] + LARGE
    best = {}
    for s in sockets:
        r = calc.jewel_batch(s["slot"], ["\n".join(head + x) for x in [[]] + list(mods.values())]) if s.get("tree") else None
        for h, st in zip(mods, r["stats"][1:] if r else ()):
            best[h] = max(best.get(h, 0.0), pob_calc.gain({}, {"base": r["stats"][0], "stats": st}))
    return [f"explicit.stat_{h}" for h in sorted(best, key=lambda h: -best[h])[:top] if best[h] > MIN_GAIN]


def reference(sockets):
    """Espaço usado para medir os mods: de preferência um vazio da árvore."""
    return next((s for s in sockets if s["tree"] and not s["holds"]), sockets[0])


def build_item(sockets):
    """Posição "Joia" do scan (uma só, para todos os espaços)."""
    return BuildItem(slot="Jewel", inventory_id="JewelSockets")


def best_socket(res):
    """Espaço em que a joia mais rende; praticamente empatado, o vazio ganha (não tira nada do lugar)."""
    top = max(pob_calc.gain(res, s) for s in res["slots"])
    near = [s for s in res["slots"] if pob_calc.gain(res, s) > top - 0.5]
    return max(near, key=lambda s: (not s.get("replacing"), pob_calc.gain(res, s)))


def evaluate(item, weights, sockets, calc, timeout=10):
    """Nota 0..100 (perto da joia rara ideal para o personagem) e o ganho do PoB em cada espaço."""
    ev = evaluator.Evaluation(item=item)
    ev.pob, ev.craft = None, None
    total, unknown = 0.0, item.rarity == "Unique"
    for m in item.mods:
        w = weights.by_key.get(base_key(m.key))
        if w is None:                # joia de raio, única, mod especial: só dá para medir a joia inteira
            unknown = True
            ev.reasons.append(("i", f"{m.text}  →  entra na conta da joia inteira"))
            continue
        if w["per"] <= 0 or m.value is None:
            ev.reasons.append(("-", f"{m.text}  →  não muda nada no cálculo do seu personagem"))
            continue
        got = w["per"] * abs(m.value)
        total += got
        if w["calc"]:
            ev.reasons.append(("+", f"{m.text}  →  vale {got:.1f} para o seu personagem"
                                    + (" (o guia também pede)" if w["guide"] else "")))
        else:
            ev.reasons.append(("+", f"{m.text}  →  o guia pede esse mod (o PoB não consegue calcular o ganho)"))
    if weights.ideal > 0:            # a joia que serve para outro personagem fica com nota baixa
        ev.score = max(0, min(100, round(total / weights.ideal * 100)))
    ev.reasons.append(("i", "A nota compara com a melhor joia rara possível para o seu personagem (2 prefixos + 2 "
                            "sufixos bons)."))
    res = calc.compare_sockets(to_pob_text(item), [s["slot"] for s in sockets], timeout)
    if res and res.get("slots"):
        slot = best_socket(res)
        ev.pob, ev.pob_slot = res, slot
        ev.pob_gain = pob_calc.gain(res, slot)
        ev.pob_summary = pob_calc.summary(res, slot)
        ev.pob_dps_pct = pob_calc.deltas(res, slot).get("dps", (0, 0, 0))[2] or 0.0
        if unknown and weights.ideal > 0:
            ev.score = max(ev.score, min(100, round(ev.pob_gain / weights.ideal * 100)))
        for s in reversed(res["slots"]):
            g = pob_calc.gain(res, s)
            out = (s.get("replacing") or "").split(",")[0]
            ev.reasons.insert(0, ("+" if g > 1 else ("-" if g < -1 else "i"),
                                  f"{evaluator.POB_SLOT_PT.get(s['slot'], s['slot'])} "
                                  f"({'no lugar de ' + out if out else 'vazio hoje'}): {pob_calc.summary(res, s)}"))
    return ev


def evaluate_drop(item, weights, sockets, calc):
    """Joia que você pegou: a mesma conta do scan, mais o veredito (usar ou não, e em qual espaço)."""
    ev = evaluate(item, weights, sockets, calc, timeout=0.5)     # na thread da tela: não pode esperar
    ev.jewel_use = False
    if item.rarity in ("Normal", "Magic") and not item.corrupted and weights.ideal > 0:
        ev.build_base = weights.by_base.get(item.base, 0) >= CRAFT_SHARE * weights.ideal
    if not getattr(ev, "pob", None):
        ev.reasons.insert(0, ("i", "O PoB não respondeu a tempo: a nota vale, mas falta testar nos seus espaços. "
                                   "Avalie de novo daqui a pouco."))
        return ev
    slot = ev.pob_slot
    where = next((s["where"] for s in sockets if s["slot"] == slot["slot"]), slot["slot"])
    out = (slot.get("replacing") or "").split(",")[0]
    place = f"{where} ({'no lugar de ' + out if out else 'vazio hoje'})"
    if ev.pob_gain > 1:
        ev.jewel_use = True
        ev.reasons.insert(0, ("+", f"Coloque em: {place}."))
    else:
        if out:                      # ocupado por algo igual ou melhor: não sugerir a troca
            ev.current_score, ev.current_name = max(ev.score, 1), out
        ev.reasons.insert(0, ("-", "Não melhora nenhum dos seus espaços de joia." if out else
                              "O cálculo do PoB quase não muda com ela, mas você tem espaço vazio."))
    return ev


def pick_note(n_picks, n_sockets):
    """Legenda do ★ no rodapé."""
    if n_picks == n_sockets:
        return (f" ★ = as {n_picks} joias sugeridas, uma para cada espaço." if n_picks > 1
                else " ★ = a joia sugerida para o seu espaço.")
    return (f" ★ = joia sugerida ({n_picks} para os seus {n_sockets} espaços; nos outros nada do que apareceu "
            f"melhora o que você tem).")


def assign(rows, sockets):
    """Escolhe uma joia para cada espaço: {id da linha: espaço}. Pega sempre o par joia/espaço que mais ganha."""
    names = {s["slot"]: s for s in sockets}
    pairs = []
    for r in rows:
        res = getattr(r["ev"], "pob", None)
        for s in (res or {}).get("slots", []):
            g = pob_calc.gain(res, s)
            if s["slot"] in names and g > 0.5:
                pairs.append((-round(g, 2), r["exalted"] if r["exalted"] is not None else 1e9, id(r),
                              bool(s.get("replacing")), s["slot"]))
    out, used = {}, set()
    for _g, _p, rid, _full, slot in sorted(pairs):
        if rid not in out and slot not in used:
            out[rid] = names[slot]
            used.add(slot)
    return out

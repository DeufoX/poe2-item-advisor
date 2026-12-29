"""Quanto valem os equipamentos do chão, para o filtro mostrar o que dá para vender.

  - únicos: poe.ninja (todos de uma vez). No chão o único não identificado só mostra a base, então o que conta é o
    único mais caro que pode sair daquela base;
  - bases de craft brancas: site de trade, uma busca de cada vez e bem espaçadas, para sobrar limite para as
    buscas do usuário. Ficam guardadas; cada base é consultada de novo a cada 3 dias.
"""
import json
import statistics
import threading
import time

from paths import CACHE
from pricing import PriceError

NINJA_ITEMS = "https://poe.ninja/poe2/api/economy/stash/current/item/overview"
UNIQUE_TYPES = ("UniqueWeapons", "UniqueArmours", "UniqueAccessories", "UniqueJewels")
UPGRADED = ("Runeforged ", "Runemastered ")         # versões melhoradas pelo jogador: não caem no chão
MIN_LISTED = 5                                      # com menos anúncios o preço é chute
BASE_AGE, UNIQUE_AGE = 3 * 86400, 6 * 3600
PAUSE = 45                                          # segundos entre bases: até ~7 das 30 buscas de cada 5 min
TOP_ILVL, LOW_ILVL = 82, 80


def _file(league):
    return CACHE / f"venda_{league}.json"


def load(league):
    try:
        d = json.loads(_file(league).read_text(encoding="utf-8"))
        return {"bases": dict(d.get("bases") or {}), "uniques": dict(d.get("uniques") or {}),
                "uniques_time": float(d.get("uniques_time") or 0)}
    except Exception:
        return {"bases": {}, "uniques": {}, "uniques_time": 0.0}


def save(league, d):
    p = _file(league)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def update_uniques(pricer, d):
    """{base: preço em ex do único mais caro dela}. Se o poe.ninja falhar, fica o que já estava guardado."""
    if time.time() - d["uniques_time"] < UNIQUE_AGE and d["uniques"]:
        return
    pricer.load_ninja()
    ex = pricer.ninja_by_id.get("exalted")
    if not ex:
        return
    out = {}
    for t in UNIQUE_TYPES:
        try:
            r = pricer.s.get(NINJA_ITEMS, params={"league": pricer.league, "type": t}, timeout=20)
            if r.status_code != 200:
                return
            lines = r.json().get("lines", [])
        except Exception:
            return
        for x in lines:
            base, v = x.get("baseType") or "", x.get("primaryValue")
            if not base or v is None or base.startswith(UPGRADED) or (x.get("listingCount") or 0) < MIN_LISTED:
                continue
            out[base] = max(out.get(base, 0), v / ex)
    if out:
        d["uniques"], d["uniques_time"] = {b: round(v, 2) for b, v in out.items()}, time.time()


def candidates(per_group=3):
    """Bases de armas e armaduras que vale consultar: as mais altas de cada tipo que caem no chão."""
    import craft
    import loot_filter
    valid, _ = loot_filter._valid_names()
    groups = {}
    for name, b in craft.all_bases().items():
        kind = loot_filter._base_kind(name)[0]
        if b.get("hidden") or name not in valid or name.startswith(UPGRADED) \
                or kind not in loot_filter.WEAPONS | loot_filter.ARMOURS:
            continue
        groups.setdefault((b["type"], b.get("sub", "")), []).append((b.get("req") or 0, name))
    out = []
    for lst in groups.values():
        lst.sort(reverse=True)
        out += [n for req, n in lst[:per_group] if req >= lst[0][0] - 5]
    return sorted(out)


def _ask(pricer, base, ilvl):
    q = {"status": {"option": pricer.status}, "type": base,
         "filters": {"type_filters": {"filters": {"rarity": {"option": "normal"}}},
                     "misc_filters": {"filters": {"ilvl": {"min": ilvl}, "corrupted": {"option": "false"}}}}}
    r = pricer._price_from_search({"query": q, "sort": {"price": "asc"}})
    if r.count < MIN_LISTED or not r.listings:
        return 0.0                                  # quase ninguém vende: não há preço confiável
    return round(statistics.median(r.listings[:4]), 2)      # perto do mais barato: é por quanto sai


def price_base(pricer, base, min_ex):
    """{'ex': preço branca nível 82, 'low': preço a partir do nível 80 (só se a de 82 valer a pena)}"""
    ex = _ask(pricer, base, TOP_ILVL)
    low = _ask(pricer, base, LOW_ILVL) if ex >= min_ex else 0.0
    return {"ex": ex, "low": low, "t": time.time()}


def run(pricer, min_ex, stop, busy=lambda: False, on_done=lambda n: None, pause=PAUSE):
    """Atualiza os preços até acabar (para rodar numa thread). `busy()` = o usuário está fazendo um scan."""
    league = pricer.league
    d = load(league)
    before = d["uniques_time"]
    update_uniques(pricer, d)
    save(league, d)
    if d["uniques_time"] != before:
        on_done(len(d["uniques"]))                  # os únicos já valem; as bases demoram mais
    todo = [b for b in candidates() if time.time() - (d["bases"].get(b) or {}).get("t", 0) > BASE_AGE]
    done = 0
    while todo and not stop.is_set() and pricer.league == league:
        if busy() or pricer.rl.remaining_block():
            stop.wait(30)
            continue
        try:
            d["bases"][todo[0]] = price_base(pricer, todo[0], min_ex)
        except PriceError:
            stop.wait(max(60, pause))               # limite ou site fora: espera e tenta a mesma de novo
            continue
        except Exception:
            pass                                    # resposta estranha: pula esta base
        todo.pop(0)
        done += 1
        save(league, d)
        if todo:
            stop.wait(pause)
    if done and not stop.is_set():
        on_done(done)


def start(pricer, min_ex, busy, on_done):
    stop = threading.Event()
    threading.Thread(target=run, args=(pricer, min_ex, stop, busy, on_done), daemon=True).start()
    return stop


def sellable(league, min_ex):
    """O que o filtro mostra para vender: (bases {nome: nível mínimo}, bases já consultadas, bases com único caro,
    bases em que todo único é barato)."""
    d = load(league)
    bases = {}
    for n, p in d["bases"].items():
        if p.get("ex", 0) >= min_ex:
            bases[n] = LOW_ILVL if p.get("low", 0) >= min_ex else TOP_ILVL
    good = {b for b, v in d["uniques"].items() if v >= min_ex}
    return bases, set(d["bases"]), good, set(d["uniques"]) - good

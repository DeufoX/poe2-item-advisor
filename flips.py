"""Oportunidades na Casa de Câmbio do jogo: item que sai barato pago em Exalted e vale mais vendido em Divine
(ou o contrário).

O poe.ninja publica, para cada item, a cotação média do dia em cada moeda, com histórico. Aqui só se compara uma
com a outra pelo preço direto do Divine; não usa o site do trade nem login. São médias, não as ofertas abertas:
por isso a aba tem a conferência com o preço que o jogador está vendo no jogo.
"""
import json
import math
import time
from concurrent.futures import ThreadPoolExecutor

import pricing

DETAILS = pricing.NINJA.replace("/overview", "/details")
DAYS = 4                # dias em que o ganho precisa se repetir
MARGIN = 1.10           # "não pague mais que": ainda sobram 10%
CACHE_S = 1800          # o poe.ninja limita as consultas: cada cotação vale 30 min
SKIP = {"exalted", "divine", "chaos"}


class Busy(pricing.PriceError):
    """O poe.ninja pediu uma pausa (429)."""

    def __init__(self, seconds):
        self.seconds = seconds
        super().__init__(f"o poe.ninja pediu uma pausa por excesso de consultas. Tente de novo em "
                         f"~{max(1, math.ceil(seconds / 60))} min.")


def _cache(pricer):
    """Cotações guardadas: {'until': fim da pausa, 'pairs': {id: [hora, pares]}} (também em disco)."""
    c = pricer.__dict__.get("_pair_cache")
    if c is None:
        c = {"until": 0, "pairs": {}}
        try:
            d = json.loads(_cache_path(pricer).read_text(encoding="utf-8"))
            now = time.time()
            c = {"until": float(d["until"]) if d["until"] < now + 3600 else 0,
                 "pairs": {k: v for k, v in d["pairs"].items() if 0 <= now - v[0] < CACHE_S}}
        except Exception:
            pass
        pricer._pair_cache = c
    return c


def _cache_path(pricer):
    return pricing.CACHE_DIR / f"cambio_pares_{pricer.league}.json"


def save_cache(pricer):
    try:
        _cache_path(pricer).write_text(json.dumps(_cache(pricer)), encoding="utf-8")
    except Exception:
        pass


def fetch_pairs(pricer, cat, item_id):
    """{'exalted': {...}, 'divine': {...}, ...} de um item, ou None se não há cotação. Busy = pausa do site."""
    c = _cache(pricer)
    hit = c["pairs"].get(item_id)
    if hit and time.time() - hit[0] < CACHE_S:
        return hit[1]
    for attempt in (1, 2):
        left = c["until"] - time.time()
        if left > 0:
            raise Busy(left)
        try:
            r = pricer.s.get(DETAILS, params={"league": pricer.league, "type": cat, "id": item_id}, timeout=20)
            if r.status_code == 200:
                pairs = {p["id"]: p for p in r.json().get("pairs", [])}
                c["pairs"][item_id] = [time.time(), pairs]
                return pairs
            if r.status_code == 404:
                return None
            if r.status_code == 429:
                wait = r.headers.get("Retry-After", "")
                c["until"] = time.time() + min(3600, max(30, int(wait) if wait.isdigit() else 300))
                continue
        except Exception:
            pass
        if attempt == 1:
            time.sleep(1)
    if c["until"] > time.time():
        raise Busy(c["until"] - time.time())
    return None


def history(pair):
    """{dia: cotação} de um par."""
    return {h["timestamp"][:10]: h["rate"] for h in pair.get("history", []) if h.get("rate")}


def divine_days(pricer):
    """{dia: quantos Exalted vale 1 Divine}, do câmbio direto entre os dois."""
    p = fetch_pairs(pricer, "Currency", "divine-orb") or {}
    return history(p.get("exalted") or {})


def gain(buy, ex_each, div_each, div_ex):
    """Ganho (0.30 = 30%) de comprar em `buy` ('exalted' ou 'divine') e vender na outra moeda."""
    worth = div_each * div_ex
    return worth / ex_each - 1 if buy == "exalted" else ex_each / worth - 1


def lot(buy, ex_each, div_each, div_ex, goal_div=1.0, most=20000):
    """Menor lote que lucra `goal_div` Divines, contando só Divines inteiros: (unidades, custo, volta, lucro em ex).
    Custo e volta saem na moeda de cada lado. None se não dá lucro ou se precisa de unidades demais."""
    if gain(buy, ex_each, div_each, div_ex) <= 0:
        return None
    goal = goal_div * div_ex
    if buy == "exalted":
        # a sobra que não fecha um Divine inteiro não conta: anda de Divine em Divine
        for m in range(1, 1001):
            n = math.ceil(m / div_each - 1e-9)
            if n > most:
                return None
            profit = m * div_ex - n * ex_each
            if profit >= goal:
                return n, n * ex_each, m, profit
    else:
        for m in range(1, 1001):
            n = math.floor(m / div_each + 1e-9)
            if n > most:
                return None
            profit = n * ex_each - m * div_ex
            if n and profit >= goal:
                return n, m, n * ex_each, profit
    return None


def evaluate(row, pairs, div_days):
    """Linha pronta para a tabela, ou None se o item não tem as duas cotações nos dias pedidos."""
    ex, dv = (pairs or {}).get("exalted"), (pairs or {}).get("divine")
    if not ex or not dv or not ex.get("rate") or not dv.get("rate") or not div_days:
        return None
    div_ex = div_days[max(div_days)]
    he, hd = history(ex), history(dv)
    days = [d for d in sorted(div_days, reverse=True)[:DAYS] if d in he and d in hd]
    if len(days) < DAYS - 1:
        return None
    ex_each, div_each = ex["rate"], dv["rate"]
    buy = "exalted" if gain("exalted", ex_each, div_each, div_ex) > 0 else "divine"
    now = gain(buy, ex_each, div_each, div_ex)
    worst = min([now] + [gain(buy, he[d], hd[d], div_days[d]) for d in days])
    best_lot = lot(buy, ex_each, div_each, div_ex)
    # negociado por dia: o lado mais parado é o que segura a troca (o volume do poe.ninja vem em Divine)
    per_day = min((ex.get("volumePrimaryValue") or 0) * div_ex / ex_each, (dv.get("volumePrimaryValue") or 0) / div_each)
    if not best_lot or per_day < best_lot[0]:
        return None
    limit = div_each * div_ex / MARGIN if buy == "exalted" else ex_each / div_ex / MARGIN
    old = hd[days[-1]]
    return {"name": row["name"], "id": row["id"], "cat": row.get("cat"), "buy": buy, "ex": ex_each, "div": div_each,
            "div_ex": div_ex, "gain": now, "worst": worst, "lot": best_lot, "limit": limit, "per_day": per_day,
            "trend": div_each / old - 1, "days": len(days)}


def find(pricer, rows, vmin, vmax, look, min_gain, say=lambda i, n: None, stopped=lambda: False):
    """Procura entre os `look` itens mais negociados na faixa de valor. min_gain em % (em todos os dias olhados).
    Devolve (linhas, itens olhados, itens sem cotação, Busy ou None se o poe.ninja pediu pausa no meio)."""
    rows = [r for r in rows if vmin <= r["ex"] <= vmax and r["id"] not in SKIP]
    rows.sort(key=lambda r: -(r.get("volume") or 0))
    rows = rows[:look]
    out, seen, failed, busy = [], 0, 0, None
    try:
        div_days = divine_days(pricer)
        if not div_days:
            raise pricing.PriceError("o poe.ninja não respondeu com o preço do Divine. Tente de novo daqui a pouco.")

        def one(r):
            if stopped():
                return None
            try:
                return r, fetch_pairs(pricer, r["cat"], r["id"])
            except Busy as e:
                return r, e
        with ThreadPoolExecutor(3) as pool:
            for res in pool.map(one, rows):
                if res is None:
                    continue
                r, pairs = res
                if isinstance(pairs, Busy):
                    busy = pairs
                    continue
                seen += 1
                say(seen, len(rows))
                if pairs is None:
                    failed += 1
                    continue
                e = evaluate(r, pairs, div_days)
                if e and e["worst"] * 100 >= min_gain:
                    out.append(e)
    finally:
        save_cache(pricer)
    if busy and not seen:
        raise busy
    out.sort(key=lambda e: -e["worst"])
    return out, seen, failed, busy

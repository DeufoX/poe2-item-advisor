"""Economia: câmbio das moedas e valor dos itens que se vende em quantidade, com conselho do que fazer.

Tudo vem do poe.ninja (que acompanha a Casa de Câmbio do jogo): valor em Divine, variação de 7 dias e volume.
"""

CAT_PT = {"Currency": "Moedas", "Fragments": "Fragmentos", "Runes": "Runas", "Essences": "Essências",
          "Ritual": "Omens (Ritual)", "Breach": "Breach", "Delirium": "Delirium", "Expedition": "Expedition",
          "Abyss": "Abyss", "UncutGems": "Gemas brutas", "LineageSupportGems": "Gemas de linhagem",
          "SoulCores": "Soul Cores", "Idols": "Ídolos", "Verisium": "Verisium", "Forgemarks": "Forgemarks"}

# moedas que servem de "reserva de valor" no câmbio
CORE = ["divine", "exalted", "chaos", "annul", "alch", "regal", "vaal", "chance", "mirror"]


def rows_in_ex(pricer):
    """Linhas do poe.ninja com o valor em Exalted e em Chaos."""
    pricer.load_ninja()
    ex = pricer.ninja_by_id.get("exalted")
    ch = pricer.ninja_by_id.get("chaos")
    out = []
    for r in pricer.ninja_rows:
        if not ex:
            break
        d = dict(r)
        d["ex"] = r["div"] / ex
        d["chaos"] = r["div"] / ch if ch else None
        d["cat_pt"] = CAT_PT.get(r["cat"], r["cat"])
        d["advice"] = advice(d)
        out.append(d)
    return out


def advice(r):
    """O que fazer com esse item, pelo valor unitário, tendência e volume."""
    ex, vol = r["ex"], r.get("volume") or 0
    trend = ""
    if vol < 1 and ex >= 1:
        trend += " · pouco negociado (pode demorar a vender)"
    if ex >= 50:
        return "Muito valioso: venda sozinho" + trend
    if ex >= 3:
        return "Vale vender (unidade)" + trend
    if ex >= 0.3:
        return "Junte e venda em lote" + trend
    if ex >= 0.05:
        return "Lote grande (100+) só se sobrar" + trend
    return "Quase sem valor"


HIST = None


def _hist_path():
    from paths import CACHE
    return CACHE / "cambio_historico.json"


def record(pricer):
    """Guarda a cotação das moedas principais em Exalted (no máximo uma por hora, últimos 30 dias)."""
    import json
    import time
    ex = pricer.ninja_by_id.get("exalted")
    if not ex:
        return
    path = _hist_path()
    try:
        hist = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        hist = []
    now = time.time()
    if hist and now - hist[-1]["t"] < 3600:
        return
    hist.append({"t": now, "ex": {c: pricer.ninja_by_id[c] / ex for c in CORE if c in pricer.ninja_by_id}})
    hist = [h for h in hist if now - h["t"] < 30 * 86400]
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(hist), encoding="utf-8")


def change_vs_ex(cid, days=7):
    """Variação (%) da moeda contra o Exalted no histórico próprio; (variação, horas cobertas) ou (None, 0)."""
    import json
    import time
    try:
        hist = json.loads(_hist_path().read_text(encoding="utf-8"))
    except Exception:
        return None, 0
    now = time.time()
    pts = [h for h in hist if now - h["t"] <= days * 86400 and cid in h["ex"]]
    if len(pts) < 2:
        return None, 0
    a, b = pts[0], pts[-1]
    hours = (b["t"] - a["t"]) / 3600
    if hours < 12 or not a["ex"][cid]:
        return None, hours
    return (b["ex"][cid] / a["ex"][cid] - 1) * 100, hours


def exchange_summary(pricer):
    """Moedas principais: valor em ex, variação contra o Exalted (histórico próprio) e conselho."""
    record(pricer)
    rows = {r["id"]: r for r in rows_in_ex(pricer)}
    out = []
    for cid in CORE:
        r = rows.get(cid)
        if not r:
            continue
        ch, hours = change_vs_ex(cid)
        if cid == "exalted":
            tip = "moeda base das trocas"
        elif ch is None:
            tip = "juntando histórico (a partir de 12 h de cotações guardadas)"
        elif ch >= 10:
            tip = f"subiu {ch:.0f}% frente ao Exalted em {hours / 24:.1f} dias: boa para guardar"
        elif ch <= -10:
            tip = f"caiu {abs(ch):.0f}% frente ao Exalted em {hours / 24:.1f} dias: troque se não for usar"
        else:
            tip = "estável frente ao Exalted"
        out.append({"name": r["name"], "ex": r["ex"], "change": ch, "tip": tip})
    return out


def best_store_of_value(pricer):
    """Onde guardar o saldo, pelo histórico próprio (Divine e Chaos contra o Exalted)."""
    cand = []
    for cid, name in (("divine", "Divine Orb"), ("chaos", "Chaos Orb")):
        ch, _ = change_vs_ex(cid)
        if ch is not None:
            cand.append((ch, name))
    if not cand:
        return "Onde guardar o saldo: ainda sem histórico suficiente. Por enquanto, Divine é o mais prático."
    ch, name = max(cand)
    if ch > 5:
        return f"Guarde o saldo em {name}: subiu {ch:.0f}% frente ao Exalted no período."
    if all(c < -5 for c, _ in cand):
        return "Divine e Chaos caíram frente ao Exalted: guardar em Exalted perde menos agora."
    return "Câmbio estável: guardar em Divine é o mais prático (ocupa menos espaço)."

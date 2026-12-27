"""Preços: poe.ninja (moedas, runas, essências...) e site de trade oficial (únicos e raros).

Respeita o limite de requisições do trade (lê os cabeçalhos X-Rate-Limit) e guarda cache.
"""
import json
import math
import re
import statistics
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

import requests

from build_loader import same_defence
from modtext import normalize, strip_tags, base_key

TRADE = "https://www.pathofexile.com/api/trade2"
# o site do PoE2 mudou para pathofexile2.com com o lançamento 1.0 (a API continua em pathofexile.com)
TRADE_WEB = "https://pathofexile2.com/trade/search/poe2"
NINJA = "https://poe.ninja/poe2/api/economy/exchange/current/overview"
NINJA_TYPES = ["Currency", "Fragments", "Runes", "Essences", "Ritual", "Breach", "Delirium",
               "Expedition", "Abyss", "UncutGems", "LineageSupportGems", "SoulCores", "Idols",
               "Verisium", "Forgemarks"]

from paths import CACHE as CACHE_DIR
CACHE_DIR.mkdir(exist_ok=True)


DEF_CATEGORIES = ("armour.helmet", "armour.chest", "armour.gloves", "armour.boots", "armour.shield")
# mods que, numa armadura, são da própria peça (nas armas são todos os que existem nas duas versões)
_LOCAL_ARMOUR = ("# to armour", "# to evasion", "# to maximum energy shield", "#% increased armour",
                 "#% increased evasion", "#% increased energy shield", "#% increased block chance")


def _local(category):
    """"weapon" / "armour" / "": em que tipo de peça os mods são procurados."""
    c = category or ""
    return "weapon" if c.startswith("weapon") else "armour" if c in DEF_CATEGORIES else ""


class PriceError(Exception):
    def __init__(self, msg, url=""):
        super().__init__(msg)
        self.url = url          # link para fazer a mesma busca no navegador


class ScanStopped(Exception):
    """O usuário parou a busca (não é erro)."""


REFUSED_PAUSE = 600             # depois de uma recusa do site, espera 10 min antes de tentar de novo
TRADE_CAP = 10000               # o site não conta além disso
MANY = 300                      # acima disso, os mais baratos da busca não são os que interessam
SCAN_MAX_WAIT = 330             # o scan espera até 5,5 min pelo limite do trade (janela de 5 min) em vez de pular o slot


@dataclass
class PriceResult:
    exalted: float | None = None       # valor estimado (mediana dos mais baratos), em Exalted
    low: float | None = None           # mais barato
    count: int = 0                     # quantos anúncios encontrados no total
    url: str = ""                      # link da busca no site
    source: str = ""                   # "poe.ninja" / "trade"
    note: str = ""
    listings: list = field(default_factory=list)


class RateLimiter:
    """Segue o limite do trade por IP.

    O limite é por IP: buscas feitas no site pelo navegador também contam. Por isso, além de contar as
    nossas, lemos o estado que o servidor devolve (X-Rate-Limit-Ip-State) e deixamos folga.
    Se o trade bloquear, o bloqueio fica salvo em disco para não insistir nem depois de reabrir.
    """
    BLOCK_FILE = CACHE_DIR / "trade_block.json"

    def __init__(self):
        self.rules = {}      # policy -> [(max_hits, period_s)]
        self.hits = {}       # policy -> [timestamps]
        self.state = {}      # policy -> (quando, {period: hits})
        self.lock = threading.Lock()
        self.blocked_until = 0.0
        self.block_reason = "excesso de buscas"
        # por thread (só o scan usa): .notify = função(segundos) chamada antes de uma espera longa;
        # .stop = Event que interrompe a espera quando o usuário para a busca
        self.local = threading.local()
        try:
            d = json.loads(self.BLOCK_FILE.read_text())
            self.blocked_until = d["until"]
            self.block_reason = d.get("reason", self.block_reason)
        except Exception:
            pass

    @staticmethod
    def _budget(max_hits, period):
        # janelas longas (que dão castigo de 30 min) usam só ~60% do limite
        return max(1, max_hits - 1) if period <= 10 else max(1, int(max_hits * 0.6))

    def remaining_block(self):
        return max(0, int(self.blocked_until - time.time()))

    def wait(self, policy, max_sleep=15):
        stop, notify = getattr(self.local, "stop", None), getattr(self.local, "notify", None)
        # outra busca (o scan) pode estar segurando a fila durante uma espera longa
        if not self.lock.acquire(timeout=max_sleep):
            raise PriceError("outra busca está esperando o limite do trade")
        try:
            if stop is not None and stop.is_set():
                raise ScanStopped()
            now = time.time()
            if now < self.blocked_until:
                mins = (self.blocked_until - now) / 60
                raise PriceError(f"trade em pausa ({self.block_reason}), tento de novo em ~{max(1, round(mins))} min")
            rules = self.rules.get(policy, [(5, 10), (15, 60), (30, 300)])
            hits = [t for t in self.hits.get(policy, []) if now - t < 3600]
            st_time, st = self.state.get(policy, (0, {}))
            need = 0.0
            for max_hits, period in rules:
                budget = self._budget(max_hits, period)
                recent = sorted(t for t in hits if now - t < period)
                if len(recent) >= budget:
                    need = max(need, period - (now - recent[len(recent) - budget]) + 0.3)
                server_hits = st.get(period, 0)
                if server_hits >= budget and now - st_time < period:
                    need = max(need, period - (now - st_time) + 0.3)
            if need > max_sleep:
                raise PriceError(f"pausa para não estourar o limite do trade, tente em ~{int(need)}s")
            if need > 3 and notify:
                try:
                    notify(need)       # avisa a tela que vai esperar (senão parece travado)
                except Exception:
                    pass
            if need > 0:
                if stop is None:
                    time.sleep(need)
                elif stop.wait(need):
                    raise ScanStopped()
            hits.append(time.time())
            self.hits[policy] = hits
        finally:
            self.lock.release()

    def update(self, policy, headers):
        raw = headers.get("X-Rate-Limit-Ip")
        if raw:
            rules = []
            for part in raw.split(","):
                try:
                    mx, per, _pen = part.split(":")
                    rules.append((int(mx), int(per)))
                except ValueError:
                    pass
            if rules:
                self.rules[policy] = rules
        raw_state = headers.get("X-Rate-Limit-Ip-State")
        restricted = 0
        if raw_state:
            st = {}
            for part in raw_state.split(","):
                try:
                    h, per, rest = (int(x) for x in part.split(":"))
                    st[per] = h
                    restricted = max(restricted, rest)
                except ValueError:
                    pass
            self.state[policy] = (time.time(), st)
        retry = headers.get("Retry-After")
        block = max(restricted, int(retry) if retry and retry.isdigit() else 0)
        if block:
            self.block(block, "excesso de buscas")

    def block(self, seconds, reason):
        self.blocked_until = max(self.blocked_until, time.time() + seconds)
        self.block_reason = reason
        try:
            self.BLOCK_FILE.write_text(json.dumps({"until": self.blocked_until, "reason": reason}))
        except Exception:
            pass


class Pricer:
    def __init__(self, league: str, user_agent: str, status: str = "securable"):
        self.league = league
        # "securable" = Instant Buyout: anúncios com o botão "Travel to Hideout"
        self.status = status
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": user_agent, "Accept": "application/json"})
        self.rl = RateLimiter()
        self.ninja_by_name = {}     # nome -> valor em divine
        self.ninja_by_id = {}       # id -> valor em divine
        self.ninja_time = 0.0
        self.ninja_rows = []        # linhas completas (categoria, nome, valor, variação 7 dias, volume)
        self.trade_currency_names = {}   # id do trade -> nome
        self.stat_index = {}        # chave normalizada -> [(stat_id, texto, tipo)]
        self.bases = set()
        self.cache = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------ dados estáticos
    def _cached_json(self, name, url, max_age_h=24):
        path = CACHE_DIR / name
        if path.exists() and time.time() - path.stat().st_mtime < max_age_h * 3600:
            return json.loads(path.read_text(encoding="utf-8"))
        r = self.s.get(url, timeout=30)
        r.raise_for_status()
        path.write_text(r.text, encoding="utf-8")
        return r.json()

    def load_static(self):
        stats = self._cached_json("trade_stats.json", f"{TRADE}/data/stats")
        for group in stats["result"]:
            for e in group["entries"]:
                key, _ = normalize(strip_tags(e["text"]))
                self.stat_index.setdefault(key, []).append((e["id"], e["text"], e.get("type", "")))
        items = self._cached_json("trade_items.json", f"{TRADE}/data/items")
        for group in items["result"]:
            for e in group["entries"]:
                if "type" in e and "name" not in e:
                    self.bases.add(e["type"])
        static = self._cached_json("trade_static.json", f"{TRADE}/data/static")
        for group in static["result"]:
            for e in group["entries"]:
                self.trade_currency_names[e["id"]] = e["text"]

    def load_ninja(self, force=False):
        if not force and time.time() - self.ninja_time < 1800 and self.ninja_by_name:
            return
        by_name, by_id, rows = {}, {}, []
        for t in NINJA_TYPES:
            try:
                r = self.s.get(NINJA, params={"league": self.league, "type": t}, timeout=20)
                if r.status_code != 200:
                    continue
                d = r.json()
            except Exception:
                continue
            names = {i["id"]: i["name"] for i in d.get("items", [])}
            for line in d.get("lines", []):
                v = line.get("primaryValue")
                if v is None:
                    continue
                by_id[line["id"]] = v
                if line["id"] in names:
                    by_name[names[line["id"]].lower()] = v
                    rows.append({"cat": t, "id": line["id"], "name": names[line["id"]], "div": v,
                                 "change": (line.get("sparkline") or {}).get("totalChange"),
                                 "volume": line.get("volumePrimaryValue")})
        path = CACHE_DIR / f"ninja_{self.league}.json"
        if by_name:
            self.ninja_by_name, self.ninja_by_id, self.ninja_rows = by_name, by_id, rows
            self.ninja_time = time.time()
            try:
                path.write_text(json.dumps({"by_name": by_name, "by_id": by_id, "rows": rows,
                                            "time": time.time()}), encoding="utf-8")
            except Exception:
                pass
        elif not self.ninja_by_name and path.exists():
            # poe.ninja fora do ar: usa o último câmbio salvo (tenta de novo em 5 min)
            try:
                d = json.loads(path.read_text(encoding="utf-8"))
                self.ninja_by_name, self.ninja_by_id = d["by_name"], d["by_id"]
                self.ninja_rows = d.get("rows", [])
                self.ninja_time = time.time() - 1500
            except Exception:
                pass

    # ------------------------------------------------------------ conversões
    @property
    def divine_in_ex(self):
        ex = self.ninja_by_id.get("exalted")
        return 1 / ex if ex else None

    def to_exalted(self, amount, currency):
        div_per_ex = self.ninja_by_id.get("exalted")
        if currency == "exalted":
            return float(amount)
        v = self.ninja_by_id.get(currency)
        if v is None:
            name = self.trade_currency_names.get(currency, currency)
            v = self.ninja_by_name.get(name.lower())
        if v is None or not div_per_ex:
            return None
        return amount * v / div_per_ex

    def fmt(self, ex):
        if ex is None:
            return "?"
        d = self.divine_in_ex
        if d and ex >= d * 0.5:
            return f"{ex / d:.1f} div (~{ex:,.0f} ex)".replace(",", ".")
        if ex < 1:
            return f"{ex:.2f} ex"
        return f"{ex:,.0f} ex".replace(",", ".")

    # ------------------------------------------------------------ poe.ninja
    def ninja_value(self, name):
        """Valor unitário em exalted de moedas/runas/essências/etc."""
        self.load_ninja()
        v = self.ninja_by_name.get(name.lower())
        ex = self.ninja_by_id.get("exalted")
        if v is None or not ex:
            return None
        return v / ex

    # ------------------------------------------------------------ trade
    def web_search_url(self, query):
        """Link que abre a mesma busca no site (o site aceita a busca pronta em ?q=)."""
        return (f"{TRADE_WEB}/{quote(self.league)}?q="
                + quote(json.dumps(query, separators=(",", ":"), ensure_ascii=False)))

    def _check(self, r, what, web_url=""):
        """Erros do trade em português. Página HTML (405/403 do Cloudflare) = o site recusou a busca
        automática: pausa as buscas por um tempo em vez de insistir."""
        if r.status_code == 200:
            return
        if r.status_code == 429:
            raise PriceError(f"trade pediu pausa por excesso de buscas, libera em "
                             f"~{self.rl.remaining_block() // 60 + 1} min", web_url)
        if r.status_code in (502, 503, 504):
            raise PriceError(f"o site do trade está fora do ar (erro {r.status_code}), quase sempre por manutenção. "
                             f"Não é erro do programa nem bloqueio: escaneie de novo quando o servidor voltar.", web_url)
        html = "html" in (r.headers.get("content-type") or "").lower()
        if r.status_code in (403, 405) or html:
            self.rl.block(REFUSED_PAUSE, f"o site recusou a busca automática, erro {r.status_code}")
            raise PriceError(f"o site do trade recusou a busca automática (erro {r.status_code}). "
                             f"Tento de novo em 10 min; enquanto isso, clique no link para "
                             f"ver a mesma busca no navegador.", web_url)
        try:
            msg = (r.json().get("error") or {}).get("message") or ""
        except Exception:
            msg = ""
        raise PriceError(f"{what} respondeu {r.status_code}" + (f": {msg}" if msg else ""), web_url)

    def _send(self, method, url, web_url="", **kw):
        """Requisição ao trade com uma segunda tentativa se o site demorar ou a conexão cair
        (acontece de vez em quando e não é bloqueio)."""
        for attempt in (1, 2):
            try:
                return self.s.request(method, url, timeout=30, **kw)
            except (requests.Timeout, requests.ConnectionError) as e:
                if attempt == 2:
                    kind = "demorou demais para responder" if isinstance(e, requests.Timeout) else "não conectou"
                    raise PriceError(f"o site do trade {kind} (internet ou site lento; não é bloqueio). "
                                     f"Escaneie de novo daqui a pouco.", web_url) from None
                time.sleep(3)

    def _post_search(self, query, max_sleep=15, fresh=False):
        ck = json.dumps(query, sort_keys=True)
        hit = None if fresh else self.cache.get(ck)
        if hit and time.time() - hit[0] < 900:
            return hit[1]
        web = self.web_search_url(query)
        try:
            self.rl.wait("search", max_sleep)
        except PriceError as e:
            raise PriceError(str(e), web)
        r = self._send("POST", f"{TRADE}/search/poe2/{quote(self.league)}", web, json=query)
        self.rl.update("search", r.headers)
        self._check(r, "Trade", web)
        data = r.json()
        self.cache[ck] = (time.time(), data)
        return data

    def _fetch(self, ids, query_id, max_sleep=15):
        if not ids:
            return []
        self.rl.wait("fetch", max_sleep)
        r = self._send("GET", f"{TRADE}/fetch/{','.join(ids[:10])}", params={"query": query_id})
        self.rl.update("fetch", r.headers)
        self._check(r, "Trade (fetch)")
        return r.json().get("result", [])

    def _price_from_search(self, query, source_note=""):
        data = self._post_search(query)
        qid, ids, total = data.get("id"), data.get("result", []), data.get("total", 0)
        res = PriceResult(count=total, url=f"{TRADE_WEB}/{quote(self.league)}/{qid}", source="trade",
                          note=source_note)
        if not ids:
            return res
        self.load_ninja()
        prices = []
        for entry in self._fetch(ids[:10], qid):
            if not entry:
                continue
            p = (entry.get("listing") or {}).get("price") or {}
            ex = self.to_exalted(p.get("amount", 0), p.get("currency", ""))
            if ex is not None:
                prices.append(ex)
        prices.sort()
        res.listings = prices
        if prices:
            # ignora o mais barato quando há bastante anúncio (costuma ser preço "isca")
            usable = prices[1:6] if len(prices) >= 6 else prices[:5]
            res.low = prices[0]
            res.exalted = statistics.median(usable)
        return res

    def exchange_offers(self, want_id, have="exalted", max_sleep=120):
        """Ofertas do câmbio em lote do trade: quem vende 'want_id' recebendo 'have'.
        Devolve (lista de {unit, stock, account, char}, link do site); unit = quanto de 'have' por unidade."""
        q = {"exchange": {"status": {"option": "online"}, "have": [have], "want": [want_id]}, "engine": "new"}
        self.rl.wait("exchange", max_sleep)
        r = self._send("POST", f"{TRADE}/exchange/poe2/{quote(self.league)}", json=q)
        self.rl.update("exchange", r.headers)
        self._check(r, "Câmbio")
        data = r.json()
        out = []
        for e in (data.get("result") or {}).values():
            lst = (e or {}).get("listing") or {}
            for o in lst.get("offers", []):
                pay, get = o.get("exchange") or {}, o.get("item") or {}
                if pay.get("currency") != have or not get.get("amount"):
                    continue
                out.append({"unit": pay.get("amount", 0) / get["amount"], "stock": get.get("stock") or 0,
                            "account": (lst.get("account") or {}).get("name", ""),
                            "char": (lst.get("account") or {}).get("lastCharacterName", "")})
        out.sort(key=lambda o: o["unit"])
        url = (f"https://www.pathofexile.com/trade2/exchange/poe2/{quote(self.league)}/{data.get('id', '')}")
        return out, url

    def price_unique(self, name, base=""):
        q = {"query": {"status": {"option": self.status}, "name": name,
                       "filters": {"type_filters": {"filters": {"rarity": {"option": "unique"}}}}},
             "sort": {"price": "asc"}}
        if base:
            q["query"]["type"] = base
        return self._price_from_search(q, "anúncios do mesmo único")

    def price_by_type(self, base, category=None):
        q = {"query": {"status": {"option": self.status}, "type": base}, "sort": {"price": "asc"}}
        return self._price_from_search(q, "anúncios do mesmo item")

    # -------- mapeamento mod -> id de estatística do trade
    def stat_id(self, key, prefer_local=False, kind="explicit"):
        cands = self.stat_index.get(key) or []
        if prefer_local and not key.endswith("(local)") and (
                prefer_local == "weapon" or key.startswith(_LOCAL_ARMOUR)):
            # mod da própria peça: o site tem outro código para ele, e o global não existe nela (a busca viria vazia)
            cands = (self.stat_index.get(key + " (local)") or []) + cands
        if not cands and not key.endswith("(local)"):
            cands = self.stat_index.get(key + " (local)") or []
        want = {"explicit": "explicit", "implicit": "implicit", "rune": "augment",
                "enchant": "enchant", "fractured": "fractured", "desecrated": "desecrated",
                "crafted": "crafted"}.get(kind, "explicit")
        typed = [c for c in cands if c[2] == want] or [c for c in cands if c[2] == "explicit"]
        if not typed:
            return None
        if prefer_local:
            local = [c for c in typed if "(Local)" in c[1]]
            if local:
                return local[0][0]
        nonlocal_ = [c for c in typed if "(Local)" not in c[1]]
        return (nonlocal_ or typed)[0][0]

    def _stat_filters(self, mods, prefer_local, ratio=0.85):
        filters = []
        for m in mods:
            sid = self.stat_id(m.key, prefer_local, m.kind)
            if not sid:
                continue
            f = {"id": sid}
            if m.value is not None:
                v = abs(m.value) * ratio
                f["value"] = {"min": math.floor(v) if v >= 2 else round(v, 1)}
            filters.append(f)
        return filters

    def _add_same_defence(self, filters, mods, category, defences, ratio):
        """Junta à lista os mods de defesa equivalentes das bases puras e mistas que você marcou."""
        if category not in DEF_CATEGORIES or not defences:
            return
        have = {f["id"] for f in filters}
        for m in mods:
            for k in same_defence(m.key, defences):
                for f in self._stat_filters([type("M", (), {"key": k, "value": m.value, "kind": m.kind})()],
                                            _local(category), ratio):
                    if f["id"] not in have:
                        have.add(f["id"])
                        filters.append(f)

    @staticmethod
    def _only_defences(q, category, defences):
        """Deixa de fora as bases com defesa que você não marcou. Com dois tipos marcados vêm as três:
        só de um, só do outro e as mistas dos dois."""
        if category not in DEF_CATEGORIES or not defences:
            return
        codes = {"armour": "ar", "evasion": "ev", "energy shield": "es"}
        f = {c: {"max": 0} for d, c in codes.items() if d not in defences}
        if len(defences) == 1:
            f[codes[next(iter(defences))]] = {"min": 1}
        if f:
            q["filters"]["equipment_filters"] = {"filters": f}

    def price_rare(self, item, max_mods=6):
        """Procura raros parecidos: mesma categoria, ilvl parecido e a maioria dos mesmos mods."""
        mods = [m for m in item.mods if m.kind in ("explicit", "fractured", "desecrated")]
        filters = self._stat_filters(mods[:max_mods], _local(item.category))
        if not filters:
            raise PriceError("Não consegui mapear os mods deste item para o trade")
        base_q = {"status": {"option": self.status},
                  "filters": {"type_filters": {"filters": {"rarity": {"option": "nonunique"}}}}}
        if item.category:
            base_q["filters"]["type_filters"]["filters"]["category"] = {"option": item.category}
        n = len(filters)
        # uma busca só por item (economiza o limite do trade): exige quase todos os mods
        need = n - 1 if n >= 3 else n
        base_q["stats"] = [{"type": "count", "value": {"min": need}, "filters": filters}]
        return self._price_from_search({"query": base_q, "sort": {"price": "asc"}},
                                       f"raros com {need} de {n} mods parecidos")

    def price_craft_base(self, item, good_mods=()):
        """Preço de bases parecidas: mesma base, mesma raridade (branco/mágico), ilvl igual ou maior
        e os mesmos mods procurados (se tiver)."""
        q = {"status": {"option": self.status}, "type": item.base,
             "filters": {"type_filters": {"filters": {"rarity": {"option": (item.rarity or "normal").lower()}}}}}
        misc = {}
        if item.item_level:
            misc["ilvl"] = {"min": min(int(item.item_level), 82)}
        if (item.quality or 0) >= 20:
            misc["quality"] = {"min": 20}
        if misc:
            q["filters"]["misc_filters"] = {"filters": misc}
        note = f"{item.base} {item.rarity.lower()} com ilvl ≥ {misc.get('ilvl', {}).get('min', '?')}"
        mods = [m for m, _ in good_mods]
        if mods:
            filters = self._stat_filters(mods, _local(item.category))
            if filters:
                q["stats"] = [{"type": "and", "filters": filters}]
                note += f" e os mesmos {len(filters)} mod(s) procurados"
        return self._price_from_search({"query": q, "sort": {"price": "asc"}}, note)

    def search_for_build_item(self, build_item, category, defences=None):
        """Cria a busca no trade para o item que a build pede (para a lista de compras)."""
        if build_item.unique:
            return self.price_unique(build_item.unique)
        mods = [type("M", (), {"key": m.key, "value": m.value, "kind": "explicit"})() for m in build_item.mods]
        filters = self._stat_filters(mods, _local(category), ratio=0.7)
        n_build = len(filters)
        self._add_same_defence(filters, mods, category, defences, 0.7)
        q = {"status": {"option": self.status},
             "filters": {"type_filters": {"filters": {"rarity": {"option": "nonunique"}}}}}
        if category:
            q["filters"]["type_filters"]["filters"]["category"] = {"option": category}
        if category == "jewel" and build_item.base:
            q["type"] = build_item.base
        if filters:
            need = max(1, math.ceil(n_build * 0.6))
            q["stats"] = [{"type": "count", "value": {"min": need}, "filters": filters}]
        self._only_defences(q, category, defences)
        return self._price_from_search({"query": q, "sort": {"price": "asc"}},
                                       f"itens com pelo menos {math.ceil(n_build * 0.6)} dos mods da build")

    # ------------------------------------------------------------ scan do mercado
    def scan_slot(self, build_item, category, max_price_ex=None, char_level=None, limit=20, price_currency=None,
                  resist_needs=None, defences=None, spirit_need=0, status=None, min_level=None, ammo=False,
                  min_dps=None):
        """Anúncios de compra instantânea mais baratos que têm os mods que a build pede nesse slot.

        Retorna (url_da_busca, total, [ {"item": json, "listing": json, "exalted": valor} ]).
        """
        # status: None = o padrão (compra instantânea); "available" = instantânea + venda por mensagem
        q = {"status": {"option": status or self.status}, "filters": {}}
        if build_item.unique:
            q["name"] = build_item.unique
            q["filters"]["type_filters"] = {"filters": {"rarity": {"option": "unique"}}}
        else:
            q["filters"]["type_filters"] = {"filters": {"rarity": {"option": "nonunique"}}}
            if category:
                q["filters"]["type_filters"]["filters"]["category"] = {"option": category}
            if category == "jewel" and build_item.base:
                q["type"] = build_item.base          # joia: o tipo certo (Rubi/Safira/Esmeralda) muda os mods
            import gear as gearmod
            mods = [type("M", (), {"key": m.key, "value": m.value, "kind": "explicit"})() for m in build_item.mods]
            if resist_needs:
                # resistência que já está no teto não entra na busca
                mods = [m for m in mods if not (gearmod.mod_elements(m.key) and
                                                all(resist_needs.get(e, 1) < 1 for e in gearmod.mod_elements(m.key)))]
            filters = self._stat_filters(mods, _local(category), ratio=0.6)
            must = self._must_have(mods, category)
            n_build = len(filters)
            self._add_same_defence(filters, mods, category, defences, 0.6)
            # ...e a que falta vira filtro de "resistência total" (conta qualquer mod que dê aquele elemento).
            # Armas não têm resistência: nelas isso só atrapalharia a busca.
            if not (category or "").startswith(("weapon.", "jewel")):
                for e, need in (resist_needs or {}).items():
                    if need >= 5:
                        filters.append({"id": f"pseudo.pseudo_total_{e}_resistance",
                                        "value": {"min": max(5, int(min(need, 40) * 0.6))}})
            if filters:
                # quantos acertos exigir vem só dos mods da build; resistência que falta conta como acerto extra
                base_n = n_build or 1
                need = max(1, min(base_n, 3, math.ceil(base_n * 0.5)))
                q["stats"] = [{"type": "count", "value": {"min": need}, "filters": filters}]
            # Spirit que falta (peitoral/amuleto): só itens com "+# to Spirit"
            if spirit_need and spirit_need > 0 and category in ("armour.chest", "accessory.amulet"):
                q.setdefault("stats", []).append({"type": "and", "filters": [
                    {"id": "explicit.stat_3981240776", "value": {"min": max(10, int(min(spirit_need, 60) * 0.8))}}]})
            # cinto: 2+ espaços de charm (todo cinto tem 1; serve o implícito com 2 ou o mod de +1)
            if category == "accessory.belt":
                q.setdefault("stats", []).append({"type": "count", "value": {"min": 1}, "filters": [
                    {"id": "implicit.stat_1416292992", "value": {"min": 2}},
                    {"id": "explicit.stat_554899692", "value": {"min": 1}},
                    {"id": "fractured.stat_554899692", "value": {"min": 1}}]})
            # besta que precisa disparar munição: deixa de fora as que não disparam (Trarthan Cannon)
            if ammo and category == "weapon.crossbow":
                import weapon_roles
                q.setdefault("stats", []).append({"type": "not", "filters": [{"id": weapon_roles.NO_AMMO_STAT}]})
        trade = {}
        # price_currency=None: qualquer moeda, orçamento em "equivalente Exalted";
        # senão só anúncios nessa moeda e o orçamento é contado nela
        price = {}
        if max_price_ex:
            price["max"] = max_price_ex
        if price_currency:
            price["option"] = price_currency
        if price:
            trade["price"] = price
        if trade:
            q["filters"]["trade_filters"] = {"filters": trade}
        lvl = {}
        if char_level:
            lvl["max"] = int(char_level)
        if min_level and not build_item.unique:
            lvl["min"] = int(min_level)      # único da build vale em qualquer nível
        if lvl:
            q["filters"]["req_filters"] = {"filters": {"lvl": lvl}}
        if not build_item.unique:
            self._only_defences(q, category, defences)
            return self._scan_tight(q, must, limit, min_dps if (category or "").startswith("weapon.") else None)
        return self._scan_listings(q, {"price": "asc"}, limit)

    def _must_have(self, mods, category):
        """O mod que define a peça e que a busca exige: velocidade de movimento e "+N to Level of all ... Skills".
        Em arma não: lá o dano compensa a falta do nível."""
        out = []
        for m in mods if not (category or "").startswith(("weapon.", "jewel")) else ():
            speed = m.key == "#% increased movement speed"
            if m.value and (speed or re.search(r"to level of all .*skills$", m.key)):
                sid = self.stat_id(m.key, _local(category), m.kind)
                if sid:
                    low = m.value - 5 if speed else m.value - (m.value >= 3)
                    out.append({"id": sid, "value": {"min": math.floor(low)}})
        return out

    def _scan_tight(self, q, must, limit, min_dps=None):
        """Os mais baratos de uma busca larga são sucata de 1 ex. Então exige o mod principal da peça e, enquanto
        sobrar anúncio demais, mais mods do guia; se apertou demais, completa com a busca anterior.
        min_dps: arma tem de chegar perto do dano da sua (o mod principal dela)."""
        counts = [s for s in q.get("stats") or [] if s["type"] == "count"]
        if not counts:
            return self._scan_listings(q, {"price": "asc"}, limit)
        base, few = counts[0], min(limit, 10)
        need, top = base["value"]["min"], len(base["filters"])

        def search(extra, strict):
            q2 = json.loads(json.dumps(q))
            q2["stats"][q["stats"].index(base)]["value"]["min"] = min(top, need + extra)
            if strict and must:
                q2["stats"].append({"type": "and", "filters": must})
            if strict and min_dps:
                q2["filters"].setdefault("equipment_filters", {"filters": {}})["filters"]["dps"] = {"min": int(min_dps)}
            return q2, self._post_search({"query": q2, "sort": {"price": "asc"}}, max_sleep=SCAN_MAX_WAIT)

        strict, rare = bool(must or min_dps), []
        found = [search(0, strict)]
        if strict and found[0][1].get("total", 0) < few:
            strict, rare = False, found                # quase ninguém tem o mod principal: completa sem ele
            found = [search(0, False)]
        extra = 0
        while found[-1][1].get("total", 0) >= MANY and need + extra < top and len(found) + len(rare) < 4:
            step = 2 if found[-1][1]["total"] >= TRADE_CAP and need + extra + 1 < top else 1
            found.append(search(extra + step, strict))
            if step == 2 and found[-1][1].get("total", 0) < few:
                found.insert(-1, search(extra + 1, strict))
                break
            extra += step
        found += rare
        # da mais apertada para a mais larga, até juntar os anúncios pedidos
        rows, seen, first = [], set(), None
        for q2, data in reversed(found):
            if len(rows) >= limit:
                break
            url, total, got, _ = self._listings(q2, data, limit, seen)
            if got and first is None:
                first = (url, total, q2)
            rows += [dict(r, url=url, query=q2) for r in got[:limit - len(rows)]]
        if first is None:
            first = (f"{TRADE_WEB}/{quote(self.league)}/{found[0][1].get('id')}", found[0][1].get("total", 0), found[0][0])
        return first[0], first[1], rows, first[2]

    def scan_jewels(self, weights, max_price_ex=None, limit=20, price_currency=None, status=None):
        """Joias (não únicas) com vários dos mods que mais rendem no personagem, das mais baratas em diante.
        weights: jewels.Weights. Retorna as linhas do scan_slot, cada uma com a "url" e a "query" da sua busca.

        (A busca por soma com pesos, que o PoB usa, o site só aceita com login: sem ele responde
        "Query is too complex" até com um mod só.)"""
        price = {}
        if max_price_ex:
            price["max"] = max_price_ex
        if price_currency:
            price["option"] = price_currency
        out, seen = [], set()
        for ids, need in weights.searches():
            q = {"status": {"option": status or self.status},
                 "filters": {"type_filters": {"filters": {"rarity": {"option": "nonunique"},
                                                          "category": {"option": "jewel"}}}},
                 "stats": [{"type": "count", "value": {"min": need}, "filters": [{"id": i} for i in ids]}]}
            if price:
                q["filters"]["trade_filters"] = {"filters": {"price": price}}
            # a segunda busca completa a primeira, e traz pelo menos metade
            url, _total, rows, q = self._scan_listings(q, {"price": "asc"}, max(limit - len(out), limit // 2))
            for r in rows:
                key = r["item"].get("id") or id(r)
                if key not in seen:
                    seen.add(key)
                    out.append(dict(r, url=url, query=q))
        return out

    def _scan_listings(self, q, sort, limit):
        """Faz a busca e baixa os primeiros anúncios: (url, total, linhas, consulta)."""
        return self._listings(q, self._post_search({"query": q, "sort": sort}, max_sleep=SCAN_MAX_WAIT), limit)

    def _listings(self, q, data, limit, seen=None):
        """Baixa os primeiros anúncios de uma busca já feita (seen: ids já baixados, que não repetem)."""
        qid, ids = data.get("id"), data.get("result", [])
        if seen is not None:
            ids = [i for i in ids if i not in seen][:limit]
            seen.update(ids)
        url = f"{TRADE_WEB}/{quote(self.league)}/{qid}"
        self.load_ninja()
        out = []
        for i in range(0, min(len(ids), limit), 10):
            for entry in self._fetch(ids[i:i + 10], qid, max_sleep=SCAN_MAX_WAIT):
                if not entry:
                    continue
                listing = entry.get("listing") or {}
                p = listing.get("price") or {}
                out.append({"item": entry.get("item") or {}, "listing": listing,
                            "exalted": self.to_exalted(p.get("amount", 0), p.get("currency", ""))})
        return url, data.get("total", 0), out, q

    def find_listing(self, query, item, account):
        """Procura o anúncio de novo: a busca do scan só com esse vendedor, essa base e esse nível de item.
        Devolve (link, posição na lista, total); posição None = não está mais à venda (ou mudou de preço).
        Se o trade estiver em pausa ou ocupado, devolve (link que faz essa busca no navegador, 0, 0)."""
        q = json.loads(json.dumps(query))
        f = q.setdefault("filters", {})
        f.setdefault("trade_filters", {"filters": {}})["filters"]["account"] = {"input": account}
        if item.get("baseType"):
            q["type"] = item["baseType"]
        if item.get("ilvl"):
            f.setdefault("misc_filters", {"filters": {}})["filters"]["ilvl"] = {"min": item["ilvl"], "max": item["ilvl"]}
        full = {"query": q, "sort": {"price": "asc"}}
        try:
            data = self._post_search(full, max_sleep=4, fresh=True)
        except PriceError:
            return self.web_search_url(full), 0, 0
        ids = data.get("result") or []
        pos = ids.index(item.get("id")) + 1 if item.get("id") in ids else None
        return f"{TRADE_WEB}/{quote(self.league)}/{data.get('id')}", pos, data.get("total") or len(ids)

    def resolve_weapon_category(self, base, family):
        """Espada/machado/maça podem ser de 1 ou 2 mãos: pergunta ao trade uma vez e guarda em cache."""
        options = {"sword": ("weapon.onesword", "weapon.twosword"),
                   "axe": ("weapon.oneaxe", "weapon.twoaxe"),
                   "mace": ("weapon.onemace", "weapon.twomace")}.get(family)
        if not options or not base:
            return None
        path = CACHE_DIR / "weapon_categories.json"
        known = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if base in known:
            return known[base]
        found = None
        for cat in options:
            d = self._post_search({"query": {"status": {"option": "any"}, "type": base,
                                             "filters": {"type_filters": {"filters": {"category": {"option": cat}}}}}},
                                  max_sleep=SCAN_MAX_WAIT)
            if d.get("total"):
                found = cat
                break
        if found:
            known[base] = found
            path.write_text(json.dumps(known, indent=1), encoding="utf-8")
        return found

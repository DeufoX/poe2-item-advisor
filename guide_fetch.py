"""Baixa a build pelo link do guia e grava os arquivos .build (uma etapa por arquivo).

Mobalytics: a página já traz os dados de todas as etapas; aqui eles viram arquivos iguais aos do botão
"Download Build File" do site. O site às vezes só aceita navegador (verificação do Cloudflare): aí não insistimos nem
tentamos passar por navegador. Nesse caso, e nos outros sites (Maxroll...), o programa abre a página para a pessoa,
ela clica em baixar e ele pega o arquivo (.build ou .zip) da pasta Downloads.
Antes de trocar qualquer arquivo, a versão antiga vai para cache/builds_backup_<data>.
"""
import io
import json
import os
import re
import shutil
import time
import zipfile
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import requests

import build_loader
import craft
import mod_tiers

HEADERS = {"User-Agent": "poe2-item-advisor", "Accept-Language": "en-US,en;q=0.9"}
MAX_PAGE, MAX_ZIP, MAX_BUILD = 12_000_000, 20_000_000, 2_000_000
# nível em que cada tier de gema aparece no arquivo do site (6, 10 e 12: valor do meio, não vi exemplo)
_GEM_LEVEL = {3: 6, 4: 10, 5: 14, 6: 18, 7: 22, 8: 26, 9: 31, 10: 36, 11: 41, 12: 46, 13: 52, 14: 58}
_NAME_LEN = 40                    # o site corta o nome do arquivo aqui
_SLOTS = (("helmet", "Helm1", 0), ("body", "BodyArmour1", 0), ("gloves", "Gloves1", 0), ("boots", "Boots1", 0),
          ("amulet", "Amulet1", 0), ("belt", "Belt1", 0), ("leftRing", "Ring1", 0), ("rightRing", "Ring2", 0),
          ("extraRing", "Ring3", 0), ("flask1", "Flask1", 0), ("flask2", "Flask1", 1)) \
    + tuple((f"charm{i}", "Charm1", i - 1) for i in range(1, 7))


class FetchError(Exception):
    pass


# ---------------------------------------------------------------- link
def site_of(url):
    """(site, link limpo): site = "mobalytics" / "maxroll" / "outro"; ("", "") se não for um link."""
    url = (url or "").strip().strip("<>\"'")
    if url and "://" not in url and re.match(r"^(www\.)?[\w.-]+\.\w+/", url):
        url = "https://" + url
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return "", ""
    host = p.hostname.lower().removeprefix("www.")
    clean = f"https://{host}{p.path.rstrip('/')}"
    if host == "mobalytics.gg" and re.match(r"^/poe-2/(builds/[^/]+|profile/[^/]+/builds/[^/]+)$", p.path.rstrip("/")):
        return "mobalytics", clean
    return ("maxroll" if host == "maxroll.gg" else "outro"), url


def _page(url):
    try:
        with requests.get(url, headers=HEADERS, timeout=30, stream=True) as r:
            if r.status_code == 404:
                raise FetchError("o site não achou essa build (link errado ou guia apagado)")
            if r.status_code in (401, 403, 429, 503):
                raise FetchError("o site só está aceitando navegador agora")
            if r.status_code != 200:
                raise FetchError(f"o site respondeu com erro {r.status_code}; tente de novo daqui a pouco")
            data = b""
            for chunk in r.iter_content(256 * 1024):
                data += chunk
                if len(data) > MAX_PAGE:
                    raise FetchError("página grande demais")
    except requests.RequestException:
        raise FetchError("não consegui abrir o site; confira a internet") from None
    return data.decode("utf-8", "replace")


def _document(html):
    i = html.find("__PRELOADED_STATE__")
    j = html.find("{", i)
    if i < 0 or j < 0:
        raise FetchError("o site mudou e não reconheci a página da build")
    try:
        state, _ = json.JSONDecoder().raw_decode(html[j:])
        queries = state["poe2State"]["apollo"]["graphqlV2"]["queries"]
    except (ValueError, KeyError, TypeError):
        raise FetchError("o site mudou e não reconheci a página da build") from None
    for q in queries:
        data = (q.get("state") or {}).get("data")
        for part in data if isinstance(data, list) else [data]:
            docs = (((part or {}).get("game") or {}).get("documents") or {}) if isinstance(part, dict) else {}
            for k, v in docs.items():
                doc = v.get("data") if k.startswith("userGeneratedDocumentBySlug") and isinstance(v, dict) else None
                if doc and ((doc.get("data") or {}).get("buildVariants") or {}).get("values"):
                    return doc
    raise FetchError("esse link não tem uma build com etapas")


# ---------------------------------------------------------------- tradução dos códigos do site para os do jogo
_maps = None


def _slug(name):
    return re.sub(r"[^a-z0-9]+", "-", (name or "").lower().replace("'", "").replace("’", "")).strip("-")


def _tables():
    """(gemas {slug: (id, nível)}, passivas {número: id}, ascendências {nome: id}, mods {id: [textos]},
    joias únicas {slug: nome}) dos dados do PoB."""
    global _maps
    if _maps is not None:
        return _maps
    data = mod_tiers.POB_DATA
    gems, nodes, asc, mods, uniq = {}, {}, {}, {}, {}
    iid = ""
    try:
        txt = (data / "Gems.lua").read_text(encoding="utf-8", errors="ignore")
        for b in re.finditer(r'\n\t\["[^"]+"\] = \{(.*?)\n\t\}', txt, re.S):
            n, g = re.search(r'\bname = "([^"]+)"', b[1]), re.search(r'gameId = "([^"]+)"', b[1])
            if n and g:
                t = re.search(r"Tier = (\d+)", b[1])
                gems.setdefault(_slug(n[1]), (g[1], int(t[1]) if t else 0))
        trees = [p for p in (data.parent / "TreeData").glob("*_*/tree.lua")]
        tree = max(trees, key=lambda p: [int(x) for x in re.findall(r"\d+", p.parent.name)])
        cur = None
        for ln in tree.read_text(encoding="utf-8", errors="ignore").splitlines():
            m = re.match(r"\t+skill=(\d+)", ln)
            if m:
                cur = m[1]
            m = re.match(r'\t+stringId="([^"]+)"', ln)
            if m and cur:
                nodes[cur], cur = m[1], None
            m = re.match(r'\t+internalId="([^"]+)"', ln)
            if m:
                iid = m[1]
            m = re.match(r'\t+name="([^"]+)"', ln)
            if m and ln.startswith("\t\t\t\t\tname="):
                asc.setdefault(m[1], iid)
        for ln in (data / "ModJewel.lua").read_text(encoding="utf-8", errors="ignore").splitlines():
            m = re.match(r'\t\["(\w+)"\] = \{ type = "\w+", affix = "[^"]*", (.*?), statOrder', ln)
            if m:
                mods[m[1]] = re.findall(r'"([^"]*)"', m[2])
        txt = (data / "Uniques" / "jewel.lua").read_text(encoding="utf-8", errors="ignore")
        uniq = {_slug(n): n for n in re.findall(r"\[\[\n([^\n]+)\n", txt)}
    except (OSError, ValueError):
        pass
    _maps = (gems, nodes, asc, mods, uniq)
    return _maps


def _item(raw, inv, x, y=0):
    it = (raw or {}).get("commonItem") or {}
    if not it.get("name"):
        return None
    out = {"inventory_id": inv, "slot_x": x, "slot_y": y}
    if it.get("isUnique"):
        return dict(out, unique_name=it["name"])
    lines = [d.get("description", "") for d in it.get("explicitDescriptions") or [] if d.get("description")]
    if it.get("isImported"):           # item copiado de um personagem: vale o mínimo do tier, não a rolagem dele
        by_id = {e["id"]: e.get("texts") or [] for e in mod_tiers.mods()}
        slugs = [m.get("slug") for m in (it.get("prefixes") or []) + (it.get("suffixes") or []) if m.get("slug")]
        if slugs and all(by_id.get(s) for s in slugs):
            lines = [_at(x, 0.0) for s in slugs for x in by_id[s]]
    out["additional_text"] = "\n".join([it["name"]] + [f"{i}. {t}" for i, t in enumerate(lines, 1)])
    req = (craft.all_bases().get(it["name"]) or {}).get("req") or 0
    if req > 1:
        out["level_interval"] = [req, 100]
    return out


def _stage(variant, title, doc, link):
    """O conteúdo de um arquivo .build a partir de uma etapa da página; e quantos códigos não reconheceu."""
    gems, nodes, asc, mods, uniq = _tables()
    missing = 0
    name = f"{title} - {doc['data'].get('name', '')}"[:_NAME_LEN]
    eq, slots = variant.get("equipment") or {}, []
    for hand, inv in (("mainHand", "Weapon"), ("offHand", "Offhand")):
        for i in (1, 2):                # o arquivo do jogo só tem dois conjuntos de armas
            slots.append(_item((eq.get(hand) or {}).get(f"set{i}"), f"{inv}{i}", 0))
    slots += [_item(eq.get(k), inv, x) for k, inv, x in _SLOTS]

    skills = []
    for g in (variant.get("skillGems") or {}).get("gems") or []:
        a = g.get("activeSkill") or {}
        gid = gems.get(a.get("gemSlug") or "")
        if not gid:
            missing += bool(a.get("gemSlug"))
            continue
        sk = {"id": gid[0]}
        if gid[1] in _GEM_LEVEL:
            sk["level_interval"] = [_GEM_LEVEL[gid[1]], 100]
        sup = [gems.get(s.get("gemSlug") or "") for s in g.get("subSkills") or [] if s.get("gemSlug")]
        missing += sum(1 for s in sup if not s)
        if any(sup):
            sk["support_skills"] = [{"id": s[0]} if s[1] else {"id": s[0], "level_interval": [65, 100]}
                                    for s in sup if s]        # tier 0 = suporte de linhagem
        skills.append(sk)

    tree, passives = variant.get("passiveTree") or {}, []
    for key, ws in (("mainTree", 0), ("set1Tree", 1), ("set2Tree", 2), ("ascendancyTree", 0), ("attributeNodes", 0)):
        part = tree.get(key) or {}
        for s in ([a.get("nodeSlug") or "" for a in part] if isinstance(part, list) else part.get("selectedSlugs") or []):
            pid = nodes.get(s.rsplit("-", 1)[-1])
            if pid is None:
                missing += 1
                continue
            passives.append({"id": pid, "weapon_set": ws} if ws else {"id": pid})

    jewels = []
    for i, j in enumerate(tree.get("jewels") or [], 1):
        base = " ".join(w.capitalize() for w in (j.get("jewelSlug") or "").split("-"))
        text = [t for s in (j.get("prefixSlugs") or []) + (j.get("suffixSlugs") or []) for t in mods.get(s, [])]
        node = nodes.get((j.get("nodeSlug") or "").rsplit("-", 1)[-1], "")
        out = {"inventory_id": f"Jewel{i}", "socket": node, "level_interval": [1, 100], "note": "Joia do guia",
               "source": "Mobalytics"}
        if j.get("isUnique"):
            out["unique_name"] = uniq.get(j.get("jewelSlug") or "", base)
        elif base and text:
            text = [_at(t, 0.75) for t in text]
            out["additional_text"] = "\n".join([base] + [f"{n}. {t}" for n, t in enumerate(text, 1)])
        else:
            continue
        jewels.append(out)

    tags = {t.get("groupSlug"): t.get("name") for t in (doc.get("tags") or {}).get("data") or []}
    out = {"name": name, "author": (doc.get("author") or {}).get("name", ""), "link": link,
           "ascendancy": asc.get(tags.get("ascendancy") or "", ""),
           "inventory_slots": [s for s in slots if s], "skills": skills, "passives": passives}
    if jewels:
        out["advisor_jewels"] = jewels
    return out, missing


def _at(text, k):
    """Faixa do mod -> valor no ponto k (0 = mínimo): "(8-12)% increased" -> "11% increased"."""
    def num(m):
        a, b = float(m[1]), float(m[2])
        v = a + (b - a) * k
        return str(round(v)) if a == int(a) and b == int(b) else f"{v:.1f}"
    return re.sub(r"\((-?[\d.]+)-(-?[\d.]+)\)", num, text)


def _titles(doc):
    """{id da etapa: nome} na ordem da página."""
    out = {}
    for c in doc.get("content") or []:
        for v in (c.get("data") or {}).get("childrenVariants") or []:
            if v.get("id") and v.get("title"):
                out.setdefault(v["id"], v["title"].strip())
    return out


def file_name(name):
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]', "", name).strip(" .") + ".build"


def from_mobalytics(url):
    """{nome do arquivo: conteúdo} das etapas da build, e quantos códigos não foram reconhecidos."""
    if not all(_tables()[:2]):
        raise FetchError("para montar os arquivos eu uso os dados do Path of Building (PoE2), e não achei ele no PC")
    doc = _document(_page(url))
    titles, files, missing = _titles(doc), {}, 0
    for i, v in enumerate(doc["data"]["buildVariants"]["values"], 1):
        data, miss = _stage(v, titles.get(v.get("id")) or f"Etapa {i}", doc, url)
        if data["inventory_slots"] or data["skills"]:
            files[file_name(data["name"])] = data
            missing += miss
    if not files:
        raise FetchError("essa build está sem itens e sem skills no site")
    return files, missing


# ---------------------------------------------------------------- arquivo baixado pelo navegador (outros sites)
def read_download(path):
    """{nome: conteúdo} de um .build ou de um .zip com .build dentro. Só lê JSON de build; nada é executado."""
    path, out = Path(path), {}
    try:
        if path.suffix.lower() == ".build":
            if path.stat().st_size <= MAX_BUILD:
                out[path.name] = build_loader._read_json(path)
        elif path.suffix.lower() == ".zip" and path.stat().st_size <= MAX_ZIP:
            with zipfile.ZipFile(io.BytesIO(path.read_bytes())) as z:
                for i in z.infolist():
                    if i.filename.lower().endswith(".build") and i.file_size <= MAX_BUILD and len(out) < 40:
                        out[file_name(Path(i.filename).stem)] = json.loads(z.read(i).decode("utf-8-sig"))
    except (OSError, ValueError, zipfile.BadZipFile):
        return {}
    return {n: d for n, d in out.items() if isinstance(d, dict) and (d.get("inventory_slots") or d.get("skills"))}


def wait_download(folder, since, stop=lambda: False, limit=600):
    """Espera aparecer um .build/.zip de build novo na pasta Downloads; {} se passar do tempo."""
    end, tried = time.time() + limit, {}
    while time.time() < end and not stop():
        found = {}
        for p in Path(folder).glob("*"):
            try:
                st = p.stat()
            except OSError:
                continue
            if p.suffix.lower() not in (".build", ".zip") or max(st.st_mtime, st.st_ctime) < since:
                continue
            if tried.get(p) != st.st_size:      # ainda pode estar baixando: só lê quando o tamanho parar de mudar
                tried[p] = st.st_size
                continue
            found.update(read_download(p))
        if found:
            return found
        time.sleep(1.5)
    return {}


# ---------------------------------------------------------------- gravação
def is_campaign(name):
    """Etapa de campanha (atos, leveling)?"""
    stage = name.removesuffix(".build").split(" - ")[0]
    return build_loader._stage_order(stage) < 20 or bool(re.search(r"\bto[- ]maps\b", stage, re.I))


def _files_in(folder):
    return [p for pat in ("*.build", "*/*.build", "*/*/*.build", "*/*/*/*.build") for p in Path(folder).glob(pat)]


def has_campaign(folder):
    """Alguma build da pasta tem etapa de campanha? (None = pasta sem builds)"""
    names = [p.name for p in _files_in(folder)]
    return any(is_campaign(n) for n in names) if names else None


def _merge_jewels(data, before):
    """Mantém as joias que o arquivo já tinha, a não ser que elas tenham vindo do próprio site."""
    mine = [j for j in (before or {}).get("advisor_jewels") or [] if j.get("source") != "Mobalytics"]
    return dict(data, advisor_jewels=mine) if mine else data


def install(files, folder, backup_root, skip_campaign=False):
    """Grava as etapas; devolve {"new", "changed", "same", "gone", "backup", "links"}."""
    folder = Path(folder)
    if skip_campaign and any(not is_campaign(n) for n in files):
        files = {n: d for n, d in files.items() if not is_campaign(n)}
    links = {d.get("link") for d in files.values() if d.get("link")}
    old = {}
    for p in _files_in(folder):
        try:
            d = build_loader._read_json(p)
        except Exception:
            continue
        if isinstance(d, dict) and (d.get("link") in links or p.name in files):
            old[p] = d
    backup = Path(backup_root) / f"builds_backup_{datetime.now():%Y%m%d_%H%M%S}"

    def keep(p):
        backup.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, backup / p.name)
    res = {"new": 0, "changed": 0, "same": 0, "gone": 0, "links": links}
    home = next(iter(old)).parent if old else folder       # a pessoa pode ter posto essa build numa subpasta
    home.mkdir(parents=True, exist_ok=True)
    done = set()
    for name, data in files.items():
        # mesma etapa: pelo nome do arquivo ou, se a pessoa renomeou o arquivo, pelo nome gravado dentro dele
        p = next((q for q in old if q.name == name), None) or \
            next((q for q, d in old.items() if q not in done and d.get("name") == data.get("name")
                  and q.name not in files), None) or home / name
        done.add(p)
        before = old.get(p)
        data = _merge_jewels(data, before)
        if before == data:
            res["same"] += 1
            continue
        if p.exists():
            keep(p)
        res["changed" if before is not None else "new"] += 1
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        _retry(lambda: tmp.replace(p))
    for p, d in old.items():               # etapa que saiu do guia (ou de campanha, se você não quer)
        if p not in done and d.get("link") in links:
            keep(p)
            _retry(p.unlink)
            res["gone"] += 1
    res["backup"] = backup if backup.exists() else None
    return res


def downloads_dir():
    """Pasta Downloads de verdade (ela pode ter sido movida ou estar no OneDrive)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            v, _ = winreg.QueryValueEx(k, "{374DE290-123F-4565-9164-39C4925E467B}")
        p = Path(os.path.expandvars(v))
        if p.exists():
            return p
    except OSError:
        pass
    return Path.home() / "Downloads"


def _retry(fn, secs=8):
    """O jogo lê a pasta de vez em quando e trava o arquivo por um instante."""
    end = time.time() + secs
    while True:
        try:
            return fn()
        except PermissionError:
            if time.time() > end:
                raise FetchError("um arquivo da pasta de builds está em uso; feche o planejador do jogo e tente de novo") \
                    from None
            time.sleep(0.4)

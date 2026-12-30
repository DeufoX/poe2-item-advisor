"""Imagens dos itens (a arte é do jogo e não vem com o programa): puxadas na hora e guardadas em cache/icones.

- anúncio do trade: o próprio anúncio traz o endereço da imagem;
- item equipado ou do guia: pelo nome, na página dele no poe2db.
"""
import hashlib
import io
import json
import queue
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from PIL import Image

from paths import CACHE

DIR = CACHE / "icones"
INDEX = DIR / "nomes.json"
HOSTS = ("web.poecdn.com", "cdn.poe2db.tw")
UA = {"User-Agent": "poe2-item-advisor"}
RETRY = 86400                       # nome sem imagem: tenta de novo só no dia seguinte
FOLDER = {"Weapon": ("Weapons/",), "Offhand": ("Offhand/", "Weapons/"), "Helm": ("Helmets/",),
          "BodyArmour": ("BodyArmours/",), "Gloves": ("Gloves/",), "Boots": ("Boots/",), "Ring": ("Rings/",),
          "Amulet": ("Amulets/",), "Belt": ("Belts/",), "Jewel": ("Jewels/",), "Charm": ("Charms/",)}
PREFIXES = ("Superior ", "Exceptional ", "Runeforged ", "Runemastered ", "Advanced ", "Expert ")


def pick(html, slot, unique):
    """Endereço da imagem do item na página dele: a primeira da pasta do slot (única ou base)."""
    urls = re.findall(r"https://cdn\.poe2db\.tw/image/Art/2DItems/[^\"'\s<>)]+?\.(?:webp|png)", html)
    urls = [u for u in urls if any(f in u for f in FOLDER.get(slot, ("",)))]
    kind = [u for u in urls if ("/Uniques/" in u) == bool(unique)]
    return (kind or [""])[0]


class Icons:
    def __init__(self, notify):
        """notify(): chamado (em outra thread) quando chega imagem nova."""
        self.notify = notify
        self.mem, self.asked = {}, set()
        self.q = queue.Queue()
        self.lock = threading.Lock()
        try:
            self.index = json.loads(INDEX.read_text(encoding="utf-8"))
        except Exception:
            self.index = {}
        self.started = False

    def by_url(self, url):
        """Imagem de um endereço (None enquanto não chega)."""
        if not url or urllib.parse.urlparse(url).netloc not in HOSTS or not url.startswith("https://"):
            return None
        return self._want(("url", url))

    def by_name(self, name, slot, unique=False):
        if not name:
            return None
        return self._want(("name", name, slot, bool(unique)))

    def _want(self, key):
        if key in self.mem:
            return self.mem[key]
        if key not in self.asked:
            self.asked.add(key)
            self.q.put(key)
            if not self.started:
                self.started = True
                for _ in range(3):
                    threading.Thread(target=self._work, daemon=True).start()
        return None

    def _work(self):
        while True:
            key = self.q.get()
            try:
                im = self._image(key[1]) if key[0] == "url" else self._named(*key[1:])
            except Exception:
                im = None                       # sem internet ou sem imagem: a tela usa o desenho do slot
            self.mem[key] = im
            if im is not None:
                self.notify()

    def _get(self, url, limit=4_000_000):
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
            return r.read(limit)

    def _image(self, url):
        p = DIR / (hashlib.sha1(url.encode()).hexdigest()[:20] + ".png")
        if p.exists():
            return Image.open(p).convert("RGBA")
        im = Image.open(io.BytesIO(self._get(url))).convert("RGBA")
        box = im.getbbox()
        im = im.crop(box) if box else im
        im.thumbnail((260, 380), Image.LANCZOS)
        DIR.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(f".{threading.get_ident()}.tmp")
        im.save(tmp, "PNG")
        tmp.replace(p)
        return im

    def _named(self, name, slot, unique):
        k = f"{slot}|{name}"
        got = self.index.get(k)
        if got and got.get("url"):
            return self._image(got["url"])
        if got and time.time() - got.get("t", 0) < RETRY:
            return None
        url = ""
        names = [name] + [name[len(p):] for p in PREFIXES if name.startswith(p)]
        for n in names:
            # no poe2db o endereço troca espaço por _ e tira o apóstrofo
            page = "https://poe2db.tw/us/" + urllib.parse.quote(n.replace("'", "").replace(" ", "_"))
            try:
                url = pick(self._get(page).decode("utf-8", "replace"), slot, unique)
            except urllib.error.HTTPError:
                continue
            if url:
                break
        with self.lock:
            self.index[k] = {"url": url, "t": time.time()}
            DIR.mkdir(parents=True, exist_ok=True)
            tmp = INDEX.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.index, ensure_ascii=False), encoding="utf-8")
            tmp.replace(INDEX)
        return self._image(url) if url else None

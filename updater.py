"""Atualização do programa pelos Releases do GitHub.

Fluxo: consulta o último release -> baixa o .zip -> confere tamanho e SHA-256 -> abre em <pasta>\\_update\\new ->
o .exe NOVO, rodando de lá com --apply-update, espera o programa fechar, troca exe/_internal/LEIA-ME e reabre.
Config, equipamento e cache nunca são tocados. Se algo falhar na troca, a versão antiga volta para o lugar.
"""
import ctypes
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import requests

from paths import DATA, FROZEN
from version import REPO, VERSION

API = "https://api.github.com/repos/{}/releases/latest"
PAGE = f"https://github.com/{REPO}/releases/latest"
HEADERS = {"User-Agent": "poe2-item-advisor", "Accept": "application/vnd.github+json"}
EXE = "PoE2 Item Advisor.exe"
WORK = DATA / "_update"
PARTS = ("_internal", "LEIA-ME.txt")            # além do .exe; só isto é trocado
MAX_SIZE = 300 * 1024 * 1024
_downloading = False                            # a limpeza não pode apagar um download em andamento


class UpdateError(Exception):
    pass


def parse_version(text):
    m = re.search(r"\d+(?:\.\d+)*", text or "")
    nums = [int(x) for x in m.group(0).split(".")] if m else [0]
    return tuple(nums + [0] * (4 - len(nums)))


def latest():
    """Último release: {version, url, size, sha256, notes, page}. None se ainda não há nenhum."""
    try:
        r = requests.get(API.format(REPO), headers=HEADERS, timeout=15)
    except requests.RequestException:
        raise UpdateError("não consegui falar com o GitHub (confira a internet)") from None
    if r.status_code == 404:
        return None
    if r.status_code in (403, 429):
        raise UpdateError("o GitHub pediu para esperar um pouco; tente daqui a alguns minutos")
    if r.status_code != 200:
        raise UpdateError(f"o GitHub respondeu com erro {r.status_code}")
    d = r.json()
    asset = next((a for a in d.get("assets", []) if a["name"].lower().endswith(".zip")), None)
    if not asset:
        raise UpdateError("o último release não tem o arquivo .zip do programa")
    digest = asset.get("digest") or ""
    return {"version": (re.search(r"\d+(?:\.\d+)*", d.get("tag_name", "")) or [""])[0],
            "url": asset["browser_download_url"], "size": asset.get("size") or 0,
            "sha256": digest[7:].lower() if digest.startswith("sha256:") else "",
            "notes": (d.get("body") or "").strip(), "page": d.get("html_url") or PAGE}


def is_newer(info):
    return bool(info) and parse_version(info["version"]) > parse_version(VERSION)


def download(info, progress=lambda pct: None):
    """Baixa, confere e abre o pacote. Devolve o caminho do .exe novo."""
    if not info["url"].startswith("https://github.com/"):
        raise UpdateError("endereço de download inesperado")
    if not info["sha256"]:
        raise UpdateError("o GitHub não informou o SHA-256 do pacote; baixe pela página do release")
    global _downloading
    _downloading = True
    try:
        shutil.rmtree(WORK, ignore_errors=True)
        WORK.mkdir(parents=True, exist_ok=True)
    except OSError:
        raise UpdateError(f"não consigo gravar na pasta do programa ({DATA})") from None
    zpath, h, got = WORK / "novo.zip", hashlib.sha256(), 0
    try:
        with requests.get(info["url"], headers={"User-Agent": HEADERS["User-Agent"]}, stream=True, timeout=30) as r:
            r.raise_for_status()
            with open(zpath, "wb") as f:
                for chunk in r.iter_content(256 * 1024):
                    got += len(chunk)
                    if got > MAX_SIZE:
                        raise UpdateError("arquivo grande demais")
                    f.write(chunk)
                    h.update(chunk)
                    if info["size"]:
                        progress(min(100, got * 100 // info["size"]))
    except requests.RequestException:
        raise UpdateError("o download foi interrompido; tente de novo") from None
    if h.hexdigest() != info["sha256"] or (info["size"] and got != info["size"]):
        raise UpdateError("o arquivo baixado não confere com o publicado (SHA-256 diferente); nada foi trocado")
    return extract(zpath)


def extract(zpath):
    new = WORK / "new"
    try:
        with zipfile.ZipFile(zpath) as z:
            for n in z.namelist():
                p = n.replace("\\", "/")
                if p.startswith("/") or ":" in p or ".." in p.split("/"):
                    raise UpdateError("o pacote tem caminhos inválidos")
            z.extractall(new)
    except (zipfile.BadZipFile, OSError) as e:
        raise UpdateError(f"não consegui abrir o pacote ({e})") from None
    zpath.unlink(missing_ok=True)
    exe = next((p for p in [new / EXE, *new.glob("*/" + EXE)] if p.is_file()), None)
    if not exe or not (exe.parent / "_internal").is_dir():
        raise UpdateError("o pacote não tem o programa dentro")
    return exe


def _spawn(args, cwd):
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")       # o outro .exe usa os arquivos dele
    try:
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    except Exception:
        pass
    return subprocess.Popen([str(a) for a in args], cwd=str(cwd), env=env, close_fds=True,
                            creationflags=0x00000008 | 0x00000200)       # solto deste processo


def start_apply(new_exe):
    """Abre o .exe novo para fazer a troca; quem chama fecha o programa em seguida."""
    if not FROZEN:
        raise UpdateError("a troca só funciona no .exe")
    return _spawn([new_exe, "--apply-update", DATA, os.getpid(), Path(sys.executable).name], new_exe.parent)


def _wait_exit(pid, secs=60):
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    h = k.OpenProcess(0x00100000, False, int(pid))                    # SYNCHRONIZE
    if h:
        done = k.WaitForSingleObject(ctypes.c_void_p(h), int(secs * 1000)) == 0
        k.CloseHandle(ctypes.c_void_p(h))
        return done
    return True


def _retry(fn, secs=30):
    """O antivírus ou o processo do PoB podem segurar um arquivo por alguns segundos."""
    end = time.time() + secs
    while True:
        try:
            return fn()
        except OSError:
            if time.time() > end:
                raise
            time.sleep(0.5)


def swap(src, dest, exe_name, secs=30):
    """Troca exe, _internal e LEIA-ME em dest pelos de src. Falhou no meio: desfaz e repassa o erro."""
    old = dest / "_update" / "old"
    shutil.rmtree(old, ignore_errors=True)
    old.mkdir(parents=True, exist_ok=True)
    pairs = [(EXE, exe_name)] + [(n, n) for n in PARTS if (src / n).exists()]
    moved, copied = [], []
    try:
        for _, name in pairs:
            if (dest / name).exists():
                _retry(lambda name=name: os.replace(dest / name, old / name), secs)
                moved.append(name)
        for a, name in pairs:
            copied.append(name)
            if (src / a).is_dir():
                shutil.copytree(src / a, dest / name)
            else:
                shutil.copy2(src / a, dest / name)
    except Exception:
        for name in copied:
            p = dest / name
            shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)
        for name in moved:
            _retry(lambda name=name: os.replace(old / name, dest / name), secs)
        raise


def apply_main(argv):
    """Roda no .exe novo, dentro de <pasta>\\_update\\new: argv = [pasta do programa, pid, nome do .exe]."""
    dest, pid, exe_name = Path(argv[0]), int(argv[1]), Path(argv[2]).name
    src = Path(sys.executable).resolve().parent
    log = dest / "cache" / "atualizacao.txt"
    try:
        if not (dest / exe_name).is_file() or not (dest / "_internal").is_dir():
            raise UpdateError("a pasta do programa não foi encontrada")
        if not _wait_exit(pid):
            raise UpdateError("o programa antigo não fechou")
        swap(src, dest, exe_name)
        msg = f"atualizado para {VERSION}"
    except Exception as e:
        msg = f"falhou: {type(e).__name__}: {e}"
        ctypes.windll.user32.MessageBoxW(
            None, "Não consegui trocar a versão; o programa continua na anterior.\n\n" + str(e)
            + "\n\nFeche tudo do PoE2 Item Advisor e tente de novo.", "PoE2 Item Advisor", 0x30)
    try:
        log.parent.mkdir(exist_ok=True)
        with open(log, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%d/%m/%Y %H:%M:%S')} {msg}\n")
    except OSError:
        pass
    if (dest / exe_name).is_file():
        _spawn([dest / exe_name], dest)


def cleanup():
    """Apaga o que sobrou da última atualização (o .exe que fez a troca pode demorar a fechar)."""
    for _ in range(20):
        if _downloading or not WORK.exists():
            return
        shutil.rmtree(WORK, ignore_errors=True)
        time.sleep(1)

"""Pastas do programa.

DATA: onde o programa grava (config, cache, equipamento). Rodando o .exe, é a pasta do .exe.
RES:  arquivos que vêm junto com o programa (ícone, arquivo do PoB). No .exe, ficam dentro do pacote.
"""
import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
if FROZEN:
    DATA = Path(sys.executable).resolve().parent
    RES = Path(getattr(sys, "_MEIPASS", DATA))
else:
    DATA = RES = Path(__file__).resolve().parent
CACHE = DATA / "cache"


def documents() -> Path:
    """A pasta Documentos de verdade. Com o OneDrive fazendo backup, ela vira ...\\OneDrive\\Documentos,
    e é lá que o jogo e o PoB gravam: ~\\Documents nem existe ou fica vazia."""
    try:
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD), ("d3", wintypes.WORD),
                        ("d4", ctypes.c_ubyte * 8)]
        # FOLDERID_Documents {FDD39AD0-238F-46AF-ADB4-6C85480369C7}
        fid = GUID(0xFDD39AD0, 0x238F, 0x46AF, (ctypes.c_ubyte * 8)(0xAD, 0xB4, 0x6C, 0x85, 0x48, 0x03, 0x69, 0xC7))
        out = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(fid), 0, None, ctypes.byref(out)) == 0:
            p = Path(out.value)
            ctypes.windll.ole32.CoTaskMemFree(out)
            if p.exists():
                return p
    except Exception:
        pass
    return Path.home() / "Documents"


DOCUMENTS = documents()

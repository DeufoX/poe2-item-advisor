"""OCR com o leitor de texto embutido no Windows (Windows.Media.Ocr). Só lê a tela, não manda nada pro jogo."""
import asyncio
import threading
from dataclasses import dataclass

from PIL import Image, ImageGrab, ImageOps

try:
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.graphics.imaging import SoftwareBitmap, BitmapPixelFormat, BitmapAlphaMode
    from winrt.windows.storage.streams import DataWriter
    from winrt.windows.globalization import Language
    AVAILABLE = True
except Exception:  # pragma: no cover
    AVAILABLE = False


@dataclass
class Line:
    text: str
    x: float
    y: float
    w: float
    h: float

    @property
    def cx(self):
        return self.x + self.w / 2

    @property
    def cy(self):
        return self.y + self.h / 2


_engine = None
_busy = threading.Lock()         # o leitor do Windows faz uma leitura por vez; a segunda espera


def _get_engine():
    global _engine
    if _engine is None:
        for tag in ("en-US", "en-GB"):
            try:
                if OcrEngine.is_language_supported(Language(tag)):
                    _engine = OcrEngine.try_create_from_language(Language(tag))
                    break
            except Exception:
                pass
        if _engine is None:
            _engine = OcrEngine.try_create_from_user_profile_languages()
    return _engine


async def _recognize(img: Image.Image):
    img = img.convert("RGBA")
    w, h = img.size
    r, g, b, a = img.split()
    data = Image.merge("RGBA", (b, g, r, a)).tobytes()  # BGRA
    writer = DataWriter()
    writer.write_bytes(data)
    buf = writer.detach_buffer()
    bmp = SoftwareBitmap.create_copy_from_buffer(buf, BitmapPixelFormat.BGRA8, w, h, BitmapAlphaMode.PREMULTIPLIED)
    return await _get_engine().recognize_async(bmp)


def read_lines(img: Image.Image, scale: float = 2.0):
    """Lê o texto da imagem. Retorna linhas com posição em coordenadas da imagem original."""
    if not AVAILABLE:
        raise RuntimeError("OCR do Windows indisponível")
    if img.width < 2 or img.height < 2:
        return []
    # o OCR do Windows aceita no máximo 10000 px de lado (monitor ultrawide 5120 x 2 passaria disso)
    limit = (getattr(OcrEngine, "max_image_dimension", 10000) or 10000) - 16
    scale = min(scale, limit / max(img.width, img.height))
    big = img
    if scale != 1:
        big = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)
    # texto claro em fundo escuro: inverter e aumentar contraste ajuda o OCR
    big = ImageOps.autocontrast(ImageOps.invert(big.convert("RGB")))
    with _busy:
        res = asyncio.run(_recognize(big))
    out = []
    for line in res.lines:
        words = list(line.words)
        if not words:
            continue
        xs = [wd.bounding_rect.x for wd in words]
        ys = [wd.bounding_rect.y for wd in words]
        x2 = [wd.bounding_rect.x + wd.bounding_rect.width for wd in words]
        y2 = [wd.bounding_rect.y + wd.bounding_rect.height for wd in words]
        out.append(Line(text=line.text, x=min(xs) / scale, y=min(ys) / scale,
                        w=(max(x2) - min(xs)) / scale, h=(max(y2) - min(ys)) / scale))
    return out


def grab_screen(box=None):
    """Print do monitor inteiro (box = os cantos dele); sem box, o principal."""
    return ImageGrab.grab(bbox=box, all_screens=True) if box else ImageGrab.grab(all_screens=False)


@dataclass
class Word:
    text: str
    x: float
    y: float
    w: float
    h: float
    line: int          # índice da linha do OCR

    @property
    def cx(self):
        return self.x + self.w / 2

    @property
    def cy(self):
        return self.y + self.h / 2


def read_words(img: Image.Image, scale: float = 2.5, invert: bool = True):
    """Como read_lines, mas devolve cada palavra com a posição (para achar e clicar em botões)."""
    if not AVAILABLE:
        raise RuntimeError("OCR do Windows indisponível")
    if img.width < 2 or img.height < 2:
        return []      # janela minimizada/abrindo: nada para ler ainda
    limit = (getattr(OcrEngine, "max_image_dimension", 10000) or 10000) - 16
    scale = min(scale, limit / max(img.width, img.height))
    big = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS) if scale != 1 else img
    big = big.convert("RGB")
    if invert:
        big = ImageOps.autocontrast(ImageOps.invert(big))
    with _busy:
        res = asyncio.run(_recognize(big))
    out = []
    for li, line in enumerate(res.lines):
        for wd in line.words:
            r = wd.bounding_rect
            out.append(Word(text=wd.text, x=r.x / scale, y=r.y / scale, w=r.width / scale, h=r.height / scale,
                            line=li))
    return out

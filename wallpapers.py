"""Coleção de fundos do Pingo e integração com a personalização do Windows."""

import ctypes
from ctypes import wintypes
from pathlib import Path
import uuid
import winreg

from PySide6.QtCore import QIODevice, QRectF, QSaveFile, QSize, Qt
from PySide6.QtGui import QColor, QImage, QImageReader, QPainter


COLLECTION = {
    "abstract background.jpg": "Abstrato",
    "apple shining.png": "Brilho",
    "daylight-landscape.jpg": "Luz do dia",
    "dramatic-scenery.jpg": "Paisagem dramática",
    "lion-green.jpg": "Leão",
    "mont-blanc-massif.jpg": "Mont Blanc",
    "moon.jpg": "Lua",
    "snow mountains.jpg": "Montanhas nevadas",
    "starry-sky-green.jpg": "Céu estrelado",
}
COLLECTION_DIR = Path(__file__).resolve().parent / "assets" / "wallpapers"
POSITIONS = {"Centralizar": 0, "Esticar": 2, "Ajustar": 3, "Preencher": 4}
DEFAULT_POSITION = POSITIONS["Ajustar"]
DEFAULT_BACKGROUND = "#202124"


def read_wallpaper(path, limit=None):
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    if limit is not None and max(size.width(), size.height()) > limit:
        reader.setScaledSize(size.scaled(limit, limit, Qt.KeepAspectRatio))
    image = reader.read()
    if image.isNull():
        return image, QSize()
    if not size.isValid():
        size = image.size()
    elif (size.width() > size.height()) != (image.width() > image.height()):
        size.transpose()
    return image, size


def read_wallpaper_preview(path, limit):
    if path.parent == COLLECTION_DIR:
        cached = COLLECTION_DIR / "previews" / f"{path.name}.jpg"
        if cached.is_file():
            size = QImageReader(str(path)).size()
            image, _ = read_wallpaper(cached, limit)
            if size.isValid() and not image.isNull():
                return image, size
    return read_wallpaper(path, limit)


def render_wallpaper(image, image_size, monitor_size, output_size, position,
                     zoom=100, horizontal=0, vertical=0, background=DEFAULT_BACKGROUND):
    canvas = QImage(output_size, QImage.Format_RGB32)
    canvas.fill(QColor(background))
    if position == POSITIONS["Esticar"]:
        size = monitor_size
    elif position == POSITIONS["Centralizar"]:
        size = image_size
    else:
        mode = Qt.KeepAspectRatioByExpanding if position == POSITIONS["Preencher"] else Qt.KeepAspectRatio
        size = image_size.scaled(monitor_size, mode)
    width = size.width() * canvas.width() / monitor_size.width() * zoom / 100
    height = size.height() * canvas.height() / monitor_size.height() * zoom / 100
    left = (canvas.width() - width) / 2 + horizontal * canvas.width() / 200
    top = (canvas.height() - height) / 2 + vertical * canvas.height() / 200
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    painter.drawImage(QRectF(left, top, width, height), image)
    painter.end()
    return canvas


def wallpaper_preview(image, image_size, monitor_size, position, **framing):
    return render_wallpaper(image, image_size, monitor_size,
                            monitor_size.scaled(348, 196, Qt.KeepAspectRatio), position, **framing)


def wallpaper_is_managed():
    policies = (
        (r"Software\Microsoft\Windows\CurrentVersion\Policies\ActiveDesktop", "NoChangingWallPaper"),
        (r"Software\Microsoft\Windows\CurrentVersion\Policies\System", "Wallpaper"),
        (r"Software\Microsoft\Windows\CurrentVersion\PersonalizationCSP", "DesktopImagePath"),
    )
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for subkey, name in policies:
            try:
                with winreg.OpenKey(hive, subkey) as key:
                    value, _ = winreg.QueryValueEx(key, name)
            except FileNotFoundError:
                continue
            except PermissionError:
                return True
            if value:
                return True
    return False


def current_wallpaper():
    system_parameters = ctypes.windll.user32.SystemParametersInfoW
    buffer = ctypes.create_unicode_buffer(260)
    if system_parameters(0x0073, len(buffer), buffer, 0) and buffer.value:
        return Path(buffer.value)


def set_wallpaper(path: Path, position):
    if wallpaper_is_managed():
        raise PermissionError("O fundo da área de trabalho é gerenciado pela organização.")
    ole = ctypes.windll.ole32
    pointer = ctypes.c_void_p()
    initialized = ole.CoInitializeEx(None, 2)
    if initialized < 0 and initialized != -2147417850:  # RPC_E_CHANGED_MODE
        raise OSError("O serviço de personalização do Windows está indisponível.")
    try:
        desktop = ctypes.create_string_buffer(uuid.UUID("C2CF3110-460E-4FC1-B9D0-8A1C0C9CC4BD").bytes_le)
        interface = ctypes.create_string_buffer(uuid.UUID("B92B56A9-8B55-4E14-9A89-0199BBB6F93B").bytes_le)
        if ole.CoCreateInstance(desktop, None, 4, interface, ctypes.byref(pointer)) < 0:
            raise OSError("O serviço de personalização do Windows está indisponível.")
        methods = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        release = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(methods[2])
        try:
            set_image = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.LPCWSTR,
                                          wintypes.LPCWSTR)(methods[3])
            set_position = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_int)(methods[10])
            get_position = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p,
                                              ctypes.POINTER(ctypes.c_int))(methods[11])
            previous = ctypes.c_int()
            can_restore = get_position(pointer, ctypes.byref(previous)) >= 0
            if set_position(pointer, position) < 0:
                raise OSError("O Windows não aceitou o enquadramento.")
            if set_image(pointer, None, str(path)) < 0:
                if can_restore:
                    set_position(pointer, previous.value)
                raise OSError("O Windows não aceitou o papel de parede.")
        finally:
            release(pointer)
    finally:
        if initialized >= 0:
            ole.CoUninitialize()


def apply_wallpaper(directory: Path, image: QImage, position=DEFAULT_POSITION):
    if wallpaper_is_managed():
        raise PermissionError("O fundo da área de trabalho é gerenciado pela organização.")
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"foto-{uuid.uuid4().hex}.png"
    output = QSaveFile(str(path))
    if not output.open(QIODevice.WriteOnly):
        raise OSError(output.errorString())
    if not image.save(output, "PNG"):
        output.cancelWriting()
        raise OSError("Não foi possível gravar a imagem do papel de parede.")
    if not output.commit():
        raise OSError(output.errorString())
    set_wallpaper(path, position)
    return path

"""Coleção de fundos do Pingo e integração com a personalização do Windows."""

import ctypes
from ctypes import wintypes
from pathlib import Path
import uuid
import winreg

from PySide6.QtCore import QIODevice, QRectF, QSaveFile, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QRadialGradient


COLLECTION = {
    "mare": ("Maré", ("#092038", "#173e56", "#105176", "#46a4a2", "#a3dfd3")),
    "crepusculo": ("Crepúsculo", ("#1c1534", "#442b58", "#69405b", "#c77176", "#fac591")),
    "neblina": ("Neblina", ("#bacbd5", "#ebebec", "#7d9da7", "#b9cfd0", "#f8ead7")),
}
POSITIONS = {"Centralizar": 0, "Esticar": 2, "Ajustar": 3, "Preencher": 4}
DEFAULT_POSITION = POSITIONS["Ajustar"]


def wallpaper_preview(image, image_size, monitor_size, position):
    preview_size = monitor_size.scaled(348, 196, Qt.KeepAspectRatio)
    preview = QImage(preview_size, QImage.Format_RGB32)
    preview.fill(QColor("#202124"))
    if position == POSITIONS["Esticar"]:
        size = monitor_size
    elif position == POSITIONS["Centralizar"]:
        size = image_size
    else:
        mode = Qt.KeepAspectRatioByExpanding if position == POSITIONS["Preencher"] else Qt.KeepAspectRatio
        size = image_size.scaled(monitor_size, mode)
    width = size.width() * preview.width() / monitor_size.width()
    height = size.height() * preview.height() / monitor_size.height()
    painter = QPainter(preview)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    painter.drawImage(QRectF((preview.width() - width) / 2, (preview.height() - height) / 2,
                             width, height), image)
    painter.end()
    return preview


def collection_image(key, width=3840, height=2160):
    _, (sky_top, sky_bottom, ridge_dark, ridge_light, glow) = COLLECTION[key]
    image = QImage(width, height, QImage.Format_RGB32)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.scale(width / 1600, height / 900)
    sky = QLinearGradient(0, 0, 820, 900)
    sky.setColorAt(0, QColor(sky_top))
    sky.setColorAt(1, QColor(sky_bottom))
    painter.fillRect(QRectF(0, 0, 1600, 900), sky)
    halo = QRadialGradient(1120, 285, 640)
    halo_color = QColor(glow)
    halo_color.setAlpha(148)
    halo.setColorAt(0, halo_color)
    halo_color.setAlpha(0)
    halo.setColorAt(1, halo_color)
    painter.fillRect(QRectF(0, 0, 1600, 900), halo)

    for offset, strength in ((0, 0.37), (118, 0.64), (243, 1.0)):
        ridge = QPainterPath()
        ridge.moveTo(-30, 481 + offset)
        ridge.cubicTo(275, 437 + offset, 408, 690 + offset, 733, 571 + offset)
        ridge.cubicTo(1029, 465 + offset, 1224, 225 + offset, 1630, 376 + offset)
        ridge.lineTo(1630, 930)
        ridge.lineTo(-30, 930)
        ridge.closeSubpath()
        gradient = QLinearGradient(390, 835, 1270, 385 + offset / 2)
        gradient.setColorAt(0, QColor(ridge_dark))
        gradient.setColorAt(1, QColor(ridge_light))
        painter.setOpacity(strength)
        painter.fillPath(ridge, gradient)
    painter.end()
    return image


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


def apply_wallpaper(directory: Path, image: QImage, collection_key=None, position=DEFAULT_POSITION):
    if wallpaper_is_managed():
        raise PermissionError("O fundo da área de trabalho é gerenciado pela organização.")
    directory.mkdir(parents=True, exist_ok=True)
    name = collection_key or f"foto-{uuid.uuid4().hex}"
    path = directory / f"{name}.bmp"
    output = QSaveFile(str(path))
    if not output.open(QIODevice.WriteOnly):
        raise OSError(output.errorString())
    if not image.save(output, "BMP"):
        output.cancelWriting()
        raise OSError("Não foi possível gravar a imagem do papel de parede.")
    if not output.commit():
        raise OSError(output.errorString())
    set_wallpaper(path, position)
    return path

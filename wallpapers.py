"""Coleção de fundos do Pingo e integração com a personalização do Windows."""

import ctypes
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path
import uuid
import threading
import winreg

from PySide6.QtCore import QObject, QIODevice, QRectF, QSaveFile, QSize, Qt, QTimer, Signal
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


@contextmanager
def desktop_wallpaper():
    ole = ctypes.windll.ole32
    pointer = ctypes.c_void_p()
    initialized = ole.CoInitializeEx(None, 2)
    if initialized < 0 and initialized != -2147417850:
        raise OSError("O serviço de personalização do Windows está indisponível.")
    try:
        desktop = ctypes.create_string_buffer(uuid.UUID("C2CF3110-460E-4FC1-B9D0-8A1C0C9CC4BD").bytes_le)
        interface = ctypes.create_string_buffer(uuid.UUID("B92B56A9-8B55-4E14-9A89-0199BBB6F93B").bytes_le)
        if ole.CoCreateInstance(desktop, None, 4, interface, ctypes.byref(pointer)) < 0:
            raise OSError("O serviço de personalização do Windows está indisponível.")
        methods = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents

        def call(index, *types):
            method = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(methods[index])
            return lambda *args: method(pointer, *args)

        try:
            yield call
        finally:
            call(2)()
    finally:
        if initialized >= 0:
            ole.CoUninitialize()


class MonitorInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT), ("work", wintypes.RECT),
                ("flags", wintypes.DWORD), ("device", wintypes.WCHAR * 32)]


def connected_monitors(call):
    """Return the Windows wallpaper ID, display name and physical size of each active monitor."""
    count = ctypes.c_uint()
    if call(6, ctypes.POINTER(ctypes.c_uint))(ctypes.byref(count)) < 0:
        raise OSError("Não foi possível consultar os monitores.")
    get_id = call(5, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p))
    get_rect = call(7, wintypes.LPCWSTR, ctypes.POINTER(wintypes.RECT))
    user = ctypes.WinDLL("user32")
    user.MonitorFromRect.argtypes = (ctypes.POINTER(wintypes.RECT), wintypes.DWORD)
    user.MonitorFromRect.restype = wintypes.HANDLE
    user.GetMonitorInfoW.argtypes = (wintypes.HANDLE, ctypes.c_void_p)
    monitors = []
    for index in range(count.value):
        pointer = ctypes.c_void_p()
        if get_id(index, ctypes.byref(pointer)) < 0 or not pointer:
            continue
        try:
            identifier = ctypes.wstring_at(pointer)
        finally:
            ctypes.windll.ole32.CoTaskMemFree(pointer)
        rect = wintypes.RECT()
        if get_rect(identifier, ctypes.byref(rect)) != 0:
            continue
        handle = user.MonitorFromRect(ctypes.byref(rect), 0)
        info = MonitorInfo(size=ctypes.sizeof(MonitorInfo))
        if handle and user.GetMonitorInfoW(handle, ctypes.byref(info)):
            monitors.append((identifier, info.device, QSize(rect.right - rect.left, rect.bottom - rect.top)))
    return monitors


def wallpaper_for_monitor(display):
    if not display:
        return current_wallpaper()
    with desktop_wallpaper() as call:
        for identifier, name, _ in connected_monitors(call):
            if name.casefold() == display.casefold():
                path = read_native_wallpaper(call, identifier)
                return Path(path) if path else None
    return None


def wallpaper_record_active(record, target):
    if any(record.get(key, default) != default for key, default in
           (("zoom", 100), ("horizontal", 0), ("vertical", 0))):
        return False
    images = record.get("images")
    if not images:
        saved = record.get("path")
        current = wallpaper_for_monitor(target)
        return bool(saved and current and Path(saved) == current)
    with desktop_wallpaper() as call:
        monitors = [identifier for identifier, name, _ in connected_monitors(call)
                    if not target or name.casefold() == target.casefold()]
        return bool(monitors) and all(
            identifier in images and Path(read_native_wallpaper(call, identifier)) == Path(images[identifier])
            for identifier in monitors)


def read_native_wallpaper(call, identifier):
    value = ctypes.c_void_p()
    result = call(4, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p))(identifier, ctypes.byref(value))
    if not value:
        return ""
    try:
        return ctypes.wstring_at(value) if result >= 0 else ""
    finally:
        ctypes.windll.ole32.CoTaskMemFree(value)


def set_native_images(call, images, position=None):
    previous = ctypes.c_int()
    can_restore = call(11, ctypes.POINTER(ctypes.c_int))(ctypes.byref(previous)) >= 0
    set_position = call(10, ctypes.c_int)
    set_image = call(3, wintypes.LPCWSTR, wintypes.LPCWSTR)
    if position is None and can_restore and previous.value == 5:
        raise OSError("O Windows está usando um fundo panorâmico. Selecione Todos os monitores primeiro.")
    before = {identifier: read_native_wallpaper(call, identifier) for identifier in images if identifier}
    if position is not None and set_position(position) < 0:
        raise OSError("O Windows não aceitou o enquadramento.")
    changed = []
    for identifier, path in images.items():
        if set_image(identifier, str(path)) < 0:
            for monitor in changed:
                if before.get(monitor):
                    set_image(monitor, before[monitor])
            if position is not None and can_restore:
                set_position(previous.value)
            raise OSError("O Windows não aceitou o papel de parede.")
        changed.append(identifier)


def set_wallpaper(path: Path, position):
    if wallpaper_is_managed():
        raise PermissionError("O fundo da área de trabalho é gerenciado pela organização.")
    with desktop_wallpaper() as call:
        set_native_images(call, {None: path}, position)


def write_wallpaper(directory, image):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"foto-{uuid.uuid4().hex}.jpg"
    output = QSaveFile(str(path))
    if not output.open(QIODevice.WriteOnly):
        raise OSError(output.errorString())
    if not image.save(output, "JPEG", 95):
        output.cancelWriting()
        raise OSError("Não foi possível gravar a imagem do papel de parede.")
    if not output.commit():
        raise OSError(output.errorString())
    return path


def render_for_displays(directory, source, display, position, framing):
    """Precompose each image at its monitor resolution so the global Windows mode
    does not need to change when applying to a single display."""
    if wallpaper_is_managed():
        raise PermissionError("O fundo da área de trabalho é gerenciado pela organização.")
    rendered = {}
    applying = False
    try:
        with desktop_wallpaper() as call:
            monitors = [(identifier, size) for identifier, name, size in connected_monitors(call)
                        if not display or name.casefold() == display.casefold()]
            if not monitors:
                raise OSError("O monitor selecionado não está disponível.")
            image, size = read_wallpaper(source, max(max(m.width(), m.height()) for _, m in monitors) * 2)
            if image.isNull():
                raise OSError("Não foi possível abrir a imagem escolhida.")
            by_size = {}
            for identifier, resolution in monitors:
                key = resolution.width(), resolution.height()
                if key not in by_size:
                    output = render_wallpaper(image, size, resolution, resolution, position, **framing)
                    by_size[key] = write_wallpaper(directory, output)
                rendered[identifier] = by_size[key]
            applying = True
            set_native_images(call, rendered, POSITIONS["Esticar"] if not display else None)
    except (OSError, ValueError):
        # Once Windows has seen a path, keep it if an update or rollback failed.
        if not applying:
            for path in set(rendered.values()):
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
        raise
    return {identifier: str(path) for identifier, path in rendered.items()}


def restore_display_wallpapers(records):
    if wallpaper_is_managed():
        return
    with desktop_wallpaper() as call:
        active = {identifier for identifier, _, _ in connected_monitors(call)}
        images = {}
        for record in records:
            images.update({identifier: path for identifier, path in record.get("images", {}).items()
                           if identifier in active and Path(path).is_file()})
        if images:
            set_native_images(call, images, POSITIONS["Esticar"] if records[0].get("all_displays") else None)


class WallpaperManager(QObject):
    applied = Signal(object, object, str)
    preview_ready = Signal(object, object, object, object)
    completed = Signal(object, object, str)

    intervals = {
        "30min": 30 * 60 * 1000,
        "hour": 60 * 60 * 1000,
        "theme": 10000,
    }

    def __init__(self, group, directory):
        super().__init__()
        self.group = group
        self.directory = directory
        self.pending = {}
        self.busy = False
        self.last_theme = None
        self.rotation = QTimer(self, timeout=self.rotate)
        self.completed.connect(self.finish, Qt.QueuedConnection)
        self.configure_rotation()

    @property
    def records(self):
        return self.group.cfg.get("wallpaper_targets", {})

    def preference(self, target):
        return self.records.get(target) or self.records.get("") or self.group.cfg.get("wallpaper", {})

    def load_preview(self, token, source):
        def read():
            image, size = read_wallpaper_preview(source, 900)
            self.preview_ready.emit(token, source, image, size)

        threading.Thread(target=read, daemon=True).start()

    def request(self, token, source, target, position, framing):
        if not target:
            self.pending.clear()
        self.pending.pop(target, None)
        self.pending[target] = (token, Path(source), target, position, dict(framing))
        self.start_next()

    def start_next(self):
        if self.busy or not self.pending:
            return
        target = next(iter(self.pending))
        request = self.pending.pop(target)
        self.busy = True

        def apply():
            _, source, target, position, framing = request
            try:
                images = render_for_displays(self.directory, source, target, position, framing)
            except (OSError, ValueError) as error:
                self.completed.emit(request, None, str(error))
            else:
                self.completed.emit(request, {
                    "source": str(source), "framing_position": position,
                    "images": images, "all_displays": not target, **framing,
                }, "")

        threading.Thread(target=apply, daemon=True).start()

    def finish(self, request, record, error):
        self.busy = False
        if request is not None:
            token, _, target, _, _ = request
            if record is not None:
                older = self.records
                records = {**older, target: record} if target else {"": record}
                self.group.cfg["wallpaper_targets"] = records
                self.group.save()
                old_paths = {path for entry in older.values() for path in entry.get("images", {}).values()}
                active = {path for entry in records.values() for path in entry.get("images", {}).values()}
                for name in old_paths - active:
                    path = Path(name)
                    if path.parent == self.directory and path.name.startswith("foto-"):
                        try:
                            path.unlink(missing_ok=True)
                        except OSError:
                            pass
            self.applied.emit(token, record, error)
        self.start_next()

    def set_rotation(self, *, enabled=None, mode=None):
        settings = self.group.cfg.setdefault("wallpaper_rotation", {})
        if enabled is not None:
            settings["enabled"] = enabled
        if mode is not None:
            settings["mode"] = mode
        self.group.save()
        self.configure_rotation()
        if settings.get("enabled") and settings.get("mode") == "theme":
            self.last_theme = None
            self.rotate()

    def configure_rotation(self):
        settings = self.group.cfg.get("wallpaper_rotation", {})
        interval = self.intervals.get(settings.get("mode", "30min"))
        if settings.get("enabled") and interval is not None:
            self.rotation.start(interval)
        else:
            self.rotation.stop()

    def rotate(self):
        settings = self.group.cfg.get("wallpaper_rotation", {})
        if not settings.get("enabled"):
            return
        preference = self.preference("") or {}
        if settings.get("mode") == "theme":
            lead = self.group.leader
            theme = lead.resolve_theme() if lead is not None else "dark"
            if theme == self.last_theme:
                return
            self.last_theme = theme
            source = COLLECTION_DIR / ("daylight-landscape.jpg" if theme == "light" else "moon.jpg")
        else:
            choices = [COLLECTION_DIR / name for name in COLLECTION if (COLLECTION_DIR / name).is_file()]
            if not choices:
                return
            previous = Path(preference.get("source", ""))
            next_index = choices.index(previous) + 1 if previous in choices else 0
            source = choices[next_index % len(choices)]
        framing = dict(zoom=100, horizontal=0, vertical=0, background=preference.get("background", DEFAULT_BACKGROUND))
        self.request(None, source, "", POSITIONS["Preencher"], framing)

    def startup(self):
        rotation = self.group.cfg.get("wallpaper_rotation", {})
        if rotation.get("enabled") and rotation.get("mode") in ("startup", "theme"):
            self.rotate()
            return
        records = list(self.records.values())
        legacy = self.group.cfg.get("wallpaper") or {}
        if (not records and not legacy) or self.busy:
            return
        self.busy = True

        def restore():
            try:
                if records:
                    restore_display_wallpapers(records)
                elif (isinstance(legacy.get("path"), str) and Path(legacy["path"]).is_file()
                      and legacy.get("position") in POSITIONS.values()):
                    set_wallpaper(Path(legacy["path"]), legacy["position"])
            except OSError as error:
                self.completed.emit(None, None, str(error))
            else:
                self.completed.emit(None, None, "")

        threading.Thread(target=restore, daemon=True).start()

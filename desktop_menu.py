"""Windows desktop hit testing and shell actions for the Pingo context menu."""
import ctypes as C
from ctypes import wintypes as W
from contextlib import ExitStack, contextmanager
from pathlib import Path
import threading
import traceback
import uuid

from PySide6.QtCore import QObject, Qt, Signal

user = C.WinDLL("user32", use_last_error=True)
kernel = C.WinDLL("kernel32", use_last_error=True)
shell = C.WinDLL("shell32")
ole = C.OleDLL("ole32")
HOOK = C.WINFUNCTYPE(W.LPARAM, C.c_int, W.WPARAM, W.LPARAM)
UINT_PTR = C.c_size_t


def report_failure(where: str, error: BaseException) -> None:
    """Substituído pelo Pingo Dock (log_failure); sozinho, escreve no stderr."""
    traceback.print_exception(error)


def bind(library, name, result, *args):
    function = getattr(library, name)
    function.restype, function.argtypes = result, args
    return function


for api, result, args in (
    ("SetWindowsHookExW", W.HANDLE, (C.c_int, HOOK, W.HINSTANCE, W.DWORD)),
    ("CallNextHookEx", W.LPARAM, (W.HANDLE, C.c_int, W.WPARAM, W.LPARAM)),
    ("UnhookWindowsHookEx", W.BOOL, (W.HANDLE,)),
    ("WindowFromPoint", W.HWND, (W.POINT,)),
    ("GetShellWindow", W.HWND, ()),
    ("GetParent", W.HWND, (W.HWND,)),
    ("FindWindowExW", W.HWND, (W.HWND, W.HWND, W.LPCWSTR, W.LPCWSTR)),
    ("GetClassNameW", C.c_int, (W.HWND, W.LPWSTR, C.c_int)),
    ("GetWindowThreadProcessId", W.DWORD, (W.HWND, C.POINTER(W.DWORD))),
    ("ScreenToClient", W.BOOL, (W.HWND, C.POINTER(W.POINT))),
    ("SendMessageTimeoutW", W.LPARAM, (W.HWND, W.UINT, W.WPARAM, W.LPARAM, W.UINT,
                                     W.UINT, C.POINTER(UINT_PTR))),
    ("PostMessageW", W.BOOL, (W.HWND, W.UINT, W.WPARAM, W.LPARAM)),
    ("PostThreadMessageW", W.BOOL, (W.DWORD, W.UINT, W.WPARAM, W.LPARAM)),
    ("PeekMessageW", W.BOOL, (C.POINTER(W.MSG), W.HWND, W.UINT, W.UINT, W.UINT)),
    ("GetMessageW", C.c_int, (C.POINTER(W.MSG), W.HWND, W.UINT, W.UINT)),
    ("TranslateMessage", W.BOOL, (C.POINTER(W.MSG),)),
    ("DispatchMessageW", W.LPARAM, (C.POINTER(W.MSG),)),
    ("GetAsyncKeyState", C.c_short, (C.c_int,)),
    ("IsWindow", W.BOOL, (W.HWND,)),
    ("MonitorFromPoint", W.HANDLE, (W.POINT,W.DWORD)),
    ("GetMonitorInfoW", W.BOOL, (W.HANDLE,C.c_void_p)),
):
    bind(user, api, result, *args)

for api, result, args in (
    ("GetCurrentThreadId", W.DWORD, ()),
    ("OpenProcess", W.HANDLE, (W.DWORD, W.BOOL, W.DWORD)),
    ("CloseHandle", W.BOOL, (W.HANDLE,)),
    ("VirtualAllocEx", C.c_void_p, (W.HANDLE, C.c_void_p, C.c_size_t, W.DWORD, W.DWORD)),
    ("VirtualFreeEx", W.BOOL, (W.HANDLE, C.c_void_p, C.c_size_t, W.DWORD)),
    ("WriteProcessMemory", W.BOOL, (W.HANDLE, C.c_void_p, C.c_void_p, C.c_size_t, C.c_void_p)),
    ("ReadProcessMemory", W.BOOL, (W.HANDLE, C.c_void_p, C.c_void_p, C.c_size_t, C.c_void_p)),
):
    bind(kernel, api, result, *args)


class MouseEvent(C.Structure):
    _fields_ = [("point", W.POINT), ("mouse_data", W.DWORD), ("flags", W.DWORD),
                ("time", W.DWORD), ("extra", UINT_PTR)]


class ListHit(C.Structure):
    _fields_ = [("point", W.POINT), ("flags", W.UINT), ("item", C.c_int),
                ("subitem", C.c_int), ("group", C.c_int)]


class MonitorInfo(C.Structure):
    _fields_ = [("size", W.DWORD), ("rect", W.RECT), ("work", W.RECT),
                ("flags", W.DWORD), ("device", W.WCHAR * 32)]


def monitor_position(x, y):
    monitor = user.MonitorFromPoint(W.POINT(x, y), 2)
    info = MonitorInfo(size=C.sizeof(MonitorInfo))
    if monitor and user.GetMonitorInfoW(monitor, C.byref(info)):
        return info.device, info.rect.left, info.rect.top
    return "", 0, 0


def window_class(hwnd):
    name = C.create_unicode_buffer(48)
    user.GetClassNameW(hwnd, name, len(name))
    return name.value


def window_pid(hwnd):
    pid = W.DWORD()
    if hwnd:
        user.GetWindowThreadProcessId(hwnd, C.byref(pid))
    return pid.value


def desktop_window(point):
    """Only accept the Explorer desktop view or its icons list, never an Explorer window."""
    hwnd = user.WindowFromPoint(point)
    kind = window_class(hwnd)
    if kind in ("Progman", "WorkerW"):
        view = user.FindWindowExW(hwnd, None, "SHELLDLL_DefView", None)
    elif kind in ("SHELLDLL_DefView", "SysListView32"):
        view = user.GetParent(hwnd) if kind == "SysListView32" else hwnd
    else:
        return None
    if not view:
        return None
    host = user.GetParent(view)
    if (window_class(view) != "SHELLDLL_DefView" or window_class(host) not in ("Progman", "WorkerW")
            or not window_pid(view) or window_pid(view) != window_pid(user.GetShellWindow())):
        return None
    return view, hwnd if kind == "SysListView32" else 0


class DesktopIconProbe:
    """Pass a documented LVHITTESTINFO buffer to Explorer with a short deadline."""
    def __init__(self):
        self.pid = 0
        self.timed_out_pid = 0
        self.process = None
        self.buffer = None

    def close(self):
        if self.process:
            if self.buffer:
                kernel.VirtualFreeEx(self.process, self.buffer, 0, 0x8000)
            kernel.CloseHandle(self.process)
        self.pid, self.process, self.buffer = 0, None, None

    def empty(self, icons, point):
        if not icons:
            return True
        pid = window_pid(icons)
        if not pid or pid == self.timed_out_pid:
            return False
        if pid != self.pid or not self.buffer:
            self.close()
            self.pid = pid
            self.process = kernel.OpenProcess(0x0008 | 0x0010 | 0x0020, False, pid)
            if self.process:
                self.buffer = kernel.VirtualAllocEx(self.process, None, C.sizeof(ListHit), 0x3000, 4)
        if not self.buffer:
            return False
        hit = ListHit(W.POINT(point.x, point.y), 0, -1)
        if not user.ScreenToClient(icons, C.byref(hit.point)):
            return False
        size = C.sizeof(hit)
        result = UINT_PTR()
        if not kernel.WriteProcessMemory(self.process, self.buffer, C.byref(hit), size, None):
            self.close()
            return False
        # SMTO_ABORTIFHUNG | SMTO_BLOCK. Failure leaves the Windows click alone.
        if not user.SendMessageTimeoutW(icons, 0x1012, 0, self.buffer, 0x0003, 18, C.byref(result)):
            # Explorer can still be processing a timed-out send. Leave the
            # buffer with that process and bypass the hook until it restarts.
            self.timed_out_pid = pid
            self.buffer = None
            self.close()
            return False
        if not kernel.ReadProcessMemory(self.process, self.buffer, C.byref(hit), size, None):
            return False
        return hit.flags == 1 and C.c_int(result.value).value == -1


class DesktopMouseHook(QObject):
    requested = Signal(object)

    def __init__(self, open_menu):
        super().__init__()
        self.probe = DesktopIconProbe()
        self.pressed = None
        self.requested.connect(open_menu, Qt.QueuedConnection)
        self.callback = HOOK(self.handle)
        self.thread_id = 0
        self.hook = None
        self.ready = threading.Event()
        self.stopped = threading.Event()
        self.thread = threading.Thread(target=self.message_loop, name="Pingo Desktop Mouse", daemon=True)
        self.thread.start()
        self.ready.wait(0.5)

    def message_loop(self):
        message = W.MSG()
        self.thread_id = kernel.GetCurrentThreadId()
        user.PeekMessageW(C.byref(message), None, 0, 0, 0)
        if not self.stopped.is_set():
            self.hook = user.SetWindowsHookExW(14, self.callback, None, 0)
        self.ready.set()
        try:
            while self.hook and not self.stopped.is_set():
                if user.GetMessageW(C.byref(message), None, 0, 0) <= 0:
                    break
                user.TranslateMessage(C.byref(message))
                user.DispatchMessageW(C.byref(message))
        finally:
            if self.hook:
                user.UnhookWindowsHookEx(self.hook)
                self.hook = None
            self.pressed = None
            self.probe.close()

    def close(self):
        self.stopped.set()
        if self.thread_id:
            user.PostThreadMessageW(self.thread_id, 0x0012, 0, 0)
        self.thread.join(timeout=0.5)

    def handle(self, code: int, message: int, data: int) -> int:
        """Um erro aqui não pode prender o clique direito: registra e repassa."""
        try:
            result = self.process(code, message, data)
        except Exception as error:
            self.pressed = None
            report_failure("menu da área de trabalho", error)
            result = None
        return result if result is not None else user.CallNextHookEx(self.hook, code, message, data)

    def process(self, code: int, message: int, data: int) -> int | None:
        if code >= 0 and message in (0x0204, 0x0205):
            event = MouseEvent.from_address(data)
            if not event.flags & 1:
                point = event.point
                if message == 0x0204:
                    self.pressed = None
                    # Shift+right-click remains a direct path to the Windows menu.
                    if not user.GetAsyncKeyState(0x10) & 0x8000:
                        target = desktop_window(point)
                        if target is not None and self.probe.empty(target[1], point):
                            self.pressed = target, point.x, point.y
                            return 1
                elif self.pressed is not None:
                    target, x, y = self.pressed
                    self.pressed = None
                    if (abs(point.x - x) <= 5 and abs(point.y - y) <= 5
                            and desktop_window(point) == target and self.probe.empty(target[1], point)):
                        self.requested.emit((*target, point.x, point.y))
                    return 1
        return None


def open_native_menu(view, icons, x, y):
    if user.IsWindow(view):
        coords = (x & 0xffff) | ((y & 0xffff) << 16)
        user.PostMessageW(view, 0x007b, icons or view, coords)


def desktop_folder():
    result = C.c_void_p()
    shell.SHGetKnownFolderPath.argtypes = (C.c_void_p, W.DWORD, W.HANDLE, C.POINTER(C.c_void_p))
    shell.SHGetKnownFolderPath.restype = C.c_long
    if shell.SHGetKnownFolderPath(guid("B4BFCC3A-DB2C-424C-B029-7FE99A87C641"), 0,
                                 None, C.byref(result)) < 0 or not result:
        raise OSError("A pasta Área de Trabalho não está disponível.")
    try:
        return Path(C.wstring_at(result))
    finally:
        C.windll.ole32.CoTaskMemFree(result)


def guid(value):
    return C.create_string_buffer(uuid.UUID(value).bytes_le)


def method(pointer, index, *argtypes):
    table = C.cast(pointer, C.POINTER(C.POINTER(C.c_void_p))).contents
    function = C.WINFUNCTYPE(C.c_long, C.c_void_p, *argtypes)(table[index])
    return lambda *arguments: function(pointer, *arguments)


def checked(result):
    if result < 0:
        raise OSError(f"O Explorer não concluiu a ação (0x{result & 0xffffffff:08X}).")


def release(pointer):
    if pointer:
        method(pointer, 2)()


def create_object(class_id, interface_id):
    pointer = C.c_void_p()
    ole.CoCreateInstance(guid(class_id), None, 5, guid(interface_id), C.byref(pointer))
    if not pointer:
        raise OSError("A interface do Explorer está indisponível.")
    return pointer


class Variant(C.Structure):
    _fields_ = [("type", W.WORD), ("padding", W.WORD * 3), ("value", C.c_void_p * 2)]


@contextmanager
def shell_apartment():
    native = C.WinDLL("ole32")
    result = native.CoInitializeEx(None, 2)
    if result < 0 and result != -2147417850:
        checked(result)
    try:
        yield
    finally:
        if result >= 0:
            native.CoUninitialize()


@contextmanager
def desktop_view():
    with shell_apartment(), ExitStack() as stack:
        windows = create_object("9BA05972-F6A8-11CF-A442-00A0C90A8F39", "85CB6900-4D95-11CF-960C-0080C7F4EE85")
        stack.callback(release, windows)
        dispatch = C.c_void_p()
        stack.callback(release, dispatch)
        hwnd = W.LONG()
        checked(method(windows, 15, C.c_void_p, C.c_void_p, C.c_int, C.POINTER(W.LONG),
                       C.c_int, C.POINTER(C.c_void_p))(C.byref(Variant(type=3)), C.byref(Variant()), 8, C.byref(hwnd), 1,
                                                     C.byref(dispatch)))
        if not dispatch:
            raise OSError("O Explorer não encontrou a área de trabalho.")
        provider = C.c_void_p()
        stack.callback(release, provider)
        checked(method(dispatch, 0, C.c_void_p, C.POINTER(C.c_void_p))(
            guid("6D5140C1-7436-11CE-8034-00AA006009FA"), C.byref(provider)))
        browser = C.c_void_p()
        stack.callback(release, browser)
        checked(method(provider, 3, C.c_void_p, C.c_void_p, C.POINTER(C.c_void_p))(
            guid("4C96BE40-915C-11CF-99D3-00AA004AE837"), guid("000214E2-0000-0000-C000-000000000046"),
            C.byref(browser)))
        view = C.c_void_p()
        stack.callback(release, view)
        checked(method(browser, 15, C.POINTER(C.c_void_p))(C.byref(view)))
        yield view


@contextmanager
def folder_view():
    with desktop_view() as view:
        pointer = C.c_void_p()
        checked(method(view, 0, C.c_void_p, C.POINTER(C.c_void_p))(
            guid("1AF3A467-214F-4298-908E-06B03E0B39F9"), C.byref(pointer)))
        try:
            yield pointer
        finally:
            release(pointer)


SNAP_TO_GRID = 0x00000004
NO_ICONS = 0x00001000


def desktop_layout():
    with folder_view() as view:
        flags = W.DWORD()
        mode = C.c_int()
        size = C.c_int()
        checked(method(view, 25, C.POINTER(W.DWORD))(C.byref(flags)))
        checked(method(view, 36, C.POINTER(C.c_int), C.POINTER(C.c_int))(C.byref(mode), C.byref(size)))
        return flags.value, size.value


def change_flag(flag, enabled):
    with folder_view() as view:
        checked(method(view, 24, W.DWORD, W.DWORD)(flag, flag if enabled else 0))


def change_icon_size(size):
    with folder_view() as view:
        checked(method(view, 35, C.c_int, C.c_int)(1, size))


def refresh_desktop():
    with desktop_view() as view:
        checked(method(view, 8)())


def create_shortcut(target, destination):
    with shell_apartment(), ExitStack() as stack:
        link = create_object("00021401-0000-0000-C000-000000000046", "000214F9-0000-0000-C000-000000000046")
        stack.callback(release, link)
        checked(method(link, 20, W.LPCWSTR)(str(target)))
        persist = C.c_void_p()
        stack.callback(release, persist)
        checked(method(link, 0, C.c_void_p, C.POINTER(C.c_void_p))(
            guid("0000010B-0000-0000-C000-000000000046"), C.byref(persist)))
        checked(method(persist, 6, W.LPCWSTR, W.BOOL)(str(destination), True))

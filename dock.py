"""Pingo Desk — um dock elegante para Windows (da família Pingo).

Recursos:
  * ampliação dos ícones ao passar o mouse (efeito "magnification")
  * clique abre o app, ou traz a janela para frente se ele já estiver aberto
  * ícone "pula" ao abrir um app
  * bolinha indicando apps em execução
  * separadores entre grupos de ícones (clique direito → Adicionar separador)
  * arraste ícones para reordenar; arraste para cima e solte para remover
  * arraste arquivos/atalhos/pastas do Explorador para dentro do dock para fixar
  * solte um arquivo em cima de um app para abri-lo com esse app
  * clique direito num app: lista de janelas abertas e "Fechar"
  * Lixeira no fim do dock (soltar arquivos nela apaga; clique direito esvazia)
  * um dock em cada monitor (clique direito → Mostrar em todas as telas)
  * Ctrl+Alt+D mostra/esconde o dock (configurável em "hotkey" no config.json)
  * fundo desfocado e tema claro/escuro acompanhando o Windows
  * aviso de versão nova (pasta/URL configurada em "update_source")
  * menu de clique direito: adicionar app, tamanho, ampliação, ocultar
    automaticamente, iniciar com o Windows, sair
  * some sozinho quando há um app em tela cheia (vídeo, jogo)
"""
from __future__ import annotations

import codecs
import ctypes
import json
import math
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import unicodedata
import uuid
import winreg
import xml.etree.ElementTree as ET
from collections import Counter, OrderedDict
from ctypes import wintypes
from pathlib import Path

if __name__ == "__main__" and "--video-download" in sys.argv:
    # PingoDesk.exe instalado: o dock usa o próprio executável como processo de
    # download (sem carregar Qt nem abrir janelas).
    import video_download
    raise SystemExit(video_download.main(sys.argv[sys.argv.index("--video-download") + 1:]))

import desktop_menu
import settings_backup
import window_genie
from bluetooth_control import bluetooth_command
from peripheral_battery import bluetooth_peripherals, connected_batteries, peripheral_kind
from tray_host import TrayHost, explorer_taskbar


# Rodando pelo Python "puro" (sem o lançador do .venv, que fica como um processo
# extra na memória): usa as bibliotecas instaladas no .venv do projeto.
_VENV_SITE = Path(__file__).resolve().parent / ".venv" / "Lib" / "site-packages"
if _VENV_SITE.is_dir() and str(_VENV_SITE) not in sys.path:
    import site

    site.addsitedir(str(_VENV_SITE))

from shiboken6 import isValid

from PySide6.QtCore import (
    QDate, QDateTime, QEasingCurve, QEvent, QFileInfo, QLocale, QParallelAnimationGroup,
    QObject, QPoint, QPointF, QPersistentModelIndex, QProcess, QPropertyAnimation, QRect, QRectF, QSignalBlocker, QSize, Qt, QTime, QTimer, QVariantAnimation, Signal,
)
from PySide6.QtNetwork import QNetworkInterface
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QColor,
    QCursor,
    QFont,
    QFontDatabase,
    QFontMetrics,
    QFontMetricsF,
    QGuiApplication,
    QImage,
    QImageReader,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPalette,
)
from PySide6.QtWidgets import (
    QApplication,
    QAbstractItemView,
    QAbstractScrollArea,
    QCheckBox,
    QDialog,
    QFileDialog,
    QFileIconProvider,
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QColorDialog,
    QComboBox,
    QGridLayout,
    QHeaderView,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QAbstractSpinBox,
    QTimeEdit,
    QStyle,
    QStyleOptionMenuItem,
    QStyleOptionViewItem,
    QStyleOptionButton,
    QProxyStyle,
    QStyledItemDelegate,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

APP_NAME = "PingoDesk"     # nome técnico: executável, pastas, registro
APP_TITLE = "Pingo Desk"   # nome que aparece para o usuário
APP_VERSION = "1.6.6"  # o build.py lê daqui a versão do instalador
FROZEN = getattr(sys, "frozen", False)  # rodando como PingoDesk.exe (instalado)
APP_DIR = Path(__file__).resolve().parent
DEV_MODE = not FROZEN and os.environ.get("PINGODOCK_DEV") == "1"
TRAY_PREVIEW = FROZEN and "--tray-preview" in sys.argv
SHELL_PROTOTYPE = "--shell-prototype" in sys.argv
SHELL_PREVIEW = SHELL_PROTOTYPE and "--preview" in sys.argv
DESKTOP_MODE = FROZEN or DEV_MODE or SHELL_PROTOTYPE
WINDOWS_11_OR_LATER = sys.getwindowsversion().build >= 22000
# No Windows 11, a janela auxiliar do DWM cria uma faixa retangular
# visível através do painel arredondado. Use apenas a superfície Qt.
LEGACY_POPUP_BLUR_SUPPORTED = not WINDOWS_11_OR_LATER
# Instalado, a pasta do programa pode não ser gravável: configuração e log vão
# para %APPDATA%\PingoDesk. Em desenvolvimento, ficam na pasta do projeto.
DATA_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / APP_NAME if FROZEN else APP_DIR
if DEV_MODE:
    APP_TITLE = "Pingo Desk Dev"
    APP_VERSION += "-dev"
    DATA_DIR = APP_DIR / ".venv" / "dev-data"
if TRAY_PREVIEW:
    APP_TITLE = "Pingo Desk Prévia"
    DATA_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "PingoDeskTrayPreview"
if SHELL_PROTOTYPE:
    APP_TITLE = "Pingo Desk Shell"
    DATA_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "PingoDeskShellLab"
DATA_DIR.mkdir(parents=True, exist_ok=True)
CONFIG_PATH = DATA_DIR / "config.json"


def configure_ui_font(app: QApplication) -> None:
    families = ["Segoe UI Variable Text", "Segoe UI Variable", "Segoe UI"]
    font_dir = APP_DIR / "assets" / "fonts" / "poppins"
    for file in sorted(font_dir.glob("Poppins-*.ttf")):
        QFontDatabase.addApplicationFont(str(file))
    if QFontDatabase.hasFamily("Poppins"):
        families.insert(0, "Poppins")
    font = app.font()
    font.setFamilies(families)
    app.setFont(font)

PAD_X = 10          # espaço interno lateral do painel
PAD_TOP = 9         # espaço interno acima dos ícones
PAD_BOTTOM = 12     # espaço interno abaixo dos ícones (onde fica a bolinha)
MARGIN_BOTTOM = 9   # distância do painel até a borda inferior
RADIUS = 2.6        # alcance da ampliação, medido em "ícones"
ICON_RES = 256      # resolução em que os ícones são extraídos (depois reduzidos)
BOUNCE_TIME = 0.46   # duração do pulo ao abrir um app (s)
BOUNCE_RISE = 0.38   # fração do pulo gasta subindo
SEP_SLOT = 6        # largura do "espaço" de um separador (além do espaçamento normal)
LEARN_TIME = 15.0   # por quanto tempo, após abrir um app, tentamos descobrir seu processo real
NET_RETRY_SECS = 10.0  # intervalo entre tentativas de carregar ícones da rede
NETWORK_REFRESH_SECS = 30.0  # consulta do sinal de Wi-Fi (a bateria continua a cada 8 s)
UPDATE_EVERY_SECS = 6 * 3600  # de quanto em quanto tempo procurar versão nova
HOTKEY_ID = 1
DOCK_FOCUS_HOTKEY_ID = 2
DOCK_FOCUS_SHORTCUT = "Ctrl+Alt+K"

# Lançadores cujo processo real tem outro nome.
KNOWN_ALIASES = {
    "calc.exe": {"calculatorapp.exe"},
    "wt.exe": {"windowsterminal.exe"},
}
# Processos que nunca devem ser "aprendidos" como sendo de um app.
# Navegadores entram aqui porque muitos apps abrem uma aba para login ou links:
# aprender o navegador faria o item do app acender junto com qualquer janela dele.
NEVER_LEARN = {"explorer.exe", "applicationframehost.exe", "python.exe", "pythonw.exe",
               "steam.exe", "steamwebhelper.exe", "epicgameslauncher.exe",
               "brave.exe", "chrome.exe", "msedge.exe", "firefox.exe", "opera.exe",
               "opera_gx.exe", "vivaldi.exe", "iexplore.exe", "arc.exe"}

ICON_SIZES = {"Pequeno": 44, "Médio": 56, "Grande": 72}

# --------------------------------------------------------------------------
# Win32 (via ctypes) — achar/ativar janelas e detectar tela cheia
# --------------------------------------------------------------------------
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

HWND = wintypes.HWND
WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, HWND, wintypes.LPARAM)


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]

class MONITORINFOEX(MONITORINFO):
    _fields_ = [("device", wintypes.WCHAR * 32)]


def _proto(fn, restype, *argtypes):
    fn.restype = restype
    fn.argtypes = list(argtypes)


_proto(user32.EnumWindows, wintypes.BOOL, WNDENUMPROC, wintypes.LPARAM)
_proto(user32.EnumChildWindows, wintypes.BOOL, HWND, WNDENUMPROC, wintypes.LPARAM)
_proto(user32.GetWindowTextW, ctypes.c_int, HWND, wintypes.LPWSTR, ctypes.c_int)
_proto(user32.GetWindowThreadProcessId, wintypes.DWORD, HWND, ctypes.POINTER(wintypes.DWORD))
_proto(user32.GetLastActivePopup, HWND, HWND)
_proto(user32.IsWindowVisible, wintypes.BOOL, HWND)
_proto(user32.IsIconic, wintypes.BOOL, HWND)
_proto(user32.IsZoomed, wintypes.BOOL, HWND)
_proto(user32.GetWindow, HWND, HWND, wintypes.UINT)
_proto(user32.GetWindowLongPtrW, ctypes.c_ssize_t, HWND, ctypes.c_int)
_proto(user32.SetWindowLongPtrW, ctypes.c_ssize_t, HWND, ctypes.c_int, ctypes.c_ssize_t)
_proto(user32.SetLayeredWindowAttributes, wintypes.BOOL, HWND, wintypes.DWORD,
       wintypes.BYTE, wintypes.DWORD)
_proto(user32.GetLayeredWindowAttributes, wintypes.BOOL, HWND, ctypes.POINTER(wintypes.DWORD),
       ctypes.POINTER(wintypes.BYTE), ctypes.POINTER(wintypes.DWORD))
_proto(user32.GetWindowTextLengthW, ctypes.c_int, HWND)
_proto(user32.GetClassNameW, ctypes.c_int, HWND, wintypes.LPWSTR, ctypes.c_int)
_proto(user32.ShowWindow, wintypes.BOOL, HWND, ctypes.c_int)
_proto(user32.SetForegroundWindow, wintypes.BOOL, HWND)
_proto(user32.GetForegroundWindow, HWND)
_proto(user32.GetWindowRect, wintypes.BOOL, HWND, ctypes.POINTER(wintypes.RECT))
_proto(user32.GetClientRect, wintypes.BOOL, HWND, ctypes.POINTER(wintypes.RECT))
_proto(user32.MonitorFromWindow, wintypes.HMONITOR, HWND, wintypes.DWORD)
_proto(user32.MonitorFromPoint, wintypes.HMONITOR, wintypes.POINT, wintypes.DWORD)
_proto(user32.GetMonitorInfoW, wintypes.BOOL, wintypes.HMONITOR, ctypes.POINTER(MONITORINFO))
_proto(user32.keybd_event, None, wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t)
_proto(dwmapi.DwmGetWindowAttribute, ctypes.c_long, HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)
_proto(kernel32.CreateMutexW, wintypes.HANDLE, ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)

GW_OWNER = 4
GWL_STYLE = -16
GWL_EXSTYLE = -20
WS_CAPTION = 0x00C00000
WS_EX_TOOLWINDOW = 0x00000080
DWMWA_CLOAKED = 14
SW_MAXIMIZE, SW_RESTORE = 3, 9
VK_MENU = 0x12
VK_LWIN, VK_RWIN = 0x5B, 0x5C
START_KEY_TAG = 0x50494E47
KEYEVENTF_KEYUP = 0x2
MONITOR_DEFAULTTONEAREST = 2

SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}


shell32 = ctypes.WinDLL("shell32")
gdi32 = ctypes.WinDLL("gdi32")

WM_CLOSE = 0x0010
WM_HOTKEY = 0x0312
_proto(user32.PostMessageW, wintypes.BOOL, HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
_proto(user32.SendMessageTimeoutW, wintypes.LPARAM, HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
       wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t))
_proto(user32.FindWindowW, HWND, wintypes.LPCWSTR, wintypes.LPCWSTR)
_proto(user32.FindWindowExW, HWND, HWND, HWND, wintypes.LPCWSTR, wintypes.LPCWSTR)
_proto(user32.GetDlgItem, HWND, HWND, ctypes.c_int)
_proto(user32.GetCursorPos, wintypes.BOOL, ctypes.POINTER(wintypes.POINT))
_proto(user32.GetAncestor, HWND, HWND, wintypes.UINT)
_proto(user32.WindowFromPoint, HWND, wintypes.POINT)
_proto(user32.GetAsyncKeyState, ctypes.c_short, ctypes.c_int)
_proto(user32.ShowWindowAsync, wintypes.BOOL, HWND, ctypes.c_int)


class KeyboardHookEvent(ctypes.Structure):
    _fields_ = [("vk_code", wintypes.DWORD), ("scan_code", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("extra_info", ctypes.c_size_t)]


KEYBOARD_HOOK = ctypes.WINFUNCTYPE(wintypes.LPARAM, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
_proto(user32.SetWindowsHookExW, wintypes.HANDLE, ctypes.c_int, KEYBOARD_HOOK, wintypes.HINSTANCE, wintypes.DWORD)
_proto(user32.UnhookWindowsHookEx, wintypes.BOOL, wintypes.HANDLE)
_proto(user32.CallNextHookEx, wintypes.LPARAM, wintypes.HANDLE, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)


class StartKeyHook:
    def __init__(self, group):
        self.group = group
        self.pressed = set()
        self.used_in_shortcut = False
        self.callback = KEYBOARD_HOOK(self.handle_key)
        self.hook = user32.SetWindowsHookExW(13, self.callback, None, 0)  # WH_KEYBOARD_LL
        if not self.hook:
            log("não foi possível configurar a tecla Windows para abrir o Iniciar")

    def close(self):
        if self.hook:
            user32.UnhookWindowsHookEx(self.hook)
            self.hook = None

    def open_start(self):
        dock = self.group.leader
        if dock is not None:
            dock.toggle_start_launcher()

    def handle_key(self, code: int, message: int, data: int) -> int:
        """Um erro aqui não pode prender o teclado: registra e repassa a tecla."""
        try:
            result = self.process_key(code, message, data)
        except Exception:
            log_failure("atalho da tecla Windows")
            self.pressed.clear()
            result = None
        return result if result is not None else user32.CallNextHookEx(self.hook, code, message, data)

    def process_key(self, code: int, message: int, data: int) -> int | None:
        if code >= 0:
            event = KeyboardHookEvent.from_address(data)
            if event.extra_info != START_KEY_TAG:
                key = event.vk_code
                released = bool(event.flags & 0x80)  # LLKHF_UP
                if key in (VK_LWIN, VK_RWIN):
                    if not released:
                        if not self.pressed:
                            self.used_in_shortcut = any(user32.GetAsyncKeyState(modifier) & 0x8000
                                                       for modifier in (0x10, 0x11, VK_MENU))
                        elif key not in self.pressed:
                            self.used_in_shortcut = True
                        self.pressed.add(key)
                    elif key in self.pressed:
                        self.pressed.remove(key)
                        if not self.pressed and not self.used_in_shortcut:
                            # O Windows já recebeu o pressionamento. Mascaramos o menu nativo
                            # antes de reenviar a soltura, sem interferir em atalhos Win+tecla.
                            user32.keybd_event(0xE8, 0, 0, START_KEY_TAG)
                            user32.keybd_event(0xE8, 0, KEYEVENTF_KEYUP, START_KEY_TAG)
                            user32.keybd_event(key, event.scan_code, KEYEVENTF_KEYUP | 0x01, START_KEY_TAG)
                            QTimer.singleShot(0, self.open_start)
                            return 1
                elif self.pressed and not released:
                    self.used_in_shortcut = True
        return None
_proto(user32.RegisterHotKey, wintypes.BOOL, HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)
_proto(user32.UnregisterHotKey, wintypes.BOOL, HWND, ctypes.c_int)
_proto(user32.SetWindowRgn, ctypes.c_int, HWND, wintypes.HRGN, wintypes.BOOL)
_proto(gdi32.DeleteObject, wintypes.BOOL, wintypes.HANDLE)
_proto(user32.SetWindowPos, wintypes.BOOL, HWND, HWND, ctypes.c_int, ctypes.c_int,
       ctypes.c_int, ctypes.c_int, wintypes.UINT)
_proto(gdi32.CreateRoundRectRgn, wintypes.HRGN, ctypes.c_int, ctypes.c_int, ctypes.c_int,
       ctypes.c_int, ctypes.c_int, ctypes.c_int)


def close_window(hwnd) -> None:
    """Pede para a janela fechar (como clicar no X: o app pode perguntar se quer salvar)."""
    user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)


# ---- atalho de teclado global ----------------------------------------------
MODIFIERS = {"ctrl": 0x2, "alt": 0x1, "shift": 0x4, "win": 0x8}
MOD_NOREPEAT = 0x4000


def parse_hotkey(text: str) -> tuple[int, int] | None:
    """'Ctrl+Alt+D' → (modificadores, tecla virtual). Aceita letras, números e F1–F12."""
    mods, key = 0, 0
    for part in (p.strip().lower() for p in text.split("+") if p.strip()):
        if part in MODIFIERS:
            mods |= MODIFIERS[part]
        elif len(part) == 1 and part.isalnum():
            key = ord(part.upper())
        elif part.startswith("f") and part[1:].isdigit() and 1 <= int(part[1:]) <= 12:
            key = 0x70 + int(part[1:]) - 1
        else:
            return None
    return (mods, key) if key and mods else None


# ---- Lixeira ---------------------------------------------------------------
class SHQUERYRBINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("i64Size", ctypes.c_int64), ("i64NumItems", ctypes.c_int64)]


class SHSTOCKICONINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("hIcon", wintypes.HICON), ("iSysImageIndex", ctypes.c_int),
                ("iIcon", ctypes.c_int), ("szPath", wintypes.WCHAR * 260)]


class SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [("hwnd", HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                ("pTo", wintypes.LPCWSTR), ("fFlags", wintypes.WORD),
                ("fAnyOperationsAborted", wintypes.BOOL), ("hNameMappings", ctypes.c_void_p),
                ("lpszProgressTitle", wintypes.LPCWSTR)]


_proto(shell32.SHQueryRecycleBinW, ctypes.c_long, wintypes.LPCWSTR, ctypes.POINTER(SHQUERYRBINFO))
_proto(shell32.SHEmptyRecycleBinW, ctypes.c_long, HWND, wintypes.LPCWSTR, wintypes.DWORD)
_proto(shell32.SHGetStockIconInfo, ctypes.c_long, ctypes.c_int, wintypes.UINT, ctypes.POINTER(SHSTOCKICONINFO))
_proto(shell32.SHFileOperationW, ctypes.c_int, ctypes.POINTER(SHFILEOPSTRUCTW))

SIID_RECYCLER, SIID_RECYCLERFULL = 31, 32
FO_DELETE, FOF_ALLOWUNDO = 3, 0x40


def recycle_bin_count() -> int:
    info = SHQUERYRBINFO()
    info.cbSize = ctypes.sizeof(SHQUERYRBINFO)
    if shell32.SHQueryRecycleBinW(None, ctypes.byref(info)) != 0:
        return 0
    return info.i64NumItems


def stock_icon_location(siid: int) -> tuple[str, int]:
    info = SHSTOCKICONINFO()
    info.cbSize = ctypes.sizeof(SHSTOCKICONINFO)
    if shell32.SHGetStockIconInfo(siid, 0, ctypes.byref(info)) != 0:  # SHGSI_ICONLOCATION
        return "", 0
    return info.szPath, info.iIcon


def send_to_recycle_bin(paths: list[str]) -> None:
    """Move para a Lixeira com a janela de confirmação/progresso do próprio Windows
    (dá para desfazer). Roda numa thread para não travar o dock."""
    def work() -> None:
        op = SHFILEOPSTRUCTW()
        op.wFunc = FO_DELETE
        op.pFrom = "\0".join(os.path.normpath(p) for p in paths) + "\0\0"
        op.fFlags = FOF_ALLOWUNDO
        shell32.SHFileOperationW(ctypes.byref(op))

    threading.Thread(target=work, daemon=True).start()


def empty_recycle_bin() -> None:
    """Esvazia a Lixeira; o Windows pede confirmação antes."""
    threading.Thread(target=lambda: shell32.SHEmptyRecycleBinW(None, None, 0), daemon=True).start()


def open_recycle_bin() -> None:
    os.startfile("explorer.exe", arguments="shell:RecycleBinFolder")


# ---- fundo desfocado (DWM) -------------------------------------------------
class ACCENT_POLICY(ctypes.Structure):
    _fields_ = [("AccentState", ctypes.c_int), ("AccentFlags", ctypes.c_int),
                ("GradientColor", ctypes.c_uint), ("AnimationId", ctypes.c_int)]


class WINCOMPATTRDATA(ctypes.Structure):
    _fields_ = [("Attribute", ctypes.c_int), ("Data", ctypes.c_void_p), ("SizeOfData", ctypes.c_size_t)]


_proto(user32.SetWindowCompositionAttribute, wintypes.BOOL, HWND, ctypes.POINTER(WINCOMPATTRDATA))
WCA_ACCENT_POLICY, ACCENT_ENABLE_BLURBEHIND = 19, 3


def enable_blur(hwnd) -> bool:
    accent = ACCENT_POLICY(ACCENT_ENABLE_BLURBEHIND, 0, 0, 0)
    data = WINCOMPATTRDATA(WCA_ACCENT_POLICY, ctypes.cast(ctypes.pointer(accent), ctypes.c_void_p),
                           ctypes.sizeof(accent))
    return bool(user32.SetWindowCompositionAttribute(hwnd, ctypes.byref(data)))


def windows_uses_light_theme() -> bool:
    """Tema da barra de tarefas/Iniciar (o que o dock imita)."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return bool(winreg.QueryValueEx(key, "SystemUsesLightTheme")[0])
    except OSError:
        return False


def window_class(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def window_title(hwnd) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def window_pid(hwnd) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_proto(kernel32.GetApplicationUserModelId, ctypes.c_long, wintypes.HANDLE,
       ctypes.POINTER(wintypes.UINT), wintypes.LPWSTR)
_proto(kernel32.OpenProcess, wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
_proto(kernel32.CloseHandle, wintypes.BOOL, wintypes.HANDLE)
_proto(kernel32.QueryFullProcessImageNameW, wintypes.BOOL, wintypes.HANDLE, wintypes.DWORD,
       wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
_proto(kernel32.GetCurrentProcess, wintypes.HANDLE)
_proto(kernel32.SetProcessWorkingSetSize, wintypes.BOOL, wintypes.HANDLE, ctypes.c_size_t, ctypes.c_size_t)


def process_image_path(pid: int) -> str:
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(buf))
        if not kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return ""
        return buf.value
    finally:
        kernel32.CloseHandle(handle)


def packaged_launch_uri(pid: int) -> str:
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        length = wintypes.UINT()
        kernel32.GetApplicationUserModelId(handle, ctypes.byref(length), None)
        if not length.value:
            return ""
        value = ctypes.create_unicode_buffer(length.value)
        result = kernel32.GetApplicationUserModelId(handle, ctypes.byref(length), value)
        return "shell:AppsFolder\\" + value.value if result == 0 and "!" in value.value else ""
    finally:
        kernel32.CloseHandle(handle)


def process_name(pid: int) -> str:
    return os.path.basename(process_image_path(pid)).lower()


def trim_memory() -> None:
    """Devolve ao Windows as páginas de memória que não estão em uso (as que só
    serviram na inicialização, p.ex.). O que for usado de novo volta sozinho."""
    kernel32.SetProcessWorkingSetSize(kernel32.GetCurrentProcess(), ctypes.c_size_t(-1), ctypes.c_size_t(-1))


_trim_timer: QTimer | None = None


def schedule_trim(delay_ms: int = 1500) -> None:
    """Agrupa pedidos seguidos (várias animações, janelas fechando) num só trim,
    feito quando a interface fica parada."""
    global _trim_timer
    if QApplication.instance() is None:
        return
    if _trim_timer is None:
        _trim_timer = QTimer(singleShot=True, timeout=trim_memory)
    _trim_timer.start(delay_ms)


def is_app_window(hwnd) -> bool:
    """Janela 'de verdade' de um app (a que apareceria na barra de tarefas)."""
    if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, GW_OWNER):
        return False
    if user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW:
        return False
    if user32.GetWindowTextLengthW(hwnd) == 0 or window_class(hwnd) in SHELL_CLASSES:
        return False
    cloaked = ctypes.c_int(0)
    dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    return cloaked.value == 0


def _uwp_child_pid(frame, frame_pid: int) -> int | None:
    """Apps da Store moram dentro de uma moldura do ApplicationFrameHost; o app
    de verdade é dono de uma janela filha."""
    found: list[int] = []

    def callback(hwnd, _lparam):
        pid = window_pid(hwnd)
        if pid != frame_pid:
            found.append(pid)
            return False
        return True

    user32.EnumChildWindows(frame, WNDENUMPROC(callback), 0)
    return found[0] if found else None


def app_windows() -> list[tuple[int, int]]:
    """(janela, pid do processo real) de todas as janelas de app, da mais à frente
    para a mais atrás. Para apps da Store, o pid é o do app, não o da moldura."""
    tops: list[tuple[int, int, str]] = []
    detached: dict[str, int] = {}

    def callback(hwnd, _lparam):
        cls = window_class(hwnd)
        if cls == "Windows.UI.Core.CoreWindow":
            # App da Store minimizado: a janela interna se solta da moldura.
            detached.setdefault(window_title(hwnd), window_pid(hwnd))
        elif is_app_window(hwnd):
            tops.append((hwnd, window_pid(hwnd), cls))
        return True

    user32.EnumWindows(WNDENUMPROC(callback), 0)

    result = []
    for hwnd, pid, cls in tops:
        if cls == "ApplicationFrameWindow":
            pid = _uwp_child_pid(hwnd, pid) or detached.get(window_title(hwnd), pid)
        result.append((hwnd, pid))
    return result



def bring_to_front(hwnd) -> None:
    if window_class(hwnd) == "TApplication":
        # O instalador Delphi/Inno restaura o assistente pelo comando da barra.
        if user32.IsIconic(hwnd) and user32.PostMessageW(hwnd, 0x0112, 0xF120, 0):
            return  # WM_SYSCOMMAND / SC_RESTORE
        popup = user32.GetLastActivePopup(hwnd)
        if popup and popup != hwnd and user32.IsWindowVisible(popup):
            hwnd = popup
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    if not user32.SetForegroundWindow(hwnd):
        # O Windows às vezes recusa; um toque "falso" no Alt libera a troca de foco.
        user32.keybd_event(VK_MENU, 0, 0, 0)
        user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
        user32.SetForegroundWindow(hwnd)


def _covers(r: wintypes.RECT, m: wintypes.RECT, tol: int = 0) -> bool:
    return (r.left <= m.left + tol and r.top <= m.top + tol
            and r.right >= m.right - tol and r.bottom >= m.bottom - tol)


WS_EX_TOPMOST = 0x00000008
WS_EX_LAYERED = 0x00080000

# Ferramentas de captura de tela: a camada de seleção delas cobre a tela toda,
# mas não é um "app em tela cheia" — o dock precisa continuar aparecendo no print.
SCREENSHOT_TOOLS = {
    "snippingtool.exe", "screenclippinghost.exe", "screensketch.exe", "lightshot.exe",
    "sharex.exe", "greenshot.exe", "picpick.exe", "flameshot.exe", "ksnip.exe",
    "snagit32.exe", "snagiteditor.exe", "screenpresso.exe", "gyazo.exe",
    "gamebar.exe", "gamebarftserver.exe", "nvidia share.exe",
}


# Títulos de janelas de captura de tela de apps que também têm uma janela normal
# (não dá para ignorar o processo inteiro).
OVERLAY_TITLES = {
    "ScreenshotWindow",  # Adobe Photoshop Express (PSExpressCore.exe)
}


def is_capture_layer(hwnd, pid: int) -> bool:
    """Camada de captura de tela (cobre a tela, mas não é um app em tela cheia)."""
    return window_title(hwnd) in OVERLAY_TITLES or process_name(pid) in SCREENSHOT_TOOLS


def covers_like_fullscreen(hwnd, rect, monitor_rect) -> bool:
    """Ocupa o monitor inteiro como vídeo, jogo ou F11. Vale também para janelas
    maximizadas sem borda; janelas maximizadas comuns (com barra de título) não."""
    if not _covers(rect, monitor_rect, tol=2):
        return False
    has_caption = user32.GetWindowLongPtrW(hwnd, GWL_STYLE) & WS_CAPTION == WS_CAPTION
    if user32.IsZoomed(hwnd) and has_caption:
        return False
    # Transparente (layered) cobrindo a tela = seleção de print ou efeito visual.
    return not user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) & WS_EX_LAYERED


def is_overlay(hwnd, pid: int) -> bool:
    """Camadas temporárias por cima de tudo (captura de tela, seletores etc.).
    Vídeos e jogos em tela cheia não ficam 'sempre por cima'; essas camadas sim."""
    if user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST:
        return True
    if window_title(hwnd) in OVERLAY_TITLES:
        return True
    return process_name(pid) in SCREENSHOT_TOOLS


def visible_rdp_fullscreen(bounds):
    """O foco pode estar na faixa de conexão ou em outro monitor. Consulte a
    janela visível abaixo da faixa, sem enumerar aplicativos a cada ciclo."""
    point = wintypes.POINT((bounds.left + bounds.right) // 2,
                           bounds.top + (bounds.bottom - bounds.top) // 5)
    child = user32.WindowFromPoint(point)
    hwnd = user32.GetAncestor(child, 2) if child else None  # GA_ROOT
    if not hwnd or window_class(hwnd) != "TscShellContainerClass":
        return None
    rect = wintypes.RECT()
    if (user32.IsIconic(hwnd) or not user32.GetWindowRect(hwnd, ctypes.byref(rect))
            or user32.GetWindowLongPtrW(hwnd, GWL_STYLE) & WS_CAPTION == WS_CAPTION):
        return None
    return hwnd if _covers(rect, bounds, tol=2) else None


def foreground_fullscreen(monitor, monitor_rect, own_pid: int) -> int | None:
    """Janela em primeiro plano em tela cheia neste monitor. Players, apresentações
    e jogos costumam abrir a tela cheia numa janela com dono, sem título ou de
    ferramenta, que a lista de apps (is_app_window) ignora."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
        return None
    pid = window_pid(hwnd)
    if pid == own_pid or window_class(hwnd) in SHELL_CLASSES:
        return None
    if user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST) != monitor:
        return None
    cloaked = ctypes.c_int(0)
    dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    if cloaked.value:
        return None
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    if covers_like_fullscreen(hwnd, rect, monitor_rect) and not is_capture_layer(hwnd, pid):
        return hwnd
    return None


def cover_state(own_hwnd: int) -> tuple[str | None, int | None]:
    """O que está ocupando o monitor do dock e qual janela causou isso:
    "fullscreen" (vídeo, jogo, F11), "maximized" (janela maximizada) ou None."""
    monitor = user32.MonitorFromWindow(own_hwnd, MONITOR_DEFAULTTONEAREST)
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    user32.GetMonitorInfoW(monitor, ctypes.byref(info))
    own_pid = os.getpid()

    # Só janelas de app "de verdade" (as que aparecem na barra de tarefas).
    # Camadas temporárias — seleção de print, menus, notificações — ficam de fora.
    candidates: list[int] = []

    def callback(hwnd, _lparam):
        if is_app_window(hwnd):
            candidates.append(hwnd)
        return True

    user32.EnumWindows(WNDENUMPROC(callback), 0)

    fg = foreground_fullscreen(monitor, info.rcMonitor, own_pid) or visible_rdp_fullscreen(info.rcMonitor)
    if fg:
        return "fullscreen", fg

    state, cause = None, None
    for hwnd in candidates:
        pid = window_pid(hwnd)
        if hwnd == own_hwnd or pid == own_pid or user32.IsIconic(hwnd):
            continue
        if user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST) != monitor:
            continue
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        # Jogos, apresentações e alguns players ficam "sempre por cima" em tela
        # cheia: contam como tela cheia, menos as camadas de captura de tela.
        if covers_like_fullscreen(hwnd, rect, info.rcMonitor) and not is_capture_layer(hwnd, pid):
            return "fullscreen", hwnd
        if is_overlay(hwnd, pid):
            continue
        zoomed = bool(user32.IsZoomed(hwnd))
        if state is None and (zoomed or _covers(rect, info.rcWork, tol=2)):
            state, cause = "maximized", hwnd
    return state, cause


# --------------------------------------------------------------------------
# Registro de diagnóstico (dock.log) — para investigar falhas
# --------------------------------------------------------------------------
LOG_PATH = DATA_DIR / "dock.log"


def describe_window(hwnd) -> str:
    if not hwnd:
        return "-"
    pid = window_pid(hwnd)
    name = process_name(pid) or "?"
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    style = user32.GetWindowLongPtrW(hwnd, GWL_STYLE)
    return (f"{name} pid={pid} class={window_class(hwnd)!r} title={window_title(hwnd)[:60]!r} "
            f"rect=({rect.left},{rect.top},{rect.right},{rect.bottom}) "
            f"style={style & 0xFFFFFFFF:#010x} exstyle={ex & 0xFFFFFFFF:#010x}")


def log(message: str) -> None:
    try:
        if LOG_PATH.exists() and LOG_PATH.stat().st_size > 256_000:
            # Rotação: o log anterior fica em dock.log.1 para investigar falhas.
            os.replace(LOG_PATH, LOG_PATH.with_name(LOG_PATH.name + ".1"))
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {message}\n")
    except OSError:
        pass


_reported_failures: dict[str, float] = {}


def log_failure(where: str, error: BaseException | None = None) -> None:
    """Registra uma exceção com o traceback, no máximo uma vez por minuto para o
    mesmo ponto, para um erro repetido (timer, hook) não encher o log."""
    error = error if error is not None else sys.exc_info()[1]
    key = f"{where}:{type(error).__name__}"
    now = time.monotonic()
    if now - _reported_failures.get(key, -60.0) < 60.0:
        return
    _reported_failures[key] = now
    details = "".join(traceback.format_exception(error)) if error is not None else ""
    log(f"falha em {where}: {error!r}\n{details.rstrip()}")


_crash_file = None


def install_crash_logging() -> None:
    """Exceções não tratadas (slots do Qt, threads, destrutores) vão para o log em
    vez de sumirem com o pythonw; falhas nativas ficam em crash.log."""
    global _crash_file

    def on_exception(kind: type[BaseException], error: BaseException, trace) -> None:
        if issubclass(kind, KeyboardInterrupt):
            sys.__excepthook__(kind, error, trace)
            return
        log_failure("exceção não tratada", error.with_traceback(trace))

    def on_thread_exception(args: threading.ExceptHookArgs) -> None:
        if args.exc_value is not None:
            log_failure(f"thread {args.thread.name if args.thread else '?'}", args.exc_value)

    def on_unraisable(args) -> None:
        if args.exc_value is not None:
            log_failure(f"exceção ignorada ({args.err_msg or 'destrutor'})", args.exc_value)

    sys.excepthook = on_exception
    threading.excepthook = on_thread_exception
    sys.unraisablehook = on_unraisable
    desktop_menu.report_failure = log_failure
    try:
        import faulthandler
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        _crash_file = (DATA_DIR / "crash.log").open("a", encoding="utf-8")
        if not faulthandler.is_enabled():
            faulthandler.enable(_crash_file)
    except (OSError, RuntimeError) as error:
        log(f"não foi possível ativar o registro de falhas nativas: {error}")


_instance_mutex = None
APP_USER_MODEL_ID = "PingoDesk.Desktop.App"


def set_app_identity() -> None:
    """Identidade do Pingo Desk no Windows (agrupamento de janelas e notificações),
    antes de criar a QApplication. Dev e prévias usam um ID próprio para não se
    misturarem com o Pingo Desk instalado."""
    managed = DEV_MODE or TRAY_PREVIEW or SHELL_PROTOTYPE
    identity = f"{APP_USER_MODEL_ID}.Dev" if managed else APP_USER_MODEL_ID
    try:
        _proto(shell32.SetCurrentProcessExplicitAppUserModelID, ctypes.c_long, wintypes.LPCWSTR)
        result = shell32.SetCurrentProcessExplicitAppUserModelID(identity)
    except (AttributeError, OSError) as error:
        log(f"não foi possível definir a identidade do processo: {error}")
        return
    if result != 0:
        log(f"o Windows recusou a identidade do processo (HRESULT {result & 0xFFFFFFFF:#010x})")


def wait_for_previous_instance() -> None:
    """Reinício pelo próprio dock (--after PID): espera a cópia anterior sair,
    para as duas nunca disputarem a barra, os hooks e a bandeja."""
    if "--after" not in sys.argv:
        return
    try:
        pid = int(sys.argv[sys.argv.index("--after") + 1])
    except (IndexError, ValueError):
        return
    _proto(kernel32.WaitForSingleObject, wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD)
    process = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if process:
        kernel32.WaitForSingleObject(process, 15000)
        kernel32.CloseHandle(process)


def restart_app() -> None:
    """Recarrega o dock inteiro (Dock, Barra Superior, hooks) com a configuração
    gravada, sem reiniciar o Windows. Em desenvolvimento, o dev.py reabre."""
    global _instance_mutex
    app = QApplication.instance()
    if DEV_MODE:
        app.exit(75)
        return
    if FROZEN:
        program, arguments = sys.executable, []
    else:
        base = getattr(sys, "_base_executable", None) or sys.executable
        program, arguments = str(Path(base).with_name("pythonw.exe")), [str(Path(__file__).resolve())]
    arguments += [flag for flag in sys.argv[1:] if flag.startswith("--") and flag != "--after"
                  and not flag.isdigit()]
    if not QProcess.startDetached(program, arguments + ["--after", str(os.getpid())]):
        log("não foi possível reabrir o Pingo Desk após recarregar a configuração")
        return
    if _instance_mutex:
        kernel32.CloseHandle(_instance_mutex)
        _instance_mutex = None
    app.quit()


def already_running() -> bool:
    global _instance_mutex
    name = "PingoDeskDev" if DEV_MODE else APP_NAME
    if SHELL_PROTOTYPE:
        name = "PingoDeskShellLab"
    _instance_mutex = kernel32.CreateMutexW(None, False, f"Local\\{name}_SingleInstance")
    return ctypes.get_last_error() == 183  # ERROR_ALREADY_EXISTS


# --------------------------------------------------------------------------
# Iniciar com o Windows (registro do usuário, sem precisar de admin)
# --------------------------------------------------------------------------
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def startup_command() -> str:
    if FROZEN:
        return f'"{sys.executable}"'
    # Python "puro" (não o lançador do .venv) → um processo só.
    base = getattr(sys, "_base_executable", None) or sys.executable
    pythonw = Path(base).with_name("pythonw.exe")
    return f'"{pythonw}" "{Path(__file__).resolve()}"'


def startup_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, APP_NAME)
            return True
    except OSError:
        return False


def startup_state() -> str:
    """"on", "off" ou "stale" (a entrada aponta para outro caminho, ex.: o
    programa foi movido ou é de outra instalação)."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _kind = winreg.QueryValueEx(key, APP_NAME)
    except OSError:
        return "off"
    return "on" if str(value).strip().casefold() == startup_command().casefold() else "stale"


def set_startup(enabled: bool) -> None:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, startup_command())
        else:
            try:
                winreg.DeleteValue(key, APP_NAME)
            except FileNotFoundError:
                pass


# Nomes antigos do produto, do mais recente ao mais antigo: Pingo Dock e MacDock.
LEGACY_NAMES: tuple[str, ...] = ("PingoDock", "MacDock")


def migrate_legacy_install() -> None:
    """Quem usava o Pingo Dock (ou o MacDock) continua com os mesmos apps, opções,
    agenda, notas, backups e papéis de parede no Pingo Desk: na primeira abertura,
    copia a pasta de dados antiga e troca a entrada de "Iniciar com o Windows"."""
    import shutil

    appdata = Path(os.environ.get("APPDATA", str(Path.home())))
    if FROZEN and not CONFIG_PATH.exists():
        for legacy in LEGACY_NAMES:
            old_dir = appdata / legacy
            if not (old_dir / "config.json").exists():
                continue
            try:
                shutil.copytree(old_dir, DATA_DIR, dirs_exist_ok=True,
                                ignore=shutil.ignore_patterns("*.log", "*.log.1", "selftest.log"))
                log(f"dados migrados de {old_dir}")
            except OSError as error:
                log(f"não foi possível migrar os dados de {old_dir}: {error}")
            break
    moved = False
    for legacy in LEGACY_NAMES:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                                winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE) as key:
                winreg.QueryValueEx(key, legacy)  # existe a entrada com o nome antigo?
                winreg.DeleteValue(key, legacy)
                moved = True
        except OSError:
            pass
    if moved:
        try:
            set_startup(True)  # mesma escolha do usuário, agora com o nome novo
        except OSError as error:
            log(f"não foi possível migrar Iniciar com o Windows: {error}")


# --------------------------------------------------------------------------
# Configuração
# --------------------------------------------------------------------------
DEFAULT_CONFIG = {
    "top_bar_style": "dock",
    "top_bar_scale": "auto",
    "top_bar_clock_context": "none",
    "icon_size": 56,
    "magnification": 1.85,
    "magnify": True,
    "window_dock_animation": True,
    "spacing": 8,
    "autohide": False,
    "all_screens": False,   # um dock em cada monitor
    "theme": "auto",        # "auto" (segue o Windows), "dark" ou "light"
    "blur": True,           # fundo desfocado atrás do painel
    "hotkey": "Ctrl+Alt+F9" if DEV_MODE else "Ctrl+Alt+D",  # mostrar/esconder o dock
    "update_source": "",    # pasta ou URL com o latest.json (vazio = não procura)
    "download_folder": "",  # vídeos baixados (vazio = pasta Downloads do usuário)
    "download_quality": "best",
    "apps": [],
}


def default_apps() -> list[dict]:
    windir = os.environ.get("WINDIR", r"C:\Windows")
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    local = os.environ.get("LOCALAPPDATA", "")
    candidates = [
        ("Explorador de Arquivos", rf"{windir}\explorer.exe"),
        ("Microsoft Edge", rf"{pf86}\Microsoft\Edge\Application\msedge.exe"),
        ("Google Chrome", rf"{pf}\Google\Chrome\Application\chrome.exe"),
        ("Firefox", rf"{pf}\Mozilla Firefox\firefox.exe"),
        ("Visual Studio Code", rf"{local}\Programs\Microsoft VS Code\Code.exe"),
        ("Bloco de Notas", rf"{windir}\System32\notepad.exe"),
        ("Calculadora", rf"{windir}\System32\calc.exe"),
        ("PowerShell", rf"{windir}\System32\WindowsPowerShell\v1.0\powershell.exe"),
        ("Painel de Controle", rf"{windir}\System32\control.exe"),
    ]
    return [{"name": n, "path": p} for n, p in candidates if os.path.exists(p)]


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    if CONFIG_PATH.exists():
        try:
            cfg.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
            cfg.setdefault("welcome_seen", True)
            return cfg
        except (OSError, ValueError):
            pass
    cfg["apps"] = default_apps()
    cfg["welcome_seen"] = False
    save_config(cfg)
    return cfg


# Depois de importar ou restaurar, o dock é recarregado: até sair, nada pode
# regravar os dados antigos por cima dos novos.
DATA_WRITES_LOCKED = False


def lock_data_writes() -> None:
    global DATA_WRITES_LOCKED
    DATA_WRITES_LOCKED = True


def save_config(cfg: dict) -> None:
    if DATA_WRITES_LOCKED:
        return
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")


# --------------------------------------------------------------------------
# Atualizações: o instalador publicado numa pasta (ex.: \\servidor\TI\PingoDesk)
# junto com um latest.json  {"version": "1.2.0", "setup": "PingoDesk-Setup-1.3.0.exe"}
# --------------------------------------------------------------------------
def update_source(cfg: dict) -> str:
    """Onde procurar versão nova: config.json ou, na versão instalada, o
    update_source.txt que o build.py coloca ao lado do PingoDesk.exe."""
    if cfg.get("update_source"):
        return cfg["update_source"].strip()
    if FROZEN:
        baked = Path(sys.executable).with_name("update_source.txt")
        try:
            return baked.read_text(encoding="utf-8").strip()
        except OSError:
            pass
    return ""


def version_tuple(text: str) -> tuple[int, ...]:
    parts = []
    for piece in text.strip().split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def _join_source(source: str, name: str) -> str:
    if source.lower().startswith(("http://", "https://")):
        return source.rstrip("/") + "/" + name
    return os.path.join(source, name)


def fetch_latest(source: str) -> dict | None:
    """Lê o latest.json. Devolve {"version", "setup"} com o caminho/URL completo
    do instalador, ou None. Roda numa thread (rede lenta não trava o dock)."""
    manifest = source if source.lower().endswith(".json") else _join_source(source, "latest.json")
    base = manifest.rsplit("/", 1)[0] if manifest.lower().startswith("http") else os.path.dirname(manifest)
    try:
        if manifest.lower().startswith(("http://", "https://")):
            import urllib.request

            with urllib.request.urlopen(manifest, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        else:
            data = json.loads(Path(manifest).read_text(encoding="utf-8-sig"))
        version, setup = str(data["version"]), str(data["setup"])
    except Exception as exc:  # rede fora, arquivo ausente, JSON inválido...
        log(f"atualização: não foi possível ler {manifest}: {exc}")
        return None
    if not setup.lower().startswith(("http://", "https://")) and not os.path.isabs(setup):
        setup = _join_source(base, setup)
    return {"version": version, "setup": setup}


def run_update_installer(setup: str) -> None:
    """Baixa (se for URL) e roda o instalador em modo silencioso; ele fecha o dock,
    atualiza e abre o dock de novo (parâmetro /UPDATE no pingodesk.iss)."""
    def work() -> None:
        path = setup
        try:
            if setup.lower().startswith(("http://", "https://")):
                import tempfile
                import urllib.request

                path = os.path.join(tempfile.gettempdir(), setup.rsplit("/", 1)[-1] or "PingoDesk-Setup.exe")
                urllib.request.urlretrieve(setup, path)
            os.startfile(path, arguments="/SILENT /SUPPRESSMSGBOXES /NORESTART /UPDATE")
        except Exception as exc:
            log(f"atualização: falha ao executar {setup}: {exc}")

    threading.Thread(target=work, daemon=True).start()


# --------------------------------------------------------------------------
# Item do dock
# --------------------------------------------------------------------------
def read_shortcut(path: str) -> tuple[str, str, int]:
    """Lê um atalho .lnk e devolve (alvo, arquivo do ícone, índice do ícone)."""
    info = parse_shortcut(path)
    return info["target"], info["icon_file"], info["icon_index"]


def parse_shortcut(path: str) -> dict:
    """Lê um atalho .lnk: alvo, argumentos, pasta de trabalho e ícone.
    Segue o formato MS-SHLLINK; campos ausentes voltam vazios."""
    result = {"target": "", "args": "", "workdir": "", "icon_file": "", "icon_index": 0}
    target, icon_file, icon_index, strings = _parse_shortcut_raw(path)
    result.update(target=target, icon_file=icon_file, icon_index=icon_index)
    if strings:
        result["workdir"] = os.path.expandvars(strings[2])
        result["args"] = strings[3]
    return result


def _parse_shortcut_raw(path: str) -> tuple[str, str, int, list[str]]:
    import struct

    target, icon_file, icon_index, strings = "", "", 0, []
    try:
        data = Path(path).read_bytes()
        flags, = struct.unpack_from("<I", data, 20)
        icon_index, = struct.unpack_from("<i", data, 56)
        unicode = bool(flags & 0x80)
        pos = 76
        if flags & 0x01:  # HasLinkTargetIDList
            pos += 2 + struct.unpack_from("<H", data, pos)[0]
        if flags & 0x02:  # HasLinkInfo
            info_size, _hdr, _flags, _vol, base_off = struct.unpack_from("<5I", data, pos)
            if _flags & 1 and base_off:  # VolumeIDAndLocalBasePath
                end = data.index(b"\0", pos + base_off)
                target = data[pos + base_off:end].decode("mbcs", "replace")
            pos += info_size
        strings = []
        for bit in (0x04, 0x08, 0x10, 0x20, 0x40):  # Name, RelPath, WorkDir, Args, IconLocation
            if flags & bit:
                n, = struct.unpack_from("<H", data, pos)
                pos += 2
                size = n * 2 if unicode else n
                raw = data[pos:pos + size]
                strings.append(raw.decode("utf-16-le" if unicode else "mbcs", "replace"))
                pos += size
            else:
                strings.append("")
        icon_file = strings[4]
        # Blocos extras: caminhos com variáveis de ambiente (%ProgramFiles% etc.)
        while pos + 8 <= len(data):
            size, sig = struct.unpack_from("<II", data, pos)
            if size < 8:
                break
            if sig in (0xA0000001, 0xA0000007) and size >= 788:
                value = data[pos + 268:pos + 788].decode("utf-16-le", "replace").split("\0")[0]
                if sig == 0xA0000001 and not target:
                    target = value
                elif sig == 0xA0000007:
                    icon_file = value
            pos += size
    except (OSError, ValueError, struct.error):
        return "", "", 0, []
    return os.path.expandvars(target), os.path.expandvars(icon_file), icon_index, strings


_proto(user32.PrivateExtractIconsW, wintypes.UINT, wintypes.LPCWSTR, ctypes.c_int, ctypes.c_int,
       ctypes.c_int, ctypes.POINTER(wintypes.HICON), ctypes.POINTER(wintypes.UINT),
       wintypes.UINT, wintypes.UINT)
_proto(user32.DestroyIcon, wintypes.BOOL, wintypes.HICON)

ICON_FILE_EXTS = (".exe", ".dll", ".ico", ".icl", ".cpl", ".scr")
ENUM_RESOURCE_NAME = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMODULE, ctypes.c_void_p,
                                       ctypes.c_void_p, wintypes.LPARAM)
_proto(kernel32.LoadLibraryExW, wintypes.HMODULE, wintypes.LPCWSTR, wintypes.HANDLE, wintypes.DWORD)
_proto(kernel32.FreeLibrary, wintypes.BOOL, wintypes.HMODULE)
_proto(kernel32.EnumResourceNamesW, wintypes.BOOL, wintypes.HMODULE, ctypes.c_void_p,
       ENUM_RESOURCE_NAME, wintypes.LPARAM)
_proto(kernel32.FindResourceW, ctypes.c_void_p, wintypes.HMODULE, ctypes.c_void_p, ctypes.c_void_p)
_proto(kernel32.SizeofResource, wintypes.DWORD, wintypes.HMODULE, ctypes.c_void_p)
_proto(kernel32.LoadResource, ctypes.c_void_p, wintypes.HMODULE, ctypes.c_void_p)
_proto(kernel32.LockResource, ctypes.c_void_p, ctypes.c_void_p)


def installer_executable(path: str) -> bool:
    name = Path(path).stem.casefold()
    return "setup" in name or "install" in name or name == "msiexec"


def installer_progress(hwnd) -> float | None:
    title = window_title(hwnd)
    match = re.search(r"(?<!\d)(\d{1,3}(?:[.,]\d+)?)\s*%", title)
    if match:
        percent = float(match[1].replace(",", "."))
        if 0 <= percent <= 100:
            return percent

    def read_control(control, message, flag=0):
        result = ctypes.c_size_t()
        # PBM_GETRANGE com lParam nulo retorna um limite sem ponteiros remotos.
        if user32.SendMessageTimeoutW(control, message, flag, 0, 0x0002, 30, ctypes.byref(result)):
            return ctypes.c_int(result.value).value
        return None

    progress = None

    def visit(child, _lparam):
        nonlocal progress
        if (window_class(child).casefold() != "msctls_progress32" or not user32.IsWindowVisible(child)
                or user32.GetWindowLongPtrW(child, GWL_STYLE) & 0x08):  # PBS_MARQUEE
            return True
        low = read_control(child, 0x0407, 1)  # PBM_GETRANGE
        high = read_control(child, 0x0407)
        position = read_control(child, 0x0408)  # PBM_GETPOS
        if low is not None and high is not None and position is not None and low <= position <= high and high > low:
            progress = 100 * (position - low) / (high - low)
            return False
        return True

    user32.EnumChildWindows(hwnd, WNDENUMPROC(visit), 0)
    return progress


def extract_icon_image(file: str, index: int, size: int) -> QImage:
    hicon = wintypes.HICON()
    icon_id = wintypes.UINT()
    count = user32.PrivateExtractIconsW(file, index, size, size, ctypes.byref(hicon),
                                        ctypes.byref(icon_id), 1, 0)
    if count in (0, 0xFFFFFFFF) or not hicon:
        return QImage()
    try:
        return QImage.fromHICON(hicon.value)
    finally:
        user32.DestroyIcon(hicon)


def extract_icon(file: str, index: int = 0, size: int = ICON_RES) -> QPixmap:
    """Ícone em alta resolução direto do .exe/.dll/.ico (sem a seta de atalho)."""
    return QPixmap.fromImage(extract_icon_image(file, index, size))


def icon_resource(module, name, resource_type):
    resource = kernel32.FindResourceW(module, name, resource_type)
    if resource:
        length = kernel32.SizeofResource(module, resource)
        address = kernel32.LockResource(kernel32.LoadResource(module, resource))
        if address and length:
            return ctypes.string_at(address, length)
    return b""


def dock_icon_image(file, index, pixels):
    """Use a resolução original do recurso, sem a ampliação do Windows."""
    import struct

    module = kernel32.LoadLibraryExW(os.path.abspath(file), None, 0x22)  # imagem e dados, sem execução
    if not module:
        return extract_icon_image(file, index, pixels)
    try:
        group = b""
        if index < 0:
            group = icon_resource(module, -index, 14)  # RT_GROUP_ICON
        else:
            current = 0

            @ENUM_RESOURCE_NAME
            def select_group(handle, resource_type, name, _parameter):
                nonlocal current, group
                if current == index:
                    group = icon_resource(handle, name, resource_type)
                    return False
                current += 1
                return True

            kernel32.EnumResourceNamesW(module, 14, select_group, 0)

        if len(group) >= 6:
            count = min(struct.unpack_from("<H", group, 4)[0], (len(group) - 6) // 14)
            entries = [struct.unpack_from("<BBBBHHIH", group, 6 + 14 * offset)
                       for offset in range(count)]

            def quality(entry):
                width, height, _, _, _, depth, _, _ = entry
                side = min(width or 256, height or 256)
                return side < pixels, abs(side - pixels), -depth

            for width, height, colors, reserved, planes, depth, _, resource_id in sorted(entries, key=quality):
                data = icon_resource(module, resource_id, 3)  # RT_ICON
                if not data:
                    continue
                header = struct.pack("<HHHBBBBHHII", 0, 1, 1, width, height, colors,
                                     reserved, planes, depth, len(data), 22)
                image = QImage.fromData(header + data, "ICO")
                if not image.isNull():
                    return image
    finally:
        kernel32.FreeLibrary(module)
    return extract_icon_image(file, index, pixels)


def points_to_folder(path: str, target: str) -> bool:
    """Se o item é uma pasta. Para atalhos, lê o atributo gravado no próprio .lnk,
    sem tocar na rede (pastas de servidor offline travariam o dock)."""
    if path.lower().endswith(".lnk"):
        try:
            with open(path, "rb") as f:
                header = f.read(28)
            return len(header) == 28 and bool(int.from_bytes(header[24:28], "little") & 0x10)
        except OSError:
            return False
    if path.startswith("\\\\"):
        return not Path(path).suffix
    return os.path.isdir(path)


def clean_name(name: str) -> str:
    for suffix in (" - Atalho", " - Shortcut", " - atalho"):
        if name.endswith(suffix):
            return name[: -len(suffix)]
    return name


WEB_SCHEMES = ("http:", "https:", "ftp:", "file:", "mailto:")


def is_web_link(path: str) -> bool:
    """Atalho .url para um site (abre no navegador). Diferente de steam:// etc.,
    não é um 'app' com janela própria."""
    if not path.lower().endswith(".url"):
        return False
    try:
        for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip().upper().startswith("URL="):
                return line.strip()[4:].lower().startswith(WEB_SCHEMES)
    except OSError:
        pass
    return False


def read_url_shortcut(path: str) -> tuple[str, int]:
    """Atalho de internet (.url, ex.: jogos/apps da Steam): (arquivo do ícone, índice)."""
    import configparser

    parser = configparser.ConfigParser(interpolation=None, strict=False)
    for encoding in ("utf-8", "mbcs"):
        try:
            parser.read(path, encoding=encoding)
            break
        except (UnicodeDecodeError, configparser.Error):
            continue
    if not parser.has_section("InternetShortcut"):
        return "", 0
    section = parser["InternetShortcut"]
    try:
        index = int(section.get("IconIndex", "0"))
    except ValueError:
        index = 0
    return os.path.expandvars(section.get("IconFile", "")), index


def is_network(path: str) -> bool:
    return path.startswith(("\\\\", "//"))


def shell_item_icon_image(target: str) -> QImage:
    pidl = ctypes.c_void_p()
    info = ShellFileInfo()
    if shell32.SHParseDisplayName(target, None, ctypes.byref(pidl), 0, None) == 0:
        try:
            flags = 0x100 | 0x08  # SHGFI_ICON | SHGFI_PIDL
            shell32.SHGetFileInfoW(pidl, 0, ctypes.byref(info), ctypes.sizeof(info), flags)
            if info.icon:
                try:
                    return QImage.fromHICON(info.icon)
                finally:
                    user32.DestroyIcon(info.icon)
        finally:
            ole32.CoTaskMemFree(pidl)
    return QImage()


def packaged_icon_image(executable: str, launch_uri: str, px: int) -> QImage:
    app_id = launch_uri.rpartition("!")[2]
    for directory in Path(executable).parents:
        if directory.name.casefold() == "windowsapps":
            break
        manifest = directory / "AppxManifest.xml"
        try:
            if not manifest.is_file():
                continue
            applications = ET.parse(manifest).findall("./{*}Applications/{*}Application")
            for app in applications:
                if app.get("Id") != app_id:
                    continue
                visual = app.find("{*}VisualElements")
                if visual is None:
                    break
                candidates = []
                for attribute, base_size in (("Square44x44Logo", 44), ("Square150x150Logo", 150)):
                    if not (relative := visual.get(attribute)):
                        continue
                    logo = directory / relative
                    for file in logo.parent.glob(f"{logo.stem}*{logo.suffix}"):
                        qualifiers = file.stem[len(logo.stem):].casefold()
                        if qualifiers and not qualifiers.startswith((".", "_")):
                            continue
                        size = re.search(r"targetsize-(\d+)", qualifiers)
                        scale = re.search(r"scale-(\d+)", qualifiers)
                        estimated_px = (int(size[1]) if size else
                                        base_size * int(scale[1]) // 100 if scale else base_size)
                        unplated = "_altform-unplated" in qualifiers
                        candidates.append((estimated_px < px, not unplated,
                                           abs(estimated_px - px), file))
                for _, _, _, file in sorted(candidates, key=lambda value: value[:3]):
                    if not (image := QImage(str(file))).isNull():
                        return image
                break
        except (OSError, ET.ParseError):
            return QImage()
        break
    return QImage()


_START_MENU_ICONS: dict[str, list[tuple[str, int]]] | None = None


def start_menu_icon_sources(exe: str) -> list[tuple[str, int]]:
    """Ícones definidos nos atalhos do Menu Iniciar que abrem `exe` (lido uma vez)."""
    global _START_MENU_ICONS
    if _START_MENU_ICONS is None:
        _START_MENU_ICONS = {}
        for base in (os.environ.get("ProgramData"), os.environ.get("APPDATA")):
            if not base:
                continue
            root = Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
            for directory, _, files in os.walk(root):
                for name in files:
                    if not name.lower().endswith(".lnk"):
                        continue
                    try:
                        link_target, icon_file, icon_index = read_shortcut(os.path.join(directory, name))
                    except Exception:
                        continue
                    if link_target and icon_file:
                        source = (icon_file, icon_index)
                        target_key = os.path.normcase(link_target)
                        _START_MENU_ICONS.setdefault(target_key, []).append(source)
                        _START_MENU_ICONS.setdefault(os.path.dirname(target_key) + os.sep, []).append(source)
    exe = os.path.normcase(exe)
    if exe in _START_MENU_ICONS:
        return _START_MENU_ICONS[exe]
    # Processos auxiliares (ex.: spacedeskServiceTray.exe) não têm atalho
    # próprio: use o do programa instalado na mesma pasta. Pastas do Windows
    # misturam programas diferentes e ficam de fora.
    folder = os.path.dirname(exe) + os.sep
    windows = os.path.normcase(os.environ.get("SystemRoot", r"C:\Windows")) + os.sep
    if folder.startswith(windows):
        return []
    return _START_MENU_ICONS.get(folder, [])


def load_icon(path: str, target: str, provider: QFileIconProvider, px: int,
              is_folder: bool = False, launch_uri: str = "") -> tuple[QPixmap, list[str]]:
    """Ícone com no máximo `px` pixels de lado: extrai em alta resolução e reduz
    com suavização para o tamanho máximo em que ele aparece na tela (economiza
    memória sem perder nitidez).
    Devolve também os caminhos de rede que estavam inacessíveis (ex.: o dock
    abriu no logon antes da rede ficar pronta) — o dock tenta de novo depois."""
    missing: list[str] = []
    pm = QPixmap()
    if launch_uri:
        image = packaged_icon_image(target, launch_uri, px)
        if image.isNull():
            image = shell_item_icon_image(launch_uri)
        pm = QPixmap.fromImage(image)
    if pm.isNull():
        pm = _load_icon_full(path, target, provider, is_folder, missing, px)
    if pm.width() > px or pm.height() > px:
        pm = pm.scaled(px, px, Qt.AspectRatioMode.KeepAspectRatio,
                       Qt.TransformationMode.SmoothTransformation)
    return pm, missing


def _load_icon_full(path: str, target: str, provider: QFileIconProvider,
                    is_folder: bool, missing: list[str], px: int) -> QPixmap:
    sources: list[tuple[str, int]] = []
    if path.lower().endswith(".lnk"):
        _, icon_file, icon_index = read_shortcut(path)
        if icon_file:
            sources.append((icon_file, icon_index))
    elif path.lower().endswith(".url"):
        icon_file, icon_index = read_url_shortcut(path)
        if icon_file:
            sources.append((icon_file, icon_index))
    if (target.lower().endswith(ICON_FILE_EXTS)
            or target.lower().endswith(".tmp") and installer_executable(target)):
        sources.append((target, 0))
        # Executáveis com ícone pequeno (ex.: spacedesk, 32 px): o atalho do
        # Menu Iniciar costuma apontar para um ícone em alta resolução.
        if target.lower().endswith(".exe"):
            sources.extend(source for source in start_menu_icon_sources(target)
                           if source not in sources)
    best = QPixmap()
    for file, index in sources:
        if os.path.exists(file):
            pm = QPixmap.fromImage(dock_icon_image(file, index, px))
            if pm.isNull():
                continue
            if min(pm.width(), pm.height()) >= px:
                return pm
            if best.isNull() or pm.width() > best.width():
                best = pm
        elif is_network(file):
            missing.append(file)
    if not best.isNull():
        return best
    # Pastas, documentos etc.: ícone do sistema (do alvo, para não vir com a seta).
    target_ok = bool(target) and os.path.exists(target)
    if target and not target_ok and is_network(target):
        missing.append(target)
    if not target_ok and is_folder:
        # Pasta de rede fora do ar: pasta genérica em vez do .lnk com a seta.
        pm = provider.icon(QFileIconProvider.IconType.Folder).pixmap(QSize(px, px))
        if not pm.isNull():
            return pm
    info = QFileInfo(target if target_ok else path)
    pm = provider.icon(info).pixmap(QSize(px, px))
    if pm.isNull():
        pm = provider.icon(QFileIconProvider.IconType.File).pixmap(QSize(px, px))
    return pm


class DockItem:
    is_sep = False
    is_trash = False
    transient = False
    fixed = False

    def __init__(self, name: str, path: str, provider: QFileIconProvider, icon_px: int,
                 match: list[str] | None = None, launch_uri: str = "") -> None:
        self.name = name
        self.path = path
        self.launch_uri = launch_uri
        target = path
        if path.lower().endswith(".lnk"):
            target = QFileInfo(path).symLinkTarget() or read_shortcut(path)[0]
        self.target = target
        exe = os.path.basename(target).lower() if target and target.lower().endswith(".exe") else ""
        # Links de sites abrem no navegador: não têm "processo próprio", então
        # nunca ganham bolinha nem aprendem processo (senão virariam o Chrome).
        self.is_web = is_web_link(path)
        # Nomes de processo que contam como "este app está aberto".
        self.learned = set() if self.is_web else {m.lower() for m in (match or [])} - NEVER_LEARN
        self.match_names = ({exe} if exe else set()) | KNOWN_ALIASES.get(exe, set()) | self.learned
        self.is_folder = points_to_folder(path, target)
        self.pixmap, self.icon_missing = load_icon(path, target, provider, icon_px,
                                                   self.is_folder, self.launch_uri)
        self.running = False
        self.running_changed_at = 0.0
        self.installer = installer_executable(target)
        self.progress: float | None = None
        self.bounce_t0: float | None = None
        # Enquanto não sabemos qual processo o app cria, observamos a primeira
        # janela nova que aparecer em primeiro plano após abri-lo.
        self.learn_t0: float | None = None
        self.learn_before: set[int] = set()

    def open_with_command(self) -> tuple[str, str, str] | None:
        """(programa, argumentos fixos, pasta de trabalho) para abrir arquivos
        soltos em cima deste item — só para apps (.exe ou atalho para .exe)."""
        if not hasattr(self, "_open_with"):  # lido uma vez (é consultado a cada movimento do mouse)
            self._open_with = None
            if self.is_web or self.is_folder:
                pass
            elif self.path.lower().endswith(".exe"):
                self._open_with = (self.path, "", os.path.dirname(self.path))
            elif self.path.lower().endswith(".lnk") and self.target.lower().endswith(".exe"):
                info = parse_shortcut(self.path)
                self._open_with = (self.target, info["args"],
                                   info["workdir"] or os.path.dirname(self.target))
        return self._open_with

    def reload_icon(self, provider: QFileIconProvider, icon_px: int) -> None:
        self.pixmap, self.icon_missing = load_icon(self.path, self.target, provider, icon_px,
                                                   self.is_folder, self.launch_uri)

    def learn(self, name: str) -> None:
        self.learned.add(name)
        self.match_names.add(name)

    def bounce_offset(self, now: float, size: float) -> float:
        if self.bounce_t0 is None:
            return 0.0
        t = (now - self.bounce_t0) / BOUNCE_TIME
        if t >= 1.0:
            self.bounce_t0 = None
            return 0.0
        peak = max(6.0, min(10.0, size * 0.16))
        if t < BOUNCE_RISE:
            return peak * (1 - (1 - t / BOUNCE_RISE) ** 3)
        # Retorno com um leve OutBack: passa um pouco da base e assenta.
        u = (t - BOUNCE_RISE) / (1 - BOUNCE_RISE) - 1
        return -peak * (2.2 * u ** 3 + 1.2 * u ** 2)

    def to_json(self) -> dict:
        data = {"name": self.name, "path": self.path}
        if self.learned:
            data["match"] = sorted(self.learned)
        if self.launch_uri:
            data["launch_uri"] = self.launch_uri
        return data


class Separator:
    transient = False
    fixed = False
    is_sep = True
    is_trash = False
    name = ""
    running = False
    bounce_t0 = None

    def bounce_offset(self, _now: float, _size: float) -> float:
        return 0.0

    def to_json(self) -> dict:
        return {"type": "separator"}


class TrashItem:
    """A Lixeira do Windows: ícone vazio/cheio, abrir, receber arquivos, esvaziar."""
    is_sep = False
    is_trash = True
    transient = False
    fixed = False
    is_folder = False
    is_web = False
    name = "Lixeira"
    running = False
    bounce_t0 = None
    learn_t0 = None
    icon_missing: list[str] = []
    match_names: set[str] = set()

    def __init__(self, icon_px: int) -> None:
        self.full = recycle_bin_count() > 0
        self.reload_icon(None, icon_px)

    def reload_icon(self, _provider, icon_px: int) -> None:
        self.icons = {}
        for full, siid in ((False, SIID_RECYCLER), (True, SIID_RECYCLERFULL)):
            file, index = stock_icon_location(siid)
            pm = extract_icon(file, index) if file else QPixmap()
            if pm.width() > icon_px:
                pm = pm.scaled(icon_px, icon_px, Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
            self.icons[full] = pm

    @property
    def pixmap(self) -> QPixmap:
        return self.icons[self.full]

    def open_with_command(self) -> None:
        return None

    def bounce_offset(self, _now: float, _size: float) -> float:
        return 0.0

    def to_json(self) -> dict:
        return {"type": "trash"}


class SystemItem:
    fixed = True
    transient = False
    is_sep = False
    is_trash = False
    is_folder = False
    running = False
    bounce_t0 = None
    learn_t0 = None
    icon_missing = ()
    match_names = frozenset()

    def __init__(self, name, icon_px, *, accessibility=False):
        self.name = name
        self.accessibility = accessibility
        self.reload_icon(None, icon_px)

    def reload_icon(self, _provider, icon_px):
        self.icon = QPixmap(icon_px, icon_px)
        self.icon.fill(Qt.transparent)
        painter = QPainter(self.icon)
        painter.setRenderHint(QPainter.Antialiasing)
        inset = icon_px * 0.10
        tile = QRectF(inset, inset, icon_px - 2 * inset, icon_px - 2 * inset)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#2263b4") if not self.accessibility else QColor("#2462c4"))
        painter.drawRoundedRect(tile, inset * 1.7, inset * 1.7)
        painter.setBrush(Qt.white)
        if not self.accessibility:
            unit = icon_px * 0.18
            gap = icon_px * 0.035
            start = (icon_px - 2 * unit - gap) / 2
            for x in (start, start + unit + gap):
                for y in (start, start + unit + gap):
                    painter.drawRect(QRectF(x, y, unit, unit))
        else:
            painter.scale(icon_px / 100, icon_px / 100)
            pen = QPen(Qt.white, 4.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(QPointF(50, 50), 30, 30)
            painter.setPen(Qt.NoPen)
            painter.setBrush(Qt.white)
            painter.drawEllipse(QPointF(50, 34.5), 4.5, 4.5)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            arms = QPainterPath(QPointF(34.5, 44))
            arms.quadTo(50, 51.5, 65.5, 44)
            painter.drawPath(arms)
            painter.drawLine(QPointF(50, 48), QPointF(50, 57))
            legs = QPainterPath(QPointF(42.5, 70))
            legs.lineTo(50, 57)
            legs.lineTo(57.5, 70)
            painter.drawPath(legs)
        painter.end()

    @property
    def pixmap(self):
        return self.icon

    def bounce_offset(self, _now, _size):
        return 0.0

    def open_with_command(self):
        return None


def make_item(data: dict, provider: QFileIconProvider, icon_px: int):
    if data.get("type") == "separator":
        return Separator()
    if data.get("type") == "trash":
        return TrashItem(icon_px)
    return DockItem(data["name"], data["path"], provider, icon_px,
                    data.get("match"), data.get("launch_uri", ""))


# --------------------------------------------------------------------------
# O dock
# --------------------------------------------------------------------------
MENU_STYLE = """
QMenu { background: #2a2a2e; color: #f2f2f2; border: 1px solid #45454c; padding: 5px; }
QMenu::item { padding: 6px 26px 6px 24px; border-radius: 5px; }
QMenu::item:selected { background: #3b6fe0; }
QMenu::item:disabled { color: #9a9aa2; }
QMenu::separator { height: 1px; background: #45454c; margin: 5px 8px; }
"""
MENU_STYLE_LIGHT = """
QMenu { background: #f6f6f8; color: #1d1d1f; border: 1px solid #c9c9cf; padding: 5px; }
QMenu::item { padding: 6px 26px 6px 24px; border-radius: 5px; }
QMenu::item:selected { background: #3b6fe0; color: #ffffff; }
QMenu::item:disabled { color: #8a8a90; }
QMenu::separator { height: 1px; background: #d4d4d9; margin: 5px 8px; }
"""

THEMES = {
    "dark": {
        "panel": QColor(24, 24, 28, 150), "panel_blur": QColor(24, 24, 28, 110),
        "grad_top": QColor(255, 255, 255, 46), "grad_bottom": QColor(255, 255, 255, 12),
        "border": QColor(255, 255, 255, 70), "dot": QColor(255, 255, 255, 210),
        "sep": QColor(255, 255, 255, 85), "label_bg": QColor(32, 32, 36, 235),
        "label_border": QColor(255, 255, 255, 55), "label_text": QColor(245, 245, 245),
        "highlight": QColor(255, 255, 255, 60), "menu": MENU_STYLE,
    },
    "light": {
        "panel": QColor(246, 246, 248, 170), "panel_blur": QColor(246, 246, 248, 125),
        "grad_top": QColor(255, 255, 255, 90), "grad_bottom": QColor(255, 255, 255, 25),
        "border": QColor(0, 0, 0, 45), "dot": QColor(25, 25, 25, 200),
        "sep": QColor(0, 0, 0, 60), "label_bg": QColor(250, 250, 250, 242),
        "label_border": QColor(0, 0, 0, 45), "label_text": QColor(25, 25, 25),
        "highlight": QColor(0, 0, 0, 38), "menu": MENU_STYLE_LIGHT,
    },
}
PANEL_RADIUS = 20
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x1, 0x2, 0x10


def paint_dock_surface(painter, rect, palette, *, blurred=False, radius=PANEL_RADIUS, opacity=None):
    path = QPainterPath()
    if radius:
        path.addRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
    else:
        path.addRect(rect)
    base = QColor(palette["panel_blur" if blurred else "panel"])
    if opacity is not None:
        base.setAlpha(opacity)
    painter.fillPath(path, base)
    gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    gradient.setColorAt(0, palette["grad_top"])
    gradient.setColorAt(1, palette["grad_bottom"])
    painter.fillPath(path, gradient)
    painter.setPen(QPen(palette["border"], 1))
    if radius:
        painter.drawPath(path)
    else:
        y = rect.bottom() - 0.5
        painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))


def control_glass_colors(light):
    if light:
        return QColor(247, 249, 252, 222), QColor(30, 43, 56, 31)
    return QColor(28, 28, 30, 184), QColor(255, 255, 255, 31)


def paint_glass_shadow(painter, rect, radius):
    painter.setPen(Qt.NoPen)
    for spread in range(10, 0, -1):
        painter.setBrush(QColor(0, 0, 0, 4 + (10 - spread) // 2))
        shadow = rect.translated(0, 3).adjusted(-spread, -spread, spread, spread)
        painter.drawRoundedRect(shadow, radius + spread, radius + spread)


def paint_glass_panel(painter, rect, radius, fill, rim, shadow=None):
    painter.save()
    if shadow is None:
        paint_glass_shadow(painter, rect, radius)
    else:
        pixmap, cap = shadow
        # As pontas conservam os cantos arredondados; só o trecho reto é esticado.
        scale = pixmap.devicePixelRatio()
        bounds = rect.adjusted(-10, -10, 10, 13)
        width, height = pixmap.width(), pixmap.height()
        source_cap = round(cap * scale)
        painter.drawPixmap(QRectF(bounds.left(), bounds.top(), cap, bounds.height()), pixmap,
                           QRectF(0, 0, source_cap, height))
        painter.drawPixmap(QRectF(bounds.left() + cap, bounds.top(), bounds.width() - cap * 2,
                                  bounds.height()), pixmap,
                           QRectF(source_cap, 0, width - source_cap * 2, height))
        painter.drawPixmap(QRectF(bounds.right() - cap, bounds.top(), cap, bounds.height()), pixmap,
                           QRectF(width - source_cap, 0, source_cap, height))
    painter.setCompositionMode(QPainter.CompositionMode_Source)
    painter.setBrush(fill)
    painter.setPen(QPen(rim, 1))
    painter.drawRoundedRect(rect, radius, radius)
    painter.restore()


def clear_menu_surface(painter, dirty):
    # A repintura parcial do hover também precisa substituir o canal alfa.
    painter.setCompositionMode(QPainter.CompositionMode_Source)
    painter.fillRect(dirty, Qt.transparent)
    painter.setCompositionMode(QPainter.CompositionMode_SourceOver)


def order_menu_backdrop(menu, frost):
    hwnd = int(menu.winId())
    # GW_HWNDNEXT: a próxima janela abaixo do menu na ordem Z.
    if user32.GetWindow(hwnd, 2) != int(frost.winId()):
        frost.stay_below(hwnd)


class BlurBehind(QWidget):
    """Janela vazia logo atrás do painel, do tamanho exato dele: o Windows desfoca
    o que está por trás dela, e o painel do dock é desenhado por cima. (Aplicar o
    desfoque na janela do dock desfocaria um retângulo bem maior que o painel.)"""

    def __init__(self, radius=PANEL_RADIUS) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool | Qt.WindowType.NoDropShadowWindowHint
            | Qt.WindowType.WindowTransparentForInput,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.blur_on = False
        self.radius = radius
        self.region_key = None

    def place(self, rect: QRect, dock_hwnd: int) -> None:
        if rect.width() < 8 or rect.height() < 8:
            if self.isVisible():
                self.hide()
            return
        resized = rect.size() != self.size()
        if rect != self.geometry():
            self.setGeometry(rect)
        newly_shown = not self.isVisible()
        if resized:
            # O Windows 10 às vezes perde o desfoque quando a janela cresce (painel
            # sem rolagem, campo de cidade abrindo): reaplica no novo tamanho.
            self.blur_on = False
        hwnd = int(self.winId())
        dpr = self.devicePixelRatioF()
        client = wintypes.RECT()
        if self.radius and user32.GetClientRect(hwnd, ctypes.byref(client)):
            key = (hwnd, client.right, client.bottom, dpr)
            if key != self.region_key:
                diameter = round(2 * self.radius * dpr)
                region = gdi32.CreateRoundRectRgn(0, 0, client.right, client.bottom, diameter, diameter)
                if region:
                    if user32.SetWindowRgn(hwnd, region, True):
                        self.region_key = key
                    else:
                        gdi32.DeleteObject(region)
        if newly_shown:
            self.show()
        if not self.blur_on:
            self.blur_on = enable_blur(hwnd)
        # Sempre logo abaixo do painel: ao ganhar foco o painel muda de ordem e o
        # desfoque ficava escondido até a próxima repintura (o fundo parecia transparente).
        self.stay_below(dock_hwnd)

    def stay_below(self, dock_hwnd: int) -> None:
        if self.isVisible():
            user32.SetWindowPos(int(self.winId()), dock_hwnd, 0, 0, 0, 0,
                                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)


class DisplayDevice(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD), ("name", wintypes.WCHAR * 32),
        ("description", wintypes.WCHAR * 128), ("state", wintypes.DWORD),
        ("device_id", wintypes.WCHAR * 128), ("registry_key", wintypes.WCHAR * 128),
    ]


_proto(user32.EnumDisplayDevicesW, wintypes.BOOL, wintypes.LPCWSTR, wintypes.DWORD,
       ctypes.POINTER(DisplayDevice), wintypes.DWORD)


def screen_preference_key(screen):
    if serial := screen.serialNumber().strip():
        return "|".join((screen.manufacturer(), screen.model(), serial)).casefold()
    display = screen.name()
    if re.fullmatch(r"DISPLAY\d+", display, re.IGNORECASE):
        display = '\\\\.\\' + display
    device = DisplayDevice(size=ctypes.sizeof(DisplayDevice))
    if user32.EnumDisplayDevicesW(display, 0, ctypes.byref(device), 1) and device.device_id:
        return device.device_id.casefold()
    return screen.name().casefold()


class DockGroup:
    """O que é comum a todos os docks (um por monitor, se "Mostrar em todas as
    telas" estiver ligado): configuração, itens e ícones. Os docks compartilham
    a mesma lista de itens, então o que muda num aparece nos outros.
    O dock da tela principal é o "líder": registra o atalho de teclado, procura
    atualizações e acompanha apps abertos e a Lixeira para todos."""

    def __init__(self) -> None:
        self.cfg = load_config()
        self._wallpapers = None
        self.provider = QFileIconProvider()
        self.icon_px = self.needed_icon_px()
        self.items = [make_item(a, self.provider, self.icon_px) for a in self.cfg["apps"]]
        self.forget_foreign_learning()
        if not self.cfg.get("trash_added"):
            # Primeira vez com a Lixeira: entra no fim, depois de um separador.
            if not any(it.is_trash for it in self.items):
                if self.items and not self.items[-1].is_sep:
                    self.items.append(Separator())
                self.items.append(TrashItem(self.icon_px))
            self.cfg["trash_added"] = True
            self.save()
        self.docks: list[Dock] = []
        self.top_bar = None
        self.welcome = None
        self._rebuild_timer: QTimer | None = None
        self.window_paths = {}
        self.app_window_handles = {}
        if DESKTOP_MODE:
            trash = next((item for item in self.items if item.is_trash), None) or TrashItem(self.icon_px)
            trash.fixed = True
            explorers = [item for item in self.items if self.is_explorer(item)]
            explorer = explorers[0] if explorers else DockItem(
                "Explorador de Arquivos", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "explorer.exe"),
                self.provider, self.icon_px,
            )
            explorer.fixed = True
            self.items = [item for item in self.items if not item.is_trash and item not in explorers]
            while self.items and self.items[0].is_sep:
                self.items.pop(0)
            while self.items and self.items[-1].is_sep:
                self.items.pop()
            self.start_item = SystemItem("Iniciar", self.icon_px)
            self.access_item = SystemItem("Acessibilidade", self.icon_px, accessibility=True)
            start_separator = Separator()
            self.end_separator = Separator()
            start_separator.fixed = self.end_separator.fixed = True
            self.items[:0] = [self.start_item, start_separator]
            self.items.extend((self.end_separator, explorer, self.access_item, trash))

    @staticmethod
    def is_explorer(item) -> bool:
        return isinstance(item, DockItem) and os.path.basename(item.target).casefold() == "explorer.exe"

    @property
    def leader(self) -> Dock | None:
        return self.docks[0] if self.docks else None

    def needed_icon_px(self) -> int:
        """Maior tamanho (em pixels reais) em que um ícone é desenhado: ampliado ou
        sendo arrastado, na tela de maior escala (125%, 150%...)."""
        dpr = max((s.devicePixelRatio() for s in QGuiApplication.screens()), default=1.0)
        biggest = float(self.cfg["icon_size"]) * max(float(self.cfg["magnification"]), 1.15)
        return math.ceil(biggest * dpr)

    def reload_icons(self) -> None:
        px = self.needed_icon_px()
        if px == self.icon_px:
            return
        self.icon_px = px
        for it in self.items:
            if not it.is_sep:
                it.reload_icon(self.provider, px)
        QTimer.singleShot(1000, trim_memory)

    def save(self) -> None:
        self.cfg["apps"] = [
            it.to_json() for it in self.items
            if not it.transient and (not it.fixed or it.is_trash)
        ]
        save_config(self.cfg)

    def wallpapers(self):
        if self._wallpapers is None:
            from wallpapers import WallpaperManager

            self._wallpapers = WallpaperManager(self, DATA_DIR / "wallpapers")
        return self._wallpapers

    def show_settings(self, page=None):
        window = getattr(self, "settings_window", None)
        if window is None:
            window = self.settings_window = SettingsWindow(self)
            # As Configurações (prévias de papel de parede inclusive) são a janela
            # mais pesada: depois de fechar, a memória volta ao Windows.
            window.destroyed.connect(lambda: (setattr(self, "settings_window", None), schedule_trim(1000)))
        elif page is None:
            window.rebuild()
        if page:
            window.show_page(page)
        window.show()
        window.setWindowState(window.windowState() & ~Qt.WindowMinimized)
        window.raise_()
        window.activateWindow()

    def show_welcome(self):
        if self.welcome is None:
            self.welcome = WelcomeDialog(self)
            self.welcome.finished.connect(self.finish_welcome)
        self.welcome.show()
        self.welcome.raise_()
        self.welcome.activateWindow()

    def finish_welcome(self, _result):
        self.welcome = None
        if not self.cfg["welcome_seen"]:
            self.cfg["welcome_seen"] = True
            self.save()

    # ---- um dock por tela ------------------------------------------------
    def dock_on_screen(self, screen):
        choices = self.cfg.get("dock_monitors") or {}
        default = self.cfg.get("all_screens") or screen is QGuiApplication.primaryScreen()
        return choices.get(screen_preference_key(screen), bool(default))

    def target_screens(self) -> list:
        primary = QGuiApplication.primaryScreen()
        screens = [s for s in QGuiApplication.screens() if isValid(s)]
        if primary in screens:
            screens.remove(primary)
            screens.insert(0, primary)
        return [s for s in screens if self.dock_on_screen(s)] or screens[:1]

    def top_bar_screen(self):
        key = self.cfg.get("top_bar_monitor")
        screens = [s for s in QGuiApplication.screens() if isValid(s)]
        primary = QGuiApplication.primaryScreen()
        return next((s for s in screens if key and screen_preference_key(s) == key),
                    primary if primary in screens else next(iter(screens), None))

    def set_dock_monitor(self, key, enabled):
        self.cfg.setdefault("dock_monitors", {})[key] = enabled
        self.save()
        self.rebuild()

    def set_top_bar_monitor(self, key):
        self.cfg["top_bar_monitor"] = key
        self.save()
        if self.top_bar is not None:
            self.top_bar.follow_screen(self.top_bar_screen())

    def focus_dock(self):
        screen = QGuiApplication.screenAt(QCursor.pos())
        dock = next((dock for dock in self.docks if dock.screen_ref is screen), self.leader)
        if dock is not None:
            dock.enter_keyboard_mode()

    def build(self) -> None:
        for screen in self.target_screens():
            dock = Dock(self, screen)
            self.docks.append(dock)
            dock.show()

    def close_docks(self) -> None:
        docks, self.docks = self.docks, []
        for dock in docks:
            dock.shutdown()

    def forget_foreign_learning(self) -> None:
        """Versões antigas podiam aprender o processo de outro item fixado (ex.: o
        ChatGPT abrindo o Brave para login). Esse processo nunca é do app que aprendeu."""
        apps = [item for item in self.items if isinstance(item, DockItem)]
        changed = False
        for item in apps:
            own = item.match_names - item.learned
            foreign = {name for name in item.learned
                       if name not in own and any(other is not item and name in other.match_names - other.learned
                              for other in apps)}
            if foreign:
                item.learned -= foreign
                item.match_names -= foreign
                changed = True
                log(f"{item.name}: deixou de reconhecer {', '.join(sorted(foreign))} (processo de outro item)")
        if changed:
            self.save()

    def rebuild(self) -> None:
        """Monitor ligado/desligado, tela principal trocada ou opção mudada: recria
        os docks (com um pequeno atraso, porque o Windows avisa várias vezes)."""
        if self._rebuild_timer is None:
            self._rebuild_timer = QTimer(singleShot=True, interval=700, timeout=self._do_rebuild)
        self._rebuild_timer.start()

    def _do_rebuild(self) -> None:
        self.close_docks()
        self.build()
        if self.top_bar is not None:
            self.top_bar.follow_screen(self.top_bar_screen())
        log(f"docks recriados: {len(self.docks)} tela(s)")

    def watch_screens(self) -> None:
        app = QGuiApplication.instance()
        app.screenAdded.connect(lambda s: (log(f"tela adicionada: {s.name()}"), self.rebuild()))
        app.screenRemoved.connect(lambda s: (log(f"tela removida: {s.name()}"), self.on_screen_removed(s)))
        app.primaryScreenChanged.connect(lambda s: (log(f"tela principal: {s.name()}"), self.rebuild()))

    def on_screen_removed(self, screen):
        # Qt invalidates the removed QScreen after this signal. Stop its
        # windows and timers now, before the debounced rebuild runs.
        for dock in tuple(self.docks):
            if dock.screen_ref is screen or not isValid(dock.screen_ref):
                self.retire_dock(dock)
        if self.top_bar is not None and (self.top_bar.screen is screen
                                         or not isValid(self.top_bar.screen)):
            next_screen = self.top_bar_screen()
            if next_screen is screen:
                next_screen = next((candidate for candidate in QGuiApplication.screens()
                                    if candidate is not screen and isValid(candidate)), None)
            self.top_bar.follow_screen(next_screen)
        self.rebuild()

    def retire_dock(self, dock):
        if dock in self.docks:
            self.docks.remove(dock)
            dock.shutdown()
            self.rebuild()

    # ---- avisar os outros docks ------------------------------------------
    def refresh(self, source: Dock | None = None) -> None:
        """Itens mudaram (adicionar, remover, reordenar...): redesenha os outros docks."""
        for dock in self.docks:
            if dock is not source:
                dock.reposition()
                dock.last_state = None

    def update_all(self) -> None:
        for dock in self.docks:
            dock.update()

    def set_forced(self, value: str | None) -> None:
        for dock in self.docks:
            dock.forced = value
            if value == "show" and not dock.isVisible():
                dock.reveal = 0.0
                dock.show()


class ThumbnailProperties(ctypes.Structure):
    _fields_ = [
        ("flags", wintypes.DWORD), ("destination", wintypes.RECT), ("source", wintypes.RECT),
        ("opacity", wintypes.BYTE), ("visible", wintypes.BOOL), ("client_only", wintypes.BOOL),
    ]


_proto(dwmapi.DwmRegisterThumbnail, ctypes.c_long, HWND, HWND, ctypes.POINTER(wintypes.HANDLE))
_proto(dwmapi.DwmQueryThumbnailSourceSize, ctypes.c_long, wintypes.HANDLE, ctypes.POINTER(wintypes.SIZE))
_proto(dwmapi.DwmUpdateThumbnailProperties, ctypes.c_long, wintypes.HANDLE,
       ctypes.POINTER(ThumbnailProperties))
_proto(dwmapi.DwmUnregisterThumbnail, ctypes.c_long, wintypes.HANDLE)


def register_thumbnail(destination, hwnd):
    handle = wintypes.HANDLE()
    if dwmapi.DwmRegisterThumbnail(int(destination.winId()), hwnd, ctypes.byref(handle)) != 0:
        return None
    size = wintypes.SIZE()
    if dwmapi.DwmQueryThumbnailSourceSize(handle, ctypes.byref(size)) == 0 and size.cx > 0 and size.cy > 0:
        return handle, QSize(size.cx, size.cy)
    dwmapi.DwmUnregisterThumbnail(handle)
    return None


def place_thumbnail(handle, destination, rect):
    scale = destination.devicePixelRatio()
    native_rect = wintypes.RECT(
        round(rect.x() * scale), round(rect.y() * scale),
        round((rect.x() + rect.width()) * scale), round((rect.y() + rect.height()) * scale),
    )
    props = ThumbnailProperties(0x01 | 0x04 | 0x08, native_rect, wintypes.RECT(), 255, True, False)
    return dwmapi.DwmUpdateThumbnailProperties(handle, ctypes.byref(props)) == 0


class WindowPeek(QWidget):
    def __init__(self, previews):
        super().__init__(previews, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_StyledBackground)
        self.setObjectName("windowPeek")
        self.setStyleSheet("QWidget#windowPeek { background: #25282e; border: 1px solid #555962; }")
        self.setWindowTitle("Prévia ampliada — Pingo Desk")
        self.setScreen(previews.dock.screen_ref)
        self.thumbnail = None

    def show_window(self, hwnd, screen, anchor_top):
        self.clear()
        margin = 6
        top_limit = screen.top() + 42
        bottom = anchor_top - 10
        available = QSize(round(screen.width() * 0.84), bottom - top_limit - 2 * margin)
        if available.height() < 120:
            return
        result = register_thumbnail(self, hwnd)
        if result is None:
            return

        handle, source = result
        image = source.scaled(available, Qt.KeepAspectRatio)
        frame = image + QSize(2 * margin, 2 * margin)
        self.setGeometry(screen.x() + (screen.width() - frame.width()) // 2,
                         bottom - frame.height(), frame.width(), frame.height())
        if not place_thumbnail(handle, self, QRect(QPoint(margin, margin), image)):
            dwmapi.DwmUnregisterThumbnail(handle)
            return
        self.thumbnail = handle
        self.show()

    def clear(self):
        self.hide()
        if self.thumbnail is not None:
            dwmapi.DwmUnregisterThumbnail(self.thumbnail)
            self.thumbnail = None


MONITORENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC,
                                     ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
_proto(user32.EnumDisplayMonitors, wintypes.BOOL, wintypes.HDC, ctypes.POINTER(wintypes.RECT),
       MONITORENUMPROC, wintypes.LPARAM)


def monitor_info(monitor):
    info = MONITORINFOEX()
    info.cbSize = ctypes.sizeof(info)
    return info if user32.GetMonitorInfoW(monitor, ctypes.byref(info)) else None


def monitor_label(info):
    for index, screen in enumerate(QGuiApplication.screens(), 1):
        if screen.name().casefold() == info.device.casefold():
            return f"Monitor {index}"
    number = re.search(r"DISPLAY(\d+)$", info.device, re.IGNORECASE)
    return f"Monitor {number[1]}" if number else info.device


def window_monitor_label(hwnd):
    info = monitor_info(user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST))
    return monitor_label(info) if info else "Monitor"


def other_window_monitors(hwnd):
    current = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    monitors = []

    @MONITORENUMPROC
    def collect(monitor, _dc, _rect, _data):
        if monitor != current and (info := monitor_info(monitor)):
            monitors.append((monitor_label(info), monitor))
        return True

    user32.EnumDisplayMonitors(None, None, collect, 0)
    return sorted(monitors)


def arrange_window(hwnd, side=None, destination=None):
    source = monitor_info(user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST))
    target = monitor_info(destination) if destination is not None else source
    if source is None or target is None:
        return False

    maximized = bool(user32.IsZoomed(hwnd))
    if maximized or user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    outer, frame = wintypes.RECT(), wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(outer)):
        return False
    if dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(frame), ctypes.sizeof(frame)) != 0:
        frame = outer

    work = target.rcWork
    if side:
        middle = work.left + (work.right - work.left) // 2
        x, right = (work.left, middle) if side == "left" else (middle, work.right)
        y, width, height = work.top, right - x, work.bottom - work.top
    else:
        width = min(frame.right - frame.left, work.right - work.left)
        height = min(frame.bottom - frame.top, work.bottom - work.top)
        x = max(work.left, min(work.right - width, work.left + frame.left - source.rcWork.left))
        y = max(work.top, min(work.bottom - height, work.top + frame.top - source.rcWork.top))

    moved = user32.SetWindowPos(hwnd, None, x + outer.left - frame.left,
                               y + outer.top - frame.top,
                               width + (outer.right - frame.right) + (frame.left - outer.left),
                               height + (outer.bottom - frame.bottom) + (frame.top - outer.top),
                               SWP_NOACTIVATE | 0x0004)  # SWP_NOZORDER
    if maximized and (not side or not moved):
        user32.ShowWindow(hwnd, SW_MAXIMIZE)
    return bool(moved)


class WindowPreviews(QWidget):
    def __init__(self, dock, item, windows, anchor):
        super().__init__(dock, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_StyledBackground)
        self.setObjectName("windowPreviews")
        self.setWindowTitle("Janelas — " + item.name)
        self.setStyleSheet("""
            QWidget#windowPreviews { background: #25282e; border: 1px solid #555962; border-radius: 9px; }
            QToolButton { color: #f4f5f7; background: #343841; border: 0; border-radius: 5px; }
            QToolButton:hover { background: #4b5361; }
            QLabel { color: #f4f5f7; font-size: 9pt; }
        """)
        self.dock, self.item, self.windows, self.anchor = dock, item, windows, anchor
        self.thumbnails = []
        self.page = 0
        self.page_size = max(1, min(4, (dock.screen_bounds.width() - 18) // 172))
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(9, 9, 9, 9)
        self.body = None
        self.peek = None
        self.peek_target = None
        self.peek_since = None
        self.preview_cards = []
        self.options_open = False
        self.close_buttons = []
        self.window_badges = {}
        self.active_window = None
        self.next_monitor_check = 0.0
        self.render_page()

    def clear_thumbnails(self):
        self.preview_cards.clear()
        self.close_buttons.clear()
        self.window_badges.clear()
        self.active_window = None
        self.next_monitor_check = 0.0
        self.peek_target = None
        self.peek_since = None
        self.release_peek()
        for thumbnail in self.thumbnails:
            dwmapi.DwmUnregisterThumbnail(thumbnail)
        self.thumbnails.clear()

    def render_page(self):
        self.clear_thumbnails()
        if self.body is not None:
            self.root.removeWidget(self.body)
            self.body.hide()
            self.body.deleteLater()
        self.body = QWidget()
        self.root.addWidget(self.body)
        body_layout = QVBoxLayout(self.body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        cards = QHBoxLayout()
        body_layout.addLayout(cards)
        targets = []
        start = self.page * self.page_size
        for hwnd in self.windows[start:start + self.page_size]:
            title = window_title(hwnd) or self.item.name
            button = QToolButton()
            button.setFixedSize(162, 120)
            button.setToolTip(title)
            button.setAccessibleName(title)
            self.preview_cards.append((button, hwnd))
            card = QVBoxLayout(button)
            card.setContentsMargins(6, 6, 6, 5)
            card.setSpacing(2)
            close = QToolButton(button)
            close.setText("×")
            close.setFixedSize(23, 23)
            close.setAccessibleName(f"Fechar janela: {title}")
            close.setToolTip("Fechar janela")
            close.setStyleSheet("QToolButton { background: #25282e; font-size: 12pt; }"
                                "QToolButton:hover { background: #ab3645; }")
            close.clicked.connect(lambda _checked=False, window=hwnd: self.request_close(window))
            header = QHBoxLayout()
            badge = QLabel()
            badge.setAttribute(Qt.WA_TransparentForMouseEvents)
            header.addWidget(badge)
            header.addStretch()
            header.addWidget(close)
            card.addLayout(header)
            self.close_buttons.append(close)
            self.window_badges[hwnd] = (badge, window_monitor_label(hwnd))
            image = QLabel()
            image.setAttribute(Qt.WA_TransparentForMouseEvents)
            image.setAlignment(Qt.AlignCenter)
            image.setPixmap(self.item.pixmap.scaled(38, 38, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            card.addWidget(image, 1)
            caption = QLabel()
            caption.setAttribute(Qt.WA_TransparentForMouseEvents)
            caption.setTextFormat(Qt.PlainText)
            caption.setText(caption.fontMetrics().elidedText(title, Qt.ElideRight, 150))
            card.addWidget(caption)
            cards.addWidget(button)
            button.clicked.connect(lambda _checked=False, window=hwnd: self.select(window))
            button.setContextMenuPolicy(Qt.CustomContextMenu)
            button.customContextMenuRequested.connect(
                lambda point, window=hwnd, card=button: self.window_options(window, card.mapToGlobal(point)))
            targets.append((hwnd, image))
        pages = math.ceil(len(self.windows) / self.page_size)
        if pages > 1:
            navigation = QHBoxLayout()
            body_layout.addLayout(navigation)
            for arrow, direction in (("‹", -1), ("›", 1)):
                button = QToolButton()
                button.setText(arrow)
                button.setAccessibleName("Página anterior" if direction < 0 else "Próxima página")
                button.setEnabled(0 <= self.page + direction < pages)
                button.clicked.connect(lambda _checked=False, step=direction: self.change_page(step))
                navigation.addWidget(button)
                if direction < 0:
                    navigation.addWidget(QLabel(f"{self.page + 1} / {pages}"), 1, Qt.AlignCenter)
        self.adjustSize()
        area = self.dock.screen_bounds
        x = min(max(area.left(), self.anchor.x() - self.width() // 2),
                area.right() - self.width() + 1)
        self.move(x, max(area.top(), self.anchor.y() - self.height() - 7))
        self.show()
        self.update_active_badges()
        for hwnd, image in targets:
            self.attach_thumbnail(hwnd, image)

    def attach_thumbnail(self, hwnd, image):
        result = register_thumbnail(self, hwnd)
        if result is None:
            return
        thumbnail, source = result
        size = source.scaled(image.size(), Qt.KeepAspectRatio)
        inset = QPoint((image.width() - size.width()) // 2, (image.height() - size.height()) // 2)
        if place_thumbnail(thumbnail, self, QRect(image.mapTo(self, inset), size)):
            self.thumbnails.append(thumbnail)
            image.clear()
            return
        dwmapi.DwmUnregisterThumbnail(thumbnail)

    def track_peek(self, global_pos, now):
        self.update_active_badges()
        hwnd = next((window for button, window in self.preview_cards
                     if button.rect().contains(button.mapFromGlobal(global_pos))), None)
        if any(button.rect().contains(button.mapFromGlobal(global_pos)) for button in self.close_buttons):
            hwnd = None
        if hwnd != self.peek_target:
            self.release_peek()
            self.peek_target = hwnd
            self.peek_since = now if hwnd is not None else None
        elif self.peek_since is not None and now - self.peek_since >= 0.32:
            self.peek_since = None
            self.show_peek(hwnd)

    def update_active_badges(self):
        active = user32.GetForegroundWindow() or 0
        now = time.monotonic()
        refresh_monitors = now >= self.next_monitor_check
        if active == self.active_window and not refresh_monitors:
            return
        if refresh_monitors:
            self.next_monitor_check = now + 0.5
        self.active_window = active
        for hwnd, (badge, monitor) in self.window_badges.items():
            if refresh_monitors:
                monitor = window_monitor_label(hwnd)
                self.window_badges[hwnd] = (badge, monitor)
            text = ("● " if hwnd == active else "") + monitor
            if badge.text() != text:
                badge.setText(text)
                badge.setStyleSheet("color: #a6d7ff;" if hwnd == active else "color: #c6cbd4;")
                badge.setToolTip("Janela ativa" if hwnd == active else monitor)

    def show_peek(self, hwnd):
        self.release_peek()
        self.peek = WindowPeek(self)
        self.peek.show_window(hwnd, self.dock.screen_bounds, self.geometry().top())
        if not self.peek.isVisible():
            self.release_peek()

    def release_peek(self):
        if self.peek is not None:
            self.peek.clear()
            self.peek.deleteLater()
            self.peek = None

    def hideEvent(self, event):
        self.clear_thumbnails()
        super().hideEvent(event)

    def select(self, hwnd):
        self.dock.close_previews()
        bring_to_front(hwnd)

    def window_options(self, hwnd, point):
        self.release_peek()
        self.peek_target = self.peek_since = None
        menu = QMenu(self)
        menu.setFont(self.font())
        menu.setStyleSheet(self.dock.pal["menu"])
        left = menu.addAction("Encaixar à esquerda")
        right = menu.addAction("Encaixar à direita")
        destinations = {}
        monitors = other_window_monitors(hwnd)
        if monitors:
            move = menu.addMenu("Mover para outro monitor")
            for label, monitor in monitors:
                destinations[move.addAction(label)] = monitor

        self.options_open = True
        try:
            action = menu.exec(point)
        finally:
            self.options_open = False
            menu.deleteLater()
            self.dock.preview_since = time.monotonic()

        if action in (left, right) or action in destinations:
            side = "left" if action == left else "right" if action == right else None
            if arrange_window(hwnd, side, destinations.get(action)):
                self.select(hwnd)

    def request_close(self, hwnd):
        self.release_peek()
        self.peek_target = self.peek_since = None
        self.dock.close_windows(self.item, [hwnd])

    def refresh_windows(self, windows):
        self.windows = windows
        self.page = min(self.page, (len(windows) - 1) // self.page_size)
        self.render_page()

    def change_page(self, step):
        self.page += step
        self.render_page()


class ShellFileInfo(ctypes.Structure):
    _fields_ = [
        ("icon", wintypes.HICON), ("icon_index", ctypes.c_int), ("attributes", wintypes.DWORD),
        ("display_name", wintypes.WCHAR * 260), ("type_name", wintypes.WCHAR * 80),
    ]


ole32 = ctypes.WinDLL("ole32")
_proto(ole32.CoInitializeEx, ctypes.c_long, ctypes.c_void_p, wintypes.DWORD)
_proto(ole32.CoUninitialize, None)
_proto(ole32.CoTaskMemFree, None, ctypes.c_void_p)
_proto(shell32.SHParseDisplayName, ctypes.c_long, wintypes.LPCWSTR, ctypes.c_void_p,
       ctypes.POINTER(ctypes.c_void_p), wintypes.DWORD, ctypes.c_void_p)
_proto(shell32.SHGetFileInfoW, ctypes.c_size_t, ctypes.c_void_p, wintypes.DWORD,
       ctypes.POINTER(ShellFileInfo), wintypes.UINT, wintypes.UINT)

advapi32 = ctypes.WinDLL("advapi32")
_proto(advapi32.OpenProcessToken, wintypes.BOOL, wintypes.HANDLE, wintypes.DWORD,
       ctypes.POINTER(wintypes.HANDLE))
_proto(advapi32.GetTokenInformation, wintypes.BOOL, wintypes.HANDLE, ctypes.c_int,
       ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD))
_proto(advapi32.ConvertSidToStringSidW, wintypes.BOOL, ctypes.c_void_p,
       ctypes.POINTER(wintypes.LPWSTR))
_proto(kernel32.LocalFree, ctypes.c_void_p, ctypes.c_void_p)


def current_user_sid():
    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), 0x0008, ctypes.byref(token)):
        return None  # TOKEN_QUERY
    try:
        length = wintypes.DWORD()
        advapi32.GetTokenInformation(token, 1, None, 0, ctypes.byref(length))  # TokenUser
        if not length.value:
            return None
        user = ctypes.create_string_buffer(length.value)
        if not advapi32.GetTokenInformation(token, 1, user, length, ctypes.byref(length)):
            return None
        sid = ctypes.cast(user, ctypes.POINTER(ctypes.c_void_p))[0]
        value = wintypes.LPWSTR()
        if advapi32.ConvertSidToStringSidW(sid, ctypes.byref(value)):
            try:
                return value.value
            finally:
                kernel32.LocalFree(ctypes.cast(value, ctypes.c_void_p))
        return None
    finally:
        kernel32.CloseHandle(token)


POPUP_COLORS = {
    "transparent": ("#272a31", 194, "#636a75", "#f4f5f7", "#525864", "#d0d9e7"),
    "black": ("#141414", 255, "#3a3a3a", "#f4f5f7", "#434343", "#dadada"),
    "white": ("#ffffff", 255, "#d5d9e0", "#252a32", "#dde1e7", "#67748a"),
    "glass": ("#343943", 157, "#717784", "#f4f5f7", "#646b79", "#d8e0ed"),
    "dock-dark": ("#242426", 196, "#626268", "#f5f5f5", "#55555b", "#d0d0d4"),
    "dock-light": ("#f6f6f8", 225, "#bcbcc1", "#252a32", "#d7d7dc", "#64646e"),
}


def surface_uses_dark_ink(surface):
    return surface in ("white", "dock-light")


class BarPopup(QWidget):
    corner_radius = 10

    def __init__(self, parent, flags):
        super().__init__(parent, flags | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.surface = "transparent"
        self.linked_blur = False
        self.frost = None

    def apply_surface(self, surface):
        self.surface = surface
        self.sync_frost()
        self.update()

    def sync_frost(self):
        # No Windows 11 o desfoque do DWM sai retangular (cantos retos atrás do
        # popup arredondado), como no dock: fica só a superfície translúcida.
        use_blur = self.surface == "glass" or (
            self.surface in ("dock-light", "dock-dark") and self.linked_blur)
        if use_blur and self.isVisible() and LEGACY_POPUP_BLUR_SUPPORTED:
            if self.frost is None:
                self.frost = BlurBehind(radius=self.corner_radius)
            self.frost.place(self.geometry(), int(self.winId()))
        elif self.frost is not None:
            self.frost.hide()

    def showEvent(self, event):
        super().showEvent(event)
        self.disable_native_frame()
        self.sync_frost()

    def paint_glass(self):
        light = surface_uses_dark_ink(self.surface)
        palette = THEMES["light" if light else "dark"]
        blurred = bool(self.frost and self.frost.isVisible() and self.frost.blur_on)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        paint_dock_surface(painter, QRectF(self.rect()), palette, blurred=blurred,
                           radius=self.corner_radius, opacity=None if blurred else 225 if light else 196)

    def disable_native_frame(self):
        """O DWM do Windows 11 desenha sombra e cantos retos em popups que recebem
        foco do teclado (ex.: campos de texto); a superfície arredondada é só nossa."""
        hwnd = int(self.winId())
        dwm = ctypes.windll.dwmapi
        for attribute, value in ((2, 1),    # DWMWA_NCRENDERING_POLICY = DWMNCRP_DISABLED
                                 (33, 1),   # DWMWA_WINDOW_CORNER_PREFERENCE = DONOTROUND
                                 (34, -2)): # DWMWA_BORDER_COLOR = DWMWA_COLOR_NONE
            data = ctypes.c_int(value)
            dwm.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(data), ctypes.sizeof(data))

    def hideEvent(self, event):
        if self.frost is not None:
            self.frost.close()
            self.frost.deleteLater()
            self.frost = None
        # Todo painel da barra some com widgets e ícones que só ele usou:
        # devolve ao Windows as páginas depois que o Qt apagar os filhos.
        QTimer.singleShot(250, trim_memory)
        super().hideEvent(event)

    def paintEvent(self, _event):
        if self.surface in ("glass", "dock-dark", "dock-light"):
            self.paint_glass()
            return
        background, alpha, border, *_ = POPUP_COLORS[self.surface]
        color = QColor(background)
        color.setAlpha(alpha)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setBrush(color)
        painter.setPen(QPen(QColor(border), 1))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5),
                                self.corner_radius, self.corner_radius)


def panel_control_colors(light):
    if light:
        return ("rgba(20, 29, 45, 14)", "rgba(20, 29, 45, 27)", "rgba(20, 29, 45, 42)")
    return ("rgba(255, 255, 255, 26)", "rgba(255, 255, 255, 44)", "rgba(255, 255, 255, 60)")


def panel_scrollbar_style(light):
    color = "28, 34, 45" if light else "255, 255, 255"
    return f"""
        QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px 0; }}
        QScrollBar::handle:vertical {{
            background: rgba({color}, 105); border-radius: 3px; margin: 0 2px; min-height: 24px;
        }}
        QScrollBar::handle:vertical:hover, QScrollBar::handle:vertical:pressed {{
            background: rgba({color}, 155);
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
    """


class StartAppDelegate(QStyledItemDelegate):
    def __init__(self, launcher):
        super().__init__(launcher.apps)
        self.launcher = launcher
        self.index = QPersistentModelIndex()
        self.progress = 1.0
        self.highlight = QVariantAnimation(self)
        self.highlight.setStartValue(0.0)
        self.highlight.setEndValue(1.0)
        self.highlight.setDuration(145)
        self.highlight.setEasingCurve(QEasingCurve.OutCubic)
        self.highlight.valueChanged.connect(self.update_progress)

    def move_highlight(self, index, *_args):
        persistent = QPersistentModelIndex(index)
        if persistent == self.index:
            return
        self.index = persistent
        self.highlight.stop()
        if self.launcher.isVisible() and popup_animations_enabled() and persistent.isValid():
            self.update_progress(0.0)
            self.highlight.start()
        else:
            self.update_progress(1.0)

    def update_progress(self, progress):
        self.progress = progress
        self.launcher.apps.viewport().update()

    def paint(self, painter, option, index):
        launcher = self.launcher
        selected = bool(option.state & QStyle.State_Selected)
        hovered = bool(option.state & QStyle.State_MouseOver)
        progress = 0.5 + 0.5 * self.progress if self.index == index else 1.0
        painter.save()
        if launcher.results_motion.state() == QVariantAnimation.Running:
            painter.setOpacity(0.58 + 0.42 * launcher.results_progress)
        if (selected or hovered) and index.flags() & Qt.ItemIsSelectable:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            color = QColor(CONTROL_ACCENT if selected else launcher.footer_color)
            color.setAlpha(round((95 if selected else 24) * progress))
            painter.setBrush(color)
            painter.drawRoundedRect(QRectF(option.rect).adjusted(1, 1, -3, -1), 8, 8)
        item = QStyleOptionViewItem(option)
        item.state &= ~(QStyle.State_Selected | QStyle.State_MouseOver | QStyle.State_HasFocus)
        super().paint(painter, item, index)
        painter.restore()


class StartAppTree(QTreeWidget):
    def drawBranches(self, painter, rect, index):
        if not index.data(Qt.UserRole + 1) or not self.model().hasChildren(index):
            return
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        color = QColor(Qt.white) if self.selectionModel().isSelected(index) else self.palette().color(QPalette.Text)
        color.setAlpha(130)
        painter.setPen(QPen(color, 1.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        x, y = rect.right() - self.indentation() / 2, rect.center().y()
        path = QPainterPath()
        if self.isExpanded(index):
            path.moveTo(x - 3, y - 1.5)
            path.lineTo(x, y + 1.5)
            path.lineTo(x + 3, y - 1.5)
        else:
            path.moveTo(x - 1.5, y - 3)
            path.lineTo(x + 1.5, y)
            path.lineTo(x - 1.5, y + 3)
        painter.drawPath(path)
        painter.restore()


class StartAccountButton(QToolButton):
    """Conta no rodapé do Iniciar: avatar redondo, nome e seta, sem fundo em
    repouso; o realce aparece só com o mouse ou o foco do teclado."""

    avatar_size = 24
    padding_x = 8
    gap = 8
    chevron_gap = 5
    chevron_width = 5
    max_width = 210

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.full_name = ""
        self.avatar = QPixmap()
        self.ink = QColor("#ffffff")
        self.highlight = QColor(255, 255, 255, 20)
        self.progress = 0.0
        self.motion = QVariantAnimation(self)
        self.motion.setDuration(150)
        self.motion.setEasingCurve(QEasingCurve.OutCubic)
        self.motion.valueChanged.connect(self.set_progress)
        self.setAttribute(Qt.WA_Hover)

    def name_font(self) -> QFont:
        font = QFont(self.font())
        font.setPixelSize(13)
        font.setWeight(QFont.Medium)
        return font

    def chrome_width(self) -> int:
        return 2 * self.padding_x + self.avatar_size + self.gap + self.chevron_gap + self.chevron_width + 2

    def set_profile(self, name: str, avatar: QPixmap) -> None:
        self.full_name = name
        self.avatar = avatar
        natural = QFontMetrics(self.name_font()).horizontalAdvance(name)
        self.setFixedSize(min(self.max_width, self.chrome_width() + natural), 34)
        self.update()

    def set_colors(self, ink: QColor, highlight: QColor) -> None:
        self.ink, self.highlight = QColor(ink), QColor(highlight)
        self.update()

    def set_progress(self, value: float) -> None:
        self.progress = value
        self.update()

    def animate_hover(self, target: float) -> None:
        self.motion.stop()
        if not popup_animations_enabled():
            self.set_progress(target)
            return
        self.motion.setStartValue(self.progress)
        self.motion.setEndValue(target)
        self.motion.start()

    def event(self, event: QEvent) -> bool:
        kind = event.type()
        if kind in (QEvent.HoverEnter, QEvent.FocusIn):
            self.animate_hover(1.0)
        elif kind in (QEvent.HoverLeave, QEvent.FocusOut) and not (self.underMouse() or self.hasFocus()):
            self.animate_hover(0.0)
        return super().event(event)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if self.progress > 0.01 or self.isDown():
            fill = QColor(self.highlight)
            fill.setAlphaF(fill.alphaF() * (1.4 if self.isDown() else self.progress))
            painter.setPen(Qt.NoPen)
            painter.setBrush(fill)
            painter.drawRoundedRect(rect, 10, 10)
        if self.hasFocus() and self.focusReason_keyboard():
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor(10, 132, 255, 160), 1.2))
            painter.drawRoundedRect(rect, 10, 10)
        size = self.avatar_size
        circle = QRectF(self.padding_x, (self.height() - size) / 2, size, size)
        if not self.avatar.isNull():
            painter.drawPixmap(circle, self.avatar, QRectF(self.avatar.rect()))
        ring = QColor(self.ink)
        ring.setAlpha(41)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(ring, 1))
        painter.drawEllipse(circle.adjusted(0.5, 0.5, -0.5, -0.5))
        font = self.name_font()
        painter.setFont(font)
        name_ink = QColor(self.ink)
        name_ink.setAlpha(235)
        painter.setPen(name_ink)
        left = circle.right() + self.gap
        available = self.width() - left - self.padding_x - self.chevron_gap - self.chevron_width - 2
        name = painter.fontMetrics().elidedText(self.full_name, Qt.ElideRight, max(0, int(available)))
        painter.drawText(QRectF(left, 0, available, self.height()), Qt.AlignLeft | Qt.AlignVCenter, name)
        chevron = QColor(self.ink)
        chevron.setAlpha(115 + round(60 * self.progress))
        painter.setPen(QPen(chevron, 1.3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        x = left + painter.fontMetrics().horizontalAdvance(name) + self.chevron_gap + 2 * self.progress
        y = self.height() / 2
        arrow = QPainterPath(QPointF(x, y - 3.5))
        arrow.lineTo(x + 3.5, y)
        arrow.lineTo(x, y + 3.5)
        painter.drawPath(arrow)

    def focusReason_keyboard(self) -> bool:
        return not self.underMouse()


class DockMenuStyle(QProxyStyle):
    def pixelMetric(self, metric, option=None, widget=None):
        if metric == QStyle.PM_MenuPanelWidth:
            return 0
        if metric == QStyle.PM_MenuHMargin:
            return 15
        if metric == QStyle.PM_MenuVMargin:
            return 16
        return super().pixelMetric(metric, option, widget)

    def sizeFromContents(self, kind, option, size, widget=None):
        if kind == QStyle.CT_MenuItem:
            if option.menuItemType == QStyleOptionMenuItem.Separator:
                return QSize(10, 11)
            label, _, shortcut = option.text.partition("\t")
            width = option.fontMetrics.horizontalAdvance(label.replace("&&", "&"))
            trailing = max(option.reservedShortcutWidth, option.fontMetrics.horizontalAdvance(shortcut))
            if trailing:
                trailing += 20
            if option.menuItemType == QStyleOptionMenuItem.SubMenu:
                trailing = max(trailing, 19)
            if (getattr(widget, "icon_column", False) or not option.icon.isNull()
                    or option.checkType != QStyleOptionMenuItem.NotCheckable):
                width += 23
            return QSize(width + trailing + 24, 30)
        return super().sizeFromContents(kind, option, size, widget)

    def styleHint(self, hint, option=None, widget=None, result=None):
        if hint == QStyle.SH_Menu_Scrollable:
            return 1
        return super().styleHint(hint, option, widget, result)

    def drawPrimitive(self, element, option, painter, widget=None):
        if element in (QStyle.PE_PanelMenu, QStyle.PE_FrameMenu) or (
                element == QStyle.PE_Widget and isinstance(widget, DockContextMenu)):
            return
        super().drawPrimitive(element, option, painter, widget)

    def drawControl(self, element, option, painter, widget=None):
        if element == QStyle.CE_MenuItem and isinstance(widget, DockContextMenu):
            widget.paint_row(painter, option)
        elif element != QStyle.CE_MenuEmptyArea:
            super().drawControl(element, option, painter, widget)


class DockMenuDismissal(QWidget):
    """Uma imagem de saída sem foco ou captura do mouse, após o QMenu fechar."""

    duration = 165

    def __init__(self, parent, geometry, pixmap, origin, frost):
        super().__init__(parent, Qt.Tool | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint
                         | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput
                         | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.picture = pixmap
        self.frost = frost
        self.origin = origin
        self.progress = 1.0
        self.setGeometry(geometry)
        self.animation = QVariantAnimation(self)
        self.animation.setDuration(self.duration)
        self.animation.setStartValue(1.0)
        self.animation.setEndValue(0.0)
        self.animation.setEasingCurve(QEasingCurve.OutCubic)
        self.animation.valueChanged.connect(self.animate)
        self.animation.finished.connect(self.close)
        self.show()
        if self.frost is not None:
            self.destroyed.connect(self.frost.deleteLater)
            self.frost.stay_below(int(self.winId()))
        self.animation.start()

    def animate(self, progress):
        self.progress = progress
        if self.frost is not None:
            self.frost.setWindowOpacity(progress)
        self.update()

    def closeEvent(self, event):
        if self.frost is not None:
            self.frost.close()
            self.frost.deleteLater()
            self.frost = None
        super().closeEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setOpacity(self.progress)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.translate(self.origin)
        scale = 0.95 + 0.05 * self.progress
        painter.scale(scale, scale)
        painter.translate(-self.origin)
        painter.drawPixmap(QPoint(), self.picture)


class DockContextMenu(QMenu):
    corner_radius = 14

    def __init__(self, parent, *, light=False):
        super().__init__(parent)
        self.setWindowFlags(self.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setSeparatorsCollapsible(True)
        font = QFont(self.font())
        font.setPixelSize(13)
        self.setFont(font)
        style = parent.style() if isinstance(parent, DockContextMenu) else DockMenuStyle()
        if not isinstance(parent, DockContextMenu):
            style.setParent(self)
        self.setStyle(style)
        self.light = light
        self.icon_column = False
        self.menu_bounds = None
        self.glass, self.rim = control_glass_colors(light)
        if not light:
            self.glass.setAlpha(189)
        self.ink = QColor("#252a32" if light else "#f2f2f5")
        self.secondary = QColor("#535a68" if light else "#a7a7b4")
        self.danger = QColor("#a72420" if light else "#ff8a82")
        self.frost = None
        self.skip_dismissal = False
        self.invocation = None
        self.scale_origin = QPointF()
        self.open_progress = 1.0
        self.last_pressed = None
        self.highlighted = None
        self.previous_highlights = {}
        self.highlight_progress = 1.0
        self.highlight_motion = QVariantAnimation(self)
        self.highlight_motion.setDuration(135)
        self.highlight_motion.setEasingCurve(QEasingCurve.OutCubic)
        self.highlight_motion.setStartValue(0.0)
        self.highlight_motion.setEndValue(1.0)
        self.highlight_motion.valueChanged.connect(self.update_hover_progress)
        self.hovered.connect(self.highlight_action)
        self.entry = QVariantAnimation(self)
        self.entry.setDuration(175)
        curve = QEasingCurve(QEasingCurve.BezierSpline)
        curve.addCubicBezierSegment(QPointF(0.16, 1), QPointF(0.3, 1), QPointF(1, 1))
        self.entry.setEasingCurve(curve)
        self.entry.setStartValue(0.0)
        self.entry.setEndValue(1.0)
        self.entry.valueChanged.connect(self.update_entry)

    def addMenu(self, *args):
        if len(args) == 1 and isinstance(args[0], QMenu):
            return super().addMenu(*args)
        submenu = DockContextMenu(self, light=self.light)
        submenu.icon_column = self.icon_column
        submenu.setTitle(args[-1])
        if len(args) == 2:
            submenu.setIcon(args[0])
        super().addMenu(submenu)
        return submenu

    def popup_at(self, point, area):
        self.menu_bounds = QRect(area)
        self.popup(self.menu_point(point, self.menu_bounds))

    def exec_at(self, point):
        screen = QGuiApplication.screenAt(point) or self.screen()
        return self.exec(self.menu_point(point, screen.availableGeometry()))

    def menu_point(self, point, area):
        self.invocation = QPoint(point)
        size = self.sizeHint()
        x = point.x() if point.x() + size.width() <= area.right() + 1 else point.x() - size.width()
        y = point.y() if point.y() + size.height() <= area.bottom() + 1 else point.y() - size.height()
        x = max(area.left(), min(x, area.right() + 1 - size.width()))
        y = max(area.top(), min(y, area.bottom() + 1 - size.height()))
        return QPoint(x, y)

    def showEvent(self, event):
        super().showEvent(event)
        parent = self.parentWidget()
        if self.menu_bounds is None and isinstance(parent, DockContextMenu):
            self.menu_bounds = parent.menu_bounds
        if self.menu_bounds is not None:
            area = self.menu_bounds
            self.resize(min(self.width(), area.width()), min(self.height(), area.height()))
            self.move(max(area.left(), min(self.x(), area.right() + 1 - self.width())),
                      max(area.top(), min(self.y(), area.bottom() + 1 - self.height())))
        BarPopup.disable_native_frame(self)
        if self.invocation is None:
            parent = self.parentWidget()
            edge = 0 if self.x() >= parent.x() else self.width()
            self.scale_origin = QPointF(edge, 10)
        else:
            local = self.mapFromGlobal(self.invocation)
            self.scale_origin = QPointF(max(0, min(local.x(), self.width())),
                                       max(0, min(local.y(), self.height())))
        if popup_animations_enabled():
            self.update_entry(0.0)
            self.entry.start()
        else:
            self.update_entry(1.0)

    def glass_rect(self):
        return QRectF(self.rect()).adjusted(9.5, 8.5, -9.5, -10.5)

    def update_entry(self, progress):
        self.open_progress = progress
        self.setWindowOpacity(progress)
        if self.isVisible():
            if self.frost is None:
                self.frost = BlurBehind(radius=self.corner_radius)
            # A opacidade vem antes de place(), que mostra a janela; e o desfoque fica no
            # tamanho final: mudar a região a cada quadro força o DWM a recompor o vidro.
            self.frost.setWindowOpacity(progress)
            rect = self.glass_rect().toAlignedRect()
            self.frost.place(QRect(self.mapToGlobal(rect.topLeft()), rect.size()), int(self.winId()))
        self.update()

    def transformed_rect(self, rect):
        scale = 0.95 + 0.05 * self.open_progress
        origin = self.scale_origin
        return QRectF(origin + (rect.topLeft() - origin) * scale, rect.size() * scale)

    def transform(self, painter):
        scale = 0.95 + 0.05 * self.open_progress
        painter.translate(self.scale_origin)
        painter.scale(scale, scale)
        painter.translate(-self.scale_origin)

    def dismissal_skipped(self):
        menu = self
        while isinstance(menu, DockContextMenu):
            if menu.skip_dismissal:
                return True
            menu = menu.parentWidget()
        return False

    def spawn_dismissal(self, bake=False):
        if (not popup_animations_enabled() or self.open_progress <= 0.35 or not self.isVisible()
                or QApplication.closingDown()):
            return
        parent = self.parentWidget()
        while isinstance(parent, DockContextMenu):
            parent = parent.parentWidget()
        if parent is not None and parent.isVisible():
            image = self.grab()
            if not image.isNull():
                frost, self.frost = self.frost, None
                if not bake:
                    # Já escondido: a tela não tem mais o vidro para capturar.
                    DockMenuDismissal(parent, self.geometry(), image, self.scale_origin, frost)
                    return
                if frost is not None:
                    # O desfoque do DWM some assim que a janela dele perde opacidade total;
                    # esmaecê-lo junto com a imagem fazia o vidro "estourar" no 1º quadro.
                    # A imagem de saída leva o vidro já desfocado, capturado da tela.
                    self.bake_frost(image)
                DockMenuDismissal(parent, self.geometry(), image, self.scale_origin, None)
                if frost is not None:
                    frost.close()
                    frost.deleteLater()

    def bake_frost(self, image):
        screen = self.screen()
        rect = self.glass_rect()
        origin = self.mapToGlobal(rect.topLeft().toPoint()) - screen.geometry().topLeft()
        shot = screen.grabWindow(0, origin.x(), origin.y(), math.ceil(rect.width()), math.ceil(rect.height()))
        if shot.isNull():
            return
        painter = QPainter(image)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(rect, self.corner_radius, self.corner_radius)
        painter.setClipPath(path)
        painter.setCompositionMode(QPainter.CompositionMode_Source)
        painter.drawPixmap(QRectF(rect.left(), rect.top(), math.ceil(rect.width()), math.ceil(rect.height())),
                           shot, QRectF(shot.rect()))
        painter.end()

    def dismiss_chain(self):
        # Ao escolher um item, o Qt esconde toda a cadeia de menus antes de qualquer
        # hideEvent; a imagem de saída criada só depois deixava um quadro vazio (piscar).
        # Criamos as imagens enquanto os menus ainda estão visíveis, da raiz ao submenu.
        chain = []
        menu = self
        while isinstance(menu, DockContextMenu):
            chain.append(menu)
            menu = menu.parentWidget()
        for menu in reversed(chain):
            if not menu.skip_dismissal:
                menu.spawn_dismissal(bake=True)
                menu.skip_dismissal = True

    def triggers_on(self, action):
        return action is not None and action.isEnabled() and not action.isSeparator() and action.menu() is None

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space) and self.triggers_on(self.activeAction()):
            self.dismiss_chain()
        elif event.key() == Qt.Key_Escape and not self.skip_dismissal:
            self.spawn_dismissal(bake=True)
            self.skip_dismissal = True
        super().keyPressEvent(event)

    def hideEvent(self, event):
        self.entry.stop()
        self.highlight_motion.stop()
        if not self.dismissal_skipped():
            self.spawn_dismissal()
        if self.frost is not None:
            self.frost.close()
            self.frost.deleteLater()
            self.frost = None
        self.last_pressed = None
        self.highlighted = None
        self.previous_highlights.clear()
        self.highlight_progress = 1.0
        super().hideEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        clear_menu_surface(painter, event.rect())
        painter.setRenderHint(QPainter.Antialiasing)
        self.transform(painter)
        paint_glass_panel(painter, self.glass_rect(), self.corner_radius, self.glass, self.rim)
        painter.end()
        super().paintEvent(event)

    def highlight_level(self, action):
        previous = self.previous_highlights.get(action, 0.0)
        return previous + (float(action is self.highlighted) - previous) * self.highlight_progress

    def highlight_action(self, action):
        if self.frost is not None:
            order_menu_backdrop(self, self.frost)
        if action is self.highlighted:
            return
        self.highlight_motion.stop()
        self.previous_highlights = {candidate: weight for candidate in self.actions()
                                    if (weight := self.highlight_level(candidate)) > 0.01}
        self.highlighted = action
        if popup_animations_enabled():
            self.update_hover_progress(0.0)
            self.highlight_motion.start()
        else:
            self.update_hover_progress(1.0)

    def update_hover_progress(self, progress):
        self.highlight_progress = progress
        self.update()

    def leaveEvent(self, event):
        current = self.activeAction()
        if current is None or current.menu() is None:
            self.highlight_action(None)
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        point = event.globalPosition().toPoint()
        menu, inside = self, False
        while isinstance(menu, DockContextMenu):
            inside = inside or (menu.isVisible() and menu.geometry().contains(point))
            menu = menu.parentWidget()
        if not inside:
            # Clique fora fecha toda a cadeia: capturamos a saída antes do Qt esconder.
            self.dismiss_chain()
        if event.button() == Qt.LeftButton:
            self.last_pressed = self.actionAt(event.position().toPoint())
            self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        self.last_pressed = None
        self.update()
        if event.button() == Qt.LeftButton and self.triggers_on(self.actionAt(event.position().toPoint())):
            self.dismiss_chain()
        super().mouseReleaseEvent(event)

    def paint_row(self, painter, option):
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        self.transform(painter)
        rect = QRectF(option.rect)
        if option.menuItemType == QStyleOptionMenuItem.Separator:
            painter.fillRect(QRectF(rect.left() + 8, rect.center().y(), rect.width() - 16, 1), self.rim)
            painter.restore()
            return
        label, _, shortcut = option.text.partition("\t")
        action = self.actionAt(option.rect.center())
        enabled = bool(option.state & QStyle.State_Enabled)
        destructive = action is not None and bool(action.property("dockDanger"))
        strength = self.highlight_level(action) if enabled and action is not None else 0.0
        if self.last_pressed is action and action is not None and popup_animations_enabled():
            painter.translate(rect.center())
            painter.scale(0.98, 0.98)
            painter.translate(-rect.center())
        if strength:
            fill = QColor("#ff453a") if destructive else QColor("#0a84ff")
            fill.setAlpha(round(strength * (46 if destructive else 70)))
            painter.setBrush(fill)
            painter.setPen(Qt.NoPen)
            painter.drawRoundedRect(rect.adjusted(0, 1, 0, -1), 8, 8)

        text_left = rect.left() + 11
        if option.checked:
            pen = QPen(self.ink, 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
            painter.setPen(pen)
            x, y = text_left + 2, rect.center().y()
            painter.drawPolyline([QPointF(x, y), QPointF(x + 4, y + 3), QPointF(x + 10, y - 4)])
        elif not option.icon.isNull() and option.checkType == QStyleOptionMenuItem.NotCheckable:
            # Um item marcável desligado fica vazio: o ícone ali seria lido como marca.
            icon = QRect(round(text_left), round(rect.center().y() - 8), 16, 16)
            option.icon.paint(painter, icon, Qt.AlignCenter, QIcon.Normal if enabled else QIcon.Disabled)
        if self.icon_column or not option.icon.isNull() or option.checkType != QStyleOptionMenuItem.NotCheckable:
            text_left += 23
        ink = self.danger if destructive else self.ink if enabled else self.secondary
        painter.setFont(option.font)
        painter.setPen(ink)
        trailing = rect.right() - 11
        if option.menuItemType == QStyleOptionMenuItem.SubMenu:
            x, y = trailing - 3, rect.center().y()
            painter.setPen(QPen(self.secondary, 1.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.drawPolyline([QPointF(x - 2, y - 4), QPointF(x + 2, y), QPointF(x - 2, y + 4)])
            trailing -= 16
        elif shortcut:
            font = QFont(option.font)
            font.setPixelSize(12)
            painter.setFont(font)
            painter.setPen(self.secondary)
            width = painter.fontMetrics().horizontalAdvance(shortcut)
            painter.drawText(QRectF(trailing - width, rect.top(), width, rect.height()),
                             Qt.AlignRight | Qt.AlignVCenter, shortcut)
            trailing -= max(width, option.reservedShortcutWidth) + 12
        painter.setPen(ink)
        painter.setFont(option.font)
        text_rect = QRectF(text_left, rect.top(), max(0, trailing - text_left), rect.height())
        shown = painter.fontMetrics().elidedText(label.replace("&&", "&"), Qt.ElideRight, int(text_rect.width()))
        painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, shown)
        painter.restore()


class DesktopMenuController(QObject):
    def __init__(self, group):
        super().__init__()
        self.group = group
        self.menu = None
        self.closed = False
        self.hook = desktop_menu.DesktopMouseHook(self.open)
        if not self.hook.hook:
            log("não foi possível instalar o menu da área de trabalho")

    def close(self):
        self.closed = True
        self.hook.close()
        if self.menu is not None:
            self.menu.close()

    def open(self, target):
        if self.closed:
            return
        view, icons, x, y = target
        if desktop_menu.desktop_window(wintypes.POINT(x, y)) != (view, icons):
            return
        name, left, top = desktop_menu.monitor_position(x, y)
        screens = QGuiApplication.screens()
        screen = next((screen for screen in screens if screen.name().casefold() == name.casefold()), None)
        if screen is None and name:
            # O Qt pode usar o nome comercial do monitor em vez de DISPLAYn.
            # No Windows, a origem do monitor é mantida ao aplicar a escala do Qt.
            native_origin = QPoint(left, top)
            screen = next((screen for screen in screens if screen.geometry().topLeft() == native_origin), None)
        if screen is None:
            desktop_menu.open_native_menu(*target)
            return
        owner = next((dock for dock in self.group.docks if dock.screen_ref is screen), self.group.leader)
        if owner is None:
            desktop_menu.open_native_menu(*target)
            return
        if self.menu is not None:
            # O menu novo entra no mesmo lugar: a saída animada do antigo só piscaria por cima.
            self.menu.skip_dismissal = True
            self.menu.close()
        origin = screen.geometry().topLeft()
        scale = screen.devicePixelRatio()
        point = origin + QPoint(round((x - left) / scale), round((y - top) / scale))
        area = QRect(screen.availableGeometry())
        bar = self.group.top_bar
        if bar is not None and bar.screen is screen and bar.isVisible():
            area.setTop(max(area.top(), bar.geometry().bottom() + 1))
        if owner.screen_ref is screen and owner.isVisible() and owner.reveal > 0.5:
            panel = owner.layout()[0]
            area.setBottom(min(area.bottom(), owner.mapToGlobal(QPoint(0, math.floor(panel.top()))).y() - 1))
        if area.isEmpty():
            desktop_menu.open_native_menu(*target)
            return
        try:
            folder = desktop_menu.desktop_folder()
        except OSError:
            desktop_menu.open_native_menu(*target)
            return

        menu = self.menu = self.build(owner, folder, target)
        def forget():
            if self.menu is menu:
                self.menu = None
            menu.deleteLater()
            schedule_trim(1500)  # ícones e a imagem da saída animada do menu

        menu.aboutToHide.connect(forget)
        menu.popup_at(point, area)

    @staticmethod
    def icon(glyph, light):
        pixmap = QPixmap(32, 32)
        pixmap.setDevicePixelRatio(2)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        face = QFont("Segoe MDL2 Assets")
        face.setPixelSize(15)
        painter.setFont(face)
        painter.setPen(QColor("#333945" if light else "#f1f2f5"))
        painter.drawText(QRectF(0, 0, 16, 16), Qt.AlignCenter, glyph)
        painter.end()
        return QIcon(pixmap)

    def build(self, owner, folder, target):
        light = owner.theme_name == "light"
        menu = DockContextMenu(owner, light=light)
        menu.icon_column = True

        def action(container, glyph, text, callback):
            cmd = container.addAction(self.icon(glyph, light), text)
            cmd.triggered.connect(lambda _checked=False: self.run(owner, callback))
            return cmd

        action(menu, "", "Nova pasta", lambda: self.new_item(folder, "Nova pasta", "", True))
        new = menu.addMenu(self.icon("", light), "Novo")
        action(new, "", "Documento de texto", lambda: self.new_item(folder, "Novo documento de texto", ".txt"))
        action(new, "", "Atalho para arquivo…", lambda: self.pick_shortcut(owner, folder))
        action(new, "", "Atalho para pasta…", lambda: self.pick_shortcut(owner, folder, directory=True))

        arrange = menu.addMenu(self.icon("", light), "Organizar e exibir")
        try:
            flags, size = desktop_menu.desktop_layout()
        except OSError:
            flags, size = None, None
        sizes = arrange.addMenu("Tamanho dos ícones")
        if size is not None:
            closest = min((32, 48, 96), key=lambda value: abs(value - size))
        else:
            closest = None
        for label, extent in (("Pequenos", 32), ("Médios", 48), ("Grandes", 96)):
            choice = action(sizes, "", label, lambda value=extent: self.after_close(
                owner, lambda: desktop_menu.change_icon_size(value)))
            choice.setCheckable(True)
            choice.setChecked(closest == extent)
        for label, flag, invert in (("Alinhar à grade", desktop_menu.SNAP_TO_GRID, False),
                                     ("Mostrar ícones da área de trabalho", desktop_menu.NO_ICONS, True)):
            enabled = bool(flags and flags & flag)
            choice = action(arrange, "", label, lambda key=flag, state=not enabled: self.after_close(
                owner, lambda: desktop_menu.change_flag(key, state)))
            choice.setCheckable(True)
            choice.setChecked(flags is not None and (enabled != invert))
            choice.setEnabled(flags is not None)
        action(menu, "", "Atualizar", lambda: self.refresh_after_close(owner))
        menu.addSeparator()

        clipboard = QApplication.clipboard().mimeData()
        files = tuple(Path(url.toLocalFile()) for url in clipboard.urls() if url.isLocalFile()) if clipboard else ()
        effect = bytes(clipboard.data('application/x-qt-windows-mime;value="Preferred DropEffect"')) if clipboard else b""
        moving = bool(int.from_bytes(effect[:4], "little") & 2)
        action(menu, "", "Colar", lambda: self.paste(folder, files, moving)).setEnabled(bool(files))
        action(menu, "", "Colar atalho", lambda: self.paste_shortcuts(folder, files)).setEnabled(bool(files))
        menu.addSeparator()

        action(menu, "", "Abrir no Terminal", lambda: self.open_terminal(folder))
        code = self.find_code()
        action(menu, "", "Abrir com VS Code",
               lambda: self.open_code(code, folder)).setEnabled(code is not None)
        menu.addSeparator()

        action(menu, "", "Alterar papel de parede…", lambda: self.group.show_settings("wallpaper"))
        action(menu, "", "Configurações do Pingo Desk…", self.group.show_settings)
        action(menu, "", "Configurações de exibição", lambda: os.startfile("ms-settings:display"))
        menu.addSeparator()
        action(menu, "", "Mais opções (Windows)",
               lambda: QTimer.singleShot(170 if popup_animations_enabled() else 0,
                                         lambda: desktop_menu.open_native_menu(*target)))
        return menu

    @staticmethod
    def run(owner, callback):
        try:
            callback()
        except OSError as error:
            QMessageBox.warning(owner, "Área de Trabalho", str(error))

    @staticmethod
    def name_candidate(folder, name, suffix, index):
        return folder / (f"{name} ({index}){suffix}" if index > 1 else f"{name}{suffix}")

    def new_item(self, folder, name, suffix, is_directory=False):
        for index in range(1, 10000):
            path = self.name_candidate(folder, name, suffix, index)
            try:
                if is_directory:
                    path.mkdir()
                else:
                    path.touch(exist_ok=False)
            except FileExistsError:
                continue
            os.startfile("explorer.exe", arguments=f'/select,"{path}"')
            return
        raise OSError("Não foi possível criar um nome disponível.")

    def pick_shortcut(self, owner, folder, *, directory=False):
        if directory:
            path = QFileDialog.getExistingDirectory(owner, "Escolher pasta para o atalho", str(folder))
        else:
            path, _ = QFileDialog.getOpenFileName(owner, "Escolher arquivo para o atalho", str(folder))
        if path:
            self.paste_shortcuts(folder, [Path(path)], reveal=True)

    def paste_shortcuts(self, folder, files, *, reveal=False):
        for source in files:
            if not source.exists():
                continue
            for index in range(1, 10000):
                name = source.name if source.is_dir() else source.stem
                path = self.name_candidate(folder, name, ".lnk", index)
                if not path.exists():
                    desktop_menu.create_shortcut(source, path)
                    if reveal:
                        os.startfile("explorer.exe", arguments=f'/select,"{path}"')
                    break
            else:
                raise OSError("Não foi possível criar um nome disponível para o atalho.")

    @staticmethod
    def paste(folder, files, moving):
        paths = [str(path) for path in files if path.exists()]
        if not paths:
            return
        sources = ctypes.create_unicode_buffer("\0".join(paths) + "\0\0")
        destination = ctypes.create_unicode_buffer(str(folder) + "\0\0")
        operation = SHFILEOPSTRUCTW(wFunc=1 if moving else 2, fFlags=FOF_ALLOWUNDO)
        operation.pFrom = ctypes.cast(sources, wintypes.LPCWSTR)
        operation.pTo = ctypes.cast(destination, wintypes.LPCWSTR)
        status = shell32.SHFileOperationW(ctypes.byref(operation))
        if status and not operation.fAnyOperationsAborted:
            raise OSError("O Explorer não conseguiu colar os arquivos.")

    @staticmethod
    def open_terminal(folder):
        terminal = shutil.which("wt.exe")
        if terminal:
            os.startfile(terminal, arguments=f'-d "{folder}"')
        else:
            os.startfile("powershell.exe", cwd=str(folder))

    def refresh_after_close(self, owner):
        self.after_close(owner, desktop_menu.refresh_desktop)

    def after_close(self, owner, callback):
        # Explorer redraws the desktop underneath the menu. Let its outgoing
        # frame and native blur disappear before asking Explorer to repaint.
        delay = DockMenuDismissal.duration + 35 if popup_animations_enabled() else 0
        QTimer.singleShot(delay, self, lambda: self.finish_after_close(owner, callback))

    def finish_after_close(self, owner, callback):
        if not self.closed:
            self.run(owner if isValid(owner) else None, callback)

    @staticmethod
    def open_code(executable, folder):
        subprocess.Popen([str(executable), str(folder)], cwd=str(folder),
                         creationflags=subprocess.CREATE_NO_WINDOW)

    @staticmethod
    def find_code():
        command = shutil.which("code.exe")
        if command:
            return Path(command)
        cli = shutil.which("code.cmd")
        if cli:
            executable = Path(cli).parent.parent / "Code.exe"
            if executable.is_file():
                return executable
        for variable, suffix in (("LOCALAPPDATA", "Programs/Microsoft VS Code/Code.exe"),
                                 ("ProgramFiles", "Microsoft VS Code/Code.exe"),
                                 ("ProgramFiles(x86)", "Microsoft VS Code/Code.exe")):
            root = os.environ.get(variable)
            if root:
                path = Path(root) / suffix
                if path.is_file():
                    return path
        return None


class Dock(QWidget):
    def __init__(self, group: DockGroup | None = None, screen=None) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.NoDropShadowWindowHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAcceptDrops(True)
        self.setWindowTitle(APP_TITLE)

        if group is None:  # dock avulso (autoteste, geração de prints)
            group = DockGroup()
            group.docks.append(self)
        self.group = group
        self.screen_ref = screen or QGuiApplication.primaryScreen()
        self.screen_name = self.screen_ref.name()
        self.screen_bounds = self.screen_ref.geometry()
        self.screen_geometry_changed = (
            self.screen_ref.geometryChanged if DESKTOP_MODE else self.screen_ref.availableGeometryChanged
        )
        self.setScreen(self.screen_ref)

        self.theme_name = self.resolve_theme()
        self.blur: BlurBehind | None = BlurBehind() if self.cfg["blur"] else None
        self.forced: str | None = None    # atalho de teclado: "show", "hide" ou None
        self.hotkey_ok: bool | None = None
        self.focus_hotkey_ok = False
        self.keyboard_item = None
        self.setFocusPolicy(Qt.StrongFocus)
        self.drop_hint: tuple[int, str] | None = None  # (item, texto) ao soltar arquivo em cima
        self.banner: dict | None = None   # aviso acima do dock (atualização)
        self.banner_rect = QRectF()
        self.update_info: dict | None = None
        self.update_result: dict | None = None
        self.update_manual = False
        self.update_thread: threading.Thread | None = None
        self.update_last = time.monotonic() - UPDATE_EVERY_SECS + 20  # 1ª checagem ~20 s após abrir
        self.ticks = 0

        self.hover = 0.0        # 0 = sem ampliação, 1 = ampliação total
        self.mouse_x = 0.0      # posição x do mouse (coordenadas locais)
        self.reveal = 1.0       # 0 = escondido (auto-ocultar), 1 = visível
        self.last_hover = 0.0
        self.last_state = None
        self.panel_shadow = None
        self.last_frame = time.monotonic()
        self.motion_enabled = popup_animations_enabled()
        window_genie.release_memory = lambda: schedule_trim(1500)
        self.genie = window_genie.WindowGenie(
            lambda: bool(self.cfg.get("window_dock_animation", True)) and self.motion_enabled)
        QApplication.instance().aboutToQuit.connect(self.genie.shutdown)
        self.last_foreground = 0
        self.last_external_window = 0
        self.label_item = None
        self.label_since = 0.0
        self.label_visible = False

        self.press_index: int | None = None
        self.press_pos = QPointF()
        self.dragging = False
        self.drag_pos = QPointF()
        self.drag_remove = False
        self.menu_open = False
        self.start_launcher = None
        self.preview = None
        self.preview_item = None
        self.preview_since = 0.0

        self.label_font = QApplication.font()
        self.label_font.setPointSize(9)
        self.label_font.setWeight(QFont.Weight.Medium)

        self.anim_timer = QTimer(self, interval=16, timeout=self.tick)
        self.anim_timer.start()
        self.slow_timer = QTimer(self, interval=1000, timeout=self.slow_tick)
        self.slow_timer.start()
        # Ícones que dependem da rede (\\servidor\...) e falharam: checados de
        # novo em segundo plano, para um servidor lento não travar o dock.
        self.net_thread: threading.Thread | None = None
        self.net_found: set[str] | None = None
        self.net_last = time.monotonic()
        self.cover: str | None = None   # "fullscreen", "maximized" ou None
        self.cover_timer = QTimer(self, interval=300, timeout=self.check_cover)
        self.cover_timer.start()

        self.screen_geometry_changed.connect(self.reposition)
        self.reposition()
        # Terminada a carga (ícones em alta resolução, leitura de atalhos...),
        # devolve ao Windows a memória que só serviu para isso.
        QTimer.singleShot(3000, trim_memory)

    # ---- dados compartilhados entre os docks (ver DockGroup) -------------
    @property
    def cfg(self) -> dict:
        return self.group.cfg

    @property
    def items(self) -> list:
        return self.group.items

    @property
    def provider(self) -> QFileIconProvider:
        return self.group.provider

    @property
    def icon_px(self) -> int:
        return self.group.icon_px

    @property
    def is_leader(self) -> bool:
        return self.group.leader is self

    def shutdown(self) -> None:
        """Fecha este dock de vez (troca de monitores ou opção de telas)."""
        for timer in (self.anim_timer, self.slow_timer, self.cover_timer):
            timer.stop()
        self.hide()
        self.close_previews()
        if self.start_launcher is not None:
            self.start_launcher.hide()
        if self.hotkey_ok:
            user32.UnregisterHotKey(int(self.winId()), HOTKEY_ID)
            self.hotkey_ok = None
        if self.focus_hotkey_ok:
            user32.UnregisterHotKey(int(self.winId()), DOCK_FOCUS_HOTKEY_ID)
            self.focus_hotkey_ok = False
        if self.blur is not None:
            self.blur.close()
            self.blur.deleteLater()
            self.blur = None
        try:
            self.screen_geometry_changed.disconnect(self.reposition)
        except (RuntimeError, TypeError):
            pass
        self.close()
        self.deleteLater()

    # ---- tema e desfoque -----------------------------------------------
    def resolve_theme(self) -> str:
        theme = self.cfg.get("theme", "auto")
        if theme in THEMES:
            return theme
        return "light" if windows_uses_light_theme() else "dark"

    @property
    def pal(self) -> dict:
        return THEMES[self.theme_name]

    def sync_blur(self, panel: QRectF) -> None:
        """Mantém a janela de desfoque exatamente atrás do painel (que muda de
        largura com a ampliação e desce ao se esconder)."""
        if self.blur is None:
            return
        # Alguns compositores desenham o desfoque até o retângulo da janela
        # auxiliar mesmo com uma região arredondada. Inscreva esse retângulo
        # no painel para que ele nunca ultrapasse a curva dos cantos.
        inset = math.ceil(PANEL_RADIUS * (1 - 1 / math.sqrt(2))) + 1
        visible = panel.adjusted(inset, inset, -inset, -inset).intersected(QRectF(self.rect()))
        if not self.isVisible() or self.reveal < 0.02 or visible.height() < 8:
            if self.blur.isVisible():
                self.blur.hide()
            return
        left, top = math.ceil(visible.left()), math.ceil(visible.top())
        right, bottom = math.floor(visible.right()), math.floor(visible.bottom())
        self.blur.place(QRect(self.mapToGlobal(QPoint(left, top)), QSize(right - left, bottom - top)),
                        int(self.winId()))

    # ---- atalho de teclado (mostrar/esconder) ---------------------------
    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self.hotkey_ok is None and self.is_leader:  # o atalho é global: um registro só
            self.register_hotkey()
            mods, key = parse_hotkey(DOCK_FOCUS_SHORTCUT)
            self.focus_hotkey_ok = bool(user32.RegisterHotKey(
                int(self.winId()), DOCK_FOCUS_HOTKEY_ID, mods | MOD_NOREPEAT, key))

    def register_hotkey(self) -> None:
        parsed = parse_hotkey(self.cfg.get("hotkey", ""))
        if not parsed:
            self.hotkey_ok = False
            return
        mods, key = parsed
        self.hotkey_ok = bool(user32.RegisterHotKey(int(self.winId()), HOTKEY_ID, mods | MOD_NOREPEAT, key))
        if not self.hotkey_ok:
            log(f"atalho {self.cfg.get('hotkey')} já está em uso por outro programa")

    def nativeEvent(self, event_type, message):
        if bytes(event_type.data()) == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam == DOCK_FOCUS_HOTKEY_ID:
                self.group.focus_dock()
                return True, 0
            if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                self.toggle_visibility()
                return True, 0
        return False, 0

    def enter_keyboard_mode(self):
        item = next((it for it in self.items if not it.is_sep), None)
        if item is None:
            return
        self.close_previews()
        if self.keyboard_item is None:
            self.keyboard_previous_window = user32.GetForegroundWindow()
        self.keyboard_item = item
        self.setAccessibleName(clean_name(item.name))
        self.reveal = 1.0
        self.show()
        self.raise_()
        user32.SetForegroundWindow(int(self.winId()))
        self.activateWindow()
        self.setFocus(Qt.ShortcutFocusReason)
        self.update()

    def leave_keyboard_mode(self):
        if self.keyboard_item is not None:
            self.keyboard_item = None
            self.setAccessibleName(APP_TITLE)
            self.update()

    def focusOutEvent(self, event):
        if not self.menu_open:
            self.leave_keyboard_mode()
        super().focusOutEvent(event)

    def keyPressEvent(self, event):
        if self.keyboard_item is None:
            return super().keyPressEvent(event)
        choices = [it for it in self.items if not it.is_sep]
        if not choices:
            self.leave_keyboard_mode()
            return
        index = choices.index(self.keyboard_item) if self.keyboard_item in choices else 0
        key = event.key()
        if key in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Home, Qt.Key_End):
            index = {Qt.Key_Left: max(0, index - 1), Qt.Key_Right: min(len(choices) - 1, index + 1),
                     Qt.Key_Home: 0, Qt.Key_End: len(choices) - 1}[key]
            self.keyboard_item = choices[index]
            self.setAccessibleName(clean_name(self.keyboard_item.name))
            self.update()
        elif key in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.leave_keyboard_mode()
            self.activate(choices[index])
        elif key == Qt.Key_Escape:
            self.leave_keyboard_mode()
            previous = self.keyboard_previous_window
            if previous and previous != int(self.winId()):
                user32.SetForegroundWindow(previous)
        elif key == Qt.Key_Menu or (key == Qt.Key_F10 and event.modifiers() & Qt.ShiftModifier):
            item_index = self.items.index(choices[index])
            rect = self.layout()[1][item_index]
            point = QPoint(round(rect.center().x()), round(rect.top()))
            menu = self.build_context_menu(point, item_index)
            self.menu_open = True
            try:
                selected = menu.exec_at(self.mapToGlobal(point) - QPoint(0, menu.sizeHint().height()))
            finally:
                self.menu_open = False
                menu.deleteLater()
            if selected is None and self.isActiveWindow():
                self.setFocus(Qt.ShortcutFocusReason)
            else:
                self.leave_keyboard_mode()
        else:
            return super().keyPressEvent(event)
        event.accept()

    def toggle_visibility(self) -> None:
        """Ctrl+Alt+D: esconde todos os docks se este estiver aparecendo; senão mostra todos."""
        showing = self.isVisible() and self.reveal > 0.5 and self.forced != "hide"
        self.group.set_forced("hide" if showing else "show")

    # ---- atualizações ----------------------------------------------------
    def check_updates(self, manual: bool = False) -> None:
        source = update_source(self.cfg)
        if not source or (self.update_thread and self.update_thread.is_alive()):
            return
        self.update_manual = manual
        self.update_last = time.monotonic()

        def work() -> None:
            self.update_result = fetch_latest(source) or {"version": ""}

        self.update_thread = threading.Thread(target=work, daemon=True)
        self.update_thread.start()

    def handle_update_result(self) -> bool:
        result, self.update_result = self.update_result, None
        if result is None:
            return False
        newer = result["version"] and version_tuple(result["version"]) > version_tuple(APP_VERSION)
        if newer:
            first = self.update_info is None or self.update_info["version"] != result["version"]
            self.update_info = result
            if first or self.update_manual:
                self.show_banner(f"Nova versão {result['version']} do Pingo Desk — clique para atualizar",
                                 25, self.start_update)
        elif self.update_manual:
            text = (f"O Pingo Desk está atualizado (versão {APP_VERSION})" if result["version"]
                    else "Não foi possível verificar atualizações (veja o dock.log)")
            self.show_banner(text, 5)
        return True

    def start_update(self) -> None:
        if self.update_info:
            self.show_banner("Atualizando o Pingo Desk…", 30)
            run_update_installer(self.update_info["setup"])

    def show_banner(self, text: str, seconds: float, action=None) -> None:
        self.banner = {"text": text, "until": time.monotonic() + seconds, "action": action}
        self.update()

    # ---- parâmetros -----------------------------------------------------
    @property
    def S(self) -> float:
        size = float(self.cfg["icon_size"])
        if not DESKTOP_MODE:
            return size
        separators = sum(item.is_sep for item in self.items)
        icons = len(self.items) - separators
        gaps = max(0, len(self.items) - 1) * self.G
        room = self.screen_bounds.width() - gaps - separators * SEP_SLOT - 2 * PAD_X
        expanded = max(1, icons + 3 * (self.M - 1))
        return min(size, max(16, room / expanded))

    @property
    def G(self) -> float:
        return float(self.cfg["spacing"])

    @property
    def M(self) -> float:
        return float(self.cfg["magnification"]) if self.cfg["magnify"] else 1.0

    # ---- geometria ------------------------------------------------------
    def base_widths(self) -> list[float]:
        return [SEP_SLOT if it.is_sep else self.S for it in self.items]

    def reposition(self) -> None:
        if not isValid(self.screen_ref):
            return
        self.screen_bounds = self.screen_ref.geometry()
        S, G, M = self.S, self.G, float(self.cfg["magnification"])
        widths = self.base_widths() or [S]
        base_w = sum(widths) + (len(widths) - 1) * G + 2 * PAD_X
        w = int(base_w + S * (M - 1) * 3 + 240)
        h = int(S * M + S * 0.5 + PAD_BOTTOM + MARGIN_BOTTOM + 48)
        area = self.screen_bounds if DESKTOP_MODE else self.screen_ref.availableGeometry()
        w = min(w, area.width())
        self.setGeometry(area.x() + (area.width() - w) // 2, area.bottom() - h + 1, w, h)
        self.update()

    def layout(self) -> tuple[QRectF, list[QRectF]]:
        """Retângulo do painel e de cada ícone, já com ampliação e pulo."""
        S, G, M = self.S, self.G, self.M
        n = len(self.items)
        panel_h = S + PAD_TOP + PAD_BOTTOM
        hidden_shift = (1 - self.reveal) * (panel_h + MARGIN_BOTTOM + 4)
        panel_bottom = self.height() - MARGIN_BOTTOM + hidden_shift
        cx = self.width() / 2

        widths = self.base_widths()
        base_w = sum(widths) + max(n - 1, 0) * G + 2 * PAD_X
        x = cx - base_w / 2 + PAD_X
        sizes = []
        for item, w in zip(self.items, widths):
            center = x + w / 2
            x += w + G
            if item.is_sep:
                sizes.append(w)
                continue
            d = abs(self.mouse_x - center) / (S + G)
            f = math.cos(d / RADIUS * math.pi / 2) ** 2 if d < RADIUS else 0.0
            sizes.append(S * (1 + (M - 1) * self.hover * f))

        total = sum(sizes) + max(n - 1, 0) * G + 2 * PAD_X if n else S + 2 * PAD_X
        left = cx - total / 2
        panel = QRectF(left, panel_bottom - panel_h, total, panel_h)

        rects = []
        x = left + PAD_X
        now = time.monotonic()
        for item, s in zip(self.items, sizes):
            if item.is_sep:
                rects.append(QRectF(x, panel_bottom - PAD_BOTTOM - S, s, S))
            else:
                bounce = item.bounce_offset(now, S)
                if not self.motion_enabled:
                    bounce = 0
                rects.append(QRectF(x, panel_bottom - PAD_BOTTOM - s - bounce, s, s))
            x += s + G
        return panel, rects

    def insert_index(self, x: float) -> int:
        """Posição na lista correspondente à coordenada x (para inserir algo ali)."""
        _, rects = self.layout()
        return sum(1 for r in rects if r.center().x() < x)

    def hit(self, pos: QPointF, geometry=None) -> int | None:
        panel, rects = self.layout() if geometry is None else geometry
        if pos.y() > panel.bottom() + 2:
            return None
        for i, r in enumerate(rects):
            if r.left() - self.G / 2 <= pos.x() < r.right() + self.G / 2 and pos.y() >= min(r.top(), panel.top()) - 4:
                return i
        return None

    # ---- animação -------------------------------------------------------
    def tick(self) -> None:
        if not isValid(self.screen_ref):
            # O Windows às vezes troca o QScreen por um novo do mesmo monitor (ex.: o
            # Explorer atualizando a área de trabalho) sem que a tela saia de verdade.
            # Religar evita recriar o Dock inteiro; só recriamos se o monitor sumiu.
            twin = next((candidate for candidate in QGuiApplication.screens()
                         if isValid(candidate) and candidate.name() == self.screen_name), None)
            log(f"tela do dock inválida ({self.screen_name}); "
                f"{'religada' if twin is not None else 'recriando'}")
            if twin is None:
                self.group.on_screen_removed(self.screen_ref)
                return
            self.screen_ref = twin
            self.screen_geometry_changed = (
                twin.geometryChanged if DESKTOP_MODE else twin.availableGeometryChanged
            )
            self.screen_geometry_changed.connect(self.reposition)
            self.setScreen(twin)
            self.reposition()
        if not self.isVisible():
            return
        foreground = user32.GetForegroundWindow() or 0
        if foreground != self.last_foreground:
            # O clique no Dock pode ativá-lo; guarde qual app estava ativo antes.
            self.last_foreground = foreground
            if foreground and window_pid(foreground) != os.getpid():
                self.last_external_window = foreground
        gp = QCursor.pos()
        p = QPointF(self.mapFromGlobal(gp))
        geometry = self.layout()
        panel, rects = geometry
        top = min([r.top() for r in rects] + [panel.top()])
        inside = self.dragging or (
            panel.left() <= p.x() <= panel.right() and top - 4 <= p.y() <= self.height()
        )
        now = time.monotonic()
        elapsed = min(0.08, now - self.last_frame)
        self.last_frame = now
        if DESKTOP_MODE:
            inside |= self.track_previews(gp, p, geometry, inside, now)
        if inside:
            self.last_hover = now

        previous = (self.hover, self.mouse_x, self.reveal)
        if not self.menu_open:
            if inside:
                self.mouse_x = (self.ease_towards(self.mouse_x, p.x(), elapsed, 0.022, 0.1)
                                if self.hover > 0.01 else p.x())
            self.hover = self.ease_towards(self.hover, float(inside), elapsed, 0.046, 0.002)

        # Atalho de teclado manda: escondido até apertar de novo, ou visível.
        # Senão, esconde quando "ocultar automaticamente" está ligado ou quando uma
        # janela maximizada ocupa a tela; reaparece ao encostar o mouse na borda.
        if self.keyboard_item is not None:
            target_reveal = 1.0
        elif self.forced == "hide" and not self.menu_open:
            target_reveal = 0.0
        elif self.forced == "show":
            target_reveal = 1.0
        elif self.cfg["autohide"] or self.cover == "maximized":
            at_edge = (
                self.height() - 3 <= p.y() <= self.height() + 1 and 0 <= p.x() <= self.width()
            )
            want = inside or at_edge or self.menu_open or now - self.last_hover < 0.6
            target_reveal = 1.0 if want else 0.0
        else:
            target_reveal = 1.0
        self.reveal = self.ease_towards(self.reveal, target_reveal, elapsed, 0.055, 0.002)
        if previous != (self.hover, self.mouse_x, self.reveal) and (inside or self.hover > 0.5 or self.blur):
            geometry = self.layout()
        index = self.hit(p, geometry) if inside or self.hover > 0.5 else None
        self.track_app_label(index, inside, now)
        bouncing = any(it.bounce_t0 is not None for it in self.items)
        dots_moving = self.motion_enabled and any(
            isinstance(item, DockItem) and now - item.running_changed_at < 0.16 for item in self.items
        )
        state = (
            round(self.hover, 3), round(self.mouse_x, 1), round(self.reveal, 3),
            self.dragging, self.drag_remove, round(self.drag_pos.x()), round(self.drag_pos.y()),
            index if self.hover > 0.5 else None, self.press_index,
            self.drop_hint, self.banner is not None, self.theme_name,
            self.label_item if self.label_visible else None, dots_moving,
        )
        if bouncing or dots_moving or state != self.last_state:
            self.last_state = state
            self.update()
            if self.blur is not None:
                self.sync_blur(geometry[0])

    def ease_towards(self, current, target, elapsed, duration, threshold):
        if not self.motion_enabled or abs(target - current) < threshold:
            return target
        return target + (current - target) * math.exp(-elapsed / duration)

    def track_app_label(self, index, inside, now):
        if not (inside and self.reveal > 0.85 and not self.menu_open and self.preview is None
                and not self.dragging and self.press_index is None and self.drop_hint is None):
            index = None
        item = self.items[index] if index is not None and not self.items[index].is_sep else None
        if item is not self.label_item:
            self.label_item, self.label_since = item, now
        self.label_visible = item is not None and now - self.label_since >= 0.34

    def track_previews(self, global_pos, local_pos, geometry, inside, now):
        if self.keyboard_item is not None or self.menu_open or self.press_index is not None or self.dragging or self.forced == "hide":
            self.close_previews()
            return False
        if self.preview is not None:
            if self.preview.options_open:
                return True
            windows = tuple(self.group.app_window_handles.get(self.preview.item, ()))
            if not windows:
                self.close_previews()
            else:
                if set(windows) != set(self.preview.windows):
                    if self.preview.geometry().contains(global_pos):
                        self.preview_since = now
                    self.preview.refresh_windows(windows)
                self.preview.track_peek(global_pos, now)
                if self.preview.geometry().contains(global_pos):
                    self.preview_since = now
                    return True
        index = self.hit(local_pos, geometry) if inside and self.reveal > 0.85 else None
        item = self.items[index] if index is not None else None
        windows = tuple(self.group.app_window_handles.get(item, ()))
        if self.preview is not None:
            if item is self.preview.item:
                self.preview_since = now
                return False
            if not windows and now - self.preview_since < 0.24:
                return True
            self.close_previews()
        candidate = item if windows else None
        if candidate is not self.preview_item:
            self.preview_item, self.preview_since = candidate, now
        elif candidate is not None and now - self.preview_since >= 0.45:
            rect = geometry[1][index]
            anchor = self.mapToGlobal(QPoint(round(rect.center().x()), round(rect.top())))
            self.preview = WindowPreviews(self, item, windows, anchor)
            self.update()
        return False

    def close_previews(self):
        self.preview_item = None
        if self.preview is not None:
            self.preview.clear_thumbnails()
            self.preview.close()
            self.preview.deleteLater()
            self.preview = None
            self.update()

    @staticmethod
    def named_windows() -> list[tuple[int, int, str]]:
        """(janela, pid, nome do executável) de todas as janelas de app. Só consulta
        os processos que têm janela — nada de varrer a lista inteira de processos."""
        names: dict[int, str] = {}
        result = []
        for hwnd, pid in app_windows():
            if pid not in names:
                names[pid] = process_name(pid)
            result.append((hwnd, pid, names[pid]))
        return result

    def item_windows(self, item: DockItem, windows: list[tuple[int, int, str]]) -> list[int]:
        if item.transient:
            return self.group.app_window_handles.get(item, [])
        return [hwnd for hwnd, _pid, name in windows if name in item.match_names]

    def sync_open_apps(self, windows):
        pinned = [item for item in self.items if isinstance(item, DockItem) and not item.transient]
        existing = {item.path.casefold(): item for item in self.items if item.transient}
        paths = {}
        grouped = {}
        own_pid = os.getpid()
        for hwnd, pid, name in windows:
            if pid == own_pid:
                continue  # janelas do próprio Pingo Desk (Configurações, boas-vindas)
            ex_style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
            if ex_style & WS_EX_LAYERED and ex_style & 0x20:  # WS_EX_TRANSPARENT
                continue
            if any(name in item.match_names for item in pinned):
                continue
            if pid not in paths:
                paths[pid] = self.group.window_paths.get(pid) or process_image_path(pid)
            path = paths[pid]
            if path:
                grouped.setdefault(path.casefold(), (path, pid, []))[2].append(hwnd)
        self.group.window_paths = paths
        active = []
        handles = {}
        for key in [key for key in existing if key in grouped] + [key for key in grouped if key not in existing]:
            path, pid, hwnds = grouped[key]
            item = existing.get(key)
            if item is None:
                name = "Instalador" if Path(path).name.casefold() == "setup.tmp" else Path(path).stem
                item = DockItem(name, path, self.provider, self.icon_px,
                                launch_uri=packaged_launch_uri(pid))
                item.transient = True
            handles[item] = hwnds
            active.append(item)
        self.group.app_window_handles = handles
        if active == list(existing.values()):
            return False
        if any(dock.press_index is not None or dock.menu_open for dock in self.group.docks):
            return False
        self.items[:] = [item for item in self.items if not item.transient]
        edge = self.items.index(self.group.end_separator)
        self.items[edge:edge] = active
        self.group.refresh()
        return True

    def slow_tick(self) -> None:
        self.ticks += 1
        self.motion_enabled = popup_animations_enabled()
        changed = False
        theme = self.resolve_theme()
        if theme != self.theme_name:
            self.theme_name = theme
            changed = True
        if self.blur is not None:
            self.blur.stay_below(int(self.winId()))  # outra janela "sempre visível" pode ter entrado no meio
        if self.banner and time.monotonic() > self.banner["until"]:
            self.banner = None
            changed = True
        if changed:
            self.update()
        if self.is_leader and self.leader_tick():
            self.group.update_all()  # itens são compartilhados: todos os docks redesenham

    def leader_tick(self) -> bool:
        """Trabalho feito uma vez só, pelo dock da tela principal, para todos."""
        windows = self.named_windows()
        changed = self.sync_open_apps(windows) if DESKTOP_MODE else False
        if DESKTOP_MODE:
            for item in self.items:
                if isinstance(item, DockItem) and not item.transient:
                    self.group.app_window_handles[item] = self.item_windows(item, windows)
        for it in self.items:
            if it.is_sep:
                continue
            # "Aberto" = tem pelo menos uma janela (como a barra de tarefas do Windows).
            # Assim o Explorador (que sempre roda por trás) e apps que ficam em
            # segundo plano, como o Edge, só ganham bolinha com janela aberta.
            app_windows = self.item_windows(it, windows)
            running = bool(app_windows)
            if running != it.running:
                it.running = running
                it.running_changed_at = time.monotonic()
                changed = True
            if isinstance(it, DockItem) and it.installer:
                progress = next((value for hwnd in app_windows
                                 if (value := installer_progress(hwnd)) is not None), None)
                if progress != it.progress:
                    it.progress = progress
                    changed = True
            if it.learn_t0 is not None:
                changed |= self.try_learn(it, running, windows)
        changed |= self.retry_network_icons()
        if self.ticks % 3 == 0:
            for it in self.items:
                if it.is_trash:
                    full = recycle_bin_count() > 0
                    if full != it.full:
                        it.full = full
                        changed = True
        if time.monotonic() - self.update_last >= UPDATE_EVERY_SECS:
            self.check_updates()
        changed |= self.handle_update_result()
        return changed

    def retry_network_icons(self) -> bool:
        """Recarrega os ícones cujos arquivos/pastas de rede voltaram a responder."""
        found, self.net_found = self.net_found, None
        changed = False
        if found:
            for it in self.items:
                if not it.is_sep and it.icon_missing and any(p in found for p in it.icon_missing):
                    it.reload_icon(self.provider, self.icon_px)
                    changed = True
        pending = {p for it in self.items if not it.is_sep for p in it.icon_missing}
        busy = self.net_thread is not None and self.net_thread.is_alive()
        if pending and not busy and time.monotonic() - self.net_last >= NET_RETRY_SECS:
            self.net_last = time.monotonic()

            def check(paths=sorted(pending)) -> None:
                self.net_found = {p for p in paths if os.path.exists(p)}

            self.net_thread = threading.Thread(target=check, daemon=True)
            self.net_thread.start()
        return changed

    def check_cover(self) -> None:
        if self.menu_open:
            # Se o menu/diálogo já fechou sem desmarcar (erro ou janela que não
            # abriu), o dock não pode ficar preso na tela por cima da tela cheia.
            launcher = getattr(self, "start_launcher", None)
            if (QApplication.activePopupWidget() or QApplication.activeModalWidget()
                    or (launcher is not None and launcher.isVisible())):
                return
            self.menu_open = False
        state, cause = cover_state(int(self.winId()))
        if state != self.cover:
            fg = user32.GetForegroundWindow()
            log(f"estado: {self.cover} -> {state} | causa: {describe_window(cause)} | "
                f"primeiro plano: {describe_window(fg)}")
            if self.forced == "show":
                self.forced = None  # "mostrar" pelo atalho vale até a tela mudar
        self.cover = state
        hide_for_fullscreen = self.cover == "fullscreen" and self.forced != "show" and self.keyboard_item is None
        if hide_for_fullscreen and self.isVisible():
            self.close_previews()
            self.hide()
            if self.blur is not None:
                self.blur.hide()
        elif not hide_for_fullscreen and not self.isVisible():
            self.reveal = 0.0 if self.cover == "maximized" else 1.0
            self.show()

    def try_learn(self, item: DockItem, running: bool, windows: list[tuple[int, int, str]]) -> bool:
        """Depois de abrir um app que ainda não reconhecemos (ex.: um lançador que
        abre outro .exe), a primeira janela nova em primeiro plano é dele."""
        if running or time.monotonic() - item.learn_t0 > LEARN_TIME:
            item.learn_t0 = None
            return False
        fg = user32.GetForegroundWindow()
        found = next(((p, n) for h, p, n in windows if h == fg), None)
        if found is None or fg in item.learn_before or found[0] == os.getpid() or not found[1]:
            return False
        name = found[1]
        item.learn_t0 = None
        if name in NEVER_LEARN or any(
                other is not item and name in other.match_names
                for other in self.items if isinstance(other, DockItem)):
            # Processo de outro item fixado (ou navegador): a janela é dele, não deste app.
            return False
        item.learn(name)
        item.running = True
        item.running_changed_at = time.monotonic()
        self.save()
        return True

    # ---- desenho --------------------------------------------------------
    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        panel, rects = self.layout()

        pal = self.pal
        glass, rim = control_glass_colors(self.theme_name == "light")
        radius = min(22, max(18, panel.height() * 0.32))
        surface = panel.adjusted(0.5, 0.5, -0.5, -0.5)
        paint_glass_panel(p, surface, radius, glass, rim,
                          shadow=self.cached_panel_shadow(surface, radius))
        now = time.monotonic()

        # destaque do ícone que vai receber os arquivos arrastados
        if self.drop_hint is not None and self.drop_hint[0] < len(rects):
            r = rects[self.drop_hint[0]].adjusted(-4, -4, 4, 4)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(pal["highlight"])
            p.drawRoundedRect(r, r.width() * 0.24, r.width() * 0.24)

        # ícones
        for i, (item, r) in enumerate(zip(self.items, rects)):
            if self.dragging and i == self.press_index:
                continue  # espaço vazio onde o ícone arrastado vai cair
            if item.is_sep:
                self.draw_separator(p, r.center().x(), panel.top() + 8, panel.bottom() - 8)
                continue
            if item is self.keyboard_item:
                p.save()
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(pal["dot"], 2))
                p.drawRoundedRect(r.adjusted(-4, -4, 4, 4), 7, 7)
                p.restore()
            pressed = i == self.press_index and not self.dragging
            inset = r.width() * 0.02 if pressed and self.motion_enabled else 0
            icon_rect = r.adjusted(inset, inset, -inset, -inset)
            self.draw_item_icon(p, item, icon_rect, 0.88 if pressed else 1.0)
            if item.is_folder:
                self.draw_folder_name(p, icon_rect, clean_name(item.name))
            if isinstance(item, DockItem) and item.progress is not None:
                width = max(16, r.width() * 0.72)
                track = QRectF(r.center().x() - width / 2, panel.bottom() - 7, width, 4)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(0, 0, 0, 155))
                p.drawRoundedRect(track, 2, 2)
                fill = track.width() * item.progress / 100
                if fill > 0:
                    p.setBrush(QColor("#81d9ff"))
                    p.drawRoundedRect(QRectF(track.x(), track.y(), fill, track.height()), min(2, fill / 2), 2)
            elif isinstance(item, DockItem):
                self.draw_running_indicator(p, item, r.center().x(), panel.bottom() - 5, now)

        # ícone sendo arrastado
        if self.dragging and self.press_index is not None:
            item = self.items[self.press_index]
            s = self.S * (1.15 if not self.drag_remove else 0.9)
            r = QRectF(self.drag_pos.x() - s / 2, self.drag_pos.y() - s / 2, s, s)
            p.setOpacity(0.45 if self.drag_remove else 0.9)
            if item.is_sep:
                self.draw_separator(p, r.center().x(), r.top(), r.bottom())
            else:
                self.draw_item_icon(p, item, r, p.opacity())
            p.setOpacity(1.0)
            if self.drag_remove:
                self.draw_label(p, "Remover", r.center().x(), r.top() - 6)

        # arquivo arrastado em cima de um app/Lixeira: diz o que vai acontecer
        elif self.drop_hint is not None and self.drop_hint[0] < len(rects):
            r = rects[self.drop_hint[0]]
            self.draw_label(p, self.drop_hint[1], r.center().x(), r.top() - 8)

        elif self.label_visible and self.label_item in self.items and not self.menu_open and self.preview is None:
            item = self.label_item
            r = rects[self.items.index(item)]
            text = clean_name(item.name)
            if isinstance(item, DockItem) and item.progress is not None:
                text += " · " + QLocale("pt_BR").toString(item.progress, "f", 1) + "%"
            first_y = min([panel.top(), *(icon.top() for icon in rects)])
            self.draw_label(p, text, r.center().x(), first_y - 9, tooltip=True)

        # aviso (ex.: versão nova) — some enquanto o mouse está sobre o dock
        self.banner_rect = QRectF()
        if self.banner and self.hover < 0.3 and not self.dragging:
            self.banner_rect = self.draw_label(p, self.banner["text"], panel.center().x(),
                                               panel.top() - 10, accent=self.banner["action"] is not None)
        p.end()

    def cached_panel_shadow(self, rect, radius):
        cap = math.ceil(radius) + 12
        if rect.width() + 20 <= cap * 2:
            return None
        scale = self.devicePixelRatioF()
        key = (rect.height(), radius, scale)
        if self.panel_shadow is None or self.panel_shadow[0] != key:
            width = cap * 2 + 2
            height = rect.height() + 23
            pixmap = QPixmap(math.ceil(width * scale), math.ceil(height * scale))
            pixmap.setDevicePixelRatio(scale)
            pixmap.fill(Qt.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.Antialiasing)
            paint_glass_shadow(painter, QRectF(10, 10, width - 20, rect.height()), radius)
            painter.end()
            self.panel_shadow = key, pixmap
        return self.panel_shadow[1], cap

    @staticmethod
    def square_app_icon(item, pixmap):
        if not isinstance(item, DockItem) or item.is_folder or pixmap.isNull():
            return False
        key = pixmap.cacheKey()
        previous = getattr(item, "dock_icon_shape", None)
        if previous is not None and previous[0] == key:
            return previous[1]
        width, height = pixmap.width(), pixmap.height()
        square = abs(width - height) <= 1 and width >= 16
        if square and pixmap.hasAlphaChannel():
            image = pixmap.toImage()
            inset = max(1, width // 24)
            square = all(image.pixelColor(x, y).alpha() >= 245
                         for x in (inset, width - inset - 1)
                         for y in (inset, height - inset - 1))
        item.dock_icon_shape = key, square
        return square

    def draw_item_icon(self, painter, item, rect, opacity):
        pixmap = item.pixmap
        if pixmap.isNull():
            return
        if pixmap.width() != pixmap.height():
            width = pixmap.width() * min(rect.width() / pixmap.width(), rect.height() / pixmap.height())
            height = width * pixmap.height() / pixmap.width()
            rect = QRectF(rect.center().x() - width / 2, rect.center().y() - height / 2, width, height)
        painter.save()
        painter.setOpacity(opacity)
        if self.square_app_icon(item, pixmap):
            clip = QPainterPath()
            radius = rect.width() * 0.17
            clip.addRoundedRect(rect, radius, radius)
            painter.setClipPath(clip)
        painter.drawPixmap(rect, pixmap, QRectF(pixmap.rect()))
        painter.restore()

    def draw_running_indicator(self, painter, item, x, y, now):
        strength = float(item.running)
        elapsed = now - item.running_changed_at
        if self.motion_enabled and elapsed < 0.16:
            ease = 1 - (1 - elapsed / 0.16) ** 3
            strength = ease if item.running else 1 - ease
        if strength <= 0:
            return
        color = QColor(self.pal["dot"])
        color.setAlpha(round(199 * strength))
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        radius = 2.25 * (0.65 + 0.35 * strength)
        painter.drawEllipse(QPointF(x, y), radius, radius)

    @staticmethod
    def draw_folder_name(p: QPainter, r: QRectF, name: str) -> None:
        """Etiqueta com o nome da pasta na parte de baixo do ícone (cresce junto
        com a ampliação)."""
        font = QApplication.font()
        font.setPixelSize(max(8, round(r.width() * 0.19)))
        font.setWeight(QFont.Weight.DemiBold)
        fm = QFontMetricsF(font)
        max_w = r.width() * 0.96
        text = fm.elidedText(name, Qt.TextElideMode.ElideRight, max_w - 6)
        w = min(fm.horizontalAdvance(text) + 8, max_w)
        h = fm.height() + 1
        pill = QRectF(r.center().x() - w / 2, r.bottom() - h - r.height() * 0.06, w, h)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 165))
        p.drawRoundedRect(pill, h / 2.6, h / 2.6)
        p.setFont(font)
        p.setPen(QColor(255, 255, 255))
        p.drawText(pill, Qt.AlignmentFlag.AlignCenter, text)

    def draw_separator(self, p: QPainter, x: float, top: float, bottom: float) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        ink = QColor(self.pal["sep"])
        ink.setAlpha(36)
        p.setBrush(ink)
        p.drawRoundedRect(QRectF(x - 0.5, top, 1, bottom - top), 0.5, 0.5)

    def draw_label(self, p: QPainter, text: str, cx: float, bottom: float, accent: bool = False,
                   *, tooltip: bool = False) -> QRectF:
        pal = self.pal
        fm = QFontMetricsF(self.label_font)
        text = fm.elidedText(text, Qt.ElideRight, max(1, self.width() - 28))
        w = fm.horizontalAdvance(text) + 24
        h = fm.height() + 10
        x = min(max(cx - w / 2, 2), self.width() - w - 2)
        r = QRectF(x, max(bottom - h, 1), w, h)
        path = QPainterPath()
        path.addRoundedRect(r, 7, 7)
        fill = QColor(28, 28, 30, 242) if tooltip else pal["label_bg"]
        p.fillPath(path, QColor(59, 111, 224, 240) if accent else fill)
        p.setPen(QPen(QColor(255, 255, 255, 36) if tooltip else pal["label_border"], 1))
        p.setBrush(Qt.BrushStyle.NoBrush)  # só a borda (senão herda o pincel do último desenho)
        p.drawPath(path)
        p.setPen(QColor(255, 255, 255) if accent or tooltip else pal["label_text"])
        p.setFont(self.label_font)
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)
        return r

    # ---- mouse ----------------------------------------------------------
    def mousePressEvent(self, e) -> None:
        if (e.button() == Qt.MouseButton.LeftButton and self.banner
                and self.banner_rect.contains(e.position())):
            action, self.banner = self.banner["action"], None
            if action:
                action()
            self.update()
            return
        if e.button() == Qt.MouseButton.LeftButton:
            self.press_index = self.hit(e.position())
            self.press_pos = e.position()
            self.dragging = False
            self.label_item, self.label_visible = None, False
            self.update()

    def mouseMoveEvent(self, e) -> None:
        if self.press_index is None or not (e.buttons() & Qt.MouseButton.LeftButton):
            return
        if self.items[self.press_index].fixed or self.items[self.press_index].transient:
            return
        pos = e.position()
        if not self.dragging and (pos - self.press_pos).manhattanLength() > 8:
            self.dragging = True
        if not self.dragging:
            return
        self.drag_pos = pos
        panel, rects = self.layout()
        self.drag_remove = pos.y() < panel.top() - self.S * 1.3
        if not self.drag_remove:
            target = min(range(len(rects)), key=lambda i: abs(rects[i].center().x() - pos.x()))
            target = max(self.pin_start(), min(target, self.pin_end() - 1))
            if target != self.press_index:
                self.items.insert(target, self.items.pop(self.press_index))
                self.press_index = target
        self.update()

    def mouseReleaseEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            return
        idx, self.press_index = self.press_index, None
        if self.dragging:
            self.dragging = False
            if self.drag_remove and idx is not None:
                self.items.pop(idx)
                self.reposition()
            self.drag_remove = False
            self.save()
        elif idx is not None and self.hit(e.position()) == idx and not self.items[idx].is_sep:
            self.activate(self.items[idx])
        self.update()

    # ---- ações ----------------------------------------------------------
    def activate(self, item: DockItem) -> None:
        if isinstance(item, SystemItem):
            if item is self.group.start_item:
                self.toggle_start_launcher()
            else:
                self.show_accessibility()
            return
        if item.is_trash:
            open_recycle_bin()
            return
        windows = self.item_windows(item, self.named_windows())
        if windows:
            visible = [w for w in windows if not user32.IsIconic(w)]
            anchor = lambda: self.icon_anchor(item)
            if self.last_external_window in visible:
                self.genie.minimize(self.last_external_window, anchor)
            elif visible:
                bring_to_front(visible[0])
            else:
                item.bounce_t0 = time.monotonic()
                self.genie.restore(windows[0], anchor, bring_to_front)
        elif not item.transient:
            self.launch(item)

    def toggle_start_launcher(self):
        if self.start_launcher is None:
            self.start_launcher = StartLauncher(self)
        if self.start_launcher.isVisible() and not self.start_launcher.closing:
            self.start_launcher.close()
            return
        if not self.isVisible():
            self.group.set_forced("show")
        self.reveal = 1.0
        self.update()
        icon = self.layout()[1][0]
        anchor = self.mapToGlobal(QPoint(round(icon.center().x()), round(icon.top())))
        self.menu_open = True
        self.start_launcher.open_at(anchor)

    def show_accessibility(self) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(self.pal["menu"])
        for label, command in (
            ("Narrador", "narrator.exe"),
            ("Lupa", "magnify.exe"),
            ("Teclado Virtual", "osk.exe"),
            ("Configurações de acessibilidade", "ms-settings:easeofaccess"),
        ):
            menu.addAction(label, lambda target=command: os.startfile(target))
        anchor = self.layout()[1][self.items.index(self.group.access_item)].toAlignedRect()
        size = menu.sizeHint()
        area = self.screen_bounds
        point = self.mapToGlobal(anchor.topRight())
        x = max(area.left(), min(point.x() - size.width(), area.right() - size.width() + 1))
        self.menu_open = True
        try:
            menu.exec(QPoint(x, point.y() - size.height() - 7))
        finally:
            self.menu_open = False

    def launch(self, item: DockItem) -> None:
        before = None
        if not item.running and not item.is_web and not item.is_folder:
            item.learn_t0 = time.monotonic()
            item.learn_before = before = {h for h, _ in app_windows()}
        if before is None and self.genie.enabled():
            before = {h for h, _ in app_windows()}
        try:
            if item.launch_uri:
                os.startfile(item.launch_uri)
            elif item.path.lower().endswith(".exe"):
                os.startfile(item.path, cwd=os.path.dirname(item.path))
            else:
                os.startfile(item.path)
            self.watch_launch(item, before)
            item.bounce_t0 = time.monotonic()
        except OSError as exc:
            print(f"Não foi possível abrir {item.path}: {exc}", file=sys.stderr)

    def icon_anchor(self, item: DockItem) -> QRectF | None:
        if not isValid(self) or item not in self.items:
            return None
        rect = self.layout()[1][self.items.index(item)]
        return QRectF(self.mapToGlobal(rect.topLeft()), rect.size())

    def watch_launch(self, item: DockItem, before: set[int] | None) -> None:
        if before is None:
            return
        own = os.getpid()
        try:
            self.genie.watch_launch(
                lambda hwnd: hwnd not in before and window_pid(hwnd) != own and is_app_window(hwnd),
                lambda: self.icon_anchor(item), self.screen_ref)
        except Exception as exc:
            log(f"animação de abertura indisponível: {exc}")

    def close_windows(self, item: DockItem, windows: list[int]) -> None:
        shown = [hwnd for hwnd in windows if user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd)]
        animated = self.last_external_window if self.last_external_window in shown else next(iter(shown), None)
        for hwnd in windows:
            if hwnd != animated:
                close_window(hwnd)
        if animated is not None:
            self.genie.close(animated, lambda: self.icon_anchor(item), close_window)

    def open_with(self, item: DockItem, paths: list[str]) -> None:
        """Abre os arquivos soltos em cima do ícone com o app desse ícone."""
        command = item.open_with_command()
        if not command:
            return
        exe, fixed_args, workdir = command
        files = " ".join(f'"{os.path.normpath(p)}"' for p in paths)
        if not item.running:
            item.learn_t0 = time.monotonic()
            item.learn_before = {h for h, _ in app_windows()}
        try:
            if workdir and os.path.isdir(workdir):
                os.startfile(exe, arguments=f"{fixed_args} {files}".strip(), cwd=workdir)
            else:
                os.startfile(exe, arguments=f"{fixed_args} {files}".strip())
            item.bounce_t0 = time.monotonic()
        except OSError as exc:
            log(f"não foi possível abrir {paths} com {exe}: {exc}")

    def pin_end(self) -> int:
        if not DESKTOP_MODE:
            return len(self.items)
        return next((i for i, item in enumerate(self.items) if item.transient),
                    self.items.index(self.group.end_separator))

    def pin_open_app(self, item):
        if item not in self.items or not item.transient or not item.path.lower().endswith(".exe"):
            return
        key = os.path.normcase(item.target)
        if any(isinstance(other, DockItem) and not other.transient
               and os.path.normcase(other.target) == key for other in self.items):
            return
        index = self.pin_end()
        self.items.remove(item)
        item.transient = False
        self.items.insert(index, item)
        self.save()
        self.reposition()

    @staticmethod
    def pin_start() -> int:
        return 2 if DESKTOP_MODE else 0

    def add_paths(self, paths: list[str], index: int | None = None) -> None:
        end = self.pin_end()
        index = end if index is None else max(self.pin_start(), min(index, end))
        for path in paths:
            path = os.path.normpath(path)
            name = Path(path).stem if Path(path).suffix else Path(path).name
            item = DockItem(name, path, self.provider, self.icon_px)
            if DESKTOP_MODE and self.group.is_explorer(item):
                continue
            self.items.insert(index, item)
            index += 1
        self.save()
        self.reposition()

    def rename_item(self, item: DockItem) -> None:
        self.menu_open = True
        name, ok = QInputDialog.getText(self, "Renomear", "Nome no Dock:", text=clean_name(item.name))
        self.menu_open = False
        if ok and name.strip():
            item.name = name.strip()
            self.save()
            self.reposition()

    def add_trash(self) -> None:
        if self.items and not self.items[-1].is_sep:
            self.items.append(Separator())
        self.items.append(TrashItem(self.icon_px))
        self.save()
        self.reposition()

    def add_separator(self, index: int) -> None:
        index = max(self.pin_start(), min(index, self.pin_end()))
        self.items.insert(index, Separator())
        self.save()
        self.reposition()

    def remove_item(self, item) -> None:
        if item.fixed or item.transient:
            return
        self.items.remove(item)
        self.save()
        self.reposition()

    def save(self) -> None:
        self.group.save()
        self.group.refresh(source=self)  # os outros docks mostram a mudança

    def set_option(self, key: str, value) -> None:
        self.cfg[key] = value
        self.group.save()
        if key == "window_dock_animation":
            return
        if key == "all_screens":
            self.group.rebuild()  # recria os docks (este inclusive) logo depois do menu fechar
            return
        self.group.reload_icons()  # tamanho dos ícones mudou → recarrega na resolução certa
        for dock in self.group.docks:
            dock.apply_option(key, value)

    def apply_option(self, key: str, value) -> None:
        if key == "blur":
            if value and self.blur is None:
                self.blur = BlurBehind()
            elif not value and self.blur is not None:
                self.blur.close()
                self.blur.deleteLater()
                self.blur = None
        if key == "theme":
            self.theme_name = self.resolve_theme()
        self.reposition()
        self.last_state = None  # força redesenho (e reposicionar o desfoque)

    def pick_apps(self) -> None:
        start_menu = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / r"Microsoft\Windows\Start Menu\Programs"
        self.menu_open = True
        files, _ = QFileDialog.getOpenFileNames(
            self, "Adicionar ao Dock", str(start_menu),
            "Programas e atalhos (*.exe *.lnk *.url);;Todos os arquivos (*.*)",
        )
        self.menu_open = False
        if files:
            self.add_paths(files)
        # A janela de escolher arquivos carrega bastante coisa do Windows; liberar.
        QTimer.singleShot(1500, trim_memory)

    # ---- menu de contexto ----------------------------------------------
    def contextMenuEvent(self, e) -> None:
        self.close_previews()
        menu = self.build_context_menu(e.pos())
        self.menu_open = True
        try:
            menu.exec_at(e.globalPos())
        finally:
            self.menu_open = False
            menu.deleteLater()

    def build_context_menu(self, pos, idx=None):
        if idx is None:
            idx = self.hit(QPointF(pos))
        menu = DockContextMenu(self, light=self.theme_name == "light")

        if idx is not None and self.items[idx].is_sep:
            sep = self.items[idx]
            if not sep.fixed:
                menu.addAction("Remover separador", lambda: self.remove_item(sep))
                menu.addSeparator()
        elif idx is not None and self.items[idx].is_trash:
            trash = self.items[idx]
            menu.addAction("Abrir", open_recycle_bin)
            empty = menu.addAction("Esvaziar Lixeira", empty_recycle_bin)
            empty.setEnabled(trash.full)
            if not trash.fixed:
                menu.addAction("Remover do Dock", lambda: self.remove_item(trash))
            menu.addSeparator()
        elif idx is not None and isinstance(self.items[idx], SystemItem):
            control = self.items[idx]
            menu.addAction(control.name, lambda: self.activate(control))
            menu.addSeparator()
        elif idx is not None:
            item = self.items[idx]
            windows = self.item_windows(item, self.named_windows())
            if len(windows) == 1:
                hwnd = windows[0]
                label = "Restaurar janela" if user32.IsIconic(hwnd) else "Voltar à janela"
                menu.addAction(QIcon(item.pixmap), label, lambda: bring_to_front(hwnd))
            elif windows:
                window_menu = menu.addMenu(QIcon(item.pixmap), f"Janelas abertas ({len(windows)})")
                for hwnd in windows:
                    text = window_title(hwnd) or clean_name(item.name)
                    text = text if len(text) <= 60 else text[:57] + "…"
                    if user32.IsIconic(hwnd):
                        text += "  (minimizada)"
                    window_menu.addAction(text.replace("&", "&&"), lambda h=hwnd: bring_to_front(h))
            menu.addAction("Nova janela" if windows else f"Abrir {clean_name(item.name)}".replace("&", "&&"),
                           lambda: self.launch(item))
            if item.transient and item.path.lower().endswith(".exe"):
                menu.addAction("Fixar no Dock", lambda: self.pin_open_app(item))

            shortcut = menu.addMenu("Opções do atalho")
            shortcut.addAction("Mostrar no Explorador",
                               lambda: os.startfile("explorer.exe", arguments=f'/select,"{item.path}"'))
            if not item.transient and not item.fixed:
                shortcut.addAction("Renomear…", lambda: self.rename_item(item))
                shortcut.addAction("Remover do Dock", lambda: self.remove_item(item))
            if windows:
                label = "Fechar janela" if len(windows) == 1 else f"Fechar todas as janelas ({len(windows)})"
                menu.addAction(label, lambda ws=list(windows): self.close_windows(item, ws))
            menu.addSeparator()

        add = menu if idx is None else menu.addMenu("Adicionar ao Dock")
        add.addAction("Adicionar aplicativo…", self.pick_apps)
        sep_index = idx + 1 if idx is not None else self.insert_index(pos.x())
        add.addAction("Adicionar separador", lambda: self.add_separator(sep_index))
        if not any(it.is_trash for it in self.items):
            add.addAction("Adicionar Lixeira", self.add_trash)

        menu.addAction("Configurações do Pingo Desk…", self.group.show_settings)

        menu.addSeparator()
        lead = self.group.leader or self  # atalho e atualizações ficam com o dock principal
        focus_text = "Navegar pelo Dock"
        if lead.focus_hotkey_ok:
            focus_text += f"\t{DOCK_FOCUS_SHORTCUT}"
        menu.addAction(focus_text, self.group.focus_dock)
        hide_text = "Ocultar o Dock"
        if lead.hotkey_ok:
            hide_text += f"\t{self.cfg['hotkey']}"
        menu.addAction(hide_text, lambda: self.group.set_forced("hide"))
        help_menu = menu.addMenu("Ajuda e atualizações")
        help_menu.addAction("Como usar o Pingo Desk", self.group.show_welcome)
        if lead.update_info:
            help_menu.addAction(f"Atualizar para a versão {lead.update_info['version']}…", lead.start_update)
        elif update_source(self.cfg):
            help_menu.addAction("Procurar atualizações", lambda: lead.check_updates(manual=True))
        about = help_menu.addAction(f"{APP_TITLE} {APP_VERSION}")
        about.setEnabled(False)
        menu.addSeparator()
        quit_action = menu.addAction("Sair do Dock", QApplication.quit)
        quit_action.setProperty("dockDanger", True)

        return menu

    # ---- arrastar arquivos do Explorador -------------------------------
    def dragEnterEvent(self, e) -> None:
        if any(u.isLocalFile() for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def drop_target(self, pos: QPointF) -> tuple[int, str] | None:
        """Arquivo em cima (do miolo) de um app → "abrir com"; da Lixeira → apagar.
        Entre ícones (ou nas bordas deles) → fixar no dock, como antes."""
        idx = self.hit(pos)
        if idx is None:
            return None
        item = self.items[idx]
        r = self.layout()[1][idx]
        if not (r.left() + r.width() * 0.12 <= pos.x() <= r.right() - r.width() * 0.12):
            return None
        if item.is_trash:
            return idx, "Mover para a Lixeira"
        if not item.is_sep and item.open_with_command():
            return idx, f"Abrir com {clean_name(item.name)}"
        return None

    def dragMoveEvent(self, e) -> None:
        hint = self.drop_target(e.position())
        if hint != self.drop_hint:
            self.drop_hint = hint
            self.update()
        e.acceptProposedAction()

    def dragLeaveEvent(self, e) -> None:
        self.drop_hint = None
        self.update()

    def dropEvent(self, e) -> None:
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        hint, self.drop_hint = self.drop_target(e.position()), None
        if hint is None:
            self.add_paths(paths, self.insert_index(e.position().x()))
        elif self.items[hint[0]].is_trash:
            send_to_recycle_bin(paths)
        else:
            self.open_with(self.items[hint[0]], paths)
        e.acceptProposedAction()
        self.update()


class SegmentedControl(QWidget):
    """Seletor segmentado do macOS: trilho cinza e o item escolhido em destaque."""

    def __init__(self, options, current, on_change):
        super().__init__()
        self.options = list(options)  # [(rótulo, valor)]
        self.current = current
        self.on_change = on_change
        self.light = False
        self.hover = None
        self.allow_reselect = False
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setFixedHeight(30)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.pill_position = float(next((index for index, (_, value) in enumerate(self.options)
                                         if value == current), 0))
        self.pill_motion = QVariantAnimation(self)
        self.pill_motion.setDuration(170)
        curve = QEasingCurve(QEasingCurve.BezierSpline)
        curve.addCubicBezierSegment(QPointF(0.16, 1), QPointF(0.3, 1), QPointF(1, 1))
        self.pill_motion.setEasingCurve(curve)
        self.pill_motion.valueChanged.connect(self.move_pill)
        self.setAccessibleName(", ".join(label for label, _ in self.options))

    def sizeHint(self):
        metrics = self.fontMetrics()
        return QSize(sum(metrics.horizontalAdvance(label) + 22 for label, _ in self.options) + 4, 30)

    def minimumSizeHint(self):
        return QSize(0, 30)

    def move_pill(self, position):
        self.pill_position = position
        self.update()

    def segments(self):
        metrics = self.fontMetrics()
        widths = [metrics.horizontalAdvance(label) + 22 for label, _ in self.options]
        scale = (self.width() - 4) / sum(widths)
        x = 2.0
        for width in widths:
            yield QRectF(x, 2, width * scale, self.height() - 4)
            x += width * scale

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        ink = QColor("#1d1d1f" if self.light else "#f5f5f7")
        track = QColor(0, 0, 0, 18) if self.light else QColor(0, 0, 0, 72)
        painter.setPen(Qt.NoPen)
        painter.setBrush(track)
        painter.drawRoundedRect(QRectF(self.rect()), 7, 7)
        rects = list(self.segments())
        index = int(self.pill_position)
        start, end = rects[index], rects[min(index + 1, len(rects) - 1)]
        fraction = self.pill_position - index
        pill = QRectF(start.topLeft() + (end.topLeft() - start.topLeft()) * fraction,
                      start.size() + (end.size() - start.size()) * fraction)
        if any(value == self.current for _label, value in self.options):
            # Sem destaque quando o valor atual não é nenhuma opção (ex.: perfil personalizado).
            painter.setBrush(QColor("#ffffff") if self.light else QColor(255, 255, 255, 36))
            painter.setPen(QPen(QColor(0, 0, 0, 25), 0.8) if self.light else Qt.NoPen)
            painter.drawRoundedRect(pill, 7, 7)
        for index, (rect, (label, value)) in enumerate(zip(rects, self.options)):
            if self.hover == index and value != self.current:
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(0, 0, 0, 10) if self.light else QColor(255, 255, 255, 14))
                painter.drawRoundedRect(rect, 7, 7)
            font = QFont(self.font())
            font.setWeight(QFont.DemiBold if value == self.current else QFont.Normal)
            painter.setFont(font)
            painter.setPen(ink)
            shown = painter.fontMetrics().elidedText(label, Qt.ElideRight, max(0, int(rect.width()) - 6))
            painter.drawText(rect, Qt.AlignCenter, shown)
        if self.hasFocus():
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor(MAC_BLUE), 1.2))
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.6, 0.6, -0.6, -0.6), 7, 7)

    def index_at(self, pos):
        return next((i for i, rect in enumerate(self.segments()) if rect.contains(pos)), None)

    def mouseMoveEvent(self, event):
        hover = self.index_at(event.position())
        if hover != self.hover:
            self.hover = hover
            self.update()

    def leaveEvent(self, event):
        self.hover = None
        self.update()

    def set_value(self, value):
        for index, (_, option) in enumerate(self.options):
            if option == value:
                self.pill_motion.stop()
                self.current = value
                self.move_pill(float(index))
                return

    def choose(self, index):
        value = self.options[index][1]
        if value != self.current:
            self.current = value
            self.pill_motion.stop()
            if popup_animations_enabled() and self.isVisible():
                with QSignalBlocker(self.pill_motion):
                    self.pill_motion.setStartValue(self.pill_position)
                    self.pill_motion.setEndValue(float(index))
                self.pill_motion.start()
            else:
                self.move_pill(float(index))
            self.on_change(value)
        elif self.allow_reselect:
            self.on_change(value)

    def mousePressEvent(self, event):
        index = self.index_at(event.position())
        if index is not None:
            self.choose(index)

    def keyPressEvent(self, event):
        values = [value for _, value in self.options]
        index = values.index(self.current) if self.current in values else 0
        if event.key() == Qt.Key_Left and index > 0:
            self.choose(index - 1)
        elif event.key() == Qt.Key_Right and index < len(values) - 1:
            self.choose(index + 1)
        else:
            super().keyPressEvent(event)


class SettingsSidebarItem(QPushButton):
    """Item da barra lateral: ícone em quadrado colorido, como nos Ajustes do macOS."""

    def __init__(self, label, glyph, color):
        super().__init__(label)
        self.glyph = glyph
        self.color = QColor(color)
        self.light = False
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setFixedHeight(36)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        selected = self.isChecked()
        if selected or self.underMouse():
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(MAC_BLUE) if selected else
                             QColor(0, 0, 0, 14) if self.light else QColor(255, 255, 255, 18))
            painter.drawRoundedRect(QRectF(self.rect()), 8, 8)
        square = QRectF(8, (self.height() - 24) / 2, 24, 24)
        painter.setPen(Qt.NoPen)
        painter.setBrush(self.color)
        painter.drawRoundedRect(square, 6, 6)
        font = QFont("Segoe MDL2 Assets")
        font.setPixelSize(12)
        painter.setFont(font)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(square, Qt.AlignCenter, self.glyph)
        painter.setFont(self.font())
        painter.setPen(QColor("#ffffff") if selected else QColor("#1d1d1f" if self.light else "#f5f5f7"))
        painter.drawText(QRectF(41, 0, self.width() - 45, self.height()), Qt.AlignLeft | Qt.AlignVCenter,
                         self.text())


class SettingsActionButton(QPushButton):
    def paintEvent(self, event):
        painter = QPainter(self)
        if self.isDown() and popup_animations_enabled():
            center = QRectF(self.rect()).center()
            painter.translate(center)
            painter.scale(0.97, 0.97)
            painter.translate(-center)
        option = QStyleOptionButton()
        self.initStyleOption(option)
        self.style().drawControl(QStyle.CE_PushButton, option, painter, self)


class SettingsTitleBar(QWidget):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.setFixedHeight(40)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 0, 14, 0)
        layout.setSpacing(7)
        for label, glyph, color, action in (
                ("Fechar", "×", "#ff5f57", window.close),
                ("Minimizar", "−", "#febc2e", window.showMinimized),
                ("Maximizar ou restaurar", "+", "#28c840", window.toggle_maximized)):
            button = QPushButton()
            button.setFixedSize(14, 14)
            button.setAccessibleName(label)
            button.setToolTip(label)
            button.setStyleSheet(f"""
                QPushButton {{ background: {color}; border: 0; border-radius: 7px; color: #301812; }}
                QPushButton:hover, QPushButton:focus {{ background: {color}; }}
                QPushButton:pressed {{ border: 2px solid rgba(0,0,0,70); }}
            """)
            button.installEventFilter(self)
            button.setProperty("windowGlyph", glyph)
            button.clicked.connect(action)
            layout.addWidget(button)
        title = QLabel(window.windowTitle())
        title.setObjectName("settingsWindowTitle")
        title.setAttribute(Qt.WA_TransparentForMouseEvents)
        layout.addWidget(title, 1, Qt.AlignCenter)
        layout.addSpacing(56)

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Enter, QEvent.FocusIn):
            watched.setText(watched.property("windowGlyph"))
        elif event.type() in (QEvent.Leave, QEvent.FocusOut):
            watched.setText("")
        return super().eventFilter(watched, event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and not self.window.isMaximized():
            self.window.windowHandle().startSystemMove()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.window.toggle_maximized()


class SettingsWallpaperPreview(QWidget):
    image_dropped = Signal(object)
    extensions = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}

    def __init__(self, group):
        super().__init__()
        self.group = group
        self.image = QImage()
        self.preview_screen = None
        self.setFixedHeight(149)
        self.setMinimumWidth(145)
        self.setMaximumWidth(268)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.setAccessibleName("Prévia do papel de parede. Solte um arquivo de imagem para escolher.")
        self.setAcceptDrops(True)

    def sizeHint(self):
        return QSize(268, 149)

    def set_image(self, image, screen):
        self.image = image
        self.preview_screen = screen
        self.update()

    def display_rect(self):
        if self.image.isNull():
            return QRect()
        size = self.image.size().scaled(self.width() - 10, self.height() - 13, Qt.KeepAspectRatio)
        rect = QRect(QPoint(), size)
        rect.moveCenter(self.rect().center() - QPoint(0, 4))
        return rect

    def paintEvent(self, event):
        rect = self.display_rect()
        if rect.isEmpty():
            return
        painter = QPainter(self)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        center = rect.center()
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(125, 138, 157, 100))
        painter.drawRoundedRect(QRectF(center.x() - 13, rect.bottom() + 2, 26, 8), 2, 2)
        painter.drawRoundedRect(QRectF(center.x() - 21, rect.bottom() + 8, 42, 2), 1, 1)
        painter.setBrush(QColor("#343840"))
        painter.drawRoundedRect(QRectF(rect).adjusted(-4, -4, 4, 4), 9, 9)
        painter.save()
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(rect), 6, 6)
        painter.setClipPath(clip)
        painter.drawImage(rect, self.image)
        self.paint_pingo_chrome(painter, rect)
        painter.restore()

    def paint_pingo_chrome(self, painter, rect):
        bar = self.group.top_bar
        lead = self.group.leader
        if bar is not None and self.preview_screen is self.group.top_bar_screen():
            surface = bar.effective_surface()
            light = surface_uses_dark_ink(surface)
            fill, _ = control_glass_colors(light)
            fixed = {"transparent": Qt.transparent, "white": Qt.white, "black": Qt.black}
            painter.fillRect(QRectF(rect.left(), rect.top(), rect.width(), 5), fixed.get(surface, fill))
            ink = QColor(32, 35, 42, 205) if light else QColor(255, 255, 255, 217)
            painter.fillRect(QRectF(rect.center().x() - 9, rect.top() + 2, 18, 1), ink)
            for offset in (8, 13, 18):
                painter.fillRect(QRectF(rect.right() - offset, rect.top() + 2, 3, 1), ink)
        if self.preview_screen is None or not self.group.dock_on_screen(self.preview_screen):
            return
        icons = [item.pixmap for item in self.group.items if not item.is_sep]
        if not icons:
            return
        count = min(len(icons), 12)
        size = min(9.0, (rect.width() * 0.73 - 8) / count)
        if size <= 2:
            return
        width = count * size + 8
        dock = QRectF(rect.center().x() - width / 2, rect.bottom() - size - 8, width, size + 5)
        fill, rim = control_glass_colors(lead is not None and lead.theme_name == "light")
        painter.setPen(QPen(rim, 0.5))
        painter.setBrush(fill)
        painter.drawRoundedRect(dock, 4, 4)
        for index, icon in enumerate(icons[:count]):
            target = QRectF(dock.left() + 4 + index * size, dock.top() + 2, size - 1, size - 1)
            painter.drawPixmap(target, icon, QRectF(icon.rect()))

    @classmethod
    def dropped_image(cls, mime):
        return next((Path(url.toLocalFile()) for url in mime.urls() if url.isLocalFile()
                     and Path(url.toLocalFile()).suffix.casefold() in cls.extensions), None)

    def dragEnterEvent(self, event):
        if self.dropped_image(event.mimeData()) is not None:
            event.acceptProposedAction()

    def dropEvent(self, event):
        source = self.dropped_image(event.mimeData())
        if source is not None:
            self.image_dropped.emit(source)
            event.acceptProposedAction()


class WallpaperTile(QToolButton):
    def __init__(self, action, light):
        super().__init__()
        self.light = light
        self.setDefaultAction(action)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setFixedHeight(88)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        rect = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        if self.underMouse() and popup_animations_enabled():
            center = rect.center()
            painter.translate(center)
            painter.scale(1.02, 1.02)
            painter.translate(-center)
        frame = QRectF(rect.left(), rect.top(), rect.width(), min(rect.height() - 17, rect.width() * 9 / 16))
        frame.moveCenter(QPointF(rect.center().x(), rect.center().y() - 9))
        painter.save()
        clip = QPainterPath()
        clip.addRoundedRect(frame, 9, 9)
        painter.setClipPath(clip)
        pixmap = self.icon().pixmap(QSize(180, 120))
        if not pixmap.isNull():
            source = QRectF(pixmap.rect())
            if source.width() * frame.height() > source.height() * frame.width():
                width = source.height() * frame.width() / frame.height()
                source.adjust((source.width() - width) / 2, 0, -(source.width() - width) / 2, 0)
            else:
                height = source.width() * frame.height() / frame.width()
                source.adjust(0, (source.height() - height) / 2, 0, -(source.height() - height) / 2)
            painter.drawPixmap(frame, pixmap, source)
        painter.restore()
        if self.isChecked() or self.hasFocus():
            painter.setPen(QPen(CONTROL_ACCENT, 2 if self.isChecked() else 1))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(frame.adjusted(1, 1, -1, -1), 8, 8)
        painter.setPen(QColor("#252a32" if self.light else "#f5f5f7"))
        caption = painter.fontMetrics().elidedText(self.text(), Qt.ElideRight, max(0, int(rect.width())))
        painter.drawText(QRectF(rect.left(), frame.bottom() + 3, rect.width(), 17), Qt.AlignCenter, caption)


class SettingsMonitorMap(QWidget):
    def __init__(self, screens, active, light):
        super().__init__()
        self.screens = screens
        self.active = active
        self.light = light
        self.setFixedHeight(96)
        self.setAccessibleName("Posição dos monitores")

    def paintEvent(self, event):
        if not self.screens:
            return
        bounds = QRect()
        for screen in self.screens:
            bounds = bounds.united(screen.geometry())
        scale = min((self.width() - 28) / max(1, bounds.width()), 68 / max(1, bounds.height()))
        origin = QPointF((self.width() - bounds.width() * scale) / 2, 10)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        ink = QColor("#344055" if self.light else "#dce2ee")
        for number, screen in enumerate(self.screens, 1):
            geometry = screen.geometry()
            top = origin + QPointF((geometry.x() - bounds.x()) * scale, (geometry.y() - bounds.y()) * scale)
            rect = QRectF(top, QSize(geometry.width(), geometry.height()) * scale).adjusted(2, 2, -2, -2)
            active = screen is self.active
            fill = QColor(CONTROL_ACCENT if active else ink)
            fill.setAlpha(43 if active else 24)
            painter.setBrush(fill)
            painter.setPen(QPen(CONTROL_ACCENT if active else ink, 1))
            painter.drawRoundedRect(rect, 6, 6)
            painter.setPen(ink)
            painter.drawText(rect, Qt.AlignCenter, str(number))


class SettingsWindow(QWidget):
    """Configurações do Pingo Desk em janela, no estilo dos Ajustes do macOS.
    Pertence ao grupo (não a um dock) para sobreviver quando os docks são recriados."""

    def __init__(self, group):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.group = group
        self.setWindowTitle(f"Configurações — {APP_TITLE}")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.resize(790, 608)
        self.setMinimumSize(650, 460)
        self.frost = None
        self.page_transition = None
        self.preset_undo: tuple[str, dict[str, object]] | None = None
        self.toast = QLabel(self)
        self.toast.setObjectName("settingsToast")
        self.toast.setAlignment(Qt.AlignCenter)
        self.toast.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.toast.hide()
        self.toast_effect = QGraphicsOpacityEffect(self.toast)
        self.toast.setGraphicsEffect(self.toast_effect)
        self.toast_motion = QPropertyAnimation(self.toast_effect, b"opacity", self)
        self.toast_motion.setDuration(180)
        self.toast_motion.finished.connect(lambda: self.toast.hide() if self.toast_effect.opacity() < 0.05 else None)
        self.toast_timer = QTimer(self, singleShot=True, interval=2600, timeout=lambda: self.fade_toast(0.0))
        self.wallpaper_target_name = ""
        self.wallpaper_preview_token = None
        self.wallpaper_edit_token = None
        self.wallpaper_manager = group.wallpapers()
        self.wallpaper_manager.preview_ready.connect(self.wallpaper_preview_loaded, Qt.QueuedConnection)
        self.wallpaper_manager.applied.connect(self.wallpaper_applied)
        self.sidebar = QWidget()
        self.sidebar.setObjectName("settingsSidebar")
        self.sidebar.setFixedWidth(180)
        side = QVBoxLayout(self.sidebar)
        side.setContentsMargins(10, 14, 10, 10)
        side.setSpacing(4)
        self.content = QScrollArea()
        self.content.setWidgetResizable(True)
        self.content.setFrameShape(QScrollArea.NoFrame)
        self.content.setObjectName("settingsContent")
        self.content.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.pages = {}
        self.sidebar_items = []
        for key, label, glyph, color in (
            ("dock", "Dock", "", "#0a84ff"),
            ("appearance", "Aparência", "", "#8e5cf7"),
            ("wallpaper", "Papel de parede", "\ue91b", "#168b87"),
            ("displays", "Monitores", "", "#30b0c7"),
            ("downloads", "Downloads", "", "#30a46c"),
            ("general", "Geral", "", "#8e8e93"),
        ):
            item = SettingsSidebarItem(label, glyph, color)
            item.clicked.connect(lambda _=False, page=key: self.show_page(page))
            side.addWidget(item)
            self.sidebar_items.append((key, item))
        side.addStretch()
        version = QLabel(f"Versão {APP_VERSION}")
        version.setObjectName("settingsCaption")
        side.addWidget(version)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 7, 10, 13)
        layout.setSpacing(0)
        layout.addWidget(SettingsTitleBar(self))
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self.sidebar)
        body.addWidget(self.content, 1)
        layout.addLayout(body, 1)
        self.current_page = "dock"
        self.rebuild()

    def toggle_maximized(self):
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def nativeEvent(self, kind, message):
        msg = wintypes.MSG.from_address(int(message))
        if msg.message == 0x0084 and not self.isMaximized():  # WM_NCHITTEST
            point_x = ctypes.c_short(msg.lParam & 0xffff).value
            point_y = ctypes.c_short((msg.lParam >> 16) & 0xffff).value
            bounds = wintypes.RECT()
            if user32.GetWindowRect(msg.hWnd, ctypes.byref(bounds)):
                border = round(6 * self.devicePixelRatioF())
                left, right = point_x < bounds.left + border, point_x >= bounds.right - border
                top, bottom = point_y < bounds.top + border, point_y >= bounds.bottom - border
                if top:
                    return True, 13 if left else 14 if right else 12
                if bottom:
                    return True, 16 if left else 17 if right else 15
                if left or right:
                    return True, 10 if left else 11
        return super().nativeEvent(kind, message)

    def glass_bounds(self):
        return QRectF(self.rect()).adjusted(10.5, 7.5, -10.5, -13.5)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        bounds = self.glass_bounds()
        paint_glass_panel(painter, bounds, 17, self.window_glass, self.window_rim)
        content = QRectF(self.content.geometry())
        path = QPainterPath()
        path.addRoundedRect(bounds, 17, 17)
        painter.setClipPath(path)
        painter.fillRect(content, self.content_glass)
        painter.fillRect(QRectF(bounds.left(), content.top(), bounds.width(), 1), self.window_rim)

    def sync_frost(self):
        if not self.isVisible() or self.isMinimized():
            if self.frost is not None:
                self.frost.hide()
            return
        if self.frost is None:
            self.frost = BlurBehind(radius=17)
        rect = self.glass_bounds().toAlignedRect()
        self.frost.place(QRect(self.mapToGlobal(rect.topLeft()), rect.size()), int(self.winId()))

    def showEvent(self, event):
        super().showEvent(event)
        BarPopup.disable_native_frame(self)
        self.sync_frost()

    def moveEvent(self, event):
        super().moveEvent(event)
        self.sync_frost()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.sync_frost()

    def hideEvent(self, event):
        if self.frost is not None:
            self.frost.close()
            self.frost.deleteLater()
            self.frost = None
        super().hideEvent(event)

    # ---- estado e estilo --------------------------------------------------
    @property
    def dock(self):
        return self.group.leader

    def light(self):
        return self.dock is not None and self.dock.theme_name == "light"

    def apply_style(self):
        light = self.light()
        self.window_glass = QColor(243, 247, 252, 225) if light else QColor(24, 24, 26, 199)
        self.content_glass = QColor(255, 255, 255, 132) if light else QColor(15, 15, 17, 170)
        self.window_rim = QColor(30, 43, 56, 33) if light else QColor(255, 255, 255, 31)
        self.ink = QColor("#20232a" if light else "#f5f5f7")
        self.neutral = QColor(24, 38, 58, 34) if light else QColor(255, 255, 255, 40)
        caption = "#536073" if light else "#b3b6c0"
        line = "rgba(35,49,64,23)" if light else "rgba(255,255,255,22)"
        card = "rgba(255,255,255,132)" if light else "rgba(255,255,255,11)"
        button = "rgba(38,57,83,17)" if light else "rgba(255,255,255,20)"
        hover = "rgba(38,57,83,29)" if light else "rgba(255,255,255,35)"
        rail = "rgba(38,57,83,42)" if light else "rgba(255,255,255,52)"
        fill = "#1279dc" if light else "#f1f5ff"
        self.setStyleSheet(f"""
            QWidget {{ color: {self.ink.name()}; font-size: 12px; }}
            QWidget#settingsSidebar, QScrollArea#settingsContent, QWidget#settingsPage,
            QScrollArea#settingsContent > QWidget > QWidget {{ background: transparent; }}
            QWidget#settingsSidebar {{ border-right: 1px solid {line}; }}
            QLabel#settingsWindowTitle {{ font-size: 12px; font-weight: 600; }}
            QLabel#settingsTitle {{ font-size: 22px; font-weight: 600; }}
            QLabel#settingsCaption, QLabel#settingsWallpaperStatus {{ color: {caption}; font-size: 11px; }}
            QLabel#settingsWallpaperActive {{
                color: {"#075f41" if light else "#a0f1cc"}; background: rgba(47,167,111,36);
                border: 1px solid rgba(47,167,111,75); border-radius: 8px; padding: 2px 8px;
            }}
            QLabel#settingsSection {{ color: {caption}; font-size: 11px; font-weight: 600; padding-left: 9px; }}
            QWidget#settingsCard {{ background: {card}; border: 1px solid {line}; border-radius: 12px; }}
            QWidget#settingsRule {{ background: {line}; }}
            QLabel#settingsKey, QLabel#settingsBadge {{
                background: {button}; border: 1px solid {line}; border-radius: 6px; padding: 2px 7px;
                font-size: 11px;
            }}
            QLabel#settingsKey {{ font-family: Consolas; }}
            QLabel#settingsToast {{
                background: {"rgba(255,255,255,235)" if light else "rgba(44,44,48,235)"};
                border: 1px solid {line}; border-radius: 17px; padding: 0 16px; font-weight: 600;
            }}
            QPushButton#settingsButton {{
                background: {button}; border: 1px solid {line}; border-radius: 8px; padding: 4px 11px;
            }}
            QPushButton#settingsButton:hover {{ background: {hover}; }}
            QPushButton#settingsButton:pressed {{ background: {rail}; }}
            QPushButton#settingsButton:disabled {{ color: {caption}; }}
            QSlider {{ min-height: 18px; }}
            QSlider::groove:horizontal {{ height: 5px; background: {rail}; border-radius: 2px; }}
            QSlider::sub-page:horizontal {{ background: {fill}; border-radius: 2px; }}
            QSlider::handle:horizontal {{ width: 11px; margin: -3px 0; border-radius: 5px; background: {fill}; }}
            QSlider::handle:horizontal:hover, QSlider::handle:horizontal:pressed {{
                background: #0a84ff; margin: -4px 0; border-radius: 6px;
            }}
            {panel_scrollbar_style(light)}
        """)
        for _, item in self.sidebar_items:
            item.light = light
            item.update()
        self.update()

    def rebuild(self):
        """Recria as páginas a partir da configuração atual (ex.: monitor conectado)."""
        self.apply_style()
        self.show_page(self.current_page)

    def show_page(self, key):
        animate = self.current_page != key and self.isVisible() and popup_animations_enabled()
        if self.page_transition is not None:
            self.page_transition.stop()
            self.page_transition.deleteLater()
            self.page_transition = None
        if self.current_page == "wallpaper" and hasattr(self, "wallpaper_image"):
            self.wallpaper_preview_token = None
            self.wallpaper_image = QImage()
        self.current_page = key
        for name, item in self.sidebar_items:
            item.setChecked(name == key)
        page = QWidget()
        page.setObjectName("settingsPage")
        self.page_layout = QVBoxLayout(page)
        self.page_layout.setContentsMargins(22, 16, 22, 16)
        self.page_layout.setSpacing(8)
        title = QLabel(dict((k, i.text()) for k, i in self.sidebar_items)[key])
        title.setObjectName("settingsTitle")
        self.page_layout.addWidget(title)
        self.page_layout.addSpacing(6)
        getattr(self, f"page_{key}")()
        self.page_layout.addStretch()
        self.content.setWidget(page)
        if animate:
            opacity = QGraphicsOpacityEffect(page)
            page.setGraphicsEffect(opacity)
            transition = self.page_transition = QVariantAnimation(self)
            transition.setStartValue(0.0)
            transition.setEndValue(1.0)
            transition.setDuration(170)
            curve = QEasingCurve(QEasingCurve.BezierSpline)
            curve.addCubicBezierSegment(QPointF(0.16, 1), QPointF(0.3, 1), QPointF(1, 1))
            transition.setEasingCurve(curve)
            layout = self.page_layout

            def animate_page(value):
                opacity.setOpacity(value)
                layout.setContentsMargins(22, 16 + round(5 * (1 - value)), 22, 16)

            def finish_page():
                page.setGraphicsEffect(None)
                self.page_transition = None
                transition.deleteLater()

            transition.valueChanged.connect(animate_page)
            transition.finished.connect(finish_page)
            animate_page(0.0)
            transition.start()

    # ---- blocos de construção ---------------------------------------------
    def card(self, section=None, note=None):
        if section:
            label = QLabel(section)
            label.setObjectName("settingsSection")
            self.page_layout.addWidget(label)
        card = QWidget()
        card.setObjectName("settingsCard")
        card.setAttribute(Qt.WA_StyledBackground)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 2, 14, 2)
        layout.setSpacing(0)
        self.page_layout.addWidget(card)
        if note:
            hint = QLabel(note)
            hint.setObjectName("settingsCaption")
            hint.setWordWrap(True)
            self.page_layout.addWidget(hint)
        self.page_layout.addSpacing(8)
        return layout

    def row(self, card, label, control, detail=None):
        if isinstance(control, ControlSelector):
            control.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        if card.count():
            rule = QWidget()
            rule.setObjectName("settingsRule")
            rule.setAttribute(Qt.WA_StyledBackground)
            rule.setFixedHeight(1)
            card.addWidget(rule)
        row = QWidget()
        row.setMinimumHeight(39)
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 4, 0, 4)
        text = QVBoxLayout()
        text.setSpacing(1)
        text.addWidget(QLabel(label))
        if detail:
            sub = QLabel(detail)
            sub.setObjectName("settingsCaption")
            sub.setStyleSheet("padding: 0;")
            sub.setWordWrap(True)
            text.addWidget(sub)
        line.addLayout(text, 1)
        line.addWidget(control, 0, Qt.AlignVCenter)
        card.addWidget(row)
        return control

    def switch(self, checked, on_toggle, enabled=True):
        control = BluetoothSwitch(self)
        control.set_active(bool(checked))
        control.setEnabled(enabled)
        control.setCursor(Qt.PointingHandCursor)

        def toggle():
            control.set_active(not control.active)
            on_toggle(control.active)

        control.clicked.connect(toggle)
        return control

    def segmented(self, options, current, on_change):
        control = SegmentedControl(options, current, on_change)
        control.light = self.light()
        return control

    def button(self, label, action, enabled=True):
        control = SettingsActionButton(label)
        control.setObjectName("settingsButton")
        control.setCursor(Qt.PointingHandCursor)
        control.setEnabled(enabled)
        control.clicked.connect(action)
        return control

    def set_option(self, key, value):
        if self.dock is not None:
            self.dock.set_option(key, value)
        if key == "theme":
            QTimer.singleShot(175 if popup_animations_enabled() else 0, self, self.rebuild)

    # ---- páginas ----------------------------------------------------------
    def page_dock(self):
        cfg = self.group.cfg
        card = self.card()
        self.row(card, "Tamanho dos ícones", self.segmented(
            list(ICON_SIZES.items()), cfg["icon_size"], lambda v: self.set_option("icon_size", v)))
        self.row(card, "Ampliação", self.switch(cfg["magnify"], lambda on: self.set_option("magnify", on)),
                 "Aumenta os ícones quando o mouse passa por cima.")
        self.row(card, "Animação das janelas",
                 self.switch(cfg["window_dock_animation"],
                             lambda on: self.set_option("window_dock_animation", on)),
                 "As janelas saem do ícone ao abrir e voltam para ele ao minimizar ou fechar.")
        self.row(card, "Ocultar automaticamente",
                 self.switch(cfg["autohide"], lambda on: self.set_option("autohide", on)),
                 "O Dock aparece ao levar o mouse até a borda da tela.")
        card = self.card("Itens")
        self.row(card, "Adicionar aplicativo", self.button("Escolher…", self.pick_apps))
        has_trash = any(item.is_trash for item in self.group.items)
        if has_trash:
            badge = QLabel("✓  No Dock")
            badge.setObjectName("settingsBadge")
            self.row(card, "Lixeira no Dock", badge)
        else:
            self.row(card, "Lixeira no Dock", self.button("Adicionar", self.add_trash))

    def pick_apps(self):
        if self.dock is not None:
            self.dock.pick_apps()

    def add_trash(self):
        if self.dock is not None:
            self.dock.add_trash()
        self.rebuild()

    def show_toast(self, message: str) -> None:
        """Confirmação discreta no rodapé, sem caixa de diálogo."""
        self.toast.setText(message)
        self.toast.adjustSize()
        width = min(self.width() - 80, self.toast.sizeHint().width() + 32)
        self.toast.setGeometry((self.width() - width) // 2, self.height() - 74, width, 34)
        self.toast.show()
        self.toast.raise_()
        self.fade_toast(1.0)
        self.toast_timer.start()

    def fade_toast(self, target: float) -> None:
        self.toast_motion.stop()
        if not popup_animations_enabled():
            self.toast_effect.setOpacity(target)
            self.toast.setVisible(target > 0)
            return
        self.toast_motion.setStartValue(self.toast_effect.opacity())
        self.toast_motion.setEndValue(target)
        self.toast_motion.start()

    def preset_values(self) -> dict[str, object]:
        bar = self.group.top_bar
        values: dict[str, object] = {}
        for key in SETTINGS_PRESETS["balanced"][2]:
            if key == "bar:top_bar_style":
                values[key] = bar.surface if bar is not None else self.group.cfg.get("top_bar_style")
            elif key == "bar:top_bar_clock_context":
                values[key] = bar.clock_context if bar is not None else self.group.cfg.get("top_bar_clock_context")
            else:
                values[key] = self.group.cfg.get(key)
        return values

    def current_preset(self) -> str:
        values = self.preset_values()
        return next((key for key, (_name, _detail, preset) in SETTINGS_PRESETS.items()
                     if preset == values), "custom")

    def apply_values(self, values: dict[str, object]) -> None:
        bar = self.group.top_bar
        for key, value in values.items():
            if key == "bar:top_bar_style":
                if bar is not None:
                    bar.set_surface(value)
            elif key == "bar:top_bar_clock_context":
                if bar is not None:
                    bar.set_clock_context(value)
            elif self.group.cfg.get(key) != value:
                self.set_option(key, value)

    def apply_preset(self, key: str) -> None:
        if key not in SETTINGS_PRESETS or key == self.current_preset():
            return
        name, _detail, values = SETTINGS_PRESETS[key]
        self.preset_undo = (name, self.preset_values())
        self.apply_values(values)
        log(f"perfil rápido aplicado: {name}")
        self.show_toast(f"Perfil {name} aplicado")
        QTimer.singleShot(0, self, self.rebuild)

    def undo_preset(self) -> None:
        if self.preset_undo is None:
            return
        name, values = self.preset_undo
        self.preset_undo = None
        self.apply_values(values)
        self.show_toast(f"Perfil {name} desfeito")
        QTimer.singleShot(0, self, self.rebuild)

    def page_appearance(self):
        cfg = self.group.cfg
        current = self.current_preset()
        card = self.card("Perfis rápidos")
        options = [(name, key) for key, (name, _detail, _values) in SETTINGS_PRESETS.items()]
        detail = (SETTINGS_PRESETS[current][1] if current in SETTINGS_PRESETS
                  else "Personalizado: escolha um perfil ou ajuste cada opção abaixo.")
        self.row(card, "Perfil", self.segmented(options, current, self.apply_preset), detail)
        if self.preset_undo is not None:
            self.row(card, f"Voltar ao que estava antes do perfil {self.preset_undo[0]}",
                     self.button("Desfazer", self.undo_preset))
        card = self.card()
        self.row(card, "Tema", self.segmented(
            (("Automático", "auto"), ("Claro", "light"), ("Escuro", "dark")),
            cfg.get("theme", "auto"), lambda v: self.set_option("theme", v)))
        blur_on = self.dock is not None and self.dock.blur is not None
        self.row(card, "Fundo desfocado",
                 self.switch(blur_on, lambda on: self.set_option("blur", on)))
        bar = self.group.top_bar
        if bar is not None:
            card = self.card("Barra superior")
            styles = ControlSelector("Estilo da barra superior")
            styles.setMinimumWidth(155)
            styles.glass_menu = True
            styles.apply_surface("dock-light" if self.light() else "dock-dark")
            for value, label in TOP_BAR_SURFACES:
                styles.addItem(label, value)
            styles.setCurrentIndex(styles.findData(bar.surface))
            styles.activated.connect(lambda index: bar.set_surface(styles.itemData(index)))
            self.row(card, "Estilo", styles)
            scale = ControlSelector("Escala da barra superior")
            scale.setMinimumWidth(212)
            scale.glass_menu = True
            scale.apply_surface("dock-light" if self.light() else "dock-dark")
            for key, label, _ in TOP_BAR_SCALES:
                scale.addItem(label, key)
            scale.setCurrentIndex(max(0, scale.findData(bar.scale_preference)))
            scale.activated.connect(lambda index: bar.set_scale_preference(scale.itemData(index)))
            self.row(card, "Escala", scale)
            clock = ControlSelector("Informações no relógio")
            clock.setMinimumWidth(212)
            clock.glass_menu = True
            clock.apply_surface("dock-light" if self.light() else "dock-dark")
            clock.addItem("Apenas data e hora", "none")
            clock.addItem("Data, hora e pendências", "tasks")
            clock.setCurrentIndex(max(0, clock.findData(bar.clock_context)))
            clock.activated.connect(lambda index: bar.set_clock_context(clock.itemData(index)))
            self.row(card, "Relógio", clock)

    def page_wallpaper(self):
        from wallpapers import COLLECTION, COLLECTION_DIR, DEFAULT_BACKGROUND, POSITIONS, wallpaper_is_managed

        self.page_layout.setSpacing(5)
        self.wallpaper_source = None
        self.wallpaper_image = QImage()
        self.wallpaper_background = DEFAULT_BACKGROUND
        self.wallpaper_managed = wallpaper_is_managed()
        preview = self.wallpaper_preview = SettingsWallpaperPreview(self.group)
        preview.image_dropped.connect(self.select_wallpaper)
        screens = QGuiApplication.screens()
        self.wallpaper_screens = {screen.name(): screen for screen in screens}
        self.wallpaper_target = ControlSelector("Destino do papel de parede")
        self.wallpaper_target.apply_surface("dock-light" if self.light() else "dock-dark")
        self.wallpaper_target.glass_menu = True
        self.wallpaper_target.addItem("Todos os monitores", "")
        for index, screen in enumerate(screens, 1):
            self.wallpaper_target.addItem(f"Monitor {index}", screen.name())
        self.wallpaper_target.setCurrentIndex(max(0, self.wallpaper_target.findData(self.wallpaper_target_name)))
        self.wallpaper_target_name = self.wallpaper_target.currentData() or ""
        self.wallpaper_target.activated.connect(self.change_wallpaper_target)
        self.wallpaper_target.setVisible(len(screens) > 1)

        preview_card = self.card()
        preview_card.setContentsMargins(10, 5, 10, 5)
        top = QHBoxLayout()
        top.setSpacing(12)
        top.addWidget(preview)
        metadata = QVBoxLayout()
        self.wallpaper_metadata = QLabel("Papel de parede")
        self.wallpaper_metadata.setWordWrap(True)
        metadata.addWidget(self.wallpaper_metadata)
        metadata.addWidget(self.wallpaper_target)
        metadata.addWidget(self.button("+  Adicionar imagem…", self.pick_wallpaper), 0, Qt.AlignLeft)
        self.wallpaper_status = QLabel()
        self.wallpaper_status.setObjectName("settingsWallpaperStatus")
        self.wallpaper_status.setWordWrap(True)
        metadata.addWidget(self.wallpaper_status, 0, Qt.AlignLeft)
        self.wallpaper_active_badge = QLabel("✓  Ativo")
        self.wallpaper_active_badge.setObjectName("settingsWallpaperActive")
        self.wallpaper_active_badge.hide()
        metadata.addWidget(self.wallpaper_active_badge, 0, Qt.AlignLeft)
        top.addLayout(metadata, 1)
        preview_card.addLayout(top)

        gallery = self.card("Coleção 4K e 5K")
        row = QHBoxLayout()
        row.setSpacing(5)
        self.wallpaper_previous = self.button("‹", lambda: self.show_wallpaper_page(self.wallpaper_page - 1))
        self.wallpaper_next = self.button("›", lambda: self.show_wallpaper_page(self.wallpaper_page + 1))
        for button, label in ((self.wallpaper_previous, "Página anterior"), (self.wallpaper_next, "Próxima página")):
            button.setFixedWidth(25)
            button.setAccessibleName(label)
            button.setToolTip(label)
        row.addWidget(self.wallpaper_previous)
        tiles = QWidget()
        self.wallpaper_grid = QGridLayout(tiles)
        self.wallpaper_grid.setContentsMargins(0, 0, 0, 0)
        self.wallpaper_grid.setHorizontalSpacing(6)
        for column in range(4):
            self.wallpaper_grid.setColumnStretch(column, 1)
        row.addWidget(tiles, 1)
        row.addWidget(self.wallpaper_next)
        gallery.addLayout(row)
        self.wallpaper_choices = QActionGroup(preview)
        self.wallpaper_actions = {}
        for filename, name in COLLECTION.items():
            source = COLLECTION_DIR / filename
            action = QAction(name, self.wallpaper_choices)
            action.setCheckable(True)
            action.setEnabled(source.is_file())
            self.wallpaper_choices.addAction(action)
            self.wallpaper_actions[source] = action
            action.triggered.connect(lambda _checked, path=source: self.select_wallpaper(path))
        self.show_wallpaper_page(0)

        framing = self.card("Enquadramento")
        framing.setSpacing(5)
        modes = [(name, POSITIONS[name]) for name in ("Preencher", "Ajustar", "Esticar", "Centralizar")]
        self.wallpaper_modes = self.segmented(modes, POSITIONS["Preencher"], self.change_wallpaper_position)
        framing.addWidget(self.wallpaper_modes, alignment=Qt.AlignLeft)
        self.wallpaper_modes.allow_reselect = True

        rotation = self.group.cfg.get("wallpaper_rotation", {})
        automatic = self.card("Troca automática")
        interval = ControlSelector("Intervalo da troca automática")
        interval.apply_surface("dock-light" if self.light() else "dock-dark")
        interval.setMinimumWidth(190)
        interval.glass_menu = True
        for label, value in (("A cada 30 min", "30min"), ("A cada 1 hora", "hour"),
                             ("Ao iniciar", "startup"), ("Acompanhar tema claro/escuro", "theme")):
            interval.addItem(label, value)
        interval.setCurrentIndex(max(0, interval.findData(rotation.get("mode", "30min"))))
        interval.setEnabled(bool(rotation.get("enabled")) and not self.wallpaper_managed)
        interval.activated.connect(lambda index: self.wallpaper_manager.set_rotation(mode=interval.itemData(index)))

        def toggle_rotation(enabled):
            self.wallpaper_manager.set_rotation(enabled=enabled)
            interval.setEnabled(enabled)

        self.row(automatic, "Alternar imagens da coleção",
                 self.switch(rotation.get("enabled"), toggle_rotation, enabled=not self.wallpaper_managed))
        self.row(automatic, "Quando trocar", interval)
        self.load_wallpaper_target()

    def show_wallpaper_page(self, page):
        from wallpapers import read_wallpaper_preview

        entries = list(self.wallpaper_actions.items())
        pages = max(1, math.ceil(len(entries) / 4))
        self.wallpaper_page = min(max(0, page), pages - 1)
        self.wallpaper_previous.setEnabled(self.wallpaper_page > 0)
        self.wallpaper_next.setEnabled(self.wallpaper_page + 1 < pages)
        while self.wallpaper_grid.count():
            widget = self.wallpaper_grid.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        for index, (source, action) in enumerate(entries[self.wallpaper_page * 4:self.wallpaper_page * 4 + 4]):
            if action.icon().isNull() and action.isEnabled():
                image, size = read_wallpaper_preview(source, 180)
                if not image.isNull():
                    action.setIcon(QIcon(QPixmap.fromImage(image)))
                    action.setToolTip(f"{action.text()} · {size.width()} × {size.height()}")
            self.wallpaper_grid.addWidget(WallpaperTile(action, self.light()), 0, index)
        for index in range(len(entries[self.wallpaper_page * 4:self.wallpaper_page * 4 + 4]), 4):
            self.wallpaper_grid.addWidget(QWidget(), 0, index)

    def change_wallpaper_target(self, index):
        self.wallpaper_target_name = self.wallpaper_target.itemData(index)
        self.load_wallpaper_target()

    def load_wallpaper_target(self):
        from wallpapers import DEFAULT_BACKGROUND, POSITIONS, wallpaper_for_monitor, wallpaper_record_active

        target = self.wallpaper_target.currentData() or ""
        saved = self.wallpaper_manager.preference(target) or {}
        self.wallpaper_edit_token = object()
        self.wallpaper_background = saved.get("background", DEFAULT_BACKGROUND)
        if not QColor(self.wallpaper_background).isValid():
            self.wallpaper_background = DEFAULT_BACKGROUND
        position = saved.get("framing_position", saved.get("position"))
        self.wallpaper_position = position if position in POSITIONS.values() else POSITIONS["Preencher"]
        self.wallpaper_modes.set_value(self.wallpaper_position)
        source = saved.get("source")
        if source and Path(source).is_file():
            try:
                active = wallpaper_record_active(saved, target)
            except OSError:
                active = False
            self.select_wallpaper(Path(source), apply=False, active=active)
            return
        try:
            current = wallpaper_for_monitor(target)
        except OSError:
            current = None
        if current and current.is_file():
            self.select_wallpaper(current, apply=False, active=False)
        elif self.wallpaper_actions:
            self.select_wallpaper(next(iter(self.wallpaper_actions)), apply=False, active=False)

    def select_wallpaper(self, source, *, apply=True, active=False):
        source = Path(source)
        self.wallpaper_source = source
        self.wallpaper_preview_token = object()
        self.wallpaper_edit_token = object()
        self.wallpaper_image = QImage()
        self.set_wallpaper_status("Carregando imagem…")
        self.wallpaper_preview_active = active
        self.wallpaper_manager.load_preview(self.wallpaper_preview_token, source)
        if apply and not self.wallpaper_managed:
            self.apply_selected_wallpaper()

    def wallpaper_preview_loaded(self, token, source, image, size):
        from wallpapers import COLLECTION

        if self.current_page != "wallpaper" or token is not self.wallpaper_preview_token:
            return
        if image.isNull():
            self.wallpaper_source = None
            self.wallpaper_preview.set_image(QImage(), None)
            self.set_wallpaper_status("Não foi possível abrir a imagem escolhida.")
            return
        self.wallpaper_source, self.wallpaper_image, self.wallpaper_image_size = source, image, size
        name = COLLECTION.get(source.name, source.stem)
        self.wallpaper_metadata.setText(f"{name} · {size.width()} × {size.height()}")
        self.wallpaper_choices.setExclusive(False)
        for action in self.wallpaper_choices.actions():
            action.setChecked(action is self.wallpaper_actions.get(source))
        self.wallpaper_choices.setExclusive(True)
        self.update_wallpaper_preview()
        if self.wallpaper_status.text() == "Carregando imagem…":
            self.set_wallpaper_status(
                "Gerenciado pela organização." if self.wallpaper_managed else
                "" if self.wallpaper_preview_active else "Escolha um enquadramento para aplicar.",
                active=self.wallpaper_preview_active and not self.wallpaper_managed)

    def change_wallpaper_position(self, position):
        self.wallpaper_position = position
        self.update_wallpaper_preview()
        self.wallpaper_edit_token = object()
        self.apply_selected_wallpaper()

    def wallpaper_framing(self):
        return dict(zoom=100, horizontal=0, vertical=0, background=self.wallpaper_background)

    def update_wallpaper_preview(self):
        from wallpapers import wallpaper_preview

        if self.wallpaper_image.isNull():
            return
        screen = self.wallpaper_screens.get(self.wallpaper_target.currentData()) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        monitor = screen.geometry().size() * screen.devicePixelRatio()
        preview = wallpaper_preview(self.wallpaper_image, self.wallpaper_image_size, monitor,
                                    self.wallpaper_position, **self.wallpaper_framing())
        self.wallpaper_preview.set_image(preview, screen)

    def pick_wallpaper(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Escolher papel de parede", "", "Imagens (*.jpg *.jpeg *.png *.bmp *.webp)")
        if path:
            self.select_wallpaper(Path(path))

    def apply_selected_wallpaper(self):
        if self.wallpaper_source is None or self.wallpaper_managed:
            return
        self.set_wallpaper_status("Aplicando…")
        self.wallpaper_manager.request(self.wallpaper_edit_token, self.wallpaper_source,
                                       self.wallpaper_target_name, self.wallpaper_position,
                                       self.wallpaper_framing())

    def set_wallpaper_status(self, text, *, active=False):
        self.wallpaper_status.setText(text)
        self.wallpaper_status.setVisible(bool(text))
        self.wallpaper_active_badge.setVisible(active)

    def wallpaper_applied(self, token, record, error):
        if self.current_page != "wallpaper":
            return
        if token is None:
            if error:
                self.set_wallpaper_status(error)
            elif record is not None and self.wallpaper_status.text() != "Aplicando…":
                self.load_wallpaper_target()
            return
        if token is self.wallpaper_edit_token:
            self.set_wallpaper_status(error, active=record is not None and not error)

    def screen_label(self, number, screen):
        label = f"Monitor {number}"
        if screen.model().strip():
            label += f" · {screen.model().strip()}"
        if screen is QGuiApplication.primaryScreen():
            label += " (principal)"
        return label

    def page_displays(self):
        screens = QGuiApplication.screens()
        active = self.group.top_bar_screen() if self.group.top_bar is not None else QGuiApplication.primaryScreen()
        monitor_map = SettingsMonitorMap(screens, active, self.light())
        self.page_layout.addWidget(monitor_map)
        card = self.card("Mostrar o Dock em", "A mudança recria o Dock nas telas escolhidas.")
        for number, screen in enumerate(screens, 1):
            key = screen_preference_key(screen)
            self.row(card, self.screen_label(number, screen), self.switch(
                self.group.dock_on_screen(screen),
                lambda on, monitor=key: self.group.set_dock_monitor(monitor, on)))
        if self.group.top_bar is not None:
            card = self.card("Barra superior", "Automática acompanha a tela principal do Windows.")
            options = [("Automática", None)] + [(f"Monitor {n}", screen_preference_key(s))
                                                for n, s in enumerate(screens, 1)]
            def select_monitor(key):
                self.group.set_top_bar_monitor(key)
                monitor_map.active = self.group.top_bar_screen()
                monitor_map.update()

            self.row(card, "Tela", self.segmented(options, self.group.cfg.get("top_bar_monitor") or None,
                                                  select_monitor))

    def page_general(self):
        lead = self.dock
        card = self.card()
        managed = DEV_MODE or TRAY_PREVIEW or SHELL_PROTOTYPE
        state = "off" if managed else startup_state()
        startup = self.switch(state == "on", self.toggle_startup, enabled=not managed)
        if managed:
            startup.setToolTip("A inicialização automática está desativada nesta prévia.")
            detail = "Indisponível na prévia de desenvolvimento."
        elif state == "stale":
            detail = "A entrada atual abre outra cópia do Pingo Desk. Ative para corrigir."
        else:
            detail = None
        self.row(card, "Iniciar com o Windows", startup, detail)
        card = self.card("Atalhos de teclado")
        self.row(card, "Ocultar o Dock",
                 self.keycaps(self.group.cfg["hotkey"] if lead is None or lead.hotkey_ok else None))
        self.row(card, "Navegar pelo Dock",
                 self.keycaps(DOCK_FOCUS_SHORTCUT if lead is None or lead.focus_hotkey_ok else None))
        card = self.card("Backup e restauração",
                         "Inclui preferências, apps do Dock, agenda e notas. Antes de importar ou "
                         "restaurar, uma cópia dos dados atuais fica na pasta backups.")
        self.row(card, "Exportar configurações", self.button("Exportar…", self.export_settings))
        self.row(card, "Importar configurações", self.button("Importar…", self.import_settings))
        self.row(card, "Restaurar padrões", self.button("Restaurar…", self.reset_settings),
                 "Volta às preferências e apps iniciais. Agenda e notas continuam.")
        card = self.card("Ajuda e atualizações")
        self.row(card, "Como usar o Pingo Desk", self.button("Abrir", self.group.show_welcome))
        if lead is not None and lead.update_info:
            self.row(card, f"Versão {lead.update_info['version']} disponível",
                     self.button("Atualizar…", lead.start_update))
        elif lead is not None and update_source(self.group.cfg):
            self.row(card, "Atualizações", self.button("Procurar", lambda: lead.check_updates(manual=True)))



    def page_downloads(self):
        cfg = self.group.cfg
        folder = download_folder(cfg)
        card = self.card(None, "Cole links de redes sociais e do YouTube no ícone de download da barra superior.")
        self.row(card, "Pasta dos vídeos", self.button("Alterar…", self.choose_download_folder), str(folder))
        if cfg.get("download_folder"):
            self.row(card, "Voltar para a pasta Downloads", self.button("Restaurar", lambda: self.set_download_option("download_folder", "")))
        quality = str(cfg.get("download_quality") or "best")
        card = self.card("Qualidade", "Quando o vídeo não tem a qualidade escolhida, o Pingo Desk baixa a "
                                      "mais próxima abaixo dela. Só áudio salva o som do vídeo.")
        self.row(card, "Qualidade do vídeo", self.segmented(
            [(label, key) for key, label in DOWNLOAD_QUALITIES], quality if quality in dict(DOWNLOAD_QUALITIES) else "best",
            lambda value: self.set_download_option("download_quality", value)))

    def set_download_option(self, key, value):
        self.group.cfg[key] = value
        self.group.save()
        if key == "download_folder":
            QTimer.singleShot(0, self, self.rebuild)

    def choose_download_folder(self):
        current = str(download_folder(self.group.cfg))
        folder = QFileDialog.getExistingDirectory(self, "Pasta dos vídeos baixados", current)
        if folder:
            self.set_download_option("download_folder", str(Path(folder)))
            self.show_toast(f"Vídeos serão salvos em {Path(folder).name or folder}")

    def toggle_startup(self, enabled: bool) -> None:
        try:
            set_startup(enabled)
        except OSError as error:
            log(f"não foi possível alterar Iniciar com o Windows: {error}")
            QMessageBox.warning(self, "Iniciar com o Windows",
                                "O Windows não permitiu alterar a inicialização automática "
                                f"({error.strerror or error}). Verifique se alguma política ou "
                                "antivírus bloqueia o registro do usuário.")
        QTimer.singleShot(0, self, self.rebuild)

    @staticmethod
    def data_files() -> settings_backup.DataFiles:
        return settings_backup.DataFiles(CONFIG_PATH, AGENDA_PATH, NOTES_PATH)

    def export_settings(self) -> None:
        suggested = Path.home() / "Documents" / f"PingoDesk-backup-{time.strftime('%Y-%m-%d')}.json"
        path, _ = QFileDialog.getSaveFileName(self, "Exportar configurações", str(suggested),
                                              "Backup do Pingo Desk (*.json)")
        if not path:
            return
        self.group.save()
        try:
            settings_backup.export_bundle(Path(path), self.data_files(), APP_VERSION)
        except OSError as error:
            QMessageBox.warning(self, "Exportar configurações",
                                f"Não foi possível salvar o arquivo: {error.strerror or error}.")
            return
        log(f"configurações exportadas para {path}")
        self.show_toast(f"Configurações exportadas para {Path(path).name}")

    def import_settings(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Importar configurações", str(Path.home() / "Documents"),
                                              "Backup do Pingo Desk (*.json)")
        if not path:
            return
        try:
            bundle = settings_backup.read_bundle(Path(path), DEFAULT_CONFIG)
        except settings_backup.BackupError as error:
            QMessageBox.warning(self, "Importar configurações", f"{error}\n\nNada foi alterado.")
            return
        answer = QMessageBox.question(
            self, "Importar configurações",
            "Substituir as configurações, a agenda e as notas atuais pelas do arquivo? "
            "Uma cópia dos dados atuais fica guardada e o Pingo Desk será recarregado.",
            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
        if answer != QMessageBox.Yes:
            return
        self.apply_data_change(lambda: settings_backup.apply_bundle(bundle, self.data_files(), DATA_DIR / "backups"),
                               f"configurações importadas de {path}")

    def reset_settings(self) -> None:
        answer = QMessageBox.question(
            self, "Restaurar padrões",
            "Voltar às preferências e aos apps iniciais do Pingo Desk? A agenda e as notas "
            "continuam, e uma cópia das configurações atuais fica guardada.",
            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
        if answer != QMessageBox.Yes:
            return
        self.apply_data_change(lambda: settings_backup.reset_config(self.data_files(), DATA_DIR / "backups"),
                               "padrões de fábrica restaurados")

    def apply_data_change(self, change, message: str) -> None:
        """Grava sem o dock sobrescrever depois (save ao sair) e recarrega tudo."""
        try:
            saved = change()
        except OSError as error:
            QMessageBox.warning(self, "Pingo Desk", f"Não foi possível gravar: {error.strerror or error}. "
                                                    "Os dados atuais foram mantidos.")
            return
        log(f"{message}; cópia anterior em {saved}" if saved else message)
        lock_data_writes()
        restart_app()

    @staticmethod
    def keycaps(shortcut):
        if not shortcut:
            label = QLabel("Indisponível")
            label.setObjectName("settingsCaption")
            return label
        keys = QWidget()
        layout = QHBoxLayout(keys)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        for key in shortcut.split("+"):
            label = QLabel(key)
            label.setObjectName("settingsKey")
            layout.addWidget(label)
        keys.setAccessibleName(shortcut)
        return keys

def pingo_icon() -> QIcon:
    """Ícone do Pingo Desk para as janelas próprias (Configurações, boas-vindas)."""
    if FROZEN:
        icon = QFileIconProvider().icon(QFileInfo(sys.executable))
        if not icon.isNull():
            return icon
    return QIcon(str(APP_DIR / "installer" / "pingodesk.ico"))


def selftest() -> int:
    """Confere um build: monta o dock completo por alguns segundos e sai.
    Não migra nada nem mexe no registro. Resultado em selftest.log (pasta de dados)
    e no código de saída (0 = ok). Use com APPDATA apontando para uma pasta de teste."""
    import traceback

    out = DATA_DIR / "selftest.log"
    try:
        app = QApplication(sys.argv[:1])
        app.setStyle("Fusion")
        configure_ui_font(app)
        dock = Dock()
        dock.show()
        QTimer.singleShot(3000, app.quit)
        app.exec()
        items = [it for it in dock.items if not it.is_sep]
        out.write_text(f"ok {APP_TITLE} {APP_VERSION}: {len(items)} itens, "
                       f"lixeira={any(it.is_trash for it in items)}, tema={dock.theme_name}, "
                       f"desfoque={dock.blur is not None and dock.blur.blur_on}, "
                       f"atalho={dock.hotkey_ok}\n", encoding="utf-8")
        return 0
    except Exception:
        out.write_text(traceback.format_exc(), encoding="utf-8")
        return 1


class PowerStatus(ctypes.Structure):
    _fields_ = [
        ("ac", wintypes.BYTE), ("flags", wintypes.BYTE),
        ("percent", wintypes.BYTE), ("saver", wintypes.BYTE),
        ("remaining", wintypes.DWORD), ("full_life", wintypes.DWORD),
    ]


class BatterySymbol(QWidget):
    base_width = 25
    base_height = 16

    def __init__(self):
        super().__init__()
        self.set_scale(1.0)
        self.percent = 0
        self.charging = False

    def set_scale(self, scale):
        self.setFixedSize(round(self.base_width * scale), round(self.base_height * scale))

    @property
    def low(self):
        return self.percent <= 20 and not self.charging

    def low_color(self):
        return QColor("#a82731" if status_ink(self).lightness() < 128 else "#ff918b")

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.scale(self.width() / self.base_width, self.height() / self.base_height)
        ink = status_ink(self)
        dark_ink = ink.lightness() < 128
        painter.setPen(QPen(status_ink(self, 210), 1.3))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(QRectF(0.95, 3.1, 20.45, 9.8), 2.45, 2.45)
        painter.setPen(Qt.NoPen)
        painter.setBrush(status_ink(self, 182))
        painter.drawRoundedRect(QRectF(22.7, 6.1, 1.65, 3.8), 0.7, 0.7)

        width = 16.75 * self.percent / 100
        if width > 0:
            color = self.low_color() if self.low else ink
            painter.setBrush(color)
            painter.drawRoundedRect(QRectF(2.8, 5, width, 6), min(width / 2, 1.2), 1.2)

        if self.charging:
            bolt = QPainterPath(QPointF(11.7, 3.5))
            bolt.lineTo(8.2, 8.4)
            bolt.lineTo(10.8, 8.4)
            bolt.lineTo(10.25, 12.4)
            bolt.lineTo(14.0, 7.05)
            bolt.lineTo(11.4, 7.05)
            bolt.closeSubpath()
            edge = QColor("#e8fff0" if dark_ink else "#172e25")
            painter.setPen(QPen(edge, 0.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.setBrush(QColor("#14613c" if dark_ink else "#54d794"))
            painter.drawPath(bolt)


STATUS_BUTTON_STYLE = "QToolButton { background: transparent; border: 0; }"


def status_ink(widget, alpha=255):
    ink = QColor(widget.property("statusInk") or Qt.white)
    ink.setAlpha(alpha)
    return ink


def glyph_is_dark(pixmap):
    """Se o glifo foi desenhado com tinta escura (barra branca)."""
    image = pixmap.toImage()
    for y in range(image.height()):
        for x in range(image.width()):
            color = image.pixelColor(x, y)
            if color.alpha() > 200:
                return color.lightness() < 128
    return False


def status_glyph_canvas(widget, width, height):
    scale = widget.property("statusScale") or 1.0
    dpr = max(2.0, widget.devicePixelRatioF())
    pixmap = QPixmap(round(round(width * scale) * dpr), round(round(height * scale) * dpr))
    pixmap.setDevicePixelRatio(dpr)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.scale(pixmap.width() / (dpr * width), pixmap.height() / (dpr * height))
    return pixmap, painter


def status_icon_with_shadow(pixmap, strength=1.0):
    size = pixmap.deviceIndependentSize().toSize()
    dpr = pixmap.devicePixelRatio()
    if glyph_is_dark(pixmap):
        # Na barra branca a sombra escura deslocada borra o glifo escuro:
        # mantém só o glifo, na mesma posição e tamanho da versão com sombra.
        plain = QPixmap((size + QSize(2, 2)) * dpr)
        plain.setDevicePixelRatio(dpr)
        plain.fill(Qt.transparent)
        painter = QPainter(plain)
        painter.drawPixmap(QPointF(1, 0.5), pixmap)
        painter.end()
        return QIcon(plain)
    mask = pixmap.copy()
    painter = QPainter(mask)
    painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
    painter.fillRect(QRectF(0, 0, size.width(), size.height()), Qt.black)
    painter.end()

    shaded = QPixmap((size + QSize(2, 2)) * dpr)
    shaded.setDevicePixelRatio(dpr)
    shaded.fill(Qt.transparent)
    painter = QPainter(shaded)
    painter.setOpacity(0.2 * strength)
    for x, y in ((0, 1), (2, 1), (0.5, 2), (1.5, 2), (1, 2.5)):
        painter.drawPixmap(QPointF(x, y), mask)
    painter.setOpacity(0.5 * strength)
    painter.drawPixmap(QPointF(1, 1.5), mask)
    painter.setOpacity(1)
    painter.drawPixmap(QPointF(1, 0.5), pixmap)
    painter.end()
    return QIcon(shaded)


_proto(ole32.CoCreateInstance, ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p,
       wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))

MMDEVICE_ENUMERATOR = uuid.UUID("bcde0395-e52f-467c-8e3d-c4579291692e").bytes_le
IMMDEVICE_ENUMERATOR = uuid.UUID("a95664d2-9614-4f35-a746-de8db63617e6").bytes_le
IAUDIO_ENDPOINT_VOLUME = uuid.UUID("5cdf2c82-841e-4546-9722-0cf74078229a").bytes_le


def com_method(interface, index, result, *arguments):
    vtable = ctypes.cast(interface, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(result, ctypes.c_void_p, *arguments)(vtable[index])


def system_volume(new_level=None):
    initialized = ole32.CoInitializeEx(None, 2)  # COINIT_APARTMENTTHREADED
    if initialized < 0 and initialized != -2147417850:  # RPC_E_CHANGED_MODE
        return None
    enumerator, device, endpoint = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    try:
        if ole32.CoCreateInstance(MMDEVICE_ENUMERATOR, None, 1, IMMDEVICE_ENUMERATOR,
                                   ctypes.byref(enumerator)) < 0:
            return None
        default_device = com_method(enumerator, 4, ctypes.c_long, ctypes.c_int, ctypes.c_int,
                                    ctypes.POINTER(ctypes.c_void_p))
        if default_device(enumerator, 0, 1, ctypes.byref(device)) < 0:  # eRender, eMultimedia
            return None
        activate = com_method(device, 3, ctypes.c_long, ctypes.c_void_p, wintypes.DWORD,
                              ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
        if activate(device, IAUDIO_ENDPOINT_VOLUME, 1, None, ctypes.byref(endpoint)) < 0:
            return None
        scalar, muted = ctypes.c_float(), wintypes.BOOL()
        get_level = com_method(endpoint, 9, ctypes.c_long, ctypes.POINTER(ctypes.c_float))
        get_mute = com_method(endpoint, 15, ctypes.c_long, ctypes.POINTER(wintypes.BOOL))
        if new_level is not None:
            set_level = com_method(endpoint, 7, ctypes.c_long, ctypes.c_float, ctypes.c_void_p)
            if set_level(endpoint, max(0, min(100, new_level)) / 100, None) < 0:
                return None
            if new_level > 0 and get_mute(endpoint, ctypes.byref(muted)) >= 0 and muted.value:
                set_mute = com_method(endpoint, 14, ctypes.c_long, wintypes.BOOL, ctypes.c_void_p)
                set_mute(endpoint, False, None)
        if get_level(endpoint, ctypes.byref(scalar)) < 0 or get_mute(endpoint, ctypes.byref(muted)) < 0:
            return None
        return round(scalar.value * 100), bool(muted.value)
    finally:
        for interface in (endpoint, device, enumerator):
            if interface:
                com_method(interface, 2, wintypes.ULONG)(interface)  # IUnknown::Release
        if initialized >= 0:
            ole32.CoUninitialize()


_NIGHT_LIGHT_KEY = (r"Software\Microsoft\Windows\CurrentVersion\CloudStore\Store"
                    r"\DefaultAccount\Current\default$windows.data.bluelightreduction."
                    r"bluelightreductionstate\windows.data.bluelightreduction.bluelightreductionstate")


# Blob CloudStore: cabeçalho "CB" + timestamp varint nos bytes 10–14, tamanho do bloco
# interno no byte 18; o bloco interno começa no 19 e leva "10 00" logo após "CB\x01\x00"
# quando a luz está ligada. O Windows só aplica a mudança se o timestamp for renovado.
_NIGHT_LIGHT_ON_MARK = b"\x10\x00"


def _night_light_blob():
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _NIGHT_LIGHT_KEY) as key:
        data, reg_type = winreg.QueryValueEx(key, "Data")
    if (len(data) < 25 or data[:4] != b"CB\x01\x00" or data[10:15][-1] >= 0x80
            or data[19:23] != b"CB\x01\x00"):
        return None, reg_type
    return bytearray(data), reg_type


def night_light_enabled() -> bool | None:
    try:
        data, _ = _night_light_blob()
    except OSError:
        return None
    return None if data is None else data[23:25] == _NIGHT_LIGHT_ON_MARK


def set_night_light(enabled: bool) -> bool:
    try:
        data, reg_type = _night_light_blob()
        if data is None:
            return False
        if (data[23:25] == _NIGHT_LIGHT_ON_MARK) != enabled:
            if enabled:
                data[23:23] = _NIGHT_LIGHT_ON_MARK
            else:
                del data[23:25]
        data[18] = 0x15 if enabled else 0x13
        stamp, now = bytearray(), int(time.time())
        for _ in range(5):
            stamp.append((now & 0x7F) | 0x80)
            now >>= 7
        stamp[-1] &= 0x7F
        data[10:15] = stamp
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _NIGHT_LIGHT_KEY, 0,
                            winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, "Data", 0, reg_type, bytes(data))
        return True
    except OSError:
        return False


wlanapi = ctypes.WinDLL("wlanapi")
_proto(wlanapi.WlanOpenHandle, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
       ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.HANDLE))
_proto(wlanapi.WlanEnumInterfaces, wintypes.DWORD, wintypes.HANDLE, ctypes.c_void_p,
       ctypes.POINTER(ctypes.c_void_p))
_proto(wlanapi.WlanScan, wintypes.DWORD, wintypes.HANDLE, ctypes.c_void_p,
       ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
_proto(wlanapi.WlanFreeMemory, None, ctypes.c_void_p)
_proto(wlanapi.WlanCloseHandle, wintypes.DWORD, wintypes.HANDLE, ctypes.c_void_p)
_proto(wlanapi.WlanGetAvailableNetworkList, wintypes.DWORD, wintypes.HANDLE, ctypes.c_void_p,
       wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
_proto(wlanapi.WlanConnect, wintypes.DWORD, wintypes.HANDLE, ctypes.c_void_p,
       ctypes.c_void_p, ctypes.c_void_p)
_proto(wlanapi.WlanSetProfile, wintypes.DWORD, wintypes.HANDLE, ctypes.c_void_p,
       wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.BOOL, ctypes.c_void_p,
       ctypes.POINTER(wintypes.DWORD))
_proto(wlanapi.WlanGetProfileList, wintypes.DWORD, wintypes.HANDLE, ctypes.c_void_p,
       ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
_proto(wlanapi.WlanDeleteProfile, wintypes.DWORD, wintypes.HANDLE, ctypes.c_void_p,
       wintypes.LPCWSTR, ctypes.c_void_p)
_proto(wlanapi.WlanQueryInterface, wintypes.DWORD, wintypes.HANDLE, ctypes.c_void_p,
       wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD),
       ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p)
_proto(wlanapi.WlanSetInterface, wintypes.DWORD, wintypes.HANDLE, ctypes.c_void_p,
       wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p)
WLAN_RADIO_STATE_OPCODE = 4
WLAN_RADIO_ON, WLAN_RADIO_OFF = 1, 2
WLAN_PROFILE_USER = 2


class WlanInterfaceInfo(ctypes.Structure):
    _fields_ = [("guid", ctypes.c_ubyte * 16), ("description", wintypes.WCHAR * 256),
                ("state", wintypes.DWORD)]


class WlanAvailableNetwork(ctypes.Structure):
    _fields_ = [("profile", wintypes.WCHAR * 256), ("ssid_size", wintypes.DWORD),
                ("ssid", ctypes.c_ubyte * 32), ("bss_type", wintypes.DWORD),
                ("bssid_count", wintypes.DWORD), ("connectable", wintypes.BOOL),
                ("reason", wintypes.DWORD), ("phy_count", wintypes.DWORD),
                ("phy_types", wintypes.DWORD * 8), ("more_phy_types", wintypes.BOOL),
                ("signal", wintypes.DWORD), ("secured", wintypes.BOOL),
                ("authentication", wintypes.DWORD), ("cipher", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("reserved", wintypes.DWORD)]


class WlanConnectionParameters(ctypes.Structure):
    _fields_ = [("mode", wintypes.DWORD), ("profile", wintypes.LPCWSTR),
                ("ssid", ctypes.c_void_p), ("bssids", ctypes.c_void_p),
                ("bss_type", wintypes.DWORD), ("flags", wintypes.DWORD)]


class WlanProfileInfo(ctypes.Structure):
    _fields_ = [("name", wintypes.WCHAR * 256), ("flags", wintypes.DWORD)]


class WlanPhyRadioState(ctypes.Structure):
    _fields_ = [("index", wintypes.DWORD), ("software", wintypes.DWORD),
                ("hardware", wintypes.DWORD)]


def open_wlan():
    version, handle = wintypes.DWORD(), wintypes.HANDLE()
    if wlanapi.WlanOpenHandle(2, None, ctypes.byref(version), ctypes.byref(handle)):
        return None
    return handle


def wlan_interfaces(handle):
    entries = ctypes.c_void_p()
    if wlanapi.WlanEnumInterfaces(handle, None, ctypes.byref(entries)):
        return []
    try:
        return [bytes(interface.guid) for interface in wlan_entries(entries, WlanInterfaceInfo)]
    finally:
        wlanapi.WlanFreeMemory(entries)


def wlan_entries(entries, entry_type):
    count = wintypes.DWORD.from_address(entries.value).value
    offset = 2 * ctypes.sizeof(wintypes.DWORD)
    return (entry_type * count).from_address(entries.value + offset)


def available_wifi_details():
    handle = open_wlan()
    if not handle:
        return {}
    networks = {}
    try:
        for guid in wlan_interfaces(handle):
            entries = ctypes.c_void_p()
            if wlanapi.WlanGetAvailableNetworkList(handle, guid, 0, None, ctypes.byref(entries)):
                continue
            try:
                for entry in wlan_entries(entries, WlanAvailableNetwork):
                    if not entry.ssid_size or not entry.connectable:
                        continue
                    ssid = bytes(entry.ssid[:entry.ssid_size])
                    name = ssid.decode("utf-8", errors="replace")
                    previous = networks.get(name)
                    if previous is None or (bool(entry.profile), entry.signal) > (bool(previous[2]), previous[5]):
                        networks[name] = (guid, ssid, entry.profile, entry.authentication,
                                          entry.cipher, entry.signal, bool(entry.secured))
            finally:
                wlanapi.WlanFreeMemory(entries)
    finally:
        wlanapi.WlanCloseHandle(handle, None)
    return networks


def saved_wifi_profiles():
    handle = open_wlan()
    if not handle:
        return {}
    profiles = {}
    try:
        for guid in wlan_interfaces(handle):
            entries = ctypes.c_void_p()
            if wlanapi.WlanGetProfileList(handle, guid, None, ctypes.byref(entries)):
                continue
            try:
                for entry in wlan_entries(entries, WlanProfileInfo):
                    profiles.setdefault(entry.name, {})[guid] = bool(entry.flags & 1)
            finally:
                wlanapi.WlanFreeMemory(entries)
    finally:
        wlanapi.WlanCloseHandle(handle, None)
    return profiles


def wifi_radio_state(enable=None):
    handle = open_wlan()
    if not handle:
        return None, False
    states = []
    changed = True
    try:
        for guid in wlan_interfaces(handle):
            entries = ctypes.c_void_p()
            size = wintypes.DWORD()
            if wlanapi.WlanQueryInterface(handle, guid, WLAN_RADIO_STATE_OPCODE, None,
                                          ctypes.byref(size), ctypes.byref(entries), None):
                continue
            try:
                offset = ctypes.sizeof(wintypes.DWORD)
                entry_size = ctypes.sizeof(WlanPhyRadioState)
                if size.value < offset:
                    continue
                count = min(wintypes.DWORD.from_address(entries.value).value,
                            (size.value - offset) // entry_size, 64)
                radios = (WlanPhyRadioState * count).from_address(entries.value + offset)
                for radio in radios:
                    states.append(radio.software == WLAN_RADIO_ON and radio.hardware == WLAN_RADIO_ON)
                    if enable is not None:
                        setting = WlanPhyRadioState(radio.index, WLAN_RADIO_ON if enable else WLAN_RADIO_OFF, 0)
                        changed &= not wlanapi.WlanSetInterface(
                            handle, guid, WLAN_RADIO_STATE_OPCODE, entry_size, ctypes.byref(setting), None
                        )
            finally:
                wlanapi.WlanFreeMemory(entries)
    finally:
        wlanapi.WlanCloseHandle(handle, None)
    return (any(states) if states else None), bool(states) and changed


def temporary_wifi_profile(name, ssid, authentication, cipher, password, automatic, hidden=False):
    from xml.sax.saxutils import escape

    mode = "auto" if automatic else "manual"
    non_broadcast = "<nonBroadcast>true</nonBroadcast>" if hidden else ""
    key = ""
    if password:
        raw_key = authentication != "WPA3SAE" and re.fullmatch(r"[0-9a-fA-F]{64}", password)
        key_type = "networkKey" if raw_key else "passPhrase"
        key = (f"<sharedKey><keyType>{key_type}</keyType><protected>false</protected>"
               f"<keyMaterial>{escape(password)}</keyMaterial></sharedKey>")
    return (
        '<WLANProfile xmlns="http://www.microsoft.com/networking/WLAN/profile/v1">'
        f"<name>{escape(name)}</name><SSIDConfig><SSID><hex>{ssid.hex().upper()}</hex>"
        f"</SSID>{non_broadcast}</SSIDConfig><connectionType>ESS</connectionType><connectionMode>{mode}</connectionMode>"
        f"<MSM><security><authEncryption><authentication>{authentication}</authentication>"
        f"<encryption>{cipher}</encryption><useOneX>false</useOneX></authEncryption>"
        f"{key}</security></MSM></WLANProfile>"
    )


def request_wifi_scan():
    handle = open_wlan()
    if not handle:
        return None
    pending = False
    try:
        for guid in wlan_interfaces(handle):
            pending |= wlanapi.WlanScan(handle, guid, None, None, None) == 0
        return handle if pending else None
    finally:
        if not pending:
            wlanapi.WlanCloseHandle(handle, None)


MAC_BLUE = "#0a84ff"


def draw_wifi_glyph(painter, center, scale, color, level=100, dim=None):
    """Glifo de Wi-Fi (três arcos e ponto) centrado em `center`; `scale` 1 ≈ 14 px."""
    painter.save()
    painter.translate(center.x() - 7 * scale, center.y() - 6 * scale)
    painter.scale(scale, scale)
    faded = dim if dim is not None else QColor(color.red(), color.green(), color.blue(), 80)
    for radius, threshold in ((3.6, 1), (6.6, 40), (9.6, 70)):
        painter.setPen(QPen(color if level >= threshold else faded, 1.7, Qt.SolidLine, Qt.RoundCap))
        painter.drawArc(QRectF(7 - radius, 11 - radius, 2 * radius, 2 * radius), 45 * 16, 90 * 16)
    painter.setPen(Qt.NoPen)
    painter.setBrush(color)
    painter.drawEllipse(QPointF(7, 11), 1.35, 1.35)
    painter.restore()


def draw_lock_glyph(painter, center, color):
    painter.save()
    painter.setPen(QPen(color, 1.3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    painter.setBrush(Qt.NoBrush)
    x, y = center.x(), center.y()
    shackle = QPainterPath(QPointF(x - 2.8, y - 0.5))
    shackle.lineTo(x - 2.8, y - 3)
    shackle.arcTo(QRectF(x - 2.8, y - 5.8, 5.6, 5.6), 180, -180)
    shackle.lineTo(x + 2.8, y - 0.5)
    painter.drawPath(shackle)
    painter.setPen(Qt.NoPen)
    painter.setBrush(color)
    painter.drawRoundedRect(QRectF(x - 4.2, y - 0.8, 8.4, 6.4), 1.4, 1.4)
    painter.restore()


def wifi_signal_words(level):
    if level is None or level < 0:
        return ""
    return "sinal forte" if level >= 70 else "sinal bom" if level >= 40 else "sinal fraco"


class WifiNetworkDelegate(QStyledItemDelegate):
    """Linha de rede no padrão do painel Bluetooth: selo com o sinal, nome, detalhe e ação."""

    def __init__(self, popup):
        super().__init__(popup)
        self.popup = popup

    def sizeHint(self, option, index):
        return QSize(0, 50)

    def paint(self, painter, option, index):
        popup = self.popup
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(option.rect)
        enabled = bool(option.state & QStyle.State_Enabled)
        hovered = enabled and bool(option.state & (QStyle.State_MouseOver | QStyle.State_Selected))
        if hovered:
            painter.setPen(Qt.NoPen)
            painter.setBrush(popup.highlight)
            painter.drawRoundedRect(rect.adjusted(0, 1, 0, -1), 12, 12)
        name = index.data(Qt.UserRole)
        level = index.data(Qt.UserRole + 2)
        level = 100 if level is None or level < 0 else level
        badge = QRectF(rect.left() + 9, rect.center().y() - 15, 30, 30)
        painter.setPen(Qt.NoPen)
        painter.setBrush(popup.neutral)
        painter.drawEllipse(badge)
        faded = QColor(popup.ink)
        faded.setAlpha(70)
        draw_wifi_glyph(painter, badge.center() + QPointF(0, 1), 1.0, popup.ink, level, faded)

        connecting = popup.connecting_to() == name
        right = 10
        if connecting:
            paint_bluetooth_activity(painter, QPointF(rect.right() - 17, rect.center().y()),
                                     popup.secondary, popup.activity)
            right = 34
        elif hovered:
            pill = QRectF(rect.right() - 84, rect.center().y() - 13, 76, 26)
            painter.setPen(Qt.NoPen)
            painter.setBrush(CONTROL_ACCENT)
            painter.drawRoundedRect(pill, 13, 13)
            font = QFont(option.font)
            font.setPixelSize(12)
            font.setWeight(QFont.DemiBold)
            painter.setFont(font)
            painter.setPen(Qt.white)
            painter.drawText(pill, Qt.AlignCenter, "Conectar")
            right = 92
        elif index.data(Qt.UserRole + 1):
            draw_lock_glyph(painter, QPointF(rect.right() - 17, rect.center().y()), QColor(popup.secondary))
            right = 30

        text = rect.adjusted(50, 0, -right, 0)
        font = QFont(option.font)
        font.setPixelSize(13)
        font.setWeight(QFont.Medium)
        painter.setFont(font)
        painter.setPen(popup.ink)
        shown = painter.fontMetrics().elidedText(index.data(Qt.DisplayRole), Qt.ElideRight, max(0, int(text.width())))
        painter.drawText(text.adjusted(0, 7, 0, -24), Qt.AlignBottom | Qt.AlignLeft, shown)
        font.setPixelSize(11)
        font.setWeight(QFont.Normal)
        painter.setFont(font)
        detail, color = popup.network_detail(index)
        painter.setPen(color)
        shown = painter.fontMetrics().elidedText(detail, Qt.ElideRight, max(0, int(text.width())))
        painter.drawText(text.adjusted(0, 27, 0, -6), Qt.AlignTop | Qt.AlignLeft, shown)
        painter.restore()


class WifiConnectedRow(QWidget):
    """Rede conectada: selo azul com o glifo branco, nome e qualidade do sinal."""

    def __init__(self, popup):
        super().__init__(popup)
        self.popup = popup
        self.name = ""
        self.detail = ""
        self.setFixedHeight(50)

    def paintEvent(self, event):
        popup = self.popup
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        badge = QRectF(9, self.height() / 2 - 15, 30, 30)
        painter.setPen(Qt.NoPen)
        painter.setBrush(CONTROL_ACCENT)
        painter.drawEllipse(badge)
        draw_wifi_glyph(painter, badge.center() + QPointF(0, 1), 1.0, QColor("#ffffff"))
        reserved = popup.disconnect.width() + 14 if popup.disconnect.isVisible() else 10
        text = QRectF(50, 0, self.width() - 50 - reserved, self.height())
        font = QFont(self.font())
        font.setPixelSize(13)
        font.setWeight(QFont.DemiBold)
        painter.setFont(font)
        painter.setPen(popup.ink)
        painter.drawText(text.adjusted(0, 7, 0, -24), Qt.AlignBottom | Qt.AlignLeft,
                         painter.fontMetrics().elidedText(self.name, Qt.ElideRight, max(0, int(text.width()))))
        font.setPixelSize(11)
        font.setWeight(QFont.Normal)
        painter.setFont(font)
        painter.setPen(popup.secondary)
        painter.drawText(text.adjusted(0, 27, 0, -6), Qt.AlignTop | Qt.AlignLeft,
                         painter.fontMetrics().elidedText(self.detail, Qt.ElideRight, max(0, int(text.width()))))


class WifiActivityButton(QPushButton):
    def __init__(self, popup):
        super().__init__(popup)
        self.popup = popup
        self.setFixedSize(30, 30)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName("Procurar redes")
        self.setToolTip(self.accessibleName())

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        center = QRectF(self.rect()).center()
        if (self.underMouse() or self.hasFocus()) and self.isEnabled():
            painter.setPen(Qt.NoPen)
            painter.setBrush(self.popup.highlight)
            painter.drawEllipse(center, 14, 14)
        scanning = self.popup.scanning()
        painter.setOpacity(1 if self.isEnabled() or scanning else 0.42)
        paint_bluetooth_activity(painter, center, self.popup.ink, self.popup.activity if scanning else None)


class WifiCheckBox(QCheckBox):
    def sizeHint(self):
        metrics = self.fontMetrics()
        return QSize(28 + metrics.horizontalAdvance(self.text()), max(26, metrics.height() + 6))

    def minimumSizeHint(self):
        return self.sizeHint()

    def hitButton(self, position):
        return self.rect().contains(position)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        ink = self.palette().color(QPalette.WindowText)
        outline = QColor(ink)
        outline.setAlpha(155 if self.underMouse() else 100)
        fill = QColor(CONTROL_ACCENT) if self.isChecked() else QColor(ink)
        if not self.isChecked():
            fill.setAlpha(26 if self.underMouse() else 14)
        painter.setOpacity(1 if self.isEnabled() else 0.48)
        indicator = QRectF(3, (self.height() - 16) / 2, 16, 16)
        painter.setBrush(fill)
        painter.setPen(Qt.NoPen if self.isChecked() else QPen(outline, 1))
        painter.drawRoundedRect(indicator, 5, 5)
        if self.isChecked():
            tick = QPainterPath(QPointF(indicator.left() + 4, indicator.top() + 8))
            tick.lineTo(indicator.left() + 7, indicator.top() + 11)
            tick.lineTo(indicator.left() + 12, indicator.top() + 5)
            painter.setPen(QPen(Qt.white, 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.drawPath(tick)
        if self.hasFocus():
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(CONTROL_ACCENT, 1))
            painter.drawRoundedRect(indicator.adjusted(-2, -2, 2, 2), 6, 6)
        painter.setPen(ink)
        painter.drawText(QRect(27, 0, max(0, self.width() - 27), self.height()),
                         Qt.AlignLeft | Qt.AlignVCenter, self.text())


def connection_popup_space(bar, area):
    bar_top = bar.mapToGlobal(QPoint()).y()
    bar_bottom = bar.mapToGlobal(QPoint(0, bar.height())).y()
    below = max(area.top(), bar_bottom + 7)
    above = min(area.bottom() + 1, bar_top - 7)
    return below, above, bar_top, bar_bottom


def place_connection_popup(popup, bar, align_right, height, width=320):
    area = bar.controls.screen().availableGeometry()
    below, above, bar_top, bar_bottom = connection_popup_space(bar, area)
    room_below = area.bottom() + 1 - below
    room_above = above - area.top()
    opens_below = room_below >= height or room_below >= room_above
    popup.setFixedSize(min(width, area.width()), max(1, min(height, max(room_below, room_above))))
    anchor_x = align_right - popup.width()
    x = max(area.left(), min(anchor_x, area.right() - popup.width() + 1))
    if opens_below:
        popup.move(x, below)
        return QPoint(x, max(area.top(), bar_bottom))
    popup.move(x, above - popup.height())
    return QPoint(x, min(area.bottom() + 1, bar_top) - popup.height())


class ProcessEntry(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD),
        ("heap", ctypes.c_size_t), ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
        ("parent", wintypes.DWORD), ("priority", wintypes.LONG), ("flags", wintypes.DWORD),
        ("exe", wintypes.WCHAR * 260),
    ]


_proto(kernel32.CreateToolhelp32Snapshot, wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD)
_proto(kernel32.Process32FirstW, wintypes.BOOL, wintypes.HANDLE, ctypes.POINTER(ProcessEntry))
_proto(kernel32.Process32NextW, wintypes.BOOL, wintypes.HANDLE, ctypes.POINTER(ProcessEntry))
_proto(kernel32.ProcessIdToSessionId, wintypes.BOOL, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD))

# O executável principal vem primeiro para evitar usar o ícone de um auxiliar.
BACKGROUND_APPS = (
    ("Discord", ("discord.exe", "discordcanary.exe", "discordptb.exe")),
    ("Dropbox", ("dropbox.exe",)),
    ("Epic Games", ("epicgameslauncher.exe",)),
    ("Google Drive", ("googledrivefs.exe",)),
    ("Logitech G HUB", ("lghub.exe",)),
    ("Microsoft Teams", ("ms-teams.exe", "teams.exe")),
    ("NVIDIA", ("nvidia app.exe", "nvidiashare.exe")),
    ("OBS Studio", ("obs64.exe",)),
    ("OneDrive", ("onedrive.exe",)),
    ("PowerToys", ("powertoys.exe",)),
    ("Steam", ("steam.exe",)),
    ("Telegram", ("telegram.exe",)),
    ("TranslucentTB", ("translucenttb.exe",)),
    ("Wallpaper Engine", ("wallpaper64.exe", "wallpaper32.exe", "wallpaperservice32_c.exe")),
    ("WhatsApp", ("whatsapp.root.exe", "whatsapp.exe")),
)


_proto(shell32.SHGetKnownFolderPath, ctypes.c_long, ctypes.c_void_p, wintypes.DWORD,
       wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p))


def tray_executable_path(value, folders):
    value = os.path.expandvars(value.strip().strip('"'))
    match = re.match(r"^(\{[0-9a-f-]{36}\})(?=[\\/])", value, re.IGNORECASE)
    if match:
        key = match[1].casefold()
        if key not in folders:
            guid = ctypes.create_string_buffer(uuid.UUID(key).bytes_le)
            path = ctypes.c_void_p()
            result = shell32.SHGetKnownFolderPath(guid, 0, None, ctypes.byref(path))
            try:
                folders[key] = ctypes.wstring_at(path) if result == 0 and path else ""
            finally:
                if path:
                    ole32.CoTaskMemFree(path)
        if not folders[key]:
            return ""
        value = folders[key] + value[match.end():]
    return os.path.normcase(os.path.normpath(value)) if os.path.isabs(value) else ""


def legacy_registered_background_apps(folders):
    key = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\TrayNotify"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as root:
            stream, kind = winreg.QueryValueEx(root, "IconStreams")
    except OSError:
        return {}
    header_size, record_size, path_size = 20, 1640, 528
    if kind != winreg.REG_BINARY or len(stream) < header_size or (len(stream) - header_size) % record_size:
        return {}
    apps = {}
    for offset in range(header_size, len(stream), record_size):
        value = stream[offset:offset + path_size].decode("utf-16-le", errors="replace").split("\0", 1)[0]
        try:
            path = tray_executable_path(codecs.decode(value, "rot_13"), folders)
        except ValueError:
            continue
        if path.endswith(".exe"):
            apps.setdefault(path, Path(path).stem)
    return apps


def registered_background_apps():
    """Lê as preferências de ícones do perfil, sem consultar a interface do Explorer."""
    registrations = {}
    folders = {}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\NotifyIconSettings") as root:
            for index in range(winreg.QueryInfoKey(root)[0]):
                try:
                    with winreg.OpenKey(root, winreg.EnumKey(root, index)) as key:
                        value, _ = winreg.QueryValueEx(key, "ExecutablePath")
                        if not isinstance(value, str):
                            continue
                        path = tray_executable_path(value, folders)
                        if not path or not path.endswith(".exe"):
                            continue
                        try:
                            label, _ = winreg.QueryValueEx(key, "InitialTooltip")
                        except OSError:
                            label = ""
                        if isinstance(label, str):
                            label = next(iter(label.strip().splitlines()), "")[:80]
                        else:
                            label = ""
                        if label and not label.startswith("@"):
                            registrations.setdefault(path, label)
                        else:
                            registrations.setdefault(path, Path(path).stem)
                except (OSError, ValueError):
                    continue
    except OSError:
        pass
    for path, label in legacy_registered_background_apps(folders).items():
        registrations.setdefault(path, label)
    return registrations


def background_apps():
    """Consulta uma vez, ao abrir o painel, os apps reconhecidos nesta sessão."""
    current = wintypes.DWORD()
    if not kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(current)):
        return []
    snapshot = kernel32.CreateToolhelp32Snapshot(0x02, 0)  # TH32CS_SNAPPROCESS
    if snapshot == ctypes.c_void_p(-1).value:
        return []
    registrations = registered_background_apps()
    names = {exe for _, executables in BACKGROUND_APPS for exe in executables}
    names.update(os.path.basename(path) for path in registrations)
    # Vários ícones do sistema usam estes processos como hospedeiros.
    names.difference_update({"explorer.exe", "sihost.exe", "svchost.exe", "systemsettings.exe"})
    processes = {}
    entry = ProcessEntry(size=ctypes.sizeof(ProcessEntry))
    try:
        found = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while found:
            name = entry.exe.casefold()
            if name in names:
                session = wintypes.DWORD()
                if kernel32.ProcessIdToSessionId(entry.pid, ctypes.byref(session)) and session.value == current.value:
                    processes.setdefault(name, []).append(entry.pid)
            found = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)

    apps = []
    known_pids = set()
    for label, executables in BACKGROUND_APPS:
        pids = [pid for name in executables for pid in processes.get(name, ())]
        if pids:
            path = next((path for pid in pids if (path := process_image_path(pid))), "")
            apps.append((label, pids, path))
            known_pids.update(pids)

    registered = {}
    for pids in processes.values():
        for pid in pids:
            if pid in known_pids:
                continue
            path = process_image_path(pid)
            key = os.path.normcase(os.path.normpath(path)) if path else ""
            if key in registrations:
                registered.setdefault(key, (registrations[key], [], path))[1].append(pid)
    return sorted(apps + list(registered.values()), key=lambda app: app[0].casefold())


class PeripheralBattery(QWidget):
    def __init__(self):
        super().__init__()
        self.icon = QLabel()
        self.level = StatusPercent()
        # Mesmo alinhamento do percentual da bateria do computador.
        self.level.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        layout.addWidget(self.icon)
        layout.addWidget(self.level)
        self.hide()

    def display(self, name, kind, percent, light):
        ink = QColor("#252a32" if light else "#ffffff")
        # Tipografia, cor de alerta e sombra iguais às da bateria do computador.
        low = "#a82731" if light else "#ff918b"
        style = "font-weight: 500;" + (f" color: {low};" if percent <= 20 else "")
        if self.level.styleSheet() != style:
            self.level.setStyleSheet(style)
        self.level.graphicsEffect().setColor(QColor(0, 0, 0, 45 if light else 200))
        self.level.setText(f"{percent}%")
        self.setToolTip(f"{name} · {percent}%")
        self.setAccessibleName(f"{name}, bateria {percent}%")
        pixmap, painter = status_glyph_canvas(self, 16, 16)
        painter.setPen(QPen(ink, 1.45, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        if kind == "headphones":
            painter.drawArc(QRectF(2.3, 2.4, 11.4, 11.4), 0, 180 * 16)
            painter.drawRoundedRect(QRectF(2.3, 8, 3.1, 5.3), 1.25, 1.25)
            painter.drawRoundedRect(QRectF(10.6, 8, 3.1, 5.3), 1.25, 1.25)
        elif kind == "mouse":
            painter.drawRoundedRect(QRectF(4, 1.75, 8, 12.5), 4, 4)
            painter.drawLine(QPointF(8, 4), QPointF(8, 6))
        elif kind == "keyboard":
            painter.drawRoundedRect(QRectF(1.5, 4, 13, 8), 1.5, 1.5)
            for x in (4, 7, 10, 12):
                painter.drawPoint(QPointF(x, 6.5))
            painter.drawLine(QPointF(5, 9.5), QPointF(11, 9.5))
        elif kind == "gamepad":
            outline = QPainterPath(QPointF(5, 4.5))
            outline.lineTo(11, 4.5)
            outline.cubicTo(13.5, 4.5, 14.3, 7.5, 14.9, 10.3)
            outline.cubicTo(15.5, 13, 12.7, 13.7, 11, 10.7)
            outline.lineTo(5, 10.7)
            outline.cubicTo(3.3, 13.7, .5, 13, 1.1, 10.3)
            outline.cubicTo(1.7, 7.5, 2.5, 4.5, 5, 4.5)
            outline.closeSubpath()
            painter.drawPath(outline)
            painter.drawLine(QPointF(3.8, 7.7), QPointF(6.2, 7.7))
            painter.drawLine(QPointF(5, 6.5), QPointF(5, 8.9))
            painter.drawPoint(QPointF(10.6, 7.2))
            painter.drawPoint(QPointF(12, 8.5))
        else:
            painter.drawRoundedRect(QRectF(2, 3, 12, 8), 1.5, 1.5)
            painter.drawLine(QPointF(6, 13), QPointF(10, 13))
        painter.end()
        icon = status_icon_with_shadow(pixmap, 0.2 if light else 1.0)
        extent = round(18 * (self.property("statusScale") or 1.0))
        self.icon.setPixmap(icon.pixmap(QSize(extent, extent), self.devicePixelRatioF()))
        self.show()


def status_number_width(metrics, text):
    digit_width = max(metrics.horizontalAdvance(digit) for digit in "0123456789")
    return sum(digit_width if character.isdigit() else metrics.horizontalAdvance(character)
               for character in text)


def paint_status_number(painter, rect, text):
    metrics = painter.fontMetrics()
    digit_width = max(metrics.horizontalAdvance(digit) for digit in "0123456789")
    x = rect.left()
    for character in text:
        width = digit_width if character.isdigit() else metrics.horizontalAdvance(character)
        painter.drawText(QRectF(x, rect.top(), width, rect.height()), Qt.AlignCenter, character)
        x += width


class StatusPercent(QLabel):
    def __init__(self):
        super().__init__(alignment=Qt.AlignRight | Qt.AlignVCenter)

    def sizeHint(self):
        size = super().sizeHint()
        size.setWidth(status_number_width(self.fontMetrics(), "100%"))
        return size

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setFont(self.font())
        painter.setPen(self.palette().color(QPalette.WindowText))
        rect = QRectF(self.contentsRect())
        if not self.alignment() & Qt.AlignLeft:
            rect.setLeft(rect.right() - status_number_width(painter.fontMetrics(), self.text()))
        paint_status_number(painter, rect, self.text())


class TopStatusButton(QToolButton):
    press_scale = 0.96

    def __init__(self):
        super().__init__()
        self.setStyleSheet(STATUS_BUTTON_STYLE)
        self.setFixedSize(30, 26)
        self.setIconSize(QSize(20, 20))
        self.setCursor(Qt.PointingHandCursor)
        self.active = False
        self.motion_level = 0.0
        self.motion_scale = 1.0
        self.motion = QVariantAnimation(self)
        self.motion.setDuration(150)
        curve = QEasingCurve(QEasingCurve.BezierSpline)
        curve.addCubicBezierSegment(QPointF(0.16, 1), QPointF(0.3, 1), QPointF(1, 1))
        self.motion.setEasingCurve(curve)
        self.motion.valueChanged.connect(self.advance_motion)
        self.pressed.connect(self.update_motion)
        self.released.connect(self.update_motion)

    def set_active(self, active):
        if self.active != active:
            self.active = active
            self.update_motion()

    def enterEvent(self, event):
        super().enterEvent(event)
        self.update_motion()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.update_motion()

    def update_motion(self):
        level = 1.0 if self.active else 0.5 if self.underMouse() else 0.0
        target = QPointF(level, self.press_scale if self.isDown() else 1.0)
        self.motion.stop()
        if self.isVisible() and popup_animations_enabled():
            with QSignalBlocker(self.motion):
                self.motion.setStartValue(QPointF(self.motion_level, self.motion_scale))
                self.motion.setEndValue(target)
            self.motion.start()
        else:
            target.setY(1.0)
            self.advance_motion(target)

    def advance_motion(self, point):
        self.motion_level = point.x()
        self.motion_scale = point.y()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.translate(rect.center())
        painter.scale(self.motion_scale, self.motion_scale)
        painter.translate(-rect.center())
        tint = status_ink(self, round(45 * self.motion_level))
        active_level = max(0.0, 2 * self.motion_level - 1)
        painter.setPen(QPen(status_ink(self, round(36 * active_level)), 1))
        painter.setBrush(tint)
        painter.drawRoundedRect(rect, 7, 7)
        painter.setOpacity(0.9 + 0.1 * self.motion_level)
        self.paint_content(painter)

    def paint_content(self, painter):
        rect = QRect(QPoint(), self.iconSize())
        rect.moveCenter(self.rect().center())
        self.icon().paint(painter, rect, Qt.AlignCenter)


class TopBarClock(TopStatusButton):
    separator = "  ·  "

    def __init__(self):
        super().__init__()
        self.date_text = ""
        self.time_text = ""
        self.date_runs = ()
        self.context = None
        self.context_width = 0
        self.appointment = None  # (texto da pílula, descrição, urgente)
        self.appointment_width = 0
        self.setToolTip("Abrir calendário")

    def set_datetime(self, date, time):
        if self.date_text == date and self.time_text == time:
            return
        self.date_text = date
        self.time_text = time
        self.date_runs = tuple(filter(None, re.split(r"(\d+)", date)))
        self.fit_text()
        self.update_description()
        self.update()

    def set_context(self, pending, width):
        if (pending, width) == (self.context, self.context_width):
            return
        self.context, self.context_width = pending, width
        self.fit_text()
        self.update_description()
        self.update()

    def set_appointment(self, appointment, width):
        if (appointment, width) == (self.appointment, self.appointment_width):
            return
        self.appointment, self.appointment_width = appointment, width
        self.fit_text()
        self.update_description()
        self.update()

    def extra_width(self):
        # O compromisso próximo tem prioridade sobre o contador de pendências.
        return self.appointment_width if self.appointment else self.context_width

    def update_description(self):
        detail = ""
        if self.appointment and self.appointment_width:
            detail = self.appointment[1]
        elif self.context is not None and self.context_width:
            detail = ("Sem pendências" if not self.context else "1 pendência" if self.context == 1
                      else f"{self.context} pendências")
        self.setToolTip("Abrir calendário" + (f" · {detail}" if detail else ""))
        self.setAccessibleName(f"{self.date_text}{self.separator}{self.time_text}. {self.toolTip()}")

    def fonts(self):
        date = QFont(self.font())
        date.setWeight(QFont.Medium)
        hour = QFont(date)
        hour.setWeight(QFont.DemiBold)
        return date, hour

    def measure(self):
        date, hour = self.fonts()
        metrics = QFontMetrics(date)
        widths = [status_number_width(metrics, run) if run.isdigit() else metrics.horizontalAdvance(run)
                  for run in self.date_runs]
        return date, hour, widths, metrics.horizontalAdvance(self.separator), status_number_width(
            QFontMetrics(hour), self.time_text)

    def base_width(self):
        _, _, widths, separator, hour = self.measure()
        return sum(widths) + separator + hour + round(16 * (self.property("statusScale") or 1.0))

    def fit_text(self):
        self.setFixedWidth(self.base_width() + self.extra_width())

    def paint_content(self, painter):
        date, hour, widths, separator, hour_width = self.measure()
        date_width = sum(widths)
        x = (self.width() - date_width - separator - hour_width - self.extra_width()) / 2
        ink = status_ink(self)
        shadow = QColor(0, 0, 0, 166) if ink.lightness() >= 128 else QColor(0, 0, 0, 28)
        muted = status_ink(self, 205 if ink.lightness() >= 128 else 220)
        for y, date_ink, separator_ink, hour_ink in (
                (1, shadow, shadow, shadow), (0, muted, status_ink(self, 120), ink)):
            painter.setFont(date)
            painter.setPen(date_ink)
            left = x
            for run, width in zip(self.date_runs, widths):
                rect = QRectF(left, y, width, self.height())
                if run.isdigit():
                    paint_status_number(painter, rect, run)
                else:
                    painter.drawText(rect, Qt.AlignLeft | Qt.AlignVCenter, run)
                left += width
            painter.setPen(separator_ink)
            painter.drawText(QRectF(left, y, separator, self.height()), Qt.AlignCenter, self.separator)
            painter.setFont(hour)
            painter.setPen(hour_ink)
            paint_status_number(painter, QRectF(left + separator, y, hour_width, self.height()), self.time_text)
        if self.appointment and self.appointment_width:
            self.paint_appointment(painter, x + date_width + separator + hour_width, date, muted, ink)
        elif self.context_width:
            self.paint_context(painter, x + date_width + separator + hour_width, date, muted)

    def paint_appointment(self, painter, left, font, muted, ink):
        scale = self.property("statusScale") or 1.0
        height = round(16 * scale)
        gap = round(8 * scale)
        rect = QRectF(left + gap, (self.height() - height) / 2, self.appointment_width - gap, height)
        text, _description, urgent = self.appointment
        alert = {"now": QColor("#ff453a"), "soon": QColor("#ffd60a")}.get(urgent)
        painter.setPen(Qt.NoPen)
        painter.setBrush(status_ink(self, 20))
        painter.drawRoundedRect(rect, height / 2, height / 2)
        inner = rect.adjusted(round(8 * scale), 0, -round(8 * scale), 0)
        # Ponto discreto antes; amarelo nos últimos 5 minutos; vermelho na hora.
        radius = 2.6 * scale
        painter.setBrush(alert if alert is not None else status_ink(self, 110))
        painter.drawEllipse(QPointF(inner.left() + radius, rect.center().y()), radius, radius)
        inner.setLeft(inner.left() + 2 * radius + round(5 * scale))
        font.setPixelSize(round(10 * scale))
        painter.setFont(font)
        # Tempo com algarismos de largura fixa (não pula a cada minuto); o título
        # é que cede espaço, com reticências. Sombra de 1 px como no relógio.
        metrics = painter.fontMetrics()
        when, separator, title = text.partition(" · ")
        when_width = min(inner.width(), status_number_width(metrics, when))
        rest = metrics.elidedText(separator + title, Qt.ElideRight, max(0, int(inner.width() - when_width)))
        light_ink = ink.lightness() >= 128
        shadow = QColor(0, 0, 0, 150 if light_ink else 0)
        for offset, pen in ((1, shadow), (0, ink if urgent else muted)):
            if not pen.alpha():
                continue
            painter.setPen(pen)
            line = inner.translated(0, offset)
            paint_status_number(painter, QRectF(line.left(), line.top(), when_width, line.height()), when)
            if separator:
                painter.drawText(QRectF(line.left() + when_width, line.top(), line.width() - when_width,
                                        line.height()), Qt.AlignLeft | Qt.AlignVCenter, rest)

    def paint_context(self, painter, left, font, ink):
        scale = self.property("statusScale") or 1.0
        height = round(16 * scale)
        gap = round(8 * scale)
        rect = QRectF(left + gap, (self.height() - height) / 2, self.context_width - gap, height)
        painter.setPen(Qt.NoPen)
        painter.setBrush(status_ink(self, 20))
        painter.drawRoundedRect(rect, height / 2, height / 2)
        font.setPixelSize(round(10 * scale))
        painter.setFont(font)
        painter.setPen(ink)
        if not self.context:
            text = "Sem pendências"
        elif self.context == 1:
            text = "1 pendência"
        else:
            text = f"{min(self.context, 99)}{'+' if self.context > 99 else ''} pend."
        text = painter.fontMetrics().elidedText(text, Qt.ElideRight, max(0, int(rect.width() - 10)))
        painter.drawText(rect.adjusted(5, 0, -5, 0), Qt.AlignCenter, text)


class DesktopButton(TopStatusButton):
    def __init__(self):
        super().__init__()
        self.setAccessibleName("Mostrar Área de Trabalho")
        self.setToolTip("Mostrar Área de Trabalho (Win+D)")
        self.minimized_windows = []
        self.clicked.connect(self.toggle_desktop)

    def refresh_icon(self):
        pixmap, painter = status_glyph_canvas(self, 20, 18)
        outline = QRectF(2.0, 3.25, 16, 11.5)
        painter.setPen(QPen(status_ink(self), 1.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawRoundedRect(outline, 2.2, 2.2)
        painter.drawLine(QPointF(7, 12), QPointF(13, 12))
        painter.end()
        self.setIcon(status_icon_with_shadow(pixmap))

    def toggle_desktop(self):
        if SHELL_PROTOTYPE:
            if self.minimized_windows:
                for hwnd, pid in self.minimized_windows:
                    if window_pid(hwnd) == pid and user32.IsIconic(hwnd):
                        user32.ShowWindowAsync(hwnd, SW_RESTORE)
                self.minimized_windows.clear()
            else:
                self.minimized_windows = [
                    (hwnd, pid) for hwnd, pid in app_windows()
                    if pid != os.getpid() and not user32.IsIconic(hwnd)
                    and user32.ShowWindowAsync(hwnd, 6)  # SW_MINIMIZE
                ]
            return
        windows, d = 0x5B, 0x44  # VK_LWIN, D
        user32.keybd_event(windows, 0, 0, 0)
        user32.keybd_event(d, 0, 0, 0)
        user32.keybd_event(d, 0, KEYEVENTF_KEYUP, 0)
        user32.keybd_event(windows, 0, KEYEVENTF_KEYUP, 0)


NOTES_PATH = DATA_DIR / "notas.json"


class NotesTaskDelegate(QStyledItemDelegate):
    """Linha de pendência com indicador circular e ação contextual."""

    def __init__(self, popup):
        super().__init__(popup)
        self.popup = popup

    def sizeHint(self, option, index):
        return QSize(option.rect.width(), 34)

    @staticmethod
    def circle_rect(rect):
        return QRectF(rect.left() + 6, rect.center().y() - 8.5, 17, 17)

    @staticmethod
    def remove_rect(rect):
        return QRectF(rect.right() - 26, rect.center().y() - 10, 20, 20)

    def paint(self, painter, option, index):
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        ink = QColor(self.popup.ink)
        rect = QRectF(option.rect)
        key = index.data(Qt.UserRole + 1)
        kind, animation = self.popup.task_animations.get(key, (None, None))
        progress = float(animation.currentValue()) if animation is not None else 1.0
        hovered = kind != "remove" and bool(option.state & QStyle.State_MouseOver)
        if kind == "enter":
            painter.setOpacity(progress)
            painter.translate(0, 5 * (1 - progress))
        elif kind == "remove":
            painter.setOpacity(1 - progress)
            painter.translate(0, -5 * progress)
        if hovered:
            fill = self.popup.highlight
            painter.setPen(Qt.NoPen)
            painter.setBrush(fill)
            painter.drawRoundedRect(rect.adjusted(0, 1, 0, -1), 10, 10)
        done = bool(index.data(Qt.UserRole))
        circle = self.circle_rect(rect)
        outline = QColor(self.popup.secondary)
        outline.setAlpha(150)
        painter.setPen(QPen(outline, 1.3))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(circle.adjusted(0.5, 0.5, -0.5, -0.5))
        checked = (progress if done else 1 - progress) if kind == "toggle" else float(done)
        if checked:
            painter.save()
            center = circle.center()
            scale = 0.65 + 0.35 * checked + (0.14 * math.sin(math.pi * checked))
            painter.translate(center)
            painter.scale(scale, scale)
            painter.translate(-center)
            painter.setOpacity(painter.opacity() * checked)
            painter.setPen(Qt.NoPen)
            painter.setBrush(CONTROL_ACCENT)
            painter.drawEllipse(circle)
            tick = QPainterPath(QPointF(circle.left() + 4.6, center.y() + 0.3))
            tick.lineTo(circle.left() + 7.4, center.y() + 3)
            tick.lineTo(circle.right() - 4.3, center.y() - 3)
            painter.setPen(QPen(Qt.white, 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(tick)
            painter.restore()
        font = QFont(option.font)
        font.setStrikeOut(done)
        painter.setFont(font)
        text_ink = self.popup.secondary if done else ink
        painter.setPen(text_ink)
        text_rect = rect.adjusted(32, 0, -32 if hovered else -6, 0)
        painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter,
                         painter.fontMetrics().elidedText(index.data(Qt.DisplayRole), Qt.ElideRight,
                                                          int(text_rect.width())))
        if hovered:
            cross = QColor(ink)
            cross.setAlpha(140)
            painter.setPen(QPen(cross, 1.3, Qt.SolidLine, Qt.RoundCap))
            c = self.remove_rect(rect).center()
            painter.drawLine(QPointF(c.x() - 3.5, c.y() - 3.5), QPointF(c.x() + 3.5, c.y() + 3.5))
            painter.drawLine(QPointF(c.x() + 3.5, c.y() - 3.5), QPointF(c.x() - 3.5, c.y() + 3.5))
        painter.restore()


def read_notes():
    try:
        content = json.loads(NOTES_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return content if isinstance(content, dict) else {}


AGENDA_PATH = DATA_DIR / "agenda.json"
APPOINTMENT_LEAD_SECS = 30 * 60   # a barra mostra o compromisso a partir de 30 min antes
APPOINTMENT_GRACE_SECS = 10 * 60  # e mantém por 10 min depois do horário
APPOINTMENT_URGENT_SECS = 5 * 60  # nos últimos 5 min (e depois do início) usa a cor de alerta
APPOINTMENT_PATTERN = re.compile(r"\s*(\d{1,2})\s*(?::|h)\s*(\d{2})?\s*(.*)", re.IGNORECASE)


def parse_appointment(text):
    """'14:30 Reunião', '9h Dentista', '18h15 Academia' → ('14:30', 'Reunião').
    Sem horário no começo, o compromisso vale para o dia todo (horário vazio)."""
    text = " ".join(text.split())
    match = APPOINTMENT_PATTERN.fullmatch(text)
    if match:
        hour, minute, title = int(match.group(1)), int(match.group(2) or 0), match.group(3).strip()
        if hour < 24 and minute < 60 and title:
            return f"{hour:02d}:{minute:02d}", title
    return "", text


def notification_state():
    """Estado de notificações do Windows (QUNS_*); 0 quando não dá para saber."""
    state = ctypes.c_int(0)
    try:
        if shell32.SHQueryUserNotificationState(ctypes.byref(state)) != 0:
            return 0
    except (AttributeError, OSError):
        return 0
    return state.value


def play_volume_feedback():
    """O mesmo "ding" que o Windows toca ao mudar o volume: mostra a altura escolhida."""
    try:
        import winsound
        winsound.PlaySound(".Default", winsound.SND_ALIAS | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
    except (ImportError, RuntimeError):
        pass


def play_notification_sound():
    try:
        import winsound
        winsound.PlaySound("Notification.Default", winsound.SND_ALIAS | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
    except (ImportError, RuntimeError):
        pass


APPOINTMENT_REPEAT_CHOICES = (("", "Não repetir"), ("daily", "Repetir todo dia"),
                              ("weekdays", "Repetir nos dias úteis"), ("weekly", "Repetir toda semana"),
                              ("monthly", "Repetir todo mês"))
APPOINTMENT_REPEATS = (("", "Não repete"), ("daily", "Todo dia"), ("weekdays", "Dias úteis"),
                       ("weekly", "Toda semana"), ("monthly", "Todo mês"))


class Agenda(QObject):
    """Compromissos do calendário, salvos em agenda.json na pasta de dados."""
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.entries = []
        try:
            content = json.loads(AGENDA_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            content = []
        for entry in content if isinstance(content, list) else []:
            if not isinstance(entry, dict):
                continue
            date = QDate.fromString(str(entry.get("date", "")), Qt.ISODate)
            time_text = str(entry.get("time", ""))
            title = str(entry.get("title", "")).strip()
            if date.isValid() and title and (not time_text or QTime.fromString(time_text, "HH:mm").isValid()):
                repeat = str(entry.get("repeat", ""))
                notified = entry.get("notified")
                if notified is True:  # formato antigo: só o dia do compromisso
                    notified = date.toString(Qt.ISODate)
                self.entries.append({"id": str(entry.get("id") or uuid.uuid4().hex), "date": date.toString(Qt.ISODate),
                                     "time": time_text, "title": title[:120],
                                     "repeat": repeat if repeat in dict(APPOINTMENT_REPEATS) else "",
                                     "notified": notified if isinstance(notified, str) else "",
                                     "done": str(entry.get("done", "")), "snooze": str(entry.get("snooze", ""))})
        self.entries.sort(key=self.sort_key)

    @staticmethod
    def sort_key(entry):
        return entry["date"], entry["time"] or "", entry["title"].casefold()

    def save(self):
        if DATA_WRITES_LOCKED:
            return
        try:
            AGENDA_PATH.parent.mkdir(parents=True, exist_ok=True)
            AGENDA_PATH.write_text(json.dumps(self.entries, indent=2, ensure_ascii=False), encoding="utf-8")
        except OSError as error:
            log(f"não foi possível salvar a agenda: {error}")

    @staticmethod
    def occurs(entry, date):
        """Se o compromisso acontece nesse dia, contando as repetições a partir do
        dia em que foi marcado."""
        start = QDate.fromString(entry["date"], Qt.ISODate)
        if date == start:
            return True
        repeat = entry.get("repeat", "")
        if not repeat or date < start:
            return False
        if repeat == "daily":
            return True
        if repeat == "weekdays":
            return date.dayOfWeek() <= 5
        if repeat == "weekly":
            return date.dayOfWeek() == start.dayOfWeek()
        if repeat == "monthly":  # dia 31 cai no último dia dos meses mais curtos
            return date.day() == min(start.day(), date.daysInMonth())
        return False

    def on(self, date):
        """Ocorrências do dia; nas repetições, "date" passa a ser o dia exibido."""
        key = date.toString(Qt.ISODate)
        found = [dict(entry, date=key, start=entry["date"])
                 for entry in self.entries if self.occurs(entry, date)]
        found.sort(key=self.sort_key)
        return found

    def busy_dates(self, first, days=42):
        return {first.addDays(index).toString(Qt.ISODate) for index in range(days)
                if any(self.occurs(entry, first.addDays(index)) for entry in self.entries)}

    def add(self, date, time_text, title, repeat=""):
        self.entries.append({"id": uuid.uuid4().hex, "date": date.toString(Qt.ISODate),
                             "time": time_text, "title": title[:120], "repeat": repeat, "notified": "",
                             "done": "", "snooze": ""})
        self.entries.sort(key=self.sort_key)
        self.save()
        self.changed.emit()

    def update(self, entry_id, date, time_text, title, repeat=""):
        for entry in self.entries:
            if entry["id"] == entry_id:
                entry.update(date=date.toString(Qt.ISODate), time=time_text, title=title[:120],
                             repeat=repeat, notified="", done="", snooze="")
                break
        else:
            return
        self.entries.sort(key=self.sort_key)
        self.save()
        self.changed.emit()

    def mark_notified(self, entry_id, date_key):
        for entry in self.entries:
            if entry["id"] == entry_id:
                entry["notified"] = date_key
                entry["snooze"] = ""
                self.save()
                return

    def complete(self, entry_id, date_key):
        """Concluir pelo aviso: a ocorrência some da barra e fica riscada no dia."""
        for entry in self.entries:
            if entry["id"] == entry_id:
                entry.update(done=date_key, notified=date_key, snooze="")
                self.save()
                self.changed.emit()
                return

    def reopen(self, entry_id):
        """Desfaz "concluir" feito pelo calendário."""
        for entry in self.entries:
            if entry["id"] == entry_id:
                entry["done"] = ""
                self.save()
                self.changed.emit()
                return

    def restore(self, entry):
        """Desfazer exclusão: o compromisso volta exatamente como era."""
        if any(item["id"] == entry["id"] for item in self.entries):
            return
        self.entries.append(dict(entry))
        self.entries.sort(key=self.sort_key)
        self.save()
        self.changed.emit()

    def snooze(self, entry_id, when):
        """Adiar: o aviso volta em "when" (QDateTime), sem mudar o compromisso."""
        for entry in self.entries:
            if entry["id"] == entry_id:
                entry["snooze"] = when.toString(Qt.ISODate)
                self.save()
                self.changed.emit()
                return

    def remove(self, entry_id):
        before = len(self.entries)
        self.entries = [entry for entry in self.entries if entry["id"] != entry_id]
        if len(self.entries) != before:
            self.save()
            self.changed.emit()

    def due(self, now):
        """Compromissos que já chegaram ao horário e ainda não avisaram. A janela de
        10 min cobre o PC suspenso, o Dock reiniciando ou a virada do minuto."""
        result = []
        for entry, remaining in self.nearby(now):
            if entry["notified"] != entry["date"] and -APPOINTMENT_GRACE_SECS <= remaining <= 0:
                result.append((entry, remaining))
        for entry in self.entries:
            when = QDateTime.fromString(entry.get("snooze", ""), Qt.ISODate)
            if when.isValid() and -APPOINTMENT_GRACE_SECS <= math.ceil(now.msecsTo(when) / 1000) <= 0:
                key = when.date().toString(Qt.ISODate)
                if entry["done"] != key and not any(item["id"] == entry["id"] for item, _ in result):
                    result.append((dict(entry, date=key, start=entry["date"]), 0))
        return result

    def nearby(self, now):
        """Ocorrências com horário de ontem, hoje e amanhã, em ordem, com os
        segundos que faltam para cada uma."""
        result = []
        for offset in (-1, 0, 1):
            date = now.date().addDays(offset)
            for entry in self.on(date):
                if entry["time"]:
                    start = QDateTime(date, QTime.fromString(entry["time"], "HH:mm"))
                    result.append((entry, math.ceil(now.msecsTo(start) / 1000)))
        return result

    def upcoming(self, now):
        """O compromisso com horário que deve aparecer na barra agora, e quantos
        segundos faltam (negativo depois que começou)."""
        snoozed = {}
        for entry in self.entries:
            when = QDateTime.fromString(entry.get("snooze", ""), Qt.ISODate)
            if when.isValid():
                remaining = math.ceil(now.msecsTo(when) / 1000)
                if remaining >= -APPOINTMENT_GRACE_SECS:
                    snoozed[entry["id"]] = (dict(entry, date=when.date().toString(Qt.ISODate),
                                                 start=entry["date"]), remaining)
        candidates = [item for item in self.nearby(now) if item[0]["id"] not in snoozed]
        candidates += snoozed.values()  # adiado: a pílula conta até o novo horário
        candidates.sort(key=lambda item: item[1])
        for entry, remaining in candidates:
            if entry["done"] == entry["date"]:
                continue
            if -APPOINTMENT_GRACE_SECS <= remaining <= APPOINTMENT_LEAD_SECS:
                return entry, remaining
        return None, 0


class NotesButton(TopStatusButton):
    """Indicador de notas: folha com linhas, com um ponto quando há pendências."""

    pending_changed = Signal(int)

    def __init__(self):
        super().__init__()
        self.setAccessibleName("Notas")
        self.setToolTip("Notas")
        self.pending = 0

    def set_pending(self, pending):
        if pending != self.pending:
            self.pending = pending
            self.setToolTip(f"Notas · {pending} pendência{'s' if pending != 1 else ''}" if pending else "Notas")
            self.refresh_icon()
            self.pending_changed.emit(pending)

    def refresh_icon(self):
        pixmap, painter = status_glyph_canvas(self, 20, 20)
        ink = status_ink(self)
        painter.setPen(QPen(ink, 1.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(QRectF(4, 2.6, 12, 14.8), 2.4, 2.4)
        for y, right in ((7, 13), (10, 13), (13, 10.5)):
            painter.drawLine(QPointF(7, y), QPointF(right, y))
        if self.pending:
            painter.setPen(Qt.NoPen)
            painter.setBrush(ink)
            painter.drawEllipse(QPointF(16, 3.4), 2.4, 2.4)
        painter.end()
        self.setIcon(status_icon_with_shadow(pixmap))


class DownloadsButton(TopStatusButton):
    """Indicador de downloads: seta para a bandeja. Durante um download, uma linha
    de progresso sob a bandeja; com vídeo novo ainda não visto, um ponto."""

    def __init__(self):
        super().__init__()
        self.setAccessibleName("Baixar vídeos")
        self.setToolTip("Baixar vídeos")
        self.progress = None
        self.unseen = False

    def set_state(self, progress, unseen):
        progress = None if progress is None else max(0.0, min(1.0, progress))
        if progress is not None and self.progress is not None and abs(progress - self.progress) < 0.02:
            return
        if (progress, unseen) != (self.progress, self.unseen):
            self.progress, self.unseen = progress, unseen
            self.refresh_icon()

    def refresh_icon(self):
        pixmap, painter = status_glyph_canvas(self, 20, 20)
        ink = status_ink(self)
        painter.setPen(QPen(ink, 1.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.setBrush(Qt.NoBrush)
        painter.drawLine(QPointF(10, 3.2), QPointF(10, 11.6))
        arrow = QPainterPath(QPointF(6.4, 8.3))
        arrow.lineTo(10, 11.9)
        arrow.lineTo(13.6, 8.3)
        painter.drawPath(arrow)
        tray = QPainterPath(QPointF(3.6, 12.4))
        tray.lineTo(3.6, 14.6)
        tray.quadTo(3.6, 16.6, 5.6, 16.6)
        tray.lineTo(14.4, 16.6)
        tray.quadTo(16.4, 16.6, 16.4, 14.6)
        tray.lineTo(16.4, 12.4)
        painter.drawPath(tray)
        if self.progress is not None:
            track = QColor(ink)
            track.setAlpha(70)
            painter.setPen(QPen(track, 1.6, Qt.SolidLine, Qt.RoundCap))
            painter.drawLine(QPointF(5.2, 19), QPointF(14.8, 19))
            painter.setPen(QPen(ink, 1.6, Qt.SolidLine, Qt.RoundCap))
            painter.drawLine(QPointF(5.2, 19), QPointF(5.2 + 9.6 * max(self.progress, 0.04), 19))
        elif self.unseen:
            painter.setPen(Qt.NoPen)
            painter.setBrush(ink)
            painter.drawEllipse(QPointF(16, 3.4), 2.4, 2.4)
        painter.end()
        self.setIcon(status_icon_with_shadow(pixmap))


# Perfis rápidos: só opções que já existem (o backup e a restauração de padrões
# continuam valendo sem mudança). Chaves "bar:" vão para a Barra Superior.
SETTINGS_PRESETS: dict[str, tuple[str, str, dict[str, object]]] = {
    "balanced": ("Equilibrado", "Vidro fosco, ampliação e animações.",
                 {"blur": True, "magnify": True, "window_dock_animation": True, "autohide": False,
                  "bar:top_bar_style": "dock", "bar:top_bar_clock_context": "none"}),
    "focus": ("Foco", "Dock oculto até levar o mouse à borda, sem ampliação.",
              {"blur": True, "magnify": False, "window_dock_animation": True, "autohide": True,
               "bar:top_bar_style": "dock", "bar:top_bar_clock_context": "none"}),
    "light": ("Leve", "Sem desfoque nem animação das janelas, para priorizar fluidez e bateria.",
              {"blur": False, "magnify": False, "window_dock_animation": False, "autohide": False,
               "bar:top_bar_style": "black", "bar:top_bar_clock_context": "none"}),
}

TOP_BAR_SURFACES = (
    ("dock", "Igual ao Dock"),
    ("transparent", "Transparente"),
    ("black", "Preto"),
    ("white", "Branco"),
    ("glass", "Vidro fosco"),
)


class AppBarData(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("window", HWND), ("callback", wintypes.UINT),
                ("edge", wintypes.UINT), ("rect", wintypes.RECT), ("param", wintypes.LPARAM)]


APPBAR_CALLBACK = 0x8124
ABM_NEW, ABM_REMOVE, ABM_QUERYPOS, ABM_SETPOS = range(4)
ABE_TOP = 1
ABN_POSCHANGED = 1
_proto(shell32.SHAppBarMessage, ctypes.c_size_t, wintypes.DWORD, ctypes.POINTER(AppBarData))
_proto(user32.RegisterWindowMessageW, wintypes.UINT, wintypes.LPCWSTR)

_proto(user32.GetKeyboardLayoutNameW, wintypes.BOOL, wintypes.LPWSTR)
_proto(user32.LoadKeyboardLayoutW, wintypes.HANDLE, wintypes.LPCWSTR, wintypes.UINT)


def current_keyboard_layout():
    buffer = ctypes.create_unicode_buffer(9)
    return buffer.value.casefold() if user32.GetKeyboardLayoutNameW(buffer) else ""


def configured_keyboard_layouts():
    def read_value(hive, path, name, fallback):
        try:
            with winreg.OpenKey(hive, path) as key:
                value, _ = winreg.QueryValueEx(key, name)
                return value if isinstance(value, str) and value else fallback
        except OSError:
            return fallback

    configured = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Keyboard Layout\Preload") as key:
            for index in range(winreg.QueryInfoKey(key)[1]):
                name, layout, _ = winreg.EnumValue(key, index)
                if name.isdecimal() and isinstance(layout, str):
                    configured.append((int(name), layout))
    except OSError:
        pass

    layouts = []
    for _, layout in sorted(configured):
        resolved = read_value(winreg.HKEY_CURRENT_USER, r"Keyboard Layout\Substitutes", layout, layout)
        if not re.fullmatch(r"[0-9a-fA-F]{8}", resolved):
            continue
        path = r"SYSTEM\CurrentControlSet\Control\Keyboard Layouts" + "\\" + resolved
        description = read_value(winreg.HKEY_LOCAL_MACHINE, path, "Layout Text", resolved)
        item = (resolved.casefold(), description)
        if item not in layouts:
            layouts.append(item)
    return layouts


class ControlSelector(QComboBox):
    def __init__(self, label):
        super().__init__()
        self.setObjectName("controlSelect")
        self.setAccessibleName(label)
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setFixedHeight(30)
        self.dropdown = None
        self.glass_menu = False
        self.apply_surface("dark")
        self.currentTextChanged.connect(self.setToolTip)

    def apply_surface(self, surface):
        light = surface_uses_dark_ink(surface)
        self.light = light
        self.popup_background = "rgba(245,246,250,245)" if light else "rgba(40,40,44,242)"
        self.popup_ink = "#20232a" if light else "#ffffff"
        self.popup_border = "#d6dae2" if light else "#46464c"
        self.popup_highlight = "#dbeafe" if light else "#234568"
        self.fill = QColor(24, 38, 58, 15) if light else QColor(255, 255, 255, 18)
        self.hover = QColor(24, 38, 58, 23) if light else QColor(255, 255, 255, 30)
        self.border = QColor(24, 38, 58, 33) if light else QColor(255, 255, 255, 29)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        ink = QColor(self.popup_ink)
        painter.setPen(QPen(CONTROL_ACCENT if self.hasFocus() else self.border, 1))
        painter.setBrush(self.hover if self.underMouse() or self.dropdown is not None else self.fill)
        painter.drawRoundedRect(rect, 10, 10)
        if not self.isEnabled():
            painter.setOpacity(0.55)
        painter.setPen(ink)
        text = rect.adjusted(9, 0, -26, 0)
        shown = painter.fontMetrics().elidedText(self.currentText(), Qt.ElideRight, max(0, int(text.width())))
        painter.drawText(text, Qt.AlignLeft | Qt.AlignVCenter, shown)
        cx, cy = rect.right() - 13, rect.center().y()
        painter.setPen(QPen(ink, 1.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawPolyline([QPointF(cx - 3, cy - 1), QPointF(cx, cy + 2), QPointF(cx + 3, cy - 1)])

    def showPopup(self):
        if self.dropdown is not None or not self.count():
            return
        menu = self.dropdown = DockContextMenu(self, light=self.light) if self.glass_menu else QMenu(self)
        menu.setWindowFlags(menu.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        menu.setAttribute(Qt.WA_TranslucentBackground)
        menu.setAccessibleName(self.accessibleName())
        if not self.glass_menu:
            menu.setStyleSheet(f"""
                QMenu {{
                    background: {self.popup_background}; color: {self.popup_ink};
                    border: 1px solid {self.popup_border}; border-radius: 10px; padding: 4px;
                    menu-scrollable: 1;
                }}
                QMenu::item {{ padding: 6px 12px; border-radius: 7px; }}
                QMenu::item:selected {{ background: {self.popup_highlight}; }}
            """)
        selected = None
        for index in range(self.count()):
            action = menu.addAction(self.itemText(index).replace("&", "&&"))
            action.triggered.connect(lambda _checked=False, row=index: self.choose(row))
            if index == self.currentIndex():
                selected = action
        menu.aboutToHide.connect(self.finish_popup)
        bounds = self.screen().availableGeometry()
        below = self.mapToGlobal(QPoint(0, self.height() + 4))
        above = self.mapToGlobal(QPoint(0, -4))
        height = menu.sizeHint().height()
        below_space = bounds.bottom() + 1 - below.y()
        above_space = above.y() - bounds.top()
        opens_below = below_space >= min(height, 62) or below_space >= above_space
        height = min(height, max(1, below_space if opens_below else above_space))
        menu.setMaximumHeight(height)
        menu.setMinimumWidth(min(self.width(), bounds.width()))
        menu.setMaximumWidth(bounds.width())
        width = min(max(menu.sizeHint().width(), self.width()), bounds.width())
        x = max(bounds.left(), min(below.x(), bounds.right() + 1 - width))
        y = below.y() if opens_below else above.y() - height

        enabled = wintypes.BOOL()
        animated = not self.glass_menu and bool(
            user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0) and enabled.value)
        if self.glass_menu:
            menu.invocation = QPoint(x, y)
        if animated:
            menu.setWindowOpacity(0.38)
        menu.popup(QPoint(x, y))
        if selected is not None:
            menu.setActiveAction(selected)
        if animated:
            animation = QPropertyAnimation(menu, b"windowOpacity", menu)
            animation.setDuration(145)
            animation.setEasingCurve(QEasingCurve.OutCubic)
            animation.setStartValue(0.38)
            animation.setEndValue(1.0)
            animation.start(QPropertyAnimation.DeleteWhenStopped)

    def choose(self, index):
        self.setCurrentIndex(index)
        self.activated.emit(index)

    def finish_popup(self):
        menu, self.dropdown = self.dropdown, None
        if menu is not None:
            menu.deleteLater()
        super().hidePopup()

    def hidePopup(self):
        if self.dropdown is not None:
            self.dropdown.close()
        else:
            super().hidePopup()


def popup_animations_enabled():
    enabled = wintypes.BOOL()
    return bool(user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)
                and enabled.value)


class BluetoothActivityButton(QPushButton):
    def __init__(self, popup):
        super().__init__(popup)
        self.popup = popup
        self.setFixedSize(30, 30)
        self.setAccessibleName("Buscar dispositivos Bluetooth")
        self.setToolTip(self.accessibleName())

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        center = QRectF(self.rect()).center()
        ink = self.popup.ink
        if self.underMouse() or self.hasFocus():
            painter.setPen(Qt.NoPen)
            painter.setBrush(self.popup.highlight)
            painter.drawEllipse(center, 14, 14)
        scanning = self.popup.bar.bluetooth_action == "list"
        painter.setOpacity(1 if self.isEnabled() or scanning else 0.42)
        paint_bluetooth_activity(painter, center, ink, self.popup.activity if scanning else None)


def paint_bluetooth_activity(painter, center, ink, phase):
    painter.save()
    painter.translate(center)
    if phase is not None:
        painter.rotate(phase)
    painter.setPen(QPen(ink, 1.45, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    painter.setBrush(Qt.NoBrush)
    painter.drawArc(QRectF(-6, -6, 12, 12), 32 * 16, 285 * 16)
    if phase is None:
        painter.drawPolyline([QPointF(2, -6.5), QPointF(5.5, -4), QPointF(6.5, -8)])
    painter.restore()


CONTROL_ACCENT = QColor("#0a84ff")


class BluetoothSwitch(QPushButton):
    def __init__(self, popup):
        super().__init__(popup)
        self.popup = popup
        self.active = False
        self.progress = 0.0
        self.setFixedSize(42, 26)
        self.motion = QVariantAnimation(self)
        self.motion.setDuration(235)
        self.motion.setEasingCurve(QEasingCurve.OutBack)
        self.motion.valueChanged.connect(self.update_progress)

    def set_active(self, active):
        if active == self.active:
            return
        self.active = active
        self.motion.stop()
        if self.popup.isVisible() and popup_animations_enabled():
            with QSignalBlocker(self.motion):
                self.motion.setStartValue(self.progress)
                self.motion.setEndValue(float(active))
            self.motion.start()
        else:
            self.update_progress(float(active))

    def update_progress(self, progress):
        self.progress = progress
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setOpacity(1 if self.isEnabled() else 0.55)
        track = QRectF(1, 2, 40, 22)
        painter.setPen(Qt.NoPen)
        painter.setBrush(self.popup.neutral)
        painter.drawRoundedRect(track, 11, 11)
        accent = QColor(CONTROL_ACCENT)
        accent.setAlphaF(min(1.0, max(0.0, self.progress)))
        painter.setBrush(accent)
        painter.drawRoundedRect(track, 11, 11)
        painter.setBrush(Qt.white)
        painter.drawEllipse(QPointF(12 + 18 * self.progress, 13), 8, 8)
        if self.hasFocus():
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(self.popup.ink, 1))
            painter.drawRoundedRect(track, 11, 11)


class BluetoothDeviceDelegate(QStyledItemDelegate):
    glyphs = {"headphones": "\ue7f6", "speaker": "\ue7f5", "keyboard": "\ue765",
              "gamepad": "\ue7fc", "mouse": "\ue962", "device": "\ue702"}

    def __init__(self, popup):
        super().__init__(popup)
        self.popup = popup

    def sizeHint(self, option, index):
        return QSize(0, 30 if index.data(Qt.UserRole) is None else 50)

    @staticmethod
    def pill_rect(rect):
        return QRectF(rect.right() - 70, rect.center().y() - 13, 62, 26)

    def paint(self, painter, option, index):
        popup = self.popup
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(option.rect)
        name = index.data(Qt.DisplayRole)
        device = index.data(Qt.UserRole)
        font = QFont(option.font)
        if device is None:
            font.setPixelSize(11)
            font.setWeight(QFont.DemiBold)
            painter.setFont(font)
            painter.setPen(popup.secondary)
            painter.drawText(rect.adjusted(10, 6, -10, 0), Qt.AlignVCenter | Qt.AlignLeft, name)
            if name == "Outros dispositivos" and popup.bar.bluetooth_action == "list":
                paint_bluetooth_activity(painter, QPointF(rect.right() - 15, rect.center().y() + 3),
                                         popup.secondary, popup.activity)
            painter.restore()
            return

        if device["id"] in popup.entering:
            painter.setOpacity(popup.row_progress)
            painter.translate(0, 4 * (1 - popup.row_progress))
        viewport = popup.devices.viewport()
        pressed = (QApplication.mouseButtons() & Qt.LeftButton and viewport.underMouse()
                   and popup.devices.indexAt(viewport.mapFromGlobal(QCursor.pos())) == index)
        if pressed:
            center = rect.center()
            painter.translate(center)
            painter.scale(0.98, 0.98)
            painter.translate(-center)
        hovered = bool(option.state & (QStyle.State_MouseOver | QStyle.State_Selected))
        if hovered:
            painter.setPen(Qt.NoPen)
            painter.setBrush(popup.highlight)
            painter.drawRoundedRect(rect.adjusted(0, 1, 0, -1), 12, 12)

        connected = device["connected"]
        badge = QRectF(rect.left() + 9, rect.center().y() - 15, 30, 30)
        painter.setPen(Qt.NoPen)
        painter.setBrush(CONTROL_ACCENT if connected else popup.neutral)
        painter.drawEllipse(badge)
        icon_font = QFont("Segoe MDL2 Assets")
        icon_font.setPixelSize(15)
        painter.setFont(icon_font)
        painter.setPen(Qt.white if connected else popup.ink)
        painter.drawText(badge, Qt.AlignCenter, self.glyphs.get(device.get("kind"), self.glyphs["device"]))

        state = popup.device_state(device)
        busy = state in ("pairing", "removing")
        available = not device["paired"] and not connected
        right = 10
        if busy:
            paint_bluetooth_activity(painter, QPointF(rect.right() - 17, rect.center().y()),
                                     popup.secondary, popup.activity)
            right = 34
        elif available:
            # Ação à vista: um toque pareia, sem selecionar antes.
            pill = self.pill_rect(rect)
            painter.setPen(Qt.NoPen)
            painter.setBrush(CONTROL_ACCENT if hovered else popup.neutral)
            painter.drawRoundedRect(pill, 13, 13)
            font.setPixelSize(12)
            font.setWeight(QFont.DemiBold)
            painter.setFont(font)
            painter.setPen(Qt.white if hovered else popup.ink)
            painter.drawText(pill, Qt.AlignCenter, "Tentar" if state == "failed" else "Parear")
            right = 80
        elif hovered:
            painter.setPen(popup.secondary)
            chevron = QFont("Segoe MDL2 Assets")
            chevron.setPixelSize(11)
            painter.setFont(chevron)
            painter.drawText(QRectF(rect.right() - 30, rect.top(), 20, rect.height()), Qt.AlignCenter, "\ue76c")
            right = 34

        text = rect.adjusted(50, 0, -right, 0)
        font.setPixelSize(13)
        font.setWeight(QFont.Medium)
        painter.setFont(font)
        painter.setPen(popup.ink)
        shown = painter.fontMetrics().elidedText(name, Qt.ElideRight, max(0, int(text.width())))
        painter.drawText(text.adjusted(0, 7, 0, -24), Qt.AlignBottom | Qt.AlignLeft, shown)

        detail, color = popup.device_detail(device, state)
        font.setPixelSize(11)
        font.setWeight(QFont.Normal)
        painter.setFont(font)
        painter.setPen(color)
        shown = painter.fontMetrics().elidedText(detail, Qt.ElideRight, max(0, int(text.width())))
        painter.drawText(text.adjusted(0, 27, 0, -6), Qt.AlignTop | Qt.AlignLeft, shown)
        painter.restore()


class PanelTooltip(QLabel):
    def __init__(self, parent):
        super().__init__(parent, Qt.ToolTip | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint
                              | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setTextFormat(Qt.PlainText)
        self.setWordWrap(True)
        self.setStyleSheet("""
            QLabel { color: #fff; background: rgba(28,28,30,242); border-radius: 7px;
                     border: 1px solid rgba(255,255,255,36); padding: 5px 8px; font-size: 12px; }
        """)

    def show_for(self, target):
        self.setText(target.toolTip())
        bounds = target.screen().availableGeometry()
        self.setMaximumWidth(min(260, bounds.width() - 16))
        self.adjustSize()
        size = self.size()
        anchor = QRect(target.mapToGlobal(QPoint()), target.size())
        panel = self.parentWidget().frameGeometry()
        gap = 9
        x = max(bounds.left(), min(anchor.center().x() - size.width() // 2,
                                  bounds.right() + 1 - size.width()))
        above = anchor.top() - gap - size.height()
        below = anchor.bottom() + 1 + gap
        # Prefer the target's own edges. When surrounded by controls, place the
        # tooltip outside the panel while retaining the target's vertical offset.
        candidates = (
            QPoint(x, above),
            QPoint(x, below),
            QPoint(panel.left() - gap - size.width(), above),
            QPoint(panel.left() - gap - size.width(), below),
            QPoint(panel.right() + 1 + gap, above),
            QPoint(panel.right() + 1 + gap, below),
            QPoint(x, panel.top() - gap - size.height()),
            QPoint(x, panel.bottom() + 1 + gap),
        )
        for point in candidates:
            rect = QRect(point, size)
            if bounds.contains(rect) and not rect.intersects(panel):
                self.move(point)
                self.show()
                self.raise_()
                return

class ControlGlassPopup(BarPopup):
    corner_radius = 20
    panel_width = 320
    max_height = 430
    shadow_inset = 10
    opening_scale = 0.94
    opening_shift = 7
    retry_open_frost = True

    def __init__(self, bar, flags=Qt.Popup):
        super().__init__(bar, flags)
        self.bar = bar
        self.closing = False
        self.visibility = 1.0
        self.target_rect = QRect()
        self.anchor_above = False
        self.height_motion = QVariantAnimation(self)
        self.height_motion.setDuration(205)
        self.height_motion.setEasingCurve(QEasingCurve.OutCubic)
        self.height_motion.valueChanged.connect(self.apply_height)
        self.transition = QVariantAnimation(self)
        self.transition.valueChanged.connect(self.apply_visibility)
        self.transition.finished.connect(self.finish_transition)
        self.transition_curve = QEasingCurve(QEasingCurve.BezierSpline)
        self.transition_curve.addCubicBezierSegment(QPointF(0.16, 1), QPointF(0.3, 1), QPointF(1, 1))


    def apply_surface(self, surface):
        light = surface_uses_dark_ink(surface)
        self.ink = QColor("#20232a" if light else "#ffffff")
        self.secondary = QColor("#545966" if light else "#b7b7c3")
        self.highlight = QColor(24, 38, 58, 20) if light else QColor(255, 255, 255, 21)
        self.neutral = QColor(24, 38, 58, 29) if light else QColor(255, 255, 255, 27)
        self.glass, self.rim = control_glass_colors(light)
        super().apply_surface(surface)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        paint_glass_panel(painter, self.glass_rect(), self.corner_radius, self.glass, self.rim)

    def glass_rect(self):
        inset = self.shadow_inset
        return QRectF(self.rect()).adjusted(inset + 0.5, 0.5, -inset - 0.5, -inset - 4.5)

    def sync_frost(self):
        if not self.isVisible():
            return
        if self.frost is None:
            self.frost = BlurBehind(radius=self.corner_radius)
        local = self.glass_rect().toAlignedRect()
        self.frost.place(QRect(self.mapToGlobal(local.topLeft()), local.size()), int(self.winId()))
        self.frost.setWindowOpacity(self.visibility)

    def open_at(self, align_right):
        progress = self.visibility if self.isVisible() else 0.0
        self.transition.stop()
        self.height_motion.stop()
        self.closing = False
        self.position_at(align_right)
        animated = popup_animations_enabled()
        self.apply_visibility(progress if animated else 1.0)
        self.show()
        if animated:
            self.animate_visibility(1.0, 220, self.transition_curve)

    def position_at(self, align_right):
        origin = place_connection_popup(self, self.bar, align_right, self.desired_height(), self.panel_width)
        self.target_rect = QRect(self.geometry())
        self.anchor_above = origin.y() > self.target_rect.y()
        self.setMinimumSize(0, 0)
        self.setMaximumSize(16777215, 16777215)

    def resize_to_content(self):
        if not self.isVisible() or self.closing:
            return
        area = self.bar.controls.screen().availableGeometry()
        current = self.target_rect.height()
        room = (self.target_rect.bottom() - area.top() + 1 if self.anchor_above
                else area.bottom() - self.target_rect.top() + 1)
        height = min(room, self.desired_height())
        if height == current:
            return
        self.height_motion.stop()
        if popup_animations_enabled():
            with QSignalBlocker(self.height_motion):
                self.height_motion.setStartValue(current)
                self.height_motion.setEndValue(height)
            self.height_motion.start()
        else:
            self.apply_height(height)

    def apply_height(self, height):
        bottom = self.target_rect.bottom()
        self.target_rect.setHeight(height)
        if self.anchor_above:
            self.target_rect.moveBottom(bottom)
        self.apply_visibility(self.visibility)

    def apply_visibility(self, progress):
        self.visibility = progress
        scale = self.opening_scale + (1 - self.opening_scale) * progress
        bounds = self.target_rect
        width, height = round(bounds.width() * scale), round(bounds.height() * scale)
        shift = round(self.opening_shift * (1 - progress))
        top = bounds.bottom() - height + 1 + shift if self.anchor_above else bounds.top() - shift
        self.setGeometry(bounds.right() - width + 1, top, width, height)
        self.setWindowOpacity(progress)
        self.sync_frost()

    def animate_visibility(self, target, duration, curve):
        self.transition.stop()
        self.transition.setDuration(duration)
        self.transition.setEasingCurve(curve)
        with QSignalBlocker(self.transition):
            self.transition.setStartValue(self.visibility)
            self.transition.setEndValue(target)
        self.transition.start()

    def finish_transition(self):
        if self.closing:
            self.hide()
        elif self.visibility >= 1.0 and (self.retry_open_frost or not WINDOWS_11_OR_LATER):
            # Fim da abertura: a janela de desfoque passa de semitransparente para
            # opaca e o Windows 10 pode descartar o desfoque nessa troca (o fundo
            # ficava transparente até um clique). Reaplica agora e logo depois.
            self.refresh_frost()
            if self.retry_open_frost:
                QTimer.singleShot(120, self, self.refresh_frost)

    def refresh_frost(self):
        if self.frost is not None and self.isVisible() and not self.closing:
            self.frost.blur_on = False
            self.sync_frost()

    def closeEvent(self, event):
        if self.isVisible() and popup_animations_enabled():
            event.ignore()
            if not self.closing:
                self.closing = True
                self.height_motion.stop()
                self.animate_visibility(0.0, 150, QEasingCurve.InCubic)
            return
        super().closeEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        if not self.retry_open_frost:
            return
        # O Windows só aceita o desfoque depois que a janela existe de fato: refaz
        # logo após aparecer, para o fundo já abrir fosco, sem esperar um clique.
        for delay in (0, 60, 180):
            QTimer.singleShot(delay, self, self.sync_frost)
        QTimer.singleShot(320, self, self.refresh_frost)  # também sem animação

    def changeEvent(self, event):
        super().changeEvent(event)
        if self.retry_open_frost and event.type() == QEvent.ActivationChange and self.isVisible():
            self.refresh_frost()

    def hideEvent(self, event):
        self.transition.stop()
        self.height_motion.stop()
        self.closing = False
        super().hideEvent(event)


WIFI_SECURITY = (("WPA2 Personal", ("WPA2PSK", "AES")), ("WPA3 Personal", ("WPA3SAE", "AES")),
                 ("WPA Personal", ("WPAPSK", "TKIP")), ("Rede aberta", ("open", "none")))


class NetworkPopup(ControlGlassPopup):
    max_height = 520
    message_time = 5000

    def __init__(self, bar):
        super().__init__(bar)
        self.setWindowTitle("Redes Wi-Fi — Pingo Desk")
        self.setAccessibleName("Redes Wi-Fi")
        self.connected_ssids = set()
        self.available_networks = {}
        self.network_details = {}
        self.scan_handle = None
        self.connection_attempt = None
        self.hidden_join = False
        self.saved_profiles = {}
        self.forget_pending = None
        self.radio_state = None
        self.failed_network = None
        self.last_activation = 0.0
        self.activity = 0.0
        self.message = ("", "info")
        self.page = None
        self.activity_motion = QVariantAnimation(self)
        self.activity_motion.setStartValue(0.0)
        self.activity_motion.setEndValue(360.0)
        self.activity_motion.setDuration(1100)
        self.activity_motion.setLoopCount(-1)
        self.activity_motion.valueChanged.connect(self.repaint_activity)
        self.message_timer = QTimer(self, singleShot=True, interval=self.message_time)
        self.message_timer.timeout.connect(self.clear_message)

        # ---- cabeçalho
        title = QLabel("Wi-Fi")
        title.setObjectName("wifiTitle")
        self.caption = QLabel()
        self.caption.setObjectName("wifiCaption")
        self.caption.setTextFormat(Qt.PlainText)
        self.refresh = WifiActivityButton(self)
        self.refresh.clicked.connect(self.refresh_networks)
        self.radio = BluetoothSwitch(self)
        self.radio.setCursor(Qt.PointingHandCursor)
        self.radio.clicked.connect(self.toggle_radio)
        heading = QVBoxLayout()
        heading.setSpacing(0)
        heading.addWidget(title)
        heading.addWidget(self.caption)
        self.header = QWidget()
        header = QHBoxLayout(self.header)
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)
        header.addLayout(heading, 1)
        header.addWidget(self.refresh)
        header.addWidget(self.radio)
        self.scan_bar = BluetoothScanBar(self)
        self.status = QLabel()
        self.status.setObjectName("wifiMessage")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.PlainText)

        # ---- rede atual
        self.connected_row = WifiConnectedRow(self)
        self.disconnect = QPushButton("Desconectar")
        self.disconnect.setObjectName("wifiPill")
        self.disconnect.setCursor(Qt.PointingHandCursor)
        self.disconnect.setFixedHeight(26)
        self.disconnect.clicked.connect(self.disconnect_wifi)
        row = QHBoxLayout(self.connected_row)
        row.setContentsMargins(0, 0, 8, 0)
        row.addStretch(1)
        row.addWidget(self.disconnect)
        current_label = QLabel("Conectado")
        current_label.setObjectName("wifiSection")
        self.current_connection = QWidget()
        current = QVBoxLayout(self.current_connection)
        current.setContentsMargins(0, 0, 0, 0)
        current.setSpacing(0)
        current.addWidget(current_label)
        current.addWidget(self.connected_row)

        # ---- lista
        self.list_label = QLabel("Redes disponíveis")
        self.list_label.setObjectName("wifiSection")
        self.networks = QTreeWidget()
        self.networks.setColumnCount(1)
        self.networks.setItemDelegate(WifiNetworkDelegate(self))
        self.networks.setMouseTracking(True)
        self.networks.setIndentation(0)
        self.networks.setHeaderHidden(True)
        self.networks.setRootIsDecorated(False)
        self.networks.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.networks.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.networks.setSelectionMode(QAbstractItemView.SingleSelection)
        self.networks.setAccessibleName("Redes Wi-Fi disponíveis")
        self.networks.viewport().setCursor(Qt.PointingHandCursor)
        self.networks.viewport().installEventFilter(self)
        self.networks.itemClicked.connect(self.choose_network)
        self.networks.itemActivated.connect(self.choose_network)

        # ---- estado vazio: explica e oferece o próximo passo
        self.placeholder = QWidget()
        empty = QVBoxLayout(self.placeholder)
        empty.setContentsMargins(8, 14, 8, 10)
        empty.setSpacing(6)
        self.empty_glyph = QLabel("")
        self.empty_glyph.setObjectName("wifiGlyph")
        self.empty_glyph.setAlignment(Qt.AlignCenter)
        self.empty_glyph.setFixedSize(52, 52)
        self.empty_title = QLabel()
        self.empty_title.setObjectName("wifiEmptyTitle")
        self.empty_title.setAlignment(Qt.AlignCenter)
        self.empty_text = QLabel()
        self.empty_text.setObjectName("wifiCaption")
        self.empty_text.setAlignment(Qt.AlignCenter)
        self.empty_text.setWordWrap(True)
        self.empty_action = QPushButton()
        self.empty_action.setObjectName("wifiPrimary")
        self.empty_action.setCursor(Qt.PointingHandCursor)
        self.empty_action.setFixedHeight(32)
        self.empty_action.clicked.connect(self.run_empty_action)
        self.empty_handler = None
        empty.addWidget(self.empty_glyph, 0, Qt.AlignHCenter)
        empty.addSpacing(2)
        empty.addWidget(self.empty_title)
        empty.addWidget(self.empty_text)
        empty.addSpacing(6)
        empty.addWidget(self.empty_action, 0, Qt.AlignHCenter)

        # ---- páginas (senha, segurança, redes conhecidas) com cabeçalho e voltar
        self.back = QPushButton("")
        self.back.setObjectName("wifiBack")
        self.back.setCursor(Qt.PointingHandCursor)
        self.back.setFixedSize(30, 30)
        self.back.setAccessibleName("Voltar")
        self.back.setToolTip("Voltar")
        self.back.clicked.connect(self.back_from_page)
        self.page_title = QLabel()
        self.page_title.setObjectName("wifiPageTitle")
        self.page_title.setTextFormat(Qt.PlainText)
        self.page_caption = QLabel()
        self.page_caption.setObjectName("wifiCaption")
        self.page_caption.setTextFormat(Qt.PlainText)
        self.page_caption.setWordWrap(True)
        page_heading = QVBoxLayout()
        page_heading.setSpacing(0)
        page_heading.addWidget(self.page_title)
        page_heading.addWidget(self.page_caption)
        self.page_header = QWidget()
        page_header = QHBoxLayout(self.page_header)
        page_header.setContentsMargins(0, 0, 0, 0)
        page_header.setSpacing(8)
        page_header.addWidget(self.back, 0, Qt.AlignTop)
        page_header.addLayout(page_heading, 1)

        self.join_form = QWidget()
        form = QVBoxLayout(self.join_form)
        form.setContentsMargins(0, 6, 0, 0)
        form.setSpacing(8)
        self.ssid_input = QLineEdit()
        self.ssid_input.setPlaceholderText("Nome exato da rede (SSID)")
        self.ssid_input.setAccessibleName("Nome da rede oculta")
        self.ssid_input.setFixedHeight(34)
        self.ssid_field = NotesField(self, self.ssid_input, radius=10)
        self.security = QPushButton()
        self.security.setObjectName("wifiRow")
        self.security.setCursor(Qt.PointingHandCursor)
        self.security.setAccessibleName("Segurança da rede oculta")
        self.security.clicked.connect(self.open_security_options)
        self.security_choice = WIFI_SECURITY[0][1]
        self.security_label = WIFI_SECURITY[0][0]
        self.password = QLineEdit()
        self.password.setAccessibleName("Senha da rede Wi-Fi")
        self.password.setPlaceholderText("Senha")
        self.password.setEchoMode(QLineEdit.Password)
        self.password.setMaxLength(64)
        self.password.setFixedHeight(34)
        self.password.returnPressed.connect(self.join_network)
        self.password.textEdited.connect(lambda _text: self.set_join_status(""))
        self.password_field = NotesField(self, self.password, radius=10)
        self.reveal_password = WifiCheckBox("Mostrar senha")
        self.reveal_password.toggled.connect(
            lambda checked: self.password.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password))
        self.auto_connect = WifiCheckBox("Conectar automaticamente")
        self.auto_connect.setChecked(True)
        self.join_status = QLabel()
        self.join_status.setObjectName("wifiCaption")
        self.join_status.setWordWrap(True)
        self.join_status.setTextFormat(Qt.PlainText)
        self.join_button = QPushButton("Conectar")
        self.join_button.setObjectName("wifiPrimary")
        self.join_button.setCursor(Qt.PointingHandCursor)
        self.join_button.setFixedHeight(32)
        self.join_button.clicked.connect(self.join_network)
        buttons = QHBoxLayout()
        buttons.addWidget(self.join_status, 1)
        buttons.addWidget(self.join_button, 0, Qt.AlignTop)
        form.addWidget(self.ssid_field)
        form.addWidget(self.security)
        form.addWidget(self.password_field)
        form.addWidget(self.reveal_password)
        form.addWidget(self.auto_connect)
        form.addSpacing(2)
        form.addLayout(buttons)

        self.security_options = QWidget()
        options = QVBoxLayout(self.security_options)
        options.setContentsMargins(0, 6, 0, 0)
        options.setSpacing(2)
        self.security_buttons = []
        for label, value in WIFI_SECURITY:
            choice = QPushButton(label)
            choice.setObjectName("wifiOption")
            choice.setCheckable(True)
            choice.setAutoExclusive(True)
            choice.setCursor(Qt.PointingHandCursor)
            choice.setChecked(value == self.security_choice)
            choice.clicked.connect(lambda _checked=False, title=label, option=value:
                                   self.select_security(title, option))
            options.addWidget(choice)
            self.security_buttons.append(choice)

        self.profile_page = QWidget()
        profiles = QVBoxLayout(self.profile_page)
        profiles.setContentsMargins(0, 6, 0, 0)
        profiles.setSpacing(6)
        self.profile_list = QTreeWidget()
        self.profile_list.setObjectName("wifiProfiles")
        self.profile_list.setHeaderHidden(True)
        self.profile_list.setRootIsDecorated(False)
        self.profile_list.setIndentation(0)
        self.profile_list.setMouseTracking(True)
        self.profile_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.profile_list.setAccessibleName("Redes Wi-Fi conhecidas")
        self.profile_list.currentItemChanged.connect(self.select_profile)
        self.profile_status = QLabel()
        self.profile_status.setObjectName("wifiCaption")
        self.profile_status.setTextFormat(Qt.PlainText)
        self.profile_status.setWordWrap(True)
        self.forget = QPushButton("Esquecer")
        self.forget.setObjectName("wifiDanger")
        self.forget.setCursor(Qt.PointingHandCursor)
        self.forget.setFixedHeight(32)
        self.forget.clicked.connect(self.forget_profile)
        self.forget.setEnabled(False)
        forget_row = QHBoxLayout()
        forget_row.addWidget(self.profile_status, 1)
        forget_row.addWidget(self.forget, 0, Qt.AlignTop)
        profiles.addWidget(self.profile_list, 1)
        profiles.addLayout(forget_row)

        # ---- rodapé
        self.footer_rule = QWidget()
        self.footer_rule.setObjectName("wifiRule")
        self.footer_rule.setFixedHeight(1)
        self.footer_rule.setAttribute(Qt.WA_StyledBackground)
        self.known_networks = QPushButton("Redes conhecidas")
        self.known_networks.clicked.connect(self.open_profiles)
        self.hidden_network = QPushButton("Entrar em rede oculta")
        self.hidden_network.clicked.connect(self.open_hidden_network)
        manage = QPushButton("Configurações de Wi-Fi")
        manage.clicked.connect(self.open_system_connections)
        for button in (self.known_networks, self.hidden_network, manage):
            button.setObjectName("wifiFooter")
            button.setCursor(Qt.PointingHandCursor)
        self.network_actions = QWidget()
        actions = QVBoxLayout(self.network_actions)
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(0)
        actions.addWidget(self.known_networks)
        actions.addWidget(self.hidden_network)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 16, 22, 22)
        layout.setSpacing(6)
        layout.addWidget(self.header)
        layout.addWidget(self.page_header)
        layout.addWidget(self.scan_bar)
        layout.addWidget(self.status)
        layout.addWidget(self.current_connection)
        layout.addWidget(self.list_label)
        layout.addWidget(self.networks, 1)
        layout.addWidget(self.placeholder)
        layout.addWidget(self.join_form)
        layout.addWidget(self.security_options)
        layout.addWidget(self.profile_page, 1)
        layout.addStretch(0)
        layout.addWidget(self.footer_rule)
        layout.addWidget(self.network_actions)
        layout.addWidget(manage)

        # Blocos de altura fixa: sobra de altura vai para a lista (ou para o espaço antes do rodapé).
        for widget in (self.header, self.page_header, self.status, self.current_connection, self.list_label,
                       self.placeholder, self.join_form, self.security_options, self.network_actions):
            widget.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        for editor in (self.password, self.ssid_input):
            editor.setTextMargins(8, 0, 0, 0)

        self.scan = QProcess(self)
        self.scan.finished.connect(self.show_networks)
        self.scan.errorOccurred.connect(self.scan_failed)
        self.scan_wait = QTimer(self, singleShot=True, interval=4000, timeout=self.read_wifi_scan)
        self.connection_timer = QTimer(self, interval=1000, timeout=self.check_connection)
        self.command = QProcess(self)
        self.command.finished.connect(self.disconnect_finished)
        self.command.errorOccurred.connect(self.disconnect_failed)
        QApplication.instance().aboutToQuit.connect(self.release_wifi_scan)
        QApplication.instance().aboutToQuit.connect(self.close_connection_attempt)
        self.apply_surface(bar.effective_surface())
        self.set_connected_networks(set())
        self.show_page(None)

    # ---- aparência
    def apply_surface(self, surface):
        light = surface_uses_dark_ink(surface)
        super().apply_surface(surface)
        self.alert = QColor("#a82731" if light else "#ff918b")
        self.success = QColor("#1d7f45" if light else "#7ddc9a")
        ink, caption = self.ink.name(), self.secondary.name()
        neutral, highlight = self.neutral.name(QColor.HexArgb), self.highlight.name(QColor.HexArgb)
        for widget in (self.reveal_password, self.auto_connect):
            palette = widget.palette()
            palette.setColor(QPalette.WindowText, self.ink)
            widget.setPalette(palette)
        for editor in (self.password, self.ssid_input):
            palette = editor.palette()
            placeholder = QColor(self.secondary)
            placeholder.setAlpha(168)
            palette.setColor(QPalette.PlaceholderText, placeholder)
            editor.setPalette(palette)
        self.setStyleSheet(f"""
            QLabel, QPushButton, QTreeWidget, QCheckBox {{ color: {ink}; font-size: 13px; }}
            QLabel#wifiTitle {{ font-size: 17px; font-weight: 600; }}
            QLabel#wifiPageTitle {{ font-size: 15px; font-weight: 600; }}
            QLabel#wifiCaption {{ color: {caption}; font-size: 12px; }}
            QLabel#wifiSection {{ color: {caption}; font-size: 11px; font-weight: 600; padding: 6px 10px 0 10px; }}
            QLabel#wifiEmptyTitle {{ font-size: 14px; font-weight: 600; }}
            QLabel#wifiGlyph {{ font-family: "Segoe MDL2 Assets"; font-size: 22px; background: {neutral};
                border-radius: 26px; }}
            QLabel#wifiMessage {{ font-size: 12px; padding: 7px 10px; border-radius: 10px; background: {neutral}; }}
            QWidget#wifiRule {{ background: {self.rim.name(QColor.HexArgb)}; }}
            QTreeWidget {{ background: transparent; border: 0; outline: 0; }}
            QTreeWidget#wifiProfiles::item {{ padding: 8px 10px; border-radius: 10px; }}
            QTreeWidget#wifiProfiles::item:hover {{ background: {highlight}; }}
            QTreeWidget#wifiProfiles::item:selected {{ background: {CONTROL_ACCENT.name()}; color: white; }}
            QLineEdit {{ background: transparent; border: 0; color: {ink}; font-size: 13px;
                selection-color: white; selection-background-color: {CONTROL_ACCENT.name()}; }}
            QPushButton {{ background: transparent; border: 1px solid transparent; border-radius: 11px;
                padding: 6px 9px; text-align: left; }}
            QPushButton:hover {{ background: {highlight}; }}
            QPushButton:focus {{ border-color: {self.rim.name(QColor.HexArgb)}; }}
            QPushButton:disabled {{ color: {caption}; }}
            QPushButton#wifiFooter {{ font-size: 12px; }}
            QPushButton#wifiBack {{ font-family: "Segoe MDL2 Assets"; font-size: 12px; border-radius: 15px;
                padding: 0; text-align: center; }}
            QPushButton#wifiPill {{ background: {neutral}; border: 0; border-radius: 13px; font-size: 12px;
                font-weight: 600; padding: 0 12px; text-align: center; }}
            QPushButton#wifiPill:hover {{ background: {self.alert.name()}; color: white; }}
            QPushButton#wifiRow {{ background: {neutral}; border-radius: 10px; padding: 8px 12px; }}
            QPushButton#wifiRow:hover {{ background: {highlight}; }}
            QPushButton#wifiOption {{ border-radius: 10px; padding: 8px 12px; }}
            QPushButton#wifiOption:checked {{ background: {CONTROL_ACCENT.name()}; color: white; }}
            QPushButton#wifiPrimary {{ background: {CONTROL_ACCENT.name()}; border: 0; border-radius: 10px;
                color: white; font-size: 12px; font-weight: 600; padding: 0 18px; text-align: center; }}
            QPushButton#wifiPrimary:hover {{ background: {CONTROL_ACCENT.lighter(112).name()}; }}
            QPushButton#wifiPrimary:disabled {{ background: {neutral}; color: {caption}; }}
            QPushButton#wifiDanger {{ background: {neutral}; border: 0; border-radius: 10px;
                color: {self.alert.name()}; font-size: 12px; font-weight: 600; padding: 0 16px; text-align: center; }}
            QPushButton#wifiDanger:hover {{ background: {self.alert.name()}; color: white; }}
            QPushButton#wifiDanger:disabled {{ color: {caption}; }}
            {panel_scrollbar_style(light)}
        """)
        self.show_message()

    def eventFilter(self, watched, event):
        if watched is self.networks.viewport() and event.type() == QEvent.Leave:
            watched.update()
        return super().eventFilter(watched, event)

    # ---- abrir e estado
    def toggle(self, *, align_right):
        if self.isVisible() and not self.closing:
            self.close()
            return
        if not self.connection_attempt:
            self.show_network_list()
        self.update_radio()
        if self.radio_state:
            # Usa o cache do Windows antes da primeira pintura e depois pede uma busca nova.
            details = available_wifi_details()
            if details:
                self.network_details = details
                self.available_networks = {name: entry[5] for name, entry in details.items()}
            self.render_networks()
        self.refresh_view()
        self.open_at(align_right)
        self.bar.refresh_status()
        if self.radio_state:
            self.refresh_networks()

    def scanning(self):
        return bool(self.scan_handle) or self.scan.state() != QProcess.NotRunning

    def connecting_to(self):
        return self.connection_attempt[2] if self.connection_attempt else None

    def network_detail(self, index):
        name = index.data(Qt.UserRole)
        if self.connecting_to() == name:
            return "Conectando…", self.secondary
        if name == self.failed_network:
            return "Não conectou · tente de novo", self.alert
        if index.data(Qt.UserRole + 3):
            kind = "Salva"
        elif index.data(Qt.UserRole + 1):
            kind = "Protegida"
        else:
            kind = "Aberta"
        words = wifi_signal_words(index.data(Qt.UserRole + 2))
        return kind + (f" · {words}" if words else ""), self.secondary

    def update_radio(self):
        self.radio_state, _ = wifi_radio_state()
        self.radio.set_active(bool(self.radio_state))
        action = "Desligar Wi-Fi" if self.radio_state else "Ligar Wi-Fi"
        self.radio.setAccessibleName(action)
        self.radio.setToolTip(action)
        if self.radio_state is False:
            self.available_networks.clear()
            self.networks.clear()
            self.set_connected_networks(set())
        self.refresh_view()

    def refresh_view(self):
        """Cabeçalho, estado vazio e altura conforme rádio, busca, conexão e página."""
        listing = self.page is None
        scanning = self.scanning()
        connected = sorted(self.connected_ssids) if self.radio_state else []
        count = self.networks.topLevelItemCount()
        self.radio.setEnabled(self.radio_state is not None and not self.connection_attempt)
        self.refresh.setVisible(bool(self.radio_state))
        self.refresh.setEnabled(bool(self.radio_state) and not scanning)
        if self.connection_attempt:
            caption = f"Conectando a {self.connection_attempt[2]}…"
        elif self.radio_state is None:
            caption = "Indisponível"
        elif self.radio_state is False:
            caption = "Desligado"
        elif scanning:
            caption = "Procurando redes…"
        elif connected:
            caption = f"Conectado a {', '.join(connected)}"
        else:
            caption = "Não conectado"
        self.caption.setText(caption)
        self.scan_bar.setVisible(listing and scanning and bool(self.radio_state))

        empty = None
        if self.radio_state is None:
            empty = ("Wi-Fi indisponível", "O Windows não encontrou um adaptador Wi-Fi ativo.",
                     "Abrir Configurações", self.open_system_connections)
        elif self.radio_state is False:
            empty = ("Wi-Fi desligado", "Ligue para ver as redes por perto e se conectar.",
                     "Ligar Wi-Fi", self.toggle_radio)
        elif not count and not scanning and not connected:
            empty = ("Nenhuma rede encontrada", "Aproxime-se do roteador ou procure de novo.",
                     "Procurar redes", self.refresh_networks)
        self.placeholder.setVisible(listing and empty is not None)
        if empty:
            title, text, label, handler = empty
            self.empty_title.setText(title)
            self.empty_text.setText(text)
            self.empty_action.setText(label)
            self.empty_handler = handler
        self.current_connection.setVisible(listing and bool(connected))
        show_list = listing and bool(self.radio_state) and empty is None
        self.networks.setVisible(show_list and count > 0)
        self.list_label.setVisible(show_list and (count > 0 or scanning))
        self.list_label.setText("Procurando redes…" if scanning and not count
                                else "Outras redes" if connected else "Redes disponíveis")
        self.network_actions.setVisible(listing and bool(self.radio_state))
        self.update_activity()
        self.networks.viewport().update()
        self.resize_to_content()

    def run_empty_action(self):
        if self.empty_handler is not None:
            self.empty_handler()

    def desired_height(self):
        hint = self.layout().sizeHint().height()
        if self.networks.isHidden():
            return min(self.max_height, hint)
        rows = self.networks.topLevelItemCount()
        return min(self.max_height, hint - self.networks.sizeHint().height() + max(50, rows * 50))

    # ---- animação de atividade
    def update_activity(self):
        active = self.isVisible() and (self.scanning() or bool(self.connection_attempt))
        if active and popup_animations_enabled():
            if self.activity_motion.state() != QVariantAnimation.Running:
                self.activity_motion.start()
        else:
            self.activity_motion.stop()
        self.repaint_activity(self.activity if active else 0.0)

    def repaint_activity(self, phase):
        self.activity = phase
        self.refresh.update()
        self.scan_bar.update()
        self.networks.viewport().update()

    def open_at(self, align_right):
        super().open_at(align_right)
        self.update_activity()

    # ---- avisos rápidos
    def notify(self, text, kind="info"):
        self.message = (text, kind)
        self.message_timer.stop()
        if text:
            self.message_timer.start()
        self.show_message()
        self.resize_to_content()

    def clear_message(self):
        self.notify("")

    def show_message(self):
        text, kind = self.message
        color = {"error": self.alert, "success": self.success}.get(kind, self.ink)
        self.status.setStyleSheet(f"color: {color.name()};")
        self.status.setText(text)
        self.status.setVisible(bool(text) and self.page is None)

    # ---- rádio e busca
    def toggle_radio(self):
        if self.radio_state is None or self.connection_attempt:
            return
        enable = not self.radio_state
        _, changed = wifi_radio_state(enable)
        self.update_radio()
        self.bar.refresh_status()
        if not changed or self.radio_state != enable:
            self.notify("O Windows não alterou o Wi-Fi. Tente pelas Configurações.", "error")
        elif enable:
            self.refresh_networks()
        else:
            self.release_wifi_scan()
            self.refresh_view()

    def refresh_networks(self):
        if self.scanning() or not self.radio_state:
            return
        self.failed_network = None
        self.scan_handle = request_wifi_scan()
        if self.scan_handle:
            self.scan_wait.start()
        else:
            self.read_wifi_scan()
        self.refresh_view()

    def read_wifi_scan(self):
        self.release_wifi_scan()
        self.scan.start("netsh.exe", ["wlan", "show", "networks", "mode=bssid"])

    def release_wifi_scan(self):
        self.scan_wait.stop()
        if self.scan_handle:
            wlanapi.WlanCloseHandle(self.scan_handle, None)
            self.scan_handle = None

    def hideEvent(self, event):
        self.release_wifi_scan()
        self.activity_motion.stop()
        self.message_timer.stop()
        self.message = ("", "info")
        self.password.clear()
        self.reveal_password.setChecked(False)
        super().hideEvent(event)

    def show_networks(self, exit_code, exit_status):
        output = bytes(self.scan.readAllStandardOutput())
        if self.radio_state is False:
            self.refresh_view()
            return
        if exit_code or exit_status != QProcess.NormalExit:
            self.scan_failed()
            return
        try:
            decoded = output.decode("utf-8")
        except UnicodeDecodeError:
            decoded = output.decode("oem", errors="replace")
        rows = re.split(r"(?m)^[ \t]*SSID[ \t]+\d+[ \t]*:[ \t]*", decoded)[1:]
        networks = {}
        for row in rows:
            name, _, details = row.partition("\n")
            name = name.strip()
            signals = re.findall(r"(?m):[ \t]*(\d{1,3})%[ \t]*\r?$", details)
            level = max(map(int, signals), default=-1)
            networks[name] = max(level, networks.get(name, -1))
        self.available_networks = networks
        self.network_details = available_wifi_details()
        for name, details in self.network_details.items():
            self.available_networks.setdefault(name, details[5])
        self.render_networks()
        self.update_connected_detail()
        self.refresh_view()

    def scan_failed(self, *_args):
        if self.radio_state is False:
            return
        self.notify("Não foi possível listar as redes. Tente de novo.", "error")
        self.refresh_view()

    # ---- lista
    def update_connected_detail(self):
        level = max((self.available_networks.get(name, -1) for name in self.connected_ssids), default=-1)
        words = wifi_signal_words(level)
        self.connected_row.detail = "Conectado" + (f" · {words}" if words else "")
        self.connected_row.update()

    def set_connected_networks(self, names):
        changed = names != self.connected_ssids
        self.connected_ssids = names
        self.connected_row.name = ", ".join(sorted(names))
        self.disconnect.setVisible(len(names) == 1)
        self.update_connected_detail()
        if self.connection_attempt and self.connection_attempt[2] in names:
            self.finish_connection(True)
        if changed:
            if not self.scanning():
                self.render_networks()
            self.refresh_view()

    def render_networks(self):
        current = self.selected_network()
        with QSignalBlocker(self.networks):
            self.networks.clear()
            for name, level in sorted(self.available_networks.items(), key=lambda item: -item[1]):
                if name in self.connected_ssids:
                    continue
                details = self.network_details.get(name)
                item = QTreeWidgetItem(self.networks, [name or "Rede oculta"])
                item.setData(0, Qt.UserRole, name)
                item.setData(0, Qt.UserRole + 1, bool(details and details[6]))
                item.setData(0, Qt.UserRole + 2, level)
                item.setData(0, Qt.UserRole + 3, bool(details and details[2]))
                words = wifi_signal_words(level)
                item.setData(0, Qt.AccessibleTextRole, (name or "Rede oculta") + (f", {words}" if words else ""))
                if name == current:
                    self.networks.setCurrentItem(item)
        if self.page is self.join_form and not self.hidden_join and self.selected_network() != current:
            self.show_network_list()

    def selected_network(self):
        item = self.networks.currentItem()
        return item.data(0, Qt.UserRole) if item is not None else None

    def join_options(self):
        if self.hidden_join:
            return (None, *self.security_choice)
        details = self.network_details.get(self.selected_network())
        if details is None:
            return None
        _, _, profile, auth, cipher, _, secured = details
        if profile:
            return profile, None, None
        if not secured and auth == 1:
            return None, "open", "none"
        authentication = {4: "WPAPSK", 7: "WPA2PSK", 9: "WPA3SAE"}.get(auth)
        encryption = {2: "TKIP", 4: "AES"}.get(cipher)
        if authentication and encryption:
            return None, authentication, encryption
        return None

    def choose_network(self, item, *_args):
        """Um clique: redes salvas e abertas conectam na hora; protegidas pedem a senha."""
        now = time.monotonic()
        if item is None or self.connection_attempt or now - self.last_activation < 0.4:
            return
        self.last_activation = now
        self.networks.setCurrentItem(item)
        if item.data(0, Qt.UserRole) == "":
            self.open_hidden_network()
            return
        self.hidden_join = False
        self.auto_connect.setChecked(True)
        options = self.join_options()
        if options is None:
            self.open_system_connections()
        elif options[0] or options[1] == "open":
            self.join_network()
        else:
            self.update_join_form()
            self.password.setFocus()

    # ---- páginas
    def show_page(self, page):
        self.page = page
        listing = page is None
        self.header.setVisible(listing)
        self.page_header.setVisible(not listing)
        self.join_form.setVisible(page is self.join_form)
        self.security_options.setVisible(page is self.security_options)
        self.profile_page.setVisible(page is self.profile_page)
        self.show_message()
        self.refresh_view()

    def update_join_form(self, *_args):
        name = self.selected_network()
        options = self.join_options()
        needs_password = bool(options and options[1] not in (None, "open"))
        self.ssid_field.setVisible(self.hidden_join)
        self.security.setVisible(self.hidden_join)
        self.security.setText(f"Segurança: {self.security_label}")
        self.password.clear()
        self.reveal_password.setChecked(False)
        self.password_field.setVisible(needs_password)
        self.reveal_password.setVisible(needs_password)
        self.auto_connect.setVisible(bool(options and not options[0]))
        self.join_button.setText("Conectar" if options else "Abrir no Windows")
        if self.hidden_join:
            self.page_title.setText("Rede oculta")
            self.page_caption.setText("Digite o nome e escolha a segurança da rede.")
        else:
            self.page_title.setText(name or "Rede")
            self.page_caption.setText("Digite a senha da rede." if needs_password else
                                      "Esta rede precisa das configurações do Windows." if not options else
                                      "Rede aberta, sem senha.")
        self.show_page(self.join_form)
        self.set_join_status("")

    def set_join_status(self, text, kind="info"):
        color = {"error": self.alert, "success": self.success}.get(kind, self.secondary)
        self.join_status.setStyleSheet(f"color: {color.name()};")
        self.join_status.setText(text)
        self.resize_to_content()

    def back_from_page(self):
        if self.connection_attempt:
            return
        if self.page is self.security_options:
            self.update_join_form()
            self.security.setFocus()
        else:
            self.show_network_list()

    def open_security_options(self):
        self.page_title.setText("Segurança")
        self.page_caption.setText("Escolha o tipo de segurança da rede oculta.")
        self.show_page(self.security_options)
        for choice in self.security_buttons:
            if choice.isChecked():
                choice.setFocus()

    def select_security(self, label, value):
        self.security_choice = value
        self.security_label = label
        self.update_join_form()
        self.ssid_input.setFocus()

    def show_network_list(self):
        self.hidden_join = False
        self.password.clear()
        self.ssid_input.clear()
        self.forget_pending = None
        with QSignalBlocker(self.networks):
            self.networks.setCurrentItem(None)
        self.show_page(None)

    def open_hidden_network(self):
        self.hidden_join = True
        self.ssid_input.clear()
        self.auto_connect.setChecked(False)
        self.update_join_form()
        self.ssid_input.setFocus()

    def open_profiles(self):
        self.saved_profiles = saved_wifi_profiles()
        with QSignalBlocker(self.profile_list):
            self.profile_list.clear()
            for name in sorted(self.saved_profiles, key=str.casefold):
                QTreeWidgetItem(self.profile_list, [name])
        total = len(self.saved_profiles)
        self.page_title.setText("Redes conhecidas")
        self.page_caption.setText("Nenhuma rede salva." if not total else
                                  "1 rede salva neste PC." if total == 1 else f"{total} redes salvas neste PC.")
        self.show_page(self.profile_page)
        self.select_profile()
        self.profile_list.setFocus()

    def select_profile(self, *_args):
        item = self.profile_list.currentItem()
        self.forget_pending = None
        self.forget.setText("Esquecer")
        managed = item is not None and all(self.saved_profiles.get(item.text(0), {}).values())
        self.forget.setEnabled(item is not None and not managed)
        self.profile_status.setStyleSheet("")
        self.profile_status.setText("Gerenciada pela organização." if managed else
                                    "Selecione uma rede para esquecê-la." if item is None else "")

    def forget_profile(self):
        item = self.profile_list.currentItem()
        if item is None:
            return
        name = item.text(0)
        if self.forget_pending != name:
            self.forget_pending = name
            self.forget.setText("Confirmar")
            self.profile_status.setStyleSheet(f"color: {self.alert.name()};")
            self.profile_status.setText(f"Esquecer “{name}”? A senha será pedida de novo.")
            return
        handle = open_wlan()
        if not handle:
            self.profile_status.setText("O serviço de Wi-Fi está indisponível.")
            return
        errors = []
        try:
            for guid, managed in self.saved_profiles.get(name, {}).items():
                if not managed:
                    errors.append(wlanapi.WlanDeleteProfile(handle, guid, name, None))
        finally:
            wlanapi.WlanCloseHandle(handle, None)
        self.network_details = available_wifi_details()
        self.open_profiles()
        if any(errors):
            self.profile_status.setStyleSheet(f"color: {self.alert.name()};")
            self.profile_status.setText("O Windows não removeu todos os perfis.")
        else:
            self.profile_status.setStyleSheet(f"color: {self.success.name()};")
            self.profile_status.setText(f"“{name}” esquecida.")

    # ---- conexão
    def join_network(self):
        name = self.ssid_input.text().strip() if self.hidden_join else self.selected_network()
        if self.connection_attempt or name is None:
            return
        options = self.join_options()
        if options is None:
            self.open_system_connections()
            return
        saved_profile, auth, cipher = options
        if self.hidden_join and not 1 <= len(name.encode("utf-8")) <= 32:
            self.set_join_status("Digite o nome exato da rede, com até 32 bytes.", "error")
            self.ssid_input.setFocus()
            return
        password = self.password.text()
        if auth not in (None, "open") and not (
            8 <= len(password.encode("utf-8")) <= 63
            or (auth != "WPA3SAE" and re.fullmatch(r"[0-9a-fA-F]{64}", password))
        ):
            self.set_join_status("A senha precisa ter de 8 a 63 caracteres.", "error")
            self.password.setFocus()
            return
        handle = open_wlan()
        if not handle:
            self.notify("O serviço de Wi-Fi do Windows está indisponível.", "error")
            return
        if self.hidden_join:
            interfaces = wlan_interfaces(handle)
            if not interfaces:
                wlanapi.WlanCloseHandle(handle, None)
                self.set_join_status("Nenhum adaptador Wi-Fi encontrado.", "error")
                return
            guid, ssid = interfaces[0], name.encode("utf-8")
        else:
            guid, ssid, *_ = self.network_details[name]
        profile = saved_profile or temporary_wifi_profile(
            name, ssid, auth, cipher, password, self.auto_connect.isChecked(), hidden=self.hidden_join
        )
        params = WlanConnectionParameters(0 if saved_profile else 1, profile, None, None, 1, 0)
        result = wlanapi.WlanConnect(handle, guid, ctypes.byref(params), None)
        self.password.clear()
        if result:
            wlanapi.WlanCloseHandle(handle, None)
            message = f"O Windows recusou a conexão ({result})."
            if self.page is self.join_form:
                self.set_join_status(message, "error")
            else:
                self.notify(message, "error")
            return
        self.failed_network = None
        self.connection_attempt = (handle, guid, name, None if saved_profile else profile, time.monotonic() + 22)
        self.set_join_status(f"Conectando a {name}…")
        self.set_busy(True)
        self.connection_timer.start()
        self.refresh_view()

    def set_busy(self, busy):
        for widget in (self.join_button, self.disconnect, self.back, self.ssid_input, self.security,
                       self.password, self.auto_connect, self.reveal_password, self.networks):
            widget.setEnabled(not busy)

    def check_connection(self):
        if time.monotonic() >= self.connection_attempt[4]:
            self.finish_connection(False)
        else:
            self.bar.refresh_status()

    def finish_connection(self, connected):
        handle, guid, name, profile_xml, _ = self.connection_attempt
        save_error = 0
        if connected and profile_xml:
            reason = wintypes.DWORD()
            save_error = wlanapi.WlanSetProfile(
                handle, guid, WLAN_PROFILE_USER, profile_xml, None, False, None, ctypes.byref(reason)
            )
        self.close_connection_attempt()
        self.set_busy(False)
        if connected:
            if profile_xml and not save_error:
                self.network_details = available_wifi_details()
                self.render_networks()
            self.show_network_list()
            if save_error:
                self.notify(f"Conectado a {name}, mas o Windows não salvou a rede ({save_error}).", "error")
            else:
                self.notify(f"Conectado a {name}.", "success")
            return
        self.failed_network = name
        if self.page is self.join_form:
            self.set_join_status("Não foi possível conectar. Confira a senha e tente de novo.", "error")
            self.password.setFocus()
        else:
            self.notify(f"Não foi possível conectar a {name}.", "error")
        self.refresh_view()

    def close_connection_attempt(self):
        if self.connection_attempt:
            self.connection_timer.stop()
            wlanapi.WlanCloseHandle(self.connection_attempt[0], None)
            self.connection_attempt = None

    def disconnect_wifi(self):
        if self.command.state() != QProcess.NotRunning:
            return
        self.disconnect.setEnabled(False)
        self.disconnect.setText("Desconectando…")
        self.command.start("netsh.exe", ["wlan", "disconnect"])

    def disconnect_finished(self, exit_code, exit_status):
        self.disconnect.setEnabled(True)
        self.disconnect.setText("Desconectar")
        if exit_code or exit_status != QProcess.NormalExit:
            self.disconnect_failed()
            return
        self.bar.refresh_status()

    def disconnect_failed(self, *_args):
        self.disconnect.setEnabled(True)
        self.disconnect.setText("Desconectar")
        self.notify("Não foi possível desconectar o Wi-Fi.", "error")

    def open_system_connections(self):
        self.close()
        try:
            os.startfile("ms-availablenetworks:")
        except OSError as error:
            log(f"não foi possível abrir as conexões disponíveis: {error}")


START_ACTION_PREFIX = "pingo-action:"


def known_folder(name: str) -> Path:
    """Pasta do usuário (Documentos, Downloads, Área de Trabalho), inclusive quando
    foi movida para outro disco ou para o OneDrive."""
    ids = {"Documents": "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}",
           "Downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
           "Desktop": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}"}
    try:
        guid = (ctypes.c_byte * 16)()
        ole32.CLSIDFromString(ids[name], ctypes.byref(guid))
        path = ctypes.c_void_p()
        if shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(path)) == 0:
            try:
                return Path(ctypes.wstring_at(path.value))
            finally:
                ole32.CoTaskMemFree(path)
    except (AttributeError, OSError, KeyError, ctypes.ArgumentError):
        pass
    return Path.home() / name


class StartLauncher(ControlGlassPopup):
    MAX_CACHED_ICONS = 48
    opening_scale = 0.95

    def __init__(self, dock):
        super().__init__(dock)
        self.dock = dock
        self.setWindowTitle("Iniciar — Pingo Desk")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setObjectName("startLauncher")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar apps e ações")
        self.search.setAccessibleName("Buscar aplicativos")
        self.search.setFixedHeight(36)
        self.search_icon_action = self.search.addAction(QIcon(), QLineEdit.LeadingPosition)
        self.clear_search = self.search.addAction(QIcon(), QLineEdit.TrailingPosition)
        self.clear_search.setText("Limpar busca")
        self.clear_search.setVisible(False)
        self.clear_search.triggered.connect(self.search.clear)
        self.search.textChanged.connect(lambda text: self.clear_search.setVisible(bool(text)))
        self.list_title = QLabel("Aplicativos")
        self.list_title.setObjectName("startListTitle")
        self.apps = StartAppTree()
        self.apps.setHeaderHidden(True)
        self.apps.setRootIsDecorated(False)
        self.apps.setExpandsOnDoubleClick(False)
        self.apps.setUniformRowHeights(True)
        self.apps.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.apps.setIconSize(QSize(22, 22))
        self.apps.setMouseTracking(True)
        self.apps.setIndentation(19)
        self.apps.setAccessibleName("Aplicativos do menu Iniciar")
        self.status = QLabel(alignment=Qt.AlignCenter)
        self.account_name = os.environ.get("USERNAME") or "Conta"
        self.account_photo = QPixmap()
        self.account = StartAccountButton()
        self.account.setObjectName("startAccount")
        self.account.installEventFilter(self)
        self.account.setFixedSize(180, 34)
        self.account.clicked.connect(lambda: self.open_location("ms-settings:yourinfo"))
        footer_panel = QWidget()
        footer_panel.setObjectName("startFooter")
        footer = QHBoxLayout(footer_panel)
        footer.setContentsMargins(0, 7, 0, 0)
        footer.setSpacing(5)
        footer.addWidget(self.account)
        footer.addStretch()
        self.footer_icons = []
        self.add_footer_button(footer, "Configurações", "\ue713", lambda: self.open_location("ms-settings:"))
        self.power_button = self.add_footer_button(footer, "Energia", "\ue7e8", self.open_power_menu)
        if not SHELL_PROTOTYPE:
            self.add_footer_button(footer, "Menu do Windows", "\ue782", self.open_windows_start)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 15, 22, 23)
        layout.setSpacing(5)
        layout.addWidget(self.search)
        layout.addWidget(self.list_title)
        layout.addWidget(self.apps, 1)
        layout.addWidget(self.status)
        layout.addWidget(footer_panel)
        self.menu_anchor = QPoint()
        self.results_progress = 1.0
        self.results_motion = QVariantAnimation(self)
        self.results_motion.setDuration(145)
        self.results_motion.setStartValue(0.0)
        self.results_motion.setEndValue(1.0)
        self.results_motion.setEasingCurve(QEasingCurve.OutCubic)
        self.results_motion.valueChanged.connect(self.update_results_progress)
        self.app_delegate = StartAppDelegate(self)
        self.apps.setItemDelegate(self.app_delegate)
        self.apps.entered.connect(self.app_delegate.move_highlight)
        self.apps.selectionModel().currentChanged.connect(self.app_delegate.move_highlight)
        self.search.textChanged.connect(self.schedule_filter)
        self.search.returnPressed.connect(self.select_search_result)
        self.apps.itemActivated.connect(self.activate_entry)
        self.apps.itemClicked.connect(self.activate_entry)
        self.apps.setContextMenuPolicy(Qt.CustomContextMenu)
        self.apps.customContextMenuRequested.connect(self.show_app_menu)
        self.apps.itemExpanded.connect(self.decorate_visible)
        self.apps.itemExpanded.connect(lambda item: self.remember_folder(item, True))
        self.apps.itemCollapsed.connect(lambda item: self.remember_folder(item, False))
        self.apps.verticalScrollBar().valueChanged.connect(self.on_scroll)
        self.search.installEventFilter(self)
        self.apps.installEventFilter(self)
        self.entries = []
        self.shortcut_entries = []
        self.catalog_records = []
        self.icons = OrderedDict()
        self.decorated_items = {}
        self.icon_batch = None
        self.shortcut_result = None
        self.expanded_folders = set()
        self.catalog_loaded_at = 0.0
        self.icon_refresh = QTimer(self, singleShot=True, interval=30, timeout=self.load_visible_icons)
        self.shortcut_poll = QTimer(self, interval=40, timeout=self.read_shortcuts)
        self.catalog_refresh = QTimer(self, singleShot=True, interval=150, timeout=self.refresh_catalog_view)
        # Cada tecla reconstruía a árvore inteira do Iniciar: espera o usuário parar de digitar.
        self.search_timer = QTimer(self, singleShot=True, interval=180, timeout=self.filter_apps)
        self.folder_icon = self.dock.provider.icon(QFileIconProvider.Folder)
        self.generic_icon = self.dock.provider.icon(QFileIconProvider.File)
        self.catalog_state = "loading"
        self.catalog = QProcess(self)
        self.catalog.finished.connect(self.read_catalog)
        self.catalog.errorOccurred.connect(self.catalog_error)
        self.load_account_photo(current_user_sid())

    def add_footer_button(self, layout, label, glyph, action):
        button = QToolButton()
        button.setAccessibleName(label)
        button.setToolTip(label)
        button.setProperty("footerIcon", True)
        button.installEventFilter(self)
        button.setFixedSize(28, 28)
        button.setIconSize(QSize(16, 16))
        button.clicked.connect(action)
        layout.addWidget(button)
        self.footer_icons.append((button, glyph))
        return button

    @staticmethod
    def search_key(text):
        return "".join(c for c in unicodedata.normalize("NFD", text.casefold())
                       if not unicodedata.combining(c))

    @staticmethod
    def start_shortcuts():
        entries = {}
        for variable in ("ProgramData", "APPDATA"):
            base = os.environ.get(variable)
            if not base:
                continue
            root = Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
            display_folders = {root: ()}
            for directory, subdirs, files in os.walk(root):
                subdirs[:] = [name for name in subdirs if not name.startswith(".")]
                path_to_folder = Path(directory)
                folder = display_folders[path_to_folder]
                for name in subdirs:
                    child = path_to_folder / name
                    info = ShellFileInfo()
                    path_buffer = ctypes.c_wchar_p(str(child))
                    shell32.SHGetFileInfoW(ctypes.cast(path_buffer, ctypes.c_void_p), 0,
                                           ctypes.byref(info), ctypes.sizeof(info), 0x200)
                    display_folders[child] = (*folder, info.display_name or name)
                for file in files:
                    if file.casefold() in ("desktop.ini", "thumbs.db") or file.startswith("."):
                        continue
                    path = Path(directory) / file
                    name = path.stem if path.suffix.lower() in (".lnk", ".url", ".appref-ms") else file
                    key = tuple(part.casefold() for part in (*folder, name))
                    entries[key] = (folder, name, str(path))
        return list(entries.values())

    def apply_theme(self):
        light = self.dock.theme_name == "light"
        super().apply_surface("dock-light" if light else "dock-dark")
        text = self.ink.name()
        muted = self.secondary.name()
        control, hover, pressed = panel_control_colors(light)
        self.section_color = QColor(muted)
        self.footer_color = QColor(text)
        self.footer_rest = QColor(text)
        self.footer_rest.setAlpha(184)
        account_hover = QColor(text)
        account_hover.setAlpha(20)
        self.account.set_colors(QColor(text), account_hover)
        palette = self.apps.palette()
        palette.setColor(QPalette.Text, QColor(text))
        palette.setColor(QPalette.WindowText, QColor(text))
        self.apps.setPalette(palette)
        search_palette = self.search.palette()
        search_palette.setColor(QPalette.PlaceholderText, QColor(muted))
        self.search.setPalette(search_palette)
        ink = QColor(text)
        rule = f"rgba({ink.red()}, {ink.green()}, {ink.blue()}, 45)"
        caption = f"rgba({ink.red()}, {ink.green()}, {ink.blue()}, 140)"
        self.setStyleSheet(f"""
            QLineEdit, QTreeWidget, QLabel, QToolButton {{ color: {text}; font-size: 13px; }}
            QLineEdit {{
                background: {control}; border: 1px solid {rule}; border-radius: 10px;
                padding: 3px 8px; font-size: 13px;
                selection-color: white; selection-background-color: {MAC_BLUE};
            }}
            QLineEdit:focus {{ border-color: rgba(10, 132, 255, 192); }}
            QLabel#startListTitle {{
                color: {caption}; font-size: 11px; font-weight: 600; padding: 4px 8px 0;
            }}
            QTreeWidget {{ background: transparent; border: 0; outline: 0; }}
            QTreeWidget::item {{ height: 32px; padding: 0 8px; background: transparent; }}
            {panel_scrollbar_style(light)}
            QScrollBar:vertical {{ width: 5px; }}
            QScrollBar::handle:vertical {{ margin: 0; border-radius: 2px; background: {rule}; }}
            QLabel {{ color: {muted}; padding: 6px; }}
            QWidget#startFooter {{ border-top: 1px solid rgba({ink.red()}, {ink.green()}, {ink.blue()}, 22); }}
            QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: 7px; padding: 5px 8px; }}
            QToolButton:hover {{ background: {hover}; }}
            QToolButton:pressed {{ background: {pressed}; }}
            QToolButton:focus {{ border-color: rgba(10, 132, 255, 150); }}
            QToolButton[footerIcon="true"] {{ background: transparent; padding: 0; border-radius: 8px; }}
            QToolButton[footerIcon="true"]:hover {{ background: {hover}; }}
            QToolButton#startAccount {{ background: transparent; border: 0; padding: 0; }}
        """)
        self.search_icon_action.setIcon(self.search_icon(QColor(muted)))
        self.clear_search.setIcon(self.footer_icon("\ue711", 16))
        self.refresh_footer()

    def apply_visibility(self, progress):
        self.visibility = progress
        final = self.target_rect
        scale = self.opening_scale + (1 - self.opening_scale) * progress
        width, height = round(final.width() * scale), round(final.height() * scale)
        x = final.left() + round((self.menu_anchor.x() - final.left()) * (1 - scale))
        y = final.bottom() + 1 - height + round(7 * (1 - progress))
        self.setGeometry(x, y, width, height)
        self.setWindowOpacity(progress)
        self.sync_frost()

    def update_results_progress(self, progress):
        self.results_progress = progress
        self.apps.viewport().update()

    @staticmethod
    def search_icon(color):
        icon = QIcon()
        for scale in (1, 1.25, 1.5, 2, 3):
            size = round(16 * scale)
            pixmap = QPixmap(size, size)
            pixmap.setDevicePixelRatio(scale)
            pixmap.fill(Qt.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(QPen(color, 1.6, Qt.SolidLine, Qt.RoundCap))
            painter.drawEllipse(QRectF(2.6, 2.6, 7.8, 7.8))
            painter.drawLine(QPointF(9.4, 9.4), QPointF(13.5, 13.5))
            painter.end()
            icon.addPixmap(pixmap)
        return icon

    def create_submenu(self):
        return DockContextMenu(self, light=self.dock.theme_name == "light")

    def footer_icon(self, glyph, size, active=True):
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setPen(self.footer_color if active else self.footer_rest)
        font = QFont("Segoe MDL2 Assets")
        font.setPixelSize(size - 2)
        painter.setFont(font)
        painter.drawText(pixmap.rect(), Qt.AlignCenter, glyph)
        painter.end()
        return QIcon(pixmap)

    def refresh_footer(self):
        for button, glyph in self.footer_icons:
            button.setIcon(self.footer_icon(glyph, 18, button.underMouse()))
        self.account.setAccessibleName(self.account_name)
        self.account.setToolTip(self.account_name)
        avatar = QPixmap(56, 56)
        avatar.fill(Qt.transparent)
        painter = QPainter(avatar)
        painter.setRenderHint(QPainter.Antialiasing)
        clip = QPainterPath()
        clip.addEllipse(QRectF(0, 0, 56, 56))
        painter.setClipPath(clip)
        if self.account_photo.isNull():
            background = QColor(self.footer_color)
            background.setAlpha(31)
            painter.fillRect(avatar.rect(), background)
            glyph = self.footer_icon("\ue77b", 32).pixmap(32, 32)
            painter.drawPixmap(12, 12, glyph)
        else:
            cropped = self.account_photo.scaled(56, 56, Qt.KeepAspectRatioByExpanding,
                                                Qt.SmoothTransformation)
            painter.drawPixmap((56 - cropped.width()) // 2, (56 - cropped.height()) // 2, cropped)
        painter.end()
        self.account.set_profile(self.account_name, avatar)

    def load_account_photo(self, sid):
        if not isinstance(sid, str) or not re.fullmatch(r"S-1-(?:\d+-)*\d+", sid):
            return
        try:
            account_key = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\AccountPicture\Users\{sid}"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, account_key) as key:
                for size in (96, 192, 48, 448):
                    try:
                        file, _kind = winreg.QueryValueEx(key, f"Image{size}")
                    except OSError:
                        continue
                    if self.account_photo.load(os.path.expandvars(file)):
                        break
        except OSError:
            pass
    def open_at(self, anchor):
        screen = self.dock.screen_bounds
        self.apply_theme()
        self.resize(min(416, screen.width()), min(518, max(150, anchor.y() - screen.top() - 10)))
        x = min(max(screen.left(), anchor.x() - self.width() // 2), screen.right() - self.width() + 1)
        position = QPoint(x, max(screen.top(), anchor.y() - self.height() - 8))
        animations = popup_animations_enabled()
        progress = self.visibility if self.isVisible() else 0.0
        self.transition.stop()
        self.closing = False
        self.target_rect = QRect(position, self.size())
        self.menu_anchor = QPoint(min(max(anchor.x(), position.x()), self.target_rect.right()), anchor.y())
        with QSignalBlocker(self.search):
            self.search.clear()
        self.clear_search.setVisible(False)
        self.apps.setAnimated(False)
        self.search_timer.stop()
        self.filter_apps()
        self.apps.setAnimated(animations)
        self.apply_visibility(progress if animations else 1.0)
        self.show()
        if animations:
            self.animate_visibility(1.0, 195, self.transition_curve)
        self.search.setFocus()
        self.decorate_visible()
        if self.catalog.state() == QProcess.NotRunning and time.monotonic() - self.catalog_loaded_at > 60:
            if self.shortcut_result is None:
                self.shortcut_result = queue.SimpleQueue()
                threading.Thread(target=self.collect_shortcuts, args=(self.shortcut_result,), daemon=True).start()
                self.shortcut_poll.start()
            self.catalog.start("powershell.exe", [
                "-NoProfile", "-NonInteractive", "-Command",
                "[Console]::OutputEncoding = [Text.UTF8Encoding]::new(); "
                "$sid=[Security.Principal.WindowsIdentity]::GetCurrent().User; "
                "$name=(Get-LocalUser -SID $sid -ErrorAction SilentlyContinue).FullName; "
                "ConvertTo-Json -InputObject @{Apps=@(Get-StartApps); Name=$name} -Compress",
            ])

    @classmethod
    def collect_shortcuts(cls, result):
        initialized = ole32.CoInitializeEx(None, 2)
        entries = []
        try:
            entries = cls.start_shortcuts()
        finally:
            if initialized >= 0:
                ole32.CoUninitialize()
            result.put(entries)

    def read_shortcuts(self):
        try:
            self.shortcut_entries = self.shortcut_result.get_nowait()
        except queue.Empty:
            return
        self.shortcut_poll.stop()
        self.shortcut_result = None
        self.merge_catalog()

    def read_catalog(self, code, _status):
        try:
            payload = json.loads(bytes(self.catalog.readAllStandardOutput()).decode("utf-8-sig"))
            if code or not isinstance(payload, dict) or not isinstance(payload.get("Apps"), list):
                raise ValueError("Catálogo do Iniciar indisponível")
            if isinstance(payload.get("Name"), str) and payload["Name"].strip():
                self.account_name = payload["Name"].strip()
                self.refresh_footer()
            self.catalog_records = payload["Apps"]
            self.catalog_state = "ready"
            self.catalog_loaded_at = time.monotonic()
        except (ValueError, TypeError):
            self.catalog_error()
            return
        self.merge_catalog()

    def catalog_error(self, _error=None):
        self.catalog_state = "error"
        self.merge_catalog()

    def merge_catalog(self):
        entries = self.shortcut_entries.copy()
        names = {self.search_key(name) for _, name, _ in entries}
        for record in self.catalog_records:
            if not isinstance(record, dict) or not record.get("Name") or not record.get("AppID"):
                continue
            name = record["Name"]
            key = self.search_key(name)
            if key not in names:
                entries.append(((), name, "shell:AppsFolder\\" + record["AppID"]))
                names.add(key)
        if entries != self.entries or not self.apps.topLevelItemCount():
            self.entries = entries
            self.catalog_refresh.start()

    def on_scroll(self):
        if self.catalog_refresh.isActive():
            self.catalog_refresh.start()
        self.decorate_visible()

    def refresh_catalog_view(self):
        if self.isVisible():
            self.filter_apps(preserve_scroll=True)

    def schedule_filter(self, *_args):
        """Espera o usuário parar de digitar antes de reconstruir a lista."""
        self.search_timer.start()

    def flush_search(self):
        """Aplica na hora o filtro que ainda estava esperando o debounce."""
        if self.search_timer.isActive():
            self.search_timer.stop()
            self.filter_apps()

    def filter_apps(self, _text=None, *, preserve_scroll=False):
        self.catalog_refresh.stop()
        query = " ".join(self.search_key(self.search.text()).split())
        self.list_title.setText("Resultados da busca" if query else "Aplicativos")
        scroll = self.apps.verticalScrollBar()
        previous = scroll.value() if preserve_scroll else 0
        selected = self.apps.currentItem()
        selected_target = selected.data(0, Qt.UserRole) if query and preserve_scroll and selected else None
        self.apps.setUpdatesEnabled(False)
        self.decorated_items.clear()
        self.apps.clear()
        if query:
            matches = []
            for folder, name, target in self.entries:
                rank = self.search_rank(query, self.search_key(name), self.search_key(" ".join(folder)))
                if rank is not None:
                    matches.append((rank, name, folder, target))
            for _, name, folder, target in sorted(matches, key=lambda entry: (entry[0], self.search_key(entry[1]))):
                item = self.add_app(self.apps, name, target, folder)
                if selected_target == target:
                    self.apps.setCurrentItem(item)
            actions = self.matching_actions(query)
            if actions:
                # Ações do Pingo Desk depois dos apps: o app procurado continua no topo.
                header = QTreeWidgetItem(self.apps, ["Ações rápidas"])
                header.setFlags(Qt.ItemIsEnabled)
                header.setForeground(0, self.section_color)
                font = self.apps.font()
                font.setPixelSize(11)
                font.setBold(True)
                header.setFont(0, font)
                for key, name, detail in actions:
                    item = QTreeWidgetItem(header, [name])
                    item.setData(0, Qt.UserRole, f"{START_ACTION_PREFIX}{key}")
                    item.setToolTip(0, detail)
                    item.setIcon(0, self.action_icon(key))
                    if selected_target == f"{START_ACTION_PREFIX}{key}":
                        self.apps.setCurrentItem(item)
                header.setExpanded(True)
        else:
            tree = {}
            for folder, name, target in self.entries:
                branch = tree
                for part in folder:
                    branch = branch.setdefault((part, ""), {})
                branch[(name, target)] = None
            self.add_tree(self.apps, tree, alphabetical=True)
        self.apps.setUpdatesEnabled(True)
        self.apps.doItemsLayout()
        scroll.setValue(previous)
        self.status.setVisible(self.apps.topLevelItemCount() == 0)
        if query and not preserve_scroll and self.isVisible() and popup_animations_enabled():
            self.results_motion.stop()
            self.results_motion.start()
        self.status.setText({
            "loading": "Carregando aplicativos…",
            "error": "Catálogo de aplicativos indisponível.",
            "ready": f"Nada encontrado para “{self.search.text().strip()}”.\nTente outro nome ou parte dele."
                     if query else "Nenhum aplicativo encontrado.",
        }[self.catalog_state])
        self.decorate_visible()

    def start_actions(self) -> list[tuple[str, str, str, str]]:
        """(chave, nome, palavras extras para a busca, descrição) das ações rápidas."""
        actions = [
            ("settings", "Configurações do Pingo Desk", "ajustes preferencias opcoes pingo dock",
             "Abre as Configurações do Pingo Desk"),
            ("appearance", "Aparência e perfis rápidos", "tema perfil foco leve equilibrado visual",
             "Abre Configurações › Aparência"),
            ("wallpaper", "Papel de parede", "fundo wallpaper imagem tela",
             "Abre Configurações › Papel de parede"),
            ("toggle_dock", "Ocultar ou mostrar o Dock", "esconder exibir dock barra",
             "O mesmo que o atalho " + str(self.dock.group.cfg.get("hotkey", ""))),
            ("documents", "Documentos", "pasta arquivos meus documentos", "Abre a pasta Documentos"),
            ("downloads", "Downloads", "pasta baixados transferencias", "Abre a pasta Downloads"),
            ("desktop", "Área de Trabalho", "pasta desktop", "Abre a pasta da Área de Trabalho"),
        ]
        if self.dock.group.top_bar is not None:
            actions += [
                ("new_appointment", "Novo compromisso", "agenda evento lembrete marcar calendario",
                 "Abre o calendário pronto para marcar"),
                ("calendar", "Agenda e calendário", "compromissos eventos dia mes",
                 "Abre o calendário da barra superior"),
                ("notes", "Notas e tarefas", "anotacoes lembretes pendencias",
                 "Abre as notas da barra superior"),
            ]
        return actions

    def matching_actions(self, query: str) -> list[tuple[str, str, str]]:
        found = []
        for key, name, words, detail in self.start_actions():
            rank = self.search_rank(query, self.search_key(name), self.search_key(words))
            if rank is not None:
                found.append((rank, key, name, detail))
        return [(key, name, detail) for _rank, key, name, detail in sorted(found)]

    def action_icon(self, key: str) -> QIcon:
        folder = {"documents": "Documents", "downloads": "Downloads", "desktop": "Desktop"}.get(key)
        if folder is not None:
            return self.folder_icon
        return pingo_icon()

    def run_action(self, key: str) -> None:
        group = self.dock.group
        bar = group.top_bar
        folders = {"documents": "Documents", "downloads": "Downloads", "desktop": "Desktop"}
        if key in folders:
            path = known_folder(folders[key])
            try:
                os.startfile(str(path))
            except OSError as error:
                log(f"não foi possível abrir {path}: {error}")
            return
        if key in ("settings", "appearance", "wallpaper"):
            group.show_settings(None if key == "settings" else key)
        elif key == "toggle_dock":
            self.dock.toggle_visibility()
        elif bar is not None and key in ("new_appointment", "calendar"):
            def open_calendar() -> None:
                bar.calendar.open_on(QDate.currentDate(), bar.clock)
                if key == "new_appointment":
                    bar.calendar.new_entry.setFocus()
            QTimer.singleShot(240, open_calendar)  # depois do Iniciar fechar (popups do Qt)
        elif bar is not None and key == "notes":
            QTimer.singleShot(240, bar.toggle_notes)

    @staticmethod
    def search_rank(query, name, folder):
        if name == query:
            return 0
        if name.startswith(query):
            return 1
        terms = query.split()
        words = re.findall(r"\w+", name)
        if all(any(word.startswith(term) for word in words) for term in terms):
            return 2
        if all(term in name for term in terms):
            return 3
        if all(term in f"{folder} {name}" for term in terms):
            return 4
        return None

    def add_tree(self, parent, branch, alphabetical=False, path=()):
        section, letter = parent, None
        def sort_key(entry):
            name = self.search_key(entry[0][0])
            return alphabetical and not ("a" <= name[:1] <= "z"), name

        for (name, target), children in sorted(branch.items(), key=sort_key):
            if alphabetical:
                first = self.search_key(name)[:1].upper()
                initial = first if "A" <= first <= "Z" else "#"
                if initial != letter:
                    section = QTreeWidgetItem(parent, [initial])
                    section.setFlags(Qt.ItemIsEnabled)
                    section.setForeground(0, self.section_color)
                    font = self.apps.font()
                    font.setPixelSize(11)
                    font.setBold(True)
                    section.setFont(0, font)
                    letter = initial
            if children is None:
                self.add_app(section, name, target)
            else:
                folder = QTreeWidgetItem(section, [name])
                folder.setIcon(0, self.folder_icon)
                child_path = (*path, name)
                folder.setData(0, Qt.UserRole + 1, list(child_path))
                self.add_tree(folder, children, path=child_path)
                folder.setExpanded(child_path in self.expanded_folders)
            if alphabetical:
                section.setExpanded(True)

    def add_app(self, parent, name, target, folder=()):
        item = QTreeWidgetItem(parent, [name])
        item.setData(0, Qt.UserRole, target)
        item.setToolTip(0, " › ".join((*folder, name)))
        item.setIcon(0, self.generic_icon)
        return item

    def decorate_visible(self, *_args):
        if not self.icon_refresh.isActive():
            self.icon_refresh.start()

    def remember_folder(self, item, expanded):
        path = item.data(0, Qt.UserRole + 1)
        if path:
            if expanded:
                self.expanded_folders.add(tuple(path))
            else:
                self.expanded_folders.discard(tuple(path))

    def load_visible_icons(self):
        if self.icon_batch is not None:
            while not self.icon_batch.empty():
                target, image = self.icon_batch.get_nowait()
                if target is None:
                    self.icon_batch = None
                    break
                self.icons[target] = (self.generic_icon if image.isNull()
                                      else QIcon(QPixmap.fromImage(image)))
                self.icons.move_to_end(target)
                if len(self.icons) > self.MAX_CACHED_ICONS:
                    self.icons.popitem(last=False)
        if not self.isVisible():
            if self.icon_batch is not None:
                self.decorate_visible()
            return
        viewport = self.apps.viewport()
        targets = []
        visible = {}
        item = self.apps.itemAt(QPoint(3, 0))
        while item is not None and self.apps.visualItemRect(item).top() < viewport.height():
            target = item.data(0, Qt.UserRole)
            if target in self.icons:
                icon = self.icons[target]
                self.icons.move_to_end(target)
                if item.icon(0).cacheKey() != icon.cacheKey():
                    item.setIcon(0, icon)
                visible[id(item)] = item
            elif target and not target.startswith(START_ACTION_PREFIX):
                targets.append(target)
            item = self.apps.itemBelow(item)
        for key, old in self.decorated_items.items():
            if key not in visible:
                old.setIcon(0, self.generic_icon)
        self.decorated_items = visible
        if targets and self.icon_batch is None:
            self.icon_batch = queue.SimpleQueue()
            threading.Thread(target=self.collect_icons,
                             args=(tuple(dict.fromkeys(targets)), self.icon_batch), daemon=True).start()
        if self.icon_batch is not None:
            self.decorate_visible()

    @classmethod
    def collect_icons(cls, targets, result):
        initialized = ole32.CoInitializeEx(None, 2)
        try:
            for target in targets:
                try:
                    image = cls.app_icon_image(target)
                except (OSError, RuntimeError):
                    image = QImage()
                result.put((target, image))
        finally:
            if initialized >= 0:
                ole32.CoUninitialize()
            result.put((None, None))

    @staticmethod
    def app_icon_image(target):
        if target.lower().endswith(".lnk"):
            app_path, icon_path, index = read_shortcut(target)
            for source, icon_index in ((icon_path, index), (app_path, 0)):
                if source and not is_network(source) and source.lower().endswith(ICON_FILE_EXTS):
                    icon = extract_icon_image(source, icon_index, 32)
                    if not icon.isNull():
                        return icon
        return shell_item_icon_image(target)

    def select_search_result(self):
        self.flush_search()  # Enter não pode usar a lista de antes do debounce
        item = self.apps.currentItem()
        if item is None and self.search.text():
            # Primeiro resultado que dá para abrir (pula o título "Ações rápidas").
            item = self.apps.topLevelItem(0)
            while item is not None and not item.flags() & Qt.ItemIsSelectable:
                item = self.apps.itemBelow(item)
        if item is not None:
            self.activate_entry(item)

    def activate_entry(self, item, _column=0):
        target = item.data(0, Qt.UserRole)
        if not target:
            if item.flags() & Qt.ItemIsSelectable and item.childCount():
                item.setExpanded(not item.isExpanded())
            return
        if target.startswith(START_ACTION_PREFIX):
            self.close()
            try:
                self.run_action(target[len(START_ACTION_PREFIX):])
            except Exception:
                log_failure("ação rápida do Iniciar")
            return
        try:
            os.startfile(target)
        except OSError:
            self.status.setText(f"Não foi possível abrir {item.text(0)}.")
            self.status.show()
        else:
            self.close()

    def show_app_menu(self, point):
        item = self.apps.itemAt(point)
        if item is None:
            return
        target = item.data(0, Qt.UserRole)
        if not target:
            return
        command = self.elevation_command(target)
        if command is None:
            return

        self.apps.setCurrentItem(item)
        menu = self.create_submenu()
        run_as_admin = menu.addAction("Executar como administrador")
        name = item.text(0)
        selected = menu.exec_at(self.apps.viewport().mapToGlobal(point))
        menu.deleteLater()
        if selected == run_as_admin:
            self.launch_elevated(name, command)

    @staticmethod
    def elevation_command(target):
        args, workdir = "", ""
        if target.casefold().endswith(".lnk"):
            shortcut = parse_shortcut(target)
            target = shortcut["target"] or QFileInfo(target).symLinkTarget()
            args, workdir = shortcut["args"], shortcut["workdir"]
        if (not target.casefold().endswith(".exe") or not os.path.isabs(target)
                or not os.path.isfile(target)):
            return None
        return target, args, workdir or os.path.dirname(target)

    def launch_elevated(self, name, command):
        executable, args, workdir = command
        try:
            os.startfile(executable, "runas", arguments=args, cwd=workdir)
        except OSError as error:
            if getattr(error, "winerror", None) != 1223:  # confirmação do UAC cancelada
                self.status.setText(f"Não foi possível executar {name} como administrador.")
                self.status.show()
        else:
            self.close()

    def open_windows_start(self):
        self.hide()
        control, escape = 0x11, 0x1B
        user32.keybd_event(control, 0, 0, START_KEY_TAG)
        user32.keybd_event(escape, 0, 0, START_KEY_TAG)
        user32.keybd_event(escape, 0, KEYEVENTF_KEYUP, START_KEY_TAG)
        user32.keybd_event(control, 0, KEYEVENTF_KEYUP, START_KEY_TAG)

    def open_location(self, target):
        try:
            os.startfile(target)
        except OSError:
            self.status.setText("Não foi possível abrir o atalho.")
            self.status.show()
        else:
            self.close()

    def open_power_menu(self):
        button = self.power_button
        menu = self.create_submenu()
        menu.addAction("Bloquear", lambda: self.power_action(None))
        menu.addSeparator()
        menu.addAction("Desligar", lambda: self.power_action("/s"))
        menu.addAction("Reiniciar", lambda: self.power_action("/r"))
        anchor = button.mapToGlobal(QPoint(0, 0))
        menu.exec_at(anchor - QPoint(0, menu.sizeHint().height() + 4))
        menu.deleteLater()

    def power_action(self, operation):
        self.close()
        if operation is None:
            user32.LockWorkStation()
        else:
            QProcess.startDetached("shutdown.exe", [operation, "/t", "0"])

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Enter, QEvent.Leave):
            # Ícones do rodapé: tom secundário em repouso, cor cheia com o mouse.
            for button, glyph in self.footer_icons:
                if watched is button:
                    button.setIcon(self.footer_icon(glyph, 18, event.type() == QEvent.Enter))
        if event.type() == QEvent.KeyPress and watched in (self.search, self.apps):
            key = event.key()
            if key == Qt.Key_Escape:
                # Esc limpa a busca primeiro; com a busca vazia, fecha o Iniciar.
                if self.search.text():
                    self.search.clear()
                    self.flush_search()
                    self.search.setFocus()
                else:
                    self.close()
                return True
            if watched is self.search and key in (Qt.Key_Down, Qt.Key_Up):
                self.flush_search()  # a navegação percorre a lista já filtrada
                item = self.apps.currentItem()
                step = self.apps.itemBelow if key == Qt.Key_Down else self.apps.itemAbove
                if item is None:
                    index = (self.apps.topLevelItemCount() - 1
                             if key == Qt.Key_Up and self.search.text().strip() else 0)
                    item = self.apps.topLevelItem(index)
                else:
                    item = step(item)
                while item is not None and not item.flags() & Qt.ItemIsSelectable:
                    item = step(item)
                if item is not None:
                    self.apps.setCurrentItem(item)
                    self.apps.scrollToItem(item)
                return True
        return super().eventFilter(watched, event)

    def hideEvent(self, event):
        self.results_motion.stop()
        self.app_delegate.highlight.stop()
        self.dock.menu_open = False
        self.search_timer.stop()
        self.catalog_refresh.stop()
        self.decorated_items.clear()
        # A árvore é reconstruída na abertura; mantenha só o catálogo e o cache de ícones.
        with QSignalBlocker(self.apps.verticalScrollBar()):
            self.apps.clear()
        super().hideEvent(event)


class TrayIconButton(QToolButton):
    extent = 38
    icon_extent = 20

    def __init__(self, tray, label):
        super().__init__(tray.content)
        self.tray = tray
        self.setFixedSize(self.extent, self.extent)
        self.setIconSize(QSize(self.icon_extent, self.icon_extent))
        self.setAccessibleName(label)
        self.setToolTip(label)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.progress = 0.0
        self.motion = QVariantAnimation(self)
        self.motion.setDuration(150)
        self.motion.setEasingCurve(QEasingCurve.OutCubic)
        self.motion.valueChanged.connect(self.set_progress)

    def event(self, event):
        kind = event.type()
        if kind == QEvent.ToolTip:
            return True
        result = super().event(event)
        if kind in (QEvent.Enter, QEvent.FocusIn):
            self.tray.queue_tooltip(self)
            self.update_highlight()
        elif kind in (QEvent.Leave, QEvent.FocusOut, QEvent.MouseButtonPress):
            if self.tray.tooltip_target is self:
                self.tray.dismiss_tooltip()
            self.update_highlight()
        return result

    def update_highlight(self):
        goal = float(self.underMouse() or self.hasFocus())
        self.motion.stop()
        if self.isVisible() and popup_animations_enabled():
            with QSignalBlocker(self.motion):
                self.motion.setStartValue(self.progress)
                self.motion.setEndValue(goal)
            self.motion.start()
        else:
            self.set_progress(goal)

    def set_progress(self, value):
        self.progress = value
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        tray = self.tray
        if self.accessibleName() in tray.entering:
            painter.setOpacity(tray.reveal_progress)
        if self.isDown() and popup_animations_enabled():
            painter.translate(rect.center())
            painter.scale(0.96, 0.96)
            painter.translate(-rect.center())
        fill = QColor(tray.ink)
        fill.setAlpha(round(15 + 21 * self.progress))
        outline = QColor(CONTROL_ACCENT if self.hasFocus() else tray.ink)
        outline.setAlpha(215 if self.hasFocus() else round(41 * self.progress))
        painter.setPen(QPen(outline, 1))
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, 10, 10)
        if self.icon().isNull():
            painter.setPen(tray.ink)
            painter.drawText(rect, Qt.AlignCenter, self.text())
        else:
            icon_rect = QRect(QPoint(), self.iconSize())
            icon_rect.moveCenter(self.rect().center())
            self.icon().paint(painter, icon_rect, Qt.AlignCenter)


class BackgroundTray(ControlGlassPopup):
    opening_scale = 0.95
    grid_gap = 5
    max_height = 540

    def __init__(self, bar):
        super().__init__(bar, Qt.Tool | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle("Aplicativos em segundo plano — Pingo Desk")
        self.content = QWidget()
        self.grid = QGridLayout(self.content)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(self.grid_gap)
        self.grid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.columns = 1
        self.scroll = QScrollArea()
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setSizeAdjustPolicy(QAbstractScrollArea.AdjustIgnored)
        self.scroll.setMinimumHeight(0)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.content)
        self.scroll.verticalScrollBar().valueChanged.connect(self.scrolled)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 12, 22, 24)
        layout.addWidget(self.scroll)
        self.tooltip = PanelTooltip(self)
        self.tooltip_target = None
        self.tooltip_timer = QTimer(self, singleShot=True, interval=350, timeout=self.show_tooltip)
        self.entering = set()
        self.reveal_progress = 1.0
        self.reveal = QVariantAnimation(self)
        self.reveal.setStartValue(0.0)
        self.reveal.setEndValue(1.0)
        self.reveal.setDuration(150)
        self.reveal.setEasingCurve(QEasingCurve.OutCubic)
        self.reveal.valueChanged.connect(self.update_reveal)
        self.reveal.finished.connect(self.entering.clear)
        self.provider = QFileIconProvider()
        self.action_menu = None
        self.host = None
        self.icon_buttons = []
        self.drawn_revision = -1
        self.refresh_timer = QTimer(self, interval=200, timeout=self.refresh_icons)
        self.last_app_pid = None
        self.mouse_was_down = False
        self.dismiss_timer = QTimer(self, interval=30, timeout=self.dismiss_on_outside_click)

    def apply_surface(self, surface):
        super().apply_surface(surface)
        light = surface_uses_dark_ink(surface)
        self.setStyleSheet(f"""
            QLabel {{ color: {self.secondary.name()}; font-size: 12px; }}
            QLabel#trayHeading {{ font-weight: 600; }}
            QWidget#trayDivider {{ background: {self.rim.name(QColor.HexArgb)}; }}
            QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; }}
            {panel_scrollbar_style(light)}
        """)

    def open(self, anchor):
        self.render_icons(anchor)
        self.open_at(anchor.mapToGlobal(QPoint(anchor.width(), 0)).x())
        self.raise_()
        self.sync_icon_locations()
        self.mouse_was_down = self.mouse_is_down()
        self.dismiss_timer.start()
        if self.host and self.host.hwnd:
            self.refresh_timer.start()

    def refresh_icons(self):
        if (self.host.revision != self.drawn_revision and not self.mouse_is_down()
                and self.action_menu is None and not self.closing):
            self.render_icons(self.bar.tray)
            if self.target_rect.width() != self.panel_width:
                self.place_at(self.bar.tray)
            else:
                self.resize_to_content()
            self.sync_icon_locations()

    def render_icons(self, anchor):
        existing = {button.accessibleName() for button in self.content.findChildren(TrayIconButton)
                    if button.isVisible()}
        self.clear_icons()
        has_receiver = bool(self.host and self.host.hwnd)
        icons = sorted(self.host.items(), key=lambda icon: icon.label.casefold()) if has_receiver else []
        self.drawn_revision = self.host.revision if has_receiver else -1
        apps = [] if has_receiver else background_apps()
        windows = {}
        if apps:
            for hwnd, pid in app_windows():
                windows.setdefault(pid, []).append(hwnd)
        sections = {"Sistema": [], "Aplicativos": []}
        shell_pid = window_pid(self.host.native) if has_receiver and self.host.native else 0
        paths = {}
        for icon in icons:
            if icon.pid not in paths:
                paths[icon.pid] = process_image_path(icon.pid)
            path = paths[icon.pid]
            label = icon.label or Path(path).stem or "Ícone de notificação"
            button = TrayIconButton(self, label)
            if not icon.image.isNull():
                button.setIcon(self.normalized_icon(icon.image, anchor.devicePixelRatioF()))
            else:
                button.setText(label[:1])
            button.setContextMenuPolicy(Qt.CustomContextMenu)
            button.customContextMenuRequested.connect(
                lambda _point, item=icon: self.activate_notification_icon(item, True))
            button.clicked.connect(lambda _checked=False, item=icon: self.activate_notification_icon(item, False))
            sections[self.icon_section(path, icon.pid == shell_pid)].append(button)
            self.icon_buttons.append((icon, button))
        for label, pids, path in apps:
            button = TrayIconButton(self, label)
            app_handles = tuple(hwnd for pid in pids for hwnd in windows.get(pid, ()))
            launch_uri = packaged_launch_uri(pids[0])
            button.setToolTip(f"{label} · Clique com o botão direito para ver as ações")
            if path:
                pixmap, _ = load_icon(path, path, self.provider, 48,
                                      launch_uri=launch_uri)
                button.setIcon(self.normalized_icon(pixmap.toImage(), anchor.devicePixelRatioF()))
            else:
                button.setText(label[:1])
            button.setContextMenuPolicy(Qt.CustomContextMenu)
            button.customContextMenuRequested.connect(
                lambda point, control=button, name=label, exe=path, uri=launch_uri, handles=app_handles:
                self.show_app_actions(control.mapToGlobal(point), name, exe, uri, handles))
            if app_handles:
                button.clicked.connect(lambda _=False, window=app_handles[0]: self.select(window))
            elif launch_uri:
                button.clicked.connect(lambda _=False, uri=launch_uri: self.open_target(uri))
            sections[self.icon_section(path)].append(button)

        peak = max(map(len, sections.values()))
        width = anchor.screen().availableGeometry().width()
        cell = TrayIconButton.extent + self.grid_gap
        max_columns = max(1, min(5, (width - 44 + self.grid_gap) // cell))
        self.columns = math.ceil(peak / math.ceil(peak / max_columns)) if peak else 1
        row = 0
        if not peak:
            message = ("Aguardando o registro de ícones dos aplicativos." if has_receiver
                       else "Nenhum aplicativo compatível em execução.")
            placeholder = QLabel(message)
            placeholder.setWordWrap(True)
            self.grid.addWidget(placeholder, row, 0)
        for name, buttons in sections.items():
            if not buttons:
                continue
            if row:
                divider = QWidget()
                divider.setObjectName("trayDivider")
                divider.setFixedHeight(1)
                self.grid.addWidget(divider, row, 0, 1, self.columns)
                row += 1
            heading = QLabel(name)
            heading.setObjectName("trayHeading")
            heading.setContentsMargins(1, 1, 1, 2)
            self.grid.addWidget(heading, row, 0, 1, self.columns)
            row += 1
            for index, button in enumerate(buttons):
                self.grid.addWidget(button, row + index // self.columns, index % self.columns, Qt.AlignLeft)
            row += math.ceil(len(buttons) / self.columns)

        for index in range(self.grid.count()):
            self.grid.itemAt(index).widget().show()
        self.panel_width = max(130, self.columns * cell - self.grid_gap + 52) if peak else 238
        self.grid.activate()
        added = {button.accessibleName() for buttons in sections.values() for button in buttons} - existing
        self.reveal.stop()
        self.entering = added if self.isVisible() and popup_animations_enabled() else set()
        if self.entering:
            self.update_reveal(0.0)
            self.reveal.start()

    def update_reveal(self, progress):
        self.reveal_progress = progress
        for button in self.content.findChildren(TrayIconButton):
            if button.accessibleName() in self.entering:
                button.update()

    def desired_height(self):
        margins = self.layout().contentsMargins()
        width = self.panel_width - margins.left() - margins.right()
        height = self.grid.totalHeightForWidth(width)
        return min(self.max_height, max(height, self.grid.sizeHint().height()) + margins.top() + margins.bottom())

    def place_at(self, anchor):
        self.dismiss_tooltip()
        self.height_motion.stop()
        self.position_at(anchor.mapToGlobal(QPoint(anchor.width(), 0)).x())
        self.apply_visibility(self.visibility)

    def apply_visibility(self, progress):
        if progress < 1.0:
            self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        super().apply_visibility(progress)
        if progress >= 1.0:
            self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.sync_icon_locations()

    def scrolled(self):
        self.dismiss_tooltip()
        self.sync_icon_locations()

    def queue_tooltip(self, button):
        self.dismiss_tooltip()
        if not self.closing and self.action_menu is None:
            self.tooltip_target = button
            self.tooltip_timer.start()

    def dismiss_tooltip(self):
        self.tooltip_timer.stop()
        self.tooltip.hide()
        self.tooltip_target = None

    def show_tooltip(self):
        if self.isVisible() and not self.closing and self.tooltip_target is not None:
            self.tooltip.show_for(self.tooltip_target)

    @staticmethod
    def icon_section(path, owned_by_shell=False):
        windows = Path(os.environ.get("WINDIR", r"C:\Windows"))
        file = Path(path)
        system_owners = {"explorer.exe", "securityhealthsystray.exe", "sihost.exe", "systray.exe"}
        if owned_by_shell or (file.is_relative_to(windows) and file.name.casefold() in system_owners):
            return "Sistema"
        return "Aplicativos"

    @staticmethod
    def normalized_icon(source, scale):
        source = source.convertToFormat(QImage.Format_ARGB32)
        visible = [(x, y) for y in range(source.height()) for x in range(source.width())
                   if source.pixelColor(x, y).alpha() > 20]
        if visible:
            left = min(x for x, _ in visible)
            top = min(y for _, y in visible)
            source = source.copy(QRect(QPoint(left, top), QPoint(max(x for x, _ in visible),
                                                               max(y for _, y in visible))))
        size = round(TrayIconButton.icon_extent * scale)
        limit = min(round(17 * scale), max(source.width(), source.height()))
        if max(source.width(), source.height()) > limit:
            source = source.scaled(limit, limit, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        canvas = QPixmap(size, size)
        canvas.fill(Qt.transparent)
        painter = QPainter(canvas)
        painter.drawImage((size - source.width()) // 2, (size - source.height()) // 2, source)
        painter.end()
        canvas.setDevicePixelRatio(scale)
        return QIcon(canvas)

    def sync_icon_locations(self):
        if not self.isVisible():
            return
        frame = wintypes.RECT()
        if not user32.GetWindowRect(int(self.winId()), ctypes.byref(frame)):
            return
        scale = self.devicePixelRatioF()
        viewport = self.scroll.viewport()
        for icon, button in self.icon_buttons:
            visible = QRect(button.mapTo(viewport, QPoint()), button.size()).intersected(viewport.rect())
            if visible.isEmpty():
                icon.bounds = None
                continue
            bounds = QRect(viewport.mapTo(self, visible.topLeft()), visible.size())
            icon.bounds = (frame.left + round(bounds.left() * scale), frame.top + round(bounds.top() * scale),
                           frame.left + round((bounds.right() + 1) * scale),
                           frame.top + round((bounds.bottom() + 1) * scale))

    @staticmethod
    def mouse_is_down():
        return any(user32.GetAsyncKeyState(key) & 0x8000 for key in (1, 2, 4))

    def dismiss_on_outside_click(self):
        down = self.mouse_is_down()
        clicked = down and not self.mouse_was_down
        self.mouse_was_down = down
        if not clicked or self.action_menu or self.geometry().contains(QCursor.pos()):
            return
        bar = self.parentWidget()
        if bar.tray.rect().contains(bar.tray.mapFromGlobal(QCursor.pos())):
            return
        point = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(point))
        native = user32.WindowFromPoint(point)
        if self.last_app_pid and native and window_pid(native) == self.last_app_pid:
            return
        self.close()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)

    def activate_notification_icon(self, icon, right):
        self.dismiss_tooltip()
        self.last_app_pid = icon.pid
        self.sync_icon_locations()
        if not icon.click(right):
            log("não foi possível encaminhar o clique ao ícone de notificação")

    def show_app_actions(self, point, label, path, launch_uri, windows):
        self.dismiss_tooltip()
        if self.action_menu is not None:
            self.action_menu.close()
        menu = QMenu(self)
        self.action_menu = menu
        menu.setStyleSheet(MENU_STYLE_LIGHT if surface_uses_dark_ink(self.surface) else MENU_STYLE)
        menu.addAction(label.replace("&", "&&")).setEnabled(False)
        menu.addSeparator()
        for hwnd in windows:
            title = window_title(hwnd) or label
            menu.addAction(f"Abrir janela · {title[:72]}".replace("&", "&&"),
                           lambda window=hwnd: self.select(window))
        if not windows and launch_uri:
            menu.addAction("Abrir aplicativo", lambda: self.open_target(launch_uri))
        if label == "Wallpaper Engine" and Path(path).name.casefold() in ("wallpaper32.exe", "wallpaper64.exe"):
            for text, command in (("Pausar papel de parede", "pause"), ("Retomar papel de parede", "play"),
                                  ("Próximo papel de parede", "nextWallpaper")):
                menu.addAction(text, lambda value=command: self.open_target(path, f"-control {value}"))
        if path:
            menu.addAction("Mostrar no Explorador",
                           lambda: self.open_target("explorer.exe", f'/select,"{path}"'))
        menu.addAction("Abrir Gerenciador de Tarefas", lambda: self.open_target("taskmgr.exe"))
        try:
            menu.exec(point)
        finally:
            self.action_menu = None
            menu.deleteLater()

    def open_target(self, target, arguments=""):
        self.close()
        try:
            os.startfile(target, arguments=arguments)
        except OSError as error:
            log(f"não foi possível abrir a ação da bandeja para {target}: {error}")

    def select(self, hwnd):
        self.close()
        bring_to_front(hwnd)

    def clear_icons(self):
        self.dismiss_tooltip()
        for icon, _button in self.icon_buttons:
            icon.bounds = None
        self.icon_buttons.clear()
        while self.grid.count():
            widget = self.grid.takeAt(self.grid.count() - 1).widget()
            widget.hide()
            widget.deleteLater()

    def hideEvent(self, event):
        self.dismiss_timer.stop()
        self.refresh_timer.stop()
        self.last_app_pid = None
        self.reveal.stop()
        self.entering.clear()
        self.clear_icons()
        super().hideEvent(event)


class CalendarNavigationButton(TopStatusButton):
    press_scale = 0.94

    def __init__(self, action, label, direction):
        super().__init__()
        self.setFixedSize(26, 26)
        self.direction = direction
        self.setAccessibleName(label)
        self.setToolTip(label)
        self.clicked.connect(action)

    def paint_content(self, painter):
        center = QRectF(self.rect()).center()
        ink = status_ink(self)
        painter.setOpacity(1.0 if self.isEnabled() else 0.3)
        painter.setPen(QPen(ink, 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        if self.direction:
            x, y, direction = center.x(), center.y(), self.direction
            painter.drawPolyline([QPointF(x - 2 * direction, y - 4),
                                  QPointF(x + 2 * direction, y),
                                  QPointF(x - 2 * direction, y + 4)])
        else:
            painter.setPen(Qt.NoPen)
            painter.setBrush(ink)
            painter.drawEllipse(center, 2.5, 2.5)


class CalendarPopup(ControlGlassPopup):
    panel_width = 310
    opening_scale = 0.95
    accent = QColor("#ff453a")
    padding = 22
    grid_top = 70
    max_cell = 34
    entry_row = 28
    max_entries = 5
    expanded_entries = 12
    field_height = 32
    undo_time = 6000

    def __init__(self, bar):
        super().__init__(bar)
        self.setWindowTitle("Calendário — Pingo Desk")
        self.setAccessibleName("Calendário")
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.locale = QLocale("pt_BR")
        self.hover = None
        self.previous_month = None
        self.month_direction = 1
        self.month_progress = 1.0
        self.month_motion = QVariantAnimation(self)
        self.month_motion.setDuration(160)
        self.month_motion.setStartValue(0.0)
        self.month_motion.setEndValue(1.0)
        self.month_motion.setEasingCurve(QEasingCurve.OutCubic)
        self.month_motion.valueChanged.connect(self.update_month_progress)
        self.navigation = (
            CalendarNavigationButton(lambda: self.shift_month(-1), "Mês anterior", -1),
            CalendarNavigationButton(self.reset, "Ir para hoje", 0),
            CalendarNavigationButton(lambda: self.shift_month(1), "Próximo mês", 1),
        )
        for button in self.navigation:
            button.setParent(self)
        self.agenda = bar.agenda
        self.agenda.changed.connect(self.agenda_changed)
        self.entry_hover = None
        self.composing = False
        self.editing_id = None
        self.editing_day = self.editing_start = None
        self.focus_id = None
        self.removing_id = None
        self.removing_opacity = 1.0
        self.remove_motion = QVariantAnimation(self)
        self.remove_motion.setDuration(170)
        self.remove_motion.setEasingCurve(QEasingCurve.OutCubic)
        self.remove_motion.valueChanged.connect(self.set_removing_opacity)
        self.remove_motion.finished.connect(self.finish_remove)
        self.expanded = False
        self.undo_entry = None
        self.undo_timer = QTimer(self, singleShot=True, interval=self.undo_time)
        self.undo_timer.timeout.connect(self.drop_undo)
        self.time_from_text = False
        self.new_entry = QLineEdit()
        self.new_entry.setPlaceholderText("Novo compromisso")
        self.new_entry.setAccessibleName("Título do novo compromisso")
        self.new_entry.setMaxLength(140)
        self.new_entry.setFixedHeight(self.field_height)
        self.new_entry.addAction(NotesPopup.add_icon(), QLineEdit.LeadingPosition).triggered.connect(
            lambda: self.new_entry.setFocus())
        self.new_entry.returnPressed.connect(self.add_entry)
        self.new_entry.textEdited.connect(self.entry_text_edited)
        self.new_entry.installEventFilter(self)
        self.entry_field = NotesField(self, self.new_entry, radius=10)
        # Segunda linha, que aparece ao escrever: horário, dia todo e adicionar.
        self.time_edit = QTimeEdit()
        self.time_edit.setDisplayFormat("HH:mm")
        self.time_edit.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.time_edit.setAlignment(Qt.AlignCenter)
        self.time_edit.setAccessibleName("Horário do compromisso")
        self.time_edit.setToolTip("Horário · use ↑/↓ ou a roda do mouse")
        self.time_edit.setWrapping(True)
        self.time_edit.setFrame(False)
        self.time_edit.setFixedHeight(self.field_height - 2)
        self.time_edit.installEventFilter(self)
        self.time_field = NotesField(self, self.time_edit, radius=10)
        self.all_day = QPushButton("Dia todo", self)
        self.all_day.setObjectName("agendaChip")
        self.all_day.setCheckable(True)
        self.all_day.setFocusPolicy(Qt.NoFocus)
        self.all_day.setCursor(Qt.PointingHandCursor)
        self.all_day.toggled.connect(self.all_day_toggled)
        self.repeat = ""
        # Lista no padrão do projeto (como Teclado e Energia na Central de Controle).
        self.repeat_button = ControlSelector("Repetição do compromisso")
        self.repeat_button.setParent(self)
        self.repeat_button.setFocusPolicy(Qt.NoFocus)
        self.repeat_button.setCursor(Qt.PointingHandCursor)
        for key, label in APPOINTMENT_REPEAT_CHOICES:
            self.repeat_button.addItem(label, key)
        self.repeat_button.activated.connect(
            lambda index: self.choose_repeat(self.repeat_button.itemData(index)))
        self.set_repeat("")
        self.add_button = QPushButton("Adicionar", self)
        self.add_button.setObjectName("agendaAdd")
        self.add_button.setFocusPolicy(Qt.NoFocus)
        self.add_button.setCursor(Qt.PointingHandCursor)
        self.add_button.clicked.connect(self.add_entry)
        for widget in (self.time_field, self.all_day, self.repeat_button, self.add_button):
            widget.setFixedHeight(self.field_height)
            widget.hide()
        self.add_button.setEnabled(False)
        self.reset(animate=False)
        self.apply_surface(bar.effective_surface())

    def apply_surface(self, surface):
        super().apply_surface(surface)
        light = surface_uses_dark_ink(surface)
        self.day_ink = QColor(self.ink)
        self.day_ink.setAlpha(237)
        self.adjacent_ink = QColor(self.ink)
        self.adjacent_ink.setAlpha(96 if light else 72)
        self.footer_accent = QColor("#b52d27") if light else self.accent
        for button in self.navigation:
            button.setProperty("statusInk", self.ink)
            button.update()
        light = surface_uses_dark_ink(surface)
        rim = self.rim.name(QColor.HexArgb)
        self.setStyleSheet(f"""
            QLineEdit, QTimeEdit {{ background: transparent; border: 0; color: {self.ink.name()};
                selection-color: white; selection-background-color: {CONTROL_ACCENT.name()}; font-size: 13px; }}
            QTimeEdit {{ font-weight: 600; }}
            QTimeEdit::up-button, QTimeEdit::down-button {{ subcontrol-origin: border; width: 0px; border: 0; }}
            QTimeEdit:disabled {{ color: {self.secondary.name()}; }}
            QPushButton#agendaChip {{ background: transparent; border: 1px solid {rim}; border-radius: 10px;
                color: {self.secondary.name()}; font-size: 12px; padding: 0 12px; }}
            QPushButton#agendaChip:hover {{ background: {self.highlight.name(QColor.HexArgb)}; }}
            QPushButton#agendaChip:checked {{ background: {CONTROL_ACCENT.name()}; border-color: {CONTROL_ACCENT.name()};
                color: white; }}
            QPushButton#agendaAdd {{ background: {CONTROL_ACCENT.name()}; border: 0; border-radius: 10px;
                color: white; font-size: 12px; font-weight: 600; padding: 0 14px; }}
            QPushButton#agendaAdd:hover {{ background: {CONTROL_ACCENT.lighter(112).name()}; }}
            QPushButton#agendaAdd:disabled {{ background: {self.neutral.name(QColor.HexArgb)};
                color: {self.secondary.name()}; }}
        """)
        palette = self.new_entry.palette()
        placeholder = QColor(self.secondary)
        placeholder.setAlpha(168)
        palette.setColor(QPalette.PlaceholderText, placeholder)
        self.new_entry.setPalette(palette)
        self.entry_field.update()
        self.repeat_button.apply_surface(surface)

    # ---- compromissos -------------------------------------------------------
    def day_entries(self):
        return self.agenda.on(self.selected)

    def visible_limit(self):
        return self.expanded_entries if self.expanded else self.max_entries

    def entry_rows(self):
        """Compromissos, a linha "mostrar mais" e a de desfazer."""
        count = len(self.day_entries())
        rows = min(count, self.visible_limit()) + (1 if count > self.visible_limit() else 0)
        return rows + (1 if self.undo_entry is not None else 0)

    def undo_index(self):
        return self.entry_rows() - 1 if self.undo_entry is not None else None

    def undo_rect(self):
        rect = self.entry_rect(self.undo_index())
        return QRectF(rect.right() - 74, rect.top() + 3, 74, rect.height() - 6)

    def more_index(self):
        count = len(self.day_entries())
        return self.visible_limit() if count > self.max_entries and (
            count > self.visible_limit() or self.expanded) else None

    def footer_extra(self):
        rows = self.entry_rows()
        composer = 2 * (self.field_height + 8) if self.composing else 0
        return rows * self.entry_row + (6 if rows else 0) + self.field_height + 8 + composer

    def footer_top(self):
        return int(self.cell_rect(41).bottom()) + 6

    def entry_rect(self, index):
        top = self.footer_top() + 50 + index * self.entry_row
        return QRectF(self.padding, top, self.width() - 2 * self.padding, self.entry_row)

    def remove_rect(self, index):
        rect = self.entry_rect(index)
        return QRectF(rect.right() - 24, rect.top() + 2, 24, rect.height() - 4)

    def edit_rect(self, index):
        return self.remove_rect(index).translated(-26, 0)

    def done_rect(self, index):
        return self.remove_rect(index).translated(-52, 0)

    def set_removing_opacity(self, value):
        self.removing_opacity = value
        self.update()

    def remove_entry(self, item):
        """Excluir: a linha esmaece e só então sai da agenda."""
        if item["id"] == self.editing_id:
            self.new_entry.clear()
            self.set_composing(False)
        if self.removing_id is not None:
            self.remove_motion.stop()
            self.finish_remove()
        self.removing_id = item["id"]
        if popup_animations_enabled():
            self.remove_motion.setStartValue(1.0)
            self.remove_motion.setEndValue(0.0)
            self.remove_motion.start()
        else:
            self.finish_remove()

    def finish_remove(self):
        entry_id, self.removing_id = self.removing_id, None
        self.removing_opacity = 1.0
        if entry_id is not None:
            original = next((dict(entry) for entry in self.agenda.entries if entry["id"] == entry_id), None)
            self.undo_entry = original
            self.undo_timer.start()
            self.agenda.remove(entry_id)

    def undo_remove(self):
        entry, self.undo_entry = self.undo_entry, None
        self.undo_timer.stop()
        if entry is not None:
            self.agenda.restore(entry)

    def drop_undo(self):
        if self.undo_entry is not None:
            self.undo_entry = None
            self.agenda_changed()

    def toggle_done(self, item):
        if item["done"] == item["date"]:
            self.agenda.reopen(item["id"])
        else:
            self.agenda.complete(item["id"], item["date"])

    def place_field(self):
        rows = self.entry_rows()
        top = self.footer_top() + 50 + rows * self.entry_row + (6 if rows else 0)
        width = self.width() - 2 * self.padding
        self.entry_field.setGeometry(self.padding, top, width, self.field_height)
        row = top + self.field_height + 8
        half = (width - 8) // 2
        self.time_field.setGeometry(self.padding, row, half, self.field_height)
        self.all_day.setGeometry(self.padding + width - half, row, half, self.field_height)
        row += self.field_height + 8
        add = self.add_button.sizeHint().width()
        self.repeat_button.setGeometry(self.padding, row, width - add - 8, self.field_height)
        add = self.add_button.sizeHint().width()
        self.add_button.setGeometry(self.padding + width - add, row, add, self.field_height)

    def set_repeat(self, repeat):
        self.repeat = repeat
        label = dict(APPOINTMENT_REPEATS)[repeat]
        with QSignalBlocker(self.repeat_button):
            self.repeat_button.setCurrentIndex(self.repeat_button.findData(repeat))
        self.repeat_button.setAccessibleName(f"Repetição: {label}")

    def choose_repeat(self, repeat):
        self.set_repeat(repeat or "")
        self.new_entry.setFocus()

    def default_time(self):
        """Próxima meia hora cheia hoje; 09:00 em outros dias."""
        if self.selected != QDate.currentDate():
            return QTime(9, 0)
        now = QTime.currentTime()
        minutes = (now.hour() * 60 + now.minute()) // 30 * 30 + 30
        return QTime(min(23, minutes // 60), minutes % 60 if minutes < 24 * 60 else 30)

    def set_composing(self, composing):
        if composing == self.composing:
            return
        self.composing = composing
        if not composing and self.editing_id is not None:
            self.editing_id = None
            self.editing_day = self.editing_start = None
            self.add_button.setText("Adicionar")
            self.new_entry.setPlaceholderText("Novo compromisso")
        if composing:
            self.time_from_text = False
            with QSignalBlocker(self.all_day):
                self.all_day.setChecked(False)
            self.time_edit.setEnabled(True)
            self.time_field.setEnabled(True)
            self.fade_time_field(True)
            self.time_edit.setTime(self.default_time())
            self.set_repeat("")
        for widget in (self.time_field, self.all_day, self.repeat_button, self.add_button):
            widget.setVisible(composing)
        self.place_field()
        self.resize_to_content()
        self.update()

    def entry_text_edited(self, text):
        self.set_composing(True)
        time_text, title = parse_appointment(text)
        if time_text:
            # "14:30 Reunião" continua valendo: o horário digitado preenche o campo.
            self.time_from_text = True
            with QSignalBlocker(self.all_day):
                self.all_day.setChecked(False)
            self.time_edit.setEnabled(True)
            self.time_edit.setTime(QTime.fromString(time_text, "HH:mm"))
        self.add_button.setEnabled(bool(title.strip()))

    def fade_time_field(self, enabled):
        effect = self.time_field.graphicsEffect()
        if effect is None:
            effect = QGraphicsOpacityEffect(self.time_field)
            effect.setOpacity(1.0)
            self.time_field.setGraphicsEffect(effect)
            self.time_fade = QPropertyAnimation(effect, b"opacity", self)
            self.time_fade.setDuration(160)
            self.time_fade.setEasingCurve(QEasingCurve.OutCubic)
        self.time_fade.stop()
        target = 1.0 if enabled else 0.38
        if popup_animations_enabled() and self.time_field.isVisible():
            self.time_fade.setStartValue(effect.opacity())
            self.time_fade.setEndValue(target)
            self.time_fade.start()
        else:
            effect.setOpacity(target)

    def start_edit(self, entry):
        """Clique num compromisso: carrega no criador para alterar título, horário
        ou dia (escolher outro dia no calendário move o compromisso)."""
        self.set_composing(True)
        self.editing_id = entry["id"]
        self.editing_day, self.editing_start = entry["date"], entry.get("start", entry["date"])
        self.set_repeat(entry.get("repeat", ""))
        self.new_entry.setText(entry["title"])
        self.new_entry.setPlaceholderText("Título do compromisso")
        with QSignalBlocker(self.all_day):
            self.all_day.setChecked(not entry["time"])
        self.time_edit.setEnabled(bool(entry["time"]))
        self.time_field.setEnabled(bool(entry["time"]))
        self.fade_time_field(bool(entry["time"]))
        if entry["time"]:
            self.time_edit.setTime(QTime.fromString(entry["time"], "HH:mm"))
        self.add_button.setText("Salvar")
        self.add_button.setEnabled(True)
        self.place_field()
        self.new_entry.setFocus()
        self.new_entry.end(False)
        self.update()

    def all_day_toggled(self, checked):
        self.time_edit.setEnabled(not checked)
        self.time_field.setEnabled(not checked)
        self.fade_time_field(not checked)
        self.new_entry.setFocus()

    def add_entry(self):
        time_text, title = parse_appointment(self.new_entry.text())
        if not title:
            return
        if not time_text and not self.all_day.isChecked():
            time_text = self.time_edit.time().toString("HH:mm")
        if self.all_day.isChecked():
            time_text = ""
        self.new_entry.clear()
        self.add_button.setEnabled(False)
        if self.editing_id is not None:
            entry_id, repeat = self.editing_id, self.repeat
            # Numa repetição, salvar sem trocar de dia mantém o início da série.
            day = self.selected.toString(Qt.ISODate)
            start = QDate.fromString(self.editing_start, Qt.ISODate) if day == self.editing_day else self.selected
            self.set_composing(False)
            self.agenda.update(entry_id, start, time_text, title, repeat)
            self.setFocus()
            return
        self.agenda.add(self.selected, time_text, title, self.repeat)
        self.new_entry.setFocus()  # pronto para o próximo

    def maybe_stop_composing(self):
        focus = QApplication.focusWidget()
        if self.repeat_button.dropdown is not None:
            return  # a lista de repetição está aberta
        composer = self.entry_field.geometry().united(self.add_button.geometry()).adjusted(-4, -4, 4, 4)
        if self.isVisible() and composer.contains(self.mapFromGlobal(QCursor.pos())):
            return  # clique nos próprios controles (Dia todo, horário, repetição)
        if focus not in (self.new_entry, self.time_edit) and not self.new_entry.text().strip():
            self.set_composing(False)

    def eventFilter(self, watched, event):
        if hasattr(self, "add_button") and watched in (self.new_entry, self.time_edit):
            kind = event.type()
            if kind == QEvent.FocusIn and watched is self.new_entry:
                self.set_composing(True)
            elif kind == QEvent.FocusOut:
                QTimer.singleShot(0, self, self.maybe_stop_composing)
            elif kind == QEvent.KeyPress and event.key() == Qt.Key_Escape and self.composing:
                self.new_entry.clear()
                self.set_composing(False)
                self.setFocus()
                return True
            elif kind == QEvent.KeyPress and watched is self.time_edit and event.key() in (Qt.Key_Return, Qt.Key_Enter):
                self.add_entry()
                return True
        return super().eventFilter(watched, event)

    def agenda_changed(self):
        self.entry_hover = None
        self.place_field()
        self.resize_to_content()
        self.update()

    def selection_changed(self):
        self.entry_hover = None
        self.expanded = False
        if self.undo_entry is not None:
            self.undo_entry = None
            self.undo_timer.stop()
        self.place_field()
        self.resize_to_content()

    def reset(self, *, animate=True):
        self.today = QDate.currentDate()
        self.selected = self.today
        if hasattr(self, "entry_field"):
            self.selection_changed()
        month = QDate(self.today.year(), self.today.month(), 1)
        if animate:
            self.set_month(month)
        else:
            self.month_motion.stop()
            self.previous_month = None
            self.month_progress = 1.0
            self.month = month
            self.hover = None
            self.update()

    def shift_month(self, direction):
        self.set_month(self.month.addMonths(direction))

    def set_month(self, month):
        if month != self.month:
            previous = self.month
            self.month_motion.stop()
            self.month = month
            self.hover = None
            if self.isVisible() and popup_animations_enabled():
                self.previous_month = previous
                self.month_direction = 1 if month > previous else -1
                self.month_progress = 0.0
                self.month_motion.start()
            else:
                self.previous_month = None
                self.month_progress = 1.0
        self.update()

    def update_today_button(self):
        today = self.month == QDate(self.today.year(), self.today.month(), 1) and self.selected == self.today
        self.navigation[1].setEnabled(not today)
        self.navigation[1].setToolTip("Você já está em hoje" if today else "Ir para hoje")

    def update_month_progress(self, progress):
        self.month_progress = progress
        if progress >= 1.0:
            self.previous_month = None
        self.update()

    def desired_height(self):
        return self.grid_top + 6 * self.max_cell + 71 + self.footer_extra()

    def cell_size(self):
        # Só a largura define o dia: a altura muda animada ao abrir o criador de
        # compromissos, e os números não podem encolher e crescer junto.
        return max(1, min(self.max_cell, (self.width() - 2 * self.padding) // 7))

    def first_cell(self, month=None):
        month = self.month if month is None else month
        return month.addDays(-(month.dayOfWeek() % 7))

    def cell_rect(self, index):
        row, column = divmod(index, 7)
        cell = self.cell_size()
        left = (self.width() - 7 * cell) / 2
        return QRectF(left + column * cell, self.grid_top + row * cell, cell, cell)

    def resizeEvent(self, event):
        right = self.width() - self.padding
        for index, button in enumerate(self.navigation):
            button.move(right - 86 + index * 30, 14)
        self.place_field()
        super().resizeEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        self.update_today_button()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setFont(self.calendar_font(17, QFont.Bold))
        painter.setPen(self.ink)
        available = max(0, self.width() - 2 * self.padding - 93)
        month_name = self.locale.standaloneMonthName(self.month.month()).capitalize()
        year = str(self.month.year())
        year_font = self.calendar_font(17, QFont.Medium)
        year_width = status_number_width(QFontMetrics(year_font), year)
        shown = painter.fontMetrics().elidedText(month_name, Qt.ElideRight, max(0, available - year_width - 6))
        title_width = painter.fontMetrics().horizontalAdvance(shown)
        header = QRectF(self.padding, 13, title_width, 28)
        painter.drawText(header, Qt.AlignLeft | Qt.AlignVCenter, shown)
        painter.setFont(year_font)
        painter.setPen(self.secondary)
        paint_status_number(painter, QRectF(header.right() + 6, 13, year_width, 28), year)

        painter.setPen(self.rim)
        painter.drawLine(self.padding, 44, self.width() - self.padding, 44)
        painter.setFont(self.calendar_font(11, QFont.DemiBold))
        painter.setPen(self.secondary)
        for column, letter in enumerate("DSTQQSS"):
            rect = self.cell_rect(column)
            rect.setTop(46)
            rect.setBottom(self.grid_top)
            painter.drawText(rect, Qt.AlignCenter, letter)

        if self.previous_month is not None:
            self.paint_month(painter, self.previous_month, -8 * self.month_progress * self.month_direction,
                             1 - self.month_progress, False)
        self.paint_month(painter, self.month, 8 * (1 - self.month_progress) * self.month_direction,
                         self.month_progress, True)
        self.paint_footer(painter)

    def calendar_font(self, size, weight):
        font = QFont(self.font())
        font.setPixelSize(size)
        font.setWeight(weight)
        return font

    def paint_month(self, painter, month, shift, opacity, interactive):
        painter.save()
        painter.setOpacity(opacity)
        painter.translate(shift, 0)
        first = self.first_cell(month)
        normal = self.calendar_font(13, QFont.Medium)
        bold = self.calendar_font(13, QFont.Bold)
        busy = self.agenda.busy_dates(first)
        for index in range(42):
            date = first.addDays(index)
            rect = self.cell_rect(index)
            circle = rect.adjusted(3, 3, -3, -3)
            today = date == self.today
            painter.setPen(Qt.NoPen)
            if today:
                painter.setBrush(QColor(0, 0, 0, 50))
                painter.drawEllipse(circle.translated(0, 1.5))
                painter.setBrush(self.accent)
                painter.drawEllipse(circle)
            elif date == self.selected:
                selection = QColor(self.accent)
                selection.setAlpha(64)
                painter.setBrush(selection)
                painter.drawEllipse(circle)
            elif interactive and self.hover == index:
                painter.setBrush(self.highlight)
                painter.drawEllipse(circle)
            painter.setFont(bold if today else normal)
            if today:
                painter.setPen(Qt.white)
            elif date.month() != month.month():
                painter.setPen(self.adjacent_ink)
            elif date.dayOfWeek() in (6, 7):
                painter.setPen(self.secondary)
            else:
                painter.setPen(self.day_ink)
            number = str(date.day())
            width = status_number_width(painter.fontMetrics(), number)
            paint_status_number(painter, QRectF(rect.center().x() - width / 2, rect.top(),
                                                 width, rect.height()), number)
            if date.toString(Qt.ISODate) in busy:
                painter.setPen(Qt.NoPen)
                painter.setBrush(Qt.white if today else
                                 self.secondary if date.month() == month.month() else self.adjacent_ink)
                painter.drawEllipse(QPointF(rect.center().x(), rect.bottom() - 6.5), 1.7, 1.7)
        painter.restore()

    def paint_footer(self, painter):
        top = int(self.cell_rect(41).bottom()) + 6
        width = self.width() - 2 * self.padding
        painter.setPen(self.rim)
        painter.drawLine(self.padding, top, self.width() - self.padding, top)
        caption_font = self.calendar_font(10, QFont.Bold)
        caption_font.setLetterSpacing(QFont.AbsoluteSpacing, 0.4)
        painter.setFont(caption_font)
        painter.setPen(self.footer_accent)
        caption = "HOJE" if self.selected == self.today else self.locale.toString(self.selected, "dddd").upper()
        painter.drawText(QRectF(self.padding, top + 8, width, 15), Qt.AlignLeft | Qt.AlignVCenter, caption)
        painter.setFont(self.calendar_font(13, QFont.Medium))
        painter.setPen(self.day_ink)
        text = self.locale.toString(self.selected, "dddd, d 'de' MMMM 'de' yyyy").capitalize()
        text = painter.fontMetrics().elidedText(text, Qt.ElideRight, max(0, width))
        painter.drawText(QRectF(self.padding, top + 25, width, 20), Qt.AlignLeft | Qt.AlignVCenter, text)
        self.paint_entries(painter)

    def paint_entries(self, painter):
        entries = self.day_entries()
        time_font = self.calendar_font(12, QFont.DemiBold)
        title_font = self.calendar_font(13, QFont.Medium)
        time_width = 64
        now = QDateTime.currentDateTime()
        for index, entry in enumerate(entries[:self.visible_limit()]):
            rect = self.entry_rect(index)
            hovered = index == self.entry_hover
            painter.setOpacity(self.removing_opacity if entry["id"] == self.removing_id else 1.0)
            done = entry["done"] == entry["date"]
            past = bool(entry["time"]) and QDateTime(QDate.fromString(entry["date"], Qt.ISODate),
                                                     QTime.fromString(entry["time"], "HH:mm")) < now
            if entry["id"] in (self.editing_id, self.focus_id):
                editing = QColor(CONTROL_ACCENT)
                editing.setAlpha(46)
                painter.setPen(Qt.NoPen)
                painter.setBrush(editing)
                painter.drawRoundedRect(rect.adjusted(-6, 0, 6, 0), 7, 7)
            elif hovered:
                painter.setPen(Qt.NoPen)
                painter.setBrush(self.highlight)
                painter.drawRoundedRect(rect.adjusted(-6, 0, 6, 0), 7, 7)
            painter.setFont(time_font)
            painter.setPen(self.secondary if not entry["time"] or past or done else self.day_ink)
            label = entry["time"] or "Dia todo"
            # Adiado pelo aviso: a linha mostra o novo horário, marcada como adiada.
            snooze = QDateTime.fromString(entry.get("snooze", ""), Qt.ISODate)
            snoozed = not done and snooze.isValid() and snooze.date().toString(Qt.ISODate) == entry["date"]
            if snoozed:
                label = snooze.toString("HH:mm")
            if entry["time"]:
                paint_status_number(painter, QRectF(rect.left(), rect.top(), time_width, rect.height()), label)
            else:
                painter.drawText(QRectF(rect.left(), rect.top(), time_width, rect.height()),
                                 Qt.AlignLeft | Qt.AlignVCenter, label)
            painter.setFont(title_font)
            painter.setPen(self.secondary if done or past else self.day_ink)
            if done:
                struck = QFont(title_font)
                struck.setStrikeOut(True)
                painter.setFont(struck)
            badge = "adiado" if snoozed else ""
            badge_font = self.calendar_font(11, QFont.Medium)
            badge_width = QFontMetrics(badge_font).horizontalAdvance(badge) + 8 if badge else 0
            available = int(rect.width() - time_width - (80 if hovered else 0) - (20 if entry["repeat"] else 0)
                            - badge_width)
            title = painter.fontMetrics().elidedText(entry["title"], Qt.ElideRight, max(0, available))
            painter.drawText(QRectF(rect.left() + time_width, rect.top(), available, rect.height()),
                             Qt.AlignLeft | Qt.AlignVCenter, title)
            title_end = rect.left() + time_width + painter.fontMetrics().horizontalAdvance(title)
            if badge:
                painter.save()
                painter.setFont(badge_font)
                painter.setPen(self.secondary)
                painter.drawText(QRectF(title_end + 7, rect.top(), badge_width, rect.height()),
                                 Qt.AlignLeft | Qt.AlignVCenter, badge)
                painter.restore()
                title_end += badge_width
            if entry["repeat"]:
                glyph = QColor(self.secondary)
                glyph.setAlpha(184)
                painter.setPen(glyph)
                glyph_left = title_end + 7
                painter.drawText(QRectF(glyph_left, rect.top(), 14, rect.height()), Qt.AlignLeft | Qt.AlignVCenter, "↻")
            if hovered:
                self.paint_row_actions(painter, index)
        painter.setOpacity(1.0)
        more = self.more_index()
        if more is not None:
            rect = self.entry_rect(more)
            if self.entry_hover == "more":
                painter.setPen(Qt.NoPen)
                painter.setBrush(self.highlight)
                painter.drawRoundedRect(rect.adjusted(-6, 0, 6, 0), 7, 7)
            painter.setFont(self.calendar_font(12, QFont.DemiBold))
            painter.setPen(CONTROL_ACCENT)
            extra = len(entries) - self.visible_limit()
            text = ("Mostrar menos" if self.expanded and extra <= 0 else
                    f"Mostrar mais {extra} compromisso{'s' if extra > 1 else ''}")
            painter.drawText(rect.adjusted(time_width, 0, 0, 0), Qt.AlignLeft | Qt.AlignVCenter, text)
        undo = self.undo_index()
        if undo is not None:
            rect = self.entry_rect(undo)
            painter.setPen(Qt.NoPen)
            painter.setBrush(self.neutral)
            painter.drawRoundedRect(rect.adjusted(-6, 1, 6, -1), 8, 8)
            painter.setFont(self.calendar_font(12, QFont.Normal))
            painter.setPen(self.day_ink)
            painter.drawText(rect.adjusted(2, 0, -80, 0), Qt.AlignLeft | Qt.AlignVCenter,
                             painter.fontMetrics().elidedText(f"“{self.undo_entry['title']}” excluído",
                                                              Qt.ElideRight, int(rect.width() - 82)))
            button = self.undo_rect()
            if self.entry_hover == "undo":
                painter.setPen(Qt.NoPen)
                painter.setBrush(self.highlight)
                painter.drawRoundedRect(button, 7, 7)
            painter.setFont(self.calendar_font(12, QFont.DemiBold))
            painter.setPen(CONTROL_ACCENT)
            painter.drawText(button, Qt.AlignCenter, "Desfazer")

    def paint_row_actions(self, painter, index):
        """Concluir (✓), Editar (lápis) e Excluir (×) aparecem à direita da linha sob o cursor."""
        for rect, kind in ((self.done_rect(index), "done"), (self.edit_rect(index), "edit"),
                           (self.remove_rect(index), "remove")):
            if rect.contains(self.mapFromGlobal(QCursor.pos()).toPointF()):
                painter.setPen(Qt.NoPen)
                painter.setBrush(self.highlight)
                painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 6, 6)
            painter.setPen(QPen(self.secondary, 1.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.setBrush(Qt.NoBrush)
            center = rect.center()
            if kind == "done":
                painter.drawPolyline([center + QPointF(-4.2, 0.2), center + QPointF(-1.2, 3.2),
                                      center + QPointF(4.4, -3)])
            elif kind == "remove":
                size = 3.6
                painter.drawLine(center + QPointF(-size, -size), center + QPointF(size, size))
                painter.drawLine(center + QPointF(-size, size), center + QPointF(size, -size))
            else:
                tip = center + QPointF(-4.2, 4.2)
                painter.drawLine(tip, center + QPointF(3.2, -3.2))
                painter.drawLine(center + QPointF(1.8, -4.6), center + QPointF(4.6, -1.8))
                painter.drawLine(tip, tip + QPointF(2.6, 0))

    def entry_at(self, point):
        for index in range(min(len(self.day_entries()), self.visible_limit())):
            if self.entry_rect(index).adjusted(-6, 0, 6, 0).contains(point):
                return index
        more = self.more_index()
        if more is not None and self.entry_rect(more).adjusted(-6, 0, 6, 0).contains(point):
            return "more"
        if self.undo_entry is not None and self.undo_rect().contains(point):
            return "undo"
        return None

    def hit(self, point):
        for index in range(42):
            if self.cell_rect(index).contains(point):
                return index
        return None

    def mouseMoveEvent(self, event):
        hover = self.hit(event.position())
        entry = self.entry_at(event.position())
        if hover != self.hover or entry != self.entry_hover or entry is not None:
            self.hover = hover
            self.entry_hover = entry
            self.update()
        self.setCursor(Qt.PointingHandCursor if hover is not None or entry is not None else Qt.ArrowCursor)

    def leaveEvent(self, event):
        self.hover = None
        self.entry_hover = None
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if not self.rect().contains(event.position().toPoint()):
            return super().mousePressEvent(event)
        entry = self.entry_at(event.position())
        if entry == "more":
            self.expanded = not self.expanded
            self.agenda_changed()
            return
        if entry == "undo":
            self.undo_remove()
            return
        if entry is not None:
            item = self.day_entries()[entry]
            if self.remove_rect(entry).contains(event.position()):
                self.remove_entry(item)
            elif self.done_rect(entry).contains(event.position()):
                self.toggle_done(item)
            elif item["id"] != self.removing_id:
                self.start_edit(item)
            return
        target = self.hit(event.position())
        if target is not None:
            self.selected = self.first_cell().addDays(target)
            if self.selected.month() != self.month.month():
                self.set_month(self.selected.addDays(1 - self.selected.day()))
            else:
                self.update()
            self.selection_changed()

    def mouseDoubleClickEvent(self, event):
        """Duplo clique num dia: já abre o campo para marcar um compromisso nele."""
        if self.hit(event.position()) is not None:
            self.mousePressEvent(event)
            self.new_entry.setFocus()
            return
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event):
        self.shift_month(-1 if event.angleDelta().y() > 0 else 1)

    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key_Left, Qt.Key_PageUp):
            self.shift_month(-1)
        elif key in (Qt.Key_Right, Qt.Key_PageDown):
            self.shift_month(1)
        elif key == Qt.Key_Home:
            self.reset()
        else:
            super().keyPressEvent(event)

    def toggle(self, anchor):
        if self.isVisible() and not self.closing:
            self.close()
            return
        self.reset(animate=False)
        # Como a Central de Controle: abre já com a superfície atual da barra, não
        # com a de quando foi criado (que só mudava na próxima repintura da barra).
        self.bar.apply_popup_surface(self)
        center = anchor.mapToGlobal(QPoint(anchor.width() // 2, 0)).x()
        self.open_at(center + self.panel_width // 2)
        self.setFocus()

    def open_on(self, date, anchor, entry_id=None):
        if not self.isVisible() or self.closing:
            self.toggle(anchor)
        self.focus_id = entry_id
        self.selected = date
        self.set_month(QDate(date.year(), date.month(), 1))
        self.selection_changed()
        self.update()

    def hideEvent(self, event):
        self.month_motion.stop()
        self.previous_month = None
        self.focus_id = None
        self.expanded = False
        self.undo_entry = None
        self.undo_timer.stop()
        if self.removing_id is not None:
            self.remove_motion.stop()
            self.finish_remove()
        if self.composing:
            self.new_entry.clear()
            self.set_composing(False)
        super().hideEvent(event)


class AppointmentNotice(ControlGlassPopup):
    """Aviso de compromisso no vidro do calendário: desce da barra superior, sob o
    relógio, sem roubar o foco. Clicar abre o dia no calendário; Concluir tira o
    compromisso da barra e Adiar faz o aviso voltar em 10 minutos."""
    panel_width = 320
    opening_scale = 1.0
    opening_shift = 8
    snooze_secs = 600
    padding = 20
    visible_ms = 20000

    def __init__(self, bar):
        super().__init__(bar, Qt.Tool | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle("Compromisso — Pingo Desk")
        self.setAccessibleName("Aviso de compromisso")
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.locale = QLocale("pt_BR")
        self.entry = None
        self.close_hover = False
        self.hover_action = None
        self.dismiss_timer = QTimer(self, singleShot=True, interval=self.visible_ms, timeout=self.close)
        self.apply_surface(bar.effective_surface())

    def apply_surface(self, surface):
        super().apply_surface(surface)
        self.accent = QColor("#b52d27") if surface_uses_dark_ink(surface) else CalendarPopup.accent

    def desired_height(self):
        return 138

    def show_entry(self, entry, remaining=0):
        self.entry = entry
        late = -remaining // 60
        self.label = "AGORA" if late < 1 else f"HÁ {late} MIN"
        self.close_hover = False
        self.hover_action = None
        self.setToolTip(f"{entry['time']} · {entry['title']} · Clique para abrir no calendário")
        self.bar.apply_popup_surface(self)
        clock = self.bar.clock
        center = clock.mapToGlobal(QPoint(clock.width() // 2, 0)).x()
        self.open_at(center + self.panel_width // 2)
        self.dismiss_timer.start(self.visible_ms)
        self.update()

    def close_rect(self):
        glass = self.glass_rect()
        return QRectF(glass.right() - 36, glass.top() + 12, 24, 24)

    def action_rects(self):
        glass = self.glass_rect()
        left, top = glass.left() + self.padding, glass.top() + 90
        done = QRectF(left, top, 86, 28)
        return {"done": done, "snooze": QRectF(done.right() + 8, top, 104, 28)}

    def paint_icon(self, painter, rect):
        painter.setPen(QPen(self.accent, 1.3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.setBrush(Qt.NoBrush)
        body = rect.adjusted(0.5, 2, -0.5, -0.5)
        painter.drawRoundedRect(body, 2.4, 2.4)
        painter.drawLine(QPointF(body.left(), body.top() + 3.6), QPointF(body.right(), body.top() + 3.6))
        for x in (body.left() + 3, body.right() - 3):
            painter.drawLine(QPointF(x, rect.top()), QPointF(x, body.top() + 1.4))

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.entry is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        glass = self.glass_rect()
        left = glass.left() + self.padding
        width = glass.width() - 2 * self.padding - 28
        caption = QFont(self.font())
        caption.setPixelSize(10)
        caption.setWeight(QFont.Bold)
        caption.setLetterSpacing(QFont.AbsoluteSpacing, 0.4)
        painter.setFont(caption)
        self.paint_icon(painter, QRectF(left, glass.top() + 16, 11, 12))
        painter.setPen(self.accent)
        label = getattr(self, "label", "AGORA")
        painter.drawText(QRectF(left + 17, glass.top() + 14, width, 16), Qt.AlignLeft | Qt.AlignVCenter, label)
        label_width = painter.fontMetrics().horizontalAdvance(label) + 17
        painter.setPen(self.secondary)
        painter.drawText(QRectF(left + label_width + 4, glass.top() + 14, 8, 16), Qt.AlignCenter, "·")
        label_width += 8
        time_font = QFont(self.font())
        time_font.setPixelSize(11)
        time_font.setWeight(QFont.DemiBold)
        painter.setFont(time_font)
        painter.setPen(self.secondary)
        when = QRectF(left + label_width + 8, glass.top() + 14, 80, 16)
        if self.entry["time"]:
            paint_status_number(painter, when, self.entry["time"])
        else:
            painter.drawText(when, Qt.AlignLeft | Qt.AlignVCenter, "Dia todo")
        title = QFont(self.font())
        title.setPixelSize(15)
        title.setWeight(QFont.DemiBold)
        painter.setFont(title)
        painter.setPen(self.ink)
        text = painter.fontMetrics().elidedText(self.entry["title"], Qt.ElideRight, max(0, int(width)))
        painter.drawText(QRectF(left, glass.top() + 32, width, 24), Qt.AlignLeft | Qt.AlignVCenter, text)
        detail = QFont(self.font())
        detail.setPixelSize(12)
        detail.setWeight(QFont.Medium)
        painter.setFont(detail)
        painter.setPen(self.secondary)
        date = QDate.fromString(self.entry["date"], Qt.ISODate)
        painter.drawText(QRectF(left, glass.top() + 57, width + 28, 18), Qt.AlignLeft | Qt.AlignVCenter,
                         self.locale.toString(date, "dddd, d 'de' MMMM").capitalize())
        action_font = QFont(self.font())
        action_font.setPixelSize(12)
        action_font.setWeight(QFont.DemiBold)
        painter.setFont(action_font)
        for key, rect in self.action_rects().items():
            painter.setPen(Qt.NoPen)
            painter.setBrush(self.highlight if key == self.hover_action else self.neutral)
            painter.drawRoundedRect(rect, 9, 9)
            painter.setPen(self.ink)
            painter.drawText(rect, Qt.AlignCenter, "Concluir" if key == "done" else "Adiar 10 min")
        close = self.close_rect()
        if self.close_hover:
            painter.setPen(Qt.NoPen)
            painter.setBrush(self.highlight)
            painter.drawEllipse(close)
        painter.setPen(QPen(self.secondary, 1.4, Qt.SolidLine, Qt.RoundCap))
        center, size = close.center(), 3.8
        painter.drawLine(center + QPointF(-size, -size), center + QPointF(size, size))
        painter.drawLine(center + QPointF(-size, size), center + QPointF(size, -size))

    def action_at(self, point):
        return next((key for key, rect in self.action_rects().items() if rect.contains(point)), None)

    def mouseMoveEvent(self, event):
        hover = self.close_rect().contains(event.position())
        action = self.action_at(event.position())
        if (hover, action) != (self.close_hover, self.hover_action):
            self.close_hover, self.hover_action = hover, action
            self.update()

    def enterEvent(self, event):
        self.dismiss_timer.stop()  # lendo: não some por baixo do cursor
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.close_hover = False
        self.hover_action = None
        self.update()
        if self.isVisible() and not self.closing:
            self.dismiss_timer.start(5000)
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return super().mousePressEvent(event)
        entry = self.entry
        action = self.action_at(event.position())
        self.dismiss_timer.stop()
        self.close()
        if entry is None or self.close_rect().contains(event.position()):
            return
        if action == "done":
            self.bar.agenda.complete(entry["id"], entry["date"])
        elif action == "snooze":
            when = QDateTime.currentDateTime().addSecs(self.snooze_secs)
            self.bar.agenda.snooze(entry["id"], QDateTime(when.date(), QTime(when.time().hour(), when.time().minute())))
            log(f"aviso de compromisso das {entry['time']} adiado para {when.toString('HH:mm')}")
        else:
            self.bar.calendar.open_on(QDate.fromString(entry["date"], Qt.ISODate), self.bar.clock, entry["id"])

    def hideEvent(self, event):
        self.dismiss_timer.stop()
        super().hideEvent(event)


class NotesField(QWidget):
    def __init__(self, popup, editor, *, radius):
        super().__init__(popup)
        self.popup = popup
        self.editor = editor
        self.radius = radius
        self.focus = 0.0
        self.motion = QVariantAnimation(self)
        self.motion.setDuration(150)
        self.motion.setEasingCurve(QEasingCurve.OutCubic)
        self.motion.valueChanged.connect(self.set_focus_progress)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*((2, 1, 8, 1) if isinstance(editor, (QLineEdit, QAbstractSpinBox))
                                    else (10, 7, 10, 7)))
        layout.addWidget(editor)
        editor.installEventFilter(self)
        self.setFocusProxy(editor)

    def eventFilter(self, watched, event):
        if watched is self.editor and event.type() in (QEvent.FocusIn, QEvent.FocusOut):
            value = float(event.type() == QEvent.FocusIn)
            self.motion.stop()
            if self.isVisible() and popup_animations_enabled():
                with QSignalBlocker(self.motion):
                    self.motion.setStartValue(self.focus)
                    self.motion.setEndValue(value)
                self.motion.start()
            else:
                self.set_focus_progress(value)
        return super().eventFilter(watched, event)

    def set_focus_progress(self, focus):
        self.focus = focus
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        fill = QColor(self.popup.ink)
        fill.setAlpha(15 if self.underMouse() else 12)
        painter.setBrush(fill)
        painter.setPen(QPen(self.popup.rim, 1))
        painter.drawRoundedRect(rect, self.radius, self.radius)
        if self.focus:
            light = surface_uses_dark_ink(self.popup.surface)
            focused = QColor(CONTROL_ACCENT)
            focused.setAlpha(round(210 * self.focus))
            halo = QColor(focused)
            halo.setAlpha(round((55 if light else 46) * self.focus))
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(halo, 3))
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), self.radius - 1, self.radius - 1)
            painter.setPen(QPen(focused, 1))
            painter.drawRoundedRect(rect, self.radius, self.radius)


class NotesPopup(ControlGlassPopup):
    """Bloco de notas rápido: pendências do dia e anotações livres, salvos sozinhos."""
    panel_width = 354
    max_height = 490
    opening_scale = 0.95

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Notas — Pingo Desk")
        self.locale = QLocale("pt_BR")
        self.task_animations = {}
        self.removing = set()
        self.next_task_key = 0
        title = QLabel("Notas")
        title.setObjectName("notesTitle")
        self.date = QLabel()
        self.date.setObjectName("notesCaption")
        self.tasks_caption = QLabel()
        self.tasks_caption.setObjectName("notesSection")
        self.clear_done = QPushButton("Limpar concluídas")
        self.clear_done.setObjectName("notesLink")
        self.clear_done.setCursor(Qt.PointingHandCursor)
        self.clear_done.clicked.connect(self.remove_done)
        self.new_task = QLineEdit()
        self.new_task.setPlaceholderText("Nova pendência")
        self.new_task.setAccessibleName("Nova pendência")
        self.new_task.setMaxLength(200)
        self.new_task.setFixedHeight(34)
        self.new_task.addAction(self.add_icon(), QLineEdit.LeadingPosition).triggered.connect(lambda: self.new_task.setFocus())
        self.new_task.returnPressed.connect(self.add_task)
        self.tasks = QTreeWidget()
        self.tasks.setHeaderHidden(True)
        self.tasks.setRootIsDecorated(False)
        self.tasks.setIndentation(0)
        self.tasks.setMouseTracking(True)
        self.tasks.setSelectionMode(QAbstractItemView.NoSelection)
        self.tasks.setFocusPolicy(Qt.NoFocus)
        self.tasks.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.tasks.setAccessibleName("Pendências")
        self.tasks.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.tasks.setMinimumHeight(0)
        self.tasks.setItemDelegate(NotesTaskDelegate(self))
        self.tasks.viewport().installEventFilter(self)
        self.notes_caption = QLabel("Anotações")
        self.notes_caption.setObjectName("notesSection")
        from PySide6.QtWidgets import QPlainTextEdit
        self.notes = QPlainTextEdit()
        self.notes.setPlaceholderText("Escreva algo para lembrar depois…")
        self.notes.setAccessibleName("Anotações")
        self.notes.setMinimumHeight(85)
        self.notes.setFrameShape(QPlainTextEdit.NoFrame)
        self.notes.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.notes.document().setDocumentMargin(4)
        self.notes.textChanged.connect(self.schedule_save)
        header = QVBoxLayout()
        header.setSpacing(0)
        header.addWidget(title)
        header.addWidget(self.date)
        top = QHBoxLayout()
        top.addLayout(header, 1)
        top.addWidget(self.clear_done, 0, Qt.AlignTop)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 14, 22, 25)
        layout.setSpacing(7)
        layout.addLayout(top)
        layout.addSpacing(3)
        layout.addWidget(self.tasks_caption)
        layout.addWidget(NotesField(self, self.new_task, radius=10))
        layout.addWidget(self.tasks)
        layout.addWidget(self.notes_caption)
        layout.addWidget(NotesField(self, self.notes, radius=12), 1)
        self.save_timer = QTimer(self, singleShot=True, interval=500, timeout=self.save)
        self.save_failed = False
        self.load()
        self.apply_surface(parent.effective_surface())

    # ---- dados ------------------------------------------------------------
    def load(self):
        data = read_notes()
        with QSignalBlocker(self.notes):
            self.notes.setPlainText(str(data.get("notes", "")))
        for task in data.get("tasks", []):
            if isinstance(task, dict) and str(task.get("text", "")).strip():
                self.append_task(str(task["text"]), bool(task.get("done")))
        self.refresh_caption()

    def save(self):
        self.save_timer.stop()
        data = {
            "tasks": [{"text": item.text(0), "done": bool(item.data(0, Qt.UserRole))}
                      for item in self.active_tasks()],
            "notes": self.notes.toPlainText(),
        }
        try:
            if DATA_WRITES_LOCKED:
                return
            NOTES_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        except OSError as error:
            self.save_failed = True
            log(f"não foi possível salvar as notas: {error}")
        else:
            self.save_failed = False

    def schedule_save(self):
        self.save_timer.start()

    # ---- pendências -------------------------------------------------------
    def append_task(self, text, done=False):
        item = QTreeWidgetItem(self.tasks, [text])
        item.setData(0, Qt.UserRole, done)
        item.setData(0, Qt.UserRole + 1, self.next_task_key)
        self.next_task_key += 1
        item.setToolTip(0, text)
        return item

    def add_task(self):
        text = self.new_task.text().strip()
        if not text:
            return
        item = self.append_task(text)
        self.animate_task(item, "enter")
        self.new_task.clear()
        self.changed()
        self.tasks.scrollToItem(item)

    def active_tasks(self):
        for index in range(self.tasks.topLevelItemCount()):
            item = self.tasks.topLevelItem(index)
            if item.data(0, Qt.UserRole + 1) not in self.removing:
                yield item

    def remove_done(self):
        for item in list(self.active_tasks()):
            if item.data(0, Qt.UserRole):
                self.remove_task(item)
        self.changed()

    def remove_task(self, item):
        key = item.data(0, Qt.UserRole + 1)
        if key not in self.removing:
            self.removing.add(key)
            self.animate_task(item, "remove")

    def animate_task(self, item, kind):
        key = item.data(0, Qt.UserRole + 1)
        previous = self.task_animations.pop(key, None)
        if previous is not None:
            previous[1].stop()
            previous[1].deleteLater()
        if not self.isVisible() or not popup_animations_enabled():
            if kind == "remove":
                self.finish_removal(item)
            return
        animation = QVariantAnimation(self)
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)
        animation.setDuration(175 if kind == "remove" else 205)
        animation.setEasingCurve(QEasingCurve.OutCubic)
        animation.valueChanged.connect(lambda _value: self.tasks.viewport().update())
        self.task_animations[key] = kind, animation
        animation.finished.connect(lambda: self.finish_task_animation(item, kind))
        animation.start()

    def finish_task_animation(self, item, kind):
        key = item.data(0, Qt.UserRole + 1)
        _, animation = self.task_animations.pop(key)
        animation.deleteLater()
        if kind == "remove":
            self.finish_removal(item)
            self.resize_task_list()
        self.tasks.viewport().update()

    def finish_removal(self, item):
        self.removing.discard(item.data(0, Qt.UserRole + 1))
        self.tasks.takeTopLevelItem(self.tasks.indexOfTopLevelItem(item))

    def changed(self):
        self.refresh_caption()
        self.schedule_save()

    def refresh_caption(self):
        tasks = list(self.active_tasks())
        done = sum(bool(item.data(0, Qt.UserRole)) for item in tasks)
        pending = len(tasks) - done
        self.tasks_caption.setText("Pendências" + (f" · {pending}" if pending else ""))
        self.clear_done.setVisible(done > 0)
        self.bar.notes_button.set_pending(pending)
        self.resize_task_list()

    def resize_task_list(self):
        count = self.tasks.topLevelItemCount()
        self.tasks.setVisible(bool(count))
        self.tasks.setMaximumHeight(min(count, 4) * 34)
        self.resize_to_content()

    @staticmethod
    def add_icon():
        pixmap = QPixmap(32, 32)
        pixmap.setDevicePixelRatio(2)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(CONTROL_ACCENT, 1.5, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(QPointF(4, 8), QPointF(12, 8))
        painter.drawLine(QPointF(8, 4), QPointF(8, 12))
        painter.end()
        return QIcon(pixmap)

    def eventFilter(self, watched, event):
        if watched is self.tasks.viewport() and event.type() == QEvent.MouseButtonRelease:
            item = self.tasks.itemAt(event.position().toPoint())
            if (item is not None and event.button() == Qt.LeftButton
                    and item.data(0, Qt.UserRole + 1) not in self.removing):
                rect = QRectF(self.tasks.visualItemRect(item))
                pos = event.position()
                if NotesTaskDelegate.remove_rect(rect).contains(pos):
                    self.remove_task(item)
                else:
                    item.setData(0, Qt.UserRole, not item.data(0, Qt.UserRole))
                    self.animate_task(item, "toggle")
                self.changed()
                return True
        return super().eventFilter(watched, event)

    # ---- aparência e abertura ---------------------------------------------
    def apply_surface(self, surface):
        super().apply_surface(surface)
        light = surface_uses_dark_ink(surface)
        ink = self.ink.name()
        caption = self.secondary.name()
        self.setStyleSheet(f"""
            QLabel, QTreeWidget, QPushButton {{ color: {ink}; font-size: 12px; }}
            QLabel#notesTitle {{ font-size: 17px; font-weight: 600; }}
            QLabel#notesCaption {{ color: {caption}; font-size: 12px; }}
            QLabel#notesSection {{ color: {caption}; font-size: 12px; font-weight: 600; }}
            QPushButton#notesLink {{ background: transparent; border: 1px solid transparent;
                                    border-radius: 10px; padding: 5px 8px; font-size: 11px; }}
            QPushButton#notesLink:hover {{ background: {self.highlight.name(QColor.HexArgb)}; }}
            QPushButton#notesLink:focus {{ border-color: {CONTROL_ACCENT.name()}; }}
            QLineEdit, QPlainTextEdit {{ background: transparent; border: 0; color: {ink};
                selection-color: white; selection-background-color: {CONTROL_ACCENT.name()}; font-size: 13px; }}
            QTreeWidget {{ background: transparent; border: 0; outline: 0; }}
            {panel_scrollbar_style(light)}
        """)
        palette = self.palette()
        placeholder = QColor(self.secondary)
        placeholder.setAlpha(168)
        palette.setColor(QPalette.PlaceholderText, placeholder)
        for widget in (self.new_task, self.notes):
            widget.setPalette(palette)

    def desired_height(self):
        count = self.tasks.topLevelItemCount()
        return min(self.max_height, 296 + min(count, 4) * 34)

    def toggle(self, anchor_widget):
        if self.isVisible() and not self.closing:
            self.close()
            return
        today = QDateTime.currentDateTime().date()
        self.date.setText(self.locale.toString(today, "dddd, d 'de' MMMM").capitalize())
        self.bar.apply_popup_surface(self)
        right = anchor_widget.mapToGlobal(QPoint(anchor_widget.width(), 0)).x()
        self.open_at(right)
        self.new_task.setFocus()

    def editor_position(self):
        cursor = self.notes.textCursor()
        return (self.new_task.text(), cursor.position(), cursor.anchor(),
                self.notes.verticalScrollBar().value(), self.tasks.verticalScrollBar().value())

    def restore_editor_position(self, position):
        draft, cursor_pos, anchor, notes_scroll, tasks_scroll = position
        self.new_task.setText(draft)
        cursor = self.notes.textCursor()
        end = self.notes.document().characterCount() - 1
        cursor.setPosition(min(anchor, end))
        cursor.setPosition(min(cursor_pos, end), cursor.MoveMode.KeepAnchor)
        self.notes.setTextCursor(cursor)
        self.notes.verticalScrollBar().setValue(notes_scroll)
        self.tasks.verticalScrollBar().setValue(tasks_scroll)

    def hideEvent(self, event):
        if self.save_timer.isActive() or self.save_failed:
            self.save()
        super().hideEvent(event)
        # Preserve undo/redo and unsaved changes for the entire session.
        document = self.notes.document()
        parent = self.parentWidget()
        if (parent.notes is self and not self.save_failed
                and not document.isUndoAvailable() and not document.isRedoAvailable()):
            parent.notes_editor_position = self.editor_position()
            parent.notes = None
            self.deleteLater()


DOWNLOAD_QUALITIES = [("best", "Melhor"), ("1080", "1080p"), ("720", "720p"),
                      ("480", "480p"), ("audio", "Só áudio")]
DOWNLOAD_SITES = "Redes sociais e YouTube"


def download_folder(cfg) -> Path:
    custom = str(cfg.get("download_folder") or "").strip()
    return Path(custom) if custom else known_folder("Downloads")


def looks_like_video_link(text: str) -> bool:
    text = text.strip()
    return bool(re.fullmatch(r"https?://\S+", text)) and len(text) < 2048


class DownloadManager(QObject):
    """Fila de downloads de vídeo. Cada download roda em outro processo
    (video_download.py), para o yt-dlp não ocupar a memória do dock em repouso."""

    changed = Signal()
    finished = Signal(dict)
    kept_jobs = 5

    def __init__(self, bar):
        super().__init__(bar)
        self.bar = bar
        self.jobs = []
        self.next_id = 1
        self.process = None
        self.current = None
        self.buffer = b""
        self.unseen = False
        QApplication.instance().aboutToQuit.connect(self.stop_all)

    # ---- fila ---------------------------------------------------------------
    def add(self, url):
        job = {"id": self.next_id, "url": url.strip(), "title": "", "state": "queued",
               "percent": None, "speed": None, "eta": None, "path": "", "message": ""}
        self.next_id += 1
        self.jobs.insert(0, job)
        finished = [item for item in self.jobs if item["state"] in ("done", "error", "canceled")]
        for old in finished[max(0, self.kept_jobs - (len(self.jobs) - len(finished))):]:
            self.jobs.remove(old)
        self.start_next()
        self.changed.emit()
        return job

    def cancel(self, job):
        if job["state"] == "queued":
            job["state"], job["message"] = "canceled", "Cancelado"
        elif job is self.current and self.process is not None:
            job["state"], job["message"] = "canceled", "Cancelado"
            self.process.kill()
        self.changed.emit()

    def dismiss(self, job):
        if job["state"] in ("done", "error", "canceled") and job in self.jobs:
            self.jobs.remove(job)
            self.changed.emit()

    def prune_missing(self):
        """Tira da lista os vídeos concluídos cujo arquivo foi apagado ou movido."""
        missing = [job for job in self.jobs if job["state"] == "done" and job["path"]
                   and not Path(job["path"]).exists()]
        for job in missing:
            self.jobs.remove(job)
        if missing:
            self.changed.emit()

    def running(self):
        return self.current is not None

    def overall_progress(self):
        if self.current is None:
            return None
        percent = self.current["percent"]
        return (percent or 0) / 100

    def mark_seen(self):
        if self.unseen:
            self.unseen = False
            self.changed.emit()

    def command(self, job):
        cfg = self.bar.group.cfg if self.bar.group is not None else DEFAULT_CONFIG
        folder = str(download_folder(cfg))
        quality = str(cfg.get("download_quality") or "best")
        if FROZEN:
            return sys.executable, ["--video-download", job["url"], folder, quality]
        return sys.executable, [str(APP_DIR / "video_download.py"), job["url"], folder, quality]

    def start_next(self):
        if self.current is not None:
            return
        job = next((item for item in reversed(self.jobs) if item["state"] == "queued"), None)
        if job is None:
            return
        self.current = job
        job["state"] = "running"
        self.buffer = b""
        process = self.process = QProcess(self)
        process.setProcessChannelMode(QProcess.SeparateChannels)
        process.readyReadStandardOutput.connect(self.read_output)
        process.finished.connect(self.process_finished)
        process.errorOccurred.connect(self.process_error)
        program, arguments = self.command(job)
        process.start(program, arguments)

    # ---- comunicação com o processo -------------------------------------------
    def read_output(self):
        if self.process is None:
            return
        self.buffer += bytes(self.process.readAllStandardOutput())
        *lines, self.buffer = self.buffer.split(b"\n")
        for line in lines:
            try:
                message = json.loads(line.decode("utf-8", "replace"))
            except ValueError:
                continue
            self.handle(message)
        self.changed.emit()

    def handle(self, message):
        job = self.current
        if job is None or job["state"] == "canceled":
            return
        event = message.get("event")
        if event == "title":
            job["title"] = str(message.get("title") or "")
        elif event == "progress":
            job["percent"] = message.get("percent")
            job["speed"] = message.get("speed")
            job["eta"] = message.get("eta")
        elif event == "done":
            job["state"], job["path"], job["percent"] = "done", str(message.get("path") or ""), 100
        elif event == "error":
            job["state"], job["message"] = "error", str(message.get("message") or "O download falhou.")

    def process_error(self, error):
        if error == QProcess.FailedToStart:
            self.process_finished(-1, QProcess.CrashExit)

    def process_finished(self, _code=0, _status=None):
        if self.process is None:
            return
        self.read_output()
        job, process = self.current, self.process
        self.current = self.process = None
        process.deleteLater()
        if job is not None:
            if job["state"] == "running":
                job["state"], job["message"] = "error", "O download foi interrompido."
            if job["state"] == "done":
                self.unseen = True
                log(f"vídeo baixado: {job['path']}")
            elif job["state"] == "error":
                log(f"download de vídeo falhou ({job['url']}): {job['message']}")
            self.finished.emit(job)
        self.start_next()
        self.changed.emit()
        if self.current is None:
            schedule_trim(1500)

    def stop_all(self):
        if self.process is not None:
            self.process.kill()
            self.process.waitForFinished(1000)


def format_bytes_rate(speed):
    if not speed:
        return ""
    for unit, size in (("MB/s", 1024 ** 2), ("KB/s", 1024)):
        if speed >= size:
            return f"{speed / size:.1f} {unit}".replace(".", ",")
    return f"{speed:.0f} B/s"


class DownloadJobRow(QWidget):
    """Um download na lista: título, situação, barra de progresso e ação."""
    row_height = 54

    def __init__(self, popup, job):
        super().__init__(popup)
        self.popup = popup
        self.job = job
        self.setFixedHeight(self.row_height)
        self.setMouseTracking(True)
        self.hover_action = False

    def action_rect(self):
        return QRectF(self.width() - 30, (self.height() - 24) / 2, 24, 24)

    def action_kind(self):
        state = self.job["state"]
        if state in ("queued", "running"):
            return "cancel"
        if state == "done" and self.job["path"]:
            return "folder"
        return "dismiss"

    def detail(self):
        job = self.job
        state = job["state"]
        if state == "queued":
            return "Na fila"
        if state == "running":
            if job["percent"] is None:
                return "Preparando…"
            parts = [f"{job['percent']:.0f}%"]
            if rate := format_bytes_rate(job["speed"]):
                parts.append(rate)
            if job["eta"]:
                eta = int(job["eta"])
                parts.append(f"{eta // 60} min restantes" if eta >= 90 else f"{eta} s restantes")
            return " · ".join(parts)
        if state == "done":
            return "Concluído · " + (Path(job["path"]).name if job["path"] else "")
        return job["message"] or "Falhou"

    def mouseMoveEvent(self, event):
        hover = self.action_rect().contains(event.position())
        if hover != self.hover_action:
            self.hover_action = hover
            self.setCursor(Qt.PointingHandCursor if hover or self.job["state"] == "done" else Qt.ArrowCursor)
            self.update()

    def leaveEvent(self, event):
        self.hover_action = False
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        kind = self.action_kind()
        if self.action_rect().contains(event.position()):
            if kind == "cancel":
                self.popup.manager.cancel(self.job)
            elif kind == "folder":
                self.popup.reveal(self.job["path"])
            else:
                self.popup.manager.dismiss(self.job)
        elif self.job["state"] == "done" and self.job["path"]:
            self.popup.open_file(self.job["path"])

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        popup = self.popup
        rect = QRectF(self.rect()).adjusted(0.5, 3.5, -0.5, -3.5)
        fill = QColor(popup.ink)
        fill.setAlpha(15 if self.underMouse() else 11)
        painter.setPen(QPen(popup.rim, 1))
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, 11, 11)
        job, state = self.job, self.job["state"]
        text_right = rect.right() - 40
        title_font = QFont(self.font())
        title_font.setPixelSize(12)
        title_font.setWeight(QFont.DemiBold)
        painter.setFont(title_font)
        painter.setPen(popup.ink)
        title = job["title"] or job["url"]
        title = QFontMetrics(title_font).elidedText(title, Qt.ElideRight, round(text_right - rect.left() - 12))
        painter.drawText(QRectF(rect.left() + 12, rect.top() + 6, text_right - rect.left() - 12, 18),
                         Qt.AlignLeft | Qt.AlignVCenter, title)
        detail_font = QFont(self.font())
        detail_font.setPixelSize(11)
        painter.setFont(detail_font)
        error = state == "error"
        detail_ink = QColor("#a82731" if surface_uses_dark_ink(popup.surface) else "#ff918b") if error else popup.secondary
        painter.setPen(detail_ink)
        detail = QFontMetrics(detail_font).elidedText(self.detail(), Qt.ElideRight, round(text_right - rect.left() - 12))
        painter.drawText(QRectF(rect.left() + 12, rect.top() + 23, text_right - rect.left() - 12, 16),
                         Qt.AlignLeft | Qt.AlignVCenter, detail)
        if state == "running":
            track = QRectF(rect.left() + 12, rect.bottom() - 8, text_right - rect.left() - 12, 3)
            painter.setPen(Qt.NoPen)
            painter.setBrush(popup.neutral)
            painter.drawRoundedRect(track, 1.5, 1.5)
            fraction = (job["percent"] or 0) / 100
            if fraction > 0:
                painter.setBrush(CONTROL_ACCENT)
                painter.drawRoundedRect(QRectF(track.left(), track.top(), max(3, track.width() * fraction), 3), 1.5, 1.5)
        # ação à direita
        action = self.action_rect()
        if self.hover_action:
            painter.setPen(Qt.NoPen)
            painter.setBrush(popup.highlight)
            painter.drawEllipse(action)
        ink = QColor(popup.ink if self.hover_action else popup.secondary)
        painter.setPen(QPen(ink, 1.3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.setBrush(Qt.NoBrush)
        center = action.center()
        kind = self.action_kind()
        if kind in ("cancel", "dismiss"):
            for dx, dy in ((-3.6, -3.6), (-3.6, 3.6)):
                painter.drawLine(center + QPointF(dx, dy), center - QPointF(dx, dy))
        else:
            folder = QPainterPath(center + QPointF(-6, -3.6))
            folder.lineTo(center + QPointF(-2.2, -3.6))
            folder.lineTo(center + QPointF(-0.8, -2.1))
            folder.lineTo(center + QPointF(6, -2.1))
            folder.lineTo(center + QPointF(6, 4.6))
            folder.lineTo(center + QPointF(-6, 4.6))
            folder.closeSubpath()
            painter.drawPath(folder)


class DownloadsPopup(ControlGlassPopup):
    """Baixar vídeos: cola o link, escolhe Baixar e acompanha a fila."""
    panel_width = 354
    max_height = 520
    opening_scale = 0.95

    def __init__(self, bar):
        super().__init__(bar)
        self.setWindowTitle("Baixar vídeos — Pingo Desk")
        self.manager = bar.downloads
        self.rows = []
        title = QLabel("Baixar vídeos")
        title.setObjectName("downloadsTitle")
        caption = QLabel(DOWNLOAD_SITES)
        caption.setObjectName("downloadsCaption")
        self.link = QLineEdit()
        self.link.setPlaceholderText("Cole o link do vídeo")
        self.link.setAccessibleName("Link do vídeo")
        self.link.setClearButtonEnabled(True)
        self.link.setTextMargins(8, 0, 0, 0)
        self.link.setFixedHeight(34)
        self.link.textChanged.connect(self.refresh_button)
        self.link.returnPressed.connect(self.start)
        self.download = QPushButton("Baixar")
        self.download.setObjectName("downloadsStart")
        self.download.setCursor(Qt.PointingHandCursor)
        self.download.setFixedHeight(34)
        self.download.clicked.connect(self.start)
        self.hint = QLabel()
        self.hint.setObjectName("downloadsHint")
        self.hint.setWordWrap(True)
        self.list_area = QWidget()
        self.list_layout = QVBoxLayout(self.list_area)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(2)
        self.empty = QLabel("Os vídeos baixados aparecem aqui.")
        self.empty.setObjectName("downloadsCaption")
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setFixedHeight(46)
        self.destination = QLabel()
        self.destination.setObjectName("downloadsCaption")
        settings = QPushButton("Alterar")
        settings.setObjectName("downloadsLink")
        settings.setCursor(Qt.PointingHandCursor)
        settings.clicked.connect(self.open_settings)
        header = QVBoxLayout()
        header.setSpacing(0)
        header.addWidget(title)
        header.addWidget(caption)
        entry = QHBoxLayout()
        entry.setSpacing(8)
        entry.addWidget(NotesField(self, self.link, radius=10), 1)
        entry.addWidget(self.download)
        footer = QHBoxLayout()
        footer.addWidget(self.destination, 1)
        footer.addWidget(settings)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 14, 22, 25)
        layout.setSpacing(8)
        layout.addLayout(header)
        layout.addSpacing(4)
        layout.addLayout(entry)
        layout.addWidget(self.hint)
        layout.addWidget(self.empty)
        layout.addWidget(self.list_area)
        layout.addStretch(1)
        layout.addLayout(footer)
        self.manager.changed.connect(self.refresh_jobs)
        self.apply_surface(bar.effective_surface())
        self.refresh_button()
        self.refresh_jobs()

    def apply_surface(self, surface):
        super().apply_surface(surface)
        light = surface_uses_dark_ink(surface)
        ink, caption = self.ink.name(), self.secondary.name()
        self.setStyleSheet(f"""
            QLabel, QPushButton {{ color: {ink}; font-size: 12px; }}
            QLabel#downloadsTitle {{ font-size: 17px; font-weight: 600; }}
            QLabel#downloadsCaption {{ color: {caption}; font-size: 12px; }}
            QLabel#downloadsHint {{ color: {"#a82731" if light else "#ff918b"}; font-size: 11px; }}
            QPushButton#downloadsLink {{ background: transparent; border: 1px solid transparent;
                                        border-radius: 10px; padding: 5px 8px; font-size: 11px; }}
            QPushButton#downloadsLink:hover {{ background: {self.highlight.name(QColor.HexArgb)}; }}
            QPushButton#downloadsStart {{ background: {CONTROL_ACCENT.name()}; border: 0; border-radius: 10px;
                color: white; font-size: 12px; font-weight: 600; padding: 0 16px; }}
            QPushButton#downloadsStart:hover {{ background: {CONTROL_ACCENT.lighter(112).name()}; }}
            QPushButton#downloadsStart:disabled {{ background: {self.neutral.name(QColor.HexArgb)};
                color: {caption}; }}
            QLineEdit {{ background: transparent; border: 0; color: {ink};
                selection-color: white; selection-background-color: {CONTROL_ACCENT.name()}; font-size: 13px; }}
        """)
        palette = self.link.palette()
        placeholder = QColor(self.secondary)
        placeholder.setAlpha(168)
        palette.setColor(QPalette.PlaceholderText, placeholder)
        self.link.setPalette(palette)
        for row in self.rows:
            row.update()

    # ---- ações ------------------------------------------------------------------
    def refresh_button(self):
        text = self.link.text().strip()
        self.download.setEnabled(bool(text))
        if self.hint.text() and (not text or looks_like_video_link(text)):
            self.hint.clear()
            self.hint.hide()
            self.resize_to_content()

    def start(self):
        text = self.link.text().strip()
        if not text:
            return
        if not looks_like_video_link(text):
            self.hint.setText("Cole o endereço completo do vídeo, começando com https://")
            self.hint.show()
            self.resize_to_content()
            return
        self.manager.add(text)
        self.link.clear()
        self.link.setFocus()

    def open_settings(self):
        self.close()
        if self.bar.group is not None:
            self.bar.group.show_settings("downloads")

    def reveal(self, path):
        target = Path(path)
        if target.exists():
            # O Explorador só entende /select com o caminho entre aspas depois da vírgula;
            # passar como lista faria o Python pôr aspas no argumento inteiro.
            subprocess.Popen(f'explorer.exe /select,"{target.resolve()}"')
        else:
            os.startfile(str(target.parent if target.parent.exists() else download_folder(self.cfg())))
        self.close()

    def open_file(self, path):
        if Path(path).exists():
            os.startfile(path)
            self.close()

    def cfg(self):
        return self.bar.group.cfg if self.bar.group is not None else DEFAULT_CONFIG

    def refresh_destination(self):
        cfg = self.cfg()
        folder = download_folder(cfg)
        quality = dict(DOWNLOAD_QUALITIES).get(str(cfg.get("download_quality") or "best"), "Melhor")
        quality = "melhor qualidade" if quality == "Melhor" else quality
        self.destination.setText(f"Salvando em {folder.name or folder} · {quality}")
        self.destination.setToolTip(str(folder))

    def refresh_jobs(self):
        jobs = self.manager.jobs
        ids = [job["id"] for job in jobs]
        if [row.job["id"] for row in self.rows] != ids:
            for row in self.rows:
                row.deleteLater()
            self.rows = [DownloadJobRow(self, job) for job in jobs[:4]]
            for row in self.rows:
                self.list_layout.addWidget(row)
        for row in self.rows:
            row.update()
        self.empty.setVisible(not jobs)
        self.list_area.setVisible(bool(jobs))
        self.resize_to_content()

    def desired_height(self):
        rows = min(len(self.manager.jobs), 4)
        hint = 22 if self.hint.isVisible() else 0
        return 196 + hint + (rows * DownloadJobRow.row_height if rows else 46)

    def toggle(self, anchor_widget):
        if self.isVisible() and not self.closing:
            self.close()
            return
        clip = QGuiApplication.clipboard().text().strip()
        if not self.link.text() and looks_like_video_link(clip):
            self.link.setText(clip)
            self.link.selectAll()
        self.refresh_destination()
        self.manager.prune_missing()
        self.bar.apply_popup_surface(self)
        right = anchor_widget.mapToGlobal(QPoint(anchor_widget.width(), 0)).x()
        self.open_at(right)
        self.link.setFocus()
        self.manager.mark_seen()

    def hideEvent(self, event):
        super().hideEvent(event)
        # O painel é recriado no próximo clique; a fila continua no gerenciador.
        if self.bar.downloads_popup is self and not self.link.text():
            self.bar.downloads_popup = None
            self.deleteLater()


class BluetoothScanBar(QWidget):
    """Faixa fina que corre enquanto o Windows procura dispositivos."""

    def __init__(self, popup):
        super().__init__(popup)
        self.popup = popup
        self.setFixedHeight(3)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        track = QRectF(self.rect())
        painter.setPen(Qt.NoPen)
        painter.setBrush(self.popup.neutral)
        painter.drawRoundedRect(track, 1.5, 1.5)
        phase = self.popup.activity / 360.0
        width = track.width() * 0.32
        left = -width + (track.width() + width) * phase
        segment = QRectF(left, 0, width, track.height()).intersected(track)
        painter.setBrush(CONTROL_ACCENT)
        painter.drawRoundedRect(segment, 1.5, 1.5)


class BluetoothPopup(ControlGlassPopup):
    max_height = 500
    message_time = 5000

    def __init__(self, bar):
        super().__init__(bar)
        self.setWindowTitle("Dispositivos Bluetooth — Pingo Desk")
        self.setAccessibleName("Dispositivos Bluetooth")
        self.entering = set()
        self.rows = {}
        self.rows_scanning = False
        self.failed = set()
        self.row_progress = 1.0
        self.activity = 0.0
        self.last_activation = 0.0
        self.activity_motion = QVariantAnimation(self)
        self.activity_motion.setStartValue(0.0)
        self.activity_motion.setEndValue(360.0)
        self.activity_motion.setDuration(1100)
        self.activity_motion.setLoopCount(-1)
        self.activity_motion.valueChanged.connect(self.repaint_activity)
        self.row_motion = QVariantAnimation(self)
        self.row_motion.setStartValue(0.0)
        self.row_motion.setEndValue(1.0)
        self.row_motion.setDuration(205)
        self.row_motion.setEasingCurve(QEasingCurve.OutCubic)
        self.row_motion.valueChanged.connect(self.repaint_rows)
        self.row_motion.finished.connect(self.entering.clear)
        self.message_timer = QTimer(self, singleShot=True, interval=self.message_time)
        self.message_timer.timeout.connect(lambda: self.display())
        self.message = ("", "info")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 16, 22, 22)
        layout.setSpacing(6)
        header = QHBoxLayout()
        header.setSpacing(6)
        heading = QVBoxLayout()
        heading.setSpacing(0)
        title = QLabel("Bluetooth")
        title.setObjectName("bluetoothTitle")
        self.caption = QLabel()
        self.caption.setObjectName("bluetoothCaption")
        heading.addWidget(title)
        heading.addWidget(self.caption)
        header.addLayout(heading, 1)
        self.refresh = BluetoothActivityButton(self)
        self.refresh.setCursor(Qt.PointingHandCursor)
        self.refresh.clicked.connect(self.scan)
        header.addWidget(self.refresh)
        self.radio = BluetoothSwitch(self)
        self.radio.setCursor(Qt.PointingHandCursor)
        self.radio.clicked.connect(self.toggle_radio)
        header.addWidget(self.radio)
        layout.addLayout(header)
        self.scan_bar = BluetoothScanBar(self)
        layout.addWidget(self.scan_bar)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setObjectName("bluetoothStatus")
        layout.addWidget(self.status)

        # Estado vazio (desligado, indisponível, nada por perto): explica e oferece o próximo passo.
        self.placeholder = QWidget()
        empty = QVBoxLayout(self.placeholder)
        empty.setContentsMargins(8, 14, 8, 10)
        empty.setSpacing(6)
        self.empty_glyph = QLabel("\ue702")
        self.empty_glyph.setObjectName("bluetoothGlyph")
        self.empty_glyph.setAlignment(Qt.AlignCenter)
        self.empty_glyph.setFixedSize(52, 52)
        self.empty_title = QLabel()
        self.empty_title.setObjectName("bluetoothEmptyTitle")
        self.empty_title.setAlignment(Qt.AlignCenter)
        self.empty_text = QLabel()
        self.empty_text.setObjectName("bluetoothCaption")
        self.empty_text.setAlignment(Qt.AlignCenter)
        self.empty_text.setWordWrap(True)
        self.empty_action = QPushButton()
        self.empty_action.setObjectName("bluetoothPrimary")
        self.empty_action.setCursor(Qt.PointingHandCursor)
        self.empty_action.setFixedHeight(32)
        self.empty_action.clicked.connect(self.run_empty_action)
        self.empty_handler = None
        empty.addWidget(self.empty_glyph, 0, Qt.AlignHCenter)
        empty.addSpacing(2)
        empty.addWidget(self.empty_title)
        empty.addWidget(self.empty_text)
        empty.addSpacing(6)
        empty.addWidget(self.empty_action, 0, Qt.AlignHCenter)
        layout.addWidget(self.placeholder)

        self.devices = QTreeWidget()
        self.devices.setHeaderHidden(True)
        self.devices.setRootIsDecorated(False)
        self.devices.setIndentation(0)
        self.devices.setMouseTracking(True)
        self.devices.viewport().installEventFilter(self)
        self.devices.viewport().setCursor(Qt.PointingHandCursor)
        self.devices.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.devices.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.devices.setMinimumHeight(24)
        self.devices.setAccessibleName("Dispositivos Bluetooth")
        self.devices.setItemDelegate(BluetoothDeviceDelegate(self))
        self.devices.setContextMenuPolicy(Qt.CustomContextMenu)
        self.devices.customContextMenuRequested.connect(self.device_menu)
        self.devices.itemClicked.connect(self.activate_device)
        self.devices.itemActivated.connect(self.activate_device)
        layout.addWidget(self.devices, 1)
        rule = QWidget()
        rule.setObjectName("bluetoothRule")
        rule.setFixedHeight(1)
        layout.addWidget(rule)
        settings = QPushButton("Configurações de Bluetooth")
        settings.setObjectName("bluetoothFooter")
        settings.setCursor(Qt.PointingHandCursor)
        settings.clicked.connect(self.open_settings)
        layout.addWidget(settings)
        self.apply_surface(bar.effective_surface())
        self.display()

    def apply_surface(self, surface):
        light = surface_uses_dark_ink(surface)
        super().apply_surface(surface)
        self.alert = QColor("#a82731" if light else "#ff918b")
        self.success = QColor("#1d7f45" if light else "#7ddc9a")
        self.setStyleSheet(f"""
            QLabel, QPushButton, QTreeWidget {{ color: {self.ink.name()}; font-size: 13px; }}
            QLabel#bluetoothTitle {{ font-size: 17px; font-weight: 600; }}
            QLabel#bluetoothCaption {{ color: {self.secondary.name()}; font-size: 12px; }}
            QLabel#bluetoothEmptyTitle {{ font-size: 14px; font-weight: 600; }}
            QLabel#bluetoothGlyph {{ font-family: "Segoe MDL2 Assets"; font-size: 22px;
                background: {self.neutral.name(QColor.HexArgb)}; border-radius: 26px; }}
            QLabel#bluetoothStatus {{ font-size: 12px; padding: 7px 10px; border-radius: 10px;
                background: {self.neutral.name(QColor.HexArgb)}; }}
            QWidget#bluetoothRule {{ background: {self.rim.name(QColor.HexArgb)}; }}
            QTreeWidget {{ background: transparent; border: 0; outline: 0; }}
            QPushButton {{ background: transparent; border: 1px solid transparent; border-radius: 11px;
                           padding: 6px 9px; text-align: left; }}
            QPushButton:hover {{ background: {self.highlight.name(QColor.HexArgb)}; }}
            QPushButton:focus {{ border-color: {self.rim.name(QColor.HexArgb)}; }}
            QPushButton:disabled {{ color: {self.secondary.name()}; }}
            QPushButton#bluetoothFooter {{ font-size: 12px; }}
            QPushButton#bluetoothPrimary {{ background: {CONTROL_ACCENT.name()}; border: 0; border-radius: 10px;
                color: white; font-size: 12px; font-weight: 600; padding: 0 18px; text-align: center; }}
            QPushButton#bluetoothPrimary:hover {{ background: {CONTROL_ACCENT.lighter(112).name()}; }}
            QPushButton#bluetoothPrimary:disabled {{ background: {self.neutral.name(QColor.HexArgb)};
                color: {self.secondary.name()}; }}
            {panel_scrollbar_style(light)}
        """)
        self.show_message()

    def eventFilter(self, watched, event):
        if watched is self.devices.viewport() and event.type() in (
                QEvent.MouseButtonPress, QEvent.MouseButtonRelease, QEvent.Leave):
            watched.update()
        return super().eventFilter(watched, event)

    @staticmethod
    def device_group(device):
        if device["connected"]:
            return "Conectados"
        return "Meus dispositivos" if device["paired"] else "Outros dispositivos"

    def device_state(self, device):
        action, target = self.bar.bluetooth_action, self.bar.bluetooth_target
        if target == device["id"] and action == "pair":
            return "pairing"
        if target == device["id"] and action == "unpair":
            return "removing"
        return "failed" if device["id"] in self.failed else None

    def device_detail(self, device, state):
        if state == "pairing":
            return "Pareando… confirme no acessório", self.secondary
        if state == "removing":
            return "Removendo…", self.secondary
        if state == "failed":
            return "Não pareou · tente de novo", self.alert
        if device["connected"]:
            percent = device.get("battery")
            if percent is None:
                return "Conectado", self.secondary
            return f"Conectado · {percent}%", self.alert if percent <= 20 else self.secondary
        if device["paired"]:
            return "Pareado · não conectado", self.secondary
        return "Disponível para parear", self.secondary

    def display(self, message=None, kind="info"):
        if message is not None:
            self.message = (message, kind)
            self.message_timer.stop()
            if message:
                self.message_timer.start()
        elif not self.message_timer.isActive():
            self.message = ("", "info")
        state = self.bar.bluetooth_snapshot
        enabled = state.get("enabled", False)
        operation = self.bar.bluetooth_action
        idle = operation in ("", "status", "list")
        self.radio.set_active(enabled if operation != "radio" else self.bar.bluetooth_target == "On")
        self.radio.setAccessibleName("Desligar Bluetooth" if enabled else "Ligar Bluetooth")
        self.radio.setToolTip(self.radio.accessibleName())
        self.radio.setEnabled(state.get("controllable", False) and idle)
        self.refresh.setVisible(enabled)
        self.refresh.setEnabled(enabled and operation in ("", "status"))
        devices = state.get("devices", []) if enabled else []
        self.update_devices(devices)

        connected = sum(1 for device in devices if device["connected"])
        caption = {"list": "Procurando dispositivos…", "pair": "Pareando…", "unpair": "Removendo…",
                   "radio": "Ligando…" if self.bar.bluetooth_target == "On" else "Desligando…"}.get(operation)
        if caption is None:
            if not state:
                caption = "Verificando…"
            elif not state.get("available"):
                caption = "Indisponível"
            elif not enabled:
                caption = "Desligado"
            elif connected:
                caption = f"{connected} conectado" + ("s" if connected > 1 else "")
            else:
                caption = "Ligado"
        self.caption.setText(caption)
        self.scan_bar.setVisible(operation == "list")

        empty = None
        if state and not state.get("available"):
            empty = ("Bluetooth indisponível", "O Windows não encontrou um adaptador Bluetooth ativo.",
                     "Abrir Configurações", self.open_settings, True)
        elif state and not enabled:
            empty = ("Bluetooth desligado", "Ligue para usar fones, caixas de som, mouses e controles.",
                     "Ligando…" if operation == "radio" else "Ligar Bluetooth", self.toggle_radio,
                     state.get("controllable", False) and idle)
        elif state and not devices and operation != "list":
            empty = ("Nada por perto", "Coloque o acessório em modo de pareamento e procure de novo.",
                     "Procurar dispositivos", self.scan, operation in ("", "status"))
        self.placeholder.setVisible(empty is not None)
        self.devices.setVisible(empty is None)
        if empty:
            title, text, label, handler, available = empty
            self.empty_title.setText(title)
            self.empty_text.setText(text)
            self.empty_action.setText(label)
            self.empty_action.setEnabled(available)
            self.empty_handler = handler
        self.show_message()
        self.update_activity()
        self.resize_to_content()

    def show_message(self):
        text, kind = self.message
        color = {"error": self.alert, "success": self.success}.get(kind, self.ink)
        self.status.setStyleSheet(f"color: {color.name()};")
        self.status.setText(text)
        self.status.setVisible(bool(text))

    def run_empty_action(self):
        if self.empty_handler is not None:
            self.empty_handler()

    def update_devices(self, devices):
        snapshot = {device["id"]: dict(device) for device in devices}
        scanning = self.bar.bluetooth_action == "list"
        if snapshot == self.rows and scanning == self.rows_scanning:
            self.devices.viewport().update()
            return
        self.rows_scanning = scanning
        changed = {key for key, device in snapshot.items()
                   if key not in self.rows or self.device_group(self.rows[key]) != self.device_group(device)}
        scroll = self.devices.verticalScrollBar()
        offset = scroll.value()
        with QSignalBlocker(self.devices):
            self.devices.clear()
            for group in ("Conectados", "Meus dispositivos", "Outros dispositivos"):
                members = [device for device in snapshot.values() if self.device_group(device) == group]
                if not members and not (group == "Outros dispositivos" and self.bar.bluetooth_action == "list"):
                    continue
                heading = QTreeWidgetItem(self.devices, [group])
                heading.setFlags(Qt.ItemIsEnabled)
                for device in members:
                    item = QTreeWidgetItem(self.devices, [device["name"]])
                    detail, _color = self.device_detail(device, None)
                    item.setToolTip(0, f"{device['name']} · {detail}")
                    item.setData(0, Qt.AccessibleTextRole, f"{device['name']} · {detail}")
                    item.setData(0, Qt.UserRole, device)
        scroll.setValue(offset)
        self.rows = snapshot
        self.row_motion.stop()
        self.entering = changed if self.isVisible() and popup_animations_enabled() else set()
        if self.entering:
            self.row_progress = 0.0
            self.row_motion.start()
        self.devices.viewport().update()

    def update_activity(self):
        active = self.isVisible() and self.bar.bluetooth_action in ("list", "pair", "unpair")
        if active and popup_animations_enabled():
            if self.activity_motion.state() != QVariantAnimation.Running:
                self.activity_motion.start()
        else:
            self.activity_motion.stop()
        self.repaint_activity(self.activity if active else 0.0)

    def repaint_activity(self, phase):
        self.activity = phase
        self.refresh.update()
        self.scan_bar.update()
        self.devices.viewport().update()

    def repaint_rows(self, progress):
        self.row_progress = progress
        self.devices.viewport().update()

    def desired_height(self):
        hint = self.layout().sizeHint().height()
        if self.devices.isHidden():
            return min(self.max_height, hint)
        groups = self.devices.topLevelItemCount() - len(self.rows)
        list_height = max(30, groups * 30 + len(self.rows) * 50)
        return min(self.max_height, hint - self.devices.sizeHint().height() + list_height)

    def open_at(self, align_right):
        super().open_at(align_right)
        self.update_activity()

    def hideEvent(self, event):
        self.activity_motion.stop()
        self.row_motion.stop()
        self.entering.clear()
        self.message_timer.stop()
        self.message = ("", "info")
        self.failed.clear()
        super().hideEvent(event)

    def busy(self):
        return self.bar.bluetooth_action not in ("", "status", "list")

    def activate_device(self, item, *_args):
        # Clique simples e Enter chegam juntos em alguns estilos: um só basta.
        now = time.monotonic()
        if item is None or now - self.last_activation < 0.4 or self.busy():
            return
        device = item.data(0, Qt.UserRole)
        if device is None:
            return
        self.last_activation = now
        if device["paired"] or device["connected"]:
            self.open_settings()
        else:
            self.pair(device)

    def pair(self, device):
        self.failed.discard(device["id"])
        self.bar.query_bluetooth("pair", device["id"])

    def device_menu(self, position):
        item = self.devices.itemAt(position)
        device = item.data(0, Qt.UserRole) if item is not None else None
        if device is None:
            return
        menu = QMenu(self)
        menu.setStyleSheet(MENU_STYLE_LIGHT if surface_uses_dark_ink(self.bar.effective_surface()) else MENU_STYLE)
        if device["paired"] or device["connected"]:
            menu.addAction("Abrir nas Configurações", self.open_settings)
            menu.addSeparator()
            remove = menu.addAction("Remover dispositivo",
                                    lambda: self.bar.query_bluetooth("unpair", device["id"]))
            remove.setEnabled(not self.busy())
        else:
            pair = menu.addAction("Parear", lambda: self.pair(device))
            pair.setEnabled(not self.busy())
        menu.exec(self.devices.viewport().mapToGlobal(position))
        menu.deleteLater()

    def scan(self):
        self.failed.clear()
        self.bar.query_bluetooth("list")

    def toggle_radio(self):
        self.bar.query_bluetooth("radio", "Off" if self.radio.active else "On")

    def open_settings(self):
        self.close()
        self.bar.open_taskbar_action("ms-settings:bluetooth")


class ControlButton(QPushButton):
    shortcut_font_size = 10
    shortcut_padding = 4

    def __init__(self, panel, label, action, *, kind="action", glyph="", detail=""):
        super().__init__(label)
        self.panel = panel
        self.kind = kind
        self.glyph = glyph
        self.detail = detail
        self.connected = False
        self.accent_progress = 0.0
        self.setAccessibleName(label)
        self.setAccessibleDescription(detail)
        self.setToolTip(detail)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight({"tile": 50, "shortcut": 47}.get(kind, 30))
        if kind != "footer":
            self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.clicked.connect(action)
        self.accent_motion = QVariantAnimation(self)
        self.accent_motion.setDuration(165)
        self.accent_motion.setEasingCurve(QEasingCurve.OutCubic)
        self.accent_motion.valueChanged.connect(self.paint_accent)

    def sizeHint(self):
        if self.kind == "footer":
            font = QFont(self.font())
            font.setPixelSize(12)
            return QSize(QFontMetrics(font).horizontalAdvance(self.text()) + 20, self.height())
        return super().sizeHint()

    def set_connection(self, detail, connected):
        if self.detail != detail:
            self.detail = detail
            self.setAccessibleDescription(detail)
            self.setToolTip(detail)
            self.update()
        if self.connected == connected:
            return
        self.connected = connected
        self.accent_motion.stop()
        if self.isVisible() and popup_animations_enabled():
            with QSignalBlocker(self.accent_motion):
                self.accent_motion.setStartValue(self.accent_progress)
                self.accent_motion.setEndValue(float(connected))
            self.accent_motion.start()
        else:
            self.paint_accent(float(connected))

    def paint_accent(self, progress):
        self.accent_progress = progress
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if self.isDown() and popup_animations_enabled():
            painter.translate(rect.center())
            painter.scale(0.97, 0.97)
            painter.translate(-rect.center())
        panel = self.panel
        hovered = self.underMouse() or self.isDown()
        painter.setPen(Qt.NoPen)
        painter.setBrush(panel.highlight if hovered else panel.control_fill)
        if self.kind != "footer" or hovered:
            radius = 12 if self.kind in ("tile", "shortcut") else 10
            painter.drawRoundedRect(rect, radius, radius)
        if self.hasFocus():
            painter.setPen(QPen(panel.focus_ink, 1))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 10, 10)
        if not self.isEnabled():
            painter.setOpacity(0.45)
        if self.kind == "tile":
            badge = QRectF(rect.left() + 8, rect.center().y() - 15.5, 31, 31)
            painter.setPen(Qt.NoPen)
            painter.setBrush(panel.neutral)
            painter.drawEllipse(badge)
            accent = QColor(CONTROL_ACCENT)
            accent.setAlphaF(self.accent_progress)
            painter.setBrush(accent)
            painter.drawEllipse(badge)
            self.draw_glyph(painter, badge, Qt.white if self.accent_progress >= 0.5 else panel.ink)
            text = rect.adjusted(46, 7, -7, -7)
            middle = text.center().y()
            self.draw_text(painter, QRectF(text.left(), text.top(), text.width(), middle - text.top()),
                           self.text(), 12, panel.ink, Qt.AlignLeft, QFont.DemiBold)
            self.draw_text(painter, QRectF(text.left(), middle, text.width(), text.bottom() - middle),
                           self.detail, 11, panel.secondary, Qt.AlignLeft)
        elif self.kind == "shortcut":
            self.draw_glyph(painter, QRectF(rect.left(), rect.top() + 5, rect.width(), 20), panel.ink)
            pad = self.shortcut_padding
            self.draw_text(painter, rect.adjusted(pad, 24, -pad, -3), self.text(),
                           self.shortcut_font_size, panel.ink, Qt.AlignHCenter)
        else:
            self.draw_text(painter, rect.adjusted(7, 0, -7, 0), self.text(), 12,
                           panel.ink, Qt.AlignHCenter)

    def shortcut_width(self):
        font = QFont(self.font())
        font.setPixelSize(self.shortcut_font_size)
        return QFontMetrics(font).horizontalAdvance(self.text()) + 2 * self.shortcut_padding + 2

    def draw_glyph(self, painter, rect, ink):
        font = QFont("Segoe MDL2 Assets")
        font.setPixelSize(15)
        painter.setFont(font)
        painter.setPen(ink)
        painter.drawText(rect, Qt.AlignCenter, self.glyph)

    def draw_text(self, painter, rect, text, size, ink, align, weight=QFont.Normal):
        font = QFont(self.font())
        font.setPixelSize(size)
        font.setWeight(weight)
        painter.setFont(font)
        painter.setPen(ink)
        shown = painter.fontMetrics().elidedText(text, Qt.ElideRight, max(0, int(rect.width())))
        painter.drawText(rect, align | Qt.AlignVCenter, shown)


class _MemoryStatus(ctypes.Structure):
    _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


def cpu_times():
    """(ocioso, total) acumulados do processador, ou None."""
    idle, kernel, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
    if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
        return None
    value = lambda t: (t.dwHighDateTime << 32) | t.dwLowDateTime
    # O tempo de kernel já inclui o ocioso.
    return value(idle), value(kernel) + value(user)


def cpu_percent(before, after):
    if not before or not after:
        return None
    total = after[1] - before[1]
    if total <= 0:
        return None
    return max(0, min(100, round(100 * (1 - (after[0] - before[0]) / total))))


def memory_usage():
    """(usado, total) em bytes, ou None."""
    status = _MemoryStatus()
    status.dwLength = ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    return status.ullTotalPhys - status.ullAvailPhys, status.ullTotalPhys


def gigabytes(value):
    return f"{value / 1024 ** 3:.1f}".replace(".", ",")


WEATHER_REFRESH = 20 * 60
WEATHER_CODES = (
    ((0,), "Céu limpo", ""), ((1, 2), "Parcialmente nublado", ""), ((3,), "Nublado", ""),
    ((45, 48), "Neblina", ""), ((51, 53, 55, 56, 57), "Garoa", ""),
    ((61, 63, 65, 66, 67, 80, 81, 82), "Chuva", ""), ((71, 73, 75, 77, 85, 86), "Neve", ""),
    ((95, 96, 99), "Tempestade", ""),
)


def weather_description(code):
    for codes, text, glyph in WEATHER_CODES:
        if code in codes:
            return text, glyph
    return "Tempo instável", ""


def parse_place(data):
    """Primeiro resultado da busca de cidades do Open-Meteo."""
    for item in (data or {}).get("results") or []:
        try:
            name = str(item["name"])
            latitude, longitude = float(item["latitude"]), float(item["longitude"])
        except (KeyError, TypeError, ValueError):
            continue
        region = item.get("admin1") or item.get("country") or ""
        return {"name": name, "region": str(region), "latitude": latitude, "longitude": longitude}
    return None


def parse_forecast(data):
    current = (data or {}).get("current") or {}
    daily = (data or {}).get("daily") or {}
    try:
        temperature = round(float(current["temperature_2m"]))
        code = int(current["weather_code"])
    except (KeyError, TypeError, ValueError):
        return None
    result = {"temperature": temperature, "code": code, "high": None, "low": None}
    try:
        result["high"] = round(float(daily["temperature_2m_max"][0]))
        result["low"] = round(float(daily["temperature_2m_min"][0]))
    except (KeyError, IndexError, TypeError, ValueError):
        pass
    return result


def place_search_url(city):
    from urllib.parse import quote
    return ("https://geocoding-api.open-meteo.com/v1/search?count=1&language=pt&format=json"
            f"&name={quote(city)}")


def forecast_url(latitude, longitude):
    return ("https://api.open-meteo.com/v1/forecast?current=temperature_2m,weather_code"
            "&daily=temperature_2m_max,temperature_2m_min&forecast_days=1&timezone=auto"
            f"&latitude={latitude:.3f}&longitude={longitude:.3f}")


class WeatherWorker(QObject):
    """Busca a previsão (Open-Meteo, sem chave) de forma assíncrona, sem travar a interface."""
    finished = Signal(object, object, str)  # lugar, previsão, erro
    timeout_ms = 12000

    def __init__(self, parent=None):
        super().__init__(parent)
        self.network = None
        self.reply = None

    def get(self, url, handler):
        if self.network is None:
            from PySide6.QtNetwork import QNetworkAccessManager
            self.network = QNetworkAccessManager(self)
        from PySide6.QtCore import QUrl
        from PySide6.QtNetwork import QNetworkRequest
        request = QNetworkRequest(QUrl(url))
        request.setHeader(QNetworkRequest.UserAgentHeader, f"PingoDesk/{APP_VERSION}")
        request.setTransferTimeout(self.timeout_ms)
        reply = self.reply = self.network.get(request)
        reply.finished.connect(lambda: self.received(reply, handler))

    def received(self, reply, handler):
        reply.deleteLater()
        if reply is not self.reply:
            return
        self.reply = None
        from PySide6.QtNetwork import QNetworkReply
        if reply.error() != QNetworkReply.NoError:
            log(f"clima: {reply.errorString()}")
            self.finished.emit(None, None, "Sem conexão com o serviço de clima.")
            return
        try:
            data = json.loads(bytes(reply.readAll()).decode("utf-8"))
        except ValueError:
            data = None
        handler(data)

    def run(self, city=None, place=None):
        if city:
            def found(data):
                result = parse_place(data)
                if result is None:
                    self.finished.emit(None, None, "Cidade não encontrada.")
                else:
                    self.run(place=result)
            self.get(place_search_url(city), found)
            return

        def forecast(data):
            result = parse_forecast(data)
            self.finished.emit(place, result, "" if result else "Previsão indisponível.")
        self.get(forecast_url(place["latitude"], place["longitude"]), forecast)


class UsageMeter(QWidget):
    """Barra fina de uso (processador, memória) no estilo dos controles."""

    def __init__(self, popup, name):
        super().__init__(popup)
        self.popup = popup
        self.value = 0
        self.setFixedHeight(6)
        self.setAccessibleName(name)

    def set_value(self, value):
        value = max(0, min(100, int(value or 0)))
        if value != self.value:
            self.value = value
            self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        light = surface_uses_dark_ink(self.popup.surface)
        painter.setBrush(QColor(0, 0, 0, 40) if light else QColor(255, 255, 255, 52))
        rect = QRectF(self.rect())
        painter.drawRoundedRect(rect, 3, 3)
        if self.value:
            fill = (QColor("#a82731" if light else "#ff918b") if self.value >= 90
                    else QColor("#1279dc" if light else "#f1f5ff"))
            painter.setBrush(fill)
            painter.drawRoundedRect(QRectF(0, 0, max(6.0, rect.width() * self.value / 100), rect.height()), 3, 3)
        painter.end()


class ControlCenter(ControlGlassPopup):
    """Controles do sistema agrupados em um painel ancorado à barra superior."""
    panel_width = 392
    max_height = 780
    # Mantém o deslizamento e a opacidade sem relayout dos cartões a cada quadro.
    opening_scale = 1.0
    retry_open_frost = False

    def __init__(self, bar):
        super().__init__(bar)
        self.setWindowTitle("Central de Controle — Pingo Desk")
        self.tooltip_target = None
        self.tooltip_timer = QTimer(self, singleShot=True, interval=420, timeout=self.show_control_tooltip)
        self.tooltip = PanelTooltip(self)
        self.sections = {}
        self.shortcut_buttons = []
        self.compact_layout = False
        self.screen_room = self.max_height
        self.styled_surface = None
        self.open_refresh_pending = False
        self.anchor = None
        self.brightness_rows = {}
        self.brightness_snapshot = None
        self.pending_brightness = {}
        self.power_query = QProcess(self)
        self.power_query.finished.connect(self.show_power_plans)
        self.power_query.errorOccurred.connect(self.power_unavailable)
        self.power_writer = QProcess(self)
        self.power_writer.finished.connect(self.power_plan_changed)
        self.power_writer.errorOccurred.connect(self.power_unavailable)
        self.brightness_query = QProcess(self)
        self.brightness_query.finished.connect(self.show_brightness)
        self.brightness_query.errorOccurred.connect(self.brightness_unavailable)
        self.brightness_writer = QProcess(self)
        self.brightness_writer.finished.connect(self.brightness_written)
        self.brightness_timer = QTimer(self, singleShot=True, interval=180,
                                       timeout=self.apply_brightness)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 12, 22, 23)
        root.setSpacing(6)
        scroll = self.scroll = QScrollArea()
        scroll.setObjectName("controlScroll")
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidgetResizable(True)
        scroll.setMinimumHeight(0)
        scroll.setSizeAdjustPolicy(QAbstractScrollArea.AdjustIgnored)
        self.height_motion.stateChanged.connect(self.sync_scrollbar)
        content = self.content = QWidget()
        content.setObjectName("controlContent")
        self.cards = QVBoxLayout(content)
        self.cards.setContentsMargins(0, 0, 0, 0)
        self.cards.setSpacing(8)
        scroll.setWidget(content)
        root.addWidget(scroll)

        network = self.card("Conectividade", show_heading=False, cluster=True)
        primary = self.primary = QGridLayout()
        primary.setSpacing(8)
        primary.setColumnStretch(0, 1)
        primary.setColumnStretch(1, 1)
        shortcuts = self.shortcuts = QGridLayout()
        shortcuts.setSpacing(6)
        self.shortcut_columns = 0
        tiles = (
            ("Wi-Fi", self.open_wifi),
            ("Bluetooth", self.open_bluetooth),
            ("Não incomodar", lambda: self.open("ms-settings:notifications" if WINDOWS_11_OR_LATER else "ms-settings:quiethours")),
            ("Luz noturna", self.toggle_night_light),
            ("Projetar", lambda: self.send_keys(0x5b, 0x50)),
            ("Transmitir", lambda: self.send_keys(0x5b, 0x4b)),
            ("Legendas", lambda: self.send_keys(0x5b, 0x11, 0x4c) if WINDOWS_11_OR_LATER
             else self.open("ms-settings:easeofaccess-closedcaptioning")),
            ("Acessibilidade", lambda: self.open("ms-settings:easeofaccess")),
        )
        glyphs = ("\ue701", "\ue702", "\ue708", "\ue706", "\ue7f4", "\ue8a7", "\ue7f0", "\ue776")
        descriptions = ("Redes disponíveis", "Dispositivos", "Notificações", "Desligada")
        for index, ((label, action), glyph) in enumerate(zip(tiles, glyphs)):
            if index < len(descriptions):
                button = ControlButton(self, label, action, kind="tile",
                                       glyph=glyph, detail=descriptions[index])
                primary.addWidget(button, index // 2, index % 2)
                if index == 0:
                    self.wifi_tile = button
                elif index == 1:
                    self.bluetooth_tile = button
                elif index == 3:
                    self.night_light_tile = button
            else:
                button = ControlButton(self, label, action, kind="shortcut", glyph=glyph)
                self.shortcut_buttons.append(button)
        network.addLayout(primary)
        network.addLayout(shortcuts)
        self.layout_shortcuts(4)

        performance = self.card("Desempenho", show_heading=False)
        self.cpu_label = QLabel("—")
        performance.addLayout(self.caption_row("Processador", self.cpu_label, heading=True))
        self.cpu_meter = UsageMeter(self, "Uso do processador")
        performance.addWidget(self.cpu_meter)
        self.memory_label = QLabel("—")
        performance.addSpacing(4)
        performance.addLayout(self.caption_row("Memória", self.memory_label, heading=True))
        self.memory_meter = UsageMeter(self, "Uso da memória")
        performance.addWidget(self.memory_meter)
        self.cpu_sample = cpu_times()
        self.stats_timer = QTimer(self, interval=1500, timeout=self.update_stats)

        weather = self.card("Clima", show_heading=False)
        self.weather_place = QLabel()
        weather.addLayout(self.caption_row("Clima", self.weather_place, heading=True))
        row = QHBoxLayout()
        row.setSpacing(10)
        self.weather_glyph = QLabel()
        self.weather_glyph.setObjectName("controlBigGlyph")
        row.addWidget(self.weather_glyph)
        self.weather_temperature = QLabel()
        self.weather_temperature.setObjectName("controlValue")
        row.addWidget(self.weather_temperature)
        self.weather_detail = QLabel()
        self.weather_detail.setObjectName("controlDetail")
        self.weather_detail.setWordWrap(True)
        row.addWidget(self.weather_detail, 1)
        weather.addLayout(row)
        self.city_input = QLineEdit()
        self.city_input.setPlaceholderText("Digite a cidade e tecle Enter")
        self.city_input.setAccessibleName("Cidade do clima")
        self.city_input.setTextMargins(8, 0, 0, 0)
        self.city_input.returnPressed.connect(self.search_city)
        self.city_field = NotesField(self, self.city_input, radius=8)
        self.city_field.setFixedHeight(30)
        self.city_field.hide()
        weather.addWidget(self.city_field)
        self.city_button = self.button("Definir cidade", self.edit_city)
        weather.addWidget(self.city_button)
        self.weather_worker = WeatherWorker(self)
        self.weather_worker.finished.connect(self.weather_received)
        self.weather_loading = False
        self.weather_checked = 0.0
        self.weather_forecast = None
        self.weather_error = ""


        displays = self.card("Tela")
        self.brightness_status = QLabel("Consultando brilho…")
        self.brightness_status.setWordWrap(True)
        brightness = QWidget()
        brightness.setMinimumHeight(37)
        brightness_content = QVBoxLayout(brightness)
        brightness_content.setContentsMargins(0, 0, 0, 0)
        brightness_content.setSpacing(0)
        brightness_content.addWidget(self.brightness_status)
        self.brightness_layout = QVBoxLayout()
        self.brightness_layout.setSpacing(5)
        brightness_content.addLayout(self.brightness_layout)
        displays.addWidget(brightness)
        displays.addWidget(self.button("Configurações de tela", lambda: self.open("ms-settings:display")))

        sound = self.card("Som", show_heading=False)
        self.volume_label = QLabel(alignment=Qt.AlignRight | Qt.AlignVCenter)
        sound.addLayout(self.caption_row("Som", self.volume_label, heading=True))
        self.volume_slider = QSlider(Qt.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setAccessibleName("Volume do sistema")
        self.volume_slider.valueChanged.connect(self.change_volume)
        # Som de confirmação: ao soltar o controle, ou logo após ajustes pela
        # roda do mouse, teclado ou clique na trilha (um som por sequência).
        self.volume_feedback = QTimer(self, singleShot=True, interval=220)
        self.volume_feedback.timeout.connect(play_volume_feedback)
        self.volume_slider.sliderReleased.connect(self.volume_feedback.start)
        sound.addLayout(self.slider_row("\ue767", self.volume_slider))
        row = QHBoxLayout()
        row.addWidget(self.button("Saída de áudio", lambda: self.open("ms-settings:sound")))
        row.addWidget(self.button("Mixer", lambda: self.open("ms-settings:apps-volume")))
        sound.addLayout(row)

        keyboard = self.card("Teclado")
        self.keyboard_layout = ControlSelector("Idiomas e layouts do teclado")
        self.keyboard_layout.activated.connect(self.select_keyboard_layout)
        keyboard.addWidget(self.keyboard_layout)
        row = QHBoxLayout()
        row.addWidget(self.button("Teclado virtual", lambda: self.open("osk.exe")))
        row.addWidget(self.button("Ajustes", lambda: self.open("ms-settings:typing")))
        keyboard.addLayout(row)

        energy = self.card("Energia")
        self.power_plans = ControlSelector("Planos de energia")
        self.power_plans.activated.connect(self.select_power_plan)
        energy.addWidget(self.power_plans)
        self.power_status = QLabel()
        self.power_status.setObjectName("controlDetail")
        self.power_status.setWordWrap(True)
        self.power_status.hide()
        energy.addWidget(self.power_status)

        rule = QWidget()
        rule.setObjectName("controlRule")
        rule.setFixedHeight(1)
        root.addWidget(rule)
        self.footer = ControlButton(self, "Configurações do Windows",
                                    lambda: self.open("ms-settings:"), kind="footer")
        root.addWidget(self.footer, 0, Qt.AlignRight)
        self.restore_sections()
        self.apply_surface(bar.effective_surface())
        for kind in (ControlButton, ControlSelector):
            for control in self.findChildren(kind):
                control.installEventFilter(self)

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind == QEvent.ToolTip:
            return True
        if kind == QEvent.Enter:
            self.dismiss_control_tooltip()
        elif kind == QEvent.FocusIn and event.reason() in (
                Qt.TabFocusReason, Qt.BacktabFocusReason, Qt.ShortcutFocusReason):
            self.dismiss_control_tooltip()
            if watched.toolTip():
                self.tooltip_target = watched
                self.tooltip_timer.start()
        elif watched is self.tooltip_target and kind in (QEvent.Leave, QEvent.FocusOut,
                QEvent.MouseButtonPress, QEvent.Hide, QEvent.Wheel):
            self.dismiss_control_tooltip()
        return super().eventFilter(watched, event)

    def dismiss_control_tooltip(self):
        self.tooltip_timer.stop()
        self.tooltip.hide()
        self.tooltip_target = None

    def show_control_tooltip(self):
        target = self.tooltip_target
        if (target is None or not target.isVisible() or not target.toolTip()
                or not self.isVisible() or self.closing):
            return
        self.tooltip.show_for(target)

    def hideEvent(self, event):
        self.dismiss_control_tooltip()
        self.stats_timer.stop()
        if not self.city_field.isHidden():
            self.city_field.hide()
        super().hideEvent(event)

    def update_stats(self):
        sample = cpu_times()
        percent = cpu_percent(self.cpu_sample, sample)
        self.cpu_sample = sample
        if percent is not None:
            self.cpu_label.setText(f"{percent}%")
            self.cpu_meter.set_value(percent)
        memory = memory_usage()
        if memory:
            used, total = memory
            percent = round(100 * used / total) if total else 0
            self.memory_label.setText(f"{gigabytes(used)} de {gigabytes(total)} GB · {percent}%")
            self.memory_meter.set_value(percent)

    def weather_config(self):
        return self.bar.group.cfg if getattr(self.bar, "group", None) is not None else {}

    def show_weather(self):
        place = self.weather_config().get("weather_place")
        self.weather_place.setText(place["name"] if place else "")
        forecast = self.weather_forecast
        editing = not self.city_field.isHidden()
        if forecast:
            text, glyph = weather_description(forecast["code"])
            self.weather_glyph.setText(glyph)
            self.weather_temperature.setText(f"{forecast['temperature']}°")
            if forecast["high"] is not None:
                text += f"\nMáx. {forecast['high']}° · mín. {forecast['low']}°"
            self.weather_detail.setText(text)
        else:
            self.weather_glyph.setText("")
            self.weather_temperature.setText("")
            self.weather_detail.setText(
                "Buscando a previsão…" if self.weather_loading
                else self.weather_error or "Defina sua cidade para ver a previsão do tempo.")
        if self.weather_error and forecast:
            self.weather_detail.setText(self.weather_detail.text() + f"\n{self.weather_error}")
        self.weather_glyph.setVisible(bool(forecast))
        self.weather_temperature.setVisible(bool(forecast))
        self.city_button.setText("Cancelar" if editing else "Trocar cidade" if place else "Definir cidade")

    def refresh_weather(self, force=False):
        place = self.weather_config().get("weather_place")
        if not place or self.weather_loading:
            self.show_weather()
            return
        if force or time.time() - self.weather_checked >= WEATHER_REFRESH:
            self.weather_loading = True
            self.weather_worker.run(place=place)
        self.show_weather()

    def edit_city(self):
        editing = self.city_field.isHidden()
        self.city_field.setVisible(editing)
        if editing:
            self.city_input.clear()
            self.city_input.setFocus()
        self.show_weather()
        self.resize_to_content()

    def search_city(self):
        city = self.city_input.text().strip()
        if not city or self.weather_loading:
            return
        self.weather_loading = True
        self.weather_error = ""
        self.weather_worker.run(city=city)
        self.show_weather()

    def weather_received(self, place, forecast, error):
        if not isValid(self):
            return
        self.weather_loading = False
        self.weather_checked = time.time()
        self.weather_error = error
        if place and forecast:
            cfg = self.weather_config()
            if cfg.get("weather_place") != place and getattr(self.bar, "group", None) is not None:
                cfg["weather_place"] = place
                self.bar.group.save()
            self.weather_forecast = forecast
            if not self.city_field.isHidden():
                self.city_field.hide()
        elif place is None:  # cidade digitada não encontrada: mantém o campo aberto
            self.city_input.selectAll()
        self.show_weather()
        if self.isVisible():
            self.sync_content_size()

    def layout_shortcuts(self, columns):
        if columns != self.shortcut_columns:
            self.shortcut_columns = columns
            for column in range(4):
                self.shortcuts.setColumnStretch(column, int(column < columns))
            for index, button in enumerate(self.shortcut_buttons):
                self.shortcuts.removeWidget(button)
                self.shortcuts.addWidget(button, index // columns, index % columns)

    def caption_row(self, label, value, *, heading=False):
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        caption = QLabel(label)
        caption.setObjectName("controlHeading" if heading else "controlDetail")
        row.addWidget(caption, 1)
        value.setObjectName("controlDetail")
        value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        value.setMinimumWidth(38)
        row.addWidget(value, 0, Qt.AlignRight)
        return row

    @staticmethod
    def slider_row(glyph, slider):
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(7)
        icon = QLabel(glyph)
        icon.setObjectName("controlSliderGlyph")
        icon.setFixedWidth(16)
        icon.setAlignment(Qt.AlignCenter)
        row.addWidget(icon)
        row.addWidget(slider, 1)
        return row

    def card(self, name, *, show_heading=True, cluster=False):
        frame = QWidget()
        frame.setObjectName("controlCluster" if cluster else "controlCard")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(*((0, 0, 0, 0) if cluster else (9, 6, 9, 7)))
        layout.setSpacing(8 if cluster else 4)
        if show_heading:
            title = QLabel(name)
            title.setObjectName("controlHeading")
            layout.addWidget(title)
        self.sections[name] = frame
        self.cards.addWidget(frame)
        return layout

    def button(self, label, action):
        return ControlButton(self, label, action)

    def apply_surface(self, surface):
        if surface == self.styled_surface:
            return
        self.styled_surface = surface
        super().apply_surface(surface)
        self.power_plans.apply_surface(surface)
        self.keyboard_layout.apply_surface(surface)
        light = surface_uses_dark_ink(surface)
        self.control_fill = QColor(24, 38, 58, 15) if light else QColor(255, 255, 255, 18)
        self.focus_ink = QColor("#075ab7" if light else "#8cc8ff")
        card = "rgba(30,38,50,10)" if light else "rgba(255,255,255,10)"
        border = "rgba(0,0,0,22)" if light else "rgba(255,255,255,25)"
        rail = "rgba(0,0,0,40)" if light else "rgba(255,255,255,52)"
        fill = "#1279dc" if light else "#f1f5ff"
        self.setStyleSheet(f"""
            QLabel, QPushButton, QComboBox {{ color: {self.ink.name()}; font-size: 12px; }}
            QLabel#controlHeading {{ font-size: 14px; font-weight: 600; }}
            QLabel#controlDetail {{ color: {self.secondary.name()}; font-size: 11px; }}
            QLabel#controlValue {{ font-size: 24px; font-weight: 600; }}
            QLabel#controlBigGlyph {{ font-family: "Segoe MDL2 Assets"; font-size: 24px; }}
            QLineEdit {{ background: transparent; border: none; color: {self.ink.name()};
                         font-size: 12px; selection-background-color: {CONTROL_ACCENT.name()};
                         selection-color: white; }}
            QLabel#controlSliderGlyph {{ color: {self.secondary.name()}; font-family: "Segoe MDL2 Assets"; font-size: 12px; }}
            QScrollArea#controlScroll, QWidget#controlContent {{ background: transparent; }}
            QWidget#controlCard {{ background: {card}; border-radius: 13px; }}
            QWidget#controlRule {{ background: {border}; }}
            QSlider {{ min-height: 18px; }}
            QSlider::groove:horizontal {{ height: 6px; background: {rail}; border-radius: 3px; }}
            QSlider::sub-page:horizontal {{ background: {fill}; border-radius: 3px; }}
            QSlider::handle:horizontal {{ width: 12px; margin: -3px 0; border-radius: 6px; background: {fill}; }}
            QSlider::handle:horizontal:hover, QSlider::handle:horizontal:pressed {{
                margin: -5px 0; border-radius: 7px; background: {CONTROL_ACCENT.name()};
            }}
            QSlider::handle:horizontal:disabled, QSlider::sub-page:horizontal:disabled {{ background: {rail}; }}
            {panel_scrollbar_style(light)}
        """)

    def desired_height(self):
        self.content.ensurePolished()
        self.cards.activate()
        margins = self.layout().contentsMargins()
        width = min(self.panel_width, self.bar.controls.screen().availableGeometry().width())
        width -= margins.left() + margins.right()
        height = self.cards.totalHeightForWidth(max(1, width))
        if height < 0:
            height = self.cards.sizeHint().height()
        return (height + margins.top() + margins.bottom()
                + self.footer.height() + 1 + 2 * self.layout().spacing())

    def set_compact_layout(self, compact):
        if self.compact_layout == compact:
            return
        self.compact_layout = compact
        root = self.layout()
        root.setContentsMargins(*((18, 8, 18, 18) if compact else (22, 12, 22, 23)))
        root.setSpacing(4 if compact else 6)
        self.cards.setSpacing(4 if compact else 8)
        self.primary.setSpacing(5 if compact else 8)
        self.shortcuts.setSpacing(4 if compact else 6)
        for name, frame in self.sections.items():
            layout = frame.layout()
            if name == "Conectividade":
                layout.setSpacing(5 if compact else 8)
            else:
                layout.setContentsMargins(*((8, 3, 8, 3) if compact else (9, 6, 9, 7)))
                layout.setSpacing(2 if compact else 4)
        for button in self.findChildren(ControlButton):
            heights = {"tile": (50, 44), "shortcut": (47, 40)}
            button.setFixedHeight(heights.get(button.kind, (30, 26))[int(compact)])
        for selector in (self.power_plans, self.keyboard_layout):
            selector.setFixedHeight(26 if compact else 30)
        self.content.updateGeometry()

    def position_at(self, align_right):
        area = self.bar.controls.screen().availableGeometry()
        below, above, _, _ = connection_popup_space(self.bar, area)
        self.screen_room = max(1, area.bottom() + 1 - below, above - area.top())
        self.set_compact_layout(self.screen_room < 850)
        if not self.compact_layout and self.desired_height() > self.screen_room:
            self.set_compact_layout(True)
        width = min(self.panel_width, area.width())
        margins = self.layout().contentsMargins()
        minimum_grid = 4 * max(button.shortcut_width() for button in self.shortcut_buttons)
        minimum_grid += self.shortcuts.horizontalSpacing() * 3
        self.layout_shortcuts(4 if width - margins.left() - margins.right() >= minimum_grid else 2)
        super().position_at(align_right)
        self.disable_native_frame()
        self.sync_scrollbar()

    def resize_to_content(self):
        if self.transition.state() == QVariantAnimation.Running:
            return
        if self.isVisible() and not self.compact_layout and self.desired_height() > self.screen_room:
            self.set_compact_layout(True)
        super().resize_to_content()
        self.sync_scrollbar()

    def apply_visibility(self, progress):
        if progress < 1.0 and self.tooltip_target is not None:
            self.dismiss_control_tooltip()
        super().apply_visibility(progress)

    def sync_scrollbar(self, *_args):
        overflow = self.target_rect.isValid() and self.desired_height() > self.target_rect.height()
        policy = Qt.ScrollBarAsNeeded if overflow else Qt.ScrollBarAlwaysOff
        if self.scroll.verticalScrollBarPolicy() != policy:
            self.scroll.setVerticalScrollBarPolicy(policy)

    def toggle(self, anchor):
        if self.isVisible() and not self.closing:
            self.close()
            return
        self.anchor = anchor
        self.bar.apply_popup_surface(self)
        self.update_wifi_tile()
        self.update_bluetooth_tile()
        self.show_weather()
        self.open_refresh_pending = True
        right = anchor.mapToGlobal(QPoint(anchor.width(), 0)).x()
        self.open_at(right)
        if self.transition.state() != QVariantAnimation.Running:
            QTimer.singleShot(0, self, self.refresh_after_open)

    def finish_transition(self):
        super().finish_transition()
        self.refresh_after_open()

    def refresh_after_open(self):
        if not self.open_refresh_pending or not self.isVisible() or self.closing:
            return
        self.open_refresh_pending = False
        self.update_night_light_tile()
        self.update_volume(system_volume())
        self.update_keyboard_layouts()
        self.update_stats()
        self.stats_timer.start()
        self.bar.refresh_wifi_status()
        self.refresh_power_plans()
        self.refresh_brightness()
        self.bar.query_bluetooth("status")
        self.refresh_weather()

    def update_volume(self, state):
        self.volume_slider.setEnabled(state is not None)
        if state is None:
            self.volume_label.setText("Volume indisponível")
            return
        level, muted = state
        self.volume_label.setText(f"{level}%" + (" · Mudo" if muted else ""))
        if not self.volume_slider.isSliderDown():
            with QSignalBlocker(self.volume_slider):
                self.volume_slider.setValue(level)

    def change_volume(self, level):
        self.update_volume(system_volume(level))
        if not self.volume_slider.isSliderDown():
            self.volume_feedback.start()

    def open(self, target):
        self.hide()
        self.bar.open_taskbar_action(target)

    def update_wifi_tile(self):
        names = self.bar.connected_wifi_names
        connected = bool(names) or self.bar.network_connected
        detail = ", ".join(sorted(names)) or ("Rede conectada" if connected else "Redes disponíveis")
        self.wifi_tile.set_connection(detail, connected)

    def update_bluetooth_tile(self):
        state = self.bar.bluetooth_snapshot
        names = sorted({device["name"] for device in state.get("devices", []) if device["connected"]})
        if not state or state.get("enabled"):
            status = "Dispositivos"
        else:
            status = "Desligado" if state.get("available") else "Indisponível"
        self.bluetooth_tile.set_connection(", ".join(names) or status, bool(names))

    def toggle_night_light(self):
        state = night_light_enabled()
        if state is None:
            self.open("ms-settings:nightlight")
            return
        set_night_light(not state)
        self.update_night_light_tile()

    def update_night_light_tile(self):
        enabled = night_light_enabled()
        if enabled is None:
            self.night_light_tile.set_connection("Indisponível", False)
        elif enabled:
            self.night_light_tile.set_connection("Ligada", True)
        else:
            self.night_light_tile.set_connection("Desligada", False)

    def open_connection_popup(self, open_popup):
        align_right = self.anchor.mapToGlobal(QPoint(self.anchor.width(), 0)).x()
        self.hide()
        # Let Windows finish dismissing the old popup before showing the new one.
        QTimer.singleShot(80, self, lambda: open_popup(align_right=align_right))

    def open_wifi(self):
        self.open_connection_popup(self.bar.open_wifi_connections)

    def open_bluetooth(self):
        self.open_connection_popup(self.bar.open_bluetooth_connections)

    def send_keys(self, *keys):
        self.hide()
        for key in keys:
            user32.keybd_event(key, 0, 0, START_KEY_TAG)
        for key in reversed(keys):
            user32.keybd_event(key, 0, KEYEVENTF_KEYUP, START_KEY_TAG)

    def update_keyboard_layouts(self):
        layouts = configured_keyboard_layouts()
        active = current_keyboard_layout()
        with QSignalBlocker(self.keyboard_layout):
            self.keyboard_layout.clear()
            for key, description in layouts:
                self.keyboard_layout.addItem(description, key)
            index = self.keyboard_layout.findData(active)
            if index >= 0:
                self.keyboard_layout.setCurrentIndex(index)
            else:
                self.keyboard_layout.setPlaceholderText("Escolher layout do teclado")
                self.keyboard_layout.setCurrentIndex(-1)
            if not layouts:
                self.keyboard_layout.setPlaceholderText("Nenhum layout encontrado")
        self.keyboard_layout.setEnabled(bool(layouts))

    def select_keyboard_layout(self, index):
        layout = self.keyboard_layout.itemData(index)
        if not layout:
            return
        # KLF_ACTIVATE pede ao Windows para ativar o layout escolhido.
        if not user32.LoadKeyboardLayoutW(layout, 1):
            self.keyboard_layout.setToolTip("O Windows não conseguiu ativar este layout.")
            self.update_keyboard_layouts()
        else:
            self.keyboard_layout.setToolTip("")

    def refresh_power_plans(self):
        if self.power_query.state() == QProcess.NotRunning:
            self.power_plans.setEnabled(False)
            self.power_query.start("powercfg.exe", ["/list"])

    @staticmethod
    def parse_power_plans(output):
        try:
            text = output.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = output.decode("oem", errors="replace")
        return re.findall(r"(?m)\b([0-9a-fA-F-]{36})\s+\(([^\r\n]+)\)\s*(\*)?[ \t]*\r?$", text)

    def power_unavailable(self, _error=None):
        self.power_plans.setEnabled(False)
        self.power_status.setText("Planos de energia indisponíveis.")
        self.power_status.show()
        self.sync_content_size()

    def show_power_plans(self, code, _status):
        plans = self.parse_power_plans(bytes(self.power_query.readAllStandardOutput()))
        if code or not plans:
            self.power_unavailable()
            return
        with QSignalBlocker(self.power_plans):
            self.power_plans.clear()
            for index, (guid, name, active) in enumerate(plans):
                self.power_plans.addItem(name, guid)
                if active:
                    self.power_plans.setCurrentIndex(index)
        self.power_plans.setEnabled(True)
        self.sync_content_size()

    def select_power_plan(self, index):
        guid = self.power_plans.itemData(index)
        if not guid or self.power_writer.state() != QProcess.NotRunning:
            return
        self.power_plans.setEnabled(False)
        self.power_status.hide()
        self.power_writer.start("powercfg.exe", ["/setactive", guid])

    def power_plan_changed(self, code, _status):
        if code:
            self.power_status.setText("O Windows não conseguiu aplicar o plano escolhido.")
            self.power_status.show()
        self.refresh_power_plans()

    def brightness_unavailable(self, _error):
        self.brightness_status.setText("Consulta de brilho indisponível.")
        self.brightness_status.show()

    def refresh_brightness(self):
        if self.brightness_query.state() == QProcess.NotRunning:
            command = ("$ErrorActionPreference='Stop'; "
                       "$rows=@(Get-CimInstance -Namespace root/wmi -Class WmiMonitorBrightness | "
                       "Where-Object Active | Select-Object InstanceName,CurrentBrightness); "
                       "ConvertTo-Json -InputObject $rows -Compress")
            self.brightness_query.start("powershell.exe", ["-NoProfile", "-NonInteractive", "-Command", command])

    def show_brightness(self, code, _status):
        try:
            rows = json.loads(bytes(self.brightness_query.readAllStandardOutput())) if not code else []
        except ValueError:
            rows = []
        snapshot = [(entry["InstanceName"], int(entry["CurrentBrightness"])) for entry in rows]
        if snapshot == self.brightness_snapshot and self.brightness_status.isHidden() == bool(rows):
            return
        self.brightness_snapshot = snapshot
        for widget in self.brightness_rows.values():
            self.brightness_layout.removeWidget(widget)
            widget.deleteLater()
        self.brightness_rows.clear()
        self.brightness_status.setVisible(not rows)
        self.brightness_status.setText("Brilho direto indisponível para esta tela.")
        for index, (monitor, value) in enumerate(snapshot, 1):
            widget = QWidget()
            layout = QVBoxLayout(widget)
            layout.setContentsMargins(0, 0, 0, 0)
            label = QLabel(f"{value}%")
            slider = QSlider(Qt.Horizontal)
            slider.setRange(0, 100)
            slider.setValue(value)
            slider.setAccessibleName(f"Brilho do monitor {index}")
            slider.valueChanged.connect(
                lambda level, key=monitor, text=label: self.queue_brightness(key, text, level))
            layout.setSpacing(3)
            layout.addLayout(self.caption_row(f"Monitor {index}", label))
            layout.addLayout(self.slider_row("\ue706", slider))
            self.brightness_rows[monitor] = widget
            self.brightness_layout.addWidget(widget)
        QTimer.singleShot(0, self, self.sync_content_size)

    def sync_content_size(self):
        # Consultas assíncronas podem substituir mensagens provisórias por
        # controles mais baixos. Mantenha o painel estável até a próxima abertura.
        if self.desired_height() > self.target_rect.height():
            self.resize_to_content()

    def queue_brightness(self, monitor, label, level):
        label.setText(f"{level}%")
        self.pending_brightness[monitor] = level
        self.brightness_timer.start()

    def apply_brightness(self):
        if self.brightness_writer.state() != QProcess.NotRunning or not self.pending_brightness:
            return
        import base64
        request = base64.b64encode(json.dumps(self.pending_brightness).encode()).decode("ascii")
        self.pending_brightness.clear()
        command = (
            "$ErrorActionPreference='Stop'; "
            f"$values=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{request}')) | ConvertFrom-Json; "
            "Get-CimInstance -Namespace root/wmi -Class WmiMonitorBrightnessMethods | "
            "Where-Object Active | ForEach-Object { "
            "$value=$values.PSObject.Properties[$_.InstanceName]; "
            "if($null -ne $value){ $r=Invoke-CimMethod -InputObject $_ -MethodName WmiSetBrightness "
            "-Arguments @{Timeout=[uint32]0;Brightness=[byte]$value.Value}; "
            # Some WMI providers omit ReturnValue after a successful call.
            "if($null -ne $r.ReturnValue -and $r.ReturnValue -ne 0){exit 1} } }"
        )
        self.brightness_writer.start("powershell.exe", ["-NoProfile", "-NonInteractive", "-Command", command])

    def brightness_written(self, code, status):
        if self.brightness_rows:
            failed = code != 0 or status != QProcess.NormalExit
            if failed:
                self.brightness_status.setText("O Windows não conseguiu ajustar o brilho.")
            self.brightness_status.setVisible(failed)
            self.sync_content_size()
        self.apply_brightness()

    def restore_sections(self):
        cfg = self.bar.group.cfg if self.bar.group is not None else {}
        hidden = cfg.get("control_center_hidden") or []
        for name, card in self.sections.items():
            hide = name in hidden
            if card.isHidden() != hide:
                card.setHidden(hide)

    def edit_sections(self):
        menu = QMenu(self)
        menu.setStyleSheet(MENU_STYLE_LIGHT if surface_uses_dark_ink(self.surface) else MENU_STYLE)
        for name, card in self.sections.items():
            action = menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(not card.isHidden())
            action.toggled.connect(lambda visible, widget=card: widget.setVisible(visible))
        menu.exec(QCursor.pos())
        menu.deleteLater()
        if self.isVisible():
            self.resize_to_content()
            self.sync_frost()
        if self.bar.group is not None:
            self.bar.group.cfg["control_center_hidden"] = [
                name for name, card in self.sections.items() if card.isHidden()]
            self.bar.group.save()

TOP_BAR_SCALES = (
    ("auto", "Automático (tamanho da tela)", None),
    ("small", "Pequeno · 95%", 0.95),
    ("medium", "Médio · 100%", 1.0),
    ("large", "Grande · 120%", 1.20),
)


def top_bar_monitor_scale(screen, preference="auto"):
    manual = next((value for key, _, value in TOP_BAR_SCALES if key == preference), None)
    if manual is not None:
        return manual
    if screen is None:
        return 1.0
    geometry = screen.geometry()
    size = screen.physicalSize()
    ratio = screen.devicePixelRatio()
    dpi = screen.logicalDotsPerInch()
    ratio = ratio if math.isfinite(ratio) and ratio > 0 else 1.0
    dpi = dpi if math.isfinite(dpi) and dpi > 0 else 96.0
    pixels_x, pixels_y = geometry.width() * ratio, geometry.height() * ratio
    if pixels_x <= 0 or pixels_y <= 0:
        return 1.0
    diagonal = math.hypot(size.width(), size.height()) / 25.4
    # Orientation can change independently of the reported panel dimensions.
    longer, shorter = max(size.width(), size.height()), min(size.width(), size.height())
    aspect = max(pixels_x, pixels_y) / min(pixels_x, pixels_y)
    density = math.hypot(pixels_x, pixels_y) / diagonal if diagonal else 0
    valid = (shorter > 0 and 9 <= diagonal <= 65 and 50 <= density <= 450
             and abs(longer / shorter / aspect - 1) <= 0.15)
    if not valid:
        diagonal = min(25.0, math.hypot(pixels_x, pixels_y) / (dpi * ratio))
    # Qt already applies the Windows device-pixel ratio. Use it to soften
    # the additional size adjustment on screens Windows has already enlarged.
    adjustment = (max(11.0, diagonal) - 15.6) * 0.021
    if adjustment > 0:
        adjustment /= max(1.0, math.sqrt(ratio * dpi / 96.0))
    return round(min(1.30, max(0.95, 1.0 + adjustment)), 3)


WINDOW_EVENT = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD, HWND,
                                  wintypes.LONG, wintypes.LONG, wintypes.DWORD, wintypes.DWORD)
_proto(user32.SetWinEventHook, wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD,
       wintypes.HMODULE, WINDOW_EVENT, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD)
_proto(user32.UnhookWinEvent, wintypes.BOOL, wintypes.HANDLE)
WS_THICKFRAME = 0x00040000


class TopBar(QWidget):
    base_height = 30

    def __init__(self, group=None):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint
                         | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus)
        self.setWindowTitle(f"{APP_TITLE} — Barra superior")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.locale = QLocale("pt_BR")
        self.group = group
        self.scale_preference = group.cfg.get("top_bar_scale", "auto") if group is not None else "auto"
        self.clock_context = group.cfg.get("top_bar_clock_context", "none") if group is not None else "none"
        self.status_scale = 1.0
        self.bar_height = self.base_height
        self.scale_metrics = None
        self.work_area_enabled = False
        self.work_area_restore = {}
        self.appbar_registered = False
        self.appbar_refused = False
        self.appbar_rect = None
        self.appbar_position = None
        self.native_taskbar_visible = None
        self.appbar_native_visible = None
        self.network_last = 0.0
        self.connected_wifi_names = set()
        self.network_connected = False
        self.network_popup = None
        self.bluetooth_popup = None
        self.bluetooth_snapshot = {}
        self.bluetooth_action = ""
        self.bluetooth_target = ""
        self.bluetooth_pending = None
        self.work_area_deadline = 0.0
        self.explorer_restart = user32.RegisterWindowMessageW("TaskbarCreated")
        self.appbar_timer = QTimer(self, singleShot=True, interval=60, timeout=self.reserve_work_area)
        self.window_hooks = []
        self.pending_windows = set()
        self.fit_attempts = {}
        self.window_event = WINDOW_EVENT(self.queue_window)
        self.fit_timer = QTimer(self, singleShot=True, interval=90, timeout=self.flush_windows)
        self.fullscreen_timer = QTimer(self, interval=250, timeout=self.follow_fullscreen)
        selected = group.cfg.get("top_bar_style") if group is not None else None
        self.surface = selected if selected in dict(TOP_BAR_SURFACES) else "dock"
        self.surface_signature = None
        self.surface_blur = None

        layout = QGridLayout(self)
        layout.setContentsMargins(12, 0, 12, 0)
        layout.setColumnStretch(0, 1)
        layout.setColumnStretch(2, 1)
        indicators = self.indicators = QHBoxLayout()
        indicators.setSpacing(8)
        self.battery = QWidget()
        battery_layout = QHBoxLayout(self.battery)
        battery_layout.setContentsMargins(0, 0, 0, 0)
        battery_layout.setSpacing(5)
        battery_layout.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.battery_symbol = BatterySymbol()
        self.battery_percent = StatusPercent()
        self.battery_percent.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        battery_layout.addWidget(self.battery_symbol)
        battery_layout.addWidget(self.battery_percent)
        self.add_shadow(self.battery_symbol)
        self.add_shadow(self.battery_percent)
        indicators.addWidget(self.battery)
        self.peripherals = [PeripheralBattery() for _ in range(3)]
        self.peripheral_readings = []
        for battery in self.peripherals:
            self.add_shadow(battery.level)
            indicators.addWidget(battery)
        indicators.addStretch()
        layout.addLayout(indicators, 0, 0)
        self.clock = TopBarClock()
        self.agenda = Agenda(self)
        self.agenda.changed.connect(self.refresh_clock_context)
        self.appointment_notice = None
        self.calendar = CalendarPopup(self)
        self.calendar.installEventFilter(self)
        self.clock.clicked.connect(self.clock_clicked)
        layout.addWidget(self.clock, 0, 1, Qt.AlignCenter)
        self.tray = TopStatusButton()
        self.tray.setAccessibleName("Ícones em segundo plano")
        self.tray.setToolTip("Ícones em segundo plano")
        self.tray.clicked.connect(self.open_tray)
        self.desktop = DesktopButton()
        self.control_center = None
        self.controls = TopStatusButton()
        self.controls.setAccessibleName("Central de Controle")
        self.controls.setToolTip("Central de Controle")
        self.controls.clicked.connect(self.toggle_control_center)
        self.notes_button = NotesButton()
        self.notes = None
        self.notes_editor_position = None
        notes_data = read_notes()
        self.notes_button.set_pending(sum(
            isinstance(task, dict) and bool(str(task.get("text", "")).strip()) and not task.get("done")
            for task in notes_data.get("tasks", [])
        ))
        self.notes_button.clicked.connect(self.toggle_notes)
        self.notes_button.pending_changed.connect(self.refresh_clock_context)
        self.downloads = DownloadManager(self)
        self.downloads.changed.connect(self.refresh_downloads_button)
        self.downloads.finished.connect(self.download_finished)
        self.downloads_button = DownloadsButton()
        self.downloads_button.clicked.connect(self.toggle_downloads)
        self.downloads_popup = None
        right = self.right_controls = QHBoxLayout()
        right.setSpacing(4)
        right.addStretch()
        right.addWidget(self.tray)
        right.addWidget(self.downloads_button)
        right.addWidget(self.notes_button)
        right.addWidget(self.controls)
        # Mostrar a área de trabalho fica no canto, como no Windows.
        right.addWidget(self.desktop)
        layout.addLayout(right, 0, 2)
        self.status_icons = (self.battery_symbol, self.clock, self.tray, self.downloads_button,
                             self.notes_button, self.desktop, self.controls)
        for icon in self.status_icons:
            icon.installEventFilter(self)
        self.background_tray = BackgroundTray(self)
        self.background_tray.installEventFilter(self)
        self.popup_highlight_timer = QTimer(self, singleShot=True, interval=120,
                                            timeout=self.sync_control_highlight)
        QApplication.instance().aboutToQuit.connect(self.reset_tray_session)

        self.bluetooth_query = QProcess(self)
        self.bluetooth_query.finished.connect(self.bluetooth_finished)
        self.bluetooth_query.errorOccurred.connect(self.bluetooth_error)
        self.wifi = QProcess(self)
        self.wifi.finished.connect(self.refresh_network)
        self.wifi.errorOccurred.connect(self.refresh_network)
        self.clock_timer = QTimer(self, interval=1000, timeout=self.refresh_clock)
        self.volume_timer = QTimer(self, interval=1000, timeout=self.refresh_volume)
        self.status_timer = QTimer(self, interval=8000, timeout=self.refresh_status)
        self.clock_timer.start()
        self.status_timer.start()
        self.screen = None
        self.screen_parked = False
        if self.group is None:
            QGuiApplication.instance().primaryScreenChanged.connect(self.follow_screen)
        self.follow_screen(self.group.top_bar_screen() if self.group is not None
                           else QGuiApplication.primaryScreen())
        if self.surface_signature is None:
            self.refresh_surface_colors()
        self.refresh_clock()
        self.refresh_status()

    @staticmethod
    def add_shadow(widget):
        shadow = QGraphicsDropShadowEffect(widget)
        shadow.setBlurRadius(5)
        shadow.setOffset(0, 1)
        shadow.setColor(QColor(0, 0, 0, 230))
        widget.setGraphicsEffect(shadow)

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind == QEvent.ContextMenu and watched in self.status_icons:
            self.contextMenuEvent(event)
            return True
        if kind in (QEvent.Show, QEvent.Hide):
            shown = kind == QEvent.Show
            if watched is self.calendar:
                self.clock.set_active(shown)
            elif watched is self.notes:
                self.notes_button.set_active(shown)
            elif watched is self.downloads_popup:
                self.downloads_button.set_active(shown)
            elif watched is self.background_tray:
                self.tray.set_active(shown)
            elif watched in (self.control_center, self.network_popup, self.bluetooth_popup):
                if shown:
                    self.popup_highlight_timer.stop()
                    self.controls.set_active(True)
                    if watched is self.control_center:
                        self.volume_timer.start()
                else:
                    if watched is self.control_center:
                        self.volume_timer.stop()
                    # Keep the highlight through the handoff to a connection selector.
                    self.popup_highlight_timer.start()
        return super().eventFilter(watched, event)

    def sync_control_highlight(self):
        self.controls.set_active(any(popup is not None and popup.isVisible()
                                     for popup in (self.control_center, self.network_popup,
                                                   self.bluetooth_popup)))

    def toggle_control_center(self):
        if self.control_center is None:
            self.control_center = ControlCenter(self)
            self.control_center.installEventFilter(self)
        self.control_center.toggle(self.controls)

    def edit_control_center(self):
        if self.control_center is None or not self.control_center.isVisible():
            self.toggle_control_center()
        self.control_center.edit_sections()

    def refresh_volume(self):
        if self.control_center is not None and self.control_center.isVisible():
            self.control_center.update_volume(system_volume())

    def toggle_notes(self):
        restore = self.notes is None and self.notes_editor_position is not None
        if self.notes is None:
            self.notes = NotesPopup(self)
            self.notes.installEventFilter(self)
            self.apply_popup_surface(self.notes)
        self.notes.toggle(self.notes_button)
        if restore:
            self.notes.restore_editor_position(self.notes_editor_position)
            self.notes_editor_position = None

    def toggle_downloads(self):
        if self.downloads_popup is None:
            self.downloads_popup = DownloadsPopup(self)
            self.downloads_popup.installEventFilter(self)
            self.apply_popup_surface(self.downloads_popup)
        self.downloads_popup.toggle(self.downloads_button)

    def refresh_downloads_button(self):
        popup_open = self.downloads_popup is not None and self.downloads_popup.isVisible()
        if popup_open:
            self.downloads.unseen = False
        self.downloads_button.set_state(self.downloads.overall_progress(), self.downloads.unseen)
        state = self.downloads.current
        self.downloads_button.setToolTip(
            f"Baixando vídeo · {state['percent'] or 0:.0f}%" if state is not None
            else "Baixar vídeos · vídeo novo" if self.downloads.unseen else "Baixar vídeos")

    def download_finished(self, job):
        if job["state"] == "done" and (self.downloads_popup is None or not self.downloads_popup.isVisible()):
            play_notification_sound()

    def follow_screen(self, screen):
        changed_screen = self.screen is not None and self.screen is not screen
        if self.screen is not None and isValid(self.screen):
            self.bind_screen_metrics(self.screen, connect=False)
        self.screen = screen
        if changed_screen:
            self.reset_tray_session()
            self.unregister_appbar()
        if screen is None or not isValid(screen):
            self.screen = None
            self.screen_parked = True
            self.hide()
            return
        self.setScreen(screen)
        self.bind_screen_metrics(screen, connect=True)
        self.apply_monitor_scale()
        self.place(screen.geometry())
        if self.screen_parked:
            self.screen_parked = False
            self.show()

    def bind_screen_metrics(self, screen, *, connect):
        for signal, callback in (
                (screen.geometryChanged, self.on_screen_geometry_changed),
                (screen.availableGeometryChanged, self.reposition_bound_panels),
                (screen.logicalDotsPerInchChanged, self.on_screen_metrics_changed),
                (screen.physicalSizeChanged, self.on_screen_metrics_changed),
                (screen.physicalDotsPerInchChanged, self.on_screen_metrics_changed)):
            if connect:
                signal.connect(callback)
            else:
                try:
                    signal.disconnect(callback)
                except (RuntimeError, TypeError):
                    pass

    def set_scale_preference(self, preference):
        if preference not in {key for key, _, _ in TOP_BAR_SCALES} or preference == self.scale_preference:
            return
        self.scale_preference = preference
        if self.group is not None:
            self.group.cfg["top_bar_scale"] = preference
            self.group.save()
        self.on_screen_metrics_changed()

    def apply_monitor_scale(self):
        screen = self.screen
        scale = top_bar_monitor_scale(screen, self.scale_preference)
        ratio = screen.devicePixelRatio() if screen is not None else 1.0
        metrics = scale, ratio
        if metrics == self.scale_metrics:
            return
        self.scale_metrics = metrics
        self.status_scale = scale
        self.bar_height = round(self.base_height * scale)
        self.layout().setContentsMargins(round(12 * scale), 0, round(12 * scale), 0)
        self.indicators.setSpacing(round(8 * scale))
        self.right_controls.setSpacing(round(4 * scale))
        self.battery.layout().setSpacing(round(5 * scale))
        self.battery_symbol.set_scale(scale)
        for peripheral in self.peripherals:
            peripheral.layout().setSpacing(round(5 * scale))
        buttons = (self.tray, self.downloads_button, self.notes_button, self.desktop, self.controls)
        for button in (self.clock, *buttons):
            button.setFixedHeight(round(26 * scale))
            button.setProperty("statusScale", scale)
        for button in buttons:
            button.setFixedWidth(round(30 * scale))
            button.setIconSize(QSize(round(20 * scale), round(20 * scale)))
        for peripheral in self.peripherals:
            peripheral.setProperty("statusScale", scale)
        self.refresh_surface_colors()
        self.layout().activate()

    def reposition_bound_panels(self, *_args):
        if self.background_tray.isVisible():
            self.background_tray.place_at(self.tray)
        for popup, anchor in ((self.calendar, self.clock), (self.notes, self.notes_button),
                              (self.downloads_popup, self.downloads_button),
                              (self.control_center, self.controls), (self.bluetooth_popup, self.controls),
                              (self.network_popup, self.controls)):
            if popup is not None and popup.isVisible() and not popup.closing:
                x = anchor.width() // 2 if popup is self.calendar else anchor.width()
                right = anchor.mapToGlobal(QPoint(x, 0)).x()
                if popup is self.calendar:
                    right += popup.panel_width // 2
                popup.height_motion.stop()
                popup.position_at(right)
                popup.apply_visibility(popup.visibility)

    def on_screen_metrics_changed(self, *_args):
        if self.screen is not None and isValid(self.screen):
            self.apply_monitor_scale()
            self.place(self.screen.geometry())

    def on_screen_geometry_changed(self, geometry):
        self.reset_tray_session()
        self.apply_monitor_scale()
        self.place(geometry)

    def place(self, geometry):
        if not self.appbar_registered:
            self.setGeometry(geometry.x(), geometry.y(), geometry.width(), self.bar_height)
        if self.work_area_enabled:
            self.appbar_timer.start()
        self.layout().activate()
        self.sync_surface()
        self.reposition_bound_panels()

    def enable_work_area(self):
        self.work_area_enabled = True
        self.work_area_deadline = time.monotonic() + 2
        QApplication.instance().aboutToQuit.connect(self.release_work_area)
        self.appbar_timer.start(350)
        self.fullscreen_timer.start()
        # SHOW e LOCATIONCHANGE, fora do processo, ignorando o próprio Pingo.
        if not self.window_hooks:
            for event in (0x8002, 0x800B):
                hook = user32.SetWinEventHook(event, event, None, self.window_event, 0, 0, 2)
                if hook:
                    self.window_hooks.append(hook)
                else:
                    log(f"barra superior: evento {event} indisponível")

    def queue_window(self, _hook, _event, hwnd, obj, child, _thread, _time):
        if hwnd and not obj and not child and self.work_area_enabled and self.isVisible():
            self.pending_windows.add(hwnd)
            if not self.fit_timer.isActive():
                self.fit_timer.start()

    def flush_windows(self):
        if user32.GetAsyncKeyState(1) & 0x8000:
            self.fit_timer.start()
            return
        windows, self.pending_windows = self.pending_windows, set()
        for hwnd in windows:
            self.fit_window_under_bar(hwnd)

    def appbar_data(self):
        return AppBarData(ctypes.sizeof(AppBarData), int(self.winId()), APPBAR_CALLBACK, ABE_TOP)

    def reserve_work_area(self):
        if not self.work_area_enabled or self.screen is None or not isValid(self.screen):
            return
        native = explorer_taskbar()
        native_visible = bool(native and user32.IsWindowVisible(native))
        if not self.appbar_registered and native_visible and time.monotonic() < self.work_area_deadline:
            self.appbar_timer.start(60)
            return
        data = self.appbar_data()
        if not self.appbar_registered:
            self.appbar_registered = bool(shell32.SHAppBarMessage(ABM_NEW, ctypes.byref(data)))
            if not self.appbar_registered:
                # Recusado = o Windows ainda tem um registro antigo desta janela.
                shell32.SHAppBarMessage(ABM_REMOVE, ctypes.byref(data))
                self.appbar_registered = bool(shell32.SHAppBarMessage(ABM_NEW, ctypes.byref(data)))
            if self.appbar_registered or not self.appbar_refused:
                log(f"barra superior: registro de appbar {'aceito' if self.appbar_registered else 'recusado'}")
            self.appbar_refused = not self.appbar_registered
            if not self.appbar_registered:
                self.appbar_timer.start(750)
                return
        monitor = user32.MonitorFromWindow(data.window, MONITOR_DEFAULTTONEAREST)
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(info)
        if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return
        height = round(self.bar_height * self.devicePixelRatio())
        bounds = info.rcMonitor
        data.rect = wintypes.RECT(bounds.left, bounds.top, bounds.right, bounds.top + height)
        shell32.SHAppBarMessage(ABM_QUERYPOS, ctypes.byref(data))
        align_with_hidden_taskbar = False
        visual_top = data.rect.top
        # O Explorer pode manter a reserva da barra nativa mesmo após ocultá-la.
        native_rect = wintypes.RECT()
        if (native and not native_visible
                and user32.GetWindowRect(native, ctypes.byref(native_rect))
                and native_rect.top == bounds.top and native_rect.left <= bounds.left
                and native_rect.right >= bounds.right and data.rect.top <= native_rect.bottom):
            align_with_hidden_taskbar = True
            visual_top = bounds.top
        data.rect.bottom = max(data.rect.top + 1, visual_top + height)
        requested = (data.rect.left, data.rect.top, data.rect.right, data.rect.bottom, visual_top)
        if requested == self.appbar_position:
            if self.appbar_native_visible != native_visible:
                self.appbar_native_visible = native_visible
                QTimer.singleShot(150, self.fit_overlapping_windows)
            return
        asked = (data.rect.left, data.rect.top, data.rect.right, data.rect.bottom)
        if not shell32.SHAppBarMessage(ABM_SETPOS, ctypes.byref(data)):
            log(f"barra superior: reserva {asked} recusada")
            self.appbar_timer.start(750)
            return
        r = data.rect
        log(f"barra superior: reserva pedida {asked}, aceita {(r.left, r.top, r.right, r.bottom)}")
        if not align_with_hidden_taskbar:
            visual_top = r.top
        else:
            # A reserva do Explorer pode ser mais alta que a barra na escala
            # escolhida. O fundo do Pingo precisa cobrir até onde as janelas começam.
            height = r.bottom - visual_top
        self.appbar_position = requested
        self.appbar_native_visible = native_visible
        self.appbar_rect = (r.left, visual_top, r.right, visual_top + height)
        user32.SetWindowPos(data.window, None, r.left, visual_top, r.right - r.left, height,
                            SWP_NOACTIVATE | 0x0004)
        self.sync_surface()
        self.reposition_bound_panels()
        self.ensure_work_area()
        QTimer.singleShot(150, self.fit_overlapping_windows)

    def bar_monitor_info(self):
        monitor = user32.MonitorFromWindow(int(self.winId()), MONITOR_DEFAULTTONEAREST)
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(info)
        return info if user32.GetMonitorInfoW(monitor, ctypes.byref(info)) else None

    @staticmethod
    def monitor_areas():
        """(retângulo do monitor, área de trabalho) de cada monitor, em pixels físicos."""
        areas = []

        def collect(handle, _dc, _rect, _param):
            info = MONITORINFO()
            info.cbSize = ctypes.sizeof(info)
            if user32.GetMonitorInfoW(handle, ctypes.byref(info)):
                areas.append((info.rcMonitor, info.rcWork))
            return True

        callback = MONITORENUMPROC(collect)
        user32.EnumDisplayMonitors(None, None, callback, 0)
        return areas

    def ensure_work_area(self):
        """Com a barra de tarefas do Explorer escondida pelo Pingo, o Windows continua
        reservando o espaço dela embaixo e não aplica a reserva da barra superior:
        janelas maximizadas ficavam sob a barra e acima de uma faixa vazia. Cada
        monitor passa a usar a tela inteira, menos a barra superior no monitor dela."""
        if not self.appbar_rect or not self.isVisible():
            return
        native = explorer_taskbar()
        if native and user32.IsWindowVisible(native):
            return  # com a barra nativa à vista, o Explorer cuida das reservas
        bar = self.bar_monitor_info()
        bar_origin = (bar.rcMonitor.left, bar.rcMonitor.top) if bar is not None else None
        changed = False
        for monitor, work in self.monitor_areas():
            origin = (monitor.left, monitor.top)
            top = self.appbar_rect[3] if origin == bar_origin else monitor.top
            wanted = (monitor.left, top, monitor.right, monitor.bottom)
            current = (work.left, work.top, work.right, work.bottom)
            if current == wanted:
                continue
            self.work_area_restore.setdefault(origin, current)
            area = wintypes.RECT(*wanted)
            # Sem aviso de mudança: o Explorer recalcularia e desfaria o ajuste.
            if user32.SystemParametersInfoW(0x002F, 0, ctypes.byref(area), 0):  # SPI_SETWORKAREA
                log(f"área de trabalho do monitor em {origin}: {current} -> {wanted}")
                changed = True
        if changed:
            QTimer.singleShot(150, self.fit_overlapping_windows)

    def restore_work_area(self):
        """Devolve a cada monitor a área de trabalho original ao fechar."""
        restore, self.work_area_restore = self.work_area_restore, {}
        for monitor, _work in self.monitor_areas():
            original = restore.get((monitor.left, monitor.top))
            if original is not None:
                area = wintypes.RECT(*original)
                user32.SystemParametersInfoW(0x002F, 0, ctypes.byref(area), 0x02)

    def fit_overlapping_windows(self):
        if self.appbar_rect is None or not self.isVisible():
            return
        native = explorer_taskbar()
        if bool(native and user32.IsWindowVisible(native)) != self.appbar_native_visible:
            return
        def collect(hwnd, _param):
            if user32.IsWindowVisible(hwnd):
                self.pending_windows.add(hwnd)
            return True

        user32.EnumWindows(WNDENUMPROC(collect), 0)
        self.flush_windows()

    def fit_window_under_bar(self, hwnd):
        if (not self.appbar_rect or not self.isVisible() or not user32.IsWindowVisible(hwnd)
                or user32.IsIconic(hwnd)):
            return
        style = user32.GetWindowLongPtrW(hwnd, GWL_STYLE)
        if style & 0x40000000:  # WS_CHILD
            return
        left, top, right, bottom = self.appbar_rect
        outer, frame = wintypes.RECT(), wintypes.RECT()
        if (not user32.GetWindowRect(hwnd, ctypes.byref(outer)) or outer.top >= bottom
                or outer.bottom <= top or outer.right <= left or outer.left >= right):
            return
        if dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(frame), ctypes.sizeof(frame)) != 0:
            frame = outer
        if frame.top >= bottom or frame.bottom <= top or frame.right <= left or frame.left >= right:
            return
        pid = window_pid(hwnd)
        cls = window_class(hwnd)
        if pid == os.getpid() or cls in SHELL_CLASSES or cls in {"#32768", "tooltips_class32", "BBarWindowClass"}:
            return
        ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        caption = style & WS_CAPTION == WS_CAPTION
        maximized = bool(user32.IsZoomed(hwnd))
        resizable = bool(style & WS_THICKFRAME)
        if ex & 0x08000000 or (ex & WS_EX_TOOLWINDOW and not caption):
            return  # WS_EX_NOACTIVATE, menus e sobreposições
        if not (caption or maximized or resizable or cls == "#32770"):
            if ex & WS_EX_LAYERED or not user32.GetWindowTextLengthW(hwnd) or user32.GetWindow(hwnd, GW_OWNER):
                return
        bar = self.bar_monitor_info()
        if not bar or user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST) != user32.MonitorFromWindow(
                int(self.winId()), MONITOR_DEFAULTTONEAREST):
            return
        if covers_like_fullscreen(hwnd, outer, bar.rcMonitor) or is_capture_layer(hwnd, pid):
            return
        cloaked = ctypes.c_int()
        dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
        if cloaked.value:
            return
        # Limita tentativas se o aplicativo insistir em restaurar sua posição.
        now = time.monotonic()
        last, count = self.fit_attempts.get(hwnd, (0, 0))
        if now - last >= 2:
            last, count = now, 0
        if count >= 4:
            return
        if len(self.fit_attempts) >= 256:
            self.fit_attempts = {h: v for h, v in self.fit_attempts.items() if now - v[0] < 2}
        self.fit_attempts[hwnd] = (last, count + 1)
        offset = bottom - frame.top
        height = outer.bottom - outer.top
        if maximized:
            height -= offset
        elif resizable:
            height -= max(0, frame.bottom + offset - bar.rcWork.bottom)
        if height <= 0:
            return
        # ASYNCWINDOWPOS evita bloquear a interface se o outro processo travar.
        flags = SWP_NOACTIVATE | 0x0004 | 0x4000
        if height == outer.bottom - outer.top:
            flags |= SWP_NOSIZE
        user32.SetWindowPos(hwnd, None, outer.left, outer.top + offset,
                            outer.right - outer.left, height, flags)

    def release_work_area(self):
        self.appbar_timer.stop()
        self.fullscreen_timer.stop()
        for hook in self.window_hooks:
            user32.UnhookWinEvent(hook)
        self.window_hooks.clear()
        self.fit_timer.stop()
        self.pending_windows.clear()
        self.fit_attempts.clear()
        self.work_area_enabled = False
        self.unregister_appbar()
        self.restore_work_area()

    def unregister_appbar(self):
        if self.appbar_registered:
            data = self.appbar_data()
            shell32.SHAppBarMessage(ABM_REMOVE, ctypes.byref(data))
            self.appbar_registered = False
            self.appbar_rect = None
            self.appbar_position = None

    def nativeEvent(self, event_type, message):
        if hasattr(self, "background_tray") and bytes(event_type.data()) == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if self.explorer_restart and msg.message == self.explorer_restart:
                log("Explorer reiniciado: reconectando bandeja e área de trabalho")
                host = self.background_tray.host
                if host:
                    host.ensure_receiver()
                if self.work_area_enabled:
                    # O aviso também chega sem o Explorer ter reiniciado (ex.: ao sair
                    # de tela cheia). Desfaz o registro antes de refazer, senão o
                    # Windows recusa o novo e a barra para de reservar espaço.
                    self.unregister_appbar()
                    self.appbar_timer.start()
            elif msg.message == 0x0218 and msg.wParam in (0x07, 0x12):  # WM_POWERBROADCAST / resume
                host = self.background_tray.host
                if host and host.hwnd and not host.recovery.isActive():
                    host.recovery.start()
                if self.work_area_enabled:
                    self.appbar_timer.start()
            elif self.work_area_enabled and msg.message == APPBAR_CALLBACK and msg.wParam == ABN_POSCHANGED:
                self.appbar_timer.start()
        return super().nativeEvent(event_type, message)

    def follow_fullscreen(self):
        if self.screen is None or not isValid(self.screen):
            # O Qt pode substituir QScreen sem emitir screenRemoved ao retomar.
            replacement = self.group.top_bar_screen() if self.group is not None else None
            if replacement is None:
                return
            self.follow_screen(replacement)
            log("barra superior: monitor religado após troca de QScreen")
        native = explorer_taskbar()
        native_visible = bool(native and user32.IsWindowVisible(native))
        if native_visible != self.native_taskbar_visible:
            self.native_taskbar_visible = native_visible
            self.appbar_timer.start(60)
        hwnd = user32.GetForegroundWindow()
        monitor = user32.MonitorFromWindow(int(self.winId()), MONITOR_DEFAULTTONEAREST)
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(info)
        if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return
        fullscreen = (foreground_fullscreen(monitor, info.rcMonitor, os.getpid())
                      or visible_rdp_fullscreen(info.rcMonitor))
        if not fullscreen and (not hwnd or window_pid(hwnd) == os.getpid()):
            return
        if fullscreen:
            if self.isVisible():
                self.reset_tray_session()
                self.hide()
            # O Explorer pode reexibir a AppBar nativa sem mudar o estado do Qt.
            if user32.IsWindowVisible(int(self.winId())):
                user32.ShowWindow(int(self.winId()), 0)  # SW_HIDE
        else:
            if not self.isVisible():
                self.show()
                QTimer.singleShot(150, self.fit_overlapping_windows)
            if not native_visible:
                self.ensure_work_area()
            if self.appbar_native_visible == native_visible and not user32.GetAsyncKeyState(1) & 0x8000:
                self.fit_window_under_bar(hwnd)

    def add_surface_menu(self, menu, style):
        surface_menu = menu.addMenu("Aparência da barra superior")
        surface_menu.setStyleSheet(style)
        choices = QActionGroup(surface_menu)
        for value, label in TOP_BAR_SURFACES:
            action = surface_menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(self.surface == value)
            choices.addAction(action)
            action.triggered.connect(lambda _checked=False, mode=value: self.set_surface(mode))
        return surface_menu

    def set_surface(self, mode):
        if mode == self.surface or mode not in dict(TOP_BAR_SURFACES):
            return
        self.surface = mode
        self.refresh_surface_colors()
        self.sync_surface()
        self.update()
        if self.group is not None:
            self.group.cfg["top_bar_style"] = mode
            self.group.save()

    def dock_surface_theme(self):
        if self.group is not None and self.group.leader is not None:
            return self.group.leader.resolve_theme()
        return "light" if windows_uses_light_theme() else "dark"

    def effective_surface(self):
        return f"dock-{self.dock_surface_theme()}" if self.surface == "dock" else self.surface

    def wants_blur(self):
        return self.surface == "glass" or (self.surface == "dock"
                                          and (self.group is None or self.group.cfg.get("blur", True)))

    def apply_popup_surface(self, popup):
        popup.linked_blur = self.wants_blur()
        popup.apply_surface(self.effective_surface())

    def refresh_surface_colors(self):
        mode = self.effective_surface()
        self.surface_signature = mode, self.wants_blur()
        light = surface_uses_dark_ink(mode)
        ink = QColor("#252a32" if light else "#ffffff")
        self.setStyleSheet(f"QLabel, QToolButton {{ color: {ink.name()}; font-size: {round(12 * self.status_scale)}px; }}")
        for popup in (self.network_popup, self.bluetooth_popup, self.background_tray,
                      self.calendar, self.notes, self.control_center):
            if popup is not None:
                self.apply_popup_surface(popup)
        for widget in self.status_icons:
            widget.setProperty("statusInk", ink)
            widget.update()
        for widget in (self.battery_symbol, self.battery_percent):
            widget.graphicsEffect().setColor(QColor(0, 0, 0, 45 if light else 200))
        self.clock.fit_text()
        self.refresh_battery_ink()
        self.display_peripheral_batteries()
        self.desktop.refresh_icon()
        self.notes_button.refresh_icon()
        self.downloads_button.refresh_icon()
        controls_icon, painter = status_glyph_canvas(self.controls, 18, 16)
        painter.setPen(QPen(ink, 1.35, Qt.SolidLine, Qt.RoundCap))
        for y, x in ((4, 6), (8, 12), (12, 8)):
            painter.drawLine(QPointF(2, y), QPointF(16, y))
            painter.drawLine(QPointF(x, y - 1.6), QPointF(x, y + 1.6))
        painter.end()
        self.controls.setIcon(status_icon_with_shadow(controls_icon, 0.2 if light else 1.0))

        chevron, painter = status_glyph_canvas(self.tray, 16, 16)
        path = QPainterPath(QPointF(3.5, 6))
        path.lineTo(8, 10.5)
        path.lineTo(12.5, 6)
        painter.setPen(QPen(ink, 1.15, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawPath(path)
        painter.end()
        self.tray.setIcon(status_icon_with_shadow(chevron))

    def sync_surface(self):
        if self.wants_blur() and self.isVisible():
            if self.surface_blur is None:
                self.surface_blur = BlurBehind(radius=0)
            hwnd = int(self.winId())
            self.surface_blur.place(self.geometry(), hwnd)
            # A primeira exibição pode deslocar a janela auxiliar para dentro da
            # área útil. A barra registrada ocupa justamente a faixa reservada.
            # Alinhe as duas janelas em pixels físicos depois de mostrar o vidro.
            bounds = wintypes.RECT()
            if user32.GetWindowRect(hwnd, ctypes.byref(bounds)):
                user32.SetWindowPos(int(self.surface_blur.winId()), hwnd, bounds.left, bounds.top,
                                    bounds.right - bounds.left, bounds.bottom - bounds.top,
                                    SWP_NOACTIVATE)
        elif self.surface_blur is not None:
            self.surface_blur.hide()

    def showEvent(self, event):
        super().showEvent(event)
        self.sync_surface()

    def hideEvent(self, event):
        if self.surface_blur is not None:
            self.surface_blur.hide()
        super().hideEvent(event)

    def closeEvent(self, event):
        if self.work_area_enabled:
            self.release_work_area()
        super().closeEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        # Substitui o fundo da área invalidada por completo, inclusive o alfa.
        # Os indicadores mudam de largura quando um periférico entra ou sai.
        painter.setCompositionMode(QPainter.CompositionMode_Source)
        light = surface_uses_dark_ink(self.effective_surface())
        if self.surface == "black":
            fill = QColor(0, 0, 0)
        elif self.surface == "white":
            fill = QColor(255, 255, 255)
        elif self.surface in ("glass", "dock"):
            # Vidro escuro denso o bastante para ler sobre papéis de parede claros
            # (céu, neve); o desfoque por trás continua visível nas bordas do texto.
            fill = QColor(247, 249, 252, 222) if light else QColor(20, 20, 24, 206)
        else:
            # Preserve the hit area of the transparent bar.
            fill = QColor(0, 0, 0, 1)
        painter.fillRect(event.rect(), fill)
        if self.surface != "transparent":
            painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
            rim = QColor(30, 43, 56, 28) if light else QColor(255, 255, 255, 31)
            painter.fillRect(QRectF(0, self.height() - 1, self.width(), 1), rim)

    def contextMenuEvent(self, event):
        event.accept()
        self.show_taskbar_actions(event.globalPos())

    def show_taskbar_actions(self, point):
        menu = QMenu(self)
        menu.setStyleSheet(MENU_STYLE_LIGHT if surface_uses_dark_ink(self.effective_surface()) else MENU_STYLE)
        menu.addAction("Gerenciador de Tarefas", lambda: self.open_taskbar_action("taskmgr.exe"))
        menu.addAction("Configurações da barra de tarefas",
                       lambda: self.open_taskbar_action("ms-settings:taskbar"))
        if self.group is not None:
            menu.addSeparator()
            menu.addAction("Configurações do Pingo Desk…", lambda: self.group.show_settings("appearance"))
            menu.addAction("Personalizar Central de Controle…", self.edit_control_center)
        try:
            menu.exec(point)
        finally:
            menu.deleteLater()

    @staticmethod
    def open_taskbar_action(target):
        try:
            os.startfile(target)
        except OSError as error:
            log(f"não foi possível abrir {target}: {error}")

    def set_clock_context(self, mode):
        if mode not in ("none", "tasks") or mode == self.clock_context:
            return
        self.clock_context = mode
        if self.group is not None:
            self.group.cfg["top_bar_clock_context"] = mode
            self.group.save()
        self.refresh_clock_context()

    def refresh_clock_context(self, *_args):
        margins = self.layout().contentsMargins()
        sides = max(self.indicators.minimumSize().width(), self.right_controls.minimumSize().width())
        available = self.width() - margins.left() - margins.right() - sides * 2 - self.clock.base_width() - 14
        pill = self.appointment_pill()
        if pill is not None:
            width = self.clock_pill_width(pill)
            if width > available:
                # Pouco espaço: fica só o horário do compromisso.
                pill = (pill[3], pill[1], pill[2], pill[3])
                width = self.clock_pill_width(pill)
            if width <= available:
                self.clock.set_appointment(pill[:3], width)
            else:
                self.clock.set_appointment(None, 0)
        else:
            self.clock.set_appointment(None, 0)
        width = round(106 * self.status_scale)
        if self.clock_context != "tasks" or available < width:
            self.clock.set_context(None, 0)
        else:
            self.clock.set_context(self.notes_button.pending, width)

    def clock_clicked(self):
        """Com um compromisso na pílula, o calendário abre no dia dele, com a linha
        destacada; sem compromisso, o relógio só abre e fecha o calendário."""
        if self.calendar.isVisible() and not self.calendar.closing:
            self.calendar.close()
            return
        entry = None
        if self.clock.appointment and self.clock.appointment_width:
            entry, _remaining = self.agenda.upcoming(QDateTime.currentDateTime())
        if entry is None:
            self.calendar.toggle(self.clock)
        else:
            self.calendar.open_on(QDate.fromString(entry["date"], Qt.ISODate), self.clock, entry["id"])

    def check_appointment_notice(self, now):
        """Roda a cada segundo no relógio: uma falha no aviso não pode parar o relógio."""
        try:
            self.show_due_appointments(now)
        except Exception:
            log_failure("aviso de compromisso")

    def show_due_appointments(self, now):
        agenda = getattr(self, "agenda", None)
        if agenda is None:
            return
        for entry, remaining in agenda.due(now):
            agenda.mark_notified(entry["id"], entry["date"])
            state = notification_state()
            if state in (3, 4):  # jogo em tela cheia (D3D) ou modo de apresentação
                log(f"aviso de compromisso das {entry['time']} suprimido (Windows em tela cheia/apresentação)")
                continue
            if self.calendar.isVisible():
                self.calendar.close()  # o aviso abre no mesmo lugar
            if self.appointment_notice is None:
                self.appointment_notice = AppointmentNotice(self)
            self.appointment_notice.show_entry(entry, remaining)
            # Em Não incomodar / horário silencioso o aviso aparece, mas sem som.
            if state in (0, 5):
                play_notification_sound()
            log(f"aviso de compromisso das {entry['time']} mostrado (estado de notificação {state})")

    def appointment_pill(self):
        agenda = getattr(self, "agenda", None)
        if agenda is None:
            return None
        entry, remaining = agenda.upcoming(QDateTime.currentDateTime())
        if entry is None:
            return None
        when = f"em {math.ceil(remaining / 60)} min" if remaining > 0 else "agora"
        # "now" (vermelho) na hora; "soon" (amarelo) nos últimos 5 minutos.
        urgent = "now" if remaining <= 0 else "soon" if remaining <= APPOINTMENT_URGENT_SECS else ""
        description = f"Compromisso às {entry['time']}: {entry['title']}"
        return f"{when} · {entry['title']}", description, urgent, entry["time"]

    def clock_pill_width(self, pill):
        scale = self.status_scale
        font = self.clock.fonts()[0]
        font.setPixelSize(round(10 * scale))
        metrics = QFontMetrics(font)
        when, separator, title = pill[0].partition(" · ")
        text = status_number_width(metrics, when) + metrics.horizontalAdvance(separator + title)
        dot = round(10 * scale)
        return min(round(200 * scale), round(8 * scale) + round(16 * scale) + dot + text + 2)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "right_controls"):
            self.refresh_clock_context()

    def refresh_clock(self):
        if self.surface_signature != (self.effective_surface(), self.wants_blur()):
            self.refresh_surface_colors()
            self.sync_surface()
            self.update()
        if self.surface_blur is not None and self.surface_blur.isVisible():
            self.surface_blur.stay_below(int(self.winId()))
        now = QDateTime.currentDateTime()
        self.check_appointment_notice(now)
        self.clock.set_datetime(self.locale.toString(now, "ddd d 'de' MMM"),
                                self.locale.toString(now, "HH:mm"))
        self.refresh_clock_context()

    def display_peripheral_batteries(self):
        for index, indicator in enumerate(self.peripherals):
            if index < len(self.peripheral_readings):
                indicator.display(*self.peripheral_readings[index],
                                  light=surface_uses_dark_ink(self.surface_signature[0]))
            else:
                indicator.hide()
        self.refresh_clock_context()
        self.update()

    def refresh_battery_ink(self):
        color = f" color: {self.battery_symbol.low_color().name()};" if self.battery_symbol.low else ""
        style = f"font-weight: 500;{color}"
        if self.battery_percent.styleSheet() != style:
            self.battery_percent.setStyleSheet(style)

    def display_battery(self, status):
        charging = status.flags != 255 and bool(status.flags & 8)
        self.battery_symbol.percent = status.percent
        self.battery_symbol.charging = charging
        self.battery_symbol.update()
        self.battery_percent.setText(f"{status.percent}%")
        self.refresh_battery_ink()
        description = "Bateria carregando" if charging else "Nível da bateria"
        if status.saver == 1:
            description += " · Economia de energia"
        self.battery.setToolTip(description)
        self.battery.setAccessibleName(f"{description}: {status.percent}%")

    def refresh_status(self):
        readings = connected_batteries()
        if readings != self.peripheral_readings:
            self.peripheral_readings = readings
            self.display_peripheral_batteries()
        status = PowerStatus()
        has_level = ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)) and status.percent <= 100
        self.battery.setVisible(bool(has_level))
        if has_level:
            self.display_battery(status)
        wifi_open = self.network_popup is not None and self.network_popup.isVisible()
        controls_open = self.control_center is not None and self.control_center.isVisible()
        if wifi_open or controls_open or time.monotonic() - self.network_last >= NETWORK_REFRESH_SECS:
            self.refresh_wifi_status()
        bluetooth_open = self.bluetooth_popup is not None and self.bluetooth_popup.isVisible()
        if controls_open or bluetooth_open:
            self.query_bluetooth("status")

    def open_bluetooth_connections(self, *, align_right):
        if self.bluetooth_popup is None:
            self.bluetooth_popup = BluetoothPopup(self)
            self.bluetooth_popup.installEventFilter(self)
            self.apply_popup_surface(self.bluetooth_popup)
        popup = self.bluetooth_popup
        if popup.isVisible():
            popup.close()
            return
        self.merge_bluetooth_devices()
        popup.display()
        popup.open_at(align_right)
        self.query_bluetooth("status")
        # Já procura acessórios novos ao abrir, como o Windows e o macOS fazem.
        self.query_bluetooth("list")

    def query_bluetooth(self, action, value=""):
        if self.bluetooth_action:
            if action in ("radio", "pair", "unpair") and self.bluetooth_action == "list":
                self.bluetooth_pending = (action, value)
                self.bluetooth_query.kill()
            elif self.bluetooth_action == "status":
                self.bluetooth_pending = (action, value)
            return
        if action in ("status", "list"):
            self.merge_bluetooth_devices()
        self.bluetooth_action = action
        self.bluetooth_target = value
        self.bluetooth_query.start("powershell.exe", bluetooth_command(action, value))
        if self.bluetooth_popup is not None and self.bluetooth_popup.isVisible():
            self.bluetooth_popup.display()

    def merge_bluetooth_devices(self, discoveries=None):
        known, levels = bluetooth_peripherals()
        devices = {address: dict(id=address, name=name, paired=True, connected=connected,
                                 kind=kind, battery=levels.get(address))
                   for address, (name, kind, connected) in known.items()}
        live = discoveries is not None
        if not live:
            discoveries = [device for device in self.bluetooth_snapshot.get("devices", [])
                           if "group" in device]
        for device in discoveries:
            address = re.search(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}$", device["id"], re.I)
            group = device.get("group")
            key = address[0].replace(":", "").lower() if address else group or device["id"]
            if key in devices:
                existing = devices[key]
                connected = existing["connected"] or (live and device["connected"])
                if existing["paired"] and not device["paired"]:
                    existing["connected"] = connected
                    continue
                device = dict(device, connected=connected, paired=existing.get("paired") or device.get("paired"),
                              kind=existing.get("kind") or device.get("kind"),
                              battery=existing.get("battery") or device.get("battery"))
            elif not live:
                device = dict(device, connected=False)
            devices[key] = device
        for device in devices.values():
            name = device["name"]
            if re.search(r"speaker|soundbar|caixa de som|alto.falante", name, re.I):
                device["kind"] = "speaker"
            elif not device.get("kind"):
                device["kind"] = peripheral_kind(name, 0)
        self.bluetooth_snapshot["devices"] = sorted(devices.values(), key=lambda entry: (
            not entry["connected"], not entry["paired"], entry["name"].casefold()))

    def bluetooth_error(self, error):
        if error == QProcess.FailedToStart:
            self.bluetooth_finished(-1, QProcess.CrashExit)

    def bluetooth_finished(self, code, status):
        action, target = self.bluetooth_action, self.bluetooth_target
        self.bluetooth_action = self.bluetooth_target = ""
        output = bytes(self.bluetooth_query.readAllStandardOutput())
        self.bluetooth_query.readAllStandardError()
        pending, self.bluetooth_pending = self.bluetooth_pending, None
        if pending and pending[0] in ("radio", "pair", "unpair"):
            self.query_bluetooth(*pending)
            return
        message, kind = "", "info"
        popup = self.bluetooth_popup
        names = {device["id"]: device["name"] for device in self.bluetooth_snapshot.get("devices", [])}
        try:
            snapshot = json.loads(output) if code == 0 and status == QProcess.NormalExit else None
        except ValueError:
            snapshot = None
        if snapshot is None:
            if action != "status":
                message, kind = "O Windows não respondeu. Tente de novo em instantes.", "error"
            if action == "pair" and popup is not None:
                popup.failed.add(target)
        else:
            self.bluetooth_snapshot.update({key: snapshot[key] for key in ("enabled", "available", "controllable")})
            if snapshot["enabled"]:
                self.merge_bluetooth_devices(snapshot["devices"] if action == "list" else None)
            else:
                self.bluetooth_snapshot["devices"] = []
            if action == "pair":
                paired = snapshot["result"] in ("Paired", "AlreadyPaired")
                if paired:
                    for device in self.bluetooth_snapshot["devices"]:
                        if device["id"] == target:
                            device["paired"] = True
                name = names.get(target, "Dispositivo")
                if paired:
                    message, kind = f"{name} pareado.", "success"
                elif popup is not None:
                    popup.failed.add(target)
            elif action == "unpair":
                name = names.get(target, "Dispositivo")
                if snapshot["result"] in ("Unpaired", "AlreadyUnpaired"):
                    self.bluetooth_snapshot["devices"] = [
                        device for device in self.bluetooth_snapshot["devices"] if device["id"] != target]
                    message, kind = f"{name} removido.", "success"
                else:
                    message, kind = f"Não foi possível remover {name}. Tente pelas Configurações.", "error"
            elif action == "radio" and snapshot["result"] != "Allowed":
                message, kind = "O Windows não alterou o Bluetooth. Tente pelas Configurações.", "error"
        if self.control_center is not None and self.control_center.isVisible():
            self.control_center.update_bluetooth_tile()
        if self.bluetooth_popup is not None and self.bluetooth_popup.isVisible():
            self.bluetooth_popup.display(message or None, kind)
            if pending:
                self.query_bluetooth(*pending)

    def open_wifi_connections(self, *, align_right):
        if SHELL_PROTOTYPE:
            self.open_taskbar_action("ms-settings:network-wifi")
            return
        if self.network_popup is None:
            self.network_popup = NetworkPopup(self)
            self.network_popup.installEventFilter(self)
            self.apply_popup_surface(self.network_popup)
        self.network_popup.set_connected_networks(self.connected_wifi_names)
        self.network_popup.toggle(align_right=align_right)

    def refresh_wifi_status(self):
        if self.wifi.state() == QProcess.NotRunning:
            self.network_last = time.monotonic()
            self.wifi.start("netsh.exe", ["wlan", "show", "interfaces"])

    def refresh_network(self):
        output = bytes(self.wifi.readAllStandardOutput())
        if self.wifi.exitCode() == 0:
            try:
                decoded = output.decode("utf-8")
            except UnicodeDecodeError:
                decoded = output.decode("oem", errors="replace")
            names = re.findall(r"(?m)^[ \t]*SSID[ \t]*:[ \t]*([^\r\n]+)", decoded)
            self.connected_wifi_names = {name.strip() for name in names if name.strip()}
            if self.network_popup is not None:
                self.network_popup.set_connected_networks(self.connected_wifi_names)
        signals = re.findall(rb"(?m)^\s*[^:\r\n]+:\s*(\d{1,3})%\s*$", output)
        self.network_connected = any(int(signal) <= 100 for signal in signals) or any(
            iface.flags() & QNetworkInterface.IsRunning and iface.addressEntries()
            and iface.type() in (QNetworkInterface.Ethernet, QNetworkInterface.Wifi)
            for iface in QNetworkInterface.allInterfaces()
        )
        if self.control_center is not None and self.control_center.isVisible():
            self.control_center.update_wifi_tile()

    @staticmethod
    def find_tray_area():
        tray = explorer_taskbar()
        return user32.FindWindowExW(tray, None, "TrayNotifyWnd", None) if tray else 0

    @classmethod
    def find_tray_button(cls):
        area = cls.find_tray_area()
        return user32.GetDlgItem(area, 1502) if area else 0

    @classmethod
    def restore_interrupted_tray(cls):
        popup = user32.FindWindowW("NotifyIconOverflowWindow", None)
        alpha, flags = wintypes.BYTE(), wintypes.DWORD()
        if not (popup and user32.GetLayeredWindowAttributes(
                popup, None, ctypes.byref(alpha), ctypes.byref(flags)) and flags.value == 0x02
                and alpha.value in (1, 237)):
            return
        button = cls.find_tray_button()
        if button and user32.IsWindowVisible(popup):
            user32.PostMessageW(button, 0x00F5, 0, 0)
        style = user32.GetWindowLongPtrW(popup, GWL_EXSTYLE)
        user32.SetWindowLongPtrW(popup, GWL_EXSTYLE, style & ~WS_EX_LAYERED)
        user32.SetWindowRgn(popup, None, False)

    def open_tray(self):
        if self.background_tray.isVisible():
            self.background_tray.close()
        else:
            self.background_tray.open(self.tray)

    def reset_tray_session(self):
        self.background_tray.hide()


class WelcomeIllustration(QWidget):
    def __init__(self, group, light):
        super().__init__()
        self.group = group
        self.light = light
        self.page = 0
        self.setMinimumHeight(128)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        tile = QColor("#dce6f4" if self.light else "#2c3a51")
        chrome = QColor("#f8faff" if self.light else "#222a38")
        edge = QColor("#aabbd3" if self.light else "#526585")
        accent = QColor("#2861b3" if self.light else "#a0c8ff")
        painter.setPen(Qt.NoPen)
        painter.setBrush(tile)
        painter.drawRoundedRect(QRectF(self.rect()), 12, 12)
        center = self.width() / 2

        if self.page == 0:
            icons = [item.pixmap for item in self.group.items if not item.is_sep and not item.is_trash][:5]
            width = max(64, 20 + 47 * len(icons))
            strip = QRectF(center - width / 2, 43, width, 57)
            painter.setPen(QPen(edge, 1))
            painter.setBrush(chrome)
            painter.drawRoundedRect(strip, 14, 14)
            for index, icon in enumerate(icons):
                target = QRectF(strip.left() + 15 + 47 * index, 51, 37, 37)
                painter.drawPixmap(target, icon, QRectF(icon.rect()))
            painter.setPen(Qt.NoPen)
            painter.setBrush(accent)
            painter.drawEllipse(QPointF(center, 94), 2.3, 2.3)
        elif self.page == 1:
            for dx, selected in ((-104, False), (6, True)):
                box = QRectF(center + dx, 27, 98, 68)
                painter.setPen(QPen(accent if selected else edge, 1.5))
                painter.setBrush(chrome)
                painter.drawRoundedRect(box, 8, 8)
                painter.setPen(QPen(edge, 2, Qt.SolidLine, Qt.RoundCap))
                for row, length in ((0, 48), (1, 65), (2, 33)):
                    y = box.top() + 24 + 11 * row
                    painter.drawLine(QPointF(box.left() + 14, y), QPointF(box.left() + 14 + length, y))
        else:
            box = QRectF(center - 126, 25, 252, 76)
            painter.setPen(QPen(edge, 1))
            painter.setBrush(chrome)
            painter.drawRoundedRect(box, 10, 10)
            painter.setPen(QPen(edge, 1))
            painter.drawLine(QPointF(box.left() + 1, box.top() + 21),
                             QPointF(box.right() - 1, box.top() + 21))
            painter.setPen(Qt.NoPen)
            painter.setBrush(accent)
            for x in (center - 107, center - 94, center + 95, center + 108):
                painter.drawEllipse(QPointF(x, box.top() + 11), 3, 3)
            painter.drawRoundedRect(QRectF(center - 19, box.top() + 9, 38, 4), 2, 2)
            painter.setBrush(tile)
            painter.drawRoundedRect(QRectF(center - 41, box.bottom() - 15, 82, 8), 4, 4)


class WelcomeDialog(QDialog):
    def __init__(self, group):
        super().__init__(group.leader, Qt.Dialog | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setWindowTitle("Boas-vindas ao Pingo Desk")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setAttribute(Qt.WA_TranslucentBackground)
        dock = group.leader
        light = dock is not None and dock.theme_name == "light"
        self.pages = [
            ("Conheça o Pingo Desk",
             "Abra aplicativos pelo menu Iniciar ou pelos ícones do Dock. Para fixar um aplicativo, arraste o atalho dele até o Dock."
             if group.top_bar is not None else
             "Clique em um ícone para abrir ou voltar a um aplicativo. Arraste um atalho até o Dock para fixá-lo."),
            ("Encontre a janela certa",
             "Passe o mouse sobre um app aberto para ver suas janelas. Passe sobre uma miniatura para ampliá-la e clique para trazer a janela à frente."
             if group.top_bar is not None else
             "Clique com o botão direito sobre um app para ver suas janelas abertas. Selecione uma para trazê-la à frente."),
            ("Controles à mão",
             "Use o Wi-Fi, o volume e o Bluetooth na Central de Controle. Clique com o botão direito no Dock para trocar a aparência da barra ou rever este guia."
             if group.top_bar is not None else
             "Clique com o botão direito no Dock para ajustar a aparência e rever este guia. Use o atalho "
             f"{group.cfg['hotkey']} para mostrar ou ocultar o Dock."),
        ]
        self.page = 0
        self.background = QColor("#f7f9fc" if light else "#20242d")
        self.border = QColor("#c6d0df" if light else "#525f74")
        ink = "#172234" if light else "#f4f6fb"
        quiet = "#47566d" if light else "#bbc6d9"
        button = "#e2e8f2" if light else "#343f51"
        hover = "#d2ddef" if light else "#43536c"
        self.setStyleSheet(f"""
            QLabel {{ color: {ink}; }}
            QLabel#guideBody, QLabel#guideStep {{ color: {quiet}; }}
            QPushButton {{ color: {ink}; background: {button}; border: 1px solid transparent;
                           border-radius: 7px; padding: 8px 13px; }}
            QPushButton:hover {{ background: {hover}; }}
            QPushButton:focus {{ border-color: #80aaff; }}
            QPushButton#guideNext {{ color: white; background: #315db0; }}
            QPushButton#guideNext:hover {{ background: #3e6dc5; }}
            QPushButton#guideSkip {{ background: transparent; color: {quiet}; }}
            QPushButton#guideSkip:hover {{ background: {hover}; }}
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(25, 22, 25, 22)
        layout.setSpacing(12)
        self.illustration = WelcomeIllustration(group, light)
        layout.addWidget(self.illustration)
        self.title = QLabel()
        title_font = self.title.font()
        title_font.setPointSize(17)
        title_font.setWeight(QFont.DemiBold)
        self.title.setFont(title_font)
        self.title.setWordWrap(True)
        layout.addWidget(self.title)
        self.body = QLabel(wordWrap=True)
        self.body.setObjectName("guideBody")
        self.body.setMinimumHeight(67)
        self.body.setAlignment(Qt.AlignTop)
        layout.addWidget(self.body, 1)
        footer = QHBoxLayout()
        self.skip = QPushButton("Pular")
        self.skip.setObjectName("guideSkip")
        self.skip.clicked.connect(self.reject)
        footer.addWidget(self.skip)
        self.step = QLabel()
        self.step.setObjectName("guideStep")
        footer.addWidget(self.step)
        footer.addStretch()
        self.back = QPushButton("Voltar")
        self.back.clicked.connect(lambda: self.set_page(self.page - 1))
        footer.addWidget(self.back)
        self.next = QPushButton()
        self.next.setObjectName("guideNext")
        self.next.setDefault(True)
        self.next.clicked.connect(self.advance)
        footer.addWidget(self.next)
        layout.addLayout(footer)
        self.set_page(0)
        screen = (dock.screen_ref if dock is not None else None) or QGuiApplication.primaryScreen()
        if screen is None or not isValid(screen):
            screen = QGuiApplication.primaryScreen()
        area = screen.availableGeometry() if screen is not None else QRect(0, 0, 800, 600)
        self.resize(min(540, area.width()), 326)
        self.move(area.center() - self.rect().center())

    def set_page(self, page):
        self.page = page
        title, body = self.pages[page]
        self.title.setText(title)
        self.body.setText(body)
        self.step.setText(f"{page + 1} de {len(self.pages)}")
        self.back.setVisible(page > 0)
        self.next.setText("Começar" if page == len(self.pages) - 1 else "Próximo")
        self.illustration.page = page
        self.illustration.update()

    def advance(self):
        if self.page == len(self.pages) - 1:
            self.accept()
        else:
            self.set_page(self.page + 1)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setBrush(self.background)
        painter.setPen(QPen(self.border, 1))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 16, 16)


def main() -> None:
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    if SHELL_PROTOTYPE and not SHELL_PREVIEW:
        _proto(user32.GetShellWindow, HWND)
        if user32.GetShellWindow() or explorer_taskbar():
            sys.exit("O protótipo precisa de uma sessão de teste sem o shell do Explorer. "
                     "Use --preview para validar somente a interface.")
    wait_for_previous_instance()
    if already_running():
        return
    install_crash_logging()
    set_app_identity()
    if not (DEV_MODE or TRAY_PREVIEW or SHELL_PROTOTYPE):
        migrate_legacy_install()
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    configure_ui_font(app)
    app.setWindowIcon(pingo_icon())
    app.setQuitOnLastWindowClosed(False)
    group = DockGroup()
    group.build()          # um dock por tela (ou só na principal)
    group.watch_screens()  # monitor ligado/desligado → reorganiza
    if DESKTOP_MODE:
        if not SHELL_PROTOTYPE:
            TopBar.restore_interrupted_tray()
        group.top_bar = TopBar(group)
        group.top_bar.show()
        if not SHELL_PREVIEW:
            host = TrayHost()
            group.top_bar.background_tray.host = host
            app.aboutToQuit.connect(host.close)
        if not SHELL_PROTOTYPE:
            group.top_bar.enable_work_area()
        if not SHELL_PREVIEW:
            start_key = StartKeyHook(group)
            app.aboutToQuit.connect(start_key.close)
            group.desktop_menu = DesktopMenuController(group)
            app.aboutToQuit.connect(group.desktop_menu.close)
    if FROZEN and not SHELL_PROTOTYPE:
        guard = Path(sys.executable).with_name("PingoDeskTaskbar.exe")
        try:
            subprocess.Popen([str(guard), str(os.getpid()), str(int(group.top_bar.winId()))],
                             creationflags=subprocess.CREATE_NO_WINDOW)
        except OSError as error:
            log(f"não foi possível iniciar o controle da barra do Windows: {error}")
    if not group.cfg["welcome_seen"]:
        QTimer.singleShot(250, group.show_welcome)
    has_wallpaper = any(group.cfg.get(key) for key in ("wallpaper", "wallpaper_targets", "wallpaper_rotation"))
    if has_wallpaper and not (TRAY_PREVIEW or SHELL_PROTOTYPE):
        QTimer.singleShot(1200, group.wallpapers().startup)
    sys.exit(app.exec())


if __name__ == "__main__":
    if FROZEN:
        import multiprocessing

        # No PingoDesk.exe, um processo filho do multiprocessing nunca reabre a interface.
        multiprocessing.freeze_support()
    main()

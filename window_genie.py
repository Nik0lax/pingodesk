"""Animação "genie" das janelas entre o Dock e a tela: abrir, restaurar, minimizar e fechar."""
from __future__ import annotations

import ctypes
import threading
import time
from ctypes import wintypes
from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QEasingCurve, QObject, QPointF, QRect, QRectF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QPainterPath, QPixmap, QPolygonF, QScreen
from PySide6.QtWidgets import QWidget
from shiboken6 import isValid

import desktop_menu

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_gdi32 = ctypes.WinDLL("gdi32")
_dwmapi = ctypes.WinDLL("dwmapi")

_HANDLE = ctypes.c_void_p
for _fn, _res, _args in (
        (_user32.GetDC, _HANDLE, (wintypes.HWND,)),
        (_user32.ReleaseDC, ctypes.c_int, (wintypes.HWND, _HANDLE)),
        (_user32.PrintWindow, wintypes.BOOL, (wintypes.HWND, _HANDLE, wintypes.UINT)),
        (_user32.GetWindowRect, wintypes.BOOL, (wintypes.HWND, ctypes.POINTER(wintypes.RECT))),
        (_user32.IsWindow, wintypes.BOOL, (wintypes.HWND,)),
        (_user32.IsIconic, wintypes.BOOL, (wintypes.HWND,)),
        (_user32.IsWindowVisible, wintypes.BOOL, (wintypes.HWND,)),
        (_user32.IsHungAppWindow, wintypes.BOOL, (wintypes.HWND,)),
        (_user32.ShowWindowAsync, wintypes.BOOL, (wintypes.HWND, ctypes.c_int)),
        (_user32.GetForegroundWindow, wintypes.HWND, ()),
        (_user32.MonitorFromWindow, _HANDLE, (wintypes.HWND, wintypes.DWORD)),
        (_user32.GetMonitorInfoW, wintypes.BOOL, (_HANDLE, ctypes.c_void_p)),
        (_gdi32.CreateCompatibleDC, _HANDLE, (_HANDLE,)),
        (_gdi32.CreateDIBSection, _HANDLE, (_HANDLE, ctypes.c_void_p, wintypes.UINT,
                                            ctypes.POINTER(ctypes.c_void_p), _HANDLE, wintypes.DWORD)),
        (_gdi32.SelectObject, _HANDLE, (_HANDLE, _HANDLE)),
        (_gdi32.DeleteObject, wintypes.BOOL, (_HANDLE,)),
        (_gdi32.DeleteDC, wintypes.BOOL, (_HANDLE,)),
        (_gdi32.GdiFlush, wintypes.BOOL, ()),
        (_dwmapi.DwmGetWindowAttribute, ctypes.c_long, (wintypes.HWND, wintypes.DWORD,
                                                        ctypes.c_void_p, wintypes.DWORD)),
        (_dwmapi.DwmSetWindowAttribute, ctypes.c_long, (wintypes.HWND, wintypes.DWORD,
                                                        ctypes.c_void_p, wintypes.DWORD))):
    _fn.restype, _fn.argtypes = _res, _args

PW_RENDERFULLCONTENT = 2
DWMWA_TRANSITIONS_FORCEDISABLED = 3
DWMWA_EXTENDED_FRAME_BOUNDS = 9
SW_MINIMIZE = 6
SNAPSHOT_MAX_WIDTH = 1600

OPEN_MS = 270
MINIMIZE_MS = 240
CLOSE_MS = 210
CROSSFADE_MS = 110
SAFETY_MS = 1500
SNAPSHOT_WAIT_MS = 300
LAUNCH_WATCH_SECS = 4.0
LAUNCH_POLL_MS = 45


class _BitmapInfoHeader(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG),
                ("planes", wintypes.WORD), ("bit_count", wintypes.WORD),
                ("compression", wintypes.DWORD), ("size_image", wintypes.DWORD),
                ("x_ppm", wintypes.LONG), ("y_ppm", wintypes.LONG),
                ("clr_used", wintypes.DWORD), ("clr_important", wintypes.DWORD)]


@dataclass(frozen=True)
class Snapshot:
    image: QImage
    frame: tuple[int, int, int, int]


def window_frame(hwnd: int) -> tuple[int, int, int, int] | None:
    """Borda visível da janela em pixels físicos (sem as bordas invisíveis de redimensionar)."""
    rect = wintypes.RECT()
    if _dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(rect),
                                     ctypes.sizeof(rect)) != 0:
        if not _user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
    if rect.right - rect.left < 8 or rect.bottom - rect.top < 8:
        return None
    return rect.left, rect.top, rect.right, rect.bottom


def capture_window(hwnd: int) -> Snapshot | None:
    """Copia o conteúdo atual da janela. Roda fora da thread da interface."""
    if not _user32.IsWindow(hwnd) or _user32.IsIconic(hwnd) or _user32.IsHungAppWindow(hwnd):
        return None
    outer = wintypes.RECT()
    frame = window_frame(hwnd)
    if frame is None or not _user32.GetWindowRect(hwnd, ctypes.byref(outer)):
        return None
    width, height = outer.right - outer.left, outer.bottom - outer.top
    if width <= 0 or height <= 0 or width * height > 7680 * 4320:
        return None
    header = _BitmapInfoHeader(ctypes.sizeof(_BitmapInfoHeader), width, -height, 1, 32, 0, 0, 0, 0, 0, 0)
    screen_dc = _user32.GetDC(None)
    dc = _gdi32.CreateCompatibleDC(screen_dc)
    bits = ctypes.c_void_p()
    bitmap = _gdi32.CreateDIBSection(dc, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
    previous = _gdi32.SelectObject(dc, bitmap) if bitmap else None
    try:
        if not bitmap or not bits or not _user32.PrintWindow(hwnd, dc, PW_RENDERFULLCONTENT):
            return None
        _gdi32.GdiFlush()
        raw = ctypes.string_at(bits, width * height * 4)
        crop = QRect(frame[0] - outer.left, frame[1] - outer.top, frame[2] - frame[0], frame[3] - frame[1])
        image = QImage(raw, width, height, width * 4, QImage.Format_RGB32).copy(crop)
    finally:
        if previous:
            _gdi32.SelectObject(dc, previous)
        if bitmap:
            _gdi32.DeleteObject(bitmap)
        _gdi32.DeleteDC(dc)
        _user32.ReleaseDC(None, screen_dc)
    if image.width() > SNAPSHOT_MAX_WIDTH:
        image = image.scaledToWidth(SNAPSHOT_MAX_WIDTH, Qt.SmoothTransformation)
    return Snapshot(image, frame)


def set_native_transitions(hwnd: int, enabled: bool) -> None:
    disabled = wintypes.BOOL(not enabled)
    _dwmapi.DwmSetWindowAttribute(hwnd, DWMWA_TRANSITIONS_FORCEDISABLED, ctypes.byref(disabled),
                                  ctypes.sizeof(disabled))


def screen_for_physical(x: int, y: int) -> tuple[QScreen, int, int] | None:
    name, left, top = desktop_menu.monitor_position(x, y)
    screen = next((screen for screen in QGuiApplication.screens() if screen.name() == name), None)
    return (screen, left, top) if screen is not None else None


def logical_rect(frame: tuple[int, int, int, int]) -> tuple[QRectF, QScreen] | None:
    left, top, right, bottom = frame
    found = screen_for_physical((left + right) // 2, (top + bottom) // 2)
    if found is None:
        return None
    screen, monitor_left, monitor_top = found
    ratio = screen.devicePixelRatio()
    origin = screen.geometry().topLeft()
    return QRectF(origin.x() + (left - monitor_left) / ratio, origin.y() + (top - monitor_top) / ratio,
                  (right - left) / ratio, (bottom - top) / ratio), screen


def _clamp(value: float) -> float:
    return 0.0 if value < 0.0 else 1.0 if value > 1.0 else value


def _smooth(value: float) -> float:
    value = _clamp(value)
    return value * value * (3 - 2 * value)


def genie_rows(window: QRectF, icon: QRectF, progress: float, rows: int) -> list[tuple[float, float, float, float]]:
    """Bordas (y, esquerda, direita, linha da imagem 0–1) da janela sugada pelo ícone.
    progress 0 é a janela inteira; 1 é a janela dentro do ícone."""
    if icon.bottom() <= window.top() + 1:
        t = _smooth(progress)
        left = window.left() + (icon.left() - window.left()) * t
        right = window.right() + (icon.right() - window.right()) * t
        top = window.top() + (icon.top() - window.top()) * t
        bottom = window.bottom() + (icon.bottom() - window.bottom()) * t
        return [(top, left, right, 0.0), (bottom, left, right, 1.0)]
    bend = _smooth(progress / 0.45)
    slide_bottom = _smooth((progress - 0.12) / 0.78)
    slide_top = _smooth((progress - 0.22) / 0.78)
    top = window.top() + (icon.top() - window.top()) * slide_top
    bottom = window.bottom() + (icon.bottom() - window.bottom()) * slide_bottom
    span_top, span = window.top(), icon.bottom() - window.top()
    edges = []
    for row in range(rows + 1):
        v = row / rows
        y = top + (bottom - top) * v
        pull = bend * _smooth((y - span_top) / span)
        edges.append((y, window.left() + (icon.left() - window.left()) * pull,
                      window.right() + (icon.right() - window.right()) * pull, v))
    return edges


class _SnapshotJob(QObject):
    done = Signal(object)

    def __init__(self, hwnd: int) -> None:
        super().__init__()
        self.hwnd = hwnd

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        try:
            result = capture_window(self.hwnd)
        except Exception:
            result = None
        self.done.emit(result)


def _no_release() -> None:
    return None


# O Pingo Desk troca por uma função que devolve ao Windows a memória ociosa
# depois da animação (o working set cresce com a captura de tela da janela).
release_memory: Callable[[], None] = _no_release


class GenieOverlay(QWidget):
    """Camada transparente para cliques que desenha a janela deformada sobre a tela."""
    finished = Signal()

    def __init__(self, bounds: QRectF, screen: QScreen) -> None:
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput
                         | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle("Animação de janela — Pingo Desk")
        self.setScreen(screen)
        self.setGeometry(bounds.toAlignedRect())
        self.origin = QPointF(self.geometry().topLeft())
        self.cover: QPixmap | None = None
        self.cover_rect = QRectF()
        self.image: QImage | None = None
        self.layer: QImage | None = None
        self.window_rect = QRectF()
        self.anchor: Callable[[], QRectF | None] = lambda: None
        self.icon_rect = QRectF()
        self.mode = "genie"
        self.progress = 0.0
        self.image_opacity = 1.0
        self.opacity = 1.0
        self.done = False
        self.motion = QVariantAnimation(self)
        self.motion.valueChanged.connect(self._frame)
        self.motion.finished.connect(self._motion_finished)
        self.on_motion_end: Callable[[], None] | None = None
        self.safety = QTimer(self, singleShot=True, interval=SAFETY_MS, timeout=self.finish)
        self.safety.start()

    def set_cover(self, pixmap: QPixmap, rect: QRectF) -> None:
        self.cover, self.cover_rect = pixmap, rect

    def set_window(self, image: QImage, rect: QRectF, anchor: Callable[[], QRectF | None]) -> None:
        self.image, self.window_rect, self.anchor = image, rect, anchor
        self.icon_rect = anchor() or self.icon_rect
        size = self.size()
        self.layer = QImage(size.width(), size.height(), QImage.Format_ARGB32_Premultiplied)

    def present(self) -> None:
        self.show()
        self.repaint()

    def animate(self, mode: str, start: float, end: float, duration: int, curve: QEasingCurve.Type,
                on_end: Callable[[], None] | None = None) -> None:
        self.mode = mode
        self.on_motion_end = on_end
        self.motion.stop()
        self.motion.setStartValue(start)
        self.motion.setEndValue(end)
        self.motion.setDuration(duration)
        self.motion.setEasingCurve(curve)
        self.motion.start()

    def crossfade(self) -> None:
        self.animate("fade", 1.0, 0.0, CROSSFADE_MS, QEasingCurve.OutCubic, self.finish)

    def _frame(self, value) -> None:
        value = float(value)
        if self.mode == "fade":
            self.opacity = value
        else:
            self.progress = value
            icon = self.anchor()
            if icon is not None and icon.isValid():
                self.icon_rect = icon
            if self.mode == "close":
                self.image_opacity = 1.0 - _clamp((value - 0.15) / 0.85)
            else:
                self.image_opacity = 1.0 - 0.9 * _clamp((value - 0.72) / 0.28)
        self.update()

    def _motion_finished(self) -> None:
        callback, self.on_motion_end = self.on_motion_end, None
        if callback is not None:
            callback()

    def finish(self) -> None:
        if self.done:
            return
        self.done = True
        self.motion.stop()
        self.safety.stop()
        self.hide()
        # A captura da janela e a camada da animação ocupam vários MB: soltam já,
        # sem esperar o deleteLater.
        self.image = self.layer = self.cover = None
        self.finished.emit()
        self.deleteLater()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setOpacity(self.opacity)
        painter.translate(-self.origin)
        if self.cover is not None:
            painter.drawPixmap(self.cover_rect, self.cover, QRectF(self.cover.rect()))
        if self.image is None or self.image_opacity <= 0.01:
            return
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.setOpacity(self.opacity * self.image_opacity)
        source_w, source_h = self.image.width(), self.image.height()
        if self.mode == "close":
            scale = 1.0 - 0.62 * _smooth(self.progress)
            pull = _smooth(self.progress) * 0.55
            target = QRectF(self.window_rect)
            target.setSize(self.window_rect.size() * scale)
            center = self.window_rect.center()
            target.moveCenter(center + (self.icon_rect.center() - center) * pull)
            painter.drawImage(target, self.image, QRectF(0, 0, source_w, source_h))
            return
        if self.progress <= 0.001:
            painter.drawImage(self.window_rect, self.image, QRectF(0, 0, source_w, source_h))
            return
        rows = max(24, min(240, int(self.window_rect.height() / 3)))
        edges = genie_rows(self.window_rect, self.icon_rect, self.progress, rows)
        self._paint_genie(painter, edges, source_w, source_h)

    def _paint_genie(self, painter: QPainter, edges: list[tuple[float, float, float, float]],
                     source_w: int, source_h: int) -> None:
        # As faixas da imagem cobrem a forma com folga; a máscara suavizada recorta a borda exata.
        lefts = [left for _, left, _, _ in edges]
        rights = [right for _, _, right, _ in edges]
        bounds = QRectF(min(lefts), edges[0][0], max(rights) - min(lefts), edges[-1][0] - edges[0][0])
        local = bounds.translated(-self.origin).toAlignedRect().adjusted(-2, -2, 2, 2).intersected(
            self.layer.rect())
        if local.isEmpty():
            return
        layer = QPainter(self.layer)
        layer.setCompositionMode(QPainter.CompositionMode_Source)
        layer.fillRect(local, Qt.transparent)
        layer.setCompositionMode(QPainter.CompositionMode_SourceOver)
        layer.setRenderHint(QPainter.SmoothPixmapTransform)
        layer.translate(-self.origin)
        for (y0, left0, right0, v0), (y1, left1, right1, v1) in zip(edges, edges[1:]):
            left, right = (left0 + left1) / 2 - 0.75, (right0 + right1) / 2 + 0.75
            target = QRectF(left, y0, right - left, y1 - y0 + 0.6)
            layer.drawImage(target, self.image, QRectF(0, v0 * source_h, source_w, (v1 - v0) * source_h))
        outline = QPolygonF([QPointF(left, y) for y, left, _, _ in edges]
                            + [QPointF(right, y) for y, _, right, _ in reversed(edges)])
        outside = QPainterPath()
        outside.setFillRule(Qt.OddEvenFill)
        outside.addRect(QRectF(local).translated(self.origin))
        outside.addPolygon(outline)
        layer.setCompositionMode(QPainter.CompositionMode_DestinationOut)
        layer.setRenderHint(QPainter.Antialiasing)
        layer.setPen(Qt.NoPen)
        layer.setBrush(Qt.white)
        layer.drawPath(outside)
        layer.end()
        painter.drawImage(QPointF(local.topLeft()) + self.origin, self.layer, QRectF(local))


class WindowGenie(QObject):
    """Coordena uma animação por vez e devolve as janelas ao normal mesmo se algo falhar."""

    def __init__(self, enabled: Callable[[], bool]) -> None:
        super().__init__()
        self.enabled = enabled
        self.overlay: GenieOverlay | None = None
        self.job: _SnapshotJob | None = None
        self.token = 0
        self.quiet: set[int] = set()
        self.watch = QTimer(self, interval=LAUNCH_POLL_MS, timeout=self._poll_launch)
        self.watch_state: tuple[Callable[[int], bool], Callable[[], QRectF | None], QPixmap, QScreen, float] | None = None
        self.snapshot_timeout = QTimer(self, singleShot=True, interval=SNAPSHOT_WAIT_MS,
                                       timeout=self._snapshot_late)
        self.pending_fallback: Callable[[], None] | None = None

    # ---- ciclo de vida ----------------------------------------------------
    def cancel(self) -> None:
        self.token += 1
        self.watch.stop()
        self.watch_state = None
        self.snapshot_timeout.stop()
        fallback, self.pending_fallback = self.pending_fallback, None
        if fallback is not None:
            fallback()
        self.job = None
        if self.overlay is not None and isValid(self.overlay):
            self.overlay.finish()
        self.overlay = None
        self._restore_transitions()

    def shutdown(self) -> None:
        self.cancel()

    def _restore_transitions(self) -> None:
        for hwnd in self.quiet:
            set_native_transitions(hwnd, True)
        self.quiet.clear()

    def _quiet(self, hwnd: int) -> None:
        set_native_transitions(hwnd, False)
        self.quiet.add(hwnd)

    def _overlay(self, bounds: QRectF, screen: QScreen) -> GenieOverlay:
        overlay = GenieOverlay(bounds.adjusted(-2, -2, 2, 2), screen)
        token = self.token
        overlay.finished.connect(lambda: self._overlay_finished(token))
        self.overlay = overlay
        return overlay

    def _overlay_finished(self, token: int) -> None:
        release_memory()
        if token == self.token:
            self.overlay = None
            self._restore_transitions()

    def _snapshot(self, hwnd: int, handler: Callable[[Snapshot | None], None],
                  fallback: Callable[[], None]) -> None:
        token = self.token
        job = _SnapshotJob(hwnd)
        self.job = job
        self.pending_fallback = fallback

        def deliver(result: Snapshot | None) -> None:
            if token != self.token or self.job is not job:
                return
            self.job = None
            self.snapshot_timeout.stop()
            self.pending_fallback = None
            handler(result)

        job.done.connect(deliver)
        self.snapshot_timeout.start()
        job.start()

    def _snapshot_late(self) -> None:
        self.job = None
        fallback, self.pending_fallback = self.pending_fallback, None
        if fallback is not None:
            fallback()

    # ---- minimizar --------------------------------------------------------
    def minimize(self, hwnd: int, anchor: Callable[[], QRectF | None]) -> None:
        self.cancel()

        def plain() -> None:
            _user32.ShowWindowAsync(hwnd, SW_MINIMIZE)

        if not self.enabled():
            plain()
            return
        self._snapshot(hwnd, lambda snap: self._play_minimize(hwnd, anchor, snap, plain), plain)

    def _play_minimize(self, hwnd: int, anchor: Callable[[], QRectF | None], snap: Snapshot | None,
                       plain: Callable[[], None]) -> None:
        placed = logical_rect(snap.frame) if snap is not None else None
        icon = anchor()
        if placed is None or icon is None:
            plain()
            return
        window, screen = placed
        overlay = self._overlay(window.united(icon), screen)
        overlay.set_window(snap.image, window, anchor)
        overlay.present()
        self._quiet(hwnd)
        plain()
        overlay.animate("genie", 0.0, 1.0, MINIMIZE_MS, QEasingCurve.InOutCubic, overlay.finish)

    # ---- fechar -----------------------------------------------------------
    def close(self, hwnd: int, anchor: Callable[[], QRectF | None], close_window: Callable[[int], None]) -> None:
        self.cancel()
        if not self.enabled():
            close_window(hwnd)
            return
        self._snapshot(hwnd, lambda snap: self._play_close(hwnd, anchor, snap, close_window),
                       lambda: close_window(hwnd))

    def _play_close(self, hwnd: int, anchor: Callable[[], QRectF | None], snap: Snapshot | None,
                    close_window: Callable[[int], None]) -> None:
        placed = logical_rect(snap.frame) if snap is not None else None
        icon = anchor()
        if placed is None or icon is None:
            close_window(hwnd)
            return
        window, screen = placed
        overlay = self._overlay(window.united(icon), screen)
        overlay.set_window(snap.image, window, anchor)
        overlay.present()
        close_window(hwnd)
        overlay.animate("close", 0.0, 1.0, CLOSE_MS, QEasingCurve.InCubic, overlay.finish)

    # ---- restaurar --------------------------------------------------------
    def restore(self, hwnd: int, anchor: Callable[[], QRectF | None], activate: Callable[[int], None]) -> None:
        self.cancel()
        icon = anchor()
        background = self._grab_for(hwnd) if self.enabled() and icon is not None else None
        if background is None:
            activate(hwnd)
            return
        pixmap, screen = background
        self._quiet(hwnd)
        activate(hwnd)
        frame = window_frame(hwnd)
        placed = logical_rect(frame) if frame is not None else None
        if placed is None or placed[1].name() != screen.name():
            self._restore_transitions()
            return
        self._expand(hwnd, placed[0], screen, pixmap, anchor)

    def _grab_for(self, hwnd: int) -> tuple[QPixmap, QScreen] | None:
        monitor = _user32.MonitorFromWindow(hwnd, 2)
        info = desktop_menu.MonitorInfo(size=ctypes.sizeof(desktop_menu.MonitorInfo))
        if not monitor or not _user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return None
        screen = next((screen for screen in QGuiApplication.screens() if screen.name() == info.device), None)
        return (screen.grabWindow(0), screen) if screen is not None else None

    def _expand(self, hwnd: int, window: QRectF, screen: QScreen, background: QPixmap,
                anchor: Callable[[], QRectF | None]) -> None:
        icon = anchor()
        if icon is None:
            return
        overlay = self._overlay(window.united(icon), screen)
        geometry = QRectF(screen.geometry())
        ratio = background.devicePixelRatio()
        cover = window.intersected(geometry)
        source = QRectF((cover.x() - geometry.x()) * ratio, (cover.y() - geometry.y()) * ratio,
                        cover.width() * ratio, cover.height() * ratio)
        overlay.set_cover(background.copy(source.toAlignedRect()), cover)
        overlay.present()

        def play(snap: Snapshot | None) -> None:
            if snap is None or not isValid(overlay):
                if isValid(overlay):
                    overlay.crossfade()
                return
            overlay.set_window(snap.image, window, anchor)
            overlay.progress = 1.0
            overlay.animate("genie", 1.0, 0.0, OPEN_MS, QEasingCurve.OutCubic, overlay.crossfade)

        self._snapshot(hwnd, play, lambda: overlay.crossfade() if isValid(overlay) else None)

    # ---- abrir ------------------------------------------------------------
    def watch_launch(self, is_new_window: Callable[[int], bool], anchor: Callable[[], QRectF | None],
                     screen: QScreen) -> None:
        self.cancel()
        if not self.enabled() or anchor() is None:
            return
        self.watch_state = (is_new_window, anchor, screen.grabWindow(0), screen, time.monotonic())
        self.watch.start()

    def _poll_launch(self) -> None:
        if self.watch_state is None:
            self.watch.stop()
            return
        is_new_window, anchor, background, screen, started = self.watch_state
        if time.monotonic() - started > LAUNCH_WATCH_SECS:
            self.watch.stop()
            self.watch_state = None
            return
        hwnd = _user32.GetForegroundWindow()
        if not hwnd or not is_new_window(hwnd):
            return
        self.watch.stop()
        self.watch_state = None
        frame = window_frame(hwnd)
        placed = logical_rect(frame) if frame is not None else None
        if placed is None or placed[1].name() != screen.name():
            return
        self._expand(hwnd, placed[0], screen, background, anchor)

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tests.support import dock


class WorkAreaTests(unittest.TestCase):
    def setUp(self):
        self.bar = Mock(appbar_rect=(0, 0, 1920, 38), fit_attempts={}, pending_windows=set())
        self.bar.bar_monitor_info.return_value = SimpleNamespace(
            rcMonitor=dock.wintypes.RECT(0, 0, 1920, 1080),
            rcWork=dock.wintypes.RECT(0, 38, 1920, 1080))
        self.bar.winId.return_value = 1
        self.user = Mock()
        self.user.IsIconic.return_value = self.user.IsZoomed.return_value = False
        self.user.GetWindowLongPtrW.side_effect = lambda h, index: (
            self.style if index == dock.GWL_STYLE else 0)
        self.user.GetWindowRect.side_effect = self.get_rect
        self.user.MonitorFromWindow.return_value = 1
        self.style = dock.WS_CAPTION
        self.rect = (100, -10, 500, 390)
        self.frame = self.rect
        dwm = Mock()
        dwm.DwmGetWindowAttribute.side_effect = self.get_frame
        change = patch.multiple(dock, user32=self.user, dwmapi=dwm, window_pid=lambda h: -1,
                                window_class=lambda h: "Test", is_capture_layer=lambda *a: False)
        change.start()
        self.addCleanup(change.stop)

    def get_rect(self, hwnd, ptr):
        ptr._obj.left, ptr._obj.top, ptr._obj.right, ptr._obj.bottom = self.rect
        return True

    def get_frame(self, hwnd, attribute, ptr, size):
        if attribute == 9:
            ptr._obj.left, ptr._obj.top, ptr._obj.right, ptr._obj.bottom = self.frame
        return 0

    def fit(self):
        dock.TopBar.fit_window_under_bar(self.bar, 42)

    def test_restored_keeps_size(self):
        self.fit()
        args = self.user.SetWindowPos.call_args.args
        self.assertEqual(args[2:6], (100, 38, 400, 400))
        self.assertTrue(args[-1] & dock.SWP_NOSIZE)

    def test_maximized_invisible_border(self):
        self.user.IsZoomed.return_value = True
        self.rect = (-8, -8, 1928, 1088)
        self.frame = (0, 0, 1920, 1080)
        self.fit()
        self.assertEqual(self.user.SetWindowPos.call_args.args[2:6], (-8, 30, 1936, 1058))

    def test_borderless_snap(self):
        self.style = dock.WS_THICKFRAME
        self.frame = self.rect = (0, 0, 960, 1080)
        self.fit()
        self.assertEqual(self.user.SetWindowPos.call_args.args[2:6], (0, 38, 960, 1042))

    def test_fullscreen(self):
        self.style = dock.WS_THICKFRAME
        self.frame = self.rect = (0, 0, 1920, 1080)
        self.fit()
        self.user.SetWindowPos.assert_not_called()

    def test_other_monitor(self):
        self.user.MonitorFromWindow.side_effect = [2, 1]
        self.fit()
        self.user.SetWindowPos.assert_not_called()

    def test_drag_and_repeated_events(self):
        for _ in range(500):
            dock.TopBar.queue_window(self.bar, None, 0x800B, 42, 0, 0, 0, 0)
        self.user.GetAsyncKeyState.return_value = 0x8000
        dock.TopBar.flush_windows(self.bar)
        self.bar.fit_window_under_bar.assert_not_called()
        self.user.GetAsyncKeyState.return_value = 0
        dock.TopBar.flush_windows(self.bar)
        self.bar.fit_window_under_bar.assert_called_once_with(42)

    def test_repeated_refusal_is_rate_limited(self):
        with patch.object(dock.time, "monotonic", return_value=100) as clock:
            for _ in range(12):
                self.fit()
            self.assertEqual(self.user.SetWindowPos.call_count, 4)
            clock.return_value = 103
            self.fit()
            self.assertEqual(self.user.SetWindowPos.call_count, 5)

    def test_minimized_or_child(self):
        self.user.IsIconic.return_value = True
        self.fit()
        self.user.IsIconic.return_value = False
        self.style |= 0x40000000
        self.fit()
        self.user.SetWindowPos.assert_not_called()

    def test_visible_frame_already_clear(self):
        self.rect = (0, 30, 600, 550)
        self.frame = (8, 38, 592, 542)
        self.fit()
        self.user.SetWindowPos.assert_not_called()

    def test_capture_overlay(self):
        with patch.object(dock, "is_capture_layer", return_value=True):
            self.fit()
        self.user.SetWindowPos.assert_not_called()

class RemoteDesktopTests(unittest.TestCase):
    def setUp(self):
        self.user = Mock()
        self.user.IsIconic.return_value = False
        self.user.GetAncestor.return_value = 42
        self.user.GetWindowLongPtrW.return_value = 0x160A0100
        self.user.GetWindowRect.side_effect = self.get_rect
        self.bounds = dock.wintypes.RECT(0, 0, 1920, 1080)
        self.rect = (0, 0, 1920, 1080)
        change = patch.multiple(dock, user32=self.user, window_class=lambda h: "TscShellContainerClass")
        change.start()
        self.addCleanup(change.stop)

    def get_rect(self, hwnd, ptr):
        ptr._obj.left, ptr._obj.top, ptr._obj.right, ptr._obj.bottom = self.rect
        return True

    def test_visible_remote_session_without_focus(self):
        self.assertEqual(dock.visible_rdp_fullscreen(self.bounds), 42)
        self.user.GetForegroundWindow.assert_not_called()
        self.user.GetAncestor.assert_called_once_with(self.user.WindowFromPoint.return_value, 2)

    def test_windowed_or_minimized(self):
        self.rect = (0, 38, 1920, 1080)
        self.assertIsNone(dock.visible_rdp_fullscreen(self.bounds))
        self.rect = (0, 0, 1920, 1080)
        self.user.GetWindowLongPtrW.return_value = 0x16CF0100
        self.assertIsNone(dock.visible_rdp_fullscreen(self.bounds))
        self.user.GetWindowLongPtrW.return_value = 0x160A0100
        self.user.IsIconic.return_value = True
        self.assertIsNone(dock.visible_rdp_fullscreen(self.bounds))

    def test_monitor_replaced_during_fullscreen(self):
        bar = Mock()
        bar.winId.return_value = 99
        bar.screen = None
        bar.isVisible.return_value = True
        with patch.object(dock, "foreground_fullscreen", return_value=42), patch.object(dock, "log"):
            dock.TopBar.follow_fullscreen(bar)
        bar.follow_screen.assert_called_once_with(bar.group.top_bar_screen.return_value)
        bar.hide.assert_called_once()
        self.user.ShowWindow.assert_called_once_with(99, 0)

    def test_return_to_windowed(self):
        bar = Mock()
        bar.winId.return_value = 99
        bar.isVisible.return_value = False
        self.user.GetForegroundWindow.return_value = 42
        self.rect = (100, 100, 800, 600)
        with patch.object(dock, "isValid", return_value=True), patch.object(dock, "window_pid", return_value=-1), \
                patch.object(dock, "foreground_fullscreen", return_value=None), patch.object(dock, "QTimer"):
            dock.TopBar.follow_fullscreen(bar)
        bar.show.assert_called_once()

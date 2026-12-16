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

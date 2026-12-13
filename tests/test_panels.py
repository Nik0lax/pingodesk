import unittest
from unittest.mock import Mock, patch

from tests.support import Bar, dock, empty_agenda, today
from PySide6.QtCore import Qt


class CalendarTests(unittest.TestCase):
    def setUp(self):
        agenda = empty_agenda()
        agenda.add(today(), "08:00", "Academia")
        agenda.add(today(), "19:00", "Jantar")
        self.bar = Bar(agenda=agenda)
        self.popup = dock.CalendarPopup(self.bar)

    def test_cells_do_not_zoom_with_height(self):
        self.popup.resize(self.popup.panel_width, 300)
        small = self.popup.cell_size()
        self.popup.resize(self.popup.panel_width, 700)
        self.assertEqual(self.popup.cell_size(), small)

    def test_done_and_reopen(self):
        entry = self.popup.day_entries()[0]
        self.popup.toggle_done(entry)
        self.assertEqual(self.popup.day_entries()[0]["done"], today().toString(Qt.ISODate))
        self.popup.toggle_done(self.popup.day_entries()[0])
        self.assertEqual(self.popup.day_entries()[0]["done"], "")

    def test_remove_can_be_undone(self):
        self.popup.remove_entry(self.popup.day_entries()[1])
        self.popup.finish_remove()
        self.assertEqual([e["title"] for e in self.popup.day_entries()], ["Academia"])
        self.popup.undo_remove()
        self.assertEqual([e["title"] for e in self.popup.day_entries()], ["Academia", "Jantar"])

    def test_repeat_list(self):
        self.popup.set_repeat("weekly")
        self.assertEqual(self.popup.repeat_button.currentData(), "weekly")
        self.assertEqual(self.popup.repeat_button.count(), len(dock.APPOINTMENT_REPEAT_CHOICES))


class BluetoothTests(unittest.TestCase):
    def setUp(self):
        self.bar = Bar()
        self.bar.bluetooth_snapshot = {"enabled": True, "available": True, "controllable": True, "devices": []}
        self.popup = dock.BluetoothPopup(self.bar)

    def detail(self, **device):
        device = dict({"id": "a", "connected": False, "paired": False}, **device)
        return self.popup.device_detail(device, self.popup.device_state(device))

    def test_details(self):
        self.assertEqual(self.detail()[0], "Disponível para parear")
        self.assertEqual(self.detail(paired=True)[0], "Pareado · não conectado")
        self.assertEqual(self.detail(paired=True, connected=True, battery=80),
                         ("Conectado · 80%", self.popup.secondary))
        self.assertEqual(self.detail(paired=True, connected=True, battery=15),
                         ("Conectado · 15%", self.popup.alert))

    def test_busy_and_failed_states(self):
        self.bar.bluetooth_action, self.bar.bluetooth_target = "pair", "a"
        self.assertEqual(self.detail()[0], "Pareando… confirme no acessório")
        self.bar.bluetooth_action = ""
        self.popup.failed.add("a")
        self.assertEqual(self.detail()[0], "Não pareou · tente de novo")


class WifiTests(unittest.TestCase):
    def test_signal_words(self):
        self.assertEqual(dock.wifi_signal_words(90), "sinal forte")
        self.assertEqual(dock.wifi_signal_words(50), "sinal bom")
        self.assertEqual(dock.wifi_signal_words(10), "sinal fraco")
        self.assertEqual(dock.wifi_signal_words(None), "")

    def test_first_connection_saves_profile_in_manual_and_automatic_modes(self):
        for automatic in (False, True):
            with self.subTest(automatic=automatic):
                xml = dock.temporary_wifi_profile(
                    "Teste", b"Teste", "WPA2PSK", "AES", "senha-ficticia", automatic
                )
                self.assertIn(f"<connectionMode>{'auto' if automatic else 'manual'}</connectionMode>", xml)
                popup = Mock(connection_attempt=(1, bytes(16), "Teste", xml, 0))
                with patch.object(dock.wlanapi, "WlanSetProfile", return_value=0) as save, \
                        patch.object(dock, "available_wifi_details", return_value={}):
                    dock.NetworkPopup.finish_connection(popup, True)
                self.assertEqual(save.call_args.args[:6], (1, bytes(16), dock.WLAN_PROFILE_USER, xml, None, False))
                popup.notify.assert_called_once_with("Conectado a Teste.", "success")

    def test_failed_connection_does_not_save_profile(self):
        popup = Mock(connection_attempt=(1, bytes(16), "Teste", "profile", 0))
        with patch.object(dock.wlanapi, "WlanSetProfile") as save:
            dock.NetworkPopup.finish_connection(popup, False)
        save.assert_not_called()


class DownloaderTests(unittest.TestCase):
    def setUp(self):
        import video_download
        self.vd = video_download

    def test_format_prefers_h264_when_merging(self):
        self.assertTrue(self.vd.format_for("720", True).startswith("bv*[vcodec^=avc1][height<=720]+ba[ext=m4a]"))
        self.assertEqual(self.vd.format_for("audio", True), "ba[ext=m4a]/ba/b")
        self.assertNotIn("+", self.vd.format_for("best", False))

    def test_version_order(self):
        self.assertGreater(self.vd.version_key("2026.11.20"), self.vd.version_key("2026.9.1"))

    def test_bundled_ffmpeg_present(self):
        self.assertIsNotNone(self.vd.ffmpeg_path())


if __name__ == "__main__":
    unittest.main()

import time
import unittest

from tests.support import Bar, dock


class StatsTests(unittest.TestCase):
    def test_cpu_percent(self):
        self.assertEqual(dock.cpu_percent((100, 1000), (150, 1100)), 50)
        self.assertIsNone(dock.cpu_percent(None, (1, 2)))
        self.assertIsNone(dock.cpu_percent((1, 5), (1, 5)))

    def test_real_readings(self):
        idle, total = dock.cpu_times()
        self.assertGreater(total, idle)
        used, total = dock.memory_usage()
        self.assertTrue(0 < used < total)

    def test_gigabytes_uses_comma(self):
        self.assertEqual(dock.gigabytes(8 * 1024 ** 3), "8,0")


class WeatherParsingTests(unittest.TestCase):
    def test_place(self):
        data = {"results": [{"name": "Curitiba", "admin1": "Paraná", "latitude": -25.4, "longitude": -49.2}]}
        self.assertEqual(dock.parse_place(data)["name"], "Curitiba")
        self.assertIsNone(dock.parse_place({}))
        self.assertIsNone(dock.parse_place({"results": [{"name": "x"}]}))

    def test_forecast(self):
        data = {"current": {"temperature_2m": 23.6, "weather_code": 61},
                "daily": {"temperature_2m_max": [27.2], "temperature_2m_min": [18.9]}}
        self.assertEqual(dock.parse_forecast(data), {"temperature": 24, "code": 61, "high": 27, "low": 19})
        self.assertEqual(dock.parse_forecast({"current": {"temperature_2m": 10, "weather_code": 0}})["high"], None)
        self.assertIsNone(dock.parse_forecast({}))

    def test_descriptions(self):
        self.assertEqual(dock.weather_description(0)[0], "Céu limpo")
        self.assertEqual(dock.weather_description(95)[0], "Tempestade")
        self.assertEqual(dock.weather_description(1234)[0], "Tempo instável")


class ControlCenterWidgetTests(unittest.TestCase):
    def setUp(self):
        self.bar = Bar()
        self.center = dock.ControlCenter(self.bar)

    def tearDown(self):
        self.center.deleteLater()
        self.bar.deleteLater()

    def test_widget_sections_exist_and_can_be_hidden(self):
        for name in ("Desempenho", "Clima"):
            self.assertIn(name, self.center.sections)
        self.bar.group.cfg["control_center_hidden"] = ["Clima"]
        self.center.restore_sections()
        self.assertTrue(self.center.sections["Clima"].isHidden())

    def test_stats_fill_labels(self):
        self.center.cpu_sample = dock.cpu_times()
        time.sleep(0.2)
        self.center.update_stats()
        self.assertRegex(self.center.cpu_label.text(), r"^\d+%$")
        self.assertRegex(self.center.memory_label.text(), r"GB · \d+%$")

    def test_weather_without_city(self):
        self.center.refresh_weather()
        self.assertFalse(self.center.weather_loading)
        self.assertIn("Defina sua cidade", self.center.weather_detail.text())
        self.assertEqual(self.center.city_button.text(), "Definir cidade")

    def test_weather_result_is_saved_and_shown(self):
        place = {"name": "Curitiba", "region": "Paraná", "latitude": -25.4, "longitude": -49.2}
        self.center.edit_city()
        self.center.weather_received(place, {"temperature": 18, "code": 3, "high": 27, "low": 17}, "")
        self.assertEqual(self.bar.group.cfg["weather_place"], place)
        self.assertEqual(self.bar.group.saved, 1)
        self.assertEqual(self.center.weather_temperature.text(), "18°")
        self.assertIn("Nublado", self.center.weather_detail.text())
        self.assertTrue(self.center.city_field.isHidden())
        self.assertEqual(self.center.city_button.text(), "Trocar cidade")

    def test_city_not_found_keeps_field_open(self):
        self.center.edit_city()
        self.center.city_input.setText("Cidadeinexistente")
        self.center.weather_received(None, None, "Cidade não encontrada.")
        self.assertFalse(self.center.city_field.isHidden())
        self.assertEqual(self.center.weather_detail.text(), "Cidade não encontrada.")
        self.assertNotIn("weather_place", self.bar.group.cfg)


if __name__ == "__main__":
    unittest.main()


class NoScrollTests(unittest.TestCase):
    def test_everything_fits_without_scroll(self):
        center = dock.ControlCenter(Bar())
        center.sync_scrollbar()
        self.assertEqual(center.scroll.verticalScrollBarPolicy(), dock.Qt.ScrollBarAlwaysOff)
        self.assertNotIn("Próximo compromisso", center.sections)

import unittest

from tests.support import QDate, dock, empty_agenda, today
from PySide6.QtCore import Qt


class AgendaTests(unittest.TestCase):
    def setUp(self):
        self.agenda = empty_agenda()

    def test_add_sorts_by_date_and_time(self):
        day = today()
        self.agenda.add(day, "15:00", "Tarde")
        self.agenda.add(day, "08:00", "Manhã")
        self.agenda.add(day, "", "Dia todo")
        self.assertEqual([e["title"] for e in self.agenda.on(day)], ["Dia todo", "Manhã", "Tarde"])

    def test_repetitions(self):
        monday = QDate(2026, 12, 7)
        self.agenda.add(monday, "09:00", "Diário", "daily")
        self.agenda.add(monday, "10:00", "Útil", "weekdays")
        self.agenda.add(monday, "11:00", "Semanal", "weekly")
        saturday, next_monday = monday.addDays(5), monday.addDays(7)
        self.assertEqual([e["title"] for e in self.agenda.on(saturday)], ["Diário"])
        self.assertEqual([e["title"] for e in self.agenda.on(next_monday)], ["Diário", "Útil", "Semanal"])
        self.assertEqual(self.agenda.on(monday.addDays(-1)), [])

    def test_monthly_falls_on_last_day_of_short_month(self):
        self.agenda.add(QDate(2026, 1, 31), "", "Fechamento", "monthly")
        self.assertEqual(len(self.agenda.on(QDate(2026, 2, 28))), 1)
        self.assertEqual(len(self.agenda.on(QDate(2026, 2, 27))), 0)

    def test_complete_and_reopen(self):
        day = today()
        self.agenda.add(day, "09:00", "Tarefa")
        entry_id = self.agenda.entries[0]["id"]
        key = day.toString(Qt.ISODate)
        self.agenda.complete(entry_id, key)
        self.assertEqual(self.agenda.on(day)[0]["done"], key)
        self.agenda.reopen(entry_id)
        self.assertEqual(self.agenda.on(day)[0]["done"], "")

    def test_remove_and_restore(self):
        day = today()
        self.agenda.add(day, "09:00", "Volta")
        entry = dict(self.agenda.entries[0])
        self.agenda.remove(entry["id"])
        self.assertEqual(self.agenda.entries, [])
        self.agenda.restore(entry)
        self.assertEqual(self.agenda.entries[0]["title"], "Volta")



if __name__ == "__main__":
    unittest.main()

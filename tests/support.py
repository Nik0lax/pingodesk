"""Base comum dos testes: importa o dock sem tocar nos dados reais do usuário."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.argv = sys.argv[:1]

import dock  # noqa: E402
from PySide6.QtCore import QDate, QObject  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

dock.DATA_WRITES_LOCKED = True
dock.Agenda.save = lambda self: None  # nunca grava no agenda.json real
app = QApplication.instance() or QApplication([])


def empty_agenda():
    agenda = dock.Agenda.__new__(dock.Agenda)
    QObject.__init__(agenda)
    agenda.entries = []
    return agenda


class Group:
    def __init__(self):
        self.cfg = {}
        self.saved = 0

    def save(self):
        self.saved += 1


class Bar(QWidget):
    """Barra falsa com só o que os painéis usam."""

    def __init__(self, surface="dock-dark", agenda=None):
        super().__init__()
        self.surface = surface
        self.group = Group()
        self.agenda = agenda if agenda is not None else empty_agenda()
        self.controls = self
        self.bluetooth_snapshot = {}
        self.bluetooth_action = ""
        self.bluetooth_target = ""

    def effective_surface(self):
        return self.surface

    def apply_popup_surface(self, popup):
        pass

    def query_bluetooth(self, *_args):
        pass

    def open_taskbar_action(self, *_args):
        pass


def today():
    return QDate.currentDate()

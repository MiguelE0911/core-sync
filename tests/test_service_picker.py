"""Selector de servicios: filtra, marca y devuelve los nombres con su capitalización real."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from ui.service_picker import ServicePicker

ROWS = [
    {"nombre": "sshd", "mostrar": "OpenSSH SSH Server", "estado": "Running", "inicio": "Automatic"},
    {"nombre": "Spooler", "mostrar": "Cola de impresión", "estado": "Running", "inicio": "Automatic"},
    {"nombre": "W32Time", "mostrar": "Hora de Windows", "estado": "Stopped", "inicio": "Manual"},
]


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_preselected_and_filter(app):
    d = ServicePicker(None, ROWS, ["sshd", "spooler"])
    assert d.selected_names() == ["Spooler", "sshd"]            # capitalización real, no la escrita
    d.search.setText("hora")
    assert d.table.rowCount() == 1 and d.table.item(0, 0).text() == "W32Time"
    d.table.item(0, 0).setCheckState(Qt.CheckState.Checked)
    d.search.setText("")
    assert d.selected_names() == ["Spooler", "sshd", "W32Time"]  # lo marcado sobrevive al filtro


def test_manual_names_and_validation(app):
    d = ServicePicker(None, ROWS, ["MiServicio"])
    assert "MiServicio" in d.selected_names()                    # no está en la lista pero se conserva
    d.manual.setText("Otro.Servicio"); d._add_manual()
    assert "Otro.Servicio" in d.selected_names()
    d.manual.setText("mal nombre; Stop-Computer"); d._add_manual()
    assert "mal nombre; Stop-Computer" not in d.selected_names() and "no válido" in d.count.text()
    d._clear()
    assert d.selected_names() == []

"""La interfaz de Archivos responde a los BOTONES (no solo a las operaciones): pulsar, entrar, subir y devolver."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QApplication

from ui import dialogs
from ui.files_page import BackupTab, RevealedTab
from tests.test_files_local import make_session, root


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def s(tmp_path, local_ps):
    return make_session(tmp_path, local_ps)


def settle(app, section) -> None:
    pool = QThreadPool.globalInstance()
    for _ in range(3000):
        app.processEvents(); pool.waitForDone(20); app.processEvents()
        if not section._busy and pool.activeThreadCount() == 0:
            break
    app.processEvents()


def names(tab) -> list[str]:
    return [tab.table.item(r, 0).text() for r in range(tab.table.rowCount())]


def test_revealed_buttons_list_enter_and_go_up(app, s, tmp_path):
    rev = tmp_path / "Entrega del curso"
    (rev / "Datos").mkdir(parents=True)
    (rev / "Datos" / "dentro.txt").write_text("x")
    (rev / "leeme.txt").write_text("y")
    tab = RevealedTab(s)
    tab.path.setText(str(rev))
    assert tab.btn_list.isEnabled()
    tab.btn_list.click()                                   # el clic entrega checked=False: no debe romper nada
    settle(app, tab)
    assert names(tab) == ["📁 Datos", "leeme.txt"], tab.info.text()
    tab._open_row(0, 0); settle(app, tab)                  # doble clic en la carpeta
    assert names(tab) == ["dentro.txt"] and tab.path.text() == str(rev / "Datos")
    assert tab.btn_up.isEnabled()
    tab.btn_up.click(); settle(app, tab)
    assert tab.path.text() == str(rev) and names(tab)[0] == "📁 Datos"


def test_backup_tab_restore_then_return_to_origin(app, s, monkeypatch):
    monkeypatch.setattr(dialogs, "confirm", lambda *a, **k: True)
    monkeypatch.setattr(dialogs, "choose", lambda *a, **k: -1)
    t = root(s) / "Temporales"
    (t / "informe.pdf").write_bytes(b"%PDF informe")
    tab = BackupTab(s)
    settle(app, tab)
    tab.folder.setCurrentIndex(tab.folder.findData("Temporales"))
    tab.btn_backup.click(); settle(app, tab); settle(app, tab)
    tab.backups.selectRow(0)
    (t / "informe.pdf").unlink()
    assert not tab.btn_return.isEnabled()
    tab.btn_restore.click(); settle(app, tab)
    assert tab.btn_return.isEnabled(), tab.result.text()
    tab.btn_return.click(); settle(app, tab)
    assert (t / "informe.pdf").read_bytes() == b"%PDF informe", tab.result.text()

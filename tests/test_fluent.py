"""Componentes Fluent: iconos, tema, chips, anillos, tabla vacía, avisos, historial con detalle y validación."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

from app.config import AppConfig, StudentConfig
from app.session import Session
from core.result import OpResult
from ui import fluent, theme, toast


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_icon_is_not_null(app):
    assert not fluent.icon("refresh").isNull()
    assert not fluent.icon("check", "#FF0000", 20, pad=6).isNull()


def test_qss_resolves_and_accent_has_contrast():
    for name in ("claro", "oscuro"):
        P = theme.make_palette(name, "#87CCAA")
        qss = theme.build_qss(P)
        assert "{P[" not in qss and "PALETTE" not in qss
        assert theme.contrast(P["accent"], P["on_accent"]) >= 4.5
        assert theme.contrast(P["accent_text"], P["card"]) >= 4.5
    assert set(theme.LIGHT) == set(theme.DARK)


def test_chip_and_status_badge_follow_state(app):
    c = fluent.Chip("x", "ok")
    ok_css = c.styleSheet()
    c.set("y", "error")
    assert c.styleSheet() != ok_css and theme.PALETTE["error"] in c.styleSheet()
    b = theme.StatusBadge(); b.set_status("verificado", "listo")
    assert theme.PALETTE["ok_bg"] in b.styleSheet() and "listo" in b.text()


def test_ring_gauge_clamps_and_colors(app):
    g = fluent.RingGauge()
    g.set_value(150); assert g.target == 100.0
    g.set_value(-5); assert g.target == 0.0
    assert fluent.gauge_color(50) == theme.PALETTE["accent"]
    assert fluent.gauge_color(75) == theme.PALETTE["warn"]
    assert fluent.gauge_color(95) == theme.PALETTE["error"]


def test_fluent_table_empty_text(app):
    from ui.widgets import make_table
    t = make_table(["A", "B"], "Pulsa X", "list")
    assert isinstance(t, fluent.FluentTable) and t.empty_text == "Pulsa X"
    t.resize(300, 200); t.grab()           # pinta sin errores vacía…
    t.setRowCount(1); t.grab()             # …y con filas


def test_toasts_stack_and_errors_stay(app):
    host_widget = QWidget(); host_widget.resize(900, 700)
    host = toast.install(host_widget)
    for i in range(5):
        toast.show("ok", f"t{i}")
    assert len(host.toasts) == toast.MAX_TOASTS
    toast.clear_all()
    err = host.show("error", "falló")
    ok = host.show("ok", "bien")
    assert not err.auto_closes and ok.auto_closes
    toast.clear_all(); assert host.toasts == []


def _session(tmp_path) -> Session:
    s = Session(AppConfig(student=StudentConfig(full_name="Ana Martínez", group="1A", student_id="AMartinez"),
                          local_dir=str(tmp_path / "local")))
    return s


def test_history_chips_filter_and_detail(app, tmp_path):
    from ui.history_page import HistoryPage
    s = _session(tmp_path)
    ok = OpResult(5, "Consultar información del sistema"); ok.executed = ok.verified = True; ok.message = "bien"
    bad = OpResult(18, "Enviar archivo a BOSGAME"); bad.error = "sin espacio"
    s.record(ok); s.record(bad)
    page = HistoryPage(s)
    assert page.table.rowCount() == 2
    page.set_kind("error")
    assert page.table.rowCount() == 1 and "Enviar" in page.table.item(0, 2).text()
    page.table.selectRow(0)
    assert page.d_labels["op_id"].text() == bad.op_id and page.d_labels["error"].text() == "sin espacio"
    page.set_kind("todos"); page.filter.setText("sistema")
    assert page.table.rowCount() == 1


def test_inline_validation_disables_save(app, tmp_path):
    from ui.connection_page import ConnectionPage
    page = ConnectionPage(_session(tmp_path))
    assert page.btn_save.isEnabled()
    page.address.setText("no es ip con espacios")
    assert not page.btn_save.isEnabled() and page.address.property("invalid")
    assert page.help["address"].isVisibleTo(page)
    page.address.setText("192.168.100.50")
    assert page.btn_save.isEnabled() and not page.address.property("invalid")
    page.student_id.setText("../malo")
    assert not page.btn_save.isEnabled()


def test_busy_button_shows_and_restores(app, tmp_path):
    from ui.widgets import ConnectedSection

    class Sec(ConnectedSection):
        def __init__(self, session):
            super().__init__(session)
            self.btn = fluent.button("Hacer", "refresh")
            self.local_buttons.append(self.btn)
            self._on_connection()

    sec = Sec(_session(tmp_path))
    original = sec.btn.icon().cacheKey()
    sec.btn.pressed.emit()
    seen = {}

    def job(session):
        seen["busy"] = sec.btn.property("busy")
        r = OpResult(16, "Explorar carpeta personal"); r.executed = r.verified = True
        return r
    sec.launch(job, on_done=lambda r: None)
    assert sec.btn.property("busy") is True
    pool = QThreadPool.globalInstance()
    for _ in range(200):
        app.processEvents(); pool.waitForDone(20)
        if not sec._busy:
            break
    app.processEvents()
    assert not sec.btn.property("busy") and sec.btn.icon().cacheKey() == original


def test_history_reload_is_fast_with_many_operations(app, tmp_path):
    """Regresión: con ResizeToContents la recarga tardaba ~30 s con 600 operaciones y congelaba la ventana."""
    import time as _t
    from records.activity import to_row
    from ui.history_page import HistoryPage
    s = _session(tmp_path)
    for _ in range(500):
        op = OpResult(16, "Explorar carpeta personal"); op.executed = op.verified = True; op.message = "x" * 60
        op.finish()
        s.log.append(to_row(op, s.session_id, "AMartinez", "Ana Martínez", "BOSGAME"))
    page = HistoryPage(s); page.resize(1200, 700)
    t0 = _t.perf_counter(); page.reload()
    assert page.table.rowCount() == 500 and _t.perf_counter() - t0 < 3.0


def test_history_reloads_are_coalesced(app, tmp_path):
    from ui.history_page import HistoryPage
    s = _session(tmp_path)
    page = HistoryPage(s); page.show()
    calls = []
    page.reload = lambda *a: calls.append(1)  # type: ignore[method-assign]
    page._reload_timer.timeout.disconnect(); page._reload_timer.timeout.connect(lambda: page.reload())
    for _ in range(5):
        s.record(OpResult(5, "Consultar información del sistema"))
    app.processEvents()
    assert calls == [] and page._reload_timer.isActive()   # agrupadas: una sola recarga al vencer el plazo

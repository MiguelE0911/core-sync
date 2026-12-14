"""Fase 9: tema claro/oscuro, panel en vivo silencioso e historial sincronizado automáticamente."""
import os
import re

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from app.config import AppConfig, StudentConfig, UiConfig
from app.session import Session
from core.result import OpResult
from ops import history, monitor
from tests.conftest import LocalPSBackend
from ui import theme


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class Backend(LocalPSBackend):
    def __init__(self, connected=True):
        self.connected = connected

    def is_connected(self):
        return self.connected


def make(tmp_path, connected=True, auto_sync=True) -> Session:
    cfg = AppConfig(student=StudentConfig(full_name="Ana Martínez", group="1A", student_id="AMartinez"),
                    local_dir=str(tmp_path / "local"), ui=UiConfig(auto_sync=auto_sync))
    s = Session(cfg)
    s.backend = Backend(connected)
    return s


# -- tema -------------------------------------------------------------------------------
def test_palettes_have_the_same_keys_and_full_qss():
    assert set(theme.LIGHT) == set(theme.DARK)
    for p in (theme.LIGHT, theme.DARK):
        qss = theme.build_qss(p)
        assert "{" in qss and "{P[" not in qss and "PALETTE" not in qss
    dark = theme.build_qss(theme.DARK)
    assert theme.DARK["bg"] in dark and theme.LIGHT["bg"] not in dark
    assert "arrow_down_claro.svg" in dark


def test_apply_theme_mutates_active_palette_and_badges(app):
    try:
        assert theme.apply_theme(app, "oscuro") == "oscuro"
        assert theme.PALETTE["bg"] == theme.DARK["bg"]
        badge = theme.StatusBadge(); badge.set_status("verificado", "ok")
        assert theme.DARK["ok"] in badge.styleSheet()
    finally:
        theme.apply_theme(app, "claro")
    assert theme.PALETTE["bg"] == theme.LIGHT["bg"]


def test_ui_config_validation():
    with pytest.raises(ValueError):
        UiConfig(theme="rosa")
    with pytest.raises(ValueError):
        UiConfig(auto_refresh_s=2)


# -- panel en vivo ----------------------------------------------------------------------------
def test_live_sample_is_not_recorded(tmp_path, local_ps):
    s = make(tmp_path)
    s.backend = local_ps
    before = len(s.log.rows())
    op = monitor.live_sample(s)
    assert op.verified, op.error
    assert 0 <= op.data["cpu"] <= 100 and op.data["ram_total"] > 0 and op.data["disco_total"] > 0
    assert len(s.log.rows()) == before


# -- historial sincronizado ---------------------------------------------------------------------
class Runner:
    def __init__(self):
        self.calls = []

    def __call__(self, fn, *args, **kw):
        self.calls.append((fn, args, kw))


def test_autosync_runs_sync_pass_after_operations(app, tmp_path):
    from ui.autosync import AutoSync
    s = make(tmp_path)
    runner = Runner()
    a = AutoSync(s, delay_ms=50, runner=runner)
    s.record(OpResult(5, "Consultar información del sistema"))
    assert a.timer.isActive() and a.pending() == 1
    a.run()
    fn, args, kw = runner.calls[0]
    assert fn is history.sync_pass and args == (s,) and kw["track"] is False
    a.run()                                   # ya hay una en curso: se repetirá al terminar, sin solaparse
    assert len(runner.calls) == 1 and a._again
    a._done({})
    assert a.timer.isActive()


def test_autosync_waits_for_connection_and_can_be_disabled(app, tmp_path):
    from ui.autosync import AutoSync
    s = make(tmp_path, connected=False)
    runner = Runner()
    a = AutoSync(s, delay_ms=50, runner=runner)
    s.record(OpResult(5, "Consultar información del sistema"))
    a.run()
    assert runner.calls == []                 # sin sesión: queda pendiente
    s2 = make(tmp_path / "b", auto_sync=False)
    a2 = AutoSync(s2, delay_ms=50, runner=runner)
    s2.record(OpResult(5, "Consultar información del sistema"))
    assert not a2.timer.isActive()


def test_sync_pass_is_serialized():
    assert history._SYNC_LOCK.acquire(blocking=False)
    history._SYNC_LOCK.release()

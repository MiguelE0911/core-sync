"""Plazos, reintentos y detección de caída de la sesión."""
import pytest

from app.config import AppConfig, ConnectionConfig
from app.session import Session
from core.result import OpResult
from ops.common import run_body
from remote.backend import RemoteError, RemoteTimeout
from tests.conftest import LocalPSBackend


class FakeBackend(LocalPSBackend):
    def __init__(self):
        self.connected = True
        self.closed = False
        self.seen: list[float] = []
        self.raises: Exception | None = None

    def is_connected(self):
        return self.connected

    def close(self):
        self.closed, self.connected = True, False

    def run_ps(self, body, timeout_s=60.0):
        self.seen.append(timeout_s)
        if self.raises:
            raise self.raises
        return super().run_ps(body, timeout_s)


def make(tmp_path, **conn) -> tuple[Session, FakeBackend]:
    s = Session(AppConfig(connection=ConnectionConfig(**conn), local_dir=str(tmp_path / "local")))
    s.backend = FakeBackend()
    return s, s.backend


def test_command_timeout_is_a_floor_and_scales(tmp_path, local_ps):
    s, b = make(tmp_path, command_timeout_s=90)
    s.run_ps("1", timeout_s=30)           # el plazo de la operación sube hasta la espera configurada
    s.run_ps("1", timeout_s=1800)         # los plazos largos se respetan
    s.timeout_scale = 2
    s.run_ps("1", timeout_s=30)
    assert b.seen == [90, 1800, 180]


def test_command_timeout_validation():
    with pytest.raises(ValueError):
        ConnectionConfig(command_timeout_s=5)
    with pytest.raises(ValueError):
        ConnectionConfig(command_timeout_s=601)


def test_run_body_marks_timeout(tmp_path):
    s, b = make(tmp_path)
    b.raises = RemoteTimeout(60)
    op = OpResult(6, "CPU")
    assert not run_body(s, op, "1")
    assert op.timed_out and op.timeout_s == 60 and "60" in op.error and op.status == "error"


def test_lost_session_notifies_once(tmp_path):
    s, b = make(tmp_path)
    lost, changed = [], []
    s.connection_lost.connect(lambda: lost.append(1))
    s.connection_changed.connect(lambda ok: changed.append(ok))
    s.connection_changed.emit(True)               # sesión abierta
    b.raises = RemoteError("Se perdió la sesión remota: [WinError 10054]")
    op = OpResult(7, "RAM")
    run_body(s, op, "1")
    assert lost == [1] and changed == [True, False] and b.closed
    run_body(s, OpResult(7, "RAM"), "1")           # ya no se vuelve a avisar
    assert lost == [1]


def test_watchdog_detects_dropped_transport(tmp_path):
    s, b = make(tmp_path)
    lost = []
    s.connection_lost.connect(lambda: lost.append(1))
    s.connection_changed.emit(True)
    s.check_connection()
    assert not lost
    b.connected = False
    s.check_connection()
    s.check_connection()
    assert lost == [1]

"""Acción 15: plantillas del menú, comprobación de cierre, evidencias y ciclo."""
import subprocess
import sys
from pathlib import Path

import pytest

from app.config import AppConfig, ConnectionConfig, LabConfig, StudentConfig
from app.session import Session
from core import netprobe
from core.integrity import sha256_file
from core.result import OpResult
from ops import evidence, port_lab

# El python.exe de un venv en Windows es un lanzador que crea un proceso hijo;
# se usa el intérprete base para que el PID devuelto sea el que escucha.
PYTHON = getattr(sys, "_base_executable", None) or sys.executable
LISTENER = ("import socket,time;s=socket.socket();s.bind(('127.0.0.1',0));s.listen();"
            "print(s.getsockname()[1],flush=True);time.sleep(120)")


@pytest.fixture
def listener():
    p = subprocess.Popen([PYTHON, "-c", LISTENER], stdout=subprocess.PIPE, text=True)
    port = int(p.stdout.readline())
    yield p, port
    p.kill()
    p.wait(10)


def make_session(tmp_path, backend, port) -> Session:
    cfg = AppConfig(connection=ConnectionConfig(address="127.0.0.1"),
                    lab=LabConfig(base_path=str(tmp_path / "Laboratorio"), tcp_range_start=max(1, port - 1),
                                  tcp_range_end=min(65535, port + 1), practice_port=port, tcp_timeout_s=0.5),
                    student=StudentConfig(full_name="Ana Martínez", group="1A", student_id="AMartinez"),
                    local_dir=str(tmp_path / "local"))
    s = Session(cfg)
    s.backend = backend
    s.remote.computer_name = "BOSGAME"
    return s


def test_menu_cycle_terminate_and_verify(tmp_path, local_ps, listener):
    proc, port = listener
    s = make_session(tmp_path, local_ps, port)
    cycle = port_lab.PortLabCycle()

    op1 = port_lab.run_option(s, 1)
    assert op1.verified, op1.error
    mine = [r for r in op1.data if r["puerto"] == port]
    assert mine and mine[0]["pid"] == proc.pid and mine[0]["practica"] and mine[0]["en_rango"]
    cycle.add(op1)
    assert cycle.done["explorado"]

    op2 = port_lab.run_option(s, 2, pid=proc.pid)
    assert op2.verified, op2.error
    assert port in op2.data["procesos"][0]["puertos"]

    # Un PID que no escucha en el puerto de práctica se rechaza y sigue vivo.
    other = subprocess.Popen([PYTHON, "-c", "import time;time.sleep(60)"])
    try:
        bad = port_lab.run_option(s, 4, pid=other.pid)
        assert bad.error and "no escucha" in bad.error
        assert other.poll() is None
    finally:
        other.kill(); other.wait(10)

    op4 = port_lab.run_option(s, 4, pid=proc.pid)
    assert op4.verified, op4.error
    proc.wait(10)
    cycle.add(op4)
    assert cycle.done["instruccion"] and proc.pid in cycle.killed_pids

    closure = port_lab.check_closure(s, recheck_s=0.5, known_pids=cycle.killed_pids)
    assert closure.verified, closure.message
    assert {p["state"] for p in closure.data["sondas"]} == {netprobe.REFUSED}
    assert not closure.data["reaparece"]
    cycle.add(closure)
    assert cycle.done["cierre"]

    # Restaurar sin evidencia de corrección está bloqueado.
    blocked = port_lab.restore_step(s, cycle)
    assert len(blocked) == 1 and blocked[0].error and not blocked[0].executed

    [ev_op] = port_lab.correction_evidence_step(s, cycle)
    assert ev_op.verified, ev_op.error
    assert cycle.can_restore()
    text = Path(ev_op.data["remote_path"]).read_text(encoding="utf-8-sig")
    assert "Stop-Process" in text and "verificar cierre" in text and s.session_id in text


def test_closure_not_verified_while_listening(tmp_path, local_ps, listener):
    _proc, port = listener
    s = make_session(tmp_path, local_ps, port)
    op = port_lab.check_closure(s, recheck_s=0.2)
    assert op.executed and not op.verified
    assert not op.data["cerrado"]


def test_pid_and_name_validation(tmp_path, local_ps):
    s = make_session(tmp_path, local_ps, 8005)
    assert port_lab.run_option(s, 4, pid=4).error
    assert port_lab.run_option(s, 4).error  # sin PID
    assert port_lab.run_option(s, 2, name="x'; Remove-Item C:\\").error
    assert port_lab.run_option(s, 3).error  # sin servicio autorizado
    assert "Stop-Service -Name $n" in port_lab.template_3("CoreSyncPractica")


def test_evidence_hash_matches(tmp_path, local_ps):
    s = make_session(tmp_path, local_ps, 8005)
    ev = evidence.save_evidence(s, "prueba", "línea 1\nlínea 2")
    assert ev.verified, ev.error
    assert Path(ev.remote_path).parent.name == "Evidencias"
    assert sha256_file(ev.remote_path) == sha256_file(ev.local_path) == ev.sha256


def test_cycle_ready_only_when_everything_passes():
    def op(name, verified=True, **params):
        o = OpResult(15, name, params=params, executed=True, verified=verified)
        return o
    ok_ev = evidence.Evidence(remote_path="r", verified=True)
    bad_ev = evidence.Evidence(error="x")

    c = port_lab.PortLabCycle()
    c.mark_initial_saved(ok_ev)
    c.add(op("Puerto de práctica · 1", opcion=1))
    c.add(op("Puerto de práctica · verificar cierre"))
    assert not c.done["cierre"]  # sin instrucción previa no cuenta
    c.add(op("Puerto de práctica · 3", opcion=3))
    c.add(op("Puerto de práctica · verificar cierre"))
    c.mark_correction_saved(ok_ev)
    assert c.can_restore()
    assert not c.finish_restore(op("comprobar restauración", verified=False), ok_ev)
    assert not c.finish_restore(op("comprobar restauración"), bad_ev)
    assert c.finish_restore(op("comprobar restauración"), ok_ev) and c.ready and not c.pending()

    # Una nueva instrucción invalida el cierre y la evidencia anteriores.
    c.add(op("Puerto de práctica · 4", opcion=4))
    assert not c.can_restore()


def test_stale_pid_message_names_current_owner(tmp_path, local_ps, listener):
    """Opción 4 con un PID que ya no existe: el mensaje dice quién ocupa ahora el puerto."""
    proc, port = listener
    s = make_session(tmp_path, local_ps, port)
    dead = subprocess.Popen([PYTHON, "-c", "pass"])
    dead.wait(10)
    bad = port_lab.run_option(s, 4, pid=dead.pid)
    assert bad.error and "ya no existe" in bad.error and str(proc.pid) in bad.error
    assert proc.poll() is None                              # el proceso real no se tocó


def test_detect_practice_pid_from_each_source(tmp_path, local_ps, listener):
    proc, port = listener
    s = make_session(tmp_path, local_ps, port)
    assert port_lab.detect_practice_pid(port_lab.run_option(s, 1), port) == proc.pid
    from ops import network
    assert port_lab.detect_practice_pid(network.scan_ports(s), port) == proc.pid
    assert port_lab.detect_practice_pid(port_lab.initial_state(s), port) == proc.pid
    assert port_lab.detect_practice_pid(OpResult(15, "x", error="fallo"), port) is None
    assert port_lab.detect_practice_pid(port_lab.run_option(s, 1), None) is None

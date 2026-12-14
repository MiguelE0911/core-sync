"""Acción 24: sincronización idempotente del historial e informe HTML."""
import csv
from pathlib import Path

import pytest

from app.config import AppConfig, LabConfig, StudentConfig
from app.session import Session
from core.integrity import sha256_file
from core.result import OpResult
from ops import history, workspace
from records.report import action_matrix
from remote.backend import RemoteError
from tests.conftest import LocalPSBackend


def make_session(tmp_path, backend) -> Session:
    cfg = AppConfig(lab=LabConfig(base_path=str(tmp_path / "Laboratorio")),
                    student=StudentConfig(full_name="Ana Martínez", group="1A", student_id="AMartinez"),
                    local_dir=str(tmp_path / "local"))
    s = Session(cfg)
    s.backend = backend
    s.remote.computer_name = "BOSGAME"
    assert workspace.prepare_workspace(s).verified
    return s


def remote_rows(s) -> list[dict]:
    with open(Path(s.personal_root) / "actividad.csv", newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def add_tricky_op(s) -> OpResult:
    op = OpResult(16, "Explorar carpeta personal", params={"carpeta": 'Año "2026", sección ñ'},
                  executed=True, verified=True, message='Archivo "a,b".txt · señal ✔')
    return s.record(op)


@pytest.fixture
def s(tmp_path, local_ps):
    return make_session(tmp_path, local_ps)


def test_sync_is_idempotent_and_roundtrips(s):
    add_tricky_op(s)
    assert len(s.log.pending_ids()) == 2
    op = history.sync_history(s)
    assert op.verified, op.error or op.message
    assert s.log.pending_ids() == []                       # incluida la fila de la propia sincronización
    local = {r["op_id"]: r for r in s.log.rows()}
    remote = {r["op_id"]: r for r in remote_rows(s)}
    assert set(remote) == set(local)
    tricky = next(r for r in remote.values() if r["accion"] == "16")
    assert tricky["mensaje"] == 'Archivo "a,b".txt · señal ✔'
    assert tricky == local[tricky["op_id"]]

    again = history.sync_history(s)                        # nada nuevo salvo su propia fila
    assert again.verified
    ids = [r["op_id"] for r in remote_rows(s)]
    assert len(ids) == len(set(ids)) == len(s.log.rows())


def test_interrupted_sync_does_not_duplicate(s):
    add_tricky_op(s)
    pending = s.log.pending_ids()
    history.sync_pass(s)
    s.log._write_pending(pending)                          # simula corte: BOSGAME las tiene, el cliente no lo supo
    op = history.sync_history(s, final_pass=False)
    assert op.verified or s.log.pending_ids() == [op.op_id]
    assert set(pending) <= set(op.data["ya_estaban"])
    ids = [r["op_id"] for r in remote_rows(s)]
    assert len(ids) == len(set(ids))


class OfflineBackend(LocalPSBackend):
    def is_connected(self):
        return False


class BrokenUpload(LocalPSBackend):
    def upload(self, *a, **k):
        raise RemoteError("Se perdió la sesión remota")


def test_offline_keeps_pending(tmp_path, local_ps):
    s = make_session(tmp_path, local_ps)
    before = set(s.log.pending_ids())
    s.backend = OfflineBackend()
    op = history.sync_history(s)
    assert op.error and "pendiente" in op.error
    assert before <= set(s.log.pending_ids())
    s.backend = BrokenUpload()
    op = history.sync_history(s)
    assert op.error and "no se perdió nada" in op.error
    s.backend = local_ps
    assert history.sync_history(s).verified and not s.log.pending_ids()


def test_header_mismatch_is_not_modified(s):
    p = Path(s.personal_root) / "actividad.csv"
    p.write_text("otra,cosa\n1,2\n", encoding="utf-8")
    op = history.sync_history(s)
    assert op.error and "encabezado" in op.error
    assert p.read_text(encoding="utf-8") == "otra,cosa\n1,2\n"
    assert s.log.pending_ids()


def test_report_local_remote_and_escaped(s):
    s.record(OpResult(9, "Consultar procesos", executed=True, error="<script>alert(1)</script>"))
    ops = history.save_history_and_report(s)
    sync_op, report = ops
    assert sync_op.verified and report.verified, report.error
    local, remote = Path(report.data["local"]), Path(report.data["remoto"])
    assert remote.parent.name == "Informes" and sha256_file(local) == sha256_file(remote)
    html = local.read_text(encoding="utf-8")
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;" in html
    assert "Ana Martínez" in html and "Matriz de las 24 acciones" in html
    assert html.count("<tr><td class='num'>") == 24
    assert not s.log.pending_ids()                         # el informe y la sincronización quedaron subidos


def test_action_matrix_states():
    rows = [{"accion": "4", "resultado": "verificado", "inicio": "2026-01-01T10:00:00", "evidencia": ""},
            {"accion": "9", "resultado": "error", "inicio": "2026-01-01T10:01:00", "evidencia": ""},
            {"accion": "14", "resultado": "ejecutado", "inicio": "2026-01-01T10:02:00", "evidencia": "C:\\e.txt"}]
    m = {x["accion"]: x for x in action_matrix(rows)}
    assert len(m) == 24 and 15 not in m      # la acción 15 se eliminó del semestral (numeración original)
    assert m[4]["estado"] == "Demostrada" and m[9]["estado"] == "Solo errores"
    assert m[14]["estado"] == "Sin verificar" and m[14]["evidencia"] == "C:\\e.txt"
    assert m[1]["estado"] == "Sin registros"

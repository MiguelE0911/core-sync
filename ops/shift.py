"""Cierre del turno (manual del semestral, «Cierre del turno»).

Orden:
  1. Servicio autorizado en Running (si está detenido, se inicia con la acción 14 y se verifica).
  2. Su puerto accesible desde el cliente (prueba TCP).
  3. Historial sincronizado e informe generado, local y en BOSGAME (acción 24).
  4. Conexiones WinRM/SMB (o SSH/SFTP) cerradas (acción 3).
Cada paso usa operaciones que ya quedan en el historial. No borra nada ni toca otros servicios.
"""
from __future__ import annotations

from typing import Callable

from app.session import Session
from core import netprobe
from ops import history, services, workspace
from remote.backend import RemoteError
from remote.ps import ps_str

OK, WARN, ERROR, SKIP = "ok", "warn", "error", "omitido"
STEPS = ["Servicio autorizado en Running", "Puerto del servicio accesible", "Historial e informe",
         "Conexiones cerradas"]


def _step(i: int, state: str, detail: str) -> dict:
    return {"paso": STEPS[i], "indice": i, "estado": state, "detalle": detail}


def close_shift(session: Session, progress: Callable[[dict], None] | None = None) -> list[dict]:
    """Ejecuta el cierre de turno y devuelve el resultado de cada paso (también lo emite por progress)."""
    out: list[dict] = []

    def emit(step: dict) -> None:
        out.append(step)
        if progress:
            progress(step)

    lab, c = session.config.lab, session.config.connection
    name, port = lab.practice_service, lab.practice_port
    if not session.connected:
        emit(_step(0, SKIP, "No hay sesión remota: conecta primero."))
        for i in (1, 2, 3):
            emit(_step(i, SKIP, "Requiere sesión remota."))
        return out

    # 1. Servicio autorizado en Running
    if not name:
        emit(_step(0, WARN, "No hay servicio de práctica configurado (p. ej. SemestralTCP)."))
    else:
        try:
            res = session.run_ps(f"(Get-Service -Name {ps_str(name)} -ErrorAction Stop).Status.ToString()", timeout_s=30)
            status = res.data if res.ok else None
            if status == "Running":
                emit(_step(0, OK, f"{name} ya estaba en Running."))
            else:
                op = services.manage_service(session, "start")
                emit(_step(0, OK if op.verified else ERROR,
                           op.message if op.verified else (op.error or op.message or f"{name} no quedó en Running.")))
        except RemoteError as e:
            emit(_step(0, ERROR, f"No se pudo consultar {name}: {e}"))

    # 2. Puerto accesible desde el cliente
    if port:
        probe = netprobe.tcp_probe(c.address, port, max(lab.tcp_timeout_s, 2.0))
        emit(_step(1, OK if probe.state == netprobe.ACCEPTED else ERROR,
                   f"TCP {port}: {probe.state} en {probe.ms} ms." +
                   ("" if probe.state == netprobe.ACCEPTED else " El servicio debe volver a escuchar antes de cerrar.")))
    else:
        emit(_step(1, WARN, "No hay puerto de práctica configurado (p. ej. 18080)."))

    # 3. Historial e informe (local y en BOSGAME)
    ops = history.save_history_and_report(session, "sesion")
    report = ops[-1]
    emit(_step(2, OK if report.verified else (WARN if not report.error else ERROR),
               report.error or report.message))

    # 4. Cerrar conexiones
    op = workspace.disconnect(session)
    emit(_step(3, OK if op.verified else ERROR,
               (f"Sesión {session.backend.name} cerrada y recursos liberados. La desconexión queda en el historial "
                "local y se subirá en la próxima sesión.") if op.verified else op.message))
    return out


def summary(steps: list[dict]) -> tuple[str, str]:
    """(estado, texto) del cierre completo."""
    if any(s["estado"] == ERROR for s in steps):
        return ERROR, "El turno NO quedó cerrado: revisa los pasos marcados con error."
    if any(s["estado"] in (WARN, SKIP) for s in steps):
        return WARN, "Turno cerrado con avisos: revisa los pasos marcados."
    return OK, "Turno cerrado: servicio en Running, puerto accesible, informe guardado y conexiones cerradas."

"""Utilidades compartidas por las operaciones."""
from __future__ import annotations

from app.session import Session
from core.result import OpResult
from remote.backend import RemoteError, RemoteTimeout


def run_body(session: Session, op: OpResult, body: str, timeout_s: float = 60) -> bool:
    """Ejecuta el script en BOSGAME y vuelca el resultado en `op`. Devuelve True si se ejecutó."""
    op.command = op.command or body.strip()
    try:
        res = session.run_ps(body, timeout_s=timeout_s)
    except RemoteTimeout as e:
        op.error = str(e) + f" {e.hint}"
        op.timed_out, op.timeout_s = True, e.timeout_s
        return False
    except RemoteError as e:
        op.error = str(e) + (f" {e.hint}" if e.hint else "")
        if str(e).startswith("Se perdió la sesión"):
            session.report_connection_lost()
        return False
    if res.ok:
        op.executed = True
        op.data = res.data
        return True
    op.error = res.error
    return False

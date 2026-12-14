"""Utilidades compartidas por las operaciones."""
from __future__ import annotations

from typing import Callable, TypeVar

from app.session import Session
from core.result import OpResult

from remote.backend import Entry, RemoteError, RemoteTimeout

T = TypeVar("T")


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


def run_sftp(session: Session, op: OpResult, fn: Callable[[], T], command: str) -> T | None:
    """Lectura por SFTP (listados, manifiestos): no arranca PowerShell. Devuelve None si falló."""
    op.command = op.command or command
    if not session.connected:
        op.error = "No hay sesión remota activa. Conéctate desde 'Conexión y estudiante'."
        return None
    try:
        data = fn()
    except RemoteError as e:
        op.error = str(e) + (f" {e.hint}" if e.hint else "")
        if str(e).startswith("Se perdió la sesión"):
            session.report_connection_lost()
        return None
    op.executed = True
    return data


def walk(session: Session, root: str, skip: tuple[str, ...] = (), limit: int = 20000) -> list[tuple[str, Entry]]:
    """Recorre root por SFTP y devuelve (ruta relativa, archivo). skip: rutas completas que no se recorren.
    No entra en enlaces (podrían apuntar fuera de la carpeta)."""
    skip_l = tuple(s.rstrip("\\").lower() + "\\" for s in skip)
    out: list[tuple[str, Entry]] = []
    prefix = root.rstrip("\\") + "\\"
    stack = [root]
    while stack:
        for e in session.backend.listdir(stack.pop()):
            if skip_l and (e.path.lower() + "\\").startswith(skip_l):
                continue
            if e.is_dir:
                if not e.is_link:
                    stack.append(e.path)
            else:
                out.append((e.path[len(prefix):], e))
                if len(out) >= limit:
                    raise RemoteError(f"Hay más de {limit} archivos; la vista previa se detuvo.")
    return out

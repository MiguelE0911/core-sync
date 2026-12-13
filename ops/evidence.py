"""Evidencias verificables en <carpeta personal>\\Evidencias.

Cada evidencia es un .txt legible (UTF-8 con BOM, saltos CRLF) que se guarda
primero en la carpeta local del estudiante y después se sube por SFTP a
BOSGAME. Se comprueba con SHA-256 calculado en BOSGAME que el archivo remoto
sea idéntico.
Se usa SFTP (y no un literal dentro del script) porque la línea de comandos de
Windows admite ~32 K caracteres y una evidencia con salidas largas la supera.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.session import Session
from core.integrity import PS_SHA256_FN, sha256_file
from core.paths import PathValidationError, join_inside, validate_name
from core.result import now_local
from remote.backend import RemoteError
from remote.ps import PS_INSIDE_FN, ps_str

EVIDENCE_DIR = "Evidencias"


@dataclass
class Evidence:
    remote_path: str = ""
    local_path: str = ""
    sha256: str = ""
    verified: bool = False
    error: str = ""


def save_evidence(session: Session, slug: str, text: str) -> Evidence:
    ev = Evidence()
    ts = now_local()
    try:
        name = validate_name(f"{ts:%Y%m%d-%H%M%S}_{session.session_id}_{slug}.txt", "nombre de evidencia")
        root = session.personal_root
        folder = join_inside(root, EVIDENCE_DIR)
        remote = join_inside(root, EVIDENCE_DIR, name)
    except PathValidationError as e:
        ev.error = f"No se puede guardar la evidencia: {e}"
        return ev

    s, c = session.config.student, session.config.connection
    head = (f"CoreSync · Evidencia\r\nEstudiante: {s.full_name} ({s.student_id}) · Grupo {s.group}\r\n"
            f"Sesión: {session.session_id}\r\nEquipo: {session.remote.computer_name or c.host_name} "
            f"({c.address}:{c.port})\r\nFecha: {ts.isoformat(timespec='seconds')}\r\n{'=' * 60}\r\n")
    body = head + text.replace("\r\n", "\n").replace("\n", "\r\n")
    if not body.endswith("\r\n"):
        body += "\r\n"

    local = session.config.local_path(EVIDENCE_DIR) / name
    local.write_bytes(body.encode("utf-8-sig"))
    return upload_verified(session, local, folder, remote)


def upload_verified(session: Session, local: Path, folder: str, remote: str) -> Evidence:
    """Crea `folder` en BOSGAME, sube `local` por SFTP a `remote` y compara SHA-256 en ambos lados."""
    ev = Evidence(local_path=str(local), sha256=sha256_file(local))
    try:
        res = session.backend.run_ps(PS_INSIDE_FN + f"""
$dir = Resolve-Inside {ps_str(session.personal_root)} {ps_str(folder)}
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$true
""", timeout_s=30)
        if not res.ok:
            ev.error = f"No se pudo preparar {folder}: {res.error}"
            return ev
        session.backend.upload(str(local), remote)
        res = session.backend.run_ps(PS_SHA256_FN + f"""
$p = {ps_str(remote)}
[pscustomobject]@{{ hash = Get-Sha256 $p; bytes = (Get-Item -LiteralPath $p -Force).Length }}
""", timeout_s=60)
    except (RemoteError, OSError) as e:
        ev.error = f"No se pudo subir {local.name}: {e}"
        return ev
    if not res.ok:
        ev.error = f"No se pudo verificar {local.name} en BOSGAME: {res.error}"
        return ev
    ev.remote_path = remote
    ev.verified = str((res.data or {}).get("hash", "")).upper() == ev.sha256
    if not ev.verified:
        ev.error = f"El SHA-256 de {local.name} en BOSGAME no coincide con el local."
    return ev


def local_dir(session: Session) -> Path:
    return session.config.local_path(EVIDENCE_DIR)

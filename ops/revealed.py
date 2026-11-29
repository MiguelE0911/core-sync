"""Acción 25: recuperar un archivo desde una ruta revelada por el docente.

Es la única operación que lee fuera de la carpeta personal, y lo hace en solo
lectura: listar (Get-ChildItem), calcular SHA-256 y descargar por SFTP. Nunca
se escribe, mueve ni borra nada en la ruta revelada. La copia va a
<carpeta local>\\Recuperados y se verifica que el original siga igual.
"""
from __future__ import annotations

import re
import threading

from app.session import Session
from core.integrity import PS_SHA256_FN
from core.result import OpResult
from remote.backend import RemoteError
from remote.ps import as_list, ps_str
from ops.common import run_body
from ops.files import Progress, download_to

RECOVERED = "Recuperados"
_BAD = set('<>"|?*')


class RevealedPathError(ValueError):
    pass


def validate_revealed_path(value: str) -> str:
    """Ruta absoluta de Windows (C:\\… o \\\\servidor\\recurso\\…), con espacios permitidos."""
    p = (value or "").strip().strip('"').strip()
    if not p:
        raise RevealedPathError("Escribe la ruta que entregó el docente.")
    if any(ord(c) < 32 for c in p) or _BAD & set(p):
        raise RevealedPathError('La ruta contiene caracteres no permitidos (< > " | ? * o de control).')
    if not (re.match(r"^[A-Za-z]:\\", p) or re.match(r"^\\\\[^\\]+\\[^\\]+", p)):
        raise RevealedPathError("Debe ser una ruta absoluta, p. ej. C:\\Datos\\Entrega o \\\\SERVIDOR\\Recurso\\carpeta.")
    if ":" in p[2:]:
        raise RevealedPathError("La ruta no puede contener ':' después de la unidad (flujos alternativos).")
    return p


_ACCESS = r"""
function Get-Revealed([string]$p) {
    try { return Get-Item -LiteralPath $p -Force -ErrorAction Stop }
    catch {
        $ex = $_.Exception
        if ($ex -is [System.UnauthorizedAccessException] -or $_.CategoryInfo.Category -eq 'PermissionDenied') {
            throw "Sin permiso para acceder a '$p' con el usuario remoto."
        }
        if ($ex -is [System.Management.Automation.ItemNotFoundException] -or $_.CategoryInfo.Category -eq 'ObjectNotFound') {
            throw "La ruta no existe en BOSGAME: '$p'. Revisa espacios, tildes y la unidad."
        }
        throw "No se pudo abrir '$p': $($ex.Message)"
    }
}
"""


def list_revealed(session: Session, path: str) -> OpResult:
    op = OpResult(25, "Listar ruta revelada", params={"ruta": path})
    try:
        p = validate_revealed_path(path)
    except RevealedPathError as e:
        op.error = str(e)
        return session.record(op)
    op.source = p
    body = _ACCESS + f"""
$p = {ps_str(p)}
$item = Get-Revealed $p
try {{
    $files = if ($item.PSIsContainer) {{ @(Get-ChildItem -LiteralPath $item.FullName -File -Force -ErrorAction Stop) }} else {{ @($item) }}
}} catch {{ throw "Sin permiso para listar '$p': $($_.Exception.Message)" }}
[pscustomobject]@{{
    ruta = $item.FullName; tipo = if ($item.PSIsContainer) {{ 'Carpeta' }} else {{ 'Archivo' }}
    archivos = @($files | Sort-Object Name | ForEach-Object {{
        [pscustomobject]@{{ nombre = $_.Name; ruta = $_.FullName; bytes = $_.Length
                           modificado = $_.LastWriteTime.ToString('o'); solo_lectura = $_.IsReadOnly }} }})
}}
"""
    if run_body(session, op, body):
        d = op.data
        d["archivos"] = as_list(d.get("archivos"))
        op.verified = True
        op.message = (f"{d['tipo']} {d['ruta']}: {len(d['archivos'])} archivo(s)."
                      + ("" if d["archivos"] else " No contiene archivos (solo se listan archivos, no subcarpetas)."))
    return session.record(op)


def download_revealed(session: Session, file_path: str, progress: Progress | None = None,
                      cancel: threading.Event | None = None) -> OpResult:
    op = OpResult(25, "Recuperar archivo de ruta revelada", params={"ruta": file_path})
    try:
        p = validate_revealed_path(file_path)
    except RevealedPathError as e:
        op.error = str(e)
        return session.record(op)
    before = _original_state(session, p)
    if isinstance(before, str):
        op.error = before
        return session.record(op)
    op = download_to(session, op, p, session.config.local_path(RECOVERED), True, progress, cancel,
                     inside_root=False, record=False)
    if op.executed and not op.error:
        after = _original_state(session, p)
        same = isinstance(after, dict) and after == before
        op.data["original"] = {"antes": before, "despues": after, "sin_cambios": same}
        op.verified = op.verified and same and op.data["hash_remoto"] == before["hash"]
        op.message += (" El original sigue intacto (mismo SHA-256, tamaño y fecha)." if same
                       else " ATENCIÓN: el original cambió durante la operación.")
    return session.record(op)


def _original_state(session: Session, p: str) -> dict | str:
    try:
        res = session.backend.run_ps(_ACCESS + PS_SHA256_FN + f"""
$i = Get-Revealed {ps_str(p)}
if ($i.PSIsContainer) {{ throw "'$($i.FullName)' es una carpeta; selecciona un archivo." }}
[pscustomobject]@{{ hash = Get-Sha256 $i.FullName; bytes = $i.Length; modificado = $i.LastWriteTime.ToString('o') }}
""", timeout_s=600)
    except RemoteError as e:
        return str(e)
    return res.data if res.ok else res.error


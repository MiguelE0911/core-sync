"""Acción 25: recuperar un archivo desde una ruta revelada (ruta de origen indicada por el administrador).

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
from ops.common import run_body, run_sftp
from ops.files import Progress, download_to, smb_direct

RECOVERED = "Recuperados"
_BAD = set('<>"|?*')


class RevealedPathError(ValueError):
    pass


def validate_revealed_path(value: str) -> str:
    """Ruta absoluta de Windows (C:\\… o \\\\servidor\\recurso\\…), con espacios permitidos."""
    p = (value or "").strip().strip('"').strip()
    if not p:
        raise RevealedPathError("Escribe la ruta de origen en BOSGAME.")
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


def revealed_root(p: str) -> str:
    """Raíz que no se puede rebasar al subir: 'C:\\' o '\\\\servidor\\recurso'."""
    if p.startswith("\\\\"):
        parts = p[2:].split("\\")
        return "\\\\" + "\\".join(parts[:2])
    return p[:3]


def parent_revealed(p: str) -> str | None:
    """Carpeta superior dentro de la misma unidad o recurso compartido; None si ya es la raíz."""
    p = validate_revealed_path(p)
    root = revealed_root(p)
    cur = p.rstrip("\\")
    if cur.lower() == root.rstrip("\\").lower():
        return None
    up = cur.rsplit("\\", 1)[0]
    return root if len(up) < len(root.rstrip("\\")) or up.lower() == root.rstrip("\\").lower() else up


def list_revealed(session: Session, path: str) -> OpResult:
    """Lista carpetas y archivos de la ruta revelada (solo lectura). Por SFTP; las rutas UNC, con PowerShell."""
    op = OpResult(25, "Listar ruta revelada", params={"ruta": path})
    try:
        p = validate_revealed_path(path)
    except RevealedPathError as e:
        op.error = str(e)
        return session.record(op)
    if len(p) == 2 and p[1] == ":":
        p += "\\"
    op.source = p
    if p.startswith("\\\\") and not smb_direct(session, p):
        _list_with_powershell(session, op, p)
    else:
        def read():
            item = session.backend.stat(p)
            if item is None:
                raise RemoteError(f"La ruta no existe en BOSGAME: '{p}'. Revisa espacios, tildes y la unidad.")
            if not item.is_dir:
                item.path = p
                return "Archivo", [item]
            return "Carpeta", session.backend.listdir(p)

        got = run_sftp(session, op, read, f"[SFTP] listar {p} (solo lectura)")
        if got is not None:
            kind, entries = got
            op.data = {"ruta": p, "tipo": kind, "elementos": [
                {"nombre": e.name, "ruta": e.path, "tipo": "Carpeta" if e.is_dir else "Archivo", "bytes": e.bytes,
                 "modificado": e.modified, "solo_lectura": e.read_only} for e in entries]}
    if op.executed and isinstance(op.data, dict):
        d = op.data
        d["elementos"] = sorted(as_list(d.get("elementos")),
                                key=lambda x: (x["tipo"] != "Carpeta", x["nombre"].casefold()))
        d["archivos"] = [x for x in d["elementos"] if x["tipo"] == "Archivo"]
        d["superior"] = parent_revealed(d["ruta"]) if d["tipo"] == "Carpeta" else None
        dirs = len(d["elementos"]) - len(d["archivos"])
        op.verified = True
        op.message = (f"{d['tipo']} {d['ruta']}: {dirs} carpeta(s) y {len(d['archivos'])} archivo(s)."
                      + ("" if d["elementos"] else " Está vacía."))
    return session.record(op)


def _list_with_powershell(session: Session, op: OpResult, p: str) -> None:
    body = _ACCESS + f"""
$p = {ps_str(p)}
$item = Get-Revealed $p
try {{
    $items = if ($item.PSIsContainer) {{ @(Get-ChildItem -LiteralPath $item.FullName -Force -ErrorAction Stop) }} else {{ @($item) }}
}} catch {{ throw "Sin permiso para listar '$p': $($_.Exception.Message)" }}
[pscustomobject]@{{
    ruta = $item.FullName; tipo = if ($item.PSIsContainer) {{ 'Carpeta' }} else {{ 'Archivo' }}
    elementos = @($items | ForEach-Object {{
        [pscustomobject]@{{ nombre = $_.Name; ruta = $_.FullName; tipo = if ($_.PSIsContainer) {{ 'Carpeta' }} else {{ 'Archivo' }}
                           bytes = if ($_.PSIsContainer) {{ $null }} else {{ $_.Length }}
                           modificado = $_.LastWriteTime.ToString('o'); solo_lectura = [bool]$_.IsReadOnly }} }})
}}
"""
    run_body(session, op, body)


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
    if smb_direct(session, p):   # UNC con PSRP + SMB: estado y SHA-256 leídos por SMB desde el cliente
        try:
            e = session.backend.stat(p)
            if e is None:
                return f"La ruta no existe en BOSGAME: '{p}'."
            if e.is_dir:
                return f"'{p}' es una carpeta; selecciona un archivo."
            return {"hash": session.backend.sha256(p).upper(), "bytes": e.bytes, "modificado": e.modified}  # type: ignore[attr-defined]
        except RemoteError as err:
            return str(err)
    try:
        res = session.run_ps(_ACCESS + PS_SHA256_FN + f"""
$i = Get-Revealed {ps_str(p)}
if ($i.PSIsContainer) {{ throw "'$($i.FullName)' es una carpeta; selecciona un archivo." }}
[pscustomobject]@{{ hash = Get-Sha256 $i.FullName; bytes = $i.Length; modificado = $i.LastWriteTime.ToString('o') }}
""", timeout_s=600)
    except RemoteError as e:
        return str(e)
    return res.data if res.ok else res.error


"""Acción 23: analizar y limpiar los temporales de práctica.

Solo se examina <carpeta personal>\\Temporales. El borrado es por archivo,
sobre la selección confirmada en la interfaz, y cada ruta se revalida en
BOSGAME para que quede dentro de Temporales. Se registra el espacio realmente
liberado (suma de los archivos que dejaron de existir y tamaño de la carpeta
antes/después) y los fallos (p. ej. archivos en uso).
"""
from __future__ import annotations

from app.session import Session
from core.paths import PathValidationError, join_inside
from core.result import OpResult
from remote.ps import PS_INSIDE_FN, as_list, ps_str, ps_str_array
from ops.common import run_body
from ops.files import split_rel

TEMP = "Temporales"

_SIZE = ("function Get-FolderBytes([string]$p) { [long](Get-ChildItem -LiteralPath $p -Recurse -File -Force "
         "-ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum }\n")


def _temp_root(session: Session) -> str:
    return join_inside(session.personal_root, TEMP)


def scan_temp(session: Session) -> OpResult:
    op = OpResult(23, "Analizar temporales", params={"carpeta": TEMP})
    try:
        base = _temp_root(session)
    except PathValidationError as e:
        op.error = str(e)
        return session.record(op)
    op.source = base
    body = PS_INSIDE_FN + _SIZE + f"""
$root = {ps_str(session.personal_root)}
$base = Resolve-Inside $root {ps_str(base)}
if (-not (Test-Path -LiteralPath $base -PathType Container)) {{ throw "No existe la carpeta Temporales ($base). Ejecuta 'Preparar carpeta personal'." }}
$prefix = $base.TrimEnd('\\') + '\\'
$files = @(Get-ChildItem -LiteralPath $base -Recurse -File -Force | Sort-Object Length -Descending | ForEach-Object {{
    [pscustomobject]@{{ ruta = $_.FullName.Substring($prefix.Length); bytes = $_.Length
                       modificado = $_.LastWriteTime.ToString('o'); solo_lectura = $_.IsReadOnly }}
}})
[pscustomobject]@{{ carpeta = $base; archivos = $files; total = (Get-FolderBytes $base) }}
"""
    if run_body(session, op, body):
        d = op.data
        d["archivos"] = as_list(d.get("archivos"))
        op.verified = True
        op.message = f"{len(d['archivos'])} candidato(s) en Temporales, {d['total']} bytes en total."
    return session.record(op)


def delete_temp(session: Session, rel_paths: list[str]) -> OpResult:
    op = OpResult(23, "Limpiar temporales", params={"seleccion": rel_paths})
    if not rel_paths:
        op.error = "No hay archivos seleccionados."
        return session.record(op)
    try:
        base = _temp_root(session)
        targets = [join_inside(base, *split_rel(r)) for r in rel_paths]
    except PathValidationError as e:
        op.error = str(e)
        return session.record(op)
    op.source = base
    body = PS_INSIDE_FN + _SIZE + f"""
$root = {ps_str(session.personal_root)}
$base = Resolve-Inside $root {ps_str(base)}
$antes = Get-FolderBytes $base
$libreAntes = (New-Object IO.DriveInfo ([IO.Path]::GetPathRoot($base))).AvailableFreeSpace
$res = @(foreach ($t in {ps_str_array(targets)}) {{
    try {{
        $p = Resolve-Inside $base $t
        if ($p -eq $base.TrimEnd('\\')) {{ throw 'No se puede borrar la carpeta Temporales.' }}
        if (-not (Test-Path -LiteralPath $p -PathType Leaf)) {{ throw 'El archivo ya no existe o no es un archivo.' }}
        $b = (Get-Item -LiteralPath $p -Force).Length
        Remove-Item -LiteralPath $p -Force
        $sigue = Test-Path -LiteralPath $p
        [pscustomobject]@{{ ruta = $t; bytes = $b; borrado = -not $sigue; error = if ($sigue) {{ 'Sigue existiendo tras el borrado.' }} else {{ $null }} }}
    }} catch {{
        [pscustomobject]@{{ ruta = $t; bytes = $null; borrado = $false; error = $_.Exception.Message }}
    }}
}})
[pscustomobject]@{{
    resultados = $res; bytes_antes = $antes; bytes_despues = (Get-FolderBytes $base)
    libre_antes = $libreAntes; libre_despues = (New-Object IO.DriveInfo ([IO.Path]::GetPathRoot($base))).AvailableFreeSpace
}}
"""
    if run_body(session, op, body, timeout_s=300):
        d = op.data
        rows = as_list(d.get("resultados"))
        d["resultados"] = rows
        deleted = [r for r in rows if r["borrado"]]
        failed = [r for r in rows if not r["borrado"]]
        d["liberado"] = sum(int(r["bytes"] or 0) for r in deleted)
        d["liberado_carpeta"] = int(d["bytes_antes"] or 0) - int(d["bytes_despues"] or 0)
        op.verified = not failed and d["liberado"] == d["liberado_carpeta"]
        op.message = (f"Borrados {len(deleted)} de {len(rows)}; espacio liberado {d['liberado']} bytes "
                      f"(Temporales: {d['bytes_antes']} → {d['bytes_despues']} bytes)."
                      + (f" Fallos: " + "; ".join(f"{r['ruta']}: {r['error']}" for r in failed) if failed else ""))
    return session.record(op)

"""Acciones 21 y 22: respaldo con manifiesto y restauración verificada.

Respaldo: Respaldos\\<id>.zip + Respaldos\\<id>.manifest.json, donde
id = <estudiante>_<AAAAmmdd-HHMMSS>. El manifiesto registra origen, fecha,
el SHA-256 del zip y, por archivo, ruta relativa, tamaño y SHA-256. Se
excluyen siempre Respaldos y Restaurados (el respaldo nunca se incluye a sí
mismo). Se usa System.IO.Compression de .NET en lugar de Compress-Archive:
no depende de la autocarga de módulos y conserva las rutas relativas.

Restauración: se comprueba el SHA-256 del zip frente al manifiesto, se
valida que ninguna entrada salga del destino y se extrae en
Restaurados\\<id> (nunca sobre los originales). Después se compara archivo
por archivo con el manifiesto: coincide / difiere / falta / extra.
"""
from __future__ import annotations

import json
import re

from app.session import Session
from core.integrity import PS_SHA256_FN
from core.paths import PathValidationError, join_inside
from core.result import OpResult, now_local
from remote.backend import RemoteError
from remote.ps import PS_INSIDE_FN, as_list, ps_str
from ops.common import run_body, run_sftp, walk
from ops.files import known_links, remote_path, split_rel

BACKUPS = "Respaldos"
RESTORED = "Restaurados"
EXCLUDED = (BACKUPS, RESTORED)
_ID_RE = re.compile(r"[A-Za-z0-9_-]{3,40}_\d{8}-\d{6}")

_ZIP = "Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem\n"


def _script(session: Session, body: str) -> str:
    return _ZIP + PS_INSIDE_FN + PS_SHA256_FN + f"$root = {ps_str(session.personal_root)}\n" + body


def validate_backup_id(value: str) -> str:
    if not _ID_RE.fullmatch(value or ""):
        raise PathValidationError(f"Identificador de respaldo no válido: {value!r}")
    return value


# -- Acción 21 ------------------------------------------------------------------
def create_backup(session: Session, folder_rel: str = "") -> OpResult:
    s = session.config.student
    op = OpResult(21, "Crear respaldo", params={"carpeta": folder_rel or "(carpeta personal completa)"})
    try:
        src = remote_path(session, folder_rel)
        dest = join_inside(session.personal_root, BACKUPS)
        backup_id = f"{s.student_id}_{now_local():%Y%m%d-%H%M%S}"
        parts = split_rel(folder_rel)
        if parts and parts[0].lower() in (e.lower() for e in EXCLUDED):
            raise PathValidationError(f"No se puede respaldar {folder_rel}: Respaldos y Restaurados se excluyen siempre.")
    except PathValidationError as e:
        op.error = str(e)
        return session.record(op)
    op.source = src
    op.params["respaldo"] = backup_id
    body = _script(session, f"""
$src  = Resolve-Inside $root {ps_str(src)}
$dest = Resolve-Inside $root {ps_str(dest)}
$id   = {ps_str(backup_id)}
if (-not (Test-Path -LiteralPath $src -PathType Container)) {{ throw "La carpeta a respaldar no existe: $src" }}
New-Item -ItemType Directory -Force -Path $dest | Out-Null
$zip = Join-Path $dest "$id.zip"
$man = Join-Path $dest "$id.manifest.json"
if ((Test-Path -LiteralPath $zip) -or (Test-Path -LiteralPath $man)) {{ throw "Ya existe un respaldo con el identificador $id." }}
$excl = @({", ".join(ps_str(join_inside(session.personal_root, e) + chr(92)) for e in EXCLUDED)})
function Test-Excluded([string]$p) {{ foreach ($e in $excl) {{ if ($p.StartsWith($e, [StringComparison]::OrdinalIgnoreCase)) {{ return $true }} }}; $false }}
$prefix = $src.TrimEnd('\\') + '\\'
$files = @(Get-ChildItem -LiteralPath $src -Recurse -File -Force | Where-Object {{ -not (Test-Excluded $_.FullName) }})
$dirs  = @(Get-ChildItem -LiteralPath $src -Recurse -Directory -Force | Where-Object {{
    -not (Test-Excluded ($_.FullName + '\\')) -and -not (Get-ChildItem -LiteralPath $_.FullName -Force | Select-Object -First 1) }})
$entries = New-Object System.Collections.ArrayList
$fs = [IO.File]::Open($zip, [IO.FileMode]::CreateNew)
$za = New-Object IO.Compression.ZipArchive($fs, [IO.Compression.ZipArchiveMode]::Create)
try {{
    foreach ($f in $files) {{
        $rel = $f.FullName.Substring($prefix.Length)
        [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile($za, $f.FullName, $rel.Replace('\\', '/'),
                                                                     [IO.Compression.CompressionLevel]::Optimal)
        [void]$entries.Add([pscustomobject]@{{ ruta = $rel; bytes = $f.Length; sha256 = (Get-Sha256 $f.FullName)
                                               modificado = $f.LastWriteTime.ToString('o') }})
    }}
    $vacias = @($dirs | ForEach-Object {{ $_.FullName.Substring($prefix.Length) }})
    foreach ($d in $vacias) {{ [void]$za.CreateEntry($d.Replace('\\', '/') + '/') }}
    $za.Dispose(); $fs.Dispose()
}} catch {{
    $za.Dispose(); $fs.Dispose()
    Remove-Item -LiteralPath $zip -Force -ErrorAction SilentlyContinue
    throw "No se pudo crear el respaldo (se eliminó el zip incompleto): $($_.Exception.Message)"
}}
$manifest = [pscustomobject]@{{
    respaldo = $id; origen = $src; creado = (Get-Date).ToString('o'); equipo = $env:COMPUTERNAME
    sesion = {ps_str(session.session_id)}; estudiante = {ps_str(s.student_id)}
    zip = $zip; zip_bytes = (Get-Item -LiteralPath $zip -Force).Length; zip_sha256 = (Get-Sha256 $zip)
    total_archivos = $entries.Count; total_bytes = [long]($entries | Measure-Object bytes -Sum).Sum
    archivos = @($entries); carpetas_vacias = $vacias; excluidas = $excl
}}
[IO.File]::WriteAllText($man, ($manifest | ConvertTo-Json -Depth 6), (New-Object Text.UTF8Encoding $true))
# Comprobación: el zip se puede abrir y contiene exactamente los archivos del manifiesto con su tamaño.
$check = [IO.Compression.ZipFile]::OpenRead($zip)
try {{
    $inZip = @{{}}
    foreach ($e in $check.Entries) {{ if (-not $e.FullName.EndsWith('/')) {{ $inZip[$e.FullName.Replace('/', '\\')] = $e.Length }} }}
}} finally {{ $check.Dispose() }}
$malos = @($entries | Where-Object {{ $inZip[$_.ruta] -ne $_.bytes }} | ForEach-Object {{ $_.ruta }})
[pscustomobject]@{{
    respaldo = $id; zip = $zip; manifiesto = $man; origen = $src; archivos = $entries.Count
    carpetas_vacias = $vacias.Count; bytes = $manifest.total_bytes; zip_bytes = $manifest.zip_bytes
    zip_sha256 = $manifest.zip_sha256; entradas_zip = $inZip.Count; no_coinciden = $malos
    manifiesto_existe = (Test-Path -LiteralPath $man -PathType Leaf)
}}
""")
    if run_body(session, op, body, timeout_s=1800):
        d = op.data
        d["no_coinciden"] = as_list(d.get("no_coinciden"))
        op.destination = d["zip"]
        op.evidence = d["manifiesto"]
        op.verified = (d["entradas_zip"] == d["archivos"] and not d["no_coinciden"] and d["manifiesto_existe"])
        op.message = (f"Respaldo {d['respaldo']}: {d['archivos']} archivo(s), {d['bytes']} bytes "
                      f"(zip {d['zip_bytes']} bytes, SHA-256 {d['zip_sha256'][:16]}…). Manifiesto: {d['manifiesto']}."
                      + ("" if d["archivos"] else " La carpeta estaba vacía."))
    return session.record(op)


def list_backups(session: Session) -> OpResult:
    """Respaldos de BOSGAME leídos por SFTP (lista de Respaldos + cada manifiesto). Consulta auxiliar: no se registra."""
    op = OpResult(22, "Listar respaldos")
    try:
        dest = join_inside(session.personal_root, BACKUPS)
    except PathValidationError as e:
        op.error = str(e)
        return op.finish()

    def read() -> list[dict]:
        if session.backend.stat(dest) is None:
            return []
        out = []
        for e in session.backend.listdir(dest):
            if e.is_dir or not e.name.lower().endswith(".zip"):
                continue
            bid = e.name[:-4]
            m = _read_manifest(session, dest, bid)
            out.append({"respaldo": bid, "zip_bytes": e.bytes, "creado": (m or {}).get("creado") or e.modified,
                        "manifiesto": bool(m), "archivos": (m or {}).get("total_archivos"),
                        "origen": (m or {}).get("origen")})
        return sorted(out, key=lambda b: b["respaldo"], reverse=True)

    data = run_sftp(session, op, read, f"[SFTP] listar {dest} y leer *.manifest.json")
    if data is not None:
        op.data = data
        op.verified = True
        op.message = f"{len(data)} respaldo(s) en {dest}."
    return op.finish()  # consulta auxiliar de la interfaz: no se registra en el historial


def _read_manifest(session: Session, dest: str, backup_id: str) -> dict | None:
    try:
        return json.loads(session.backend.read_text(join_inside(dest, f"{backup_id}.manifest.json")))
    except (RemoteError, ValueError, PathValidationError):
        return None


def backup_contents(session: Session, backup_id: str) -> OpResult:
    """Archivos que contiene un respaldo, según su manifiesto (SFTP). Consulta auxiliar: no se registra."""
    op = OpResult(22, "Ver contenido del respaldo", params={"respaldo": backup_id})
    try:
        validate_backup_id(backup_id)
        dest = join_inside(session.personal_root, BACKUPS)
    except PathValidationError as e:
        op.error = str(e)
        return op.finish()
    m = run_sftp(session, op, lambda: _read_manifest(session, dest, backup_id),
                 f"[SFTP] leer {dest}\\{backup_id}.manifest.json")
    if op.executed:
        if not m:
            op.error = f"El respaldo {backup_id} no tiene un manifiesto legible."
        else:
            m["archivos"] = as_list(m.get("archivos"))
            op.data = m
            op.verified = True
            op.message = (f"{backup_id}: {len(m['archivos'])} archivo(s), creado {m.get('creado')}, "
                          f"origen {m.get('origen')}.")
    return op.finish()


def backup_folders(session: Session) -> list[str]:
    """Subcarpetas de la carpeta personal que se pueden respaldar (SFTP). Sin Respaldos ni Restaurados."""
    excluded = {e.lower() for e in EXCLUDED}
    return sorted((e.name for e in session.backend.listdir(session.personal_root)
                   if e.is_dir and not e.is_link and e.name.lower() not in excluded), key=str.casefold)


def preview_backup(session: Session, folder_rel: str = "") -> OpResult:
    """Qué incluiría un respaldo ahora mismo (SFTP, sin hashes). Consulta auxiliar: no se registra."""
    op = OpResult(21, "Vista previa del respaldo", params={"carpeta": folder_rel or "(carpeta personal completa)"})
    try:
        src = remote_path(session, folder_rel)
        parts = split_rel(folder_rel)
        if parts and parts[0].lower() in (e.lower() for e in EXCLUDED):
            raise PathValidationError(f"No se puede respaldar {folder_rel}: Respaldos y Restaurados se excluyen siempre.")
        skip = tuple(join_inside(session.personal_root, e) for e in EXCLUDED)
    except PathValidationError as e:
        op.error = str(e)
        return op.finish()

    def read():
        if session.backend.stat(src) is None:
            raise RemoteError(f"La carpeta a respaldar no existe: {src}")
        return walk(session, src, skip + tuple(known_links(session)))

    files = run_sftp(session, op, read, f"[SFTP] recorrer {src} (sin Respaldos ni Restaurados)")
    if files is not None:
        rows = sorted(({"ruta": r, "bytes": e.bytes or 0, "modificado": e.modified} for r, e in files),
                      key=lambda x: x["ruta"].casefold())
        op.data = {"origen": src, "archivos": rows, "bytes": sum(x["bytes"] for x in rows)}
        op.verified = True
        op.message = f"Se incluirán {len(rows)} archivo(s) de {src}."
    return op.finish()


# -- Acción 22 ------------------------------------------------------------------
def restore_backup(session: Session, backup_id: str) -> OpResult:
    op = OpResult(22, "Restaurar respaldo", params={"respaldo": backup_id})
    try:
        validate_backup_id(backup_id)
        backups = join_inside(session.personal_root, BACKUPS)
        restored = join_inside(session.personal_root, RESTORED)
    except PathValidationError as e:
        op.error = str(e)
        return session.record(op)
    body = _script(session, f"""
$bk  = Resolve-Inside $root {ps_str(backups)}
$out = Resolve-Inside $root {ps_str(restored)}
$id  = {ps_str(backup_id)}
$zip = Join-Path $bk "$id.zip"
$man = Join-Path $bk "$id.manifest.json"
if (-not (Test-Path -LiteralPath $zip -PathType Leaf)) {{ throw "No existe el respaldo $zip" }}
if (-not (Test-Path -LiteralPath $man -PathType Leaf)) {{ throw "Falta el manifiesto $man; no se puede verificar la restauración." }}
$m = [IO.File]::ReadAllText($man) | ConvertFrom-Json
$zipHash = Get-Sha256 $zip
if ($zipHash -ne $m.zip_sha256) {{ throw "El zip no coincide con su manifiesto (SHA-256 $zipHash, esperado $($m.zip_sha256)): está dañado o fue modificado." }}
New-Item -ItemType Directory -Force -Path $out | Out-Null
$dest = Join-Path $out $id
if (Test-Path -LiteralPath $dest) {{ $dest = Join-Path $out ("{{0}}_restauracion_{{1:yyyyMMdd-HHmmss}}" -f $id, (Get-Date)) }}
$dest = Resolve-Inside $root $dest
# Ninguna entrada puede salir del destino (p. ej. '..\\..\\x').
$z = [IO.Compression.ZipFile]::OpenRead($zip)
try {{
    foreach ($e in $z.Entries) {{
        $t = [IO.Path]::GetFullPath((Join-Path $dest $e.FullName.Replace('/', '\\')))
        if (-not $t.StartsWith($dest.TrimEnd('\\') + '\\', [StringComparison]::OrdinalIgnoreCase) -and $t.TrimEnd('\\') -ne $dest) {{
            throw "Entrada insegura en el zip: $($e.FullName)"
        }}
    }}
}} finally {{ $z.Dispose() }}
[IO.Compression.ZipFile]::ExtractToDirectory($zip, $dest)
$esperados = @{{}}
$res = @(foreach ($f in @($m.archivos)) {{
    $p = Join-Path $dest $f.ruta
    $esperados[$f.ruta.ToLower()] = $true
    if (-not (Test-Path -LiteralPath $p -PathType Leaf)) {{
        [pscustomobject]@{{ ruta = $f.ruta; estado = 'falta'; sha_manifiesto = $f.sha256; sha_restaurado = $null; bytes = $f.bytes }}
    }} else {{
        $h = Get-Sha256 $p
        [pscustomobject]@{{ ruta = $f.ruta; estado = if ($h -eq $f.sha256) {{ 'coincide' }} else {{ 'difiere' }}
                           sha_manifiesto = $f.sha256; sha_restaurado = $h; bytes = (Get-Item -LiteralPath $p -Force).Length }}
    }}
}})
$prefix = $dest.TrimEnd('\\') + '\\'
$extra = @(Get-ChildItem -LiteralPath $dest -Recurse -File -Force | Where-Object {{ -not $esperados.ContainsKey($_.FullName.Substring($prefix.Length).ToLower()) }} |
    ForEach-Object {{ [pscustomobject]@{{ ruta = $_.FullName.Substring($prefix.Length); estado = 'extra'; sha_manifiesto = $null
                                         sha_restaurado = (Get-Sha256 $_.FullName); bytes = $_.Length }} }})
$vacias = @(@($m.carpetas_vacias) | Where-Object {{ $_ }} | Where-Object {{ -not (Test-Path -LiteralPath (Join-Path $dest $_) -PathType Container) }})
# Contraste con el origen ACTUAL: qué se añadió o cambió después de crear el respaldo (no forma parte de él).
$nuevos = New-Object System.Collections.ArrayList; $cambiados = New-Object System.Collections.ArrayList
try {{
    if ($m.origen -and (Test-Path -LiteralPath $m.origen -PathType Container)) {{
        $orig = Resolve-Inside $root $m.origen
        $oprefix = $orig.TrimEnd('\\') + '\\'
        $excl = @(@($m.excluidas) | Where-Object {{ $_ }})
        $porRuta = @{{}}
        foreach ($f in @(@($m.archivos) | Where-Object {{ $_ }})) {{ $porRuta[$f.ruta.ToLower()] = $f }}
        foreach ($f in @(Get-ChildItem -LiteralPath $orig -Recurse -File -Force -ErrorAction SilentlyContinue)) {{
            $skip = $false
            foreach ($e in $excl) {{ if ($f.FullName.StartsWith($e, [StringComparison]::OrdinalIgnoreCase)) {{ $skip = $true; break }} }}
            if ($skip) {{ continue }}
            $rel = $f.FullName.Substring($oprefix.Length)
            $prev = $porRuta[$rel.ToLower()]
            $row = [pscustomobject]@{{ ruta = $rel; bytes = $f.Length; modificado = $f.LastWriteTime.ToString('o') }}
            if (-not $prev) {{ [void]$nuevos.Add($row) }}
            elseif ($prev.bytes -ne $f.Length -or $prev.modificado -ne $row.modificado) {{ [void]$cambiados.Add($row) }}
        }}
    }}
}} catch {{ }}
[pscustomobject]@{{
    respaldo = $id; destino = $dest; zip_sha256 = $zipHash; originales = $m.origen; creado = $m.creado
    archivos = @($res + $extra); carpetas_faltantes = $vacias; esperados = @($m.archivos).Count
    nuevos_en_origen = @($nuevos); cambiados_en_origen = @($cambiados)
}}
""")
    if run_body(session, op, body, timeout_s=1800):
        d = op.data
        rows = as_list(d.get("archivos"))
        d["archivos"] = rows
        d["carpetas_faltantes"] = as_list(d.get("carpetas_faltantes"))
        op.destination = d["destino"]
        counts = {k: sum(1 for r in rows if r["estado"] == k) for k in ("coincide", "difiere", "falta", "extra")}
        d["resumen"] = counts
        op.verified = (counts["coincide"] == d["esperados"] and not counts["difiere"] and not counts["falta"]
                       and not counts["extra"] and not d["carpetas_faltantes"])
        op.message = (f"Restaurado en {d['destino']}: {counts['coincide']}/{d['esperados']} archivos coinciden con el "
                      f"manifiesto" + "".join(f", {v} {k}" for k, v in counts.items() if k != "coincide" and v)
                      + ". Los originales no se modificaron.")
        if not op.verified:
            op.message += " La restauración NO coincide con el respaldo."
        d["nuevos_en_origen"] = as_list(d.get("nuevos_en_origen"))
        d["cambiados_en_origen"] = as_list(d.get("cambiados_en_origen"))
        later = [("se añadieron", d["nuevos_en_origen"]), ("se modificaron", d["cambiados_en_origen"])]
        if any(rows for _, rows in later):
            names = [r["ruta"] for _, rows in later for r in rows]
            op.message += (f" Aviso: después de crear el respaldo ({d.get('creado')}) "
                           + " y ".join(f"{what} {len(rows)} archivo(s)" for what, rows in later if rows)
                           + " en el origen; esos cambios no están en el respaldo: " + ", ".join(names[:5])
                           + (f" y {len(names) - 5} más" if len(names) > 5 else "") + ".")
    return session.record(op)

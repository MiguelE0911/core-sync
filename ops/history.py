"""Acción 24: sincronizar el historial con BOSGAME y generar el informe.

Sincronización idempotente:
1. Las filas locales pendientes (pendientes.json) se escriben en un CSV
   temporal y se suben por SFTP junto a actividad.csv de BOSGAME.
2. En BOSGAME se añaden al FINAL de actividad.csv solo las filas cuyo op_id
   todavía no está (nunca se reescribe el archivo existente).
3. Se vuelve a leer actividad.csv y solo se marcan como sincronizados los op_id
   que realmente están. Si la conexión se corta a mitad, la siguiente
   sincronización detecta los que ya estaban y no los duplica.
"""
from __future__ import annotations

import csv
import threading
import uuid

from app import APP_NAME, APP_VERSION
from app.session import Session
from core.paths import PathValidationError, join_inside
from core.result import OpResult, now_local
from ops.evidence import upload_verified
from records.activity import COLUMNS
from records.report import ReportContext, build_html
from remote.backend import RemoteError
from remote.ps import PS_INSIDE_FN, as_list, ps_str, ps_str_array

REMOTE_CSV = "actividad.csv"
REPORTS = "Informes"


class SyncError(Exception):
    pass


def _merge_body(session: Session, csv_path: str, incoming: str) -> str:
    return PS_INSIDE_FN + f"""
$root = {ps_str(session.personal_root)}
$csv = Resolve-Inside $root {ps_str(csv_path)}
$inc = Resolve-Inside $root {ps_str(incoming)}
$cols = {ps_str_array(COLUMNS)}
$headerLine = $cols -join ','
try {{
    if (-not (Test-Path -LiteralPath $csv -PathType Leaf)) {{
        [IO.File]::WriteAllText($csv, $headerLine + "`r`n", (New-Object Text.UTF8Encoding $true))
    }}
    $first = ([IO.File]::ReadAllLines($csv) | Select-Object -First 1)
    if ($first.TrimStart([char]0xFEFF).Replace('"', '') -ne $headerLine) {{
        throw "El encabezado de $csv no coincide con el formato del historial; no se modifica."
    }}
    $existing = @{{}}
    Import-Csv -LiteralPath $csv -Encoding UTF8 | ForEach-Object {{ $existing[$_.op_id] = $true }}
    $incoming = @(Import-Csv -LiteralPath $inc -Encoding UTF8)
    $nuevas = @($incoming | Where-Object {{ -not $existing.ContainsKey($_.op_id) }})
    $yaEstaban = @($incoming | Where-Object {{ $existing.ContainsKey($_.op_id) }} | ForEach-Object {{ $_.op_id }})
    if ($nuevas.Count) {{
        # Garantiza que el archivo termine en salto de línea antes de añadir.
        $bytes = [IO.File]::ReadAllBytes($csv)
        $prefix = if ($bytes.Length -and $bytes[$bytes.Length - 1] -ne 10) {{ "`r`n" }} else {{ '' }}
        $lines = $nuevas | Select-Object -Property $cols | ConvertTo-Csv -NoTypeInformation | Select-Object -Skip 1
        [IO.File]::AppendAllText($csv, $prefix + ($lines -join "`r`n") + "`r`n", (New-Object Text.UTF8Encoding $false))
    }}
}} finally {{
    Remove-Item -LiteralPath $inc -Force -ErrorAction SilentlyContinue
}}
$count = @{{}}
Import-Csv -LiteralPath $csv -Encoding UTF8 | ForEach-Object {{ $count[$_.op_id] = 1 + [int]$count[$_.op_id] }}
[pscustomobject]@{{
    archivo     = $csv
    anadidas    = @($nuevas | ForEach-Object {{ $_.op_id }})
    ya_estaban  = $yaEstaban
    presentes   = @($incoming | Where-Object {{ $count.ContainsKey($_.op_id) }} | ForEach-Object {{ $_.op_id }})
    duplicados  = @($count.Keys | Where-Object {{ $count[$_] -gt 1 }})
    filas_total = [int]($count.Values | Measure-Object -Sum).Sum
}}
"""


def _discard_incoming(session: Session, incoming: str) -> None:
    """Mejor esfuerzo: no deja actividad.entrante.<token>.csv en BOSGAME si la fusión no llegó a ejecutarse."""
    try:
        session.run_ps(PS_INSIDE_FN + f"""
$root = {ps_str(session.personal_root)}
$p = Resolve-Inside $root {ps_str(incoming)}
Remove-Item -LiteralPath $p -Force -ErrorAction SilentlyContinue
""", timeout_s=30)
    except (RemoteError, OSError):
        pass


_SYNC_LOCK = threading.Lock()  # la sincronización automática y la manual (acción 24) nunca se solapan


def sync_pass(session: Session) -> dict:
    """Sube las filas pendientes sin duplicar. Devuelve el resumen; lanza SyncError si no se pudo."""
    with _SYNC_LOCK:
        return _sync_pass(session)


def _sync_pass(session: Session) -> dict:
    log = session.log
    pending = log.pending_ids()
    if not pending:
        return {"pendientes": 0, "anadidas": [], "ya_estaban": [], "presentes": [], "duplicados": [],
                "filas_total": None, "archivo": None}
    wanted = set(pending)
    rows = [r for r in log.rows() if r["op_id"] in wanted]
    missing_locally = wanted - {r["op_id"] for r in rows}
    if missing_locally:  # no deberían existir; se descartan para no bloquear la cola
        log.mark_synced(list(missing_locally))
    if not rows:
        return {"pendientes": 0, "anadidas": [], "ya_estaban": [], "presentes": [], "duplicados": [],
                "filas_total": None, "archivo": None}
    try:
        root = session.personal_root
        remote_csv = join_inside(root, REMOTE_CSV)
        token = uuid.uuid4().hex[:12]
        incoming = join_inside(root, f"actividad.entrante.{token}.csv")
    except PathValidationError as e:
        raise SyncError(str(e)) from e
    tmp = log.folder / f"sincronizar.{token}.csv"
    with tmp.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    try:
        session.backend.upload(str(tmp), incoming)
        res = session.run_ps(_merge_body(session, remote_csv, incoming), timeout_s=120)
    except (RemoteError, OSError) as e:
        _discard_incoming(session, incoming)
        raise SyncError(f"No se pudo sincronizar: {e}") from e
    finally:
        tmp.unlink(missing_ok=True)
    if not res.ok:
        _discard_incoming(session, incoming)
        raise SyncError(f"BOSGAME rechazó la sincronización: {res.error}")
    d = res.data
    for k in ("anadidas", "ya_estaban", "presentes", "duplicados"):
        d[k] = as_list(d.get(k))
    present = set(d["presentes"])
    log.mark_synced([i for i in pending if i in present])
    d["pendientes"] = len(rows)
    return d


def sync_history(session: Session, final_pass: bool = True) -> OpResult:
    pending = len(session.log.pending_ids())
    op = OpResult(24, "Sincronizar historial con BOSGAME", params={"pendientes": pending},
                  destination=_safe_remote(session, REMOTE_CSV))
    op.command = ("[SFTP] put filas pendientes → actividad.entrante.<token>.csv\n"
                  "[BOSGAME] Import-Csv; añadir al final de actividad.csv solo los op_id que no estén; "
                  "releer y comprobar presencia y duplicados")
    if not session.connected:
        op.error = f"Sin conexión con BOSGAME: {pending} operación(es) quedan pendientes y se sincronizarán después."
        return session.record(op)
    try:
        d = sync_pass(session)
    except SyncError as e:
        op.error = f"{e} Las operaciones siguen pendientes; no se perdió nada."
        return session.record(op)
    op.executed = True
    op.data = d
    left = len(session.log.pending_ids())
    op.verified = not d["duplicados"] and left == 0
    op.message = (f"{len(d['anadidas'])} fila(s) añadidas, {len(d['ya_estaban'])} ya estaban (no se duplicaron)"
                  + (f"; actividad.csv tiene {d['filas_total']} fila(s)" if d["filas_total"] is not None else "")
                  + (f". ATENCIÓN: op_id duplicados en BOSGAME: {', '.join(d['duplicados'])}" if d["duplicados"] else "")
                  + (f". Quedan {left} pendiente(s)." if left else ". Sin pendientes."))
    session.record(op)
    if final_pass:
        _silent_pass(session)  # sube también la fila de esta misma sincronización
    return op


def generate_report(session: Session, scope: str = "sesion") -> OpResult:
    """Genera el informe HTML en local y lo sube a Informes con verificación SHA-256."""
    s, c = session.config.student, session.config.connection
    ts = now_local()
    label = "Sesión actual" if scope == "sesion" else "Todas las sesiones"
    op = OpResult(24, "Generar informe", params={"alcance": label})
    rows = session.log.rows()
    if scope == "sesion":
        rows = [r for r in rows if r.get("sesion") == session.session_id]
    name = f"informe_{s.student_id or 'sin-id'}_{session.session_id}_{ts:%H%M%S}.html"
    local = session.config.local_path(REPORTS) / name
    ctx = ReportContext(APP_NAME + " " + APP_VERSION, s.full_name, s.group, s.student_id, session.session_id,
                        session.remote.computer_name or c.host_name, f"{c.address}:{c.port}", label, ts)
    local.write_text(build_html(ctx, rows, set(session.log.pending_ids())), encoding="utf-8")
    op.executed = True
    op.source = str(local)
    op.data = {"local": str(local), "operaciones": len(rows)}
    if not session.connected:
        op.error = f"Informe guardado solo en local ({local}); sin conexión para subirlo a BOSGAME."
        return session.record(op)
    try:
        folder = join_inside(session.personal_root, REPORTS)
        remote = join_inside(session.personal_root, REPORTS, name)
    except PathValidationError as e:
        op.error = f"Informe guardado en local; no se pudo subir: {e}"
        return session.record(op)
    up = upload_verified(session, local, folder, remote)
    op.destination = up.remote_path or remote
    op.evidence = up.remote_path
    op.data.update({"remoto": up.remote_path, "sha256": up.sha256})
    op.verified = up.verified
    op.error = up.error
    op.message = (f"Informe de {len(rows)} operación(es) guardado en {local} y en {up.remote_path} "
                  f"(SHA-256 {up.sha256[:16]}… coincide)." if up.verified else "")
    return session.record(op)


def save_history_and_report(session: Session, scope: str = "sesion") -> list[OpResult]:
    """Flujo completo de la acción 24: sincronizar, generar el informe y sincronizar sus propias filas."""
    first = sync_history(session, final_pass=False)
    report = generate_report(session, scope)
    _silent_pass(session)
    return [first, report]


def _silent_pass(session: Session) -> None:
    if session.connected:
        try:
            sync_pass(session)
        except SyncError:
            pass  # quedan pendientes y se verán en la interfaz


def _safe_remote(session: Session, *parts: str) -> str:
    try:
        return join_inside(session.personal_root, *parts)
    except PathValidationError:
        return ""

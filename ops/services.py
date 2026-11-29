"""Acciones 13 y 14: consultar servicios y administrar el servicio de práctica.

El estado se lee del Administrador de control de servicios (Get-Service y
Win32_Service); nunca se deduce el servicio a partir del número de puerto.
"""
from __future__ import annotations

import re

from app.session import Session
from core.result import OpResult
from remote.ps import as_list, ps_str, ps_str_array
from ops.common import run_body

SERVICE_NAME_RE = re.compile(r"[A-Za-z0-9_.\-]{1,80}")

ACTIONS = {  # acción → (cmdlet, estado esperado, nombre visible)
    "start": ("Start-Service", "Running", "Iniciar"),
    "stop": ("Stop-Service", "Stopped", "Detener"),
    "restart": ("Restart-Service", "Running", "Reiniciar"),
}


def validate_service_name(name: str) -> str:
    name = (name or "").strip()
    if not SERVICE_NAME_RE.fullmatch(name):
        raise ValueError(f"Nombre de servicio no válido: {name!r}")
    return name


# -- Acción 13 ------------------------------------------------------------------
def _query_body(names: list[str]) -> str:
    return f"""
@(foreach ($n in {ps_str_array(names)}) {{
    $s = Get-Service -Name $n -ErrorAction SilentlyContinue
    if (-not $s) {{ [pscustomobject]@{{ nombre = $n; existe = $false }}; continue }}
    $w = Get-CimInstance Win32_Service -Filter "Name='$($s.Name)'" -ErrorAction SilentlyContinue
    [pscustomobject]@{{
        nombre  = $s.Name
        existe  = $true
        mostrar = $s.DisplayName
        estado  = [string]$s.Status
        inicio  = [string]$s.StartType
        pid     = if ($w -and $w.ProcessId) {{ [int]$w.ProcessId }} else {{ $null }}
        cuenta  = if ($w) {{ $w.StartName }} else {{ $null }}
        ruta    = if ($w) {{ $w.PathName }} else {{ $null }}
    }}
}})
"""


def query_services(session: Session) -> OpResult:
    lab = session.config.lab
    names = list(dict.fromkeys(lab.services_to_query + ([lab.practice_service] if lab.practice_service else [])))
    op = OpResult(13, "Consultar servicios", params={"servicios": names, "fuente": "Get-Service + Win32_Service"})
    if not names:
        op.error = "No hay servicios definidos. Añádelos en 'Servicios a consultar' (Conexión y estudiante)."
        return session.record(op)
    if run_body(session, op, _query_body([validate_service_name(n) for n in names])):
        rows = as_list(op.data)
        for r in rows:
            r["practica"] = r["nombre"].lower() == lab.practice_service.lower() if lab.practice_service else False
        op.data = rows
        missing = [r["nombre"] for r in rows if not r["existe"]]
        op.verified = len(rows) == len(names)
        op.message = (f"{len(rows)} servicio(s): "
                      + ", ".join(f"{r['nombre']} = {r.get('estado') or 'no existe'}" for r in rows) + "."
                      + (f" No existen en BOSGAME: {', '.join(missing)}." if missing else ""))
    return session.record(op)


# -- Acción 14 ------------------------------------------------------------------
def service_body(name: str, action: str, wait_s: int = 30) -> str:
    """Plantilla controlada: ejecuta la acción sobre UN servicio y devuelve el estado antes/después."""
    cmdlet, target, _ = ACTIONS[action]
    name = validate_service_name(name)
    return f"""
$n = {ps_str(name)}
$svc = Get-Service -Name $n
$antes = [string]$svc.Status
$pidAntes = [int](Get-CimInstance Win32_Service -Filter "Name='$n'").ProcessId
{cmdlet} -Name $n
$svc = Get-Service -Name $n
try {{ $svc.WaitForStatus('{target}', [TimeSpan]::FromSeconds({int(wait_s)})) }} catch {{ }}
$svc = Get-Service -Name $n
[pscustomobject]@{{
    servicio    = $svc.Name
    antes       = $antes
    despues     = [string]$svc.Status
    esperado    = '{target}'
    pid_antes   = $pidAntes
    pid_despues = [int](Get-CimInstance Win32_Service -Filter "Name='$n'").ProcessId
    instante    = (Get-Date).ToString('o')
}}
"""


def evaluate_service_result(op: OpResult, action: str) -> None:
    d = op.data or {}
    _, target, label = ACTIONS[action]
    ok = d.get("despues") == target
    if action == "restart" and ok and d.get("antes") == "Running" and d.get("pid_antes"):
        ok = d.get("pid_antes") != d.get("pid_despues")  # el reinicio real cambia el proceso
    op.verified = ok
    op.message = (f"{label}: {d.get('servicio')} pasó de {d.get('antes')} a {d.get('despues')} "
                  f"(PID {d.get('pid_antes') or '—'} → {d.get('pid_despues') or '—'})."
                  + ("" if ok else f" Se esperaba {target}" + (" con un PID nuevo" if action == "restart" else "") + "."))


def permission_hint(session: Session, error: str) -> str:
    low = error.lower()
    if not session.remote.is_admin or "cannot open" in low or "access" in low or "acceso" in low:
        return error + " Administrar servicios requiere una cuenta administradora en BOSGAME."
    return error


def manage_service(session: Session, action: str) -> OpResult:
    if action not in ACTIONS:
        raise ValueError(f"Acción no válida: {action}")
    name = session.config.lab.practice_service
    op = OpResult(14, f"{ACTIONS[action][2]} servicio de práctica", params={"servicio": name, "accion": action},
                  destination=name)
    if not name:
        op.error = "No hay servicio de práctica autorizado. Configúralo en 'Conexión y estudiante'."
        return session.record(op)
    if run_body(session, op, service_body(name, action), timeout_s=90):
        evaluate_service_result(op, action)
    elif op.error:
        op.error = permission_hint(session, op.error)
    return session.record(op)

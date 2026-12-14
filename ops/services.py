"""Acciones 13 y 14: consultar servicios y administrar el servicio de práctica.

El estado se lee del Administrador de control de servicios (Get-Service y
Win32_Service); nunca se deduce el servicio a partir del número de puerto.
"""
from __future__ import annotations

import re

from app.session import Session
from core.result import OpResult
from remote.ps import PS_NOWMI_FN, as_list, ps_str, ps_str_array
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
    """Una sola lectura del Administrador de servicios y una de WMI (antes: dos consultas por servicio)."""
    return PS_NOWMI_FN + f"""
$nombres = {ps_str_array(names)}
$svc = @{{}}
$sinPermiso = @{{}}
# Cada servicio por su nombre: una cuenta estándar en sesión remota no puede ENUMERAR el Administrador de
# servicios, pero sí abrir un servicio concreto. sc.exe distingue «no existe» (1060) de «acceso denegado» (5).
foreach ($n in $nombres) {{
    $s = Get-Service -Name $n -ErrorAction SilentlyContinue
    if ($s) {{ $svc[$n.ToLower()] = $s; continue }}
    $sc = (sc.exe query $n) -join ' '
    if ($sc -match 'OpenService[^0-9]*5:') {{ $sinPermiso[$n.ToLower()] = $true }}   # 5 = acceso denegado; 1060 = no existe
}}
$wmi = @{{}}
$conWmi = $true
try {{ Get-CimInstance Win32_Service -ErrorAction Stop | ForEach-Object {{ $wmi[$_.Name.ToLower()] = $_ }} }}
catch {{ $conWmi = $false }}   # cuenta estándar por PSRP: PID con sc.exe y cuenta/ejecutable desde el registro
@(foreach ($n in $nombres) {{
    $s = $svc[$n.ToLower()]
    if ($sinPermiso[$n.ToLower()]) {{
        [pscustomobject]@{{ nombre = $n; existe = $true; estado = 'Sin permiso de consulta'; sin_permiso = $true }}; continue }}
    if (-not $s) {{ [pscustomobject]@{{ nombre = $n; existe = $false }}; continue }}
    $w = $wmi[$s.Name.ToLower()]
    $reg = if (-not $w) {{ Get-ItemProperty -LiteralPath "HKLM:\\SYSTEM\\CurrentControlSet\\Services\\$($s.Name)" -ErrorAction SilentlyContinue }}
    $svcPid = if ($w) {{ [int]$w.ProcessId }} elseif ([string]$s.Status -eq 'Running') {{ Get-SvcPid $s.Name }} else {{ 0 }}
    [pscustomobject]@{{
        nombre  = $s.Name
        existe  = $true
        mostrar = $s.DisplayName
        estado  = [string]$s.Status
        inicio  = [string]$s.StartType
        pid     = if ($svcPid) {{ $svcPid }} else {{ $null }}
        cuenta  = if ($w) {{ $w.StartName }} elseif ($reg) {{ $reg.ObjectName }} else {{ $null }}
        ruta    = if ($w) {{ $w.PathName }} elseif ($reg) {{ $reg.ImagePath }} else {{ $null }}
    }}
}})
"""


_LIST_ALL = r"""
$todos = $null
try { $todos = @(Get-Service -ErrorAction Stop) } catch { }
if ($todos) {
    @($todos | Sort-Object DisplayName | ForEach-Object {
        [pscustomobject]@{ nombre = $_.Name; mostrar = $_.DisplayName; estado = [string]$_.Status; inicio = [string]$_.StartType } })
} else {
    # Sin permiso para enumerar (cuenta estándar por PSRP): nombres desde el registro y estado servicio por servicio.
    $inicio = @{ 0 = 'Boot'; 1 = 'System'; 2 = 'Automatic'; 3 = 'Manual'; 4 = 'Disabled' }
    @(Get-ChildItem 'HKLM:\SYSTEM\CurrentControlSet\Services' -ErrorAction SilentlyContinue | ForEach-Object {
        $r = Get-ItemProperty -LiteralPath $_.PSPath -ErrorAction SilentlyContinue
        if ($r -and ($r.Type -band 0x30) -and $r.ImagePath) {
            $s = Get-Service -Name $_.PSChildName -ErrorAction SilentlyContinue
            $mostrar = if ($s) { $s.DisplayName } elseif ($r.DisplayName -and -not ([string]$r.DisplayName).StartsWith('@')) { $r.DisplayName } else { $_.PSChildName }
            [pscustomobject]@{ nombre = $_.PSChildName; mostrar = $mostrar
                               estado = if ($s) { [string]$s.Status } else { 'Sin permiso de consulta' }
                               inicio = $inicio[[int]$r.Start] }
        } } | Sort-Object mostrar)
}
"""


def list_all(session: Session) -> OpResult:
    """Todos los servicios de BOSGAME (para elegir cuáles consultar). Consulta auxiliar: no se registra."""
    op = OpResult(13, "Listar servicios de BOSGAME", params={"fuente": "Get-Service"})
    if run_body(session, op, _LIST_ALL):
        op.data = as_list(op.data)
        op.verified = bool(op.data)
        op.message = f"{len(op.data)} servicio(s) en BOSGAME."
    return op.finish()


def query_services(session: Session) -> OpResult:
    lab = session.config.lab
    names = list(dict.fromkeys(lab.services_to_query + ([lab.practice_service] if lab.practice_service else [])))
    op = OpResult(13, "Consultar servicios", params={"servicios": names, "fuente": "Get-Service por nombre + Win32_Service (sin WMI: sc.exe y registro)"})
    if not names:
        op.error = "No hay servicios definidos. Añádelos en 'Servicios a consultar' (Conexión y operador)."
        return session.record(op)
    if run_body(session, op, _query_body([validate_service_name(n) for n in names])):
        rows = as_list(op.data)
        for r in rows:
            r["practica"] = r["nombre"].lower() == lab.practice_service.lower() if lab.practice_service else False
        op.data = rows
        missing = [r["nombre"] for r in rows if not r["existe"]]
        denied = [r["nombre"] for r in rows if r.get("sin_permiso")]
        op.verified = len(rows) == len(names)
        op.message = (f"{len(rows)} servicio(s): "
                      + ", ".join(f"{r['nombre']} = {r.get('estado') or 'no existe'}" for r in rows) + "."
                      + (f" No existen en BOSGAME: {', '.join(missing)}." if missing else "")
                      + (f" Existen, pero la cuenta actual no tiene permiso para consultarlos: {', '.join(denied)} "
                         "(servicios de infraestructura)." if denied else ""))
    return session.record(op)


# -- Acción 14 ------------------------------------------------------------------
def service_body(name: str, action: str, wait_s: int = 30) -> str:
    """Plantilla controlada: ejecuta la acción sobre UN servicio y devuelve el estado antes/después."""
    cmdlet, target, _ = ACTIONS[action]
    name = validate_service_name(name)
    return PS_NOWMI_FN + f"""
$n = {ps_str(name)}
$svc = Get-Service -Name $n
$antes = [string]$svc.Status
$pidAntes = Get-SvcPid $n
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
    pid_despues = Get-SvcPid $n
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
    if "cannot open" in low or "access" in low or "acceso" in low or "permiso" in low or "no se puede abrir" in low:
        return (error + " La cuenta actual no tiene permiso sobre este servicio: solo se administra el servicio "
                "autorizado (p. ej. SemestralTCP); no se deben elevar privilegios.")
    return error


def manage_service(session: Session, action: str) -> OpResult:
    if action not in ACTIONS:
        raise ValueError(f"Acción no válida: {action}")
    name = session.config.lab.practice_service
    op = OpResult(14, f"{ACTIONS[action][2]} servicio de práctica", params={"servicio": name, "accion": action},
                  destination=name)
    if not name:
        op.error = "No hay servicio de práctica autorizado. Configúralo en 'Conexión y operador'."
        return session.record(op)
    if run_body(session, op, service_body(name, action), timeout_s=90):
        evaluate_service_result(op, action)
    elif op.error:
        op.error = permission_hint(session, op.error)
    return session.record(op)

"""Acciones 5 a 9: sistema, CPU, RAM, almacenamiento y procesos.

Todas las consultas usan CIM/WMI, cuyos nombres de clase no dependen del
idioma de Windows. Get-Counter usa nombres traducidos ("\\Procesador(_Total)\\...")
y fallaría en un Windows en español.
"""
from __future__ import annotations

from datetime import datetime

from app.session import Session
from core.result import OpResult
from core.units import KIB
from remote.ps import PS_NOWMI_FN, as_list, ps_int
from ops.common import run_body

TEST_MARKER = "CoreSyncCarga"  # se incluye en la línea de comandos del proceso de prueba


# -- Acción 5 ---------------------------------------------------------------
SYSTEM_FIELDS = [  # (clave, etiqueta, fuente)
    ("equipo", "Nombre del equipo", "$env:COMPUTERNAME"),
    ("fabricante", "Fabricante", "Win32_ComputerSystem.Manufacturer"),
    ("modelo", "Modelo", "Win32_ComputerSystem.Model"),
    ("so", "Sistema operativo", "Win32_OperatingSystem.Caption"),
    ("version", "Versión de Windows", "Win32_OperatingSystem.Version"),
    ("compilacion", "Compilación", "Win32_OperatingSystem.BuildNumber"),
    ("arquitectura", "Arquitectura", "Win32_OperatingSystem.OSArchitecture"),
    ("procesador", "Procesador", "Win32_Processor.Name"),
    ("nucleos", "Núcleos físicos", "Win32_Processor.NumberOfCores"),
    ("hilos", "Procesadores lógicos", "Win32_Processor.NumberOfLogicalProcessors"),
    ("mhz", "Frecuencia máxima (MHz)", "Win32_Processor.MaxClockSpeed"),
    ("memoria_instalada", "Memoria instalada", "Σ Win32_PhysicalMemory.Capacity"),
    ("memoria_visible", "Memoria utilizable por Windows", "Win32_ComputerSystem.TotalPhysicalMemory"),
    ("arranque", "Último arranque", "Win32_OperatingSystem.LastBootUpTime"),
]

_SYSTEM = PS_NOWMI_FN + r"""
function Get-Safe([scriptblock]$sb) { try { & $sb } catch { $null } }
$cs  = Get-Safe { Get-CimInstance Win32_ComputerSystem -ErrorAction Stop }
$os  = Get-Safe { Get-CimInstance Win32_OperatingSystem -ErrorAction Stop }
$cpu = Get-Safe { Get-CimInstance Win32_Processor -ErrorAction Stop | Select-Object -First 1 }
$mem = Get-Safe { (Get-CimInstance Win32_PhysicalMemory -ErrorAction Stop | Measure-Object -Property Capacity -Sum).Sum }
# Alternativa sin WMI (cuenta estándar por PSRP): registro, .NET y API de Windows.
$reg  = Get-Safe { Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion' }
$bios = Get-Safe { Get-ItemProperty 'HKLM:\HARDWARE\DESCRIPTION\System\BIOS' }
$cpur = Get-Safe { Get-ItemProperty 'HKLM:\HARDWARE\DESCRIPTION\System\CentralProcessor\0' }
$ci   = Get-Safe { Add-Type -AssemblyName Microsoft.VisualBasic; New-Object Microsoft.VisualBasic.Devices.ComputerInfo }
$nat  = Get-Safe { Use-CsNative; $kb = 0L; if ([CoreSync.Native]::GetPhysicallyInstalledSystemMemory([ref]$kb)) {
                     [pscustomobject]@{ mem = $kb * 1KB; up = [CoreSync.Native]::GetTickCount64() } } }
$build = if ($reg) { [int]$reg.CurrentBuildNumber } else { 0 }
$name = if ($reg) { [string]$reg.ProductName } else { $null }
if ($name -and $build -ge 22000) { $name = $name -replace 'Windows 10', 'Windows 11' }   # el registro no lo actualiza
[pscustomobject]@{
    equipo            = $env:COMPUTERNAME
    fabricante        = if ($cs) { $cs.Manufacturer } else { $bios.SystemManufacturer }
    modelo            = if ($cs) { $cs.Model } else { $bios.SystemProductName }
    so                = if ($os) { $os.Caption } else { $name }
    version           = if ($os) { $os.Version } elseif ($reg) { "10.0.$build" + $(if ($reg.DisplayVersion) { " ($($reg.DisplayVersion))" }) } else { $null }
    compilacion       = if ($os) { $os.BuildNumber } elseif ($reg) { "$build.$($reg.UBR)" } else { $null }
    arquitectura      = if ($os) { $os.OSArchitecture } elseif ([Environment]::Is64BitOperatingSystem) { '64 bits' } else { '32 bits' }
    procesador        = if ($cpu) { $cpu.Name.Trim() } elseif ($cpur) { ([string]$cpur.ProcessorNameString).Trim() } else { $null }
    nucleos           = $cpu.NumberOfCores
    hilos             = if ($cpu) { $cpu.NumberOfLogicalProcessors } else { [Environment]::ProcessorCount }
    mhz               = if ($cpu) { $cpu.MaxClockSpeed } else { $cpur.'~MHz' }
    memoria_instalada = if ($mem) { $mem } else { $nat.mem }
    memoria_visible   = if ($cs) { $cs.TotalPhysicalMemory } else { $ci.TotalPhysicalMemory }
    arranque          = if ($os) { $os.LastBootUpTime.ToString('o') } elseif ($nat) { (Get-Date).AddMilliseconds(-[double]$nat.up).ToString('o') } else { $null }
    fuente            = if ($os) { 'WMI/CIM' } else { 'Registro, .NET y API de Windows (sin WMI)' }
}
"""


def system_info(session: Session) -> OpResult:
    op = OpResult(5, "Consultar información del sistema")
    if run_body(session, op, _SYSTEM):
        d = op.data or {}
        op.data = d
        missing = [label for key, label, _ in SYSTEM_FIELDS if d.get(key) in (None, "")]
        op.params["fuente"] = d.get("fuente")
        op.verified = bool(d.get("equipo"))
        op.message = (f"Datos obtenidos ({d.get('fuente')})." +
                      (f" No disponibles: {', '.join(missing)}." if missing else ""))
    return session.record(op)


# -- Acción 6 ---------------------------------------------------------------
def _cpu_body(interval_ms: int) -> str:
    """Dos muestras separadas por el intervalo. Con WMI: contador bruto de _Total. Sin WMI: GetSystemTimes
    (tiempo inactivo, de núcleo y de usuario de todos los procesadores); ambos independientes del idioma."""
    return PS_NOWMI_FN + f"""
$q = "SELECT PercentProcessorTime, Timestamp_Sys100NS FROM Win32_PerfRawData_PerfOS_Processor WHERE Name='_Total'"
$fuente = 'Win32_PerfRawData_PerfOS_Processor (_Total)'
$t0 = Get-Date
try {{
    $a = Get-CimInstance -Query $q -ErrorAction Stop
    Start-Sleep -Milliseconds {ps_int(interval_ms)}
    $b = Get-CimInstance -Query $q -ErrorAction Stop
    $dt = [double]$b.Timestamp_Sys100NS - [double]$a.Timestamp_Sys100NS
    $di = [double]$b.PercentProcessorTime - [double]$a.PercentProcessorTime   # acumula tiempo INACTIVO
}} catch {{
    Use-CsNative
    $fuente = 'GetSystemTimes (API de Windows, sin WMI)'
    $i0 = 0L; $k0 = 0L; $u0 = 0L; $i1 = 0L; $k1 = 0L; $u1 = 0L
    $t0 = Get-Date
    [void][CoreSync.Native]::GetSystemTimes([ref]$i0, [ref]$k0, [ref]$u0)
    Start-Sleep -Milliseconds {ps_int(interval_ms)}
    [void][CoreSync.Native]::GetSystemTimes([ref]$i1, [ref]$k1, [ref]$u1)
    $dt = [double](($k1 - $k0) + ($u1 - $u0))            # el tiempo de núcleo incluye el inactivo
    $di = [double]($i1 - $i0)
}}
$t1 = Get-Date
$uso = if ($dt -gt 0) {{ [math]::Round([math]::Max(0, [math]::Min(100, (1 - $di / $dt) * 100)), 1) }} else {{ $null }}
[pscustomobject]@{{
    porcentaje   = $uso
    inicio       = $t0.ToString('o')
    fin          = $t1.ToString('o')
    intervalo_ms = {ps_int(interval_ms)}
    medido_ms    = [math]::Round(($t1 - $t0).TotalMilliseconds, 0)
    logicos      = [Environment]::ProcessorCount
    fuente       = $fuente
}}
"""


def cpu_usage(session: Session, record: bool = True) -> OpResult:
    interval_ms = int(session.config.lab.cpu_interval_s * 1000)
    op = OpResult(6, "Consultar uso de CPU", params={"intervalo_ms": interval_ms,
                                                    "fuente": "Win32_PerfRawData_PerfOS_Processor (_Total)"})
    if run_body(session, op, _cpu_body(interval_ms), timeout_s=30 + interval_ms / 1000):
        d = op.data or {}
        op.params["fuente"] = d.get("fuente") or op.params["fuente"]
        value = d.get("porcentaje")
        op.verified = value is not None and 0 <= value <= 100
        op.message = f"CPU {value} % medido entre {_hms(d.get('inicio'))} y {_hms(d.get('fin'))}."
    if record:
        session.record(op)
    else:
        op.finish()
    return op


def _cpu_load_body(seconds: int, max_procs: int) -> str:
    # Un bucle activo por procesador lógico (con tope). El marcador en la línea de comandos permite
    # identificar estos procesos en la acción 9 y detenerlos (stop_cpu_load). Los bucles corren con
    # prioridad BAJA: suben la CPU al 100 % pero ceden ante cualquier otro comando, así que BOSGAME
    # (y la propia sesión SSH) siguen respondiendo durante la carga.
    return f"""
$n = [Math]::Min([Environment]::ProcessorCount, {ps_int(max_procs)})
$loop = '[Diagnostics.Process]::GetCurrentProcess().PriorityClass=''Idle'';$end=(Get-Date).AddSeconds({ps_int(seconds)});while((Get-Date) -lt $end){{}};#{TEST_MARKER}'
$procs = @(1..$n | ForEach-Object {{
    Start-Process -FilePath powershell.exe -ArgumentList '-NoProfile', '-Command', $loop -WindowStyle Hidden -PassThru
}})
$ids = @($procs | ForEach-Object {{ $_.Id }})
$pidsFile = Join-Path $env:TEMP '{TEST_MARKER}.pids'
Set-Content -LiteralPath $pidsFile -Value $ids   # permite detener/identificar la carga sin WMI
$procs | Wait-Process -Timeout {ps_int(seconds + 15)} -ErrorAction SilentlyContinue
$restantes = @($procs | Where-Object {{ -not $_.HasExited }})
$restantes | Stop-Process -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $pidsFile -Force -ErrorAction SilentlyContinue
[pscustomobject]@{{ procesos = $n; pids = $ids; segundos = {ps_int(seconds)}; forzados = $restantes.Count }}
"""


def generate_cpu_load(session: Session, seconds: int = 20, max_procs: int = 16) -> OpResult:
    """Genera carga de prueba en BOSGAME. Bloquea el hilo de trabajo durante `seconds` (o hasta que se detenga)."""
    seconds = max(3, min(int(seconds), 120))
    op = OpResult(6, "Generar carga de CPU de prueba",
                  params={"segundos": seconds, "max_procesos": max_procs, "marcador": TEST_MARKER,
                          "prioridad": "baja"})
    if run_body(session, op, _cpu_load_body(seconds, max_procs), timeout_s=seconds + 60):
        d = op.data or {}
        op.verified = len(as_list(d.get("pids"))) == d.get("procesos")
        op.message = (f"{d.get('procesos')} procesos de carga (PID {', '.join(map(str, as_list(d.get('pids'))))}) "
                      f"durante {seconds} s; todos finalizados.")
    elif op.timed_out:
        # El proceso que lanzó la carga ya no responde: no se deja la CPU saturada.
        stop_cpu_load(session, record=False)
    return session.record(op)


def _stop_load_body() -> str:
    return PS_NOWMI_FN + f"""
$marca = '*;#{TEST_MARKER}*'
$pidsFile = Join-Path $env:TEMP '{TEST_MARKER}.pids'
function Get-Carga {{
    try {{
        @(Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" -ErrorAction Stop |
            Where-Object {{ $_.CommandLine -like $marca -and $_.ProcessId -ne $PID }} | ForEach-Object {{ [int]$_.ProcessId }})
    }} catch {{   # sin WMI: solo los PID que registró la carga (y que siguen siendo powershell)
        if (Test-Path -LiteralPath $pidsFile) {{
            @(Get-Content -LiteralPath $pidsFile | ForEach-Object {{ Get-Process -Id ([int]$_) -ErrorAction SilentlyContinue }} |
              Where-Object {{ $_.ProcessName -eq 'powershell' -and $_.Id -ne $PID }} | ForEach-Object {{ $_.Id }})
        }} else {{ @() }}
    }}
}}
$antes = @(Get-Carga)
$antes | ForEach-Object {{ Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }}
Start-Sleep -Milliseconds 500
$quedan = @(Get-Carga)
if (-not $quedan) {{ Remove-Item -LiteralPath $pidsFile -Force -ErrorAction SilentlyContinue }}
[pscustomobject]@{{ terminados = $antes; quedan = $quedan.Count }}
"""


def stop_cpu_load(session: Session, record: bool = True) -> OpResult:
    """Detiene la carga de prueba: termina SOLO los procesos con el marcador de CoreSync (nada más)."""
    op = OpResult(6, "Detener carga de CPU de prueba", params={"marcador": TEST_MARKER})
    if run_body(session, op, _stop_load_body(), timeout_s=60):
        d = op.data or {}
        killed = as_list(d.get("terminados"))
        op.verified = not d.get("quedan")
        op.message = (f"{len(killed)} proceso(s) de carga terminados (PID {', '.join(map(str, killed))})."
                      if killed else "No había procesos de carga en ejecución.")
        if not op.verified:
            op.message += f" Quedan {d.get('quedan')} sin terminar."
    return session.record(op) if record else op.finish()


# -- Acción 7 ---------------------------------------------------------------
_RAM = PS_NOWMI_FN + r"""
try {
    $os = Get-CimInstance Win32_OperatingSystem -ErrorAction Stop
    $total = [long]$os.TotalVisibleMemorySize; $libre = [long]$os.FreePhysicalMemory
    $fuente = 'Win32_OperatingSystem: TotalVisibleMemorySize y FreePhysicalMemory (KiB)'
} catch {
    Add-Type -AssemblyName Microsoft.VisualBasic
    $ci = New-Object Microsoft.VisualBasic.Devices.ComputerInfo
    $total = [long]($ci.TotalPhysicalMemory / 1KB); $libre = [long]($ci.AvailablePhysicalMemory / 1KB)
    $fuente = 'ComputerInfo (.NET, GlobalMemoryStatusEx): memoria física total y disponible (sin WMI)'
}
[pscustomobject]@{
    total_kib = $total
    libre_kib = $libre
    instante  = (Get-Date).ToString('o')
    fuente    = $fuente
}
"""
RAM_SOURCE = "Win32_OperatingSystem: TotalVisibleMemorySize y FreePhysicalMemory (KiB)"


def ram_usage(session: Session) -> OpResult:
    op = OpResult(7, "Consultar uso de RAM", params={"fuente": RAM_SOURCE})
    if run_body(session, op, _RAM):
        d = op.data or {}
        total = int(d.get("total_kib") or 0) * KIB
        free = int(d.get("libre_kib") or 0) * KIB
        op.data = {"total": total, "disponible": free, "usada": total - free, "instante": d.get("instante")}
        op.params["fuente"] = d.get("fuente") or op.params["fuente"]
        op.verified = total > 0 and 0 <= free <= total
        op.message = f"RAM usada {(total - free) * 100 / total:.1f} %." if total else "Datos inválidos."
    return session.record(op)


# -- Acción 8 ---------------------------------------------------------------
_STORAGE = PS_NOWMI_FN + r"""
$vols = @{}
try { Get-Volume -ErrorAction Stop | Where-Object DriveLetter | ForEach-Object { $vols[[string]$_.DriveLetter] = $_ } } catch { }
try {
    $discos = @(Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' -ErrorAction Stop | ForEach-Object {
        $v = $vols[$_.DeviceID.TrimEnd(':')]
        [pscustomobject]@{
            unidad = $_.DeviceID; etiqueta = $_.VolumeName; sistema = $_.FileSystem; total = $_.Size; libre = $_.FreeSpace
            contraste_total = if ($v) { $v.Size } else { $null }; contraste_libre = if ($v) { $v.SizeRemaining } else { $null }
            fuente = 'Win32_LogicalDisk'; fuente_contraste = 'Get-Volume'
        }
    })
} catch {
    # Sin WMI: System.IO.DriveInfo, contrastado con la API de Windows GetDiskFreeSpaceEx.
    Use-CsNative
    $discos = @([IO.DriveInfo]::GetDrives() | Where-Object { $_.DriveType -eq 'Fixed' -and $_.IsReady } | ForEach-Object {
        $letra = $_.Name.Substring(0, 1)
        $av = [uint64]0; $tot = [uint64]0; $fr = [uint64]0
        $ok = [CoreSync.Native]::GetDiskFreeSpaceEx($_.Name, [ref]$av, [ref]$tot, [ref]$fr)
        [pscustomobject]@{
            unidad = "${letra}:"; etiqueta = $_.VolumeLabel; sistema = $_.DriveFormat; total = $_.TotalSize; libre = $_.TotalFreeSpace
            contraste_total = if ($ok) { [long]$tot } else { $null }
            contraste_libre = if ($ok) { [long]$fr } else { $null }
            fuente = 'System.IO.DriveInfo (sin WMI)'; fuente_contraste = 'GetDiskFreeSpaceEx (API de Windows)'
        }
    })
}
$discos
"""


def storage(session: Session) -> OpResult:
    op = OpResult(8, "Consultar almacenamiento",
                  params={"fuente": "Win32_LogicalDisk (DriveType=3)", "contraste": "Get-Volume"})
    if run_body(session, op, _STORAGE):
        drives = as_list(op.data)
        for d in drives:
            total, free = d.get("total"), d.get("libre")
            d["usado"] = total - free if total is not None and free is not None else None
            ct, cf = d.get("contraste_total"), d.get("contraste_libre")
            # Coinciden si la diferencia de espacio libre es < 0,1 % (el disco cambia entre lecturas).
            d["coincide"] = (None if ct is None or total is None
                             else ct == total and abs((cf or 0) - (free or 0)) <= max(total * 0.001, 1))
        op.data = drives
        if drives:
            op.params.update(fuente=drives[0].get("fuente"), contraste=drives[0].get("fuente_contraste"))
        op.verified = bool(drives) and all(d["coincide"] is not False for d in drives)
        op.message = f"{len(drives)} unidad(es) fija(s)." + (
            "" if op.verified else f" El contraste con {op.params.get('contraste')} no coincide en alguna unidad.")
    return session.record(op)


# -- Acción 9 ---------------------------------------------------------------
def _processes_body(interval_ms: int) -> str:
    return PS_NOWMI_FN + f"""
$cmd = @{{}}
try {{ Get-CimInstance Win32_Process -Property ProcessId, CommandLine -ErrorAction Stop |
       ForEach-Object {{ $cmd[[int]$_.ProcessId] = $_.CommandLine }} }}
catch {{ # sin WMI: los procesos de la carga de prueba se reconocen por los PID que registró al lanzarlos
    $f = Join-Path $env:TEMP '{TEST_MARKER}.pids'
    if (Test-Path -LiteralPath $f) {{ Get-Content -LiteralPath $f | ForEach-Object {{ $cmd[[int]$_] = ';#{TEST_MARKER}' }} }} }}
$a = @{{}}
Get-Process | ForEach-Object {{ $a[$_.Id] = $_.CPU }}
$t0 = Get-Date
Start-Sleep -Milliseconds {ps_int(interval_ms)}
$seg = ((Get-Date) - $t0).TotalSeconds
$n = [Environment]::ProcessorCount
@(Get-Process | ForEach-Object {{
    $cpu = $_.CPU
    $prev = $a[$_.Id]
    $line = $cmd[[int]$_.Id]
    [pscustomobject]@{{
        pid     = $_.Id
        nombre  = $_.ProcessName
        cpu_pct = if ($cpu -ne $null -and $prev -ne $null) {{ [math]::Round(($cpu - $prev) / $seg / $n * 100, 1) }} else {{ $null }}
        cpu_s   = if ($cpu -ne $null) {{ [math]::Round($cpu, 2) }} else {{ $null }}
        memoria = $_.WorkingSet64
        sesion  = $_.SessionId
        prueba  = [bool]($line -and $line.Contains('{TEST_MARKER}'))
    }}
}})
"""


def processes(session: Session) -> OpResult:
    interval_ms = int(session.config.lab.cpu_interval_s * 1000)
    op = OpResult(9, "Consultar procesos",
                  params={"intervalo_ms": interval_ms,
                          "fuente": "Get-Process + Win32_Process.CommandLine (sin WMI: PID registrados de la carga)"})
    if run_body(session, op, _processes_body(interval_ms), timeout_s=60):
        procs = as_list(op.data)
        op.data = procs
        tests = [p for p in procs if p.get("prueba")]
        op.verified = bool(procs)
        op.message = f"{len(procs)} procesos." + (
            f" Proceso(s) de prueba: {', '.join(str(p['pid']) for p in tests)}." if tests else " Sin procesos de prueba.")
    return session.record(op)


def resource_summary(session: Session) -> list[OpResult]:
    """Resumen del panel principal: CPU, RAM y almacenamiento (cada uno queda registrado)."""
    return [cpu_usage(session), ram_usage(session), storage(session)]


def _live_body(interval_ms: int) -> str:
    return (f"$cpu = & {{ {_cpu_body(interval_ms)} }}\n$ram = & {{ {_RAM} }}\n" + r"""
$letra = $env:SystemDrive.TrimEnd(':')
$d = New-Object IO.DriveInfo $letra
[pscustomobject]@{
    cpu = $cpu.porcentaje; instante = $cpu.fin
    ram_total = [long]$ram.total_kib * 1024; ram_libre = [long]$ram.libre_kib * 1024
    disco = "$letra`:"; disco_total = $d.TotalSize; disco_libre = $d.TotalFreeSpace
}
""")


def live_sample(session: Session) -> OpResult:
    """Lectura silenciosa para el panel en vivo: una sola llamada (CPU, RAM y disco del sistema).
    NO se registra en el historial: no es una operación del operador (las acciones 6, 7 y 8 sí)."""
    op = OpResult(6, "Lectura del panel en vivo", params={"intervalo_ms": 500})
    if run_body(session, op, _live_body(500), timeout_s=45):
        op.verified = op.data.get("cpu") is not None
    return op.finish()


def _hms(iso: str | None) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%H:%M:%S.%f")[:-3]  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return "?"

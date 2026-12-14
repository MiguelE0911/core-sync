"""Acciones 2, 3 y 4: identidad, conexión y carpeta personal."""
from __future__ import annotations

import shutil
import socket
import tempfile
import time
from pathlib import Path
from typing import Callable

from app.config import AppConfig, app_data_dir
from app.session import RemoteIdentity, Session
from core import netprobe
from core.result import OpResult, now_local
from records.activity import COLUMNS
from remote.backend import ConnectParams, RemoteBackend, RemoteError, RemoteTimeout, UnknownHostKey
from remote.ssh_backend import SSHBackend
from remote.ps import PS_NOWMI_FN, ps_str, ps_str_array
from ops.common import run_body

SUBFOLDERS = ["Archivos", "Respaldos", "Restaurados", "Evidencias", "Informes", "Temporales"]

_WHOAMI = PS_NOWMI_FN + r"""
$id = [Security.Principal.WindowsIdentity]::GetCurrent()
$admin = (New-Object Security.Principal.WindowsPrincipal $id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
$so = try { (Get-CimInstance Win32_OperatingSystem -ErrorAction Stop).Caption } catch {
    # Sin WMI (cuenta estándar por PSRP): el registro; desde Windows 11 su ProductName sigue diciendo «Windows 10».
    $r = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
    if ([int]$r.CurrentBuildNumber -ge 22000) { $r.ProductName -replace 'Windows 10', 'Windows 11' } else { $r.ProductName } }
[pscustomobject]@{
    equipo  = $env:COMPUTERNAME
    usuario = $id.Name
    admin   = $admin
    so      = $so
    ps      = $PSVersionTable.PSVersion.ToString()
}
"""


# -- Acción 1 ---------------------------------------------------------------
def record_config_saved(session: Session, remember_password: bool) -> OpResult:
    """Registra el guardado de la configuración y lo comprueba releyendo el archivo y el almacén de credenciales."""
    from app.config import AppConfig, ConfigError, load_password  # import local: evita ciclos

    c = session.config.connection
    op = OpResult(1, "Configurar acceso", destination=str(AppConfig.path()),
                  params={"equipo": c.host_name, "direccion": c.address, "puerto": c.port, "usuario": c.username,
                          "carpeta_base": session.config.lab.base_path,
                          "mecanismo": c.mechanism, "recurso_smb": session.config.lab.smb_share,
                          "puertos_tcp": session.config.lab.ports_text(),
                          "contrasena_guardada": remember_password})
    op.executed = True
    try:
        reloaded = AppConfig.load()
    except ConfigError as e:
        op.error = str(e)
        return session.record(op)
    stored = bool(c.address and c.username and load_password(c))
    op.verified = reloaded == session.config and stored == remember_password
    op.message = ("Configuración guardada y releída sin diferencias; la contraseña "
                  + ("está en el Administrador de credenciales de Windows." if stored else "no se guardó.")
                  + " El archivo JSON no contiene contraseñas.")
    if not op.verified:
        op.message = "La configuración releída no coincide con la guardada."
    return session.record(op)


# -- Acción 3 ---------------------------------------------------------------
def connect_params(cfg: AppConfig, password: str) -> ConnectParams:
    c, lab = cfg.connection, cfg.lab
    return ConnectParams(c.address, c.port, c.username, password, c.timeout_s,
                         smb_share=lab.smb_share, base_path=lab.base_path)


def connect(session: Session, password: str) -> OpResult:
    c = session.config.connection
    op = OpResult(3, "Conectar sesión remota",
                  params={"equipo": c.host_name, "direccion": c.address, "puerto": c.port,
                          "usuario": c.username, "mecanismo": session.backend.name},
                  destination=f"{c.address}:{c.port}", command=_WHOAMI.strip())
    try:
        session.backend.connect(connect_params(session.config, password))
        op.executed = True
        res = session.run_ps(_WHOAMI, timeout_s=30)
        if not res.ok:
            raise RemoteError(f"Conectado, pero PowerShell remoto falló: {res.error}")
        d = res.data or {}
        session.remote = RemoteIdentity(d.get("equipo", ""), d.get("usuario", ""), bool(d.get("admin")),
                                        d.get("so", ""), d.get("ps", ""))
        op.data = d
        # Comprobar el destino: el nombre real debe coincidir con el esperado.
        expected = c.host_name.strip().upper()
        if expected and session.remote.computer_name.upper() != expected:
            op.verified = False
            op.message = (f"Conectado, pero el equipo responde como '{session.remote.computer_name}' "
                          f"y se esperaba '{c.host_name}'. Verifica el destino antes de operar.")
        else:
            op.verified = True
            op.message = (f"Autenticado como {session.remote.user} en {session.remote.computer_name} "
                          f"({'administrador' if session.remote.is_admin else 'cuenta estándar'}) por "
                          f"{session.backend.name}.")
    except UnknownHostKey as e:
        # La interfaz debe pedir confirmación de la huella y reintentar.
        op.error = str(e)
        session.backend.close()
        session.record(op)
        raise
    except RemoteError as e:
        op.error = str(e) + (f" {e.hint}" if e.hint else "")
        session.backend.close()
    finally:
        session.connection_changed.emit(session.connected)
    return session.record(op)


# -- Acción 3: probar la conexión sin abrir sesión -----------------------------
OK, WARN, FAIL, SKIP = "ok", "aviso", "error", "omitido"


def _stage(etapa: str, estado: str, detalle: str, ms: float | None = None) -> dict:
    return {"etapa": etapa, "estado": estado, "detalle": detalle, "ms": None if ms is None else round(ms, 1)}


def test_connection(session: Session, password: str, config: AppConfig | None = None,
                    backend_factory: Callable[[Path], RemoteBackend] | None = None) -> OpResult:
    """Comprueba por etapas si CoreSync podría conectarse a BOSGAME, sin tocar la sesión activa.

    Usa los valores del formulario (aunque no estén guardados) y un backend temporal con una COPIA de
    known_hosts: una huella nueva se informa pero no se guarda ni se confía en ella.
    """
    cfg = config or session.config
    c = cfg.connection
    op = OpResult(3, "Probar conexión", destination=f"{c.address}:{c.port}",
                  params={"equipo": c.host_name, "direccion": c.address, "puerto": c.port, "usuario": c.username,
                          "mecanismo": "prueba por etapas (no abre sesión)"})
    stages: list[dict] = []
    op.data = {"etapas": stages}

    def finish() -> OpResult:
        op.executed = True
        failed = [x for x in stages if x["estado"] == FAIL]
        warned = [x for x in stages if x["estado"] == WARN]
        op.verified = not failed and all(x["estado"] != SKIP for x in stages)
        if failed:
            op.message = f"La conexión no es posible: {failed[0]['etapa']} — {failed[0]['detalle']}"
        else:
            op.message = ("Todas las etapas pasaron." if not warned else
                          "Se puede conectar, con avisos: " + "; ".join(f"{x['etapa']}: {x['detalle']}" for x in warned))
        return session.record(op)

    def skip_from(names: list[str]) -> None:
        stages.extend(_stage(n, SKIP, "No se probó porque una etapa anterior falló.") for n in names)

    psrp = c.mechanism == "psrp"
    later = (["Autenticación PSRP", "PowerShell remoto", "Recurso SMB", "Carpeta base"] if psrp else
             ["Saludo SSH y huella", "Autenticación", "PowerShell remoto", "Carpeta base"])
    port_stage = f"Puerto {c.port} ({'WinRM' if psrp else 'SSH'})"
    if not c.address or not c.username:
        stages.append(_stage("Dirección", FAIL, "Indica la IP o el nombre del equipo y el usuario."))
        skip_from([port_stage] + later)
        return finish()
    if not password:
        stages.append(_stage("Contraseña", FAIL, "Escribe la contraseña (o guárdala en el Administrador de credenciales)."))
        skip_from([port_stage] + later)
        return finish()

    t0 = time.perf_counter()
    try:
        socket.getaddrinfo(c.address, c.port, type=socket.SOCK_STREAM)
        stages.append(_stage("Dirección", OK, f"{c.address} se resuelve correctamente.", (time.perf_counter() - t0) * 1000))
    except socket.gaierror:
        stages.append(_stage("Dirección", FAIL, f"No se pudo resolver '{c.address}'. Usa la IP o revisa el nombre."))
        skip_from([port_stage] + later)
        return finish()

    probe = netprobe.tcp_probe(c.address, c.port, min(max(c.timeout_s, 1.0), 8.0))
    service = "WinRM no está en marcha en BOSGAME" if psrp else "sshd no está en marcha"
    if probe.state == netprobe.ACCEPTED:
        stages.append(_stage(port_stage, OK, f"El puerto {c.port} acepta conexiones.", probe.ms))
    elif probe.state == netprobe.REFUSED:
        stages.append(_stage(port_stage, FAIL, f"El equipo respondió pero rechazó el puerto {c.port}: "
                             f"{service} o escucha en otro puerto.", probe.ms))
        skip_from(later)
        return finish()
    else:
        stages.append(_stage(port_stage, FAIL, f"Sin respuesta en el puerto {c.port}: revisa la IP, la red y el "
                             "firewall. Un equipo encendido también puede filtrar el puerto.", probe.ms))
        skip_from(later)
        return finish()
    if psrp:
        return _test_psrp(cfg, password, stages, finish, skip_from, later, backend_factory)

    tmp = Path(tempfile.mkdtemp(prefix="coresync_prueba_"))
    known = tmp / "known_hosts"
    real = app_data_dir() / "known_hosts"
    if real.exists():
        shutil.copyfile(real, known)
    backend = (backend_factory or SSHBackend)(known)
    params = ConnectParams(c.address, c.port, c.username, password, c.timeout_s)
    try:
        t1 = time.perf_counter()
        fingerprint_new = ""
        try:
            backend.connect(params)
        except UnknownHostKey as e:
            fingerprint_new = f"{e.key_type} SHA256:{e.fingerprint}"
            backend.trust_host_key(c.address, c.port, e.key)  # type: ignore[attr-defined]  # solo en la copia temporal
            backend.connect(params)
        elapsed = (time.perf_counter() - t1) * 1000
        stages.append(_stage("Saludo SSH y huella", WARN if fingerprint_new else OK,
                             (f"Huella nueva {fingerprint_new}: al conectar se pedirá confirmarla (no se guardó)."
                              if fingerprint_new else "La huella coincide con la guardada.")))
        stages.append(_stage("Autenticación", OK, f"{c.username} fue aceptado.", elapsed))
    except RemoteError as e:
        msg = str(e)
        if msg.startswith("Autenticación"):
            stages.append(_stage("Saludo SSH y huella", OK, "El servidor SSH respondió."))
            stages.append(_stage("Autenticación", FAIL, "Usuario o contraseña incorrectos (o la cuenta no puede usar SSH)."))
            skip_from(later[2:])
        else:
            stages.append(_stage("Saludo SSH y huella", FAIL, msg + (f" {e.hint}" if e.hint else "")))
            skip_from(later[1:])
        backend.close(); shutil.rmtree(tmp, ignore_errors=True)
        return finish()
    try:
        if not _stage_powershell(backend, cfg, stages, skip_from, later[3:]):
            return finish()
        _stage_base(backend, cfg, stages)
    finally:
        backend.close()
        shutil.rmtree(tmp, ignore_errors=True)
    return finish()


def _stage_powershell(backend: RemoteBackend, cfg: AppConfig, stages: list, skip_from, rest: list[str]) -> bool:
    c = cfg.connection
    try:
        res = backend.run_ps(_WHOAMI, timeout_s=max(c.command_timeout_s, 30))
    except RemoteTimeout as e:
        stages.append(_stage("PowerShell remoto", FAIL, f"No respondió en {e.timeout_s:.0f} s: BOSGAME está lento "
                             "u ocupado. Sube 'Espera de comandos'."))
        skip_from(rest)
        return False
    except RemoteError as e:
        stages.append(_stage("PowerShell remoto", FAIL, str(e)))
        skip_from(rest)
        return False
    if not res.ok:
        stages.append(_stage("PowerShell remoto", FAIL, f"PowerShell falló: {res.error}"))
        skip_from(rest)
        return False
    d = res.data or {}
    name = str(d.get("equipo", ""))
    expected = c.host_name.strip().upper()
    who = f"{name} · {d.get('usuario')} ({'administrador' if d.get('admin') else 'cuenta estándar'}) · " \
          f"PowerShell {d.get('ps')} · {d.get('so')}"
    if expected and name.upper() != expected:
        stages.append(_stage("PowerShell remoto", WARN,
                             f"Responde como '{name}' y se esperaba '{c.host_name}'. Verifica el destino.",
                             res.duration_s * 1000))
    else:
        stages.append(_stage("PowerShell remoto", OK, who, res.duration_s * 1000))
    return True


def _stage_base(backend: RemoteBackend, cfg: AppConfig, stages: list) -> None:
    base = cfg.lab.base_path
    res = backend.run_ps(f"Test-Path -LiteralPath {ps_str(base)} -PathType Container",
                         timeout_s=max(cfg.connection.command_timeout_s, 30))
    if res.ok and res.data:
        stages.append(_stage("Carpeta base", OK, f"{base} existe.", res.duration_s * 1000))
    elif res.ok:
        stages.append(_stage("Carpeta base", WARN, f"{base} no existe todavía; 'Preparar carpeta personal' la crea.",
                             res.duration_s * 1000))
    else:
        stages.append(_stage("Carpeta base", WARN, f"No se pudo comprobar {base}: {res.error}"))


def _test_psrp(cfg: AppConfig, password: str, stages: list, finish, skip_from, later: list[str],
               backend_factory=None) -> OpResult:
    """Etapas PSRP + SMB: autenticación WinRM, PowerShell remoto, recurso SMB y carpeta base."""
    from remote.psrp_backend import PSRPBackend
    c = cfg.connection
    backend = (backend_factory or (lambda _p: PSRPBackend()))(None)
    try:
        t1 = time.perf_counter()
        try:
            backend.connect(connect_params(cfg, password), with_smb=False)  # type: ignore[call-arg]
        except RemoteError as e:
            stages.append(_stage("Autenticación PSRP", FAIL, str(e) + (f" {e.hint}" if e.hint else "")))
            skip_from(later[1:])
            return finish()
        stages.append(_stage("Autenticación PSRP", OK, f"{c.username} aceptado por WinRM (NTLM/Negotiate, mensajes "
                             "cifrados).", (time.perf_counter() - t1) * 1000))
        if not _stage_powershell(backend, cfg, stages, skip_from, later[2:]):
            return finish()
        t2 = time.perf_counter()
        try:
            unc = backend.check_smb()  # type: ignore[attr-defined]
            stages.append(_stage("Recurso SMB", OK, f"{unc} accesible con la misma cuenta (puerto 445).",
                                 (time.perf_counter() - t2) * 1000))
        except RemoteError as e:
            stages.append(_stage("Recurso SMB", FAIL, str(e) + (f" {e.hint}" if e.hint else "")))
        _stage_base(backend, cfg, stages)
    finally:
        backend.close()
    return finish()


def disconnect(session: Session) -> OpResult:
    op = OpResult(3, "Desconectar sesión remota", destination=session.config.connection.address)
    session.backend.close()
    op.executed = True
    op.verified = not session.connected
    op.message = "Sesión cerrada y recursos liberados." if op.verified else "La sesión sigue activa."
    session.remote = RemoteIdentity()
    session.connection_changed.emit(session.connected)
    return session.record(op)


# -- Acción 4 ---------------------------------------------------------------
def prepare_workspace(session: Session) -> OpResult:
    root = session.personal_root
    header = ",".join(COLUMNS)
    body = f"""
$root = {ps_str(root)}
$subs = {ps_str_array(SUBFOLDERS)}
$full = [IO.Path]::GetFullPath($root)
if ($full.TrimEnd('\\') -ne $root.TrimEnd('\\')) {{ throw "Ruta personal no canónica: $full" }}
$out = @()
foreach ($rel in @('') + $subs) {{
    $p = if ($rel) {{ Join-Path $root $rel }} else {{ $root }}
    $p = [IO.Path]::GetFullPath($p)
    if (-not $p.StartsWith($root, [StringComparison]::OrdinalIgnoreCase)) {{ throw "Ruta fuera de la carpeta personal: $p" }}
    $existia = Test-Path -LiteralPath $p -PathType Container
    if (-not $existia) {{ New-Item -ItemType Directory -Path $p | Out-Null }}
    $out += [pscustomobject]@{{ ruta = $p; tipo = 'Carpeta'; existia = $existia; existe = (Test-Path -LiteralPath $p -PathType Container) }}
}}
$csv = Join-Path $root 'actividad.csv'
$existia = Test-Path -LiteralPath $csv -PathType Leaf
if (-not $existia) {{ [IO.File]::WriteAllText($csv, {ps_str(header)} + "`r`n", (New-Object Text.UTF8Encoding $true)) }}
$out += [pscustomobject]@{{ ruta = $csv; tipo = 'Archivo'; existia = $existia; existe = (Test-Path -LiteralPath $csv -PathType Leaf) }}
$id = Join-Path $root 'identificacion.txt'
$out += [pscustomobject]@{{ ruta = $id; tipo = 'Archivo'; existia = (Test-Path -LiteralPath $id); existe = (Test-Path -LiteralPath $id -PathType Leaf) }}
$out
"""
    op = OpResult(4, "Preparar carpeta personal", params={"carpeta": root}, destination=root, command=body.strip())
    run_body(session, op, body)
    if op.executed and op.data is not None:
        items = op.data if isinstance(op.data, list) else [op.data]
        op.data = items
        # identificacion.txt la genera la acción 2; aquí solo se informa si falta.
        required = [i for i in items if not i["ruta"].lower().endswith("identificacion.txt")]
        missing = [i["ruta"] for i in required if not i["existe"]]
        created = [i["ruta"] for i in items if i["existe"] and not i["existia"]]
        op.verified = not missing
        op.message = (f"Estructura verificada en {root}. Creados: {len(created)}, conservados: "
                      f"{len(items) - len(created)}." if not missing else f"Faltan: {', '.join(missing)}")
    return session.record(op)


# -- Acción 2 ---------------------------------------------------------------
def write_identification(session: Session) -> OpResult:
    s = session.config.student
    root = session.personal_root
    ts = now_local()
    block = (
        "==== CoreSync - Identificación ====\r\n"
        f"Nombre completo: {s.full_name}\r\n"
        f"Grupo: {s.group}\r\n"
        f"Identificador: {s.student_id}\r\n"
        f"Sesión: {session.session_id}\r\n"
        f"Equipo: {session.remote.computer_name}\r\n"
        f"Cliente: CoreSync\r\n"
        f"Fecha: {ts.isoformat(timespec='seconds')}\r\n\r\n"
    )
    body = f"""
$p = Join-Path {ps_str(root)} 'identificacion.txt'
if (-not (Test-Path -LiteralPath {ps_str(root)} -PathType Container)) {{ throw 'La carpeta personal no existe. Ejecuta primero "Preparar carpeta".' }}
[IO.File]::AppendAllText($p, {ps_str(block)}, (New-Object Text.UTF8Encoding $true))
$txt = [IO.File]::ReadAllText($p)
[pscustomobject]@{{ ruta = $p; contiene_sesion = $txt.Contains({ps_str("Sesión: " + session.session_id)}); bytes = (Get-Item -LiteralPath $p -Force).Length }}
"""
    op = OpResult(2, "Identificar al operador",
                  params={"nombre": s.full_name, "grupo": s.group, "id": s.student_id, "sesion": session.session_id},
                  destination=root + "\\identificacion.txt", command=body.strip())
    run_body(session, op, body)
    if op.executed and isinstance(op.data, dict):
        op.verified = bool(op.data.get("contiene_sesion"))
        op.evidence = op.data.get("ruta", "")
        op.message = "identificacion.txt actualizado y verificado." if op.verified else "No se encontró la sesión en el archivo."
    return session.record(op)


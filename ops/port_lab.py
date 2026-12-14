"""Acción 15: diagnosticar, cerrar y restaurar el puerto de práctica.

Menú de instrucciones (la aplicación NO elige la solución; el estudiante elige
y la interfaz muestra la instrucción exacta antes de ejecutarla):
  1 Consultar puertos en escucha
  2 Consultar proceso o servicio (por PID o por nombre)
  3 Detener el servicio de práctica autorizado
  4 Terminar el PID validado del proceso de práctica
  5 Restaurar el servicio de práctica y comprobarlo

`PortLabCycle` sigue la secuencia de demostración del enunciado y solo
declara "laboratorio listo" cuando todas las comprobaciones de restauración
pasan y su evidencia quedó guardada.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

from app.session import Session
from core import netprobe
from core.result import OpResult
from remote.backend import RemoteError, RemoteTimeout
from remote.ps import as_list, ps_int, ps_str
from ops import evidence, network, services
from ops.common import run_body

MENU = {
    1: "Consultar puertos en escucha",
    2: "Consultar proceso o servicio",
    3: "Detener servicio de práctica",
    4: "Terminar proceso de práctica",
    5: "Restaurar servicio de práctica",
}
RECHECK_S = 5.0


class LabConfigError(ValueError):
    """Falta un parámetro del laboratorio para usar la opción elegida."""


# -- plantillas del menú --------------------------------------------------------
_LISTEN_ALL = r"""
@(Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Sort-Object LocalPort | ForEach-Object {
    $p = Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue
    [pscustomobject]@{ direccion = $_.LocalAddress; puerto = [int]$_.LocalPort; pid = [int]$_.OwningProcess
                       proceso = if ($p) { $p.ProcessName } else { $null } }
})
"""


def template_1() -> str:
    return _LISTEN_ALL


def template_2(pid: int | None = None, name: str | None = None) -> str:
    if pid is not None:
        pid = _valid_pid(pid)
        head = f"$id = {ps_int(pid)}\n$ids = @($id)\n$porNombre = @()"
    else:
        name = services.validate_service_name(name or "")
        head = (f"$n = {ps_str(name)}\n"
                "$porNombre = @(Get-CimInstance Win32_Service -Filter \"Name='$n'\" | ForEach-Object {\n"
                "    [pscustomobject]@{ nombre = $_.Name; mostrar = $_.DisplayName; estado = $_.State; pid = [int]$_.ProcessId } })\n"
                "$ids = @(@(Get-Process -Name $n -ErrorAction SilentlyContinue | ForEach-Object { $_.Id }) +\n"
                "         @($porNombre | Where-Object { $_.pid -gt 0 } | ForEach-Object { $_.pid }))")
    return head + r"""
$procs = @($ids | Sort-Object -Unique | ForEach-Object {
    $i = [int]$_
    $p = Get-Process -Id $i -ErrorAction SilentlyContinue
    if ($p) {
        $w = Get-CimInstance Win32_Process -Filter "ProcessId=$i"
        [pscustomobject]@{
            pid       = $i
            proceso   = $p.ProcessName
            ruta      = $w.ExecutablePath
            linea     = $w.CommandLine
            servicios = @(Get-CimInstance Win32_Service -Filter "ProcessId=$i" | ForEach-Object { $_.Name })
            puertos   = @(Get-NetTCPConnection -State Listen -OwningProcess $i -ErrorAction SilentlyContinue | ForEach-Object { [int]$_.LocalPort } | Sort-Object -Unique)
        }
    }
})
if (-not $procs -and -not $porNombre) { throw "No se encontró ningún proceso ni servicio con ese PID o nombre." }
[pscustomobject]@{ procesos = $procs; servicios = $porNombre }
"""


def template_3(service: str) -> str:
    return services.service_body(_require_service(service), "stop")


def template_4(pid: int, port: int, service: str) -> str:
    """Termina el PID solo si la validación remota (en el mismo script) lo autoriza."""
    pid = _valid_pid(pid)
    return f"""
$id = {ps_int(pid)}; $port = {ps_int(_require_port(port))}; $svcName = {ps_str(service or '')}
$owners = @(Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue | ForEach-Object {{ [int]$_.OwningProcess }} | Sort-Object -Unique)
$svcPid = 0
if ($svcName) {{ $svcPid = [int](Get-CimInstance Win32_Service -Filter "Name='$svcName'").ProcessId }}
# Nunca se termina sshd ni un proceso de la cadena de esta sesión remota.
$protegidos = @($PID) + @(Get-Process -Name sshd -ErrorAction SilentlyContinue | ForEach-Object {{ $_.Id }})
$cur = $PID
for ($k = 0; $k -lt 10 -and $cur; $k++) {{
    $cur = (Get-CimInstance Win32_Process -Filter "ProcessId=$cur").ParentProcessId
    if ($cur) {{ $protegidos += [int]$cur }}
}}
if ($protegidos -contains $id) {{ throw "El PID $id pertenece a sshd o a la sesión remota; no se termina." }}
$actual = if ($owners.Count) {{ "el puerto $port lo ocupa ahora el PID " + ($owners -join ', ') }} else {{ "ningún proceso escucha ahora en el puerto $port" }}
if (-not (Get-Process -Id $id -ErrorAction SilentlyContinue)) {{
    throw "El PID $id ya no existe (¿se detuvo o reinició el servicio?); $actual. Usa 'Detectar PID' y vuelve a intentarlo."
}}
if (-not ($owners -contains $id) -and -not ($svcPid -gt 0 -and $svcPid -eq $id)) {{
    throw "El PID $id no escucha en el puerto de práctica $port ni es el proceso del servicio de práctica; $actual. No se termina."
}}
$p = Get-Process -Id $id
$nombre = $p.ProcessName
Stop-Process -Id $id -Force
Wait-Process -Id $id -Timeout 10 -ErrorAction SilentlyContinue
[pscustomobject]@{{
    pid = $id; proceso = $nombre; terminado = -not [bool](Get-Process -Id $id -ErrorAction SilentlyContinue)
    duenos_puerto = $owners; pid_servicio = $svcPid; instante = (Get-Date).ToString('o')
}}
"""


def template_5(service: str) -> str:
    return services.service_body(_require_service(service), "start")


def build_template(option: int, session: Session, pid: int | None = None, name: str | None = None) -> str:
    """Devuelve el script exacto que se ejecutará (la interfaz lo muestra antes)."""
    lab = session.config.lab
    if option == 1:
        return template_1()
    if option == 2:
        if pid is None and not name:
            raise LabConfigError("Indica un PID o un nombre de proceso/servicio.")
        return template_2(pid=pid, name=name if pid is None else None)
    if option == 3:
        return template_3(lab.practice_service)
    if option == 4:
        if pid is None:
            raise LabConfigError("Indica el PID que escucha en el puerto de práctica (obtenlo con las opciones 1 o 2).")
        return template_4(pid, lab.practice_port, lab.practice_service)
    if option == 5:
        return template_5(lab.practice_service)
    raise LabConfigError(f"Opción de menú no válida: {option}")


def detect_practice_pid(op: OpResult, practice_port: int | None) -> int | None:
    """PID que escucha en el puerto de práctica según la salida de una operación (opción 1, acción 12, estado, cierre)."""
    if not practice_port or not op.executed or op.error:
        return None
    d = op.data
    rows: list[dict] = []
    if op.action == 15 and op.params.get("opcion") == 1 and isinstance(d, list):
        rows = [{"pid": r.get("pid")} for r in d if r.get("puerto") == practice_port]
    elif op.action == 12 and isinstance(d, dict):
        for p in d.get("puertos", []):
            if p.get("port") == practice_port and p.get("pid"):
                rows += [{"pid": x.strip()} for x in str(p["pid"]).split(",")]
    elif op.action == 15 and isinstance(d, dict) and isinstance(d.get("practica"), dict):
        rows = d["practica"].get("escuchas") or []
    elif op.action == 15 and isinstance(d, dict) and d.get("lecturas"):
        rows = d["lecturas"][-1].get("escuchas") or []
    for r in rows:
        try:
            pid = int(r.get("pid"))
        except (TypeError, ValueError):
            continue
        if pid > 4:
            return pid
    return None


def run_option(session: Session, option: int, pid: int | None = None, name: str | None = None) -> OpResult:
    lab = session.config.lab
    op = OpResult(15, f"Puerto de práctica · {option} {MENU.get(option, '?')}",
                  params={"opcion": option, "pid": pid, "nombre": name, "puerto": lab.practice_port,
                          "servicio": lab.practice_service})
    try:
        body = build_template(option, session, pid, name)
    except (LabConfigError, ValueError) as e:
        op.error = str(e)
        return session.record(op)
    if run_body(session, op, body, timeout_s=90):
        _evaluate(op, option, session)
    elif op.error and option in (3, 4, 5):
        op.error = services.permission_hint(session, op.error)
    return session.record(op)


def _evaluate(op: OpResult, option: int, session: Session) -> None:
    lab = session.config.lab
    if option == 1:
        rows = as_list(op.data)
        for r in rows:
            r["en_rango"] = lab.tcp_range_start <= r["puerto"] <= lab.tcp_range_end
            r["practica"] = r["puerto"] == lab.practice_port
        op.data = rows
        practice = [r for r in rows if r["practica"]]
        in_range = sorted({r["puerto"] for r in rows if r["en_rango"]})
        op.verified = True
        op.message = (f"{len(rows)} sockets en escucha. En el rango {lab.tcp_range_start}-{lab.tcp_range_end}: "
                      f"{', '.join(map(str, in_range)) or 'ninguno'}."
                      + (f" Puerto de práctica {lab.practice_port} → PID "
                         f"{', '.join(str(r['pid']) for r in practice)} ({practice[0]['proceso']})." if practice
                         else f" El puerto de práctica {lab.practice_port} no está en escucha."))
    elif option == 2:
        d = op.data or {}
        procs, svcs = as_list(d.get("procesos")), as_list(d.get("servicios"))
        for p in procs:
            p["servicios"], p["puertos"] = as_list(p.get("servicios")), as_list(p.get("puertos"))
        op.data = {"procesos": procs, "servicios": svcs}
        op.verified = bool(procs or svcs)
        op.message = "; ".join(
            f"PID {p['pid']} = {p['proceso']}"
            + (f", servicio {', '.join(p['servicios'])}" if p["servicios"] else ", no es un servicio")
            + (f", escucha en {', '.join(map(str, p['puertos']))}" if p["puertos"] else ", sin puertos en escucha")
            for p in procs) or "Servicio encontrado sin proceso en ejecución."
    elif option in (3, 5):
        services.evaluate_service_result(op, "stop" if option == 3 else "start")
    elif option == 4:
        d = op.data or {}
        op.verified = bool(d.get("terminado"))
        op.message = (f"Proceso {d.get('proceso')} (PID {d.get('pid')}) "
                      + ("terminado." if op.verified else "sigue en ejecución."))


# -- comprobaciones -------------------------------------------------------------
def _snapshot_body(port: int, service: str) -> str:
    return f"""
$port = {ps_int(port)}; $svcName = {ps_str(service or '')}
$l = @(Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue | ForEach-Object {{
    $p = Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue
    [pscustomobject]@{{ pid = [int]$_.OwningProcess; direccion = $_.LocalAddress; proceso = if ($p) {{ $p.ProcessName }} else {{ $null }} }}
}})
$s = if ($svcName) {{ Get-Service -Name $svcName -ErrorAction SilentlyContinue }} else {{ $null }}
[pscustomobject]@{{
    instante = (Get-Date).ToString('o'); equipo = $env:COMPUTERNAME; escuchas = $l
    servicio = $svcName; servicio_estado = if ($s) {{ [string]$s.Status }} else {{ $null }}
}}
"""


@dataclass
class Check:
    name: str
    ok: bool
    detail: str

    def line(self) -> str:
        return f"[{'OK' if self.ok else 'FALLA'}] {self.name}: {self.detail}"


def _snapshot(session: Session, port: int, service: str) -> dict:
    res = session.run_ps(_snapshot_body(port, service), timeout_s=60)
    if not res.ok:
        raise RemoteError(f"No se pudo consultar BOSGAME: {res.error}")
    d = res.data or {}
    d["escuchas"] = as_list(d.get("escuchas"))
    return d


def check_closure(session: Session, recheck_s: float = RECHECK_S, known_pids: set[int] | None = None) -> OpResult:
    """Verifica el cierre: sin proceso en escucha (dos lecturas separadas) y prueba TCP desde el cliente."""
    lab, c = session.config.lab, session.config.connection
    op = OpResult(15, "Puerto de práctica · verificar cierre",
                  params={"puerto": lab.practice_port, "servicio": lab.practice_service, "relectura_s": recheck_s})
    if not lab.practice_port:
        op.error = "Configura el puerto de práctica."
        return session.record(op)
    body = _snapshot_body(lab.practice_port, lab.practice_service)
    op.command = (body.strip() + f"\n[cliente] {netprobe.TCP_METHOD} a {c.address}:{lab.practice_port}"
                  f"\n(se repite todo tras {recheck_s:g} s para detectar reinicios automáticos)")
    try:
        first = _snapshot(session, lab.practice_port, lab.practice_service)
        probe1 = netprobe.tcp_probe(c.address, lab.practice_port, lab.tcp_timeout_s)
        time.sleep(recheck_s)
        second = _snapshot(session, lab.practice_port, lab.practice_service)
        probe2 = netprobe.tcp_probe(c.address, lab.practice_port, lab.tcp_timeout_s)
    except RemoteError as e:
        op.error = str(e)
        op.timed_out = isinstance(e, RemoteTimeout)
        return session.record(op)
    op.executed = True
    pids1 = {x["pid"] for x in first["escuchas"]}
    pids2 = {x["pid"] for x in second["escuchas"]}
    checks = [
        Check("Sin proceso en escucha (1.ª lectura)", not pids1,
              "ningún socket en escucha" if not pids1 else f"escucha el PID {', '.join(map(str, sorted(pids1)))}"),
        Check(f"Sin proceso en escucha (2.ª lectura, +{recheck_s:g} s)", not pids2,
              "ningún socket en escucha" if not pids2 else f"escucha el PID {', '.join(map(str, sorted(pids2)))}"),
        Check("Prueba TCP desde el cliente", probe1.state != netprobe.ACCEPTED and probe2.state != netprobe.ACCEPTED,
              f"{probe1.state} ({probe1.ms} ms), luego {probe2.state} ({probe2.ms} ms)"),
    ]
    reappeared = bool(pids2) and (not pids1 or pids2 != pids1 or bool(known_pids and pids2 - known_pids))
    closed = all(ch.ok for ch in checks)
    op.verified = closed
    op.data = {"lecturas": [first, second], "sondas": [probe1.__dict__, probe2.__dict__],
               "comprobaciones": [ch.__dict__ for ch in checks], "cerrado": closed, "reaparece": reappeared}
    if closed:
        op.message = "Cierre verificado: nada escucha en el puerto y la conexión desde el cliente no se acepta."
        if netprobe.UNKNOWN in (probe1.state, probe2.state):
            op.message += (" La prueba TCP fue indeterminada (espera agotada); el cierre se sustenta en las lecturas "
                           "remotas, no en la espera.")
    elif reappeared:
        op.message = (f"El puerto volvió a abrirse con el PID {', '.join(map(str, sorted(pids2)))}: el proceso se "
                      "reinicia automáticamente. Detén el servicio de práctica (opción 3).")
    else:
        op.message = "El puerto sigue abierto. " + " ".join(ch.line() for ch in checks if not ch.ok)
    return session.record(op)


def check_restore(session: Session) -> OpResult:
    """Tras la opción 5: servicio activo, puerto en escucha, accesible desde el cliente y SSH operativo."""
    lab, c = session.config.lab, session.config.connection
    op = OpResult(15, "Puerto de práctica · comprobar restauración",
                  params={"puerto": lab.practice_port, "servicio": lab.practice_service})
    if not lab.practice_port or not lab.practice_service:
        op.error = "Configura el servicio y el puerto de práctica."
        return session.record(op)
    body = _snapshot_body(lab.practice_port, lab.practice_service)
    op.command = (body.strip() + f"\n[cliente] {netprobe.TCP_METHOD} a {c.address}:{lab.practice_port}"
                  "\n[BOSGAME] Comando de control por SSH: $env:COMPUTERNAME")
    try:
        snap = _snapshot(session, lab.practice_port, lab.practice_service)
    except RemoteError as e:
        op.error = str(e)
        op.timed_out = isinstance(e, RemoteTimeout)
        return session.record(op)
    op.executed = True
    probe = netprobe.tcp_probe(c.address, lab.practice_port, lab.tcp_timeout_s)
    try:
        ctl = session.run_ps("$env:COMPUTERNAME", timeout_s=30)
        ssh_ok, ssh_detail = ctl.ok, (f"responde {ctl.data} en {ctl.duration_s * 1000:.0f} ms" if ctl.ok else ctl.error)
    except RemoteError as e:
        ssh_ok, ssh_detail = False, str(e)
    listeners = snap["escuchas"]
    checks = [
        Check("Servicio en ejecución", snap.get("servicio_estado") == "Running",
              f"{lab.practice_service} = {snap.get('servicio_estado') or 'no existe'}"),
        Check("Puerto en escucha en BOSGAME", bool(listeners),
              f"PID {', '.join(str(x['pid']) for x in listeners)} ({listeners[0]['proceso']})" if listeners
              else "ningún proceso escucha"),
        Check("Puerto accesible desde el cliente", probe.state == netprobe.ACCEPTED, f"{probe.state} en {probe.ms} ms"),
        Check("Administración remota disponible", ssh_ok, ssh_detail),
    ]
    op.verified = all(ch.ok for ch in checks)
    op.data = {"lectura": snap, "sonda": probe.__dict__, "comprobaciones": [ch.__dict__ for ch in checks]}
    op.message = ("Restauración comprobada: todas las comprobaciones pasaron." if op.verified
                  else "Restauración incompleta: " + " ".join(ch.line() for ch in checks if not ch.ok))
    return session.record(op)


def initial_state(session: Session) -> OpResult:
    """Paso 1 de la secuencia: estado del rango, del puerto y del servicio antes de intervenir."""
    lab = session.config.lab
    op = OpResult(15, "Puerto de práctica · estado inicial",
                  params={"rango": f"{lab.tcp_range_start}-{lab.tcp_range_end}", "puerto": lab.practice_port,
                          "servicio": lab.practice_service})
    if not lab.practice_port:
        op.error = "Configura el puerto de práctica."
        return session.record(op)
    body = (network.listeners_body(lab.tcp_range_start, lab.tcp_range_end).strip()
            + "\n# y el estado del servicio de práctica:\n" + _snapshot_body(lab.practice_port, lab.practice_service).strip())
    op.command = body
    try:
        res = session.run_ps(network.listeners_body(lab.tcp_range_start, lab.tcp_range_end), timeout_s=60)
        if not res.ok:
            raise RemoteError(res.error)
        snap = _snapshot(session, lab.practice_port, lab.practice_service)
    except RemoteError as e:
        op.error = str(e)
        op.timed_out = isinstance(e, RemoteTimeout)
        return session.record(op)
    op.executed = True
    listeners = as_list(res.data)
    op.data = {"escuchas_rango": listeners, "practica": snap}
    op.verified = True
    ports = sorted({x["puerto"] for x in listeners})
    op.message = (f"En escucha en el rango: {', '.join(map(str, ports)) or 'ninguno'}. "
                  f"Servicio {lab.practice_service or '(sin definir)'} = {snap.get('servicio_estado') or 'no existe'}.")
    return session.record(op)


# -- texto de evidencia ---------------------------------------------------------
def describe(op: OpResult) -> str:
    lines = [f"[{op.started_at:%H:%M:%S}] Acción {op.action} · {op.action_name} → {op.status.upper()}",
             f"op_id: {op.op_id}"]
    if op.command:
        lines.append("Instrucción:")
        lines += ["    " + l for l in op.command.strip().splitlines()]
    if op.data is not None:
        lines.append("Salida:")
        lines += ["    " + l for l in json.dumps(op.data, ensure_ascii=False, indent=2, default=str).splitlines()]
    if op.message:
        lines.append("Resultado: " + op.message)
    if op.error:
        lines.append("Error: " + op.error)
    return "\n".join(lines) + "\n"


# -- ciclo de demostración ------------------------------------------------------
STEPS = [
    ("inicial", "Estado inicial guardado"),
    ("explorado", "Rango explorado y puerto relacionado con su proceso"),
    ("instruccion", "Instrucción de corrección ejecutada (opción 3 o 4)"),
    ("cierre", "Cierre verificado"),
    ("evidencia", "Evidencia de corrección guardada"),
    ("restaurado", "Servicio restaurado y comprobado"),
]


@dataclass
class PortLabCycle:
    done: dict[str, bool] = field(default_factory=lambda: {k: False for k, _ in STEPS})
    ops: list[OpResult] = field(default_factory=list)
    killed_pids: set[int] = field(default_factory=set)
    evidence_paths: list[str] = field(default_factory=list)
    ready: bool = False

    def reset(self) -> None:
        self.__init__()  # type: ignore[misc]

    def add(self, op: OpResult) -> None:
        """Registra una operación del ciclo y avanza los pasos que correspondan."""
        self.ops.append(op)
        name, opt = op.action_name, op.params.get("opcion")
        ok = op.executed and not op.error
        if name.endswith("estado inicial") and ok:
            pass  # se marca al guardar su evidencia (mark_initial_saved)
        elif (op.action == 12 and ok) or (opt in (1, 2) and op.verified):
            self.done["explorado"] = True
        elif opt in (3, 4) and op.verified:
            self.done["instruccion"] = True
            # Hay que volver a verificar, guardar evidencia y restaurar.
            self.done["cierre"] = self.done["evidencia"] = self.done["restaurado"] = self.ready = False
            if opt == 4 and op.data:
                self.killed_pids.add(int(op.data.get("pid")))
        elif name.endswith("verificar cierre"):
            self.done["cierre"] = bool(self.done["instruccion"] and op.verified)
            if not op.verified:
                self.done["evidencia"] = False
        elif opt == 5 and not op.verified:
            self.ready = False

    def mark_initial_saved(self, ev: evidence.Evidence) -> None:
        if ev.verified:
            self.done["inicial"] = True
            self.evidence_paths.append(ev.remote_path)

    def can_save_correction(self) -> bool:
        return self.done["cierre"]

    def mark_correction_saved(self, ev: evidence.Evidence) -> None:
        if ev.verified and self.done["cierre"]:
            self.done["evidencia"] = True
            self.evidence_paths.append(ev.remote_path)

    def can_restore(self) -> bool:
        """La opción 5 solo se habilita después de guardar la evidencia de corrección."""
        return self.done["evidencia"]

    def finish_restore(self, check: OpResult, ev: evidence.Evidence) -> bool:
        if ev.verified:
            self.evidence_paths.append(ev.remote_path)
        self.done["restaurado"] = bool(self.can_restore() and check.verified and ev.verified)
        self.ready = all(self.done.values())
        return self.ready

    def pending(self) -> list[str]:
        return [label for key, label in STEPS if not self.done[key]]

    def text(self, title: str) -> str:
        return f"{title}\n\n" + "\n".join(describe(op) for op in self.ops)


def save_step_evidence(session: Session, cycle: PortLabCycle, slug: str, title: str
                       ) -> tuple[OpResult, evidence.Evidence]:
    """Guarda en Evidencias todo lo ocurrido en el ciclo hasta ahora (instrucciones, salidas y comprobaciones)."""
    op = OpResult(15, f"Puerto de práctica · guardar evidencia ({slug})", params={"evidencia": slug})
    ev = evidence.save_evidence(session, f"puerto_{slug}", cycle.text(title))
    op.executed = bool(ev.local_path)
    op.verified = ev.verified
    op.evidence = ev.remote_path or ev.local_path
    op.destination = ev.remote_path
    op.data = dict(ev.__dict__)
    op.error = ev.error
    op.message = f"Evidencia guardada en {ev.remote_path} (SHA-256 {ev.sha256[:16]}…)." if ev.verified else ""
    return session.record(op), ev


# -- pasos completos (se ejecutan en un hilo de trabajo; la UI queda bloqueada mientras tanto) --
def initial_step(session: Session, cycle: PortLabCycle) -> list[OpResult]:
    op = initial_state(session)
    cycle.add(op)
    if op.error:
        return [op]
    ev_op, ev = save_step_evidence(session, cycle, "inicial", "Estado inicial del puerto de práctica")
    cycle.mark_initial_saved(ev)
    return [op, ev_op]


def correction_evidence_step(session: Session, cycle: PortLabCycle) -> list[OpResult]:
    if not cycle.can_save_correction():
        op = OpResult(15, "Puerto de práctica · guardar evidencia (correccion)",
                      error="Primero verifica el cierre del puerto.")
        return [session.record(op)]
    ev_op, ev = save_step_evidence(session, cycle, "correccion",
                                   "Corrección del puerto de práctica (antes de restaurar)")
    cycle.mark_correction_saved(ev)
    return [ev_op]


def restore_step(session: Session, cycle: PortLabCycle) -> list[OpResult]:
    """Opción 5 + comprobaciones + evidencia de restauración. Exige la evidencia de corrección."""
    if not cycle.can_restore():
        op = OpResult(15, "Puerto de práctica · 5 Restaurar servicio de práctica",
                      error="Guarda la evidencia de corrección antes de restaurar.")
        return [session.record(op)]
    op5 = run_option(session, 5)
    cycle.add(op5)
    check = check_restore(session)
    cycle.add(check)
    ev_op, ev = save_step_evidence(session, cycle, "restauracion", "Restauración del puerto de práctica")
    cycle.finish_restore(check, ev)
    return [op5, check, ev_op]


def _valid_pid(pid) -> int:
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 4:
        raise LabConfigError("El PID debe ser un entero mayor que 4.")
    return pid


def _require_service(service: str) -> str:
    if not service:
        raise LabConfigError("No hay servicio de práctica autorizado. Configúralo en 'Conexión y estudiante'.")
    return services.validate_service_name(service)


def _require_port(port: int | None) -> int:
    if not port:
        raise LabConfigError("Configura el puerto de práctica.")
    return port

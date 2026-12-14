"""Acciones 10, 11 y 12: configuración de red, conectividad y puertos TCP.

La 10 se consulta en BOSGAME. La 11 y la 12 se miden desde el cliente (es lo que
se quiere demostrar: que el cliente llega al equipo) y, si hay sesión remota, se
completan con un contraste del lado remoto.
"""
from __future__ import annotations

import ipaddress

from app.session import Session
from core import netprobe
from core.result import OpResult
from remote.backend import RemoteError
from remote.ps import PS_NOWMI_FN, as_list, ps_int
from ops.common import run_body

# -- Acción 10 ------------------------------------------------------------------
_NETWORK = PS_NOWMI_FN + r"""
$cim = $true
try { $null = Get-NetAdapter -ErrorAction Stop | Select-Object -First 1 } catch { $cim = $false }
if ($cim) {
$ips    = @(Get-NetIPAddress -ErrorAction SilentlyContinue)
$routes = @(Get-NetRoute -DestinationPrefix '0.0.0.0/0', '::/0' -ErrorAction SilentlyContinue)
$dns    = @(Get-DnsClientServerAddress -ErrorAction SilentlyContinue)
@(Get-NetAdapter | Sort-Object ifIndex | ForEach-Object {
    $i = [int]$_.ifIndex
    $mine = @($ips | Where-Object { $_.InterfaceIndex -eq $i })
    $v4 = Get-NetIPInterface -InterfaceIndex $i -AddressFamily IPv4 -ErrorAction SilentlyContinue
    [pscustomobject]@{
        indice        = $i
        nombre        = $_.Name
        descripcion   = $_.InterfaceDescription
        mac           = $_.MacAddress
        estado        = [string]$_.Status
        velocidad     = $_.LinkSpeed
        dhcp          = if ($v4) { [string]$v4.Dhcp } else { $null }
        ipv4          = @($mine | Where-Object { [string]$_.AddressFamily -eq 'IPv4' } | ForEach-Object { [pscustomobject]@{ ip = $_.IPAddress; prefijo = [int]$_.PrefixLength } })
        ipv6          = @($mine | Where-Object { [string]$_.AddressFamily -eq 'IPv6' } | ForEach-Object { [pscustomobject]@{ ip = $_.IPAddress; prefijo = [int]$_.PrefixLength } })
        puerta_enlace = @($routes | Where-Object { $_.InterfaceIndex -eq $i } | ForEach-Object { $_.NextHop } | Sort-Object -Unique)
        dns           = @($dns | Where-Object { $_.InterfaceIndex -eq $i } | ForEach-Object { $_.ServerAddresses } | Sort-Object -Unique)
        fuente        = 'Get-NetAdapter + Get-NetIPAddress + Get-NetRoute + Get-DnsClientServerAddress'
    }
})
} else {
# Sin WMI/CIM (cuenta estándar por PSRP): System.Net.NetworkInformation de .NET.
@([Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() |
  Where-Object { 'Loopback', 'Tunnel' -notcontains [string]$_.NetworkInterfaceType } | ForEach-Object {
    $p = $_.GetIPProperties()
    $v4p = try { $p.GetIPv4Properties() } catch { $null }
    $mac = (@($_.GetPhysicalAddress().GetAddressBytes()) | ForEach-Object { $_.ToString('X2') }) -join '-'
    [pscustomobject]@{
        indice        = if ($v4p) { $v4p.Index } else { $null }
        nombre        = $_.Name
        descripcion   = $_.Description
        mac           = if ($mac) { $mac } else { $null }
        estado        = [string]$_.OperationalStatus
        velocidad     = if ($_.Speed -gt 0) { '{0:g} Mbps' -f ($_.Speed / 1e6) } else { $null }
        dhcp          = if ($v4p) { if ($v4p.IsDhcpEnabled) { 'Enabled' } else { 'Disabled' } } else { $null }
        ipv4          = @($p.UnicastAddresses | Where-Object { [string]$_.Address.AddressFamily -eq 'InterNetwork' } |
                          ForEach-Object { [pscustomobject]@{ ip = $_.Address.ToString(); prefijo = [int]$_.PrefixLength } })
        ipv6          = @($p.UnicastAddresses | Where-Object { [string]$_.Address.AddressFamily -eq 'InterNetworkV6' } |
                          ForEach-Object { [pscustomobject]@{ ip = ($_.Address.ToString() -replace '%.*$', ''); prefijo = [int]$_.PrefixLength } })
        puerta_enlace = @($p.GatewayAddresses | ForEach-Object { $_.Address.ToString() } | Sort-Object -Unique)
        dns           = @($p.DnsAddresses | ForEach-Object { $_.ToString() -replace '%.*$', '' } | Sort-Object -Unique)
        fuente        = 'System.Net.NetworkInformation (.NET, sin WMI)'
    }
} | Sort-Object indice)
}
"""
NETWORK_SOURCE = "Get-NetAdapter + Get-NetIPAddress + Get-NetRoute (0.0.0.0/0, ::/0) + Get-DnsClientServerAddress"


def prefix_to_mask(prefix: int | None) -> str | None:
    if prefix is None or not 0 <= prefix <= 32:
        return None
    return str(ipaddress.IPv4Network(f"0.0.0.0/{prefix}").netmask)


def network_config(session: Session) -> OpResult:
    op = OpResult(10, "Consultar configuración de red", params={"fuente": NETWORK_SOURCE})
    if run_body(session, op, _NETWORK):
        target = session.config.connection.address
        ifaces = as_list(op.data)
        if ifaces:
            op.params["fuente"] = ifaces[0].get("fuente") or NETWORK_SOURCE
        for it in ifaces:
            it["ipv4"] = [dict(a, mascara=prefix_to_mask(a.get("prefijo"))) for a in as_list(it.get("ipv4"))]
            it["ipv6"] = as_list(it.get("ipv6"))
            it["puerta_enlace"] = [g for g in as_list(it.get("puerta_enlace")) if g not in ("0.0.0.0", "::")]
            it["dns"] = as_list(it.get("dns"))
            it["sesion"] = any(a.get("ip") == target for a in it["ipv4"] + it["ipv6"])
        op.data = ifaces
        session_iface = next((i for i in ifaces if i["sesion"]), None)
        op.verified = bool(ifaces) and (session_iface is not None or not _is_ip(target))
        op.message = f"{len(ifaces)} interfaz(ces)." + (
            f" La sesión llega por '{session_iface['nombre']}' ({target})." if session_iface
            else (f" Ninguna interfaz tiene la IP {target}: revisa que el destino sea BOSGAME." if _is_ip(target) else ""))
    return session.record(op)


# -- Acción 11 ------------------------------------------------------------------
def connectivity(session: Session) -> OpResult:
    c, lab = session.config.connection, session.config.lab
    op = OpResult(11, "Comprobar conectividad con BOSGAME", destination=f"{c.address}:{c.port}",
                  params={"destino": c.address, "ecos_icmp": lab.ping_count, "puerto_tcp": c.port,
                          "espera_tcp_s": lab.tcp_timeout_s})
    if not c.address:
        op.error = "Configura la IP o el nombre de BOSGAME en 'Conexión y operador'."
        return session.record(op)
    op.command = (f"[cliente] {netprobe.ICMP_METHOD}: {lab.ping_count} ecos a {c.address}\n"
                  f"[cliente] {netprobe.TCP_METHOD}: {c.address}:{c.port}")
    ping = netprobe.icmp_ping(c.address, lab.ping_count, timeout_s=max(1.0, lab.tcp_timeout_s))
    tcp = netprobe.tcp_probe(c.address, c.port, lab.tcp_timeout_s)
    data = {
        "icmp": {"metodo": netprobe.ICMP_METHOD, "direccion": ping.address, "error": ping.error,
                 "respuestas": [r.__dict__ for r in ping.replies], **ping.stats()},
        "tcp": {"metodo": netprobe.TCP_METHOD, **tcp.__dict__},
        "ssh": None,
    }
    if session.connected:
        op.command += f"\n[BOSGAME] PowerShell por la sesión remota ({session.backend.name}): $env:COMPUTERNAME"
        try:
            res = session.run_ps("$env:COMPUTERNAME", timeout_s=30)
            data["ssh"] = {"metodo": f"Sesión remota activa ({session.backend.name}) + comando PowerShell ($env:COMPUTERNAME)", "ok": res.ok,
                           "ms": round(res.duration_s * 1000, 1), "equipo": res.data, "error": res.error,
                           "transporte": session.backend.is_connected()}
        except RemoteError as e:
            data["ssh"] = {"metodo": f"Sesión remota activa ({session.backend.name}) + comando PowerShell ($env:COMPUTERNAME)", "ok": False, "ms": None,
                           "equipo": None, "error": str(e), "transporte": session.backend.is_connected()}
    op.executed = True
    op.data = data
    icmp_ok = ping.received > 0
    tcp_ok = tcp.state == netprobe.ACCEPTED
    ssh_ok = bool(data["ssh"] and data["ssh"]["ok"])
    op.verified = icmp_ok or tcp_ok or ssh_ok
    parts = [
        (f"ICMP {ping.received}/{ping.sent} respuestas, media {ping.stats()['media_ms']} ms" if icmp_ok
         else "ICMP sin respuesta (puede estar filtrado por el firewall; no implica que el equipo esté apagado)"
         + (f": {ping.error}" if ping.error else "")),
        f"TCP {c.port}: {tcp.state} en {tcp.ms} ms",
    ]
    if data["ssh"]:
        parts.append(f"Sesión remota: {'responde' if ssh_ok else 'sin respuesta'}"
                     + (f"; PowerShell contesta en {data['ssh']['ms']} ms (incluye su arranque)" if ssh_ok else ""))
    op.message = ". ".join(parts) + "."
    if not op.verified:
        op.message += " Ningún método obtuvo respuesta: revisa IP, red y firewall."
    if icmp_ok and (tcp_ok or ssh_ok):
        data["veredicto"] = ("ok", "BOSGAME accesible por todos los métodos.")
    elif tcp_ok or ssh_ok:
        data["veredicto"] = ("warn", "BOSGAME accesible: " + " y ".join(
            x for x, ok in ((f"TCP {c.port}", tcp_ok), ("la sesión remota", ssh_ok)) if ok)
            + " responden. El ping (ICMP) no responde: lo filtra el firewall de BOSGAME; no es una falla de conexión.")
    elif icmp_ok:
        data["veredicto"] = ("warn", f"BOSGAME responde al ping, pero el puerto {c.port} no acepta conexiones: "
                                     f"revisa que {'WinRM' if c.mechanism == 'psrp' else 'el servicio SSH'} esté iniciado.")
    else:
        data["veredicto"] = ("error", "Sin respuesta por ningún método. No significa necesariamente que BOSGAME esté "
                                      "apagado: revisa IP, red, cable y firewall.")
    return session.record(op)


# -- Acción 12 ------------------------------------------------------------------
def listeners_body(start: int, end: int) -> str:
    """Puertos TCP en escucha dentro de start..end, con PID y proceso (lado remoto)."""
    return f"""
$s = {ps_int(start)}; $e = {ps_int(end)}
@(Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue |
    Where-Object {{ $_.LocalPort -ge $s -and $_.LocalPort -le $e }} | ForEach-Object {{
    $p = Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue
    [pscustomobject]@{{ puerto = [int]$_.LocalPort; direccion = $_.LocalAddress; pid = [int]$_.OwningProcess
                       proceso = if ($p) {{ $p.ProcessName }} else {{ $null }} }}
}})
"""


def listeners_ports_body(ports: list[int]) -> str:
    """Puertos TCP en escucha de la lista autorizada, con PID y proceso (lado remoto; con o sin WMI)."""
    return PS_NOWMI_FN + f"""
Get-Listeners @({", ".join(ps_int(x) for x in ports)})
"""


def scan_ports(session: Session) -> OpResult:
    c, lab = session.config.connection, session.config.lab
    ports = lab.authorized_ports()
    op = OpResult(12, "Examinar puertos TCP autorizados", destination=c.address,
                  params={"puertos": lab.ports_text(), "espera_s": lab.tcp_timeout_s, "metodo": netprobe.TCP_METHOD})
    if not c.address:
        op.error = "Configura la IP o el nombre de BOSGAME en 'Conexión y operador'."
        return session.record(op)
    op.command = (f"[cliente] {netprobe.TCP_METHOD} a {c.address}, puertos {lab.ports_text()} "
                  "(solo los autorizados)")
    probes = netprobe.scan_ports(c.address, ports, lab.tcp_timeout_s)
    remote = None
    remote_error = ""
    if session.connected:
        body = listeners_ports_body(ports)
        op.command += "\n[BOSGAME] Contraste:\n" + body.strip()
        try:
            res = session.run_ps(body, timeout_s=60)
            if res.ok:
                remote = as_list(res.data)
            else:
                remote_error = res.error
        except RemoteError as e:
            remote_error = str(e)
    by_port: dict[int, list[dict]] = {}
    for item in remote or []:
        by_port.setdefault(int(item["puerto"]), []).append(item)
    rows = []
    for p in probes:
        listeners = by_port.get(p.port, [])
        rows.append({**p.__dict__, "escucha_remota": None if remote is None else bool(listeners),
                     "pid": ", ".join(str(x["pid"]) for x in listeners) or None,
                     "proceso": ", ".join(sorted({str(x["proceso"]) for x in listeners})) or None})
    op.executed = True
    op.data = {"puertos": rows, "contraste": remote is not None, "error_contraste": remote_error}
    counts = {s: sum(1 for r in rows if r["state"] == s) for s in (netprobe.ACCEPTED, netprobe.REFUSED, netprobe.UNKNOWN)}
    accepted = [r["port"] for r in rows if r["state"] == netprobe.ACCEPTED]
    filtered = [r["port"] for r in rows if r["escucha_remota"] and r["state"] != netprobe.ACCEPTED]
    inconsistent = [r["port"] for r in rows if r["state"] == netprobe.ACCEPTED and r["escucha_remota"] is False]
    op.verified = len(rows) == len(ports) and not inconsistent
    msg = (f"{len(rows)} puertos examinados: {counts[netprobe.ACCEPTED]} aceptados, {counts[netprobe.REFUSED]} "
           f"rechazados, {counts[netprobe.UNKNOWN]} indeterminados.")
    if accepted:
        msg += f" Aceptan conexiones: {', '.join(map(str, accepted))}."
    if filtered:
        msg += f" Escuchan en BOSGAME pero no se alcanzan desde el cliente (¿firewall?): {', '.join(map(str, filtered))}."
    if inconsistent:
        msg += f" Aceptados sin proceso en escucha en BOSGAME (¿otro equipo responde?): {', '.join(map(str, inconsistent))}."
    if remote is None:
        msg += " Sin contraste remoto" + (f" ({remote_error})." if remote_error else " (sin sesión remota).")
    op.message = msg
    return session.record(op)


def _is_ip(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return False

"""Sondas de red ejecutadas desde el cliente (acciones 11, 12 y 15).

- ICMP: IcmpSendEcho de iphlpapi.dll mediante ctypes. No requiere permisos de
  administrador (a diferencia de un socket raw) y no depende del idioma de
  Windows (a diferencia de analizar la salida de `ping`).
- TCP: conexión completa con tiempo medido. Windows reintenta el SYN tras
  recibir RST y tarda ~2 s en informar el rechazo; con TCP_NOSYNRETRIES el
  rechazo se detecta de inmediato y no se confunde con una espera agotada.

Estados TCP:
  aceptado       → el puerto completó el saludo de tres vías.
  rechazado      → el equipo respondió con RST (nadie escucha o el firewall rechaza).
  indeterminado  → sin respuesta en el tiempo de espera u otro error de red.
                   No prueba que el puerto esté cerrado ni abierto.
"""
from __future__ import annotations

import ctypes
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

ACCEPTED = "aceptado"
REFUSED = "rechazado"
UNKNOWN = "indeterminado"

TCP_NOSYNRETRIES = 9  # ws2ipdef.h; disponible desde Windows 10 1703

TCP_METHOD = "Conexión TCP completa desde el cliente (socket.connect, sin reintentos de SYN)"
ICMP_METHOD = "ICMP Echo desde el cliente (IcmpSendEcho, iphlpapi.dll)"


# -- TCP ------------------------------------------------------------------------
@dataclass
class TcpProbe:
    host: str
    port: int
    state: str
    ms: float
    detail: str = ""


def tcp_probe(host: str, port: int, timeout_s: float = 1.5) -> TcpProbe:
    try:
        infos = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)
    except socket.gaierror as e:
        return TcpProbe(host, port, UNKNOWN, 0.0, f"No se pudo resolver el nombre: {e}")
    addr = infos[0][4]
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        try:
            s.setsockopt(socket.IPPROTO_TCP, TCP_NOSYNRETRIES, 1)
        except OSError:
            pass  # Windows antiguo: el rechazo tardará más, pero se sigue clasificando bien
        s.settimeout(timeout_s)
        t0 = time.perf_counter()
        try:
            s.connect(addr)
            return TcpProbe(host, port, ACCEPTED, _ms(t0), "Conexión establecida")
        except ConnectionRefusedError:
            return TcpProbe(host, port, REFUSED, _ms(t0), "El equipo respondió con RST (conexión rechazada)")
        except (TimeoutError, socket.timeout):
            return TcpProbe(host, port, UNKNOWN, _ms(t0),
                            f"Sin respuesta en {timeout_s:g} s (puede estar filtrado; no prueba el cierre)")
        except OSError as e:
            return TcpProbe(host, port, UNKNOWN, _ms(t0), f"Error de red: {e.strerror or e}")
    finally:
        s.close()


def scan_range(host: str, start: int, end: int, timeout_s: float = 1.5, workers: int = 32) -> list[TcpProbe]:
    """Examina solo los puertos start..end (incluidos), en paralelo."""
    if not (1 <= start <= end <= 65535):
        raise ValueError("Rango de puertos no válido.")
    ports = range(start, end + 1)
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(ports)))) as pool:
        return list(pool.map(lambda p: tcp_probe(host, p, timeout_s), ports))


def scan_ports(host: str, ports: list[int], timeout_s: float = 1.5, workers: int = 32) -> list[TcpProbe]:
    """Examina SOLO la lista de puertos autorizados (p. ej. 445, 5985, 18080), en paralelo."""
    if not ports or any(not 1 <= p <= 65535 for p in ports):
        raise ValueError("Lista de puertos no válida.")
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(ports)))) as pool:
        return list(pool.map(lambda p: tcp_probe(host, p, timeout_s), ports))


# -- ICMP -----------------------------------------------------------------------
class _IpOptionInformation(ctypes.Structure):
    _fields_ = [("Ttl", ctypes.c_ubyte), ("Tos", ctypes.c_ubyte), ("Flags", ctypes.c_ubyte),
                ("OptionsSize", ctypes.c_ubyte), ("OptionsData", ctypes.c_void_p)]


class _IcmpEchoReply(ctypes.Structure):
    _fields_ = [("Address", ctypes.c_ulong), ("Status", ctypes.c_ulong), ("RoundTripTime", ctypes.c_ulong),
                ("DataSize", ctypes.c_ushort), ("Reserved", ctypes.c_ushort), ("Data", ctypes.c_void_p),
                ("Options", _IpOptionInformation)]


_ICMP_STATUS = {
    0: "respuesta recibida",
    11002: "red de destino inaccesible",
    11003: "host de destino inaccesible",
    11005: "puerto de destino inaccesible",
    11010: "sin respuesta (tiempo agotado)",
    11013: "TTL agotado en tránsito",
    11050: "fallo general",
}


@dataclass
class EchoReply:
    seq: int
    ok: bool
    status: str
    rtt_ms: int | None = None
    ttl: int | None = None


@dataclass
class PingResult:
    host: str
    address: str
    replies: list[EchoReply] = field(default_factory=list)
    error: str = ""

    @property
    def received(self) -> int:
        return sum(1 for r in self.replies if r.ok)

    @property
    def sent(self) -> int:
        return len(self.replies)

    def stats(self) -> dict:
        rtts = [r.rtt_ms for r in self.replies if r.ok and r.rtt_ms is not None]
        return {
            "enviados": self.sent, "recibidos": self.received,
            "perdida_pct": round((self.sent - self.received) * 100 / self.sent, 1) if self.sent else None,
            "min_ms": min(rtts) if rtts else None, "max_ms": max(rtts) if rtts else None,
            "media_ms": round(sum(rtts) / len(rtts), 1) if rtts else None,
        }


def icmp_ping(host: str, count: int = 4, timeout_s: float = 1.0, interval_s: float = 0.2) -> PingResult:
    try:
        address = socket.gethostbyname(host)
    except socket.gaierror as e:
        return PingResult(host, "", error=f"No se pudo resolver el nombre: {e}")
    result = PingResult(host, address)
    try:
        iphlp = ctypes.WinDLL("iphlpapi", use_last_error=True)
    except (AttributeError, OSError) as e:
        result.error = f"ICMP no disponible en este sistema: {e}"
        return result
    iphlp.IcmpCreateFile.restype = ctypes.c_void_p
    iphlp.IcmpCloseHandle.argtypes = [ctypes.c_void_p]
    iphlp.IcmpSendEcho.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ushort,
                                   ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong]
    iphlp.IcmpSendEcho.restype = ctypes.c_ulong
    handle = iphlp.IcmpCreateFile()
    if not handle or handle == ctypes.c_void_p(-1).value:
        result.error = f"IcmpCreateFile falló (error {ctypes.get_last_error()})."
        return result
    payload = b"CoreSync-ping-32-bytes-payload!!"
    dest = int.from_bytes(socket.inet_aton(address), "little")  # IPAddr en orden de red
    buf = ctypes.create_string_buffer(ctypes.sizeof(_IcmpEchoReply) + len(payload) + 64)
    try:
        for seq in range(1, max(1, count) + 1):
            n = iphlp.IcmpSendEcho(handle, dest, payload, len(payload), None, buf, len(buf),
                                   int(timeout_s * 1000))
            if n == 0:
                code = ctypes.get_last_error()
                result.replies.append(EchoReply(seq, False, _ICMP_STATUS.get(code, f"sin respuesta (código {code})")))
            else:
                rep = _IcmpEchoReply.from_buffer_copy(buf)
                ok = rep.Status == 0
                result.replies.append(EchoReply(seq, ok, _ICMP_STATUS.get(rep.Status, f"código {rep.Status}"),
                                                rep.RoundTripTime if ok else None, rep.Options.Ttl if ok else None))
            if seq < count:
                time.sleep(interval_s)
    finally:
        iphlp.IcmpCloseHandle(handle)
    return result


def _ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000, 1)

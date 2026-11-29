"""Sondas del cliente (acciones 11 y 12) contra sockets locales."""
import socket

import pytest

from core import netprobe


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_accepted_and_refused():
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    try:
        port = listener.getsockname()[1]
        ok = netprobe.tcp_probe("127.0.0.1", port, 1.0)
        assert ok.state == netprobe.ACCEPTED
    finally:
        listener.close()
    closed = netprobe.tcp_probe("127.0.0.1", free_port(), 1.0)
    assert closed.state == netprobe.REFUSED
    assert closed.ms < 900  # sin reintentos de SYN: el rechazo no se confunde con una espera agotada


def test_timeout_is_indeterminate(monkeypatch):
    def fake_connect(self, addr):
        raise TimeoutError("timed out")
    monkeypatch.setattr(socket.socket, "connect", fake_connect)
    r = netprobe.tcp_probe("127.0.0.1", 9, 0.3)
    assert r.state == netprobe.UNKNOWN
    assert "no prueba" in r.detail


def test_unresolvable_host_is_indeterminate():
    r = netprobe.tcp_probe("host-que-no-existe.invalid", 80, 0.5)
    assert r.state == netprobe.UNKNOWN


def test_scan_only_authorized_range(monkeypatch):
    seen = []
    monkeypatch.setattr(netprobe, "tcp_probe",
                        lambda h, p, t: seen.append(p) or netprobe.TcpProbe(h, p, netprobe.REFUSED, 0.1))
    rows = netprobe.scan_range("127.0.0.1", 8000, 8004, 0.5)
    assert sorted(seen) == [8000, 8001, 8002, 8003, 8004]
    assert [r.port for r in rows] == [8000, 8001, 8002, 8003, 8004]
    with pytest.raises(ValueError):
        netprobe.scan_range("127.0.0.1", 10, 5)


def test_icmp_loopback():
    r = netprobe.icmp_ping("127.0.0.1", count=2, interval_s=0)
    assert not r.error
    assert r.received == 2 and r.stats()["perdida_pct"] == 0
    assert all(rep.rtt_ms is not None for rep in r.replies)

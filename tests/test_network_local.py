"""Acciones 10, 12 y 13 con las plantillas reales ejecutadas en esta máquina."""
import socket

from app.config import AppConfig, ConnectionConfig, LabConfig
from app.session import Session
from core import netprobe
from ops import network, services


def local_ip() -> str | None:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))  # no envía paquetes; solo elige la interfaz de salida
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def make_session(tmp_path, backend, address="127.0.0.1", **lab) -> Session:
    s = Session(AppConfig(connection=ConnectionConfig(address=address),
                          lab=LabConfig(**lab), local_dir=str(tmp_path / "local")))
    s.backend = backend
    return s


def test_network_config(tmp_path, local_ps):
    ip = local_ip()
    op = network.network_config(make_session(tmp_path, local_ps, address=ip or "127.0.0.1"))
    assert op.executed, op.error
    assert op.data, "se esperaba al menos una interfaz"
    for it in op.data:
        assert isinstance(it["ipv4"], list) and isinstance(it["dns"], list)
        for a in it["ipv4"]:
            assert a["mascara"] and a["mascara"].count(".") == 3
    if ip:
        assert op.verified and any(i["sesion"] for i in op.data)


def test_prefix_to_mask():
    assert network.prefix_to_mask(24) == "255.255.255.0"
    assert network.prefix_to_mask(20) == "255.255.240.0"
    assert network.prefix_to_mask(None) is None


def test_scan_with_remote_contrast(tmp_path, local_ps):
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    port = listener.getsockname()[1]
    try:
        start, end = max(1, port - 2), min(65535, port + 2)
        s = make_session(tmp_path, local_ps, tcp_range_start=start, tcp_range_end=end, tcp_timeout_s=0.5)
        op = network.scan_ports(s)
    finally:
        listener.close()
    assert op.executed, op.error
    rows = {r["port"]: r for r in op.data["puertos"]}
    assert set(rows) == set(range(start, end + 1))
    assert rows[port]["state"] == netprobe.ACCEPTED
    assert rows[port]["escucha_remota"] is True
    assert op.data["contraste"]


def test_query_services_with_missing(tmp_path, local_ps):
    s = make_session(tmp_path, local_ps, services_to_query=["Winmgmt", "NoExisteCoreSync"])
    op = services.query_services(s)
    assert op.verified, op.error
    by = {r["nombre"].lower(): r for r in op.data}
    assert by["winmgmt"]["existe"] and by["winmgmt"]["estado"] == "Running" and by["winmgmt"]["pid"]
    assert by["noexistecoresync"]["existe"] is False
    assert "NoExisteCoreSync" in op.message


def test_manage_service_requires_configured_service(tmp_path, local_ps):
    op = services.manage_service(make_session(tmp_path, local_ps), "restart")
    assert op.error and not op.executed


def test_service_body_rejects_injection():
    import pytest
    with pytest.raises(ValueError):
        services.service_body("sshd'; Stop-Computer", "stop")


def test_list_all_services(tmp_path, local_ps):
    s = make_session(tmp_path, local_ps)
    op = services.list_all(s)
    assert op.verified, op.error
    names = {r["nombre"].lower() for r in op.data}
    assert "winmgmt" in names and all({"nombre", "mostrar", "estado", "inicio"} <= set(r) for r in op.data)
    assert not s.log.rows()                               # consulta auxiliar: no se registra

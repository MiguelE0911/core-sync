"""Cuenta estándar por PSRP: WMI/CIM denegado. Cada consulta debe usar su alternativa sin WMI y decirlo."""
import pytest

from app.config import AppConfig, LabConfig, StudentConfig
from app.session import Session
from ops import monitor, network, services
from tests.conftest import LocalPSBackend

# Simula lo que ve la cuenta Semestral en BOSGAME-SRV: cualquier acceso a CIM responde «Acceso denegado».
_DENY = "$global:CsNoWmi = $true\n" + "\n".join(f"function {n} {{ throw 'Acceso denegado' }}" for n in
                  ("Get-CimInstance", "Get-NetAdapter", "Get-NetTCPConnection", "Get-Volume", "Get-NetIPAddress"))


class NoWmiBackend(LocalPSBackend):
    def run_ps(self, body, timeout_s=60.0):
        return super().run_ps(_DENY + "\n" + body, timeout_s)


@pytest.fixture
def s(tmp_path, local_ps):
    cfg = AppConfig(lab=LabConfig(base_path=str(tmp_path / "Lab"), tcp_ports="135, 445"),
                    student=StudentConfig(full_name="Ana", group="1A", student_id="AMartinez"),
                    local_dir=str(tmp_path / "local"))
    sess = Session(cfg)
    sess.backend = NoWmiBackend()
    return sess


def test_system_cpu_ram_storage_without_wmi(s):
    op = monitor.system_info(s)
    assert op.verified and "sin WMI" in op.data["fuente"] and op.data["so"] and op.data["procesador"]
    assert op.data["memoria_instalada"] and op.data["hilos"]
    cpu = monitor.cpu_usage(s)
    assert cpu.verified and 0 <= cpu.data["porcentaje"] <= 100 and "GetSystemTimes" in cpu.params["fuente"]
    ram = monitor.ram_usage(s)
    assert ram.verified and ram.data["total"] > 0 and "sin WMI" in ram.params["fuente"]
    disk = monitor.storage(s)
    assert disk.verified and disk.data and "DriveInfo" in disk.params["fuente"] and disk.data[0]["coincide"]
    live = monitor.live_sample(s)
    assert live.verified and live.data["ram_total"] > 0 and live.data["disco_total"] > 0


def test_network_listeners_and_services_without_wmi(s):
    net = network.network_config(s)
    assert net.executed and net.data and ".NET" in net.params["fuente"]
    assert any(i["ipv4"] for i in net.data)
    res = s.run_ps(network.listeners_ports_body([135, 445]))
    assert res.ok, res.error
    svc = services.query_services(s) if s.config.lab.services_to_query else None
    s.config.lab.services_to_query = ["Winmgmt", "NoExisteCoreSync"]
    svc = services.query_services(s)
    by = {x["nombre"].lower(): x for x in svc.data}
    assert by["winmgmt"]["estado"] == "Running" and by["winmgmt"]["pid"] and by["winmgmt"]["cuenta"]
    assert by["noexistecoresync"]["existe"] is False

"""«Probar conexión»: etapas con un servidor TCP local y un backend SSH simulado."""
import json
import socket
import threading

import pytest

from app.config import AppConfig, ConnectionConfig, LabConfig
from app.session import Session
from ops import workspace
from remote.backend import RemoteBackend, RemoteError, UnknownHostKey
from remote.ps import PSResult


def ok(data) -> PSResult:
    return PSResult.parse("x", 0, json.dumps({"ok": True, "data": data}), "", 0.05)


class FakeSSH(RemoteBackend):
    name = "simulado"
    scenario: dict = {}
    instances: list = []

    def __init__(self, known_hosts):
        self.known_hosts = known_hosts
        self.trusted = False
        self.closed = False
        FakeSSH.instances.append(self)

    def connect(self, params):
        sc = FakeSSH.scenario
        if sc.get("new_key") and not self.trusted:
            raise UnknownHostKey(params.address, "ssh-ed25519", "AbC123", object())
        if sc.get("auth_error"):
            raise RemoteError("Autenticación rechazada.", "Revisa usuario y contraseña.")
        if sc.get("ssh_error"):
            raise RemoteError("Error de conexión: banner inválido")

    def trust_host_key(self, address, port, key):
        self.trusted = True

    def close(self):
        self.closed = True

    def is_connected(self):
        return not self.closed

    def run_ps(self, body, timeout_s=60.0):
        if "WindowsIdentity" in body:
            return ok({"equipo": FakeSSH.scenario.get("equipo", "BOSGAME"), "usuario": "BOSGAME\\bosgame",
                       "admin": FakeSSH.scenario.get("admin", True), "so": "Windows 10 Pro", "ps": "5.1.19041"})
        return ok(FakeSSH.scenario.get("base_exists", True))

    def upload(self, *a, **k): ...
    def download(self, *a, **k): ...
    def rename(self, *a, **k): ...


@pytest.fixture
def server():
    srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(5)
    stop = threading.Event()

    def loop():
        srv.settimeout(0.2)
        while not stop.is_set():
            try:
                c, _ = srv.accept(); c.close()
            except OSError:
                pass
    t = threading.Thread(target=loop, daemon=True); t.start()
    yield srv.getsockname()[1]
    stop.set(); t.join(); srv.close()


def free_closed_port() -> int:
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close()
    return p


def cfg(tmp_path, port) -> AppConfig:
    return AppConfig(connection=ConnectionConfig(address="127.0.0.1", port=port, username="bosgame", timeout_s=2),
                     lab=LabConfig(base_path=str(tmp_path / "Lab")), local_dir=str(tmp_path / "local"))


@pytest.fixture(autouse=True)
def reset():
    FakeSSH.scenario, FakeSSH.instances = {}, []


def run(tmp_path, port, password="clave", **scenario):
    FakeSSH.scenario = scenario
    c = cfg(tmp_path, port)
    s = Session(c)
    op = workspace.test_connection(s, password, c, backend_factory=FakeSSH)
    return op, {x["etapa"]: x for x in op.data["etapas"]}, s


def test_all_stages_pass(tmp_path, server):
    op, st, s = run(tmp_path, server)
    assert op.verified and not op.error and op.action == 3 and op.action_name == "Probar conexión"
    assert [x["estado"] for x in op.data["etapas"]] == ["ok"] * 6
    assert FakeSSH.instances[0].closed and not s.connected      # no deja sesión abierta


def test_closed_port_skips_the_rest(tmp_path):
    op, st, _ = run(tmp_path, free_closed_port())
    assert st["Puerto TCP"]["estado"] == "error" and not op.verified
    assert all(st[n]["estado"] == "omitido" for n in ("Saludo SSH y huella", "Autenticación", "PowerShell remoto", "Carpeta base"))
    assert "Puerto TCP" in op.message


def test_wrong_credentials(tmp_path, server):
    op, st, _ = run(tmp_path, server, auth_error=True)
    assert st["Saludo SSH y huella"]["estado"] == "ok" and st["Autenticación"]["estado"] == "error"
    assert "incorrectos" in st["Autenticación"]["detalle"] and st["PowerShell remoto"]["estado"] == "omitido"


def test_new_host_key_is_reported_not_trusted(tmp_path, server):
    op, st, _ = run(tmp_path, server, new_key=True)
    assert st["Saludo SSH y huella"]["estado"] == "aviso" and "AbC123" in st["Saludo SSH y huella"]["detalle"]
    assert st["Autenticación"]["estado"] == "ok" and op.verified      # avisos no son fallos


def test_wrong_computer_name_and_not_admin_warn(tmp_path, server):
    op, st, _ = run(tmp_path, server, equipo="OTRO", base_exists=False)
    assert st["PowerShell remoto"]["estado"] == "aviso" and "OTRO" in st["PowerShell remoto"]["detalle"]
    assert st["Carpeta base"]["estado"] == "aviso"
    op, st, _ = run(tmp_path, server, admin=False)
    assert "administrador" in st["PowerShell remoto"]["detalle"] and st["PowerShell remoto"]["estado"] == "aviso"


def test_missing_data_and_password(tmp_path, server):
    c = cfg(tmp_path, server); c.connection.address = ""
    op = workspace.test_connection(Session(c), "x", c, backend_factory=FakeSSH)
    assert op.data["etapas"][0]["estado"] == "error" and not op.verified
    op, st, _ = run(tmp_path, server, password="")
    assert st["Contraseña"]["estado"] == "error" and not FakeSSH.instances


def test_password_never_logged(tmp_path, server):
    op, _, s = run(tmp_path, server, password="SuperSecreta123")
    assert "SuperSecreta123" not in json.dumps(op.params) + op.message + json.dumps(op.data)
    assert "SuperSecreta123" not in s.log.csv_path.read_text(encoding="utf-8")

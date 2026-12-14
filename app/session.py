"""Estado de la sesión: configuración, conexión, identidad e historial."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import uuid

from PySide6.QtCore import QObject, QTimer, Signal

from core.paths import personal_root
from core.result import OpResult
from records.activity import ActivityLog, to_row
from remote.backend import RemoteBackend
from remote.ps import PSResult
from remote.ssh_backend import SSHBackend
from app.config import AppConfig, app_data_dir


def make_backend(mechanism: str) -> RemoteBackend:
    """PSRP (WinRM) + SMB por defecto; SSH + SFTP como alternativa."""
    if mechanism == "ssh":
        return SSHBackend(app_data_dir() / "known_hosts")
    from remote.psrp_backend import PSRPBackend
    return PSRPBackend()


def new_session_id() -> str:
    return f"{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}"


@dataclass
class RemoteIdentity:
    computer_name: str = ""
    user: str = ""
    is_admin: bool = False
    os_caption: str = ""
    ps_version: str = ""


class Session(QObject):
    """Objeto compartido por toda la interfaz. Emite señales al cambiar."""

    connection_changed = Signal(bool)
    operation_recorded = Signal(object)  # OpResult
    config_changed = Signal()
    connection_lost = Signal()   # la sesión se cayó sin que el usuario la cerrara

    def __init__(self, config: AppConfig):
        super().__init__()
        self.config = config
        self.session_id = new_session_id()
        self.backend: RemoteBackend = make_backend(config.connection.mechanism)
        self.remote = RemoteIdentity()
        self.log = ActivityLog(config.local_path("Historial"))
        self.timeout_scale = 1.0          # >1 solo durante un reintento tras un timeout
        self._was_connected = False
        self._watchdog: QTimer | None = None
        self.connection_changed.connect(self._remember_connection)

    # -- ejecución remota ----------------------------------------------------
    def effective_timeout(self, timeout_s: float = 60.0) -> float:
        """Plazo real: el mayor entre el de la operación y la espera configurada, por el factor de reintento."""
        return max(timeout_s, self.config.connection.command_timeout_s) * self.timeout_scale

    def run_ps(self, body: str, timeout_s: float = 60.0) -> PSResult:
        """Ejecuta un script en BOSGAME aplicando la espera configurada."""
        return self.backend.run_ps(body, timeout_s=self.effective_timeout(timeout_s))

    # -- vigilancia de la conexión ---------------------------------------------
    def _remember_connection(self, connected: bool) -> None:
        self._was_connected = bool(connected)

    def start_watchdog(self, interval_ms: int = 5000) -> None:
        if self._watchdog is None:
            self._watchdog = QTimer(self)
            self._watchdog.timeout.connect(self.check_connection)
        self._watchdog.start(interval_ms)

    def check_connection(self) -> None:
        """Detecta una caída del transporte y avisa a la interfaz una sola vez."""
        if self._was_connected and not self.backend.is_connected():
            self.report_connection_lost()

    def report_connection_lost(self) -> None:
        if not self._was_connected:
            return
        self.backend.close()
        self.remote = RemoteIdentity()
        self._was_connected = False
        self.connection_changed.emit(False)
        self.connection_lost.emit()

    # -- estado --------------------------------------------------------------
    @property
    def connected(self) -> bool:
        return self.backend.is_connected()

    @property
    def personal_root(self) -> str:
        s = self.config.student
        return personal_root(self.config.lab.base_path, s.student_id)

    def set_config(self, config: AppConfig) -> None:
        mechanism_changed = config.connection.mechanism != self.config.connection.mechanism
        self.config = config
        if mechanism_changed and not self.connected:
            self.backend = make_backend(config.connection.mechanism)
        self.log = ActivityLog(config.local_path("Historial"))
        self.config_changed.emit()

    # -- historial -----------------------------------------------------------
    def record(self, op: OpResult) -> OpResult:
        if op.finished_at is None:
            op.finish()
        s = self.config.student
        host = self.remote.computer_name or self.config.connection.host_name
        self.log.append(to_row(op, self.session_id, s.student_id, s.full_name, host))
        self.operation_recorded.emit(op)
        return op

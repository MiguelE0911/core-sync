"""Interfaz del mecanismo remoto.

La interfaz y las operaciones dependen solo de esta clase. Así, si el docente
fija WinRM en lugar de SSH, basta con añadir otra implementación.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

from remote.ps import PSResult

ProgressCallback = Callable[[int, int], None]  # (bytes_transferidos, bytes_totales)


@dataclass
class ConnectParams:
    address: str
    port: int
    username: str
    password: str
    timeout_s: float = 8.0
    # Solo PSRP + SMB: recurso compartido que corresponde a la carpeta base del servidor.
    smb_share: str = ""
    base_path: str = ""
    smb_port: int = 445


@dataclass
class Entry:
    """Elemento de una carpeta remota leído por SFTP o SMB (sin arrancar PowerShell)."""
    name: str
    path: str          # ruta Windows completa
    is_dir: bool
    bytes: int | None  # None en carpetas
    modified: str      # ISO 8601 con zona
    read_only: bool
    is_link: bool = False

    @staticmethod
    def iso(ts: float | None) -> str:
        return datetime.fromtimestamp(ts or 0, tz=timezone.utc).astimezone().isoformat()


class RemoteError(Exception):
    """Fallo remoto con un mensaje que ayuda a resolverlo."""

    def __init__(self, message: str, hint: str = ""):
        super().__init__(message)
        self.hint = hint


class RemoteTimeout(RemoteError):
    """Un comando remoto no terminó dentro del plazo (BOSGAME lento u ocupado)."""

    def __init__(self, timeout_s: float):
        super().__init__(
            f"El comando superó {timeout_s:.0f} s sin terminar.",
            "BOSGAME puede estar lento u ocupado. Puedes reintentar con más tiempo.",
        )
        self.timeout_s = timeout_s


class UnknownHostKey(RemoteError):
    """Primera conexión a un equipo: el usuario debe confirmar la huella."""

    def __init__(self, address: str, key_type: str, fingerprint: str, key):
        super().__init__(
            f"Equipo no reconocido ({address}). Huella {key_type} SHA256:{fingerprint}",
            "Compara la huella con la de BOSGAME antes de confiar en ella.",
        )
        self.address = address
        self.key_type = key_type
        self.fingerprint = fingerprint
        self.key = key


class RemoteBackend(ABC):
    name: str = "abstracto"

    @abstractmethod
    def connect(self, params: ConnectParams) -> None: ...

    @abstractmethod
    def close(self) -> None: ...

    @abstractmethod
    def is_connected(self) -> bool: ...

    @abstractmethod
    def run_ps(self, body: str, timeout_s: float = 60.0) -> PSResult:
        """Ejecuta un cuerpo de script PowerShell (sin envolver) y devuelve el resultado parseado."""

    @abstractmethod
    def upload(self, local_path: str, remote_path: str, progress: ProgressCallback | None = None) -> None: ...

    @abstractmethod
    def download(self, remote_path: str, local_path: str, progress: ProgressCallback | None = None) -> None: ...

    @abstractmethod
    def rename(self, remote_src: str, remote_dst: str) -> None: ...

    # -- metadatos por SFTP (lectura; no arrancan PowerShell) -----------------
    def listdir(self, path: str) -> list[Entry]:
        """Contenido de una carpeta (sin '.' ni '..'). Lanza RemoteError con un mensaje claro."""
        raise RemoteError("Este mecanismo remoto no permite listar por SFTP.")

    def stat(self, path: str) -> Entry | None:
        """Datos de un archivo o carpeta, o None si no existe."""
        raise RemoteError("Este mecanismo remoto no permite consultar por SFTP.")

    def read_text(self, path: str, max_bytes: int = 4_000_000) -> str:
        """Lee un archivo de texto UTF-8 pequeño (manifiestos)."""
        raise RemoteError("Este mecanismo remoto no permite leer por SFTP.")

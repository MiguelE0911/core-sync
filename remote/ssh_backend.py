"""Implementación SSH + SFTP (OpenSSH Server de Windows) con paramiko."""
from __future__ import annotations

import base64
import hashlib
import socket
import stat as statmod
import threading
import time
import uuid
from pathlib import Path

import paramiko

from remote.backend import (
    ConnectParams, Entry, ProgressCallback, RemoteBackend, RemoteError, RemoteTimeout, UnknownHostKey,
)
from remote.ps import RUN_DIR, PSResult, script_bytes, script_command, wrap


def to_sftp_path(win_path: str) -> str:
    """C:\\Lab\\x.txt -> /C:/Lab/x.txt (formato que acepta el SFTP de OpenSSH para Windows)."""
    return "/" + win_path.replace("\\", "/")


def decode_stderr(raw: bytes) -> str:
    """stderr puede venir de cmd.exe en la página OEM de Windows (cp850 en español), no en UTF-8."""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp850", errors="replace")


def key_fingerprint(key: paramiko.PKey) -> str:
    return base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode().rstrip("=")


class _RejectUnknown(paramiko.MissingHostKeyPolicy):
    """No acepta claves nuevas en silencio: la interfaz pide confirmación (TOFU)."""

    def missing_host_key(self, client, hostname, key):
        raise UnknownHostKey(hostname, key.get_name(), key_fingerprint(key), key)


class SSHBackend(RemoteBackend):
    name = "OpenSSH (SSH + SFTP)"

    def __init__(self, known_hosts_path: Path):
        self._known_hosts = Path(known_hosts_path)
        self._client: paramiko.SSHClient | None = None
        self._sftp: paramiko.SFTPClient | None = None
        self._sftp_lock = threading.Lock()
        self._params: ConnectParams | None = None
        self._run_dir_ready = False
        # Canal SFTP exclusivo para los .ps1 temporales. paramiko no admite que varios hilos usen un mismo
        # SFTPClient a la vez (corrompe el canal y tumba la sesión), y los comandos se lanzan en paralelo
        # (p. ej. carga de CPU + medición automática + detener). Las transferencias usan otro canal.
        self._script_sftp: paramiko.SFTPClient | None = None
        self._script_lock = threading.Lock()
        # Tercer canal, solo para listados y lecturas pequeñas: no espera a transferencias largas ni a scripts.
        self._meta_sftp: paramiko.SFTPClient | None = None
        self._meta_lock = threading.Lock()

    # -- huellas -----------------------------------------------------------
    def trust_host_key(self, address: str, port: int, key: paramiko.PKey) -> None:
        self._known_hosts.parent.mkdir(parents=True, exist_ok=True)
        hk = paramiko.HostKeys()
        if self._known_hosts.exists():
            hk.load(str(self._known_hosts))
        entry = address if port == 22 else f"[{address}]:{port}"
        hk.add(entry, key.get_name(), key)
        hk.save(str(self._known_hosts))

    # -- conexión ------------------------------------------------------------
    def connect(self, params: ConnectParams) -> None:
        self.close()
        client = paramiko.SSHClient()
        if self._known_hosts.exists():
            client.load_host_keys(str(self._known_hosts))
        client.set_missing_host_key_policy(_RejectUnknown())
        try:
            client.connect(
                hostname=params.address,
                port=params.port,
                username=params.username,
                password=params.password,
                timeout=params.timeout_s,
                banner_timeout=params.timeout_s,
                auth_timeout=params.timeout_s,
                allow_agent=False,
                look_for_keys=False,
            )
        except UnknownHostKey:
            client.close()
            raise
        except paramiko.BadHostKeyException as e:
            client.close()
            raise RemoteError(
                "La huella del equipo cambió respecto a la guardada.",
                "Puede ser una reinstalación de BOSGAME o un equipo distinto. Verifícalo con el docente.",
            ) from e
        except paramiko.AuthenticationException as e:
            client.close()
            raise RemoteError("Autenticación rechazada.", "Revisa usuario y contraseña.") from e
        except socket.gaierror as e:
            client.close()
            raise RemoteError(f"No se pudo resolver '{params.address}'.", "Usa la IP o revisa el nombre.") from e
        except ConnectionRefusedError as e:
            client.close()
            raise RemoteError(
                f"Conexión rechazada en el puerto {params.port}.",
                "El equipo respondió, pero sshd no escucha en ese puerto o el firewall lo rechaza.",
            ) from e
        except (socket.timeout, TimeoutError) as e:
            client.close()
            raise RemoteError(
                "Sin respuesta dentro del tiempo de espera.",
                "Verifica IP, red y firewall. No significa necesariamente que el equipo esté apagado.",
            ) from e
        except (paramiko.SSHException, OSError) as e:
            client.close()
            raise RemoteError(f"Error de conexión: {e}") from e
        transport = client.get_transport()
        if transport is not None:
            transport.set_keepalive(15)
        self._client = client
        self._params = params

    def close(self) -> None:
        self._run_dir_ready = False
        self._reset_script_client()
        with self._meta_lock:
            self._reset_meta_client()
        with self._sftp_lock:
            if self._sftp is not None:
                try:
                    self._sftp.close()
                finally:
                    self._sftp = None
        if self._client is not None:
            try:
                self._client.close()
            finally:
                self._client = None

    def is_connected(self) -> bool:
        t = self._client.get_transport() if self._client else None
        return bool(t and t.is_active() and t.is_authenticated())

    def _require(self) -> paramiko.SSHClient:
        if not self.is_connected():
            raise RemoteError("No hay sesión remota activa.", "Conéctate desde 'Conexión y estudiante'.")
        return self._client  # type: ignore[return-value]

    # -- comandos ------------------------------------------------------------
    def _script_client(self) -> paramiko.SFTPClient:
        if self._script_sftp is None:
            self._script_sftp = self._require().open_sftp()
            self._run_dir_ready = False
        return self._script_sftp

    def _reset_script_client(self) -> None:
        if self._script_sftp is not None:
            try:
                self._script_sftp.close()
            except Exception:  # noqa: BLE001
                pass
        self._script_sftp = None

    def _put_script(self, remote_win: str, script: str) -> None:
        """Sube el .ps1 temporal por SFTP (crea la carpeta de ejecución la primera vez)."""
        with self._script_lock:
            for attempt in (1, 2):
                try:
                    sftp = self._script_client()
                    if not self._run_dir_ready:
                        for part in ("/C:/ProgramData/CoreSync", "/C:/ProgramData/CoreSync/run"):
                            try:
                                sftp.stat(part)
                            except OSError:
                                sftp.mkdir(part)
                        self._run_dir_ready = True
                    with sftp.open(to_sftp_path(remote_win), "wb") as f:
                        f.write(script_bytes(script))
                    return
                except (EOFError, paramiko.SSHException, OSError):
                    self._reset_script_client()      # canal dañado: se recrea y se reintenta una vez
                    if attempt == 2 or not self.is_connected():
                        raise

    def _discard_script(self, remote_win: str, kill: bool) -> None:
        """Borra el .ps1 temporal y, tras un timeout, termina el PowerShell que quedó ejecutándolo."""
        try:
            if kill and self.is_connected():
                name = remote_win.rsplit("\\", 1)[-1]
                kill_script = ("Get-CimInstance Win32_Process -Filter \"Name='powershell.exe'\" | "
                               f"Where-Object {{ $_.CommandLine -like '*{name}*' }} | "
                               "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }")
                b64 = base64.b64encode(kill_script.encode("utf-16-le")).decode("ascii")
                self._exec_quick("powershell.exe -NoLogo -NoProfile -NonInteractive -EncodedCommand " + b64, 45)
            with self._script_lock:
                self._script_client().remove(to_sftp_path(remote_win))
        except Exception:  # noqa: BLE001 - es limpieza de mejor esfuerzo
            pass

    def _exec_quick(self, cmd: str, timeout_s: float) -> None:
        chan = self._require().get_transport().open_session()  # type: ignore[union-attr]
        try:
            chan.settimeout(timeout_s)
            chan.exec_command(cmd)
            chan.recv_exit_status()
        finally:
            chan.close()

    def run_ps(self, body: str, timeout_s: float = 60.0) -> PSResult:
        """Sube el script y lo ejecuta con un plazo TOTAL (no por lectura)."""
        client = self._require()
        remote_win = rf"{RUN_DIR}\cs_{uuid.uuid4().hex}.ps1"
        t0 = time.perf_counter()
        deadline = t0 + timeout_s
        chan = None
        timed_out = False
        try:
            self._put_script(remote_win, wrap(body))
            chan = client.get_transport().open_session()  # type: ignore[union-attr]
            chan.exec_command(script_command(remote_win))
            chan.shutdown_write()
            out, err = bytearray(), bytearray()
            while True:
                remaining = deadline - time.perf_counter()
                if remaining <= 0:
                    timed_out = True
                    raise RemoteTimeout(timeout_s)
                chan.settimeout(min(remaining, 0.5))
                try:
                    data = chan.recv(65536)
                except socket.timeout:
                    data = None
                while chan.recv_stderr_ready():
                    err += chan.recv_stderr(65536)
                if data is None:
                    continue
                if not data:  # EOF de stdout
                    break
                out += data
            while chan.recv_stderr_ready():
                err += chan.recv_stderr(65536)
            chan.settimeout(max(deadline - time.perf_counter(), 1.0))
            code = chan.recv_exit_status()
            while chan.recv_stderr_ready():
                err += chan.recv_stderr(65536)
        except RemoteTimeout:
            raise
        except (socket.timeout, TimeoutError) as e:
            timed_out = True
            raise RemoteTimeout(timeout_s) from e
        except (paramiko.SSHException, OSError, EOFError) as e:
            raise RemoteError(f"Se perdió la sesión remota: {e}", "Vuelve a conectar.") from e
        finally:
            if chan is not None:
                try:
                    chan.close()
                except Exception:  # noqa: BLE001 - cerrar nunca debe ocultar el error original
                    pass
            self._discard_script(remote_win, kill=timed_out)
        return PSResult.parse(body, code, out.decode("utf-8", errors="replace"), decode_stderr(bytes(err)),
                              time.perf_counter() - t0)

    # -- archivos ------------------------------------------------------------
    def _sftp_client(self) -> paramiko.SFTPClient:
        client = self._require()
        with self._sftp_lock:
            if self._sftp is None:
                self._sftp = client.open_sftp()
            return self._sftp

    def upload(self, local_path: str, remote_path: str, progress: ProgressCallback | None = None) -> None:
        self._sftp_client().put(local_path, to_sftp_path(remote_path), callback=progress, confirm=True)

    def download(self, remote_path: str, local_path: str, progress: ProgressCallback | None = None) -> None:
        self._sftp_client().get(to_sftp_path(remote_path), local_path, callback=progress)

    def rename(self, remote_src: str, remote_dst: str) -> None:
        self._sftp_client().posix_rename(to_sftp_path(remote_src), to_sftp_path(remote_dst))

    # -- metadatos (canal propio) ------------------------------------------------
    def _reset_meta_client(self) -> None:
        if self._meta_sftp is not None:
            try:
                self._meta_sftp.close()
            except Exception:  # noqa: BLE001
                pass
        self._meta_sftp = None

    def _meta(self, fn):
        """Ejecuta fn(sftp) en el canal de metadatos; si el canal se dañó, lo recrea y reintenta una vez."""
        with self._meta_lock:
            for attempt in (1, 2):
                try:
                    if self._meta_sftp is None:
                        self._meta_sftp = self._require().open_sftp()
                    return fn(self._meta_sftp)
                except (FileNotFoundError, PermissionError):
                    raise
                except (EOFError, paramiko.SSHException) as e:
                    self._reset_meta_client()
                    if attempt == 2 or not self.is_connected():
                        raise RemoteError(f"Se perdió la sesión remota: {e}", "Vuelve a conectar.") from e
                except OSError:
                    raise

    @staticmethod
    def _entry(parent: str, a: paramiko.SFTPAttributes, name: str | None = None) -> Entry:
        is_dir = statmod.S_ISDIR(a.st_mode or 0)
        name = name if name is not None else a.filename
        return Entry(name=name, path=parent.rstrip("\\") + "\\" + name if parent else name, is_dir=is_dir,
                     bytes=None if is_dir else int(a.st_size or 0), modified=Entry.iso(a.st_mtime),
                     read_only=not bool((a.st_mode or 0) & statmod.S_IWUSR),
                     is_link=statmod.S_ISLNK(a.st_mode or 0))

    def listdir(self, path: str) -> list[Entry]:
        if path.startswith("\\\\"):
            raise RemoteError("Las rutas de red (\\\\servidor\\…) no se pueden listar por SFTP.")
        try:
            attrs = self._meta(lambda s: s.listdir_attr(to_sftp_path(path)))
        except FileNotFoundError as e:
            raise RemoteError(f"La ruta no existe en BOSGAME: '{path}'.", "Revisa espacios, tildes y la unidad.") from e
        except PermissionError as e:
            raise RemoteError(f"Sin permiso para listar '{path}' con el usuario remoto.") from e
        except OSError as e:
            raise RemoteError(f"No se pudo listar '{path}': {e}") from e
        return [self._entry(path, a) for a in attrs if a.filename not in (".", "..")]

    def stat(self, path: str) -> Entry | None:
        try:
            a = self._meta(lambda s: s.stat(to_sftp_path(path)))
        except FileNotFoundError:
            return None
        except PermissionError as e:
            raise RemoteError(f"Sin permiso para consultar '{path}'.") from e
        except OSError as e:
            raise RemoteError(f"No se pudo consultar '{path}': {e}") from e
        parent, _, name = path.rstrip("\\").rpartition("\\")
        return self._entry(parent, a, name or path)

    def read_text(self, path: str, max_bytes: int = 4_000_000) -> str:
        def read(s: paramiko.SFTPClient) -> bytes:
            with s.open(to_sftp_path(path), "rb") as f:
                return f.read(max_bytes)
        try:
            raw = self._meta(read)
        except FileNotFoundError as e:
            raise RemoteError(f"No existe '{path}'.") from e
        except OSError as e:
            raise RemoteError(f"No se pudo leer '{path}': {e}") from e
        return raw.decode("utf-8-sig", errors="replace")

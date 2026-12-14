"""Mecanismo PSRP (PowerShell Remoting sobre WinRM) + SMB, el que exige el semestral para BOSGAME-SRV.

- Comandos: pypsrp (PSRP sobre WinRM, TCP 5985, HTTP con cifrado de mensajes NTLM/Negotiate). No se usa
  pywinrm/WinRS (no autorizado en el laboratorio).
- Archivos: smbprotocol contra el recurso compartido (p. ej. \\\\192.168.10.223\\Laboratorio). Las rutas del
  servidor (C:\\Laboratorio\\...) se traducen a la ruta UNC del recurso; las rutas UNC se usan tal cual.
- Hasta MAX_CHANNELS canales PSRP independientes: el cifrado NTLM de un canal no admite mensajes simultáneos,
  así que cada comando ocupa un canal libre (p. ej. «Detener carga» mientras la carga sigue corriendo).
- La cuenta no necesita ser administradora; los errores de permiso se informan sin sugerir elevar privilegios.
"""
from __future__ import annotations

import base64
import ntpath
import os
import socket
import threading
import time
import uuid
from pathlib import Path

from remote.backend import ConnectParams, Entry, ProgressCallback, RemoteBackend, RemoteError, RemoteTimeout
from remote.ps import PSResult, wrap_psrp

import logging

# Las bibliotecas informan por logging detalles internos (p. ej. el cierre de sockets): solo errores reales.
for _name in ("smbprotocol", "smbclient", "pypsrp", "spnego"):
    logging.getLogger(_name).setLevel(logging.ERROR)

MAX_CHANNELS = 3
POLL_S = 2            # cada consulta de estado al servidor (WSMan OperationTimeout)
CHUNK = 1024 * 1024   # bloque de transferencia SMB
FILE_ATTRIBUTE_DIRECTORY = 0x10
FILE_ATTRIBUTE_READONLY = 0x01
FILE_ATTRIBUTE_REPARSE_POINT = 0x400


def translate_error(e: Exception, address: str, port: int) -> RemoteError:
    """Errores de red, autenticación y permisos en lenguaje claro (sin proponer elevar privilegios)."""
    text = f"{type(e).__name__}: {e}"
    low = text.lower()
    if "401" in low or "authentication" in low or "logon failure" in low or "status_logon_failure" in low:
        return RemoteError("Autenticación rechazada: usuario o contraseña incorrectos.",
                           "Usa el usuario calificado (p. ej. EQUIPO\\Usuario) y revisa la contraseña.")
    if "access is denied" in low or "access_denied" in low or "acceso denegado" in low or "403" in low:
        return RemoteError("La cuenta no tiene permiso para esta operación en BOSGAME.",
                           "Comprueba que la cuenta pertenece al grupo autorizado para PowerShell remoto y al recurso.")
    if isinstance(e, (socket.timeout, TimeoutError)) or "timed out" in low or "timeout" in low:
        return RemoteError(f"Sin respuesta de {address}:{port} dentro del tiempo de espera.",
                           "Revisa la IP, el cable o el switch y que el puerto esté permitido en el firewall.")
    if "refused" in low or "10061" in low:
        return RemoteError(f"{address}:{port} rechazó la conexión.",
                           "El servicio (WinRM 5985 o SMB 445) no está activo en BOSGAME o el puerto es otro.")
    return RemoteError(f"Error de conexión: {e}")


class _Channel:
    """Un canal PSRP: su propio WSMan (contexto NTLM) y RunspacePool."""

    def __init__(self, params: ConnectParams):
        from pypsrp.powershell import RunspacePool
        from pypsrp.wsman import WSMan
        self.lock = threading.Lock()
        self.wsman = WSMan(params.address, port=params.port, username=params.username, password=params.password,
                           ssl=False, auth="negotiate", encryption="auto", cert_validation=False,
                           connection_timeout=max(1, int(params.timeout_s)), operation_timeout=POLL_S + 2,
                           read_timeout=POLL_S + 30, locale="es-ES")
        self.pool = RunspacePool(self.wsman)
        self.pool.open()
        self.broken = False

    def close(self) -> None:
        try:
            self.pool.close()
        except Exception:  # noqa: BLE001 - cierre de mejor esfuerzo
            pass
        try:
            self.wsman.close()
        except Exception:  # noqa: BLE001
            pass


class PSRPBackend(RemoteBackend):
    name = "PSRP (WinRM) + SMB"

    def __init__(self, known_hosts_path: Path | None = None):
        self._params: ConnectParams | None = None
        self._channels: list[_Channel] = []
        self._channels_lock = threading.Lock()
        self._opening = 0
        self._smb_cache: dict = {}
        self._smb_lock = threading.Lock()
        self._connected = False

    # -- conexión ------------------------------------------------------------
    def connect(self, params: ConnectParams, with_smb: bool = True) -> None:
        """Abre PSRP (y, salvo with_smb=False, la sesión SMB del recurso compartido)."""
        self.close()
        self._params = params
        try:
            self._channels.append(_Channel(params))
        except Exception as e:  # noqa: BLE001 - se traduce a un mensaje claro
            raise translate_error(e, params.address, params.port) from e
        self._connected = True
        if with_smb:
            try:
                self.check_smb()
            except RemoteError:
                self.close()
                raise
            # Canales extra preparados en segundo plano: abrir uno con BOSGAME ocupado (p. ej. durante la carga de
            # CPU) cuesta segundos; así «Detener carga» y las lecturas no tienen que esperar.
            threading.Thread(target=self._prewarm, daemon=True).start()

    def _warm(self, ch: _Channel) -> None:
        """Prepara un canal: averigua una vez si hay WMI y compila el apoyo nativo (Add-Type tarda segundos)."""
        from pypsrp.powershell import PowerShell
        from remote.ps import PS_NOWMI_FN
        if not ch.lock.acquire(blocking=False):
            return
        try:
            ps = PowerShell(ch.pool)
            ps.add_script(PS_NOWMI_FN + "\ntry { $null = Get-CimInstance Win32_ComputerSystem -ErrorAction Stop } catch { }"
                                        "\ntry { Use-CsNative } catch { }")
            ps.invoke()
        except Exception:  # noqa: BLE001 - solo es una optimización
            pass
        finally:
            ch.lock.release()

    def _prewarm(self) -> None:
        for ch in list(self._channels):
            self._warm(ch)
        params = self._params
        while params is not None and self._connected:
            with self._channels_lock:
                if len(self._channels) + self._opening >= MAX_CHANNELS or params is not self._params:
                    return
                self._opening += 1
            try:
                ch = _Channel(params)
            except Exception:  # noqa: BLE001 - es solo una optimización
                return
            finally:
                with self._channels_lock:
                    self._opening -= 1
            self._warm(ch)
            with self._channels_lock:
                if self._connected and params is self._params:
                    self._channels.append(ch)
                    continue
            ch.close()
            return

    def check_smb(self) -> str:
        """Abre la sesión SMB y comprueba que el recurso de la carpeta base responde. Devuelve su ruta UNC."""
        p = self._require()
        root = self.unc(p.base_path) if p.base_path else None
        if not root:
            raise RemoteError("Falta el recurso compartido SMB (p. ej. Laboratorio) en la configuración.")
        self._smb(lambda smb, unc: smb.stat(unc, connection_cache=self._smb_cache), p.base_path)
        return root

    def close(self) -> None:
        with self._channels_lock:
            for ch in self._channels:
                ch.close()
            self._channels = []
        if self._params is not None:
            try:
                import smbclient
                smbclient.delete_session(self._params.address, port=self._params.smb_port,
                                         connection_cache=self._smb_cache)
            except Exception:  # noqa: BLE001
                pass
        self._smb_cache = {}
        self._connected = False

    def is_connected(self) -> bool:
        return self._connected and any(not ch.broken for ch in self._channels)

    def _require(self) -> ConnectParams:
        if not self.is_connected() or self._params is None:
            raise RemoteError("No hay sesión remota activa.", "Conéctate desde 'Conexión y operador'.")
        return self._params

    # -- comandos ------------------------------------------------------------
    def _take_channel(self, deadline: float) -> _Channel:
        params = self._require()
        while True:
            create = False
            with self._channels_lock:
                for ch in self._channels:
                    if not ch.broken and ch.lock.acquire(blocking=False):
                        return ch
                if len(self._channels) + self._opening < MAX_CHANNELS:
                    self._opening += 1   # el canal se abre FUERA del candado: no frena a los demás comandos
                    create = True
            if create:
                try:
                    ch = _Channel(params)
                except Exception as e:  # noqa: BLE001
                    raise translate_error(e, params.address, params.port) from e
                finally:
                    with self._channels_lock:
                        self._opening -= 1
                ch.lock.acquire()
                with self._channels_lock:
                    self._channels.append(ch)
                return ch
            if time.perf_counter() > deadline:
                raise RemoteTimeout(0)
            time.sleep(0.05)

    def run_ps(self, body: str, timeout_s: float = 60.0) -> PSResult:
        from pypsrp.powershell import PowerShell, PSInvocationState
        t0 = time.perf_counter()
        deadline = t0 + timeout_s
        ch = self._take_channel(deadline)
        try:
            ps = PowerShell(ch.pool)
            ps.add_script(wrap_psrp(body))
            ps.begin_invoke()
            while ps.state == PSInvocationState.RUNNING:
                if time.perf_counter() > deadline:
                    try:
                        ps.stop()
                    except Exception:  # noqa: BLE001
                        ch.broken = True
                    raise RemoteTimeout(timeout_s)
                ps.poll_invoke(timeout=POLL_S)
            out = "\n".join(str(o) for o in ps.output if o is not None)
            err = "\n".join(str(e) for e in ps.streams.error)
            failed = ps.had_errors and not out.strip()
            return PSResult.parse(body, 1 if failed else 0, out, err, time.perf_counter() - t0)
        except RemoteTimeout:
            raise
        except RemoteError:
            raise
        except Exception as e:  # noqa: BLE001 - transporte caído o respuesta inválida
            ch.broken = True
            p = self._params
            if p is not None and not any(not c.broken for c in self._channels):
                self._connected = False
            err = translate_error(e, p.address if p else "", p.port if p else 0)
            raise RemoteError(f"Se perdió la sesión remota: {err}", err.hint or "Vuelve a conectar.") from e
        finally:
            ch.lock.release()

    # -- rutas SMB -------------------------------------------------------------
    def unc(self, path: str) -> str | None:
        """C:\\Laboratorio\\X → \\\\IP\\Laboratorio\\X; UNC → igual; otra ruta local del servidor → None."""
        p = self._params
        if path.startswith("\\\\"):
            return path
        if p is None or not p.smb_share or not p.base_path:
            return None
        base = p.base_path.rstrip("\\")
        if path.lower() == base.lower() or path.lower().startswith(base.lower() + "\\"):
            rest = path[len(base):].lstrip("\\")
            return f"\\\\{p.address}\\{p.smb_share}" + (f"\\{rest}" if rest else "")
        return None

    def _smb_session(self):
        import smbclient
        p = self._require()
        with self._smb_lock:
            if not self._smb_cache:
                try:
                    smbclient.register_session(p.address, username=p.username, password=p.password,
                                               port=p.smb_port, connection_timeout=max(1, int(p.timeout_s)),
                                               connection_cache=self._smb_cache, auth_protocol="negotiate")
                except Exception as e:  # noqa: BLE001
                    self._smb_cache = {}
                    raise translate_error(e, p.address, p.smb_port) from e
        return smbclient

    def _smb_path(self, path: str) -> str:
        u = self.unc(path)
        if u is None:
            raise RemoteError(f"'{path}' no está dentro del recurso compartido SMB configurado.",
                              "Usa una ruta dentro de la carpeta base o una ruta UNC (\\\\servidor\\recurso\\...).")
        return u

    def _smb(self, fn, path: str):
        smbclient = self._smb_session()
        try:
            return fn(smbclient, self._smb_path(path))
        except RemoteError:
            raise
        except FileNotFoundError as e:
            raise RemoteError(f"La ruta no existe en BOSGAME: '{path}'.", "Revisa espacios, tildes y la unidad.") from e
        except PermissionError as e:
            raise RemoteError(f"Sin permiso para acceder a '{path}' con la cuenta actual.") from e
        except OSError as e:
            low = str(e).lower()
            if "no such file" in low or "object_name_not_found" in low or "object_path_not_found" in low:
                raise RemoteError(f"La ruta no existe en BOSGAME: '{path}'.") from e
            if "access" in low and "denied" in low:
                raise RemoteError(f"Sin permiso para acceder a '{path}' con la cuenta actual.") from e
            raise RemoteError(f"Error de archivos (SMB) en '{path}': {e}") from e
        except Exception as e:  # noqa: BLE001 - conexión SMB caída
            p = self._params
            raise translate_error(e, p.address if p else "", p.smb_port if p else 445) from e

    # -- transferencias ----------------------------------------------------------
    def upload(self, local_path: str, remote_path: str, progress: ProgressCallback | None = None) -> None:
        total = os.path.getsize(local_path)

        def do(smb, unc):
            done = 0
            with open(local_path, "rb") as src, smb.open_file(unc, mode="wb", connection_cache=self._smb_cache) as dst:
                while chunk := src.read(CHUNK):
                    dst.write(chunk)
                    done += len(chunk)
                    if progress:
                        progress(done, total)
            if progress:
                progress(total, total)
        self._smb(do, remote_path)

    def download(self, remote_path: str, local_path: str, progress: ProgressCallback | None = None) -> None:
        if self.unc(remote_path) is None:
            self._download_psrp(remote_path, local_path, progress)
            return

        def do(smb, unc):
            total = smb.stat(unc, connection_cache=self._smb_cache).st_size
            done = 0
            with smb.open_file(unc, mode="rb", connection_cache=self._smb_cache) as src, open(local_path, "wb") as dst:
                while chunk := src.read(CHUNK):
                    dst.write(chunk)
                    done += len(chunk)
                    if progress:
                        progress(done, total)
            if progress:
                progress(total, total)
        self._smb(do, remote_path)

    def _download_psrp(self, remote_path: str, local_path: str, progress: ProgressCallback | None) -> None:
        """Reserva para rutas del servidor fuera del recurso SMB: lectura por bloques base64 a través de PSRP."""
        from remote.ps import ps_str
        size_res = self.run_ps(f"(Get-Item -LiteralPath {ps_str(remote_path)} -Force).Length", 60)
        if not size_res.ok:
            raise RemoteError(size_res.error)
        total, done, block = int(size_res.data or 0), 0, 512 * 1024
        with open(local_path, "wb") as dst:
            while done < total:
                res = self.run_ps(f"""
$fs = [IO.File]::Open({ps_str(remote_path)}, 'Open', 'Read', 'ReadWrite')
try {{ $null = $fs.Seek({done}, 'Begin'); $buf = New-Object byte[] {block}; $n = $fs.Read($buf, 0, $buf.Length)
      [Convert]::ToBase64String($buf, 0, $n) }} finally {{ $fs.Dispose() }}""", 120)
                if not res.ok:
                    raise RemoteError(res.error)
                data = base64.b64decode(res.data or "")
                if not data:
                    break
                dst.write(data)
                done += len(data)
                if progress:
                    progress(done, total)
        if progress:
            progress(total, total)

    def rename(self, remote_src: str, remote_dst: str) -> None:
        dst = self._smb_path(remote_dst)
        self._smb(lambda smb, unc: smb.replace(unc, dst, connection_cache=self._smb_cache), remote_src)

    # -- metadatos ---------------------------------------------------------------
    @staticmethod
    def _entry(parent: str, name: str, attrs: int, size: int, mtime: float) -> Entry:
        is_dir = bool(attrs & FILE_ATTRIBUTE_DIRECTORY)
        return Entry(name=name, path=ntpath.join(parent, name), is_dir=is_dir, bytes=None if is_dir else int(size),
                     modified=Entry.iso(mtime), read_only=bool(attrs & FILE_ATTRIBUTE_READONLY),
                     is_link=bool(attrs & FILE_ATTRIBUTE_REPARSE_POINT))

    def listdir(self, path: str) -> list[Entry]:
        def do(smb, unc):
            out = []
            for d in smb.scandir(unc, connection_cache=self._smb_cache):
                if d.name in (".", ".."):
                    continue
                info = d.smb_info
                out.append(self._entry(path, d.name, info.file_attributes, info.end_of_file,
                                       info.last_write_time.timestamp()))
            return out
        return self._smb(do, path)

    def stat(self, path: str) -> Entry | None:
        def do(smb, unc):
            st = smb.stat(unc, connection_cache=self._smb_cache)
            parent, name = ntpath.split(path.rstrip("\\"))
            return self._entry(parent, name or path, st.st_file_attributes, st.st_size, st.st_mtime)
        try:
            return self._smb(do, path)
        except RemoteError as e:
            if "no existe" in str(e):
                return None
            raise

    def read_text(self, path: str, max_bytes: int = 4_000_000) -> str:
        def do(smb, unc):
            with smb.open_file(unc, mode="rb", connection_cache=self._smb_cache) as f:
                return f.read(max_bytes)
        return self._smb(do, path).decode("utf-8-sig", errors="replace")

    def sha256(self, path: str) -> str:
        """SHA-256 calculado en el cliente leyendo el archivo por SMB (rutas UNC de solo lectura)."""
        import hashlib

        def do(smb, unc):
            h = hashlib.sha256()
            with smb.open_file(unc, mode="rb", connection_cache=self._smb_cache) as f:
                while chunk := f.read(CHUNK):
                    h.update(chunk)
            return h.hexdigest().upper()
        return self._smb(do, path)


def new_token() -> str:
    return uuid.uuid4().hex[:12]

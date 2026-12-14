"""Utilidades de prueba.

LocalPSBackend ejecuta las MISMAS plantillas PowerShell en esta máquina con
subprocess. Sirve para validar los scripts sin BOSGAME. Solo existe en las
pruebas: la aplicación siempre opera sobre el equipo remoto.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import pytest

from remote.backend import Entry, RemoteBackend, RemoteError
from remote.ps import PSResult, script_bytes, script_command, wrap


class LocalPSBackend(RemoteBackend):
    name = "local (pruebas)"

    def connect(self, params):  # pragma: no cover
        pass

    def close(self):
        pass

    def is_connected(self):
        return True

    def run_ps(self, body: str, timeout_s: float = 60.0) -> PSResult:
        t0 = time.perf_counter()
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "cs_prueba.ps1"
            f.write_bytes(script_bytes(wrap(body)))
            p = subprocess.run(script_command(str(f)), capture_output=True, timeout=timeout_s, shell=False)
        return PSResult.parse(body, p.returncode, p.stdout.decode("utf-8", "replace"),
                              p.stderr.decode("utf-8", "replace"), time.perf_counter() - t0)

    def upload(self, local_path, remote_path, progress=None):
        shutil.copyfile(local_path, remote_path)

    def download(self, remote_path, local_path, progress=None):
        shutil.copyfile(remote_path, local_path)

    def rename(self, remote_src, remote_dst):
        shutil.move(remote_src, remote_dst)

    @staticmethod
    def _entry(p: Path) -> Entry:
        st = p.stat()
        d = p.is_dir()
        return Entry(name=p.name, path=str(p), is_dir=d, bytes=None if d else st.st_size,
                     modified=Entry.iso(st.st_mtime), read_only=not os.access(p, os.W_OK) if not d else False)

    def listdir(self, path):
        p = Path(path)
        if not p.exists():
            raise RemoteError(f"La ruta no existe en BOSGAME: '{path}'.")
        return [self._entry(c) for c in p.iterdir()]

    def stat(self, path):
        p = Path(path)
        return self._entry(p) if p.exists() else None

    def read_text(self, path, max_bytes=4_000_000):
        p = Path(path)
        if not p.exists():
            raise RemoteError(f"No existe '{path}'.")
        return p.read_bytes()[:max_bytes].decode("utf-8-sig", errors="replace")


@pytest.fixture
def local_ps() -> LocalPSBackend:
    if shutil.which("powershell.exe") is None:
        pytest.skip("powershell.exe no disponible")
    return LocalPSBackend()


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("CORESYNC_HOME", str(tmp_path / "appdata"))
    return tmp_path

"""Sumas de comprobación SHA-256 (lado del cliente).

En BOSGAME el equivalente es Get-FileHash -Algorithm SHA256, que devuelve el
hash en hexadecimal en mayúsculas; aquí se normaliza todo a mayúsculas.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

CHUNK = 1024 * 1024


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest().upper()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()


# Equivalente remoto de Get-FileHash -Algorithm SHA256 con .NET directo: no
# depende de la autocarga de módulos (Get-FileHash es una función de script
# de Microsoft.PowerShell.Utility y falla si PSModulePath viene alterado).
PS_SHA256_FN = r"""
function Get-Sha256([string]$Path) {
    $sha = [Security.Cryptography.SHA256]::Create()
    $fs = [IO.File]::OpenRead($Path)
    try { ([BitConverter]::ToString($sha.ComputeHash($fs))).Replace('-', '') } finally { $fs.Dispose(); $sha.Dispose() }
}
"""

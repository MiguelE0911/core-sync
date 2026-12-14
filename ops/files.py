"""Acciones 16 a 20: explorar, crear subcarpeta, enviar, descargar y copiar.

Rutas: el cliente valida cada componente (core.paths) y BOSGAME vuelve a
comprobar la ruta efectiva con Resolve-Inside (GetFullPath + sin enlaces).

Transferencias:
- Envío: SFTP a <destino>.part → SHA-256 en BOSGAME frente al local →
  solo si coincide se renombra al nombre final. Nunca queda un archivo final
  incompleto.
- Descarga: SFTP a <local>.part → SHA-256 local frente al remoto → solo si
  coincide se renombra. Un .part que queda es, por definición, incompleto.
"""
from __future__ import annotations

import ntpath
import os
import re
import threading
import time
from dataclasses import asdict
from pathlib import Path
from typing import Callable

from app.session import Session
from core import transfer as tr
from core.integrity import PS_SHA256_FN, sha256_file
from core.paths import PathValidationError, join_inside, validate_name
from core.result import OpResult
from remote.backend import RemoteError, RemoteTimeout
from remote.ps import PS_INSIDE_FN, as_list, ps_int, ps_str
from ops.common import run_body, run_sftp

DOWNLOADS = "Descargas"
PART = ".part"
Progress = Callable[[tr.TransferSnapshot], None]


# -- rutas ----------------------------------------------------------------------
def split_rel(rel: str | None) -> list[str]:
    """'Archivos\\sub' → ['Archivos', 'sub'], validando cada componente."""
    parts = [p for p in re.split(r"[\\/]+", (rel or "").strip()) if p]
    for p in parts:
        validate_name(p, "componente de la ruta")
    return parts


def remote_path(session: Session, *rels: str) -> str:
    parts = [p for rel in rels for p in split_rel(rel)]
    root = session.personal_root
    return join_inside(root, *parts) if parts else root


def relative(session: Session, full: str) -> str:
    root = session.personal_root
    return full[len(root):].lstrip("\\") if full.lower().startswith(root.lower()) else full


# -- Enlaces (junctions/simbólicos) -------------------------------------------------
# El SFTP de Windows no distingue una junction de una carpeta normal, así que los enlaces de la carpeta
# personal se averiguan con PowerShell (sin seguirlos) y se guardan un minuto. Un listado por SFTP nunca
# entra en una carpeta que sea, o esté dentro de, un enlace: podría apuntar fuera de la carpeta personal.
LINK_TTL_S = 60.0
_LINKS: dict[tuple[int, str], tuple[float, frozenset[str]]] = {}
_LINKS_BODY = """
$stack = New-Object System.Collections.Stack; $stack.Push($root)
$links = New-Object System.Collections.ArrayList
while ($stack.Count) {
    $d = $stack.Pop()
    try { $subs = [IO.Directory]::GetDirectories($d) } catch { continue }
    foreach ($x in $subs) {
        if ([IO.File]::GetAttributes($x) -band [IO.FileAttributes]::ReparsePoint) { [void]$links.Add($x) } else { $stack.Push($x) }
    }
}
@($links)
"""


def known_links(session: Session, refresh: bool = False) -> frozenset[str]:
    """Rutas (en minúsculas) de los enlaces que hay dentro de la carpeta personal."""
    root = session.personal_root
    key = (id(session), root.lower())
    hit = _LINKS.get(key)
    if hit and not refresh and time.monotonic() - hit[0] < LINK_TTL_S:
        return hit[1]
    res = session.run_ps(f"$root = {ps_str(root)}\n" + _LINKS_BODY, timeout_s=60)
    if not res.ok:
        raise RemoteError(f"No se pudieron comprobar los enlaces de la carpeta personal: {res.error}")
    links = frozenset(str(x).rstrip("\\").lower() for x in as_list(res.data) if x)
    _LINKS[key] = (time.monotonic(), links)
    return links


def link_in_path(path: str, links: frozenset[str]) -> str | None:
    """Devuelve el enlace que contiene a path (o path mismo), si lo hay."""
    low = path.rstrip("\\").lower()
    return next((l for l in links if low == l or low.startswith(l + "\\")), None)


def unique_local(folder: Path, name: str) -> Path:
    """No sobrescribe nada local: 'a.txt' → 'a (1).txt' si ya existe (o su .part)."""
    stem, ext = os.path.splitext(name)
    candidate, n = folder / name, 1
    while candidate.exists() or candidate.with_name(candidate.name + PART).exists():
        candidate, n = folder / f"{stem} ({n}){ext}", n + 1
    return candidate


def _script(session: Session, body: str) -> str:
    return PS_INSIDE_FN + PS_SHA256_FN + f"$root = {ps_str(session.personal_root)}\n" + body


def _fail_path(op: OpResult, session: Session, e: Exception) -> OpResult:
    op.error = str(e)
    return session.record(op)


# -- Acción 16 ------------------------------------------------------------------
def list_folder(session: Session, rel: str = "") -> OpResult:
    """Acción 16 por SFTP: listar no arranca PowerShell (en BOSGAME lento pasa de segundos a milisegundos)."""
    op = OpResult(16, "Explorar carpeta personal", params={"carpeta": rel or "(raíz)", "fuente": "SFTP"})
    try:
        path = remote_path(session, rel)
    except PathValidationError as e:
        return _fail_path(op, session, e)
    op.source = path

    def read():
        links = known_links(session) if rel.strip("\\/ ") else _LINKS.get((id(session), session.personal_root.lower()),
                                                                          (0, frozenset()))[1]
        hit = link_in_path(path, links)
        if hit:
            raise RemoteError(f"'{relative(session, hit)}' es un enlace (junction o simbólico): podría apuntar fuera "
                              "de la carpeta personal y no se abre.")
        found = session.backend.listdir(path)
        for e in found:
            e.is_link = e.is_link or e.path.rstrip("\\").lower() in links
        return found

    entries = run_sftp(session, op, read, f"[SFTP] listar {path} (enlaces comprobados con PowerShell)")
    if entries is not None:
        entries.sort(key=lambda e: (not e.is_dir, e.name.casefold()))
        items = [{"nombre": e.name, "tipo": "Carpeta" if e.is_dir else "Archivo", "tamano": e.bytes,
                  "modificado": e.modified, "enlace": e.is_link, "solo_lectura": e.read_only} for e in entries]
        op.data = {"ruta": path, "relativa": relative(session, path), "elementos": items}
        op.verified = True
        dirs = sum(1 for i in items if i["tipo"] == "Carpeta")
        op.message = f"{len(items) - dirs} archivo(s) y {dirs} carpeta(s) en {path}."
    return session.record(op)


# -- Acción 17 ------------------------------------------------------------------
def create_subfolder(session: Session, parent_rel: str, name: str) -> OpResult:
    op = OpResult(17, "Crear subcarpeta", params={"carpeta": parent_rel or "(raíz)", "nombre": name})
    try:
        validate_name(name, "nombre de la carpeta")
        path = remote_path(session, parent_rel, name)
    except PathValidationError as e:
        return _fail_path(op, session, e)
    op.destination = path
    body = _script(session, f"""
$f = Resolve-Inside $root {ps_str(path)}
$padre = [IO.Path]::GetDirectoryName($f)
if (-not (Test-Path -LiteralPath $padre -PathType Container)) {{ throw "La carpeta padre no existe: $padre" }}
if (Test-Path -LiteralPath $f -PathType Leaf) {{ throw "Ya existe un ARCHIVO con ese nombre: $f" }}
$existia = Test-Path -LiteralPath $f -PathType Container
$antes = if ($existia) {{ @(Get-ChildItem -LiteralPath $f -Force).Count }} else {{ 0 }}
if (-not $existia) {{ New-Item -ItemType Directory -Path $f | Out-Null }}
[pscustomobject]@{{
    ruta = $f; existia = $existia; existe = (Test-Path -LiteralPath $f -PathType Container)
    elementos_antes = $antes; elementos_despues = @(Get-ChildItem -LiteralPath $f -Force).Count
}}
""")
    if run_body(session, op, body):
        d = op.data
        op.verified = bool(d["existe"]) and d["elementos_despues"] >= d["elementos_antes"]
        op.message = (f"La carpeta ya existía; no se modificó (conserva {d['elementos_despues']} elemento(s))."
                      if d["existia"] else f"Carpeta creada y comprobada: {d['ruta']}.")
    return session.record(op)


# -- transporte común -----------------------------------------------------------
def _host(session: Session) -> str:
    return session.remote.computer_name or session.config.connection.host_name


def _finish_transfer(op: OpResult, mon: tr.TransferMonitor, state: str) -> None:
    mon.phase(state)
    snap = mon.snapshot()
    op.data = {**(op.data or {}), "transferencia": asdict(snap)}
    op.params.update({"bytes": snap.total, "estado_transferencia": state,
                      "tiempos_s": {k: round(v, 3) for k, v in snap.phases.items()}})


def smb_direct(session: Session, path: str) -> bool:
    """Ruta UNC con el mecanismo PSRP + SMB: se lee por SMB desde el cliente.
    (PowerShell remoto no puede abrir rutas de red con NTLM: es la limitación del «doble salto».)"""
    return path.startswith("\\\\") and hasattr(session.backend, "sha256")


def download_to(session: Session, op: OpResult, remote_full: str, local_dir: Path, read_only_source: bool,
                progress: Progress | None, cancel: threading.Event | None, inside_root: bool = True,
                record: bool = True) -> OpResult:
    """Descarga remote_full a local_dir con .part, mide y verifica SHA-256 (acciones 19 y 25)."""
    done = session.record if record else (lambda o: o.finish())
    name = ntpath.basename(remote_full)
    local_dir.mkdir(parents=True, exist_ok=True)
    final = unique_local(local_dir, name)
    part = final.with_name(final.name + PART)
    op.source, op.destination = remote_full, str(final)
    mon = tr.TransferMonitor(name, _host(session), remote_full, str(final), 0, progress, cancel)
    check = (f"$f = Resolve-Inside $root {ps_str(remote_full)}" if inside_root else f"$f = {ps_str(remote_full)}")
    stat = (PS_INSIDE_FN + PS_SHA256_FN + f"$root = {ps_str(session.personal_root)}\n" + check + """
if (-not (Test-Path -LiteralPath $f -PathType Leaf)) { throw "El archivo no existe: $f" }
$i = Get-Item -LiteralPath $f -Force
[pscustomobject]@{ ruta = $i.FullName; bytes = $i.Length; modificado = $i.LastWriteTime.ToString('o'); solo_lectura = $i.IsReadOnly }
""")
    op.command = (f"[BOSGAME] {check}; Get-Item (tamaño)\n[SFTP] get {remote_full} → {part}\n"
                  f"[BOSGAME] SHA-256 de {remote_full}\n"
                  f"[cliente] SHA-256 de {part.name} → renombrar a {final.name} solo si coinciden")
    direct = smb_direct(session, remote_full)
    if direct:
        op.command = (f"[SMB] stat {remote_full}\n[SMB] leer {remote_full} → {part}\n"
                      f"[cliente] SHA-256 del original (leído por SMB) y de {part.name} → renombrar solo si coinciden")
    try:
        if direct:
            entry = session.backend.stat(remote_full)
            if entry is None or entry.is_dir:
                raise RemoteError(f"El archivo no existe: {remote_full}")
            info = {"bytes": entry.bytes}
        else:
            res = session.run_ps(stat, timeout_s=60)
            if not res.ok:
                raise RemoteError(res.error)
            info = res.data
        mon.total = int(info["bytes"])
        mon.check_cancel()
        mon.phase(tr.TRANSFERRING)
        session.backend.download(remote_full, str(part), progress=mon)
        mon.done = mon.total
        mon.phase(tr.VERIFYING)
        if direct:
            remote_hash = session.backend.sha256(remote_full).upper()  # type: ignore[attr-defined]
        else:
            res = session.run_ps(PS_INSIDE_FN + PS_SHA256_FN + f"$root = {ps_str(session.personal_root)}\n"
                                 + check + "\n[pscustomobject]@{ hash = Get-Sha256 $f; bytes = (Get-Item -LiteralPath $f -Force).Length }",
                                 timeout_s=600)
            if not res.ok:
                raise RemoteError(f"No se pudo calcular el hash remoto: {res.error}")
            remote_hash = str(res.data["hash"]).upper()
        local_hash = sha256_file(part)
        local_bytes = part.stat().st_size
    except tr.TransferCancelled as e:
        _finish_transfer(op, mon, tr.CANCELLED)
        part.unlink(missing_ok=True)
        op.executed = True
        op.error = f"{e} Se eliminó el archivo parcial."
        return done(op)
    except (RemoteError, OSError) as e:
        op.timed_out = isinstance(e, RemoteTimeout)
        _finish_transfer(op, mon, tr.ERROR)
        op.error = (f"{e} " + (f"Quedó el archivo INCOMPLETO {part.name}." if part.exists() else "")).strip()
        op.executed = part.exists()
        return done(op)
    op.executed = True
    ok = remote_hash == local_hash and local_bytes == mon.total
    op.data = {"hash_remoto": remote_hash, "hash_local": local_hash, "bytes_local": local_bytes,
               "bytes_remoto": mon.total, "parcial": str(part), "final": str(final) if ok else None,
               "origen_conservado": read_only_source}
    if ok:
        os.replace(part, final)
        _finish_transfer(op, mon, tr.COMPLETED)
        op.verified = final.exists() and not part.exists()
        op.message = f"Descargado y verificado (SHA-256 {local_hash[:16]}…) en {final}."
    else:
        _finish_transfer(op, mon, tr.ERROR)
        op.error = (f"La integridad no coincide (remoto {remote_hash[:16]}…, local {local_hash[:16]}…). "
                    f"Se conserva como incompleto: {part.name}.")
    return done(op)


# -- Acción 18 ------------------------------------------------------------------
def upload_file(session: Session, local_path: str, dest_rel: str = "", overwrite: bool = False,
                progress: Progress | None = None, cancel: threading.Event | None = None) -> OpResult:
    local = Path(local_path)
    op = OpResult(18, "Enviar archivo a BOSGAME", source=str(local),
                  params={"archivo": local.name, "carpeta": dest_rel or "(raíz)", "sobrescribir": overwrite})
    try:
        validate_name(local.name, "nombre del archivo")
        dest = remote_path(session, dest_rel, local.name)
        if not local.is_file():
            raise PathValidationError(f"El archivo local no existe: {local}")
    except PathValidationError as e:
        return _fail_path(op, session, e)
    part = dest + PART
    size = local.stat().st_size
    op.destination = dest
    mon = tr.TransferMonitor(local.name, _host(session), str(local), dest, size, progress, cancel)
    prepare = _script(session, f"""
$f = Resolve-Inside $root {ps_str(dest)}
$part = {ps_str(part)}
$dir = [IO.Path]::GetDirectoryName($f)
if (-not (Test-Path -LiteralPath $dir -PathType Container)) {{ throw "La carpeta destino no existe: $dir" }}
if (Test-Path -LiteralPath $f -PathType Container) {{ throw "Existe una carpeta con ese nombre: $f" }}
$existe = Test-Path -LiteralPath $f -PathType Leaf
if (Test-Path -LiteralPath $part) {{ Remove-Item -LiteralPath $part -Force }}
[pscustomobject]@{{
    existe = $existe; bytes_existente = if ($existe) {{ (Get-Item -LiteralPath $f -Force).Length }} else {{ $null }}
    libre = (New-Object IO.DriveInfo ([IO.Path]::GetPathRoot($f))).AvailableFreeSpace
}}
""")
    op.command = (f"[BOSGAME] Resolve-Inside + Test-Path + espacio libre en {dest}\n[SFTP] put {local} → {part}\n"
                  f"[BOSGAME] SHA-256 de {ntpath.basename(part)}; si coincide con el local: Move-Item → {ntpath.basename(dest)}")
    try:
        res = session.run_ps(prepare, timeout_s=60)
        if not res.ok:
            raise RemoteError(res.error)
        info = res.data
        if info["existe"] and not overwrite:
            op.data = {"conflicto": True, "bytes_existente": info["bytes_existente"]}
            op.error = f"Ya existe {ntpath.basename(dest)} en BOSGAME ({info['bytes_existente']} bytes). No se sobrescribió."
            return session.record(op)
        if info["libre"] is not None and int(info["libre"]) < size:
            op.error = f"Espacio insuficiente en BOSGAME: libres {info['libre']} bytes, se necesitan {size}."
            return session.record(op)
        mon.check_cancel()
        mon.phase(tr.TRANSFERRING)
        session.backend.upload(str(local), part, progress=mon)
        mon.done = size
        mon.phase(tr.VERIFYING)
        local_hash = sha256_file(local)
        res = session.run_ps(_script(session, f"""
$part = Resolve-Inside $root {ps_str(part)}
$f = Resolve-Inside $root {ps_str(dest)}
$h = Get-Sha256 $part
$len = (Get-Item -LiteralPath $part -Force).Length
if ($h -ne {ps_str(local_hash)} -or $len -ne {ps_int(size)}) {{
    Remove-Item -LiteralPath $part -Force
    return [pscustomobject]@{{ coincide = $false; hash = $h; bytes = $len }}
}}
Move-Item -LiteralPath $part -Destination $f -Force
[pscustomobject]@{{ coincide = $true; hash = $h; bytes = $len; existe = (Test-Path -LiteralPath $f -PathType Leaf)
                   parcial_existe = (Test-Path -LiteralPath $part) }}
"""), timeout_s=600)
        if not res.ok:
            raise RemoteError(f"No se pudo verificar en BOSGAME: {res.error}")
    except tr.TransferCancelled as e:
        _finish_transfer(op, mon, tr.CANCELLED)
        _cleanup_remote_part(session, part)
        op.executed = True
        op.error = f"{e} Se eliminó el archivo parcial en BOSGAME."
        return session.record(op)
    except (RemoteError, OSError) as e:
        op.timed_out = isinstance(e, RemoteTimeout)
        _finish_transfer(op, mon, tr.ERROR)
        left = _cleanup_remote_part(session, part)
        op.error = f"{e}" + ("" if left else f" Puede haber quedado el parcial {ntpath.basename(part)} en BOSGAME.")
        return session.record(op)
    d = res.data
    op.executed = True
    op.data = {"hash_local": local_hash, "hash_remoto": d["hash"], "bytes": d["bytes"], "sobrescrito": overwrite}
    if d["coincide"]:
        _finish_transfer(op, mon, tr.COMPLETED)
        op.verified = bool(d["existe"]) and not d["parcial_existe"]
        op.message = f"Enviado y verificado (SHA-256 {local_hash[:16]}…) en {dest}."
    else:
        _finish_transfer(op, mon, tr.ERROR)
        op.error = "La integridad no coincide; se eliminó el parcial y no se tocó el archivo de destino."
    return session.record(op)


def _cleanup_remote_part(session: Session, part: str) -> bool:
    try:
        res = session.run_ps(_script(session, f"""
$p = Resolve-Inside $root {ps_str(part)}
if (Test-Path -LiteralPath $p) {{ Remove-Item -LiteralPath $p -Force }}
-not (Test-Path -LiteralPath $p)
"""), timeout_s=30)
        return bool(res.ok and res.data)
    except RemoteError:
        return False


# -- Acción 19 ------------------------------------------------------------------
def download_file(session: Session, remote_rel: str, progress: Progress | None = None,
                  cancel: threading.Event | None = None) -> OpResult:
    op = OpResult(19, "Descargar archivo de BOSGAME", params={"archivo": remote_rel})
    try:
        full = remote_path(session, remote_rel)
    except PathValidationError as e:
        return _fail_path(op, session, e)
    return download_to(session, op, full, session.config.local_path(DOWNLOADS), True, progress, cancel)


# -- Acción 20 ------------------------------------------------------------------
CONFLICT_MODES = ("ask", "overwrite", "rename")


def copy_file(session: Session, src_rel: str, dest_dir_rel: str, on_conflict: str = "ask") -> OpResult:
    if on_conflict not in CONFLICT_MODES:
        raise ValueError(on_conflict)
    op = OpResult(20, "Copiar archivo en BOSGAME",
                  params={"origen": src_rel, "carpeta_destino": dest_dir_rel or "(raíz)", "conflicto": on_conflict})
    try:
        src = remote_path(session, src_rel)
        dest_dir = remote_path(session, dest_dir_rel)
    except PathValidationError as e:
        return _fail_path(op, session, e)
    op.source = src
    body = _script(session, f"""
$src = Resolve-Inside $root {ps_str(src)}
$dir = Resolve-Inside $root {ps_str(dest_dir)}
$modo = {ps_str(on_conflict)}
if (-not (Test-Path -LiteralPath $src -PathType Leaf)) {{ throw "El archivo origen no existe: $src" }}
if (-not (Test-Path -LiteralPath $dir -PathType Container)) {{ throw "La carpeta destino no existe: $dir" }}
$name = [IO.Path]::GetFileName($src)
$dst = Join-Path $dir $name
$existia = Test-Path -LiteralPath $dst
if ($existia) {{
    if ($modo -eq 'ask') {{ return [pscustomobject]@{{ conflicto = $true; destino = $dst }} }}
    if ($modo -eq 'rename') {{
        $base = [IO.Path]::GetFileNameWithoutExtension($name); $ext = [IO.Path]::GetExtension($name); $n = 1
        do {{ $dst = Join-Path $dir ('{{0}} ({{1}}){{2}}' -f $base, $n, $ext); $n++ }} while (Test-Path -LiteralPath $dst)
    }} elseif ($dst.Equals($src, [StringComparison]::OrdinalIgnoreCase)) {{
        throw 'Origen y destino son el mismo archivo: elige "crear copia con otro nombre".'
    }}
}}
$dst = Resolve-Inside $root $dst
$hashOrigen = Get-Sha256 $src
Copy-Item -LiteralPath $src -Destination $dst -Force
[pscustomobject]@{{
    conflicto = $false; origen = $src; destino = $dst; sobrescrito = ($existia -and $modo -eq 'overwrite')
    hash_origen = $hashOrigen; hash_destino = Get-Sha256 $dst
    origen_existe = (Test-Path -LiteralPath $src -PathType Leaf); hash_origen_despues = Get-Sha256 $src
    bytes = (Get-Item -LiteralPath $dst -Force).Length
}}
""")
    if run_body(session, op, body):
        d = op.data
        if d.get("conflicto"):
            op.executed = False
            op.destination = d["destino"]
            op.error = f"Ya existe {ntpath.basename(d['destino'])} en el destino. Elige sobrescribir o crear una copia."
        else:
            op.destination = d["destino"]
            op.verified = (d["hash_origen"] == d["hash_destino"] == d["hash_origen_despues"]) and d["origen_existe"]
            op.message = (f"Copiado a {d['destino']}" + (" (sobrescrito)" if d["sobrescrito"] else "")
                          + f"; original conservado; SHA-256 {d['hash_destino'][:16]}… coincide."
                          if op.verified else "La copia no coincide con el original.")
    return session.record(op)

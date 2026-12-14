"""Acciones 16-23 y 25 con las plantillas reales contra carpetas temporales."""
import subprocess
import threading
import zipfile
from pathlib import Path

import pytest

from app.config import AppConfig, LabConfig, StudentConfig
from app.session import Session
from core import transfer as tr
from core.integrity import sha256_file
from ops import backup, cleanup, files, revealed, workspace
from tests.conftest import LocalPSBackend


def make_session(tmp_path, backend) -> Session:
    cfg = AppConfig(lab=LabConfig(base_path=str(tmp_path / "Laboratorio")),
                    student=StudentConfig(full_name="Ana Martínez", group="1A", student_id="AMartinez"),
                    local_dir=str(tmp_path / "local"))
    s = Session(cfg)
    s.backend = backend
    s.remote.computer_name = "BOSGAME"
    assert workspace.prepare_workspace(s).verified
    return s


@pytest.fixture
def s(tmp_path, local_ps):
    return make_session(tmp_path, local_ps)


def root(s) -> Path:
    return Path(s.personal_root)


# -- 16 y 17 -----------------------------------------------------------------------
def test_list_and_create_subfolder(s):
    (root(s) / "Archivos" / "a.txt").write_text("hola")
    op = files.list_folder(s)
    assert op.verified, op.error
    names = {i["nombre"]: i for i in op.data["elementos"]}
    assert names["Archivos"]["tipo"] == "Carpeta" and names["Archivos"]["tamano"] is None  # SFTP: sin suma recursiva

    op = files.create_subfolder(s, "Archivos", "Nueva carpeta")
    assert op.verified and not op.data["existia"]
    (root(s) / "Archivos" / "Nueva carpeta" / "x.txt").write_text("1")
    op = files.create_subfolder(s, "Archivos", "Nueva carpeta")
    assert op.verified and op.data["existia"]
    assert (root(s) / "Archivos" / "Nueva carpeta" / "x.txt").exists()


def test_paths_cannot_escape(s, tmp_path):
    assert "componente" in files.list_folder(s, "..").error
    assert files.create_subfolder(s, "", "a:b").error
    outside = tmp_path / "fuera"; outside.mkdir()
    subprocess.run(["cmd", "/c", "mklink", "/J", str(root(s) / "Archivos" / "enlace"), str(outside)],
                   check=True, capture_output=True)
    op = files.list_folder(s, "Archivos\\enlace")
    assert op.error and "enlace" in op.error


# -- 18 -------------------------------------------------------------------------------
def test_upload_conflict_overwrite_and_empty(s, tmp_path):
    src = tmp_path / "informe final.txt"
    src.write_bytes(b"x" * 5000)
    op = files.upload_file(s, str(src), "Archivos")
    assert op.verified, op.error
    dest = root(s) / "Archivos" / "informe final.txt"
    assert sha256_file(dest) == sha256_file(src)
    assert not dest.with_name(dest.name + ".part").exists()
    assert op.data["transferencia"]["state"] == tr.COMPLETED
    assert set(op.params["tiempos_s"]) >= {tr.CONNECTING, tr.TRANSFERRING, tr.VERIFYING}

    src.write_bytes(b"y" * 10)
    again = files.upload_file(s, str(src), "Archivos")
    assert again.error and again.data["conflicto"]
    assert dest.read_bytes() == b"x" * 5000           # no se tocó
    over = files.upload_file(s, str(src), "Archivos", overwrite=True)
    assert over.verified and dest.read_bytes() == b"y" * 10

    empty = tmp_path / "vacio.txt"; empty.write_bytes(b"")
    op = files.upload_file(s, str(empty), "Archivos")
    assert op.verified, op.error
    assert op.data["transferencia"]["percent"] == 100.0


class ChunkedBackend(LocalPSBackend):
    """Simula SFTP: copia por bloques llamando al callback de progreso."""

    def upload(self, local_path, remote_path, progress=None):
        data = Path(local_path).read_bytes()
        with open(remote_path, "wb") as f:
            for i in range(0, len(data), 1000):
                f.write(data[i:i + 1000])
                if progress:
                    progress(min(i + 1000, len(data)), len(data))


def test_upload_cancel_removes_part(tmp_path):
    s = make_session(tmp_path, ChunkedBackend())
    src = tmp_path / "grande.bin"; src.write_bytes(b"z" * 20_000)
    cancel = threading.Event()
    seen = []

    def progress(snap):  # el usuario pulsa "Cancelar" en cuanto empieza a transferir
        seen.append(snap)
        if snap.state == tr.TRANSFERRING:
            cancel.set()

    op = files.upload_file(s, str(src), "Archivos", progress=progress, cancel=cancel)
    assert "cancelada" in op.error.lower()
    assert op.data["transferencia"]["state"] == tr.CANCELLED
    assert not list((root(s) / "Archivos").glob("grande.bin*"))
    assert any(x.state == tr.TRANSFERRING for x in seen)


# -- 19 -------------------------------------------------------------------------------
def test_download_unique_names(s):
    (root(s) / "Archivos" / "datos.csv").write_text("a,b\n1,2\n")
    op = files.download_file(s, "Archivos\\datos.csv")
    assert op.verified, op.error
    first = Path(op.destination)
    assert first.parent.name == "Descargas" and first.read_text() == "a,b\n1,2\n"
    op2 = files.download_file(s, "Archivos/datos.csv")
    assert op2.verified and Path(op2.destination).name == "datos (1).csv"
    missing = files.download_file(s, "Archivos\\no_existe.txt")
    assert missing.error and "no existe" in missing.error


# -- 20 -------------------------------------------------------------------------------
def test_copy_conflicts(s):
    (root(s) / "Archivos" / "a.txt").write_text("original")
    op = files.copy_file(s, "Archivos\\a.txt", "Archivos")
    assert op.error and op.data["conflicto"] and not op.executed
    op = files.copy_file(s, "Archivos\\a.txt", "Archivos", "rename")
    assert op.verified and op.destination.endswith("a (1).txt")
    assert files.copy_file(s, "Archivos\\a.txt", "Archivos", "overwrite").error   # mismo archivo
    (root(s) / "Temporales" / "a.txt").write_text("viejo")
    op = files.copy_file(s, "Archivos\\a.txt", "Temporales", "overwrite")
    assert op.verified and (root(s) / "Temporales" / "a.txt").read_text() == "original"
    assert (root(s) / "Archivos" / "a.txt").read_text() == "original"


# -- 21 y 22 --------------------------------------------------------------------------
def test_backup_and_verified_restore(s):
    (root(s) / "Archivos" / "sub").mkdir()
    (root(s) / "Archivos" / "sub" / "b.txt").write_text("bbb")
    (root(s) / "Archivos" / "a.txt").write_text("aaa")
    (root(s) / "Archivos" / "vacía").mkdir()
    (root(s) / "Restaurados" / "no_incluir.txt").write_text("x")
    op = backup.create_backup(s, "")
    assert op.verified, op.error
    zip_path = Path(op.data["zip"])
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
    assert "Archivos/sub/b.txt" in names and "Archivos/vacía/" in names
    assert not any(n.startswith(("Respaldos/", "Restaurados/")) for n in names)

    # Un segundo respaldo no incluye el primero.
    listing = backup.list_backups(s)
    assert [b["respaldo"] for b in listing.data] == [op.params["respaldo"]]

    r = backup.restore_backup(s, op.params["respaldo"])
    assert r.verified, r.error or r.message
    dest = Path(r.data["destino"])
    assert dest.parent.name == "Restaurados"
    assert (dest / "Archivos" / "sub" / "b.txt").read_text() == "bbb"
    assert (root(s) / "Archivos" / "a.txt").read_text() == "aaa"   # originales intactos

    r2 = backup.restore_backup(s, op.params["respaldo"])            # no sobrescribe la restauración anterior
    assert r2.verified and r2.data["destino"] != r.data["destino"]

    with open(zip_path, "ab") as f:                                  # respaldo dañado
        f.write(b"\0")
    bad = backup.restore_backup(s, op.params["respaldo"])
    assert bad.error and "dañado" in bad.error


def test_backup_rejects_excluded_and_bad_ids(s):
    assert backup.create_backup(s, "Respaldos").error
    assert backup.restore_backup(s, "..\\x_20260101-000000").error


# -- 23 -------------------------------------------------------------------------------
def test_cleanup_only_temporales(s):
    t = root(s) / "Temporales"
    (t / "sub").mkdir()
    (t / "a.tmp").write_bytes(b"1" * 100)
    (t / "sub" / "b.tmp").write_bytes(b"2" * 50)
    (root(s) / "Archivos" / "keep.txt").write_text("k")
    scan = cleanup.scan_temp(s)
    assert scan.verified and {f["ruta"] for f in scan.data["archivos"]} == {"a.tmp", "sub\\b.tmp"}

    bad = cleanup.delete_temp(s, ["..\\Archivos\\keep.txt"])
    assert bad.error and (root(s) / "Archivos" / "keep.txt").exists()

    op = cleanup.delete_temp(s, ["a.tmp", "sub\\b.tmp", "no_existe.tmp"])
    assert op.executed
    assert op.data["liberado"] == 150 and op.data["liberado_carpeta"] == 150
    assert not (t / "a.tmp").exists() and not op.verified                # un fallo registrado
    assert "no_existe.tmp" in op.message


# -- 25 -------------------------------------------------------------------------------
def test_revealed_path(s, tmp_path):
    folder = tmp_path / "Entrega docente"
    folder.mkdir()
    (folder / "pista final.txt").write_text("secreto")
    op = revealed.list_revealed(s, f'"{folder}"')
    assert op.verified, op.error
    [f] = op.data["archivos"]
    rec = revealed.download_revealed(s, f["ruta"])
    assert rec.verified, rec.error
    assert Path(rec.destination).parent.name == "Recuperados"
    assert rec.data["original"]["sin_cambios"]
    assert (folder / "pista final.txt").read_text() == "secreto"

    missing = revealed.list_revealed(s, str(tmp_path / "No existe"))
    assert missing.error and "no existe" in missing.error
    for bad in ("relativa\\x", "C:\\a*b", ""):
        assert revealed.list_revealed(s, bad).error


def test_revealed_hidden_system_file(s, tmp_path):
    """desktop.ini (oculto + sistema) debe poder recuperarse: la verificación usa -Force."""
    folder = tmp_path / "Programas"
    folder.mkdir()
    f = folder / "desktop.ini"
    f.write_text("[.ShellClassInfo]")
    subprocess.run(["attrib", "+h", "+s", str(f)], check=True, capture_output=True)
    rec = revealed.download_revealed(s, str(f))
    assert rec.verified, rec.error
    assert (Path(rec.destination)).read_text() == "[.ShellClassInfo]"


def test_backup_script_exceeds_old_cmd_limit(s):
    """El respaldo fallaba con 'línea de comandos demasiado larga' (UTF-16+base64 > 8191)."""
    import base64
    from remote.ps import wrap
    sizes = []
    original = s.backend.run_ps

    def spy(body, timeout_s=60.0):
        sizes.append(len(base64.b64encode(wrap(body).encode("utf-16-le"))))
        return original(body, timeout_s)

    s.backend.run_ps = spy
    (root(s) / "Archivos" / "a.txt").write_text("hola")
    op = backup.create_backup(s, "Archivos")
    assert op.verified, op.error
    assert max(sizes) > 8191, "el respaldo ya no supera el límite antiguo; la prueba perdió sentido"


# -- Fase 9: listados por SFTP, navegación de la ruta revelada y respaldos explicados ---------
def test_listdir_entries_and_missing(s, local_ps):
    (root(s) / "Archivos" / "x.txt").write_text("abc")
    got = {e.name: e for e in local_ps.listdir(str(root(s) / "Archivos"))}
    assert got["x.txt"].bytes == 3 and not got["x.txt"].is_dir
    assert local_ps.stat(str(root(s) / "nada")) is None
    with pytest.raises(Exception):
        local_ps.listdir(str(root(s) / "nada"))


def test_revealed_lists_folders_and_navigates(s, tmp_path):
    rev = tmp_path / "Entrega del curso"
    (rev / "Sub carpeta").mkdir(parents=True)
    (rev / "Sub carpeta" / "dentro.txt").write_text("d")
    (rev / "b.txt").write_text("b")
    op = revealed.list_revealed(s, str(rev))
    assert op.verified, op.error
    kinds = [(x["tipo"], x["nombre"]) for x in op.data["elementos"]]
    assert kinds[0] == ("Carpeta", "Sub carpeta")          # carpetas primero
    assert [x["nombre"] for x in op.data["archivos"]] == ["b.txt"]
    assert op.data["superior"] == str(tmp_path)
    sub = revealed.list_revealed(s, op.data["elementos"][0]["ruta"])
    assert [x["nombre"] for x in sub.data["archivos"]] == ["dentro.txt"]


def test_revealed_parent_never_above_root():
    assert revealed.parent_revealed("C:\\") is None
    assert revealed.parent_revealed("C:\\Program Files") == "C:\\"
    assert revealed.parent_revealed("\\\\srv\\recurso") is None
    assert revealed.parent_revealed("\\\\srv\\recurso\\a\\b") == "\\\\srv\\recurso\\a"


def test_backup_preview_contents_and_changes_since(s):
    (root(s) / "Temporales" / "antes.txt").write_text("antes")
    (root(s) / "Restaurados" / "fuera.txt").write_text("no entra")
    pv = backup.preview_backup(s, "Temporales")
    assert pv.verified and [f["ruta"] for f in pv.data["archivos"]] == ["antes.txt"]
    full = backup.preview_backup(s)
    assert all(not f["ruta"].startswith("Restaurados") for f in full.data["archivos"])
    assert "Temporales" in backup.backup_folders(s) and "Restaurados" not in backup.backup_folders(s)
    op = backup.create_backup(s, "Temporales")
    assert op.verified, op.error
    bid = op.params["respaldo"]
    lst = backup.list_backups(s)
    assert lst.verified and lst.data[0]["respaldo"] == bid and lst.data[0]["archivos"] == 1
    c = backup.backup_contents(s, bid)
    assert c.verified and [f["ruta"] for f in c.data["archivos"]] == ["antes.txt"]
    (root(s) / "Temporales" / "despues.pdf").write_bytes(b"%PDF nuevo")
    r = backup.restore_backup(s, bid)
    assert r.verified, r.error                      # la restauración sigue siendo correcta
    assert [x["ruta"] for x in r.data["nuevos_en_origen"]] == ["despues.pdf"]
    assert "despues.pdf" in r.message


def test_empty_backup_preview(s):
    pv = backup.preview_backup(s, "Informes")
    assert pv.verified and pv.data["archivos"] == [] and pv.data["bytes"] == 0


def test_scan_temp_by_sftp(s):
    (root(s) / "Temporales" / "sub").mkdir()
    (root(s) / "Temporales" / "sub" / "a.tmp").write_bytes(b"x" * 10)
    (root(s) / "Temporales" / "b.tmp").write_bytes(b"x" * 3)
    op = cleanup.scan_temp(s)
    assert op.verified and op.data["total"] == 13
    assert [f["ruta"] for f in op.data["archivos"]] == ["sub\\a.tmp", "b.tmp"]


def test_return_to_origin_after_restore(s):
    t = root(s) / "Temporales"
    (t / "borrado.pdf").write_bytes(b"%PDF original")
    (t / "sub").mkdir()
    (t / "sub" / "cambia.txt").write_text("v1")
    op = backup.create_backup(s, "Temporales")
    bid = op.params["respaldo"]
    (t / "borrado.pdf").unlink()                      # como la limpieza de Temporales
    (t / "sub" / "cambia.txt").write_text("v2 local")
    r = backup.restore_backup(s, bid)
    assert r.verified, r.error
    assert not (t / "borrado.pdf").exists()           # restaurar no toca el origen
    back = backup.return_to_origin(s, bid, r.data["destino"])
    states = {x["ruta"]: x["estado"] for x in back.data["archivos"]}
    assert states == {"borrado.pdf": "devuelto", "sub\\cambia.txt": "conflicto"}
    assert (t / "borrado.pdf").read_bytes() == b"%PDF original"
    assert (t / "sub" / "cambia.txt").read_text() == "v2 local" and not back.verified
    again = backup.return_to_origin(s, bid, r.data["destino"], overwrite=True)
    states = {x["ruta"]: x["estado"] for x in again.data["archivos"]}
    assert states == {"borrado.pdf": "ya estaba", "sub\\cambia.txt": "sobrescrito"} and again.verified
    assert (t / "sub" / "cambia.txt").read_text() == "v1"
    assert Path(r.data["destino"], "borrado.pdf").exists()   # la copia de Restaurados sigue ahí


def test_return_to_origin_rejects_outside_restaurados(s):
    op = backup.return_to_origin(s, "AMartinez_20260101-000000", str(root(s) / "Temporales"))
    assert op.error and "Restaurados" in op.error

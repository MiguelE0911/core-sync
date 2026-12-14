"""Genera capturas ILUSTRATIVAS de la interfaz para el manual (docs/capturas/).

Ejecuta las operaciones reales de CoreSync contra ESTE equipo mediante el
backend de pruebas (PowerShell local), con datos de demostración. No
sustituyen a las capturas de la evaluación, que deben tomarse contra BOSGAME.
Uso:
    .venv\\Scripts\\python tools\\capturas.py
"""
from __future__ import annotations

import os
import shutil
import socket
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
DEMO = Path(r"C:\Users\Public\CoreSyncDemo")   # sin el nombre del usuario en las rutas visibles
OUT = ROOT / "docs" / "capturas"
os.environ["CORESYNC_HOME"] = str(DEMO / "appdata")

from PySide6.QtCore import Qt, QThreadPool  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QTabWidget  # noqa: E402

from app.config import AppConfig, ConnectionConfig, LabConfig, StudentConfig  # noqa: E402
from app.session import RemoteIdentity, Session  # noqa: E402
from ops import workspace  # noqa: E402
from tests.conftest import LocalPSBackend  # noqa: E402
from ui.files_page import BackupTab, ExplorerTab, FilesPage  # noqa: E402
from ui.history_page import HistoryPage  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402
from ui.monitor_page import CpuRamTab  # noqa: E402
from ui.network_page import NetworkPage, PortLabTab, PortsTab  # noqa: E402
from ui import dialogs, toast  # noqa: E402
from ui.theme import QSS, apply_theme  # noqa: E402
from ui.widgets import ConnectedSection  # noqa: E402


class SlowLocal(LocalPSBackend):
    """Copia por bloques con pausas para que el panel de transferencia muestre mediciones reales."""

    def _copy(self, src, dst, progress):
        data = Path(src).read_bytes()
        step = max(1, len(data) // 30)
        with open(dst, "wb") as f:
            for i in range(0, len(data), step):
                f.write(data[i:i + step])
                time.sleep(0.04)
                if progress:
                    progress(min(i + step, len(data)), len(data))

    def upload(self, local_path, remote_path, progress=None):
        self._copy(local_path, remote_path, progress)

    def download(self, remote_path, local_path, progress=None):
        self._copy(remote_path, local_path, progress)


def main() -> None:
    # Uso: python tools/capturas.py            → docs/capturas (tema claro)
    #      python tools/capturas.py --oscuro D → capturas del tema oscuro en la carpeta D (revisión)
    #      python tools/capturas.py --salida D  → tema claro en la carpeta D (revisión)
    global OUT
    dark = "--oscuro" in sys.argv
    if dark:
        OUT = Path(sys.argv[sys.argv.index("--oscuro") + 1])
    elif "--salida" in sys.argv:
        OUT = Path(sys.argv[sys.argv.index("--salida") + 1])
    shutil.rmtree(DEMO, ignore_errors=True)
    OUT.mkdir(parents=True, exist_ok=True)
    listener = socket.socket(); listener.bind(("127.0.0.1", 8005)); listener.listen()

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    apply_theme(app, "oscuro" if dark else "claro")
    # Sin diálogos modales durante las capturas: toda pregunta se responde «sí».
    dialogs.confirm = lambda *a, **k: True
    dialogs.info = dialogs.warn = dialogs.error = lambda *a, **k: None
    dialogs.timeout_retry = lambda *a, **k: False
    cfg = AppConfig(connection=ConnectionConfig(address="127.0.0.1", username="laboratorio"),
                    lab=LabConfig(base_path=str(DEMO / "Laboratorio"), tcp_range_start=8000, tcp_range_end=8010,
                                  practice_port=8005, practice_service="", services_to_query=["sshd", "Winmgmt", "Spooler"],
                                  tcp_timeout_s=0.5, ping_count=4),
                    student=StudentConfig(full_name="Estudiante Demo", group="1A", student_id="EDemo"),
                    local_dir=str(DEMO / "local"))
    s = Session(cfg)
    s.backend = SlowLocal()
    s.remote = RemoteIdentity("BOSGAME", "BOSGAME\\laboratorio", True, "Microsoft Windows 11 Pro", "5.1.26100")
    workspace.prepare_workspace(s)
    workspace.write_identification(s)

    w = MainWindow(s); w.resize(1360, 860)
    w.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen); w.show()
    s.connection_changed.emit(True)

    def settle(section: ConnectedSection | None = None) -> None:
        for _ in range(3000):
            app.processEvents(); QThreadPool.globalInstance().waitForDone(20); app.processEvents()
            if (section is None or not section._busy) and QThreadPool.globalInstance().activeThreadCount() == 0:
                break
        app.processEvents()

    def shot(row: int, name: str, tab: int | None = None, page_type=None) -> None:
        w.nav.setCurrentRow(row)
        if tab is not None:
            w.findChild(page_type).findChild(QTabWidget).setCurrentIndex(tab)
        toast.clear_all()  # las capturas de documentación, sin avisos flotantes
        t_end = time.monotonic() + 0.35  # deja terminar el fundido entre secciones
        while time.monotonic() < t_end:
            app.processEvents()
        w.grab().save(str(OUT / f"{name}.png"))
        print("captura", name)

    # Panel
    w.stack.widget(0).refresh_resources(); settle()
    shot(0, "01_panel")
    # Conexión
    shot(1, "02_conexion")
    # Monitoreo: CPU y RAM
    cpu = w.findChild(CpuRamTab)
    cpu.measure_cpu(); settle(cpu); cpu.btn_ram.click(); settle(cpu)
    shot(2, "03_monitoreo_cpu_ram", 1, type(w.stack.widget(2)))
    # Red: puertos y puerto de práctica
    ports = w.findChild(PortsTab)
    ports.local_buttons[0].click(); settle(ports)
    shot(3, "04_puertos", 2, NetworkPage)
    lab = w.findChild(PortLabTab)
    lab.btn_initial.click(); settle(lab)
    lab.btn_explore.click(); settle(lab)
    lab.option.setCurrentIndex(0); lab.btn_preview.click(); lab.btn_exec.click(); settle(lab)
    shot(3, "05_puerto_practica", 4, NetworkPage)
    # Archivos
    ex = w.findChild(ExplorerTab)
    ex.rel = "Archivos"
    sample = DEMO / "informe de laboratorio.pdf"
    sample.write_bytes(os.urandom(3_000_000))
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (str(sample), ""))
    ex.upload(); settle(ex); settle(ex)
    shot(4, "06_archivos_transferencia", 0, FilesPage)
    bk = w.findChild(BackupTab)
    bk.folder.setCurrentIndex(1); bk.create(); settle(bk); settle(bk)
    bk.backups.selectRow(0); bk.restore(); settle(bk)
    shot(4, "07_respaldo_restauracion", 1, FilesPage)
    # Historial
    hist = w.findChild(HistoryPage)
    hist.report(); settle(hist)
    shot(5, "08_historial", None)
    shot(6, "09_acerca_de", None)

    listener.close()
    w.close()
    shutil.rmtree(DEMO, ignore_errors=True)
    print(f"Capturas en {OUT}")


if __name__ == "__main__":
    main()

"""Construye el ejecutable de Windows de forma reproducible.

Pasos: pruebas → icono → información de versión → PyInstaller (un solo .exe)
→ autoprueba del ejecutable empaquetado → nombre con versión + SHA-256.

Uso (desde la raíz del repositorio):
    .venv\\Scripts\\python tools\\build.py            # completo
    .venv\\Scripts\\python tools\\build.py --sin-pruebas
Resultado: dist\\CoreSync-<versión>-win64.exe y su .sha256.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import APP_AUTHOR, APP_NAME, APP_TAGLINE, APP_VERSION  # noqa: E402

PY = sys.executable


def step(title: str) -> None:
    print(f"\n== {title} ==", flush=True)


def run(*args: str, env: dict | None = None) -> None:
    subprocess.run(args, cwd=ROOT, check=True, env=env)


def version_info() -> Path:
    nums = [int(x) for x in APP_VERSION.split(".")] + [0] * (4 - len(APP_VERSION.split(".")))
    tup = tuple(nums[:4])
    text = f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={tup}, prodvers={tup}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1,
                    subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040A04B0', [
      StringStruct('CompanyName', {APP_AUTHOR!r}),
      StringStruct('FileDescription', {f'{APP_NAME} · {APP_TAGLINE}'!r}),
      StringStruct('FileVersion', {APP_VERSION!r}),
      StringStruct('InternalName', 'CoreSync'),
      StringStruct('LegalCopyright', {f'© {APP_AUTHOR}'!r}),
      StringStruct('OriginalFilename', 'CoreSync.exe'),
      StringStruct('ProductName', {APP_NAME!r}),
      StringStruct('ProductVersion', {APP_VERSION!r})])]),
    VarFileInfo([VarStruct('Translation', [0x040A, 1200])])
  ]
)
"""
    out = ROOT / "build" / "version_info.txt"
    out.parent.mkdir(exist_ok=True)
    out.write_text(text, encoding="utf-8")
    return out


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest().upper()


def main() -> int:
    if "--sin-pruebas" not in sys.argv:
        step("Pruebas")
        run(PY, "-m", "pytest", "-q")

    step("Icono")
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    run(PY, str(ROOT / "tools" / "make_icon.py"), env=env)

    step("Información de versión")
    print(version_info())

    step("PyInstaller")
    shutil.rmtree(ROOT / "dist", ignore_errors=True)
    run(PY, "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", str(ROOT / "dist"),
        "--workpath", str(ROOT / "build" / "pyinstaller"), str(ROOT / "packaging" / "coresync.spec"))
    exe = ROOT / "dist" / "CoreSync.exe"

    step("Autoprueba del ejecutable")
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "smoke.json"
        env = dict(os.environ, CORESYNC_HOME=str(Path(tmp) / "home"))
        code = subprocess.run([str(exe), "--smoke-test", str(report)], env=env, timeout=180).returncode
        data = json.loads(report.read_text(encoding="utf-8")) if report.exists() else {"ok": False, "error": "sin informe"}
    print(json.dumps({k: v for k, v in data.items() if k != "resources"}, ensure_ascii=False, indent=2))
    if code != 0 or not data.get("ok") or not data.get("frozen"):
        print("La autoprueba del ejecutable FALLÓ.", file=sys.stderr)
        return 1

    step("Artefacto final")
    final = exe.with_name(f"CoreSync-{APP_VERSION}-win64.exe")
    exe.replace(final)
    digest = sha256(final)
    final.with_suffix(".exe.sha256").write_text(f"{digest}  {final.name}\n", encoding="ascii")
    print(f"{final}\n{final.stat().st_size / 2**20:.1f} MiB\nSHA-256 {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

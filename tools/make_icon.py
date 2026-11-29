"""Genera resources/app.ico (16-256 px) a partir de resources/icon.svg.

Cada tamaño se renderiza con Qt (antialiasing) y se guarda como entrada PNG del
ICO, formato que Windows admite desde Vista. Uso:
    .venv\\Scripts\\python tools\\make_icon.py
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ROOT = Path(__file__).resolve().parent.parent
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def render_png(renderer: QSvgRenderer, size: int) -> bytes:
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(p)
    p.end()
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(data)


def build_ico(svg: Path, out: Path) -> Path:
    renderer = QSvgRenderer(str(svg))
    if not renderer.isValid():
        raise SystemExit(f"SVG no válido: {svg}")
    images = [(s, render_png(renderer, s)) for s in SIZES]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, blobs = b"", b""
    for size, png in images:
        dim = 0 if size >= 256 else size  # 0 significa 256 en el formato ICO
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png), offset + len(blobs))
        blobs += png
    out.write_bytes(header + entries + blobs)
    return out


if __name__ == "__main__":
    app = QGuiApplication(sys.argv)
    path = build_ico(ROOT / "resources" / "icon.svg", ROOT / "resources" / "app.ico")
    print(f"{path} ({path.stat().st_size} bytes, tamaños {', '.join(map(str, SIZES))})")

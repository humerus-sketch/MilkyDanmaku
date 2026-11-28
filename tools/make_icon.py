"""生成应用图标 assets/icon.png 与 assets/icon.ico（角色立绘 → 圆角方形图标）。

素材：assets/mascot.jpg（作者「小禾苗」的角色立绘）
用法：
    python tools/make_icon.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt  # noqa: E402
from PySide6.QtGui import (  # noqa: E402
    QGuiApplication,
    QImage,
    QPainter,
    QPainterPath,
    QPixmap,
)

SOURCE = ROOT / "assets" / "mascot.jpg"
# 立绘中头部区域的方形裁切（x, y, 边长）
CROP = (110, 10, 560)
CORNER = 0.19  # 圆角半径比例


def to_png(pixmap: QPixmap) -> bytes:
    image = pixmap.toImage().convertToFormat(QImage.Format_ARGB32)
    array = QByteArray()
    buffer = QBuffer(array)
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, "PNG")
    buffer.close()
    return bytes(array.data())


def square_icon(size: int) -> QPixmap:
    source = QImage(str(SOURCE))
    if source.isNull():
        raise SystemExit(f"找不到素材图：{SOURCE}")
    x, y, side = CROP
    crop = source.copy(x, y, min(side, source.width() - x), min(side, source.height() - y))
    scaled = QPixmap.fromImage(
        crop.scaled(size, size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    )

    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(0, 0, size, size), size * CORNER, size * CORNER)
    painter.setClipPath(clip)
    painter.drawPixmap(0, 0, scaled)
    painter.end()
    return pixmap


def write_ico(path: Path, sizes: list[int]) -> None:
    """手写 ICO 容器（内嵌 PNG 数据），避免依赖 Pillow。"""
    images = [(size, to_png(square_icon(size))) for size in sizes]
    header = bytearray()
    header += (0).to_bytes(2, "little")  # reserved
    header += (1).to_bytes(2, "little")  # type: icon
    header += len(images).to_bytes(2, "little")

    offset = 6 + 16 * len(images)
    entries = bytearray()
    payload = bytearray()
    for size, data in images:
        entries += bytes([0 if size >= 256 else size, 0 if size >= 256 else size, 0, 0])
        entries += (1).to_bytes(2, "little")  # color planes
        entries += (32).to_bytes(2, "little")  # bits per pixel
        entries += len(data).to_bytes(4, "little")
        entries += offset.to_bytes(4, "little")
        offset += len(data)
        payload += data

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(header + entries + payload))


def main() -> int:
    _app = QGuiApplication(sys.argv)  # noqa: F841
    png = ROOT / "assets" / "icon.png"
    square_icon(512).save(str(png))
    print("已生成图标:", png)

    ico = ROOT / "assets" / "icon.ico"
    write_ico(ico, [16, 24, 32, 48, 64, 128, 256])
    print("已生成图标:", ico)
    return 0


if __name__ == "__main__":
    sys.exit(main())

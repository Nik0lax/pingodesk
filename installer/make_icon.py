"""Gera installer/pingodesk.ico a partir da logo oficial (assets/brand/pingodesk.png)."""
import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QGuiApplication, QImage

ROOT = Path(__file__).resolve().parent.parent
LOGO = ROOT / "assets" / "brand" / "pingodesk.png"
SIZES = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]


def render(logo: QImage, size: int) -> QImage:
    """Reduz em etapas (no máximo pela metade por vez) para os tamanhos pequenos
    não perderem o brilho do ponto e a borda do vidro."""
    image = logo
    while image.width() > size * 2:
        image = image.scaled(image.width() // 2, image.height() // 2,
                             Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    return image.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation)


def png_bytes(img: QImage) -> bytes:
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(data)


def main(out: Path) -> None:
    QGuiApplication(sys.argv[:1])
    logo = QImage(str(LOGO)).convertToFormat(QImage.Format.Format_ARGB32)
    if logo.isNull():
        sys.exit(f"Logo não encontrada: {LOGO}")
    images = [png_bytes(render(logo, size)) for size in SIZES]
    # Formato ICO com imagens PNG (suportado desde o Windows Vista).
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, blobs = b"", b""
    for size, blob in zip(SIZES, images):
        dim = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(blob), offset)
        offset += len(blob)
        blobs += blob
    out.write_bytes(header + entries + blobs)
    print(f"ícone gerado: {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("pingodesk.ico"))

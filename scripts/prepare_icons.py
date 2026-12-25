#!/usr/bin/env python3
"""Genera los iconos derivados de KMZForge a partir de ``assets/icon.png``.

Salidas (en la misma carpeta que la imagen fuente, por defecto ``assets/``):

* ``icon.ico``     — multiresolución (16, 32, 48, 64, 128 y 256 px) para Windows.
* ``icon_512.png`` — 512x512 optimizado para Flatpak y la interfaz de Linux.

Uso::

    python scripts/prepare_icons.py
    python scripts/prepare_icons.py --remove-white-bg
    python scripts/prepare_icons.py --source assets/icon.png --remove-white-bg --tolerance 25

La opción ``--remove-white-bg`` convierte el fondo blanco sólido en transparente
mediante un relleno por inundación desde los bordes (no afecta zonas blancas
internas del dibujo, como el pelaje del gato). No es necesaria si el PNG ya
tiene transparencia.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ICO_SIZES = (16, 32, 48, 64, 128, 256)
FLATPAK_SIZE = 512
SENTINEL = (255, 0, 255)


def _is_near_white(pixel: tuple[int, int, int], tolerance: int) -> bool:
    return all(channel >= 255 - tolerance for channel in pixel[:3])


def remove_white_background(image: Image.Image, tolerance: int = 30) -> Image.Image:
    """Vuelve transparente el fondo blanco conectado con los bordes de la imagen."""
    rgba = image.convert("RGBA")
    rgb = rgba.convert("RGB")
    width, height = rgb.size

    # 1) Relleno por inundación con un color centinela desde cada píxel del borde
    #    que sea blanco (o casi blanco). ImageDraw.floodfill es rápido (C).
    seeds: list[tuple[int, int]] = []
    for x in range(width):
        seeds.append((x, 0))
        seeds.append((x, height - 1))
    for y in range(height):
        seeds.append((0, y))
        seeds.append((width - 1, y))

    stepped = max(1, min(width, height) // 512)  # muestrear bordes en imágenes grandes
    for sx, sy in seeds[::stepped]:
        if _is_near_white(rgb.getpixel((sx, sy)), tolerance):
            ImageDraw.floodfill(rgb, (sx, sy), SENTINEL, thresh=tolerance)

    # 2) Construir el canal alfa: los píxeles centinela pasan a transparentes
    result = rgba.copy()
    src_pixels = rgb.load()
    dst_pixels = result.load()
    for y in range(height):
        for x in range(width):
            if src_pixels[x, y] == SENTINEL:
                dst_pixels[x, y] = (0, 0, 0, 0)
    return result


def _square(image: Image.Image) -> Image.Image:
    """Centra la imagen en un lienzo cuadrado manteniendo proporción."""
    if image.width == image.height:
        return image
    side = max(image.width, image.height)
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    offset = ((side - image.width) // 2, (side - image.height) // 2)
    canvas.paste(image, offset, image if image.mode == "RGBA" else None)
    return canvas


def prepare_icons(source: Path, remove_white: bool = False, tolerance: int = 30) -> list[Path]:
    """Crea ``icon.ico`` e ``icon_512.png`` junto a ``source``. Devuelve las rutas creadas."""
    if not source.is_file():
        raise FileNotFoundError(f"No se encontró la imagen fuente: {source}")

    out_dir = source.parent
    outputs: list[Path] = []

    with Image.open(source) as raw:
        raw.load()
        image = raw.convert("RGBA")

    if remove_white:
        image = remove_white_background(image, tolerance=tolerance)

    image = _square(image)

    # ICO multiresolución (Windows)
    ico_path = out_dir / "icon.ico"
    image.save(ico_path, format="ICO", sizes=[(s, s) for s in ICO_SIZES])
    outputs.append(ico_path)

    # PNG 512x512 optimizado (Flatpak / Linux)
    png_path = out_dir / "icon_512.png"
    sized = image.resize((FLATPAK_SIZE, FLATPAK_SIZE), Image.LANCZOS)
    sized.save(png_path, format="PNG", optimize=True)
    outputs.append(png_path)

    return outputs


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Genera icon.ico e icon_512.png para KMZForge.")
    parser.add_argument(
        "--source",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "assets" / "icon.png",
        help="PNG de origen (por defecto: assets/icon.png)",
    )
    parser.add_argument(
        "--remove-white-bg",
        action="store_true",
        help="Convierte el fondo blanco sólido en transparente antes de generar los iconos.",
    )
    parser.add_argument(
        "--tolerance",
        type=int,
        default=30,
        help="Tolerancia (0-254) para considerar un píxel 'blanco' al quitar el fondo. Por defecto 30.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        outputs = prepare_icons(args.source, remove_white=args.remove_white_bg, tolerance=args.tolerance)
    except Exception as exc:  # pragma: no cover - mensaje amigable
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    for path in outputs:
        size_kb = path.stat().st_size / 1024
        print(f"Generado: {path} ({size_kb:.1f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

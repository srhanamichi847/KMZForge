"""Localización de recursos empaquetados (iconos de la app y pines precargados).

Busca en, por orden:
1. ``sys._MEIPASS/assets`` — ejecutable PyInstaller (--onefile).
2. ``<carpeta del ejecutable>/assets`` — ejecutable portable.
3. ``<raíz del proyecto>/assets`` — ejecución en desarrollo.
4. ``/app/share/KMZForge/assets`` — instalación Flatpak.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

from .paths import APP_ID

_FLATPAK_ASSETS = Path("/app/share/KMZForge/assets")
_FLATPAK_ICON_DIR = Path("/app/share/icons/hicolor/512x512/apps")


def assets_dir() -> Optional[Path]:
    """Devuelve la carpeta ``assets`` disponible o ``None`` si no se encuentra."""
    candidates: list[Path] = []

    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "assets")

    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "assets")

    candidates.append(Path(__file__).resolve().parent.parent / "assets")
    candidates.append(_FLATPAK_ASSETS)

    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return None


def asset_path(name: str) -> Optional[Path]:
    """Busca un archivo dentro de ``assets`` (por ejemplo ``icon.ico``)."""
    base = assets_dir()
    if base is None:
        return None
    candidate = base / name
    return candidate if candidate.is_file() else None


def app_icon_path(prefer_ico: Optional[bool] = None) -> Optional[Path]:
    """Ruta del icono de la aplicación (``.ico`` en Windows, PNG en el resto)."""
    if prefer_ico is None:
        prefer_ico = os.name == "nt"
    if prefer_ico:
        ico = asset_path("icon.ico")
        if ico is not None:
            return ico
    for name in ("icon_512.png", "icon.png"):
        png = asset_path(name)
        if png is not None:
            return png
    # En Flatpak puede no estar la carpeta assets pero sí el icono instalado
    flatpak_icon = _FLATPAK_ICON_DIR / f"{APP_ID}.png"
    if flatpak_icon.is_file():
        return flatpak_icon
    if not prefer_ico:
        ico = asset_path("icon.ico")
        if ico is not None:
            return ico
    return None


def bundled_pins_dir() -> Optional[Path]:
    """Carpeta con los pines PNG precargados que se incluyen con la aplicación."""
    base = assets_dir()
    if base is None:
        return None
    pins = base / "pins"
    return pins if pins.is_dir() else None

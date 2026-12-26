"""Rutas persistentes de KMZForge (datos e íconos).

Reglas importantes:
- Nunca se escribe dentro de ``sys._MEIPASS`` (carpeta temporal de PyInstaller).
- En Flatpak se usa ``$XDG_DATA_HOME/KMZForge`` (``~/.var/app/<appid>/data/KMZForge``),
  porque ``/app`` es de solo lectura.
- En modo congelado (.exe) se intenta usar ``<carpeta del .exe>/data``; si no es
  escribible (p. ej. instalado en Program Files), se usa ``%APPDATA%/KMZForge/data``.
- En modo desarrollo se usa ``<raíz del proyecto>/data``.
- Se puede forzar una ruta con la variable de entorno ``KMZFORGE_DATA_DIR``
  (``UBICACIONES_DATA_DIR`` se acepta como alias heredado).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "KMZForge"
APP_ID = "io.github.srhanamichi847.KMZForge"
APP_VERSION = "1.0.1"


def _appdata_dir() -> Path:
    if os.name == "nt":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = str(Path.home() / "Library" / "Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / APP_NAME


def _is_writable_dir(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def data_dir() -> Path:
    """Devuelve la carpeta persistente de datos (y la crea si no existe)."""
    override = os.environ.get("KMZFORGE_DATA_DIR") or os.environ.get("UBICACIONES_DATA_DIR")
    if override:
        path = Path(override).expanduser()
        path.mkdir(parents=True, exist_ok=True)
        return path

    # Flatpak: /app es de solo lectura; los datos van a ~/.var/app/<appid>/data
    if os.environ.get("FLATPAK_ID"):
        xdg = os.environ.get("XDG_DATA_HOME")
        if xdg:
            base = Path(xdg)
        else:
            base = Path.home() / ".var" / "app" / os.environ["FLATPAK_ID"] / "data"
        path = base / APP_NAME
        path.mkdir(parents=True, exist_ok=True)
        return path

    if getattr(sys, "frozen", False):
        # Junto al ejecutable si se puede escribir; si no, %APPDATA%.
        portable = Path(sys.executable).resolve().parent / "data"
        if _is_writable_dir(portable):
            return portable
        fallback = _appdata_dir() / "data"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback

    path = Path(__file__).resolve().parent.parent / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def icons_dir() -> Path:
    """Carpeta donde se guardan los PNG de la biblioteca de íconos."""
    path = data_dir() / "icons"
    path.mkdir(parents=True, exist_ok=True)
    return path


def icons_config_path() -> Path:
    """Archivo JSON con la configuración de la biblioteca de íconos."""
    return data_dir() / "icons.json"

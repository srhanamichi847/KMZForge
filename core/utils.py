"""Utilidades compartidas por el núcleo."""
from __future__ import annotations

import re
import unicodedata


class ConversionCancelled(Exception):
    """Se lanza cuando el usuario cancela una conversión en curso."""


_ILLEGAL_XLSX_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_ILLEGAL_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def is_missing(value) -> bool:
    """True si el valor es None, NaN/NaT o una cadena vacía/solo espacios."""
    if value is None:
        return True
    try:
        if value != value:  # NaN y NaT no son iguales a sí mismos
            return True
    except Exception:
        pass
    if isinstance(value, str) and not value.strip():
        return True
    return False


def sanitize_text(value) -> str:
    """Convierte un valor a texto seguro para Excel/KML (sin caracteres de control)."""
    if is_missing(value):
        return ""
    text = _ILLEGAL_XLSX_CHARS.sub("", str(value))
    return text.strip()


def safe_filename(name: str, fallback: str = "icono") -> str:
    """Devuelve un nombre de archivo seguro (sin rutas ni caracteres prohibidos)."""
    base = str(name or "").replace("\\", "/")
    base = base.rsplit("/", 1)[-1]
    base = _ILLEGAL_FILENAME_CHARS.sub("_", base).strip(" .")
    return base or fallback


def strip_accents(text: str) -> str:
    """Elimina tildes/diacríticos de un texto."""
    normalized = unicodedata.normalize("NFKD", str(text or ""))
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def normalize_key(text) -> str:
    """Clave de comparación: minúsculas, sin tildes, sin espacios ni extensión .png."""
    if text is None:
        return ""
    s = strip_accents(str(text)).strip().casefold()
    if s.endswith(".png"):
        s = s[:-4]
    return "".join(s.split())

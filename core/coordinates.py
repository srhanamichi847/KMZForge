"""Conversión de coordenadas: Grados Decimales (DD), DMS y UTM.

- DD  <-> DMS: implementación propia (sin dependencias).
- DD <-> UTM : ``pyproj`` (EPSG:4326 -> EPSG:326xx / 327xx).
"""
from __future__ import annotations

import math
import re
import unicodedata
from functools import lru_cache

_NUM = r"\d+(?:[.,]\d+)?"
_PLAIN_RE = re.compile(r"^\s*[+-]?\d+(?:[.,]\d+)?\s*$")

# Acepta formatos como:
#   6°15'06.5"N   6 15 6.5 N   6°15.5'   6.2518   -75°33'48.9"W
_DMS_RE = re.compile(
    rf"""
    ^\s*
    (?P<sign>[+-])?\s*
    (?P<deg>{_NUM})\s*(?:°|º|d|D)?\s*
    (?:(?P<min>{_NUM})\s*(?:'|′|’|´|m|M)?\s*)?
    (?:(?P<sec>{_NUM})\s*(?:"|″|”|''|s|S)?\s*)?
    (?P<hemi>[NSEWnsew])?\s*$
    """,
    re.VERBOSE,
)


def pyproj_available() -> bool:
    """Indica si ``pyproj`` está instalado."""
    import importlib.util

    try:
        return importlib.util.find_spec("pyproj") is not None
    except Exception:
        return False


def _require_transformer():
    try:
        from pyproj import Transformer
    except Exception as exc:  # pragma: no cover - depende del entorno
        raise RuntimeError(
            "pyproj no está instalado. Ejecuta: pip install -r requirements.txt"
        ) from exc
    return Transformer


def _to_float(token: str) -> float:
    return float(str(token).strip().replace(",", "."))


def parse_coordinate(value) -> float:
    """Convierte un valor (numérico o texto DD/DMS) a grados decimales.

    Lanza ``ValueError`` si el valor está vacío o no se puede interpretar.
    """
    if isinstance(value, bool):
        raise ValueError("valor booleano no válido como coordenada")
    if isinstance(value, (int, float)):
        result = float(value)
        if math.isnan(result) or math.isinf(result):
            raise ValueError("valor vacío o no finito")
        return result

    text = "" if value is None else str(value).strip()
    if not text:
        raise ValueError("valor vacío")

    # Números negativos con signo menos tipográfico
    text = text.replace("−", "-").replace("–", "-").replace("\u00a0", " ")
    text = unicodedata.normalize("NFC", text).strip()

    if _PLAIN_RE.match(text):
        return float(text.replace(",", "."))

    match = _DMS_RE.match(text)
    if not match:
        raise ValueError(f"formato de coordenada no reconocido: '{text}'")

    degrees = _to_float(match.group("deg"))
    minutes = _to_float(match.group("min")) if match.group("min") else 0.0
    seconds = _to_float(match.group("sec")) if match.group("sec") else 0.0
    if minutes >= 60 or seconds >= 60:
        raise ValueError(f"minutos/segundos fuera de rango en '{text}'")

    magnitude = degrees + minutes / 60.0 + seconds / 3600.0
    sign = match.group("sign")
    hemi = (match.group("hemi") or "").upper()
    negative = sign == "-" or hemi in ("S", "W")
    return -magnitude if negative else magnitude


def decimal_to_dms(value: float, is_latitude: bool) -> str:
    """Convierte grados decimales a texto DMS tipo ``6°15'06.5"N``."""
    number = float(value)
    if math.isnan(number) or math.isinf(number):
        raise ValueError("coordenada no finita")

    abs_value = abs(number)
    degrees = int(abs_value)
    remainder = (abs_value - degrees) * 60.0
    minutes = int(remainder)
    seconds = round((remainder - minutes) * 60.0, 1)

    if seconds >= 60.0:
        seconds -= 60.0
        minutes += 1
    if minutes >= 60:
        minutes -= 60
        degrees += 1

    if is_latitude:
        hemi = "N" if number >= 0 else "S"
    else:
        hemi = "E" if number >= 0 else "W"
    return f"{degrees}°{minutes:02d}'{seconds:04.1f}\"{hemi}"


def utm_zone_for(longitude: float) -> int:
    """Calcula la zona UTM (1-60) para una longitud dada."""
    zone = int((float(longitude) + 180.0) // 6.0) + 1
    return min(max(zone, 1), 60)


@lru_cache(maxsize=64)
def _transformer_to_utm(epsg: int):
    return _require_transformer().from_crs("EPSG:4326", f"EPSG:{epsg}", always_xy=True)


@lru_cache(maxsize=64)
def _transformer_from_utm(epsg: int):
    return _require_transformer().from_crs(f"EPSG:{epsg}", "EPSG:4326", always_xy=True)


def decimal_to_utm(latitude: float, longitude: float) -> tuple[int, str, float, float]:
    """Convierte lat/lon (DD) a ``(zona, hemisferio, este, norte)``."""
    zone = utm_zone_for(longitude)
    hemisphere = "N" if float(latitude) >= 0 else "S"
    epsg = (32600 if hemisphere == "N" else 32700) + zone
    easting, northing = _transformer_to_utm(epsg).transform(float(longitude), float(latitude))
    if any(math.isnan(v) or math.isinf(v) for v in (easting, northing)):
        raise ValueError("no se pudo convertir la coordenada a UTM")
    return zone, hemisphere, float(easting), float(northing)


def utm_to_decimal(zone, hemisphere: str, easting, northing) -> tuple[float, float]:
    """Convierte UTM a ``(latitud, longitud)`` en grados decimales."""
    zone_int = int(float(str(zone).strip()))
    hemi = str(hemisphere or "").strip().upper()[:1]
    if not 1 <= zone_int <= 60:
        raise ValueError(f"zona UTM inválida: {zone}")
    if hemi not in ("N", "S"):
        raise ValueError(f"hemisferio UTM inválido: '{hemisphere}' (usa N o S)")
    epsg = (32600 if hemi == "N" else 32700) + zone_int
    lon, lat = _transformer_from_utm(epsg).transform(float(easting), float(northing))
    if any(math.isnan(v) or math.isinf(v) for v in (lat, lon)):
        raise ValueError("no se pudo convertir la coordenada UTM")
    return float(lat), float(lon)

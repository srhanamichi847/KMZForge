"""Exportadores alternativos de ubicaciones (CSV, TSV, GeoJSON, GPX, KML y HTML).

Se invocan desde ``core.kmz_to_excel.convert_kmz_to_excel`` según la extensión
del archivo de salida. No dependen de openpyxl: los formatos de texto plano se
escriben con pandas y la biblioteca estándar.
"""
from __future__ import annotations

import html
import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd

# Etiqueta visible -> (identificador interno, extensión por defecto)
EXPORT_OPTIONS: dict[str, tuple[str, str]] = {
    "Excel (.xlsx)": ("xlsx", ".xlsx"),
    "CSV (.csv)": ("csv", ".csv"),
    "TSV (.tsv)": ("tsv", ".tsv"),
    "GeoJSON (.geojson)": ("geojson", ".geojson"),
    "GPX para GPS (.gpx)": ("gpx", ".gpx"),
    "KML de Google Earth (.kml)": ("kml", ".kml"),
    "Tabla HTML (.html)": ("html", ".html"),
}

SUPPORTED_EXPORTS: tuple[str, ...] = tuple(fmt for fmt, _ in EXPORT_OPTIONS.values())

# Filtros para los diálogos nativos de archivo
EXPORT_FILETYPES: dict[str, list[tuple[str, str]]] = {
    "xlsx": [("Excel", "*.xlsx"), ("Todos los archivos", "*.*")],
    "csv": [("CSV", "*.csv"), ("Todos los archivos", "*.*")],
    "tsv": [("TSV", "*.tsv"), ("Todos los archivos", "*.*")],
    "geojson": [("GeoJSON", "*.geojson"), ("JSON", "*.json"), ("Todos los archivos", "*.*")],
    "gpx": [("GPX", "*.gpx"), ("Todos los archivos", "*.*")],
    "kml": [("KML", "*.kml"), ("Todos los archivos", "*.*")],
    "html": [("HTML", "*.html"), ("Todos los archivos", "*.*")],
}

# Sufijos aceptados por formato al guardar
ACCEPTED_SUFFIXES: dict[str, tuple[str, ...]] = {
    "xlsx": (".xlsx", ".xlsm"),
    "csv": (".csv",),
    "tsv": (".tsv",),
    "geojson": (".geojson", ".json"),
    "gpx": (".gpx",),
    "kml": (".kml",),
    "html": (".html", ".htm"),
}


def resolve_export_format(output_path: str | Path) -> str:
    """Deduce el formato de exportación a partir de la extensión del archivo."""
    suffix = Path(output_path).suffix.lower()
    if suffix in ("", ".xlsx", ".xlsm", ".xls"):
        return "xlsx"
    if suffix in (".geojson", ".json"):
        return "geojson"
    candidate = suffix.lstrip(".")
    if candidate in SUPPORTED_EXPORTS:
        return candidate
    raise ValueError(
        f"Formato de salida no soportado: '{suffix or '(sin extensión)'}'. "
        f"Usa alguna de estas extensiones: {', '.join('.' + s for s in SUPPORTED_EXPORTS)}"
    )


# --------------------------------------------------------------------------- #
#  Texto delimitado
# --------------------------------------------------------------------------- #
def write_delimited(output_path: Path, df: pd.DataFrame, delimiter: str = ",") -> None:
    """Escribe el DataFrame en CSV/TSV con BOM UTF-8 (compatible con Excel)."""
    df.to_csv(output_path, index=False, sep=delimiter, encoding="utf-8-sig")


# --------------------------------------------------------------------------- #
#  GeoJSON
# --------------------------------------------------------------------------- #
def write_geojson(output_path: Path, records, name: str = "") -> None:
    """Escribe un FeatureCollection con un Point por ubicación."""
    features = []
    for rec in records:
        properties = {"nombre": rec.nombre}
        if rec.icono:
            properties["icono"] = rec.icono
        if getattr(rec, "icon_scale", 1.0) not in (None, 1.0):
            properties["escala_icono"] = rec.icon_scale
        features.append(
            {
                "type": "Feature",
                "properties": properties,
                "geometry": {
                    "type": "Point",
                    "coordinates": [float(rec.lon), float(rec.lat)],
                },
            }
        )
    payload = {
        "type": "FeatureCollection",
        "name": name or output_path.stem,
        "features": features,
    }
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


# --------------------------------------------------------------------------- #
#  GPX
# --------------------------------------------------------------------------- #
def write_gpx(output_path: Path, records, name: str = "") -> None:
    """Escribe waypoints en GPX 1.1 (compatible con GPS, OsmAnd, Garmin, etc.)."""
    ns = "http://www.topografix.com/GPX/1/1"
    ET.register_namespace("", ns)

    def q(tag: str) -> str:
        return f"{{{ns}}}{tag}"

    gpx = ET.Element(q("gpx"), {"version": "1.1", "creator": "KMZForge"})
    title = name or output_path.stem
    if title:
        metadata = ET.SubElement(gpx, q("metadata"))
        ET.SubElement(metadata, q("name")).text = title

    for rec in records:
        wpt = ET.SubElement(
            gpx,
            q("wpt"),
            {"lat": f"{float(rec.lat):.8f}", "lon": f"{float(rec.lon):.8f}"},
        )
        ET.SubElement(wpt, q("name")).text = rec.nombre
        if rec.icono:
            ET.SubElement(wpt, q("desc")).text = f"Ícono: {rec.icono}"
            symbol = Path(rec.icono).stem.strip()
            if symbol:
                ET.SubElement(wpt, q("sym")).text = symbol

    try:
        ET.indent(gpx, space="  ")
    except AttributeError:  # Python < 3.9
        pass
    output_path.write_bytes(ET.tostring(gpx, encoding="utf-8", xml_declaration=True))


# --------------------------------------------------------------------------- #
#  KML plano
# --------------------------------------------------------------------------- #
def write_kml(output_path: Path, records, name: str = "") -> None:
    """Escribe un KML simple con un Placemark por ubicación."""
    ns = "http://www.opengis.net/kml/2.2"
    ET.register_namespace("", ns)

    def q(tag: str) -> str:
        return f"{{{ns}}}{tag}"

    kml = ET.Element(q("kml"))
    doc = ET.SubElement(kml, q("Document"))
    ET.SubElement(doc, q("name")).text = name or output_path.stem
    for rec in records:
        placemark = ET.SubElement(doc, q("Placemark"))
        ET.SubElement(placemark, q("name")).text = rec.nombre
        if rec.icono:
            ET.SubElement(placemark, q("description")).text = f"Ícono: {rec.icono}"
        point = ET.SubElement(placemark, q("Point"))
        ET.SubElement(point, q("coordinates")).text = f"{float(rec.lon)!r},{float(rec.lat)!r},0"

    try:
        ET.indent(kml, space="  ")
    except AttributeError:  # Python < 3.9
        pass
    output_path.write_bytes(ET.tostring(kml, encoding="utf-8", xml_declaration=True))


# --------------------------------------------------------------------------- #
#  Tabla HTML
# --------------------------------------------------------------------------- #
def write_html(output_path: Path, df: pd.DataFrame, title: str = "") -> None:
    """Escribe una tabla HTML autónoma (fácil de abrir en cualquier navegador)."""
    heading = html.escape(title or output_path.stem)
    table = df.to_html(index=False, border=0, classes="tabla", escape=True)
    document = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<title>{heading}</title>
<style>
  body {{ font-family: system-ui, "Segoe UI", Roboto, sans-serif; margin: 24px; background: #0f172a; color: #e5e7eb; }}
  h1 {{ font-size: 20px; color: #38bdf8; }}
  table.tabla {{ border-collapse: collapse; width: 100%; font-size: 13px; }}
  table.tabla th {{ background: #1f2937; color: #38bdf8; text-align: left; padding: 8px 10px; }}
  table.tabla td {{ border-top: 1px solid #1f2937; padding: 6px 10px; }}
  table.tabla tr:nth-child(even) td {{ background: #111827; }}
</style>
</head>
<body>
<h1>{heading}</h1>
{table}
</body>
</html>
"""
    output_path.write_text(document, encoding="utf-8")

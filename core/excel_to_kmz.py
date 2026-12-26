"""Conversión Excel (.xlsx) -> KMZ con asignación masiva de íconos.

- Genera plantillas de Excel listas para llenar (DD, DMS o UTM).
- Lee filas y valida coordenadas sin abortar por filas inválidas.
- Resuelve la columna ``Icono`` contra la Biblioteca de Íconos (alias o
  ``alias.png``, sin distinguir mayúsculas, tildes ni espacios).
- Construye el ``doc.kml`` con ``xml.etree.ElementTree`` (escape correcto de
  ``&``, ``<``, ``>``) y empaqueta en memoria el KML + solo los PNG usados.
"""
from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import pandas as pd
from openpyxl import Workbook

from .coordinates import parse_coordinate, pyproj_available, utm_to_decimal
from .excel_style import autosize_columns, style_header_row
from .utils import ConversionCancelled, sanitize_text, strip_accents

LogFn = Callable[[str, str], None]
ProgressFn = Callable[[int, int], None]

KML_NS = "http://www.opengis.net/kml/2.2"
VALID_FORMATS = ("DD", "DMS", "UTM")

ET.register_namespace("", KML_NS)


def _q(tag: str) -> str:
    return f"{{{KML_NS}}}{tag}"


@dataclass
class RowIssue:
    """Error o advertencia asociada a una fila del Excel."""

    fila: int
    nombre: str
    motivo: str

    def format(self) -> str:
        return f"Fila {self.fila} ({self.nombre}): {self.motivo}"

    def to_dict(self) -> dict:
        return {"fila": self.fila, "nombre": self.nombre, "motivo": self.motivo}


@dataclass
class ExcelToKmzResult:
    """Resultado de una conversión Excel -> KMZ."""

    output_path: Path
    total_rows: int = 0
    included: int = 0
    omitted: int = 0
    errors: list[RowIssue] = field(default_factory=list)
    warnings: list[RowIssue] = field(default_factory=list)
    icons_used: list[str] = field(default_factory=list)


@dataclass
class _ValidRecord:
    fila: int
    nombre: str
    lat: float
    lon: float
    icon_entry: object = None  # IconEntry | None


# --------------------------------------------------------------------------- #
#  Plantilla de Excel
# --------------------------------------------------------------------------- #
def template_headers(coord_format: str) -> list[str]:
    """Columnas estándar de la plantilla para el formato indicado.

    Solo las columnas estrictamente necesarias: Nombre, coordenadas e Icono.
    """
    fmt = coord_format.upper()
    headers = ["Nombre"]
    if fmt == "DD":
        headers += ["Latitud", "Longitud"]
    elif fmt == "DMS":
        headers += ["Latitud_DMS", "Longitud_DMS"]
    elif fmt == "UTM":
        headers += ["UTM_Zona", "UTM_Hemisferio", "UTM_Este", "UTM_Norte"]
    else:
        raise ValueError(f"Formato de coordenadas no soportado: {coord_format}")
    headers += ["Icono"]
    return headers


def generate_template(output_path: str | Path, coord_format: str = "DD", log: Optional[LogFn] = None) -> Path:
    """Crea una plantilla Excel lista para llenar con filas de ejemplo."""
    log = log or (lambda msg, level="info": None)
    fmt = coord_format.upper()
    if fmt not in VALID_FORMATS:
        raise ValueError(f"Formato de coordenadas no soportado: {coord_format}")

    headers = template_headers(fmt)
    if fmt == "DD":
        examples = [
            ["Camara principal", -75.578008, 6.245078, "camara"],
            ["Poste norte", -75.576831, 6.244228, "poste"],
        ]
    elif fmt == "DMS":
        examples = [
            ["Camara principal", "6°14'42.3\"N", "75°34'40.8\"W", "camara"],
            ["Poste norte", "6°14'39.2\"N", "75°34'36.6\"W", "poste"],
        ]
    else:  # UTM
        examples = [
            ["Camara principal", 18, "N", 436060.26, 690331.23, "camara"],
            ["Poste norte", 18, "N", 436190.37, 690237.12, "poste"],
        ]

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    suffix = path.suffix.lower()
    if suffix in (".csv", ".tsv"):
        sep = "\t" if suffix == ".tsv" else ","
        df_template = pd.DataFrame([dict(zip(headers, row)) for row in examples], columns=headers)
        df_template.to_csv(path, index=False, sep=sep, encoding="utf-8-sig")
        log(f"Plantilla {suffix[1:].upper()} ({fmt}) generada: {path}", "ok")
        return path

    wb = Workbook()
    ws = wb.active
    ws.title = "Ubicaciones"
    ws.append(headers)
    for row in examples:
        ws.append(row)
    style_header_row(ws, row=1)
    autosize_columns(ws, headers, examples)
    ws.freeze_panes = "A2"

    info = wb.create_sheet("Instrucciones")
    lines = [
        f"Plantilla de ubicaciones — formato de coordenadas: {fmt}",
        "",
        "Columnas:",
        "  Nombre : nombre visible de la ubicación (opcional; si falta se usa 'Ubicación (Fila N)').",
    ]
    if fmt == "DD":
        lines.append("  Latitud / Longitud : grados decimales (ej: 6.245078 y -75.578008).")
    elif fmt == "DMS":
        lines.append("  Latitud_DMS / Longitud_DMS : grados, minutos y segundos (ej: 6°14'42.3\"N y 75°34'40.8\"W).")
    else:
        lines.append("  UTM_Zona / UTM_Hemisferio / UTM_Este / UTM_Norte : zona (1-60), hemisferio N o S, este y norte en metros.")
    lines += [
        "  Icono  : alias de un ícono de la Biblioteca de Íconos (ej: camara o camara.png). Opcional.",
        "",
        "Notas:",
        "  - Borra las filas de ejemplo antes de convertir.",
        "  - Las filas con coordenadas vacías, no numéricas o fuera de rango se omiten y se reportan.",
        "  - La columna 'Icono' solo es necesaria si vas a asignar un ícono distinto por fila.",
    ]
    for line in lines:
        info.append([line])
    info.column_dimensions["A"].width = 110

    wb.save(path)
    log(f"Plantilla Excel ({fmt}) generada: {path}", "ok")
    return path


# --------------------------------------------------------------------------- #
#  Detección de columnas
# --------------------------------------------------------------------------- #
def _norm_header(text) -> str:
    return re.sub(r"[^a-z0-9]", "", strip_accents(str(text or "")).lower())


def _column_map(df: pd.DataFrame) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for col in df.columns:
        mapping.setdefault(_norm_header(col), str(col))
    return mapping


def _find_column(norm_map: dict[str, str], candidates: list[str]) -> Optional[str]:
    for cand in candidates:
        key = _norm_header(cand)
        if key in norm_map:
            return norm_map[key]
    return None


def _resolve_columns(df: pd.DataFrame, coord_format: str) -> dict[str, Optional[str]]:
    norm_map = _column_map(df)
    cols: dict[str, Optional[str]] = {
        "nombre": _find_column(norm_map, ["Nombre", "Name"]),
        "icono": _find_column(norm_map, ["Icono", "Ícono", "Icon", "Icono PNG"]),
    }
    if coord_format == "DD":
        cols["lat"] = _find_column(norm_map, ["Latitud", "Lat", "Latitude"])
        cols["lon"] = _find_column(norm_map, ["Longitud", "Lon", "Lng", "Longitude"])
        missing = [label for key, label in (("lat", "Latitud"), ("lon", "Longitud")) if cols[key] is None]
    elif coord_format == "DMS":
        cols["lat"] = _find_column(norm_map, ["Latitud_DMS", "Latitud DMS", "Latitud", "Lat", "Latitude"])
        cols["lon"] = _find_column(norm_map, ["Longitud_DMS", "Longitud DMS", "Longitud", "Lon", "Longitude"])
        missing = [label for key, label in (("lat", "Latitud_DMS"), ("lon", "Longitud_DMS")) if cols[key] is None]
    else:  # UTM
        cols["utm_zone"] = _find_column(norm_map, ["UTM_Zona", "Zona UTM", "Zona", "Zone"])
        cols["utm_hemi"] = _find_column(norm_map, ["UTM_Hemisferio", "Hemisferio", "Hemi"])
        cols["utm_easting"] = _find_column(norm_map, ["UTM_Este", "Este", "Easting", "X"])
        cols["utm_northing"] = _find_column(norm_map, ["UTM_Norte", "Norte", "Northing", "Y"])
        missing = [
            label
            for key, label in (
                ("utm_zone", "UTM_Zona"),
                ("utm_hemi", "UTM_Hemisferio"),
                ("utm_easting", "UTM_Este"),
                ("utm_northing", "UTM_Norte"),
            )
            if cols[key] is None
        ]
    if missing:
        raise ValueError(
            f"El archivo no contiene las columnas requeridas para el formato {coord_format}: "
            f"{', '.join(missing)}. Columnas encontradas: {', '.join(map(str, df.columns))}"
        )
    return cols


# --------------------------------------------------------------------------- #
#  Extracción de coordenadas por fila
# --------------------------------------------------------------------------- #
def _row_text(row, column: Optional[str]) -> str:
    if not column:
        return ""
    return sanitize_text(row[column])


def _check_range(lat: float, lon: float) -> tuple[float, float]:
    if not (-90.0 <= lat <= 90.0):
        raise ValueError(f"latitud fuera de rango (-90 a 90): {lat}")
    if not (-180.0 <= lon <= 180.0):
        raise ValueError(f"longitud fuera de rango (-180 a 180): {lon}")
    return lat, lon


def _row_coordinates(row, cols: dict[str, Optional[str]], coord_format: str) -> tuple[float, float]:
    if coord_format in ("DD", "DMS"):
        lat_raw = _row_text(row, cols["lat"])
        lon_raw = _row_text(row, cols["lon"])
        etiqueta = "DD" if coord_format == "DD" else "DMS"
        if not lat_raw or not lon_raw:
            raise ValueError(f"coordenada {etiqueta} vacía (Latitud='{lat_raw}', Longitud='{lon_raw}')")
        try:
            lat = parse_coordinate(lat_raw)
        except ValueError as exc:
            raise ValueError(f"latitud {etiqueta} inválida '{lat_raw}': {exc}") from exc
        try:
            lon = parse_coordinate(lon_raw)
        except ValueError as exc:
            raise ValueError(f"longitud {etiqueta} inválida '{lon_raw}': {exc}") from exc
        return _check_range(lat, lon)

    # UTM
    zone_raw = _row_text(row, cols["utm_zone"])
    hemi_raw = _row_text(row, cols["utm_hemi"])
    east_raw = _row_text(row, cols["utm_easting"])
    north_raw = _row_text(row, cols["utm_northing"])

    # La zona puede venir como "18" o "18N" (con el hemisferio incluido)
    hemi_from_zone = ""
    match = re.match(r"^\s*(\d+)\s*([NSns])?\s*$", zone_raw) if zone_raw else None
    if match:
        zone_text = match.group(1)
        hemi_from_zone = (match.group(2) or "").upper()
    else:
        zone_text = zone_raw
        try:
            if zone_raw:
                zone_text = str(int(float(zone_raw.replace(",", "."))))
        except ValueError as exc:
            raise ValueError(f"UTM_Zona inválida: '{zone_raw}'") from exc

    missing = [
        label
        for label, value in (
            ("UTM_Zona", zone_raw),
            ("UTM_Hemisferio", hemi_raw or hemi_from_zone),
            ("UTM_Este", east_raw),
            ("UTM_Norte", north_raw),
        )
        if not value
    ]
    if missing:
        raise ValueError(f"datos UTM incompletos, faltan: {', '.join(missing)}")

    hemi = (hemi_raw or hemi_from_zone).upper()[:1]
    try:
        zone = int(zone_text)
    except ValueError as exc:
        raise ValueError(f"UTM_Zona inválida: '{zone_raw}'") from exc
    if not 1 <= zone <= 60:
        raise ValueError(f"UTM_Zona fuera de rango (1-60): {zone}")
    if hemi not in ("N", "S"):
        raise ValueError(f"UTM_Hemisferio inválido: '{hemi_raw}' (debe ser N o S)")
    try:
        easting = float(east_raw.replace(",", "."))
    except ValueError as exc:
        raise ValueError(f"UTM_Este no numérico: '{east_raw}'") from exc
    try:
        northing = float(north_raw.replace(",", "."))
    except ValueError as exc:
        raise ValueError(f"UTM_Norte no numérico: '{north_raw}'") from exc

    try:
        lat, lon = utm_to_decimal(zone, hemi, easting, northing)
    except Exception as exc:
        raise ValueError(f"no se pudo convertir UTM ({zone}{hemi}, {easting}, {northing}): {exc}") from exc
    return _check_range(lat, lon)


# --------------------------------------------------------------------------- #
#  Construcción del KML / KMZ
# --------------------------------------------------------------------------- #
def _slug(text: str) -> str:
    base = strip_accents(str(text or ""))
    base = re.sub(r"[^A-Za-z0-9]+", "_", base).strip("_").lower()
    return base or "icono"


def _build_styles(
    doc: ET.Element,
    icons: list,
    style_ids: dict[str, str],
) -> None:
    """Crea un ``<Style>`` por cada ícono único y llena ``style_ids`` por filename."""
    used_ids: set[str] = set()
    for entry in icons:
        base_id = f"icon_style_{_slug(entry.alias)}"
        style_id = base_id
        counter = 2
        while style_id in used_ids:
            style_id = f"{base_id}_{counter}"
            counter += 1
        used_ids.add(style_id)
        style_ids[entry.filename] = style_id

        style = ET.SubElement(doc, _q("Style"), {"id": style_id})
        icon_style = ET.SubElement(style, _q("IconStyle"))
        scale_el = ET.SubElement(icon_style, _q("scale"))
        scale_el.text = f"{float(entry.scale):g}"
        icon = ET.SubElement(icon_style, _q("Icon"))
        href = ET.SubElement(icon, _q("href"))
        href.text = entry.filename


def _build_kml(
    records: list[_ValidRecord],
    icons: list,
    document_name: str,
) -> tuple[bytes, dict[str, str]]:
    """Construye el XML del KML. Devuelve (bytes, style_ids por filename)."""
    kml = ET.Element(_q("kml"))
    doc = ET.SubElement(kml, _q("Document"))
    name_el = ET.SubElement(doc, _q("name"))
    name_el.text = document_name

    style_ids: dict[str, str] = {}
    _build_styles(doc, icons, style_ids)

    for rec in records:
        placemark = ET.SubElement(doc, _q("Placemark"))
        pm_name = ET.SubElement(placemark, _q("name"))
        pm_name.text = rec.nombre
        if rec.icon_entry is not None:
            style_id = style_ids.get(rec.icon_entry.filename)
            if style_id:
                style_url = ET.SubElement(placemark, _q("styleUrl"))
                style_url.text = f"#{style_id}"
        point = ET.SubElement(placemark, _q("Point"))
        coords = ET.SubElement(point, _q("coordinates"))
        coords.text = f"{float(rec.lon)!r},{float(rec.lat)!r},0"

    try:
        ET.indent(kml, space="  ")
    except AttributeError:  # Python < 3.9
        pass
    xml_bytes = ET.tostring(kml, encoding="utf-8", xml_declaration=True)
    return xml_bytes, style_ids


def _detect_delimiter(sample: str) -> str:
    """Elige el delimitador más probable a partir de las primeras líneas."""
    counts = {delim: sample.count(delim) for delim in (",", ";", "\t", "|")}
    best = max(counts, key=lambda d: counts[d])
    return best if counts[best] > 0 else ","


def _read_delimited(path: Path) -> pd.DataFrame:
    """Lee CSV/TSV detectando delimitador y codificación (UTF-8 con o sin BOM / latin-1)."""
    errors: list[str] = []
    for encoding in ("utf-8-sig", "latin-1"):
        try:
            sample_lines: list[str] = []
            with open(path, "r", encoding=encoding, errors="replace") as fh:
                for _ in range(10):
                    line = fh.readline()
                    if not line:
                        break
                    sample_lines.append(line)
            default_delim = "\t" if path.suffix.lower() == ".tsv" else _detect_delimiter("".join(sample_lines))
            df = pd.read_csv(
                path,
                sep=default_delim,
                encoding=encoding,
                dtype=str,
                keep_default_na=False,
            )
            df.columns = [sanitize_text(col) for col in df.columns]
            return df
        except Exception as exc:  # intenta la siguiente codificación
            errors.append(f"{encoding}: {exc}")
    raise ValueError(f"No se pudo leer el archivo separado por comas/columnas: {'; '.join(errors)}")


def _read_input_table(path: Path) -> pd.DataFrame:
    """Lee la tabla de entrada desde Excel o desde CSV/TSV (según la extensión)."""
    suffix = path.suffix.lower()
    if suffix in (".csv", ".tsv", ".txt"):
        return _read_delimited(path)
    try:
        return pd.read_excel(path, sheet_name=0)
    except Exception as excel_exc:
        if suffix in (".xlsx", ".xlsm", ".xls"):
            raise ValueError(f"No se pudo leer el Excel: {excel_exc}") from excel_exc
        try:
            return _read_delimited(path)
        except Exception:
            raise ValueError(f"No se pudo leer el archivo: {excel_exc}") from excel_exc


def convert_excel_to_kmz(
    input_path: str | Path,
    output_path: str | Path,
    coord_format: str,
    library,
    log: Optional[LogFn] = None,
    progress: Optional[ProgressFn] = None,
    cancel_event=None,
    document_name: Optional[str] = None,
    use_default_icon: bool = True,
    icon_mode: str = "column",
    global_icon: Optional[str] = None,
) -> ExcelToKmzResult:
    """Convierte un Excel de ubicaciones a KMZ con validación por fila.

    ``icon_mode`` controla cómo se asignan los íconos a los puntos:
      - ``"column"``: se lee la columna ``Icono`` de cada fila (alias o ``alias.png``).
      - ``"global"`` : se aplica ``global_icon`` a todos los puntos (ignora la columna).
      - ``"none"``   : no se asigna ningún ícono (pin estándar de Google Earth).
    """
    if icon_mode not in ("column", "global", "none"):
        raise ValueError(f"icon_mode no válido: {icon_mode}")
    with_coordinates = coord_format.upper()
    if with_coordinates not in VALID_FORMATS:
        raise ValueError(f"Formato de coordenadas no soportado: {coord_format}")
    coord_format = with_coordinates

    input_path = Path(input_path)
    output_path = Path(output_path)
    log = log or (lambda msg, level="info": None)
    progress = progress or (lambda done, total: None)

    if not input_path.exists():
        raise FileNotFoundError(f"No existe el archivo de entrada: {input_path}")
    if coord_format == "UTM" and not pyproj_available():
        raise RuntimeError("Para usar coordenadas UTM se requiere pyproj (pip install -r requirements.txt)")

    log(f"Leyendo archivo: {input_path.name} (formato {coord_format})", "title")
    progress(0, 0)

    df = _read_input_table(input_path)

    cols = _resolve_columns(df, coord_format)
    total_rows = len(df)
    result = ExcelToKmzResult(output_path=output_path, total_rows=total_rows)
    log(f"Total de filas de datos: {total_rows}")

    records: list[_ValidRecord] = []
    used_icons: dict[str, object] = {}
    default_entry = library.default_icon() if (library is not None and use_default_icon) else None

    # Resolver el ícono global (modo "global") una sola vez
    resolved_global = None
    if icon_mode == "global":
        if not global_icon:
            raise ValueError("Modo 'global': debes indicar un ícono (global_icon)")
        resolved_global = library.find(global_icon) if library is not None else None
        if resolved_global is None:
            log(
                f"Ícono global '{global_icon}' no encontrado en la biblioteca; "
                "los puntos se crearán sin ícono.",
                "warn",
            )

    for idx, row in df.iterrows():
        if cancel_event is not None and cancel_event.is_set():
            raise ConversionCancelled()

        fila_excel = int(idx) + 2  # fila 1 = encabezado
        nombre = _row_text(row, cols["nombre"]) or f"Ubicación (Fila {fila_excel})"

        try:
            lat, lon = _row_coordinates(row, cols, coord_format)
        except ValueError as exc:
            result.errors.append(RowIssue(fila_excel, nombre, str(exc)))
            log(f"Fila {fila_excel} ({nombre}): {exc}. Se omitió.", "error")
            progress(idx + 1, total_rows)
            continue

        # Asignación de ícono según el modo elegido
        chosen_icon = None
        if icon_mode == "global":
            chosen_icon = resolved_global
        elif icon_mode == "column":
            icono_text = _row_text(row, cols["icono"])
            if icono_text:
                chosen_icon = library.find(icono_text) if library is not None else None
                if chosen_icon is None:
                    if default_entry is not None:
                        result.warnings.append(
                            RowIssue(
                                fila_excel,
                                nombre,
                                f"Ícono '{icono_text}' no encontrado; se usó el predeterminado '{default_entry.alias}'",
                            )
                        )
                        log(
                            f"Advertencia fila {fila_excel} ({nombre}): ícono '{icono_text}' no encontrado; "
                            f"se usó '{default_entry.alias}'.",
                            "warn",
                        )
                        chosen_icon = default_entry
                    else:
                        result.warnings.append(
                            RowIssue(
                                fila_excel,
                                nombre,
                                f"Ícono '{icono_text}' no encontrado en la biblioteca; se usará el pin predeterminado",
                            )
                        )
                        log(
                            f"Advertencia fila {fila_excel} ({nombre}): ícono '{icono_text}' no encontrado; "
                            "se usará el pin predeterminado de Google Earth.",
                            "warn",
                        )
        # icon_mode == "none": sin ícono

        if chosen_icon is not None:
            used_icons[chosen_icon.filename] = chosen_icon

        records.append(
            _ValidRecord(
                fila=fila_excel,
                nombre=nombre,
                lat=lat,
                lon=lon,
                icon_entry=chosen_icon,
            )
        )
        progress(idx + 1, total_rows)

    if cancel_event is not None and cancel_event.is_set():
        raise ConversionCancelled()

    icon_list = list(used_icons.values())
    doc_name = document_name or output_path.stem
    log("Generando doc.kml con xml.etree.ElementTree...", "info")
    try:
        xml_bytes, _style_ids = _build_kml(records, icon_list, doc_name)
    except Exception as exc:
        raise RuntimeError(f"No se pudo construir el KML: {exc}") from exc

    output_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = output_path.with_name(output_path.name + ".tmp")
    try:
        with zipfile.ZipFile(temp_path, "w", zipfile.ZIP_DEFLATED) as kmz:
            kmz.writestr("doc.kml", xml_bytes)
            for entry in icon_list:
                icon_file = library.icon_path(entry)
                if not icon_file.exists():
                    result.warnings.append(
                        RowIssue(0, entry.alias, f"PNG del ícono no encontrado en la biblioteca: {icon_file.name}")
                    )
                    log(f"Advertencia: no se encontró el PNG '{icon_file.name}' para el ícono '{entry.alias}'.", "warn")
                    continue
                kmz.write(icon_file, arcname=entry.filename)
        os.replace(temp_path, output_path)
    except Exception:
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise

    result.included = len(records)
    result.omitted = total_rows - result.included
    result.icons_used = sorted(
        (entry.alias for entry in icon_list if (library.icon_path(entry)).exists()),
        key=str.lower,
    )

    log(f"KMZ generado: {output_path.name}", "ok")
    if result.icons_used:
        log(f"Íconos incluidos en el KMZ: {', '.join(result.icons_used)}")
    if result.omitted:
        log(
            f"Se omitieron {result.omitted} de {total_rows} ubicaciones. Revisa el detalle de errores.",
            "warn",
        )
    else:
        log(f"Todas las ubicaciones ({total_rows}) se incluyeron correctamente.", "ok")
    return result


def build_report_text(result: ExcelToKmzResult, input_path: str | Path = "", coord_format: str = "DD") -> str:
    """Genera el texto de reporte final (para el panel de resultados y exportación .txt)."""
    lines = [
        "=== Reporte de conversión Excel/CSV -> KMZ ===",
        f"Archivo de entrada : {input_path}",
        f"Archivo KMZ        : {result.output_path}",
        f"Formato coordenadas: {coord_format}",
        "",
        f"Total de filas del archivo    : {result.total_rows}",
        f"Ubicaciones incluidas en KMZ  : {result.included}",
        f"Ubicaciones omitidas          : {result.omitted}",
    ]
    if result.icons_used:
        lines.append(f"Íconos incluidos              : {', '.join(result.icons_used)}")
    lines.append("")

    if result.errors:
        lines.append("ERRORES (filas omitidas):")
        for issue in result.errors:
            lines.append(f"  - {issue.format()}")
    else:
        lines.append("ERRORES (filas omitidas): ninguno")

    lines.append("")
    if result.warnings:
        lines.append("ADVERTENCIAS:")
        for issue in result.warnings:
            lines.append(f"  - {issue.format()}")
    else:
        lines.append("ADVERTENCIAS: ninguna")
    lines.append("")
    return "\n".join(lines)

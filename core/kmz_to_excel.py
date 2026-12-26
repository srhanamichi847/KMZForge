"""Conversión KMZ / KML -> Excel (.xlsx) con extracción de íconos PNG.

Características:
- Lee el KML directamente desde el ZIP (sin extraer ``temp.kml`` al disco).
- Exporta coordenadas en DD, DMS y/o UTM (checkboxes independientes).
- Resuelve estilos directos y ``<StyleMap>`` (pair ``normal``) para obtener el
  ``<href>`` del ícono y extraer los PNG incrustados en el KMZ.
- Opcionalmente incrusta miniaturas de los íconos en una columna del Excel.
- Opcionalmente importa los íconos extraídos a la Biblioteca de Íconos.
"""
from __future__ import annotations

import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from typing import Callable, Optional

import pandas as pd
from openpyxl.drawing.image import Image as XLImage
from openpyxl.utils import get_column_letter
from PIL import Image as PILImage

from .coordinates import decimal_to_dms, decimal_to_utm, pyproj_available
from .excel_style import style_dataframe_sheet
from .export_formats import (
    resolve_export_format,
    write_delimited,
    write_geojson,
    write_gpx,
    write_html,
    write_kml,
)
from .utils import ConversionCancelled, safe_filename, sanitize_text

LogFn = Callable[[str, str], None]
ProgressFn = Callable[[int, int], None]

VALID_FORMATS = ("DD", "DMS", "UTM")


# --------------------------------------------------------------------------- #
#  Dataclasses públicas
# --------------------------------------------------------------------------- #
@dataclass
class KmzToExcelOptions:
    """Opciones de conversión KMZ/KML -> Excel.

    ``icons_folder`` solo se usa si ``extract_icons`` es True; ahí se extraen
    los PNG incrustados. Si es None y ``extract_icons`` es True, la UI debe
    pedir la carpeta al usuario antes de llamar a la conversión.
    """

    formats: set[str] = field(default_factory=lambda: {"DD"})
    extract_icons: bool = False
    embed_thumbnails: bool = False
    import_to_library: bool = False
    icons_folder: Optional[Path] = None


@dataclass
class PlacemarkRecord:
    """Datos de un Placemark con Point."""

    nombre: str
    lat: float
    lon: float
    icono: str = ""
    icon_bytes: Optional[bytes] = None
    icon_scale: float = 1.0
    embedded: bool = False


@dataclass
class KmzToExcelResult:
    """Resultado de una conversión KMZ/KML -> Excel."""

    output_path: Path
    total_placemarks: int = 0
    exported: int = 0
    skipped: int = 0
    skipped_no_point: int = 0
    icons_folder: Optional[Path] = None
    extracted_icon_files: list[str] = field(default_factory=list)
    imported_icons: list[str] = field(default_factory=list)
    output_columns: list[str] = field(default_factory=list)
    output_format: str = "xlsx"


# --------------------------------------------------------------------------- #
#  Helpers de XML (tolerantes a namespaces)
# --------------------------------------------------------------------------- #
def _local_name(tag) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def _child(elem: ET.Element, name: str) -> Optional[ET.Element]:
    for child in list(elem):
        if _local_name(child.tag) == name:
            return child
    return None


def _child_text(elem: ET.Element, name: str) -> str:
    child = _child(elem, name)
    if child is None or child.text is None:
        return ""
    return child.text.strip()


def _collect_styles(root: ET.Element) -> tuple[dict[str, ET.Element], dict[str, dict[str, str]]]:
    """Devuelve (estilos por id, mapas de estilo por id)."""
    styles: dict[str, ET.Element] = {}
    style_maps: dict[str, dict[str, str]] = {}
    for elem in root.iter():
        tag = _local_name(elem.tag)
        if tag == "Style" and elem.get("id"):
            styles[elem.get("id")] = elem
        elif tag == "StyleMap" and elem.get("id"):
            pairs: dict[str, str] = {}
            for pair in list(elem):
                if _local_name(pair.tag) != "Pair":
                    continue
                key = (_child_text(pair, "key") or "normal").lower()
                url = _child_text(pair, "styleUrl").lstrip("#").strip()
                if url:
                    pairs[key] = url
            style_maps[elem.get("id")] = pairs
    return styles, style_maps


def _resolve_style(
    style_id: str,
    styles: dict[str, ET.Element],
    style_maps: dict[str, dict[str, str]],
    seen: set[str],
) -> Optional[ET.Element]:
    """Resuelve un id de estilo siguiendo cadenas de StyleMap (con protección de ciclos)."""
    if not style_id or style_id in seen:
        return None
    seen.add(style_id)
    if style_id in style_maps:
        pairs = style_maps[style_id]
        target = pairs.get("normal") or next(iter(pairs.values()), None)
        if not target:
            return None
        return _resolve_style(target, styles, style_maps, seen)
    return styles.get(style_id)


def _icon_info_from_style(style_elem: Optional[ET.Element]) -> tuple[str, float]:
    """Extrae (href, escala) del ``<IconStyle><Icon><href>`` de un estilo."""
    if style_elem is None:
        return "", 1.0
    icon_style = _child(style_elem, "IconStyle")
    if icon_style is None:
        return "", 1.0
    scale = 1.0
    scale_text = _child_text(icon_style, "scale")
    if scale_text:
        try:
            scale = float(scale_text)
        except ValueError:
            scale = 1.0
    icon = _child(icon_style, "Icon")
    href = _child_text(icon, "href") if icon is not None else ""
    return href, scale


def _placemark_icon_info(
    placemark: ET.Element,
    styles: dict[str, ET.Element],
    style_maps: dict[str, dict[str, str]],
) -> tuple[str, float]:
    """Obtiene (href, escala) del ícono de un Placemark (estilo inline o styleUrl/StyleMap)."""
    inline_style = _child(placemark, "Style")
    if inline_style is not None:
        href, scale = _icon_info_from_style(inline_style)
        if href:
            return href, scale

    inline_map = _child(placemark, "StyleMap")
    if inline_map is not None:
        # StyleMap embebido en el Placemark
        for pair in list(inline_map):
            if _local_name(pair.tag) != "Pair":
                continue
            if (_child_text(pair, "key") or "normal").lower() != "normal":
                continue
            url = _child_text(pair, "styleUrl").lstrip("#").strip()
            if url:
                style_elem = _resolve_style(url, styles, style_maps, set())
                href, scale = _icon_info_from_style(style_elem)
                if href:
                    return href, scale

    style_url = _child_text(placemark, "styleUrl")
    if style_url:
        style_id = style_url.lstrip("#").strip()
        style_elem = _resolve_style(style_id, styles, style_maps, set())
        return _icon_info_from_style(style_elem)

    return "", 1.0


def _parse_point_coordinates(placemark: ET.Element) -> Optional[tuple[float, float]]:
    """Devuelve (lat, lon) del primer ``<Point><coordinates>`` o None si no hay Point."""
    point = _child(placemark, "Point")
    if point is None:
        for elem in placemark.iter():
            if _local_name(elem.tag) == "Point":
                point = elem
                break
    if point is None:
        return None
    coord_elem = _child(point, "coordinates")
    if coord_elem is None or not (coord_elem.text or "").strip():
        raise ValueError("el elemento <Point> no tiene <coordinates>")
    tuples = coord_elem.text.strip().split()
    parts = tuples[0].split(",")
    if len(parts) < 2:
        raise ValueError("formato de coordenadas inválido")
    lon = float(parts[0].strip())
    lat = float(parts[1].strip())
    return lat, lon


def _collect_placemarks(elem: ET.Element, out: list[ET.Element]) -> None:
    """Recorre el árbol recolectando todos los ``<Placemark>`` (en cualquier nivel)."""
    tag = _local_name(elem.tag)
    if tag == "Placemark":
        out.append(elem)
    else:
        for child in list(elem):
            _collect_placemarks(child, out)


# --------------------------------------------------------------------------- #
#  Lectura de la fuente (KMZ en ZIP o KML en disco)
# --------------------------------------------------------------------------- #
class _KmlSource:
    """Acceso en memoria al KML y a los recursos incrustados."""

    def __init__(self, path: Path):
        self.path = path
        self.zip: Optional[zipfile.ZipFile] = None
        self.kml_arcname = path.name
        self.base_dir = path.parent
        self._zip_lookup: dict[str, str] = {}
        self.root: ET.Element

        suffix = path.suffix.lower()
        is_zip = False
        try:
            is_zip = zipfile.is_zipfile(path)
        except OSError:
            is_zip = False

        if suffix == ".kmz" or (suffix != ".kml" and is_zip):
            try:
                self.zip = zipfile.ZipFile(path)
            except zipfile.BadZipFile as exc:
                raise ValueError(f"El archivo KMZ no es un ZIP válido: {path.name}") from exc
            names = [n for n in self.zip.namelist() if not n.endswith("/")]
            kml_names = [n for n in names if n.lower().endswith(".kml")]
            if not kml_names:
                self.close()
                raise ValueError("El archivo KMZ no contiene ningún archivo .kml")
            preferred = [n for n in kml_names if posixpath.basename(n).lower() == "doc.kml"]
            self.kml_arcname = preferred[0] if preferred else min(kml_names, key=lambda n: (n.count("/"), len(n)))
            raw = self.zip.read(self.kml_arcname)
            self._zip_lookup = {n.replace("\\", "/").lower(): n for n in names}
        else:
            raw = path.read_bytes()

        # Guardar copia en memoria por si el ZIP se cierra antes de terminar
        self.kml_bytes = raw
        if raw.startswith(b"\xef\xbb\xbf"):
            raw = raw[3:]
        try:
            self.root = ET.fromstring(raw)
        except ET.ParseError as exc:
            self.close()
            raise ValueError(f"El KML no es un XML válido: {exc}") from exc

    def close(self) -> None:
        if self.zip is not None:
            try:
                self.zip.close()
            finally:
                self.zip = None

    def __enter__(self) -> "_KmlSource":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def resolve_image(self, href: str) -> Optional[tuple[str, bytes]]:
        """Busca el archivo de imagen referenciado por ``<href>``.

        Devuelve ``(nombre_canónico, bytes)`` o ``None`` si no está incrustado.
        """
        text = (href or "").strip()
        if not text:
            return None
        lowered = text.lower()
        if lowered.startswith(("http://", "https://", "ftp://", "data:")):
            return None

        rel = text.replace("\\", "/")
        if rel.lower().startswith("file://"):
            rel = rel[7:]

        # Ruta absoluta de Windows (C:/...): no puede venir dentro del KMZ
        if re.match(r"^[A-Za-z]:/", rel):
            if self.zip is not None:
                return None
            candidate = self.base_dir / posixpath.basename(rel)
            if candidate.is_file():
                return candidate.name, candidate.read_bytes()
            return None

        if self.zip is not None:
            candidates: list[str] = []
            base = posixpath.dirname(self.kml_arcname)
            if base:
                candidates.append(posixpath.normpath(f"{base}/{rel}"))
            candidates.append(posixpath.normpath(rel))
            for cand in candidates:
                key = cand.replace("\\", "/").lower()
                if key in self._zip_lookup:
                    actual = self._zip_lookup[key]
                    return actual, self.zip.read(actual)
            # Último recurso: coincidencia por nombre de archivo
            fname = posixpath.basename(rel).lower()
            for key, actual in self._zip_lookup.items():
                if posixpath.basename(key) == fname:
                    return actual, self.zip.read(actual)
            return None

        # KML en disco: resolver relativo a la carpeta del KML
        cleaned = rel.lstrip("/")
        candidate = (self.base_dir / cleaned)
        try:
            if candidate.is_file():
                return candidate.name, candidate.read_bytes()
        except OSError:
            pass
        candidate = self.base_dir / posixpath.basename(rel)
        if candidate.is_file():
            return candidate.name, candidate.read_bytes()
        return None


# --------------------------------------------------------------------------- #
#  Conversión principal
# --------------------------------------------------------------------------- #
def _thumbnail_png(data: bytes, max_side: int = 24) -> Optional[tuple[bytes, int, int]]:
    """Genera una miniatura PNG reducida para incrustar en Excel."""
    try:
        with PILImage.open(BytesIO(data)) as image:
            image = image.convert("RGBA")
            image.thumbnail((max_side, max_side))
            buffer = BytesIO()
            image.save(buffer, format="PNG")
            return buffer.getvalue(), image.width, image.height
    except Exception:
        return None


def _extract_icon(
    source: _KmlSource,
    href: str,
    icon_dir: Optional[Path],
    extracted: dict[str, tuple[str, bytes]],
    log: LogFn,
    warned_missing: set[str],
) -> tuple[str, Optional[bytes], bool]:
    """Extrae (si aplica) el ícono referenciado.

    Devuelve ``(nombre_para_columna_Icono, bytes, es_incrustado)``.
    """
    text = (href or "").strip()
    if not text:
        return "", None, False

    resolved = source.resolve_image(text)
    if resolved is None:
        if text.lower().startswith(("http://", "https://", "ftp://", "data:")):
            return text, None, False
        preferred = posixpath.basename(text.replace("\\", "/"))
        if text not in warned_missing:
            warned_missing.add(text)
            log(f"Ícono referenciado no encontrado dentro del archivo: '{text}'. Se registró el nombre sin extraer.", "warn")
        return preferred or text, None, False

    canonical, data = resolved
    preferred_name = safe_filename(posixpath.basename(canonical.replace("\\", "/")), "icono.png")
    if not preferred_name.lower().endswith(".png"):
        return preferred_name, None, False

    if canonical in extracted:
        out_name, cached = extracted[canonical]
        return out_name, cached, True

    if icon_dir is None:
        # No se pidió extracción: solo se registra el nombre y los bytes en memoria
        extracted[canonical] = (preferred_name, data)
        return preferred_name, data, True

    # Evitar colisiones de nombre en la carpeta de extracción
    out_name = preferred_name
    stem, suffix = preferred_name[:-4], preferred_name[-4:]
    counter = 2
    while True:
        target = icon_dir / out_name
        if not target.exists():
            break
        try:
            if target.read_bytes() == data:
                break  # ya extraído con el mismo contenido
        except OSError:
            break
        out_name = f"{stem}_{counter}{suffix}"
        counter += 1

    icon_dir.mkdir(parents=True, exist_ok=True)
    target = icon_dir / out_name
    if not target.exists():
        target.write_bytes(data)

    extracted[canonical] = (out_name, data)
    return out_name, data, True


def _build_dataframe(records: list[PlacemarkRecord], options: KmzToExcelOptions) -> tuple[pd.DataFrame, list[str]]:
    """Construye el DataFrame y la lista de columnas según los formatos pedidos."""
    formats = [fmt for fmt in VALID_FORMATS if fmt in options.formats]
    columns: list[str] = ["Nombre"]
    if "DD" in formats:
        columns += ["Latitud", "Longitud"]
    if "DMS" in formats:
        columns += ["Latitud_DMS", "Longitud_DMS"]
    if "UTM" in formats:
        columns += ["UTM_Zona", "UTM_Hemisferio", "UTM_Este", "UTM_Norte"]
    columns.append("Icono")
    if options.embed_thumbnails:
        columns.append("Miniatura")

    rows: list[list] = []
    for rec in records:
        row: dict[str, object] = {
            "Nombre": rec.nombre,
            "Icono": rec.icono,
        }
        if "DD" in formats:
            row["Latitud"] = rec.lat
            row["Longitud"] = rec.lon
        if "DMS" in formats:
            row["Latitud_DMS"] = decimal_to_dms(rec.lat, is_latitude=True)
            row["Longitud_DMS"] = decimal_to_dms(rec.lon, is_latitude=False)
        if "UTM" in formats:
            zone, hemisphere, easting, northing = decimal_to_utm(rec.lat, rec.lon)
            row["UTM_Zona"] = zone
            row["UTM_Hemisferio"] = hemisphere
            row["UTM_Este"] = round(easting, 2)
            row["UTM_Norte"] = round(northing, 2)
        if options.embed_thumbnails:
            row["Miniatura"] = ""
        rows.append([row.get(col, "") for col in columns])

    df = pd.DataFrame(rows, columns=columns)
    return df, columns


def _insert_thumbnails(ws, records: list[PlacemarkRecord], columns: list[str], log: LogFn) -> None:
    """Inserta miniaturas de los íconos en la columna ``Miniatura``."""
    if "Miniatura" not in columns:
        return
    col_index = columns.index("Miniatura") + 1
    column_letter = get_column_letter(col_index)
    ws.column_dimensions[column_letter].width = 6

    cache: dict[str, Optional[tuple[bytes, int, int]]] = {}
    failures = 0
    for offset, rec in enumerate(records):
        if not rec.icon_bytes:
            continue
        key = rec.icono or f"__row_{offset}"
        if key not in cache:
            cache[key] = _thumbnail_png(rec.icon_bytes)
        thumb = cache[key]
        if thumb is None:
            failures += 1
            continue
        thumb_bytes, width, height = thumb
        image = XLImage(BytesIO(thumb_bytes))
        image.width = width
        image.height = height
        row_number = offset + 2  # fila 1 = encabezado
        ws.add_image(image, f"{column_letter}{row_number}")
        ws.row_dimensions[row_number].height = max(20, height + 4)

    if failures:
        log(f"No se pudieron generar {failures} miniaturas de íconos (PNG ilegible).", "warn")


def convert_kmz_to_excel(
    input_path: str | Path,
    output_path: str | Path,
    options: Optional[KmzToExcelOptions] = None,
    library=None,
    log: Optional[LogFn] = None,
    progress: Optional[ProgressFn] = None,
    cancel_event=None,
) -> KmzToExcelResult:
    """Convierte un archivo KMZ o KML a Excel.

    ``library`` es una instancia opcional de ``IconLibrary``; si se pasa y
    ``options.import_to_library`` es True, los íconos extraídos se importan.
    """
    options = options or KmzToExcelOptions()
    input_path = Path(input_path)
    output_path = Path(output_path)
    log = log or (lambda msg, level="info": None)
    progress = progress or (lambda done, total: None)

    formats = {fmt.upper() for fmt in options.formats}
    invalid = formats - set(VALID_FORMATS)
    if invalid:
        raise ValueError(f"Formatos de coordenadas no soportados: {', '.join(sorted(invalid))}")
    if not formats:
        raise ValueError("Debe seleccionar al menos un formato de coordenadas (DD, DMS o UTM)")
    if "UTM" in formats and not pyproj_available():
        raise RuntimeError("Para exportar coordenadas UTM se requiere pyproj (pip install -r requirements.txt)")
    if options.extract_icons and options.icons_folder is None:
        raise ValueError("Se marcó 'Extraer iconos' pero no se indicó una carpeta de destino para los iconos")
    if not input_path.exists():
        raise FileNotFoundError(f"No existe el archivo de entrada: {input_path}")

    options.formats = formats
    export_format = resolve_export_format(output_path)
    if options.embed_thumbnails and export_format != "xlsx":
        log("Las miniaturas del ícono solo se incrustan en Excel; se omitieron para este formato.", "warn")
        options.embed_thumbnails = False
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if not options.extract_icons:
        extract_dir: Optional[Path] = None
    else:
        extract_dir = options.icons_folder

    log(f"Leyendo archivo: {input_path.name}", "title")
    progress(0, 0)

    result = KmzToExcelResult(output_path=output_path, output_format=export_format)
    extracted_names: dict[str, tuple[str, bytes]] = {}
    warned_missing: set[str] = set()

    with _KmlSource(input_path) as source:
        styles, style_maps = _collect_styles(source.root)

        collected: list[ET.Element] = []
        _collect_placemarks(source.root, collected)
        total = len(collected)
        result.total_placemarks = total
        log(f"Placemarks encontrados: {total}")

        records: list[PlacemarkRecord] = []
        for index, placemark in enumerate(collected):
            if cancel_event is not None and cancel_event.is_set():
                raise ConversionCancelled()

            nombre = sanitize_text(_child_text(placemark, "name")) or "Sin nombre"

            try:
                coords = _parse_point_coordinates(placemark)
            except ValueError as exc:
                result.skipped += 1
                log(f"Placemark '{nombre}': {exc}. Se omitió.", "warn")
                progress(index + 1, total)
                continue

            if coords is None:
                # Placemark sin Point (polígonos, rutas, etc.): no es un error
                result.skipped_no_point += 1
                result.skipped += 1
                progress(index + 1, total)
                continue

            lat, lon = coords
            if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
                result.skipped += 1
                log(f"Placemark '{nombre}': coordenadas fuera de rango ({lat}, {lon}). Se omitió.", "warn")
                progress(index + 1, total)
                continue

            href, scale = _placemark_icon_info(placemark, styles, style_maps)
            icono, icon_bytes, embedded = _extract_icon(
                source, href, extract_dir, extracted_names, log, warned_missing
            )
            if embedded and icono and extract_dir is not None and icono not in result.extracted_icon_files:
                result.extracted_icon_files.append(icono)

            records.append(
                PlacemarkRecord(
                    nombre=nombre,
                    lat=lat,
                    lon=lon,
                    icono=icono,
                    icon_bytes=icon_bytes,
                    icon_scale=scale,
                    embedded=embedded,
                )
            )
            progress(index + 1, total)

        if cancel_event is not None and cancel_event.is_set():
            raise ConversionCancelled()

        # Construcción del DataFrame (aquí es donde se usa pyproj para UTM)
        try:
            df, columns = _build_dataframe(records, options)
        except RuntimeError as exc:
            raise RuntimeError(str(exc)) from exc

        doc_name = output_path.stem
        if export_format == "xlsx":
            log(f"Escribiendo Excel: {output_path.name}", "info")
            with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
                df.to_excel(writer, index=False, sheet_name="Ubicaciones")
                ws = writer.book["Ubicaciones"]
                style_dataframe_sheet(ws, df)
                if options.embed_thumbnails:
                    _insert_thumbnails(ws, records, columns, log)
        elif export_format in ("csv", "tsv"):
            log(f"Escribiendo {export_format.upper()}: {output_path.name}", "info")
            write_delimited(output_path, df, delimiter="\t" if export_format == "tsv" else ",")
        elif export_format == "geojson":
            log(f"Escribiendo GeoJSON: {output_path.name}", "info")
            write_geojson(output_path, records, name=doc_name)
        elif export_format == "gpx":
            log(f"Escribiendo GPX: {output_path.name}", "info")
            write_gpx(output_path, records, name=doc_name)
        elif export_format == "kml":
            log(f"Escribiendo KML: {output_path.name}", "info")
            write_kml(output_path, records, name=doc_name)
        elif export_format == "html":
            log(f"Escribiendo tabla HTML: {output_path.name}", "info")
            write_html(output_path, df, title=doc_name)
        else:  # defensivo: resolve_export_format ya validó
            raise ValueError(f"Formato de salida no soportado: {export_format}")

    result.exported = len(records)
    result.output_columns = columns
    if extract_dir is not None and result.extracted_icon_files:
        result.icons_folder = extract_dir
        log(f"Íconos extraídos: {len(result.extracted_icon_files)} en '{extract_dir.name}/'", "ok")
    elif extract_dir is not None:
        log("No se encontraron íconos PNG incrustados dentro del archivo.", "info")

    if options.import_to_library:
        if library is None:
            log("No se importaron íconos: no hay biblioteca configurada.", "warn")
        elif extracted_names:
            for canonical, (out_name, data) in extracted_names.items():
                try:
                    entry = library.import_bytes(out_name, data, alias=Path(out_name).stem, overwrite=False)
                    result.imported_icons.append(entry.alias)
                except Exception as exc:
                    log(f"No se pudo importar '{out_name}' a la biblioteca: {exc}", "warn")
            if result.imported_icons:
                log(
                    f"Íconos importados a la Biblioteca: {len(result.imported_icons)} "
                    f"({', '.join(result.imported_icons)})",
                    "ok",
                )
        else:
            log("No había íconos incrustados para importar a la biblioteca.", "info")

    log(
        f"Listo: {result.exported} ubicaciones exportadas, {result.skipped} omitidas "
        f"({result.skipped_no_point} sin punto).",
        "ok",
    )
    return result

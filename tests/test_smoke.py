"""Pruebas de humo de KMZForge (sin dependencias de pytest).

Ejecutar con:
    python -m unittest discover -s tests -v
o:
    python tests/test_smoke.py

Cubre: conversión KMZ/KML -> Excel/CSV/TSV/GeoJSON/GPX/KML/HTML (DD, DMS y
UTM), ida y vuelta KMZ -> CSV -> KMZ, plantillas en XLSX/CSV/TSV y la
biblioteca de íconos.
"""
from __future__ import annotations

import csv
import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.excel_to_kmz import (  # noqa: E402
    build_report_text,
    convert_excel_to_kmz,
    generate_template,
    template_headers,
)
from core.export_formats import resolve_export_format  # noqa: E402
from core.icon_library import IconLibrary  # noqa: E402
from core.kmz_to_excel import KmzToExcelOptions, convert_kmz_to_excel  # noqa: E402

KML_SAMPLE = """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
  <Document>
    <name>Ejemplo</name>
    <Style id="s_camara">
      <IconStyle><scale>1.2</scale><Icon><href>files/camara.png</href></Icon></IconStyle>
    </Style>
    <Placemark>
      <name>Camara &amp; 1</name>
      <styleUrl>#s_camara</styleUrl>
      <Point><coordinates>-75.578008,6.245078,0</coordinates></Point>
    </Placemark>
    <Placemark>
      <name>Poste norte</name>
      <Point><coordinates>-75.576831,6.244228,0</coordinates></Point>
    </Placemark>
    <Placemark>
      <name>Ruta sin punto</name>
      <LineString><coordinates>-75.5,6.2 -75.4,6.1</coordinates></LineString>
    </Placemark>
  </Document>
</kml>
"""


def _make_library(tmp: Path) -> IconLibrary:
    lib = IconLibrary(icons_directory=tmp / "icons_dir", config_file=tmp / "icons.json")
    pins = sorted((ROOT / "assets" / "pins").glob("*.png"))
    if pins:
        lib.import_many(pins)
    return lib


class ConversionSmokeTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.kmz = self.tmp / "ejemplo.kmz"
        png = (ROOT / "assets" / "pins" / "camara.png")
        with zipfile.ZipFile(self.kmz, "w") as zf:
            zf.writestr("doc.kml", KML_SAMPLE)
            if png.exists():
                zf.write(png, "files/camara.png")
        self.library = _make_library(self.tmp)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # ------------------------------------------------ KMZ/KML -> formatos
    def test_export_all_formats_dd_dms_utm(self) -> None:
        for ext in ("xlsx", "csv", "tsv", "geojson", "gpx", "kml", "html"):
            with self.subTest(ext=ext):
                out = self.tmp / f"salida.{ext}"
                opts = KmzToExcelOptions(formats={"DD", "DMS", "UTM"}, embed_thumbnails=True)
                result = convert_kmz_to_excel(self.kmz, out, opts)
                self.assertEqual(result.exported, 2, ext)
                self.assertEqual(result.skipped_no_point, 1, ext)
                self.assertEqual(result.output_format, ext, ext)
                self.assertTrue(out.exists(), ext)
                self.assertGreater(out.stat().st_size, 0, ext)

    def test_csv_content_and_columns(self) -> None:
        out = self.tmp / "salida.csv"
        convert_kmz_to_excel(self.kmz, out, KmzToExcelOptions(formats={"DD"}))
        with open(out, encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["Nombre"], "Camara & 1")
        self.assertAlmostEqual(float(rows[0]["Latitud"]), 6.245078, places=5)
        self.assertAlmostEqual(float(rows[0]["Longitud"]), -75.578008, places=5)
        self.assertIn("Icono", rows[0])

    def test_geojson_valid_json(self) -> None:
        out = self.tmp / "salida.geojson"
        convert_kmz_to_excel(self.kmz, out, KmzToExcelOptions(formats={"DD"}))
        data = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(data["type"], "FeatureCollection")
        self.assertEqual(len(data["features"]), 2)
        geom = data["features"][0]["geometry"]
        self.assertEqual(geom["type"], "Point")
        self.assertAlmostEqual(geom["coordinates"][0], -75.578008, places=5)

    def test_gpx_and_kml_are_well_formed_xml(self) -> None:
        for ext in ("gpx", "kml"):
            with self.subTest(ext=ext):
                out = self.tmp / f"salida.{ext}"
                convert_kmz_to_excel(self.kmz, out, KmzToExcelOptions(formats={"DD"}))
                root = ET.parse(out).getroot()
                self.assertTrue(root.tag.endswith(("gpx", "kml")), root.tag)

    def test_unsupported_extension_raises(self) -> None:
        with self.assertRaises(ValueError):
            convert_kmz_to_excel(self.kmz, self.tmp / "salida.doc", KmzToExcelOptions())

    def test_resolve_export_format_aliases(self) -> None:
        self.assertEqual(resolve_export_format("a.json"), "geojson")
        self.assertEqual(resolve_export_format("a.XLSX"), "xlsx")
        self.assertEqual(resolve_export_format("a"), "xlsx")

    def test_thumbnails_disabled_for_non_excel(self) -> None:
        out = self.tmp / "salida.csv"
        opts = KmzToExcelOptions(formats={"DD"}, embed_thumbnails=True)
        logs: list[str] = []
        result = convert_kmz_to_excel(self.kmz, out, opts, log=lambda m, l="info": logs.append(m))
        self.assertNotIn("Miniatura", result.output_columns)
        self.assertTrue(any("solo se incrustan en Excel" in m for m in logs))

    # ------------------------------------------------ CSV/TSV -> KMZ
    def test_csv_and_tsv_to_kmz(self) -> None:
        data = self.tmp / "datos.csv"
        data.write_text(
            "Nombre;Latitud;Longitud;Icono\n"
            "Punto A;6,245078;-75,578008;camara\n"
            "Punto B;abc;-75,5;\n"
            "Punto C;6,244;-75,577;\n",
            encoding="utf-8-sig",
        )
        out = self.tmp / "desde_csv.kmz"
        result = convert_excel_to_kmz(data, out, "DD", self.library, icon_mode="column")
        self.assertEqual(result.total_rows, 3)
        self.assertEqual(result.included, 2)
        self.assertEqual(result.omitted, 1)
        self.assertTrue(out.exists())
        with zipfile.ZipFile(out) as zf:
            names = zf.namelist()
            self.assertIn("doc.kml", names)
            root = ET.fromstring(zf.read("doc.kml"))
            placemarks = [e for e in root.iter() if e.tag.endswith("Placemark")]
            self.assertEqual(len(placemarks), 2)
            if (ROOT / "assets" / "pins" / "camara.png").exists():
                self.assertIn("camara.png", names)

        tsv = self.tmp / "datos.tsv"
        tsv.write_text("Nombre\tLatitud\tLongitud\nP1\t6.245\t-75.578\n", encoding="utf-8")
        out_tsv = self.tmp / "desde_tsv.kmz"
        res_tsv = convert_excel_to_kmz(tsv, out_tsv, "DD", self.library, icon_mode="none")
        self.assertEqual(res_tsv.included, 1)

    # ------------------------------------------------ plantillas
    def test_templates_xlsx_csv_tsv(self) -> None:
        for ext in ("xlsx", "csv", "tsv"):
            with self.subTest(ext=ext):
                path = self.tmp / f"plantilla_{ext}.{ext}"
                generate_template(path, "DD")
                self.assertTrue(path.exists())
                self.assertGreater(path.stat().st_size, 0)
        headers = template_headers("UTM")
        self.assertEqual(
            headers, ["Nombre", "UTM_Zona", "UTM_Hemisferio", "UTM_Este", "UTM_Norte", "Icono"]
        )

    def test_dms_and_utm_roundtrip_to_kmz(self) -> None:
        # KMZ -> CSV(DMS) -> KMZ
        out_csv = self.tmp / "dms.csv"
        convert_kmz_to_excel(self.kmz, out_csv, KmzToExcelOptions(formats={"DMS"}))
        out_kmz = self.tmp / "vuelta.kmz"
        result = convert_excel_to_kmz(out_csv, out_kmz, "DMS", self.library, icon_mode="none")
        self.assertEqual(result.included, 2)

        # KMZ -> CSV(UTM) -> KMZ (requiere pyproj)
        out_utm = self.tmp / "utm.csv"
        convert_kmz_to_excel(self.kmz, out_utm, KmzToExcelOptions(formats={"UTM"}))
        out_kmz2 = self.tmp / "vuelta_utm.kmz"
        result2 = convert_excel_to_kmz(out_utm, out_kmz2, "UTM", self.library, icon_mode="none")
        self.assertEqual(result2.included, 2)

    def test_report_text_contains_counts(self) -> None:
        csv_in = self.tmp / "r.csv"
        csv_in.write_text("Nombre,Latitud,Longitud\nA,6.2,-75.5\nB,mal,-75.5\n", encoding="utf-8")
        result = convert_excel_to_kmz(csv_in, self.tmp / "r.kmz", "DD", self.library, icon_mode="none")
        report = build_report_text(result, csv_in, "DD")
        self.assertIn("Total de filas del archivo    : 2", report)
        self.assertIn("Ubicaciones incluidas en KMZ  : 1", report)
        self.assertIn("Fila 3", report)


if __name__ == "__main__":
    unittest.main(verbosity=2)

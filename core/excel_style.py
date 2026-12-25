"""Estilos compartidos para las hojas de Excel generadas."""
from __future__ import annotations

from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

HEADER_FILL = PatternFill("solid", fgColor="1F2937")
HEADER_FONT = Font(bold=True, color="FFFFFF")
HEADER_ALIGNMENT = Alignment(horizontal="center", vertical="center", wrap_text=True)


def style_header_row(ws: Worksheet, row: int = 1) -> None:
    """Aplica el estilo de encabezado (fondo oscuro, texto blanco en negrita)."""
    for cell in ws[row]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = HEADER_ALIGNMENT
    ws.row_dimensions[row].height = 24


def autosize_columns(ws: Worksheet, headers: list[str], sample_rows: list[list], max_width: int = 42) -> None:
    """Ajusta el ancho de columnas según el contenido (con un máximo razonable)."""
    for idx, header in enumerate(headers, start=1):
        values = [str(header)] + [str(v) for row in sample_rows for v in [row[idx - 1] if idx - 1 < len(row) else ""]]
        width = max((len(v) for v in values), default=10) + 2
        ws.column_dimensions[get_column_letter(idx)].width = min(max(width, 10), max_width)


def style_dataframe_sheet(ws: Worksheet, df, max_width: int = 42) -> None:
    """Estiliza una hoja escrita desde un DataFrame de pandas."""
    style_header_row(ws, row=1)
    ws.freeze_panes = "A2"
    for idx, col in enumerate(df.columns, start=1):
        values = [str(col)]
        if len(df) > 0:
            values.extend(str(v) for v in df[col].head(200).tolist())
        width = max((len(v) for v in values), default=10) + 2
        ws.column_dimensions[get_column_letter(idx)].width = min(max(width, 10), max_width)

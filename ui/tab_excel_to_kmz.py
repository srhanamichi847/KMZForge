"""Pestaña 3: Excel -> KMZ (carga masiva)."""
from __future__ import annotations

import csv
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image

from core.excel_to_kmz import (
    ExcelToKmzResult,
    build_report_text,
    convert_excel_to_kmz,
    generate_template,
)
from ui.widgets import MetricCard, PathPicker, SafeScrollableFrame

FORMAT_OPTIONS = {
    "Grados Decimales (DD)": "DD",
    "Grados, Minutos y Segundos (DMS)": "DMS",
    "UTM (Zona / Hemisferio / Este / Norte)": "UTM",
}
DEFAULT_FORMAT = "Grados Decimales (DD)"


class ExcelToKmzTab(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self._last_report: str = ""
        self._last_result: ExcelToKmzResult | None = None
        self._build()

    def _build(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # Contenedor desplazable: la tarjeta completa (incluido el botón
        # "Generar KMZ") siempre es accesible en pantallas pequeñas o con
        # escalado DPI alto, evitando que se corte al maximizar.
        self.scroll = SafeScrollableFrame(self, fg_color="transparent", corner_radius=0)
        self.scroll.grid(row=0, column=0, sticky="nsew")
        self.scroll.grid_columnconfigure(0, weight=1)

        # ------------------------------------------------------------ tarjeta 1
        card = ctk.CTkFrame(self.scroll, corner_radius=12)
        card.grid(row=0, column=0, sticky="ew", padx=4, pady=(4, 8))
        card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            card,
            text="Convertir Excel o CSV a KMZ",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).grid(row=0, column=0, sticky="w", padx=16, pady=(14, 2))
        ctk.CTkLabel(
            card,
            text="Asigna íconos masivamente desde la Biblioteca de Íconos (columna 'Icono'), "
            "valida cada fila y empaqueta doc.kml + solo los PNG usados dentro del KMZ.",
            font=ctk.CTkFont(size=12),
            text_color="#9ca3af",
            wraplength=900,
            justify="left",
        ).grid(row=1, column=0, sticky="w", padx=16, pady=(0, 10))

        # Formato + plantilla
        format_row = ctk.CTkFrame(card, fg_color="transparent")
        format_row.grid(row=2, column=0, sticky="ew", padx=16, pady=6)
        format_row.grid_columnconfigure(2, weight=1)
        ctk.CTkLabel(
            format_row,
            text="Formato de coordenadas del Excel:",
            font=ctk.CTkFont(size=13, weight="bold"),
        ).grid(row=0, column=0, sticky="w", padx=(0, 10))
        self.format_var = ctk.StringVar(value=DEFAULT_FORMAT)
        self.format_menu = ctk.CTkOptionMenu(
            format_row,
            values=list(FORMAT_OPTIONS.keys()),
            variable=self.format_var,
            width=320,
            command=lambda *_: None,
        )
        self.format_menu.grid(row=0, column=1, sticky="w", padx=(0, 14))
        ctk.CTkButton(
            format_row,
            text="Generar plantilla",
            width=190,
            command=self._generate_template,
        ).grid(row=0, column=2, sticky="e")

        self.input_picker = PathPicker(
            card,
            "Archivo de entrada (.xlsx, .csv):",
            mode="open",
            filetypes=[
                ("Excel / CSV / TSV", "*.xlsx *.xlsm *.csv *.tsv"),
                ("Excel", "*.xlsx *.xlsm"),
                ("CSV", "*.csv"),
                ("TSV", "*.tsv"),
                ("Todos", "*.*"),
            ],
            placeholder_text="Selecciona el Excel o CSV con las ubicaciones",
            on_change=self._on_input_change,
        )
        self.input_picker.grid(row=3, column=0, sticky="ew", padx=16, pady=6)

        self.output_picker = PathPicker(
            card,
            "KMZ de salida (.kmz):",
            mode="save",
            filetypes=[("Google Earth KMZ", "*.kmz")],
            defaultextension=".kmz",
            placeholder_text="Ruta del archivo .kmz a generar",
        )
        self.output_picker.grid(row=4, column=0, sticky="ew", padx=16, pady=6)

        # --------------------------------------------------- asignación de íconos
        icon_card = ctk.CTkFrame(card, corner_radius=8, fg_color="#111827")
        icon_card.grid(row=5, column=0, sticky="ew", padx=16, pady=(8, 4))
        icon_card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            icon_card, text="Íconos en el KMZ", font=ctk.CTkFont(size=14, weight="bold")
        ).grid(row=0, column=0, sticky="w", padx=14, pady=(10, 2))
        ctk.CTkLabel(
            icon_card,
            text="Elige cómo se asigna e incrusta el ícono en cada punto del KMZ final:",
            font=ctk.CTkFont(size=12),
            text_color="#9ca3af",
        ).grid(row=1, column=0, sticky="w", padx=14, pady=(0, 6))

        self.icon_mode_var = ctk.StringVar(value="column")
        mode_frame = ctk.CTkFrame(icon_card, fg_color="transparent")
        mode_frame.grid(row=2, column=0, sticky="w", padx=14)
        ctk.CTkRadioButton(
            mode_frame,
            text="Por columna 'Icono' del Excel (un ícono distinto por fila)",
            variable=self.icon_mode_var,
            value="column",
            command=self._on_icon_mode_change,
        ).grid(row=0, column=0, sticky="w", pady=2)
        ctk.CTkRadioButton(
            mode_frame,
            text="Ícono único para todos los puntos",
            variable=self.icon_mode_var,
            value="global",
            command=self._on_icon_mode_change,
        ).grid(row=1, column=0, sticky="w", pady=2)
        ctk.CTkRadioButton(
            mode_frame,
            text="Sin íconos (pin estándar de Google Earth)",
            variable=self.icon_mode_var,
            value="none",
            command=self._on_icon_mode_change,
        ).grid(row=2, column=0, sticky="w", pady=2)

        # Fila de selección del ícono global (solo visible en modo "global")
        self.global_row = ctk.CTkFrame(icon_card, fg_color="transparent")
        self.global_row.grid(row=3, column=0, sticky="ew", padx=14, pady=(6, 12))
        self.global_row.grid_columnconfigure(1, weight=1)
        self.preview_label = ctk.CTkLabel(self.global_row, text="—", width=44, height=44)
        self.preview_label.grid(row=0, column=0, rowspan=2, padx=(0, 10))
        self.global_icon_var = ctk.StringVar(value="")
        self.global_icon_menu = ctk.CTkOptionMenu(
            self.global_row,
            values=[],
            variable=self.global_icon_var,
            width=240,
            command=self._on_global_icon_select,
        )
        self.global_icon_menu.grid(row=0, column=1, sticky="w", pady=(0, 4))
        self.import_icon_button = ctk.CTkButton(
            self.global_row,
            text="Importar PNG propio...",
            width=170,
            height=28,
            command=self._import_single_icon,
        )
        self.import_icon_button.grid(row=0, column=2, padx=(10, 0))
        self.global_icon_detail = ctk.CTkLabel(
            self.global_row,
            text="",
            text_color="#9ca3af",
            font=ctk.CTkFont(size=11),
            anchor="w",
        )
        self.global_icon_detail.grid(row=1, column=1, columnspan=2, sticky="w")
        self._preview_thumb_ref = None

        self.run_button = ctk.CTkButton(
            card,
            text="Generar KMZ",
            height=38,
            font=ctk.CTkFont(size=14, weight="bold"),
            command=self._run,
        )
        self.run_button.grid(row=6, column=0, sticky="w", padx=16, pady=(12, 16))
        self._refresh_icon_options()
        self._on_icon_mode_change()

        # ------------------------------------------------------------ métricas
        metrics = ctk.CTkFrame(self.scroll, fg_color="transparent")
        metrics.grid(row=1, column=0, sticky="ew", padx=4, pady=(0, 8))
        for col in range(3):
            metrics.grid_columnconfigure(col, weight=1)
        self.metric_total = MetricCard(metrics, "Total de filas del archivo", "#38bdf8")
        self.metric_total.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self.metric_included = MetricCard(metrics, "Ubicaciones incluidas", "#4ade80")
        self.metric_included.grid(row=0, column=1, sticky="ew", padx=8)
        self.metric_omitted = MetricCard(metrics, "Ubicaciones omitidas", "#f87171")
        self.metric_omitted.grid(row=0, column=2, sticky="ew", padx=(8, 0))

        # ------------------------------------------------------------ resultados
        result_card = ctk.CTkFrame(self.scroll, corner_radius=12)
        result_card.grid(row=2, column=0, sticky="ew", padx=4, pady=(0, 4))
        result_card.grid_columnconfigure(0, weight=1)
        result_card.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(result_card, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 4))
        header.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(header, text="Panel de resultados", font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=0, column=0, sticky="w"
        )
        self.export_button = ctk.CTkButton(
            header,
            text="Exportar reporte (.txt)",
            width=170,
            height=28,
            command=self._export_report,
        )
        self.export_button.grid(row=0, column=1)

        self.report_textbox = ctk.CTkTextbox(
            result_card,
            height=150,
            font=ctk.CTkFont(family="Consolas", size=11),
        )
        self.report_textbox.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 14))
        getattr(self.report_textbox, "_textbox", self.report_textbox).configure(wrap="word")
        self._set_report_text("Aún no se ha generado ningún KMZ.")
        self.report_textbox.configure(state="disabled")

    # ---------------------------------------------------------------- helpers
    def _selected_format(self) -> str:
        return FORMAT_OPTIONS.get(self.format_var.get(), "DD")

    def _set_report_text(self, text: str) -> None:
        self.report_textbox.configure(state="normal")
        self.report_textbox.delete("1.0", "end")
        self.report_textbox.insert("1.0", text)
        self.report_textbox.configure(state="disabled")

    def _on_input_change(self, path: str) -> None:
        candidate = Path(path)
        if candidate.suffix.lower() in (".xlsx", ".xlsm", ".csv", ".tsv"):
            self.output_picker.set_if_empty(candidate.with_suffix(".kmz"))

    # -------------------------------------------------------- asignación de íconos
    def _on_icon_mode_change(self) -> None:
        if self.icon_mode_var.get() == "global":
            self.global_row.grid()
        else:
            self.global_row.grid_remove()

    def _on_global_icon_select(self, _value: str) -> None:
        self._update_preview()

    def _refresh_icon_options(self) -> None:
        """Recarga la lista de íconos disponibles para el modo 'global'."""
        aliases = sorted({e.alias for e in self.app.library.list_icons()}, key=str.lower)
        self.global_icon_menu.configure(values=aliases)
        if self.global_icon_var.get() not in aliases:
            self.global_icon_var.set(aliases[0] if aliases else "")
        self._update_preview()

    def refresh_icons(self) -> None:
        """Llamado desde la ventana principal cuando cambia la biblioteca."""
        self._refresh_icon_options()

    def _update_preview(self) -> None:
        alias = self.global_icon_var.get()
        entry = self.app.library.find(alias) if alias else None
        if entry is None:
            self.preview_label.configure(image=None, text="—")
            self.global_icon_detail.configure(
                text="Selecciona un ícono de la biblioteca o importa un PNG propio."
            )
            return
        try:
            with Image.open(self.app.library.icon_path(entry)) as image:
                image = image.convert("RGBA")
                ctk_image = ctk.CTkImage(light_image=image, dark_image=image, size=(44, 44))
            self._preview_thumb_ref = ctk_image
            self.preview_label.configure(image=ctk_image, text="")
        except Exception:
            self.preview_label.configure(image=None, text="PNG inválido")
        self.global_icon_detail.configure(text=f"{entry.filename}  ·  escala {entry.scale:g}")

    def _import_single_icon(self) -> None:
        paths = filedialog.askopenfilenames(
            parent=self,
            title="Selecciona uno o varios PNG",
            filetypes=[("Imágenes PNG", "*.png"), ("Todos los archivos", "*.*")],
        )
        if not paths:
            return
        added, errors = self.app.library.import_many(list(paths))
        for entry in added:
            self.app.log(f"Ícono importado: '{entry.alias}' ({entry.filename})", "ok")
        for file_name, reason in errors:
            self.app.log(f"No se pudo importar {Path(file_name).name}: {reason}", "error")
        if added:
            self.global_icon_var.set(added[-1].alias)
        self._refresh_icon_options()
        if added:
            self.app.refresh_library_tab()

    # -------------------------------------------------------------- plantilla
    def _generate_template(self) -> None:
        fmt = self._selected_format()
        path = filedialog.asksaveasfilename(
            parent=self,
            title="Guardar plantilla",
            defaultextension=".xlsx",
            initialfile=f"plantilla_kmzforge_{fmt.lower()}.xlsx",
            filetypes=[
                ("Excel", "*.xlsx"),
                ("CSV (separado por comas)", "*.csv"),
                ("TSV (separado por tabulaciones)", "*.tsv"),
            ],
        )
        if not path:
            return
        path_obj = Path(path)
        if path_obj.suffix.lower() not in (".xlsx", ".csv", ".tsv"):
            path_obj = path_obj.with_suffix(".xlsx")
        try:
            generate_template(path_obj, fmt, log=self.app.log)
        except Exception as exc:
            self.app.log(f"Error al generar la plantilla: {exc}", "error")
            messagebox.showerror("Plantilla", str(exc), parent=self)
            return
        messagebox.showinfo(
            "Plantilla generada",
            f"Se creó la plantilla ({fmt}):\n{path_obj}\n\nIncluye filas de ejemplo; bórralas antes de convertir.",
            parent=self,
        )

    # ------------------------------------------------------------- conversión
    def _run(self) -> None:
        if self.app.busy:
            messagebox.showinfo("Proceso en curso", "Ya hay una tarea ejecutándose. Espera o cancélala.", parent=self)
            return

        input_text = self.input_picker.get()
        if not input_text:
            messagebox.showwarning("Falta el archivo", "Selecciona el Excel (.xlsx) o CSV de entrada.", parent=self)
            return
        input_path = Path(input_text)
        if not input_path.exists():
            messagebox.showerror("Archivo no encontrado", f"No existe:\n{input_path}", parent=self)
            return
        if input_path.suffix.lower() not in (".xlsx", ".xlsm", ".csv", ".tsv", ".txt"):
            messagebox.showwarning(
                "Extensión no válida", "El archivo de entrada debe ser .xlsx, .xlsm, .csv o .tsv", parent=self
            )
            return

        # Selección manual de la ruta de guardado (diálogo nativo "Guardar como...")
        if not self.output_picker.get():
            self.output_picker.set(input_path.with_suffix(".kmz"))
        chosen = self.output_picker.prompt("Guardar KMZ como...")
        if not chosen:
            return
        output_path = Path(chosen)
        if output_path.suffix.lower() != ".kmz":
            output_path = output_path.with_suffix(".kmz")
            self.output_picker.set(output_path)

        fmt = self._selected_format()
        library = self.app.library

        icon_mode = self.icon_mode_var.get()
        global_icon = None
        if icon_mode == "global":
            global_icon = self.global_icon_var.get()
            if not global_icon:
                messagebox.showwarning(
                    "Falta el ícono", "Selecciona un ícono único para aplicar a todos los puntos.", parent=self
                )
                return
            if self.app.library.find(global_icon) is None:
                messagebox.showwarning(
                    "Ícono no encontrado", f"El ícono '{global_icon}' no está en la biblioteca.", parent=self
                )
                return

        def work(cancel_event) -> None:
            log = self.app.thread_log()
            progress = self.app.thread_progress()
            result = convert_excel_to_kmz(
                input_path,
                output_path,
                fmt,
                library,
                log=log,
                progress=progress,
                cancel_event=cancel_event,
                icon_mode=icon_mode,
                global_icon=global_icon,
            )
            report = build_report_text(result, input_path, fmt)
            self.app.post_ui(lambda: self._on_success(result, report))

        self.app.run_background("Excel/CSV → KMZ", work)

    def _on_success(self, result: ExcelToKmzResult, report: str) -> None:
        self._last_result = result
        self.metric_total.set_value(result.total_rows)
        self.metric_included.set_value(result.included)
        self.metric_omitted.set_value(result.omitted)
        self._last_report = report
        self._set_report_text(report)
        self.app.log("Conversión a KMZ finalizada.", "ok")

    def _export_report(self) -> None:
        if not self._last_report:
            messagebox.showinfo(
                "Exportar reporte", "Todavía no hay un reporte; primero genera un KMZ.", parent=self
            )
            return
        path = filedialog.asksaveasfilename(
            parent=self,
            title="Guardar reporte como",
            defaultextension=".txt",
            initialfile="reporte_conversion.txt",
            filetypes=[("Archivo de texto", "*.txt"), ("CSV (detalle de filas)", "*.csv")],
        )
        if not path:
            return
        path_obj = Path(path)
        try:
            if path_obj.suffix.lower() == ".csv":
                self._write_report_csv(path_obj)
            else:
                if path_obj.suffix.lower() != ".txt":
                    path_obj = path_obj.with_suffix(".txt")
                path_obj.write_text(self._last_report, encoding="utf-8")
        except OSError as exc:
            messagebox.showerror("Exportar reporte", f"No se pudo guardar:\n{exc}", parent=self)
            return
        self.app.log(f"Reporte exportado: {path_obj}", "ok")

    def _write_report_csv(self, path: Path) -> None:
        """Exporta el detalle de errores y advertencias como CSV."""
        result = self._last_result
        rows: list[tuple[str, int, str, str]] = []
        if result is not None:
            rows += [("error", i.fila, i.nombre, i.motivo) for i in result.errors]
            rows += [("advertencia", i.fila, i.nombre, i.motivo) for i in result.warnings]
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:
            writer = csv.writer(fh)
            writer.writerow(["tipo", "fila", "nombre", "motivo"])
            writer.writerows(rows)

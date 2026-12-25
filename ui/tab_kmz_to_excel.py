"""Pestaña 1: KMZ / KML -> Excel."""
from __future__ import annotations

from pathlib import Path
from tkinter import messagebox

import customtkinter as ctk

from core.kmz_to_excel import KmzToExcelOptions, KmzToExcelResult, convert_kmz_to_excel
from ui.widgets import PathPicker


class KmzToExcelTab(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self._build()

    def _build(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        card = ctk.CTkFrame(self, corner_radius=12)
        card.grid(row=0, column=0, sticky="ew", padx=4, pady=(4, 8))
        card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            card,
            text="Convertir KMZ o KML a Excel",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).grid(row=0, column=0, sticky="w", padx=16, pady=(14, 4))
        ctk.CTkLabel(
            card,
            text="Lee el KML directamente desde el KMZ (sin archivos temporales), extrae los íconos PNG incrustados y exporta coordenadas en DD, DMS y/o UTM.",
            font=ctk.CTkFont(size=12),
            text_color="#9ca3af",
            wraplength=900,
            justify="left",
        ).grid(row=1, column=0, sticky="w", padx=16, pady=(0, 10))

        self.input_picker = PathPicker(
            card,
            "Archivo KMZ / KML de entrada:",
            mode="open",
            filetypes=[("Google Earth", "*.kmz *.kml"), ("KMZ", "*.kmz"), ("KML", "*.kml"), ("Todos", "*.*")],
            placeholder_text="Selecciona un archivo .kmz o .kml",
            on_change=self._on_input_change,
        )
        self.input_picker.grid(row=2, column=0, sticky="ew", padx=16, pady=6)

        self.output_picker = PathPicker(
            card,
            "Excel de salida (.xlsx):",
            mode="save",
            filetypes=[("Excel", "*.xlsx")],
            defaultextension=".xlsx",
            placeholder_text="Ruta del archivo .xlsx a generar",
        )
        self.output_picker.grid(row=3, column=0, sticky="ew", padx=16, pady=6)

        # Formatos de coordenadas
        formats_frame = ctk.CTkFrame(card, fg_color="transparent")
        formats_frame.grid(row=4, column=0, sticky="ew", padx=16, pady=(10, 2))
        ctk.CTkLabel(
            formats_frame, text="Formatos de coordenadas a exportar:", font=ctk.CTkFont(size=13, weight="bold")
        ).grid(row=0, column=0, sticky="w", pady=(0, 4))
        self.var_dd = ctk.BooleanVar(value=True)
        self.var_dms = ctk.BooleanVar(value=False)
        self.var_utm = ctk.BooleanVar(value=False)
        checks = ctk.CTkFrame(formats_frame, fg_color="transparent")
        checks.grid(row=1, column=0, sticky="w")
        ctk.CTkCheckBox(checks, text="Grados Decimales (DD)  →  columnas Latitud y Longitud", variable=self.var_dd).grid(
            row=0, column=0, sticky="w", pady=2
        )
        ctk.CTkCheckBox(
            checks,
            text="Grados, Minutos y Segundos (DMS)  →  columnas Latitud_DMS y Longitud_DMS (ej: 6°15'06.5\"N)",
            variable=self.var_dms,
        ).grid(row=1, column=0, sticky="w", pady=2)
        ctk.CTkCheckBox(
            checks,
            text="UTM  →  columnas UTM_Zona, UTM_Hemisferio, UTM_Este, UTM_Norte",
            variable=self.var_utm,
        ).grid(row=2, column=0, sticky="w", pady=2)

        # Opciones
        options_frame = ctk.CTkFrame(card, fg_color="transparent")
        options_frame.grid(row=5, column=0, sticky="ew", padx=16, pady=(10, 2))
        options_frame.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            options_frame, text="Opciones:", font=ctk.CTkFont(size=13, weight="bold")
        ).grid(row=0, column=0, sticky="w", pady=(0, 4))
        self.var_extract = ctk.BooleanVar(value=False)
        self.var_embed = ctk.BooleanVar(value=False)
        self.var_import = ctk.BooleanVar(value=False)
        opts = ctk.CTkFrame(options_frame, fg_color="transparent")
        opts.grid(row=1, column=0, sticky="w")
        ctk.CTkCheckBox(
            opts,
            text="Extraer iconos del KMZ",
            variable=self.var_extract,
            command=self._on_extract_toggle,
        ).grid(row=0, column=0, sticky="w", pady=2)
        ctk.CTkCheckBox(
            opts,
            text="Incrustar miniatura del ícono en una columna del Excel",
            variable=self.var_embed,
        ).grid(row=1, column=0, sticky="w", pady=2)
        ctk.CTkCheckBox(
            opts,
            text="Importar automáticamente los íconos extraídos a mi Biblioteca de Íconos",
            variable=self.var_import,
        ).grid(row=2, column=0, sticky="w", pady=2)

        # Carpeta destino de los iconos (solo visible si "Extraer iconos" está marcado)
        self.icons_folder_picker = PathPicker(
            options_frame,
            "Carpeta para los iconos:",
            mode="folder",
            placeholder_text="Elige dónde guardar los PNG extraídos",
        )
        self.icons_folder_picker.grid(row=2, column=0, sticky="ew", pady=(8, 2))
        self.icons_folder_picker.grid_remove()

        self.run_button = ctk.CTkButton(
            card,
            text="Convertir a Excel",
            height=38,
            font=ctk.CTkFont(size=14, weight="bold"),
            command=self._run,
        )
        self.run_button.grid(row=6, column=0, sticky="w", padx=16, pady=(14, 16))

        # Panel de resultado
        result_card = ctk.CTkFrame(self, corner_radius=12)
        result_card.grid(row=1, column=0, sticky="new", padx=4, pady=(0, 4))
        result_card.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            result_card, text="Resumen de la última conversión", font=ctk.CTkFont(size=13, weight="bold")
        ).grid(row=0, column=0, sticky="w", padx=16, pady=(12, 4))
        self.result_label = ctk.CTkLabel(
            result_card,
            text="Aún no se ha realizado ninguna conversión.",
            justify="left",
            anchor="w",
            font=ctk.CTkFont(size=12),
            text_color="#d1d5db",
            wraplength=880,
        )
        self.result_label.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 14))

    # ------------------------------------------------------------------ lógica
    def _on_extract_toggle(self) -> None:
        if self.var_extract.get():
            self.icons_folder_picker.grid()
        else:
            self.icons_folder_picker.grid_remove()

    def _on_input_change(self, path: str) -> None:
        candidate = Path(path)
        if candidate.suffix.lower() in (".kmz", ".kml"):
            self.output_picker.set_if_empty(candidate.with_suffix(".xlsx"))
        elif candidate.suffix.lower() == ".xlsx":
            self.output_picker.set_if_empty(candidate)

    def _run(self) -> None:
        if self.app.busy:
            messagebox.showinfo("Proceso en curso", "Ya hay una tarea ejecutándose. Espera o cancélala.", parent=self)
            return

        input_text = self.input_picker.get()
        if not input_text:
            messagebox.showwarning("Falta el archivo", "Selecciona el archivo KMZ o KML de entrada.", parent=self)
            return
        input_path = Path(input_text)
        if not input_path.exists():
            messagebox.showerror("Archivo no encontrado", f"No existe:\n{input_path}", parent=self)
            return
        if input_path.suffix.lower() not in (".kmz", ".kml"):
            messagebox.showwarning("Extensión no válida", "El archivo de entrada debe ser .kmz o .kml.", parent=self)
            return

        # Selección manual de la ruta de guardado (diálogo nativo "Guardar como...")
        if not self.output_picker.get():
            self.output_picker.set(input_path.with_suffix(".xlsx"))
        chosen = self.output_picker.prompt("Guardar Excel como...")
        if not chosen:
            return
        output_path = Path(chosen)
        if output_path.suffix.lower() != ".xlsx":
            output_path = output_path.with_suffix(".xlsx")
            self.output_picker.set(output_path)

        formats: set[str] = set()
        if self.var_dd.get():
            formats.add("DD")
        if self.var_dms.get():
            formats.add("DMS")
        if self.var_utm.get():
            formats.add("UTM")
        if not formats:
            messagebox.showwarning(
                "Sin formatos", "Selecciona al menos un formato de coordenadas (DD, DMS o UTM).", parent=self
            )
            return

        extract_icons = bool(self.var_extract.get())
        icons_folder: Path | None = None
        if extract_icons:
            if not self.icons_folder_picker.get():
                self.icons_folder_picker.set(output_path.parent / "iconos_extraidos")
            chosen_folder = self.icons_folder_picker.prompt("Elegir carpeta para los iconos extraídos")
            if not chosen_folder:
                return
            icons_folder = Path(chosen_folder)

        options = KmzToExcelOptions(
            formats=formats,
            extract_icons=extract_icons,
            embed_thumbnails=bool(self.var_embed.get()),
            import_to_library=bool(self.var_import.get()),
            icons_folder=icons_folder,
        )
        library = self.app.library if options.import_to_library else None

        def work(cancel_event) -> None:
            log = self.app.thread_log()
            progress = self.app.thread_progress()
            result = convert_kmz_to_excel(
                input_path,
                output_path,
                options,
                library=library,
                log=log,
                progress=progress,
                cancel_event=cancel_event,
            )
            self.app.post_ui(lambda: self._on_success(result))

        self.app.run_background("KMZ/KML → Excel", work)

    def _on_success(self, result: KmzToExcelResult) -> None:
        lines = [
            f"Archivo generado: {result.output_path}",
            f"Placemarks encontrados: {result.total_placemarks}   |   Exportadas: {result.exported}   |   Omitidas: {result.skipped} "
            f"({result.skipped_no_point} sin punto)",
            f"Columnas: {', '.join(result.output_columns)}",
        ]
        if result.extracted_icon_files:
            lines.append(
                f"Íconos extraídos: {len(result.extracted_icon_files)} en '{result.icons_folder}' "
                f"({', '.join(result.extracted_icon_files[:8])}"
                f"{'...' if len(result.extracted_icon_files) > 8 else ''})"
            )
        else:
            lines.append("Íconos extraídos: ninguno")
        if result.imported_icons:
            lines.append(f"Importados a la Biblioteca: {', '.join(result.imported_icons)}")
        self.result_label.configure(text="\n".join(lines))

        if result.imported_icons:
            self.app.refresh_library_tab()

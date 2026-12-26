"""Ventana principal de KMZForge."""
from __future__ import annotations

import os
import queue
import threading
import traceback
from pathlib import Path
from typing import Callable

import customtkinter as ctk
from tkinter import messagebox

from core.icon_library import IconLibrary
from core.paths import APP_NAME, APP_VERSION
from core.resources import app_icon_path, asset_path, bundled_pins_dir
from core.utils import ConversionCancelled
from ui.tab_excel_to_kmz import ExcelToKmzTab
from ui.tab_icons import IconLibraryTab
from ui.tab_kmz_to_excel import KmzToExcelTab
from ui.widgets import LogConsole


class App(ctk.CTk):
    """Aplicación de escritorio con 3 pestañas, barra de progreso y consola de logs."""

    def __init__(self) -> None:
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        # className fija el WM_CLASS en X11/Wayland para asociar el .desktop y su icono
        super().__init__(className=APP_NAME)

        self._window_icon = None  # referencia viva del PhotoImage del icono
        self.title(f"{APP_NAME} {APP_VERSION}")
        width, height = self._initial_size()
        self.geometry(f"{width}x{height}")
        self.minsize(min(900, width), min(560, height))

        self.library = IconLibrary()
        self._ui_queue: queue.Queue[Callable[[], None]] = queue.Queue()
        self._cancel_event: threading.Event | None = None
        self._busy: bool = False

        self._apply_window_icon()
        self._build_ui()
        self._poll_queue()
        seeded = self._seed_bundled_icons()
        if seeded:
            self.log(f"Pines precargados importados a la biblioteca: {', '.join(seeded)}", "info")
        self.log(f"{APP_NAME} listo. Biblioteca de íconos en: {self.library.icons_dir}", "info")

    # -------------------------------------------------------------- recursos
    def report_callback_exception(self, exc, val, tb) -> None:
        """Envía los errores de callbacks de Tk a la consola de la app."""
        message = str(val)
        # Errores internos de la rueda del ratón en CTkScrollableFrame: ignorar
        if isinstance(val, AttributeError) and "has no attribute 'master'" in message:
            return
        try:
            self.log(f"Error interno de la interfaz: {type(val).__name__}: {message}", "error")
        except Exception:
            pass

    def _initial_size(self) -> tuple[int, int]:
        """Tamaño inicial adaptado a la pantalla real (evita cortes en portátiles)."""
        try:
            screen_w = self.winfo_screenwidth()
            screen_h = self.winfo_screenheight()
        except Exception:
            return 1120, 940
        if screen_w <= 0 or screen_h <= 0:
            return 1120, 940
        width = max(860, min(1120, screen_w - 60))
        height = max(560, min(940, screen_h - 120))
        return width, height

    def _apply_window_icon(self) -> None:
        """Carga el icono de la ventana de forma segura (desarrollo, .exe y Flatpak)."""
        try:
            if os.name == "nt":
                ico = asset_path("icon.ico")
                if ico is not None:
                    self.iconbitmap(default=str(ico))
        except Exception:
            pass
        try:
            png = asset_path("icon_512.png") or asset_path("icon.png")
            if png is None:
                png = app_icon_path(prefer_ico=False)
            if png is not None:
                from PIL import Image, ImageTk

                with Image.open(png) as image:
                    icon = image.convert("RGBA")
                    icon.thumbnail((192, 192), Image.LANCZOS)
                    self._window_icon = ImageTk.PhotoImage(icon)
                self.iconphoto(True, self._window_icon)
        except Exception:
            pass

    def _seed_bundled_icons(self) -> list[str]:
        """En la primera ejecución importa los pines PNG incluidos con la app."""
        pins_dir = bundled_pins_dir()
        if pins_dir is None or self.library.list_icons():
            return []
        added, errors = self.library.import_many(sorted(pins_dir.glob("*.png")))
        for path_str, reason in errors:
            self.log(f"No se pudo precargar el pin {Path(path_str).name}: {reason}", "warn")
        return [entry.alias for entry in added]

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # Cabecera
        header = ctk.CTkFrame(self, corner_radius=0, fg_color="#111827")
        header.grid(row=0, column=0, sticky="ew")
        header.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            header,
            text=APP_NAME,
            font=ctk.CTkFont(size=24, weight="bold"),
        ).grid(row=0, column=0, sticky="w", padx=18, pady=(12, 0))
        ctk.CTkLabel(
            header,
            text="Conversión KMZ/KML ↔ Excel, CSV, GeoJSON, GPX y más, con biblioteca de íconos PNG",
            font=ctk.CTkFont(size=12),
            text_color="#9ca3af",
        ).grid(row=1, column=0, sticky="w", padx=18, pady=(0, 12))

        # Pestañas
        self.tabview = ctk.CTkTabview(self)
        self.tabview.grid(row=1, column=0, sticky="nsew", padx=12, pady=8)

        tab_kmz = self.tabview.add("KMZ / KML → Excel")
        tab_icons = self.tabview.add("Biblioteca de Íconos")
        tab_excel = self.tabview.add("Excel → KMZ")
        for tab in (tab_kmz, tab_icons, tab_excel):
            tab.grid_columnconfigure(0, weight=1)
            tab.grid_rowconfigure(0, weight=1)

        self.tab_kmz = KmzToExcelTab(tab_kmz, self)
        self.tab_kmz.grid(row=0, column=0, sticky="nsew")

        self.tab_icons = IconLibraryTab(tab_icons, self)
        self.tab_icons.grid(row=0, column=0, sticky="nsew")

        self.tab_excel = ExcelToKmzTab(tab_excel, self)
        self.tab_excel.grid(row=0, column=0, sticky="nsew")

        # Barra inferior: progreso + consola
        bottom = ctk.CTkFrame(self, corner_radius=0, fg_color="#111827")
        bottom.grid(row=2, column=0, sticky="ew")
        bottom.grid_columnconfigure(1, weight=1)

        self.status_label = ctk.CTkLabel(bottom, text="Listo", font=ctk.CTkFont(size=12), anchor="w")
        self.status_label.grid(row=0, column=0, sticky="w", padx=(16, 10), pady=(8, 2))
        self.progress = ctk.CTkProgressBar(bottom, height=12)
        self.progress.grid(row=0, column=1, sticky="ew", padx=4, pady=(8, 2))
        self.progress.set(0)
        self.cancel_button = ctk.CTkButton(
            bottom,
            text="Cancelar",
            width=90,
            height=26,
            fg_color="#7f1d1d",
            hover_color="#991b1b",
            state="disabled",
            command=self.cancel_current_task,
        )
        self.cancel_button.grid(row=0, column=2, padx=(10, 16), pady=(8, 2))

        self.log_console = LogConsole(bottom, height=110)
        self.log_console.grid(row=1, column=0, columnspan=3, sticky="ew", padx=12, pady=(0, 10))
        self.grid_rowconfigure(2, weight=0)

    # ------------------------------------------------- cola de eventos UI
    def post_ui(self, callback: Callable[[], None]) -> None:
        """Programa una función para ejecutarse en el hilo de la interfaz."""
        self._ui_queue.put(callback)

    def _poll_queue(self) -> None:
        try:
            while True:
                callback = self._ui_queue.get_nowait()
                try:
                    callback()
                except Exception:
                    self.log(f"Error interno de la interfaz:\n{traceback.format_exc()}", "error")
        except queue.Empty:
            pass
        self.after(60, self._poll_queue)

    # ------------------------------------------------------------- logging
    def log(self, message: str, level: str = "info") -> None:
        """Escribe en la consola de logs (debe llamarse en el hilo de UI)."""
        self.log_console.log(message, level)

    def thread_log(self) -> Callable[[str, str], None]:
        """Devuelve una función de log segura para usar desde hilos de trabajo."""

        def _log(message: str, level: str = "info") -> None:
            self.post_ui(lambda m=message, lv=level: self.log(m, lv))

        return _log

    def thread_progress(self) -> Callable[[int, int], None]:
        """Devuelve una función de progreso segura para usar desde hilos de trabajo."""

        def _progress(done: int, total: int) -> None:
            self.post_ui(lambda d=done, t=total: self.set_progress(d, t))

        return _progress

    def set_progress(self, done: int, total: int) -> None:
        if total <= 0:
            self.progress.set(0)
            self.status_label.configure(text="Procesando...")
            return
        fraction = max(0.0, min(1.0, done / total))
        self.progress.set(fraction)
        self.status_label.configure(text=f"Procesando... {done}/{total}")

    # ------------------------------------------------------------- tareas
    @property
    def busy(self) -> bool:
        return self._busy

    def run_background(self, task_name: str, work: Callable[[threading.Event], None]) -> None:
        """Ejecuta ``work(cancel_event)`` en un hilo sin congelar la interfaz."""
        if self._busy:
            return
        self._busy = True
        self._cancel_event = threading.Event()
        self.cancel_button.configure(state="normal")
        self.status_label.configure(text=f"Ejecutando: {task_name}...")
        self.progress.set(0)
        self.log(f"--- Iniciando: {task_name} ---", "title")

        cancel_event = self._cancel_event

        def worker() -> None:
            success = False
            try:
                work(cancel_event)
                success = True
            except ConversionCancelled:
                self.post_ui(lambda: self.log("Proceso cancelado por el usuario.", "warn"))
            except Exception as exc:
                error_message = str(exc)
                traceback_text = traceback.format_exc()

                def report_error(message=error_message, tb=traceback_text) -> None:
                    self.log(f"Error: {message}", "error")
                    self.log(tb, "error")
                    messagebox.showerror("Error", message, parent=self)

                self.post_ui(report_error)
            finally:
                self.post_ui(lambda: self._finish_task(task_name, success))

        threading.Thread(target=worker, name=f"worker-{task_name}", daemon=True).start()

    def _finish_task(self, task_name: str, success: bool) -> None:
        self._busy = False
        self._cancel_event = None
        self.cancel_button.configure(state="disabled")
        self.status_label.configure(text=f"{task_name}: {'completado' if success else 'no completado'}")
        if success:
            self.progress.set(1.0)
        else:
            self.progress.set(0)

    def cancel_current_task(self) -> None:
        if self._cancel_event is not None and not self._cancel_event.is_set():
            self._cancel_event.set()
            self.cancel_button.configure(state="disabled")
            self.status_label.configure(text="Cancelando...")
            self.log("Cancelación solicitada; esperando a que termine la tarea actual...", "warn")

    # ------------------------------------------------------------- biblioteca
    def refresh_library_tab(self) -> None:
        """Refresca la pestaña de la biblioteca y las listas de íconos dependientes."""
        self.tab_icons.refresh()
        self.tab_excel.refresh_icons()


def run_app() -> None:
    app = App()
    app.mainloop()

"""Widgets reutilizables de la interfaz."""
from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Callable, Optional

import customtkinter as ctk

LEVEL_COLORS = {
    "info": "#d1d5db",
    "ok": "#4ade80",
    "warn": "#fbbf24",
    "error": "#f87171",
    "title": "#38bdf8",
}


class LogConsole(ctk.CTkFrame):
    """Consola de logs integrada con colores por nivel y exportación a .txt."""

    def __init__(self, master, height: int = 150):
        super().__init__(master, fg_color="transparent")
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=2)
        header.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(header, text="Consola de logs", font=ctk.CTkFont(size=12, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=(6, 0)
        )
        ctk.CTkButton(
            header,
            text="Exportar log (.txt)",
            width=150,
            height=26,
            command=self.export_log,
        ).grid(row=0, column=1, padx=(6, 0))
        ctk.CTkButton(
            header,
            text="Limpiar",
            width=80,
            height=26,
            fg_color="#374151",
            hover_color="#4b5563",
            command=self.clear,
        ).grid(row=0, column=2, padx=(6, 0))

        self.textbox = ctk.CTkTextbox(
            self,
            height=height,
            font=ctk.CTkFont(family="Consolas", size=11),
        )
        self.textbox.grid(row=1, column=0, sticky="nsew", padx=2, pady=(4, 0))
        self._configure_tags()
        self._tk_text().configure(wrap="word")
        self.set_enabled(False)

    def _tk_text(self) -> tk.Text:
        return getattr(self.textbox, "_textbox", self.textbox)

    def _configure_tags(self) -> None:
        widget = self._tk_text()
        for name, color in LEVEL_COLORS.items():
            widget.tag_config(name, foreground=color)

    def set_enabled(self, enabled: bool) -> None:
        self.textbox.configure(state="normal" if enabled else "disabled")

    def _append(self, text: str, tag: str) -> None:
        widget = self._tk_text()
        widget.configure(state="normal")
        widget.insert("end", text, (tag,))
        widget.see("end")
        widget.configure(state="disabled")

    def log(self, message: str, level: str = "info") -> None:
        """Agrega una línea a la consola."""
        tag = level if level in LEVEL_COLORS else "info"
        self._append(f"{message}\n", tag)

    def clear(self) -> None:
        widget = self._tk_text()
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.configure(state="disabled")

    def get_text(self) -> str:
        return self.textbox.get("1.0", "end").strip()

    def export_log(self, parent=None, initial_name: str = "log_kmzforge.txt") -> Optional[Path]:
        """Guarda el contenido de la consola en un archivo .txt."""
        if parent is None:
            parent = self.winfo_toplevel()
        content = self.get_text()
        if not content:
            messagebox.showinfo("Exportar log", "La consola está vacía; no hay nada que exportar.", parent=parent)
            return None
        path = filedialog.asksaveasfilename(
            parent=parent,
            title="Guardar log como",
            defaultextension=".txt",
            initialfile=initial_name,
            filetypes=[("Archivo de texto", "*.txt"), ("Todos los archivos", "*.*")],
        )
        if not path:
            return None
        try:
            Path(path).write_text(self.get_text() + "\n", encoding="utf-8")
        except OSError as exc:
            messagebox.showerror("Exportar log", f"No se pudo guardar el archivo:\n{exc}", parent=parent)
            return None
        return Path(path)


class PathPicker(ctk.CTkFrame):
    """Campo de ruta con botón Examinar (apertura o guardado)."""

    def __init__(
        self,
        master,
        label: str,
        mode: str = "open",
        filetypes: Optional[list[tuple[str, str]]] = None,
        defaultextension: Optional[str] = None,
        placeholder_text: str = "",
        on_change: Optional[Callable[[str], None]] = None,
        label_width: int = 190,
    ):
        super().__init__(master, fg_color="transparent")
        self.mode = mode
        self.filetypes = filetypes or [("Todos los archivos", "*.*")]
        self.defaultextension = defaultextension
        self.on_change = on_change

        self.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(self, text=label, width=label_width, anchor="w").grid(row=0, column=0, sticky="w")
        self.var = tk.StringVar(master=self)
        self.entry = ctk.CTkEntry(self, textvariable=self.var, placeholder_text=placeholder_text)
        self.entry.grid(row=0, column=1, sticky="ew", padx=(4, 4))
        ctk.CTkButton(self, text="Examinar...", width=100, command=self.browse).grid(row=0, column=2)

    def get(self) -> str:
        return self.var.get().strip()

    def set(self, value: str | Path) -> None:
        self.var.set(str(value or ""))

    def set_if_empty(self, value: str | Path) -> None:
        if not self.get():
            self.set(value)

    def _initial_dir(self) -> Optional[str]:
        current = self.get()
        if current:
            path = Path(current)
            if path.is_dir():
                return str(path)
            if path.parent.exists():
                return str(path.parent)
        return None

    def browse(self) -> None:
        initial = self._initial_dir()
        if self.mode == "open":
            path = filedialog.askopenfilename(title="Seleccionar archivo", filetypes=self.filetypes, initialdir=initial)
        elif self.mode == "folder":
            path = filedialog.askdirectory(title="Seleccionar carpeta", initialdir=initial)
        else:
            options = {"title": "Guardar archivo", "filetypes": self.filetypes, "initialdir": initial}
            if self.defaultextension:
                options["defaultextension"] = self.defaultextension
            current = self.get()
            if current:
                options["initialfile"] = Path(current).name
            path = filedialog.asksaveasfilename(**options)
        if path:
            self.set(path)
            if self.on_change:
                self.on_change(path)

    def prompt(self, title: str = "Guardar archivo") -> str | None:
        """Abre el diálogo nativo correspondiente y devuelve la ruta elegida (o None).

        Se usa desde los botones de acción para forzar la selección manual de
        la ruta de guardado cada vez que se exporta/genera un archivo.
        """
        initial = self._initial_dir()
        if self.mode == "folder":
            path = filedialog.askdirectory(parent=self, title=title, initialdir=initial)
        elif self.mode == "save":
            options = {"parent": self, "title": title, "filetypes": self.filetypes, "initialdir": initial}
            if self.defaultextension:
                options["defaultextension"] = self.defaultextension
            current = self.get()
            if current:
                options["initialfile"] = Path(current).name
            path = filedialog.asksaveasfilename(**options)
        else:
            path = filedialog.askopenfilename(parent=self, title=title, filetypes=self.filetypes, initialdir=initial)
        if path:
            self.set(path)
            if self.on_change:
                self.on_change(path)
            return path
        return None


class MetricCard(ctk.CTkFrame):
    """Tarjeta con título y valor grande (para resúmenes)."""

    def __init__(self, master, title: str, color: str = "#38bdf8"):
        super().__init__(master, corner_radius=10, fg_color="#1f2937")
        self.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(self, text=title, font=ctk.CTkFont(size=12), text_color="#9ca3af").grid(
            row=0, column=0, padx=14, pady=(10, 0), sticky="w"
        )
        self.value_label = ctk.CTkLabel(
            self, text="—", font=ctk.CTkFont(size=26, weight="bold"), text_color=color
        )
        self.value_label.grid(row=1, column=0, padx=14, pady=(0, 10), sticky="w")

    def set_value(self, value) -> None:
        self.value_label.configure(text=str(value))


class SafeScrollableFrame(ctk.CTkScrollableFrame):
    """``CTkScrollableFrame`` tolerante a eventos de rueda con widgets no registrados.

    CustomTkinter 5.2.x enlaza la rueda del ratón de forma global y su
    ``_check_if_valid_scroll`` asume que ``event.widget`` siempre es un objeto
    con ``.master``. En ciertas plataformas (Linux/X11 y algunos widgets
    internos o ya destruidos de Tk) ``event.widget`` llega como ``str`` y el
    scroll lanza ``AttributeError: 'str' object has no attribute 'master'``.
    Esta subclase reemplaza esa comprobación por una versión defensiva.
    """

    def _check_if_valid_scroll(self, widget) -> bool:
        seen: set[int] = set()
        visited = 0
        while widget is not None and visited < 100:
            visited += 1
            if isinstance(widget, str):
                try:
                    widget = self.nametowidget(widget)
                except Exception:
                    return False
                continue
            if widget is self._parent_canvas:
                return True
            if isinstance(widget, (ctk.CTkScrollbar, ctk.CTkSlider, ctk.CTkTextbox)):
                return False
            if isinstance(widget, ctk.CTkScrollableFrame):
                return getattr(widget, "_parent_canvas", None) is self._parent_canvas
            if id(widget) in seen:
                return False
            seen.add(id(widget))
            widget = getattr(widget, "master", None)
        return False

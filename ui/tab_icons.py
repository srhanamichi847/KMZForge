"""Pestaña 2: Biblioteca de Íconos (PNG)."""
from __future__ import annotations

from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image as PILImage

from core.icon_library import IconEntry
from core.utils import normalize_key

GRID_COLUMNS = 2
THUMB_SIZE = 56


class IconLibraryTab(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self._thumb_refs: list = []
        self._build()
        self.refresh()

    def _build(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        top = ctk.CTkFrame(self, corner_radius=12)
        top.grid(row=0, column=0, sticky="ew", padx=4, pady=(4, 8))
        top.grid_columnconfigure(3, weight=1)

        ctk.CTkButton(
            top,
            text="➕ Importar PNG(s)...",
            width=170,
            height=34,
            font=ctk.CTkFont(size=13, weight="bold"),
            command=self._import_icons,
        ).grid(row=0, column=0, padx=(14, 8), pady=12)

        ctk.CTkButton(
            top,
            text="Recargar",
            width=100,
            height=34,
            fg_color="#374151",
            hover_color="#4b5563",
            command=self._reload,
        ).grid(row=0, column=1, padx=(0, 12), pady=12)

        self.search_var = ctk.StringVar()
        self.search_entry = ctk.CTkEntry(
            top,
            textvariable=self.search_var,
            placeholder_text="Buscar por alias o archivo...",
            width=260,
        )
        self.search_entry.grid(row=0, column=2, padx=(0, 12), pady=12, sticky="w")
        self.search_var.trace_add("write", lambda *_: self._render_grid())

        self.count_label = ctk.CTkLabel(top, text="", text_color="#9ca3af", font=ctk.CTkFont(size=12))
        self.count_label.grid(row=0, column=3, padx=(0, 14), pady=12, sticky="e")

        ctk.CTkLabel(
            top,
            text="Los PNG se guardan en la carpeta persistente de datos (data/icons). "
            "El alias es el nombre clave que usarás en la columna 'Icono' del Excel.",
            font=ctk.CTkFont(size=11),
            text_color="#9ca3af",
            justify="left",
            wraplength=880,
        ).grid(row=1, column=0, columnspan=4, sticky="w", padx=14, pady=(0, 10))

        self.grid_frame = ctk.CTkScrollableFrame(self, corner_radius=12)
        self.grid_frame.grid(row=1, column=0, sticky="nsew", padx=4, pady=(0, 4))
        for col in range(GRID_COLUMNS):
            self.grid_frame.grid_columnconfigure(col, weight=1)

    # ------------------------------------------------------------------ datos
    def _reload(self) -> None:
        self.app.library.reload()
        self.refresh()
        self.app.log("Biblioteca de íconos recargada desde disco.", "info")

    def _filtered_icons(self) -> list[IconEntry]:
        icons = self.app.library.list_icons()
        query = normalize_key(self.search_var.get())
        if query:
            icons = [
                icon
                for icon in icons
                if query in normalize_key(icon.alias) or query in normalize_key(icon.filename)
            ]
        return sorted(icons, key=lambda e: (not e.is_default, e.alias.lower()))

    def refresh(self) -> None:
        """Reconstruye la cuadrícula de íconos."""
        self._render_grid()

    def _render_grid(self) -> None:
        for child in list(self.grid_frame.winfo_children()):
            child.destroy()
        self._thumb_refs.clear()

        icons = self._filtered_icons()
        total = len(self.app.library.list_icons())
        if not icons:
            text = (
                "La biblioteca está vacía.\nUsa 'Importar PNG(s)...' para agregar tus íconos."
                if total == 0
                else "No hay íconos que coincidan con la búsqueda."
            )
            ctk.CTkLabel(
                self.grid_frame,
                text=text,
                justify="center",
                font=ctk.CTkFont(size=14),
                text_color="#9ca3af",
            ).grid(row=0, column=0, columnspan=GRID_COLUMNS, pady=40)
            self.count_label.configure(text=f"{total} íconos")
            return

        self.count_label.configure(text=f"Mostrando {len(icons)} de {total} íconos")
        for index, entry in enumerate(icons):
            row, col = divmod(index, GRID_COLUMNS)
            card = self._build_card(entry)
            card.grid(row=row, column=col, sticky="nsew", padx=8, pady=8)

    def _load_thumbnail(self, entry: IconEntry):
        try:
            path = self.app.library.icon_path(entry)
            with PILImage.open(path) as image:
                image = image.convert("RGBA")
                ctk_image = ctk.CTkImage(light_image=image, dark_image=image, size=(THUMB_SIZE, THUMB_SIZE))
            self._thumb_refs.append(ctk_image)
            return ctk_image
        except Exception:
            return None

    def _build_card(self, entry: IconEntry) -> ctk.CTkFrame:
        card = ctk.CTkFrame(self.grid_frame, corner_radius=10, fg_color="#1f2937")
        card.grid_columnconfigure(1, weight=1)

        thumb = self._load_thumbnail(entry)
        if thumb is not None:
            image_label = ctk.CTkLabel(card, image=thumb, text="")
        else:
            image_label = ctk.CTkLabel(
                card, text="PNG inválido", width=THUMB_SIZE, height=THUMB_SIZE, text_color="#f87171"
            )
        image_label.grid(row=0, column=0, rowspan=3, padx=(12, 10), pady=12, sticky="n")

        alias_frame = ctk.CTkFrame(card, fg_color="transparent")
        alias_frame.grid(row=0, column=1, sticky="ew", padx=(0, 12), pady=(12, 0))
        ctk.CTkLabel(alias_frame, text=entry.alias, font=ctk.CTkFont(size=14, weight="bold"), anchor="w").grid(
            row=0, column=0, sticky="w"
        )
        if entry.is_default:
            ctk.CTkLabel(
                alias_frame,
                text="★ Predeterminado",
                font=ctk.CTkFont(size=11, weight="bold"),
                text_color="#fbbf24",
            ).grid(row=0, column=1, padx=(8, 0), sticky="w")

        ctk.CTkLabel(
            card,
            text=f"{entry.filename}  ·  escala {entry.scale:g}",
            font=ctk.CTkFont(size=11),
            text_color="#9ca3af",
            anchor="w",
        ).grid(row=1, column=1, sticky="w", padx=(0, 12), pady=(2, 8))

        buttons = ctk.CTkFrame(card, fg_color="transparent")
        buttons.grid(row=2, column=1, sticky="w", padx=(0, 12), pady=(0, 12))
        default_btn = ctk.CTkButton(
            buttons,
            text="★ Predeterminado" if not entry.is_default else "★ Es predeterminado",
            width=132,
            height=28,
            font=ctk.CTkFont(size=12),
            state="disabled" if entry.is_default else "normal",
            command=lambda e=entry: self._set_default(e),
        )
        default_btn.grid(row=0, column=0, padx=(0, 6))
        ctk.CTkButton(
            buttons,
            text="Editar",
            width=72,
            height=28,
            font=ctk.CTkFont(size=12),
            command=lambda e=entry: self._edit_icon(e),
        ).grid(row=0, column=1, padx=(0, 6))
        ctk.CTkButton(
            buttons,
            text="Eliminar",
            width=78,
            height=28,
            font=ctk.CTkFont(size=12),
            fg_color="#7f1d1d",
            hover_color="#991b1b",
            command=lambda e=entry: self._delete_icon(e),
        ).grid(row=0, column=2)

        return card

    # --------------------------------------------------------------- acciones
    def _import_icons(self) -> None:
        paths = filedialog.askopenfilenames(
            parent=self,
            title="Selecciona uno o varios íconos PNG",
            filetypes=[("Imágenes PNG", "*.png"), ("Todos los archivos", "*.*")],
        )
        if not paths:
            return
        added, errors = self.app.library.import_many(list(paths))
        for entry in added:
            self.app.log(f"Ícono importado: alias '{entry.alias}' ({entry.filename})", "ok")
        for file_name, reason in errors:
            self.app.log(f"No se pudo importar {Path(file_name).name}: {reason}", "error")
        if added:
            self.refresh()

    def _set_default(self, entry: IconEntry) -> None:
        try:
            self.app.library.set_default(entry.alias)
            self.app.log(f"Ícono predeterminado: '{entry.alias}'", "ok")
            self.refresh()
        except Exception as exc:
            messagebox.showerror("Biblioteca de íconos", str(exc), parent=self)

    def _delete_icon(self, entry: IconEntry) -> None:
        if not messagebox.askyesno(
            "Eliminar ícono",
            f"¿Eliminar el ícono '{entry.alias}' de la biblioteca?\n\nArchivo: {entry.filename}",
            parent=self,
        ):
            return
        try:
            self.app.library.delete_icon(entry.alias)
            self.app.log(f"Ícono eliminado: '{entry.alias}'", "warn")
            self.refresh()
        except Exception as exc:
            messagebox.showerror("Biblioteca de íconos", str(exc), parent=self)

    def _edit_icon(self, entry: IconEntry) -> None:
        dialog = ctk.CTkToplevel(self)
        dialog.title(f"Editar ícono: {entry.alias}")
        dialog.geometry("420x240")
        dialog.resizable(False, False)
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()

        dialog.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(dialog, text="Alias / nombre clave:").grid(row=0, column=0, sticky="w", padx=16, pady=(18, 8))
        alias_var = ctk.StringVar(value=entry.alias)
        alias_entry = ctk.CTkEntry(dialog, textvariable=alias_var)
        alias_entry.grid(row=0, column=1, sticky="ew", padx=(0, 16), pady=(18, 8))

        ctk.CTkLabel(dialog, text="Escala en Google Earth:").grid(row=1, column=0, sticky="w", padx=16, pady=8)
        scale_var = ctk.StringVar(value=f"{entry.scale:g}")
        ctk.CTkEntry(dialog, textvariable=scale_var).grid(row=1, column=1, sticky="ew", padx=(0, 16), pady=8)

        ctk.CTkLabel(
            dialog,
            text=f"Archivo: {entry.filename}",
            text_color="#9ca3af",
            font=ctk.CTkFont(size=11),
        ).grid(row=2, column=0, columnspan=2, sticky="w", padx=16, pady=(4, 8))

        def save() -> None:
            try:
                updated = self.app.library.update_icon(
                    entry.alias, new_alias=alias_var.get(), scale=scale_var.get().replace(",", ".").strip()
                )
            except ValueError as exc:
                messagebox.showerror("Datos inválidos", str(exc), parent=dialog)
                return
            except Exception as exc:
                messagebox.showerror("Error", str(exc), parent=dialog)
                return
            self.app.log(f"Ícono actualizado: '{updated.alias}' (escala {updated.scale:g})", "ok")
            dialog.destroy()
            self.refresh()

        buttons = ctk.CTkFrame(dialog, fg_color="transparent")
        buttons.grid(row=3, column=0, columnspan=2, pady=(18, 12))
        ctk.CTkButton(buttons, text="Guardar", width=110, command=save).grid(row=0, column=0, padx=6)
        ctk.CTkButton(
            buttons, text="Cancelar", width=110, fg_color="#374151", hover_color="#4b5563", command=dialog.destroy
        ).grid(row=0, column=1, padx=6)

        alias_entry.focus_set()
        dialog.bind("<Return>", lambda _event: save())
        dialog.bind("<Escape>", lambda _event: dialog.destroy())

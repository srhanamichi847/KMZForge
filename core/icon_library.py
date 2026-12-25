"""Biblioteca persistente de íconos PNG.

Estructura en disco:
    <data>/icons/<archivo>.png
    <data>/icons.json  ->  {"version": 1, "icons": [{"alias", "filename", "scale", "is_default"}]}
"""
from __future__ import annotations

import json
import shutil
import threading
from dataclasses import asdict, dataclass
from pathlib import Path

from .paths import icons_config_path, icons_dir
from .utils import normalize_key, safe_filename

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
CONFIG_VERSION = 1


@dataclass
class IconEntry:
    """Entrada de la biblioteca de íconos."""

    alias: str
    filename: str
    scale: float = 1.0
    is_default: bool = False

    def to_dict(self) -> dict:
        data = asdict(self)
        data["scale"] = float(self.scale)
        data["is_default"] = bool(self.is_default)
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "IconEntry":
        alias = str(data.get("alias", "")).strip()
        filename = str(data.get("filename", "")).strip()
        if not alias or not filename:
            raise ValueError("entrada de ícono incompleta")
        try:
            scale = float(data.get("scale", 1.0))
        except (TypeError, ValueError):
            scale = 1.0
        if scale <= 0:
            scale = 1.0
        return cls(alias=alias, filename=filename, scale=scale, is_default=bool(data.get("is_default", False)))


class IconLibrary:
    """Gestión de íconos PNG con alias, escala y predeterminado."""

    def __init__(self, icons_directory: Path | None = None, config_file: Path | None = None):
        self.icons_dir = Path(icons_directory) if icons_directory else icons_dir()
        self.config_path = Path(config_file) if config_file else icons_config_path()
        self.icons_dir.mkdir(parents=True, exist_ok=True)
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._icons: list[IconEntry] = []
        self.reload()

    # ------------------------------------------------------------------ carga
    def reload(self) -> None:
        """Recarga la configuración desde disco."""
        with self._lock:
            icons: list[IconEntry] = []
            if self.config_path.exists():
                try:
                    raw = json.loads(self.config_path.read_text(encoding="utf-8"))
                    entries = raw.get("icons", []) if isinstance(raw, dict) else raw
                    for item in entries:
                        try:
                            entry = IconEntry.from_dict(item)
                        except (ValueError, TypeError, AttributeError):
                            continue
                        # Solo se conservan entradas cuyo PNG exista en disco
                        if (self.icons_dir / entry.filename).exists():
                            icons.append(entry)
                except Exception:
                    icons = []
            self._icons = icons
            self._ensure_single_default()
            if self.config_path.exists():
                self._save()

    def _save(self) -> None:
        payload = {"version": CONFIG_VERSION, "icons": [e.to_dict() for e in self._icons]}
        temp = self.config_path.with_suffix(".json.tmp")
        temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(self.config_path)

    def _ensure_single_default(self) -> None:
        if not self._icons:
            return
        defaults = [e for e in self._icons if e.is_default]
        if len(defaults) == 1:
            return
        for entry in self._icons:
            entry.is_default = False
        (defaults[0] if defaults else self._icons[0]).is_default = True

    # ---------------------------------------------------------------- consulta
    def list_icons(self) -> list[IconEntry]:
        with self._lock:
            return [IconEntry(**e.to_dict()) for e in self._icons]

    def icon_path(self, entry: IconEntry | str) -> Path:
        if isinstance(entry, str):
            found = self.find(entry)
            if found is None:
                raise KeyError(f"Ícono no encontrado: {entry}")
            entry = found
        return self.icons_dir / entry.filename

    def find(self, value: str | None) -> IconEntry | None:
        """Busca un ícono por alias o por nombre de archivo (sin distinguir mayúsculas, tildes, espacios ni .png)."""
        key = normalize_key(value)
        if not key:
            return None
        with self._lock:
            for entry in self._icons:
                if normalize_key(entry.alias) == key:
                    return IconEntry(**entry.to_dict())
            for entry in self._icons:
                if normalize_key(entry.filename) == key:
                    return IconEntry(**entry.to_dict())
        return None

    def default_icon(self) -> IconEntry | None:
        with self._lock:
            for entry in self._icons:
                if entry.is_default:
                    return IconEntry(**entry.to_dict())
            if self._icons:
                return IconEntry(**self._icons[0].to_dict())
        return None

    # --------------------------------------------------------------- escritura
    def _unique_alias(self, alias: str, exclude_key: str | None = None) -> str:
        base = alias.strip() or "icono"
        existing = {normalize_key(e.alias) for e in self._icons if normalize_key(e.alias) != exclude_key}
        candidate = base
        counter = 2
        while normalize_key(candidate) in existing:
            candidate = f"{base}_{counter}"
            counter += 1
        return candidate

    def _unique_filename(self, filename: str, data: bytes) -> str:
        name = safe_filename(filename, "icono.png")
        if not name.lower().endswith(".png"):
            name += ".png"
        stem, suffix = name[:-4], name[-4:]
        candidate = name
        counter = 2
        while (self.icons_dir / candidate).exists():
            existing_path = self.icons_dir / candidate
            if existing_path.read_bytes() == data:
                return candidate  # mismo archivo ya almacenado
            candidate = f"{stem}_{counter}{suffix}"
            counter += 1
        return candidate

    def import_bytes(
        self,
        filename: str,
        data: bytes,
        alias: str | None = None,
        scale: float = 1.0,
        overwrite: bool = False,
    ) -> IconEntry:
        """Agrega un PNG a la biblioteca desde bytes."""
        if not data:
            raise ValueError("el archivo PNG está vacío")
        if not data.startswith(_PNG_SIGNATURE):
            raise ValueError("el archivo no es un PNG válido")
        try:
            scale_value = float(scale)
        except (TypeError, ValueError):
            scale_value = 1.0
        if scale_value <= 0:
            scale_value = 1.0

        base_alias = (alias if alias is not None else Path(filename).stem) or Path(filename).stem or "icono"
        base_alias = str(base_alias).strip() or "icono"

        with self._lock:
            existing = self.find(base_alias)
            if existing is not None and not overwrite:
                # Si ya existe el mismo alias con exactamente el mismo PNG, se reutiliza
                existing_path = self.icons_dir / existing.filename
                try:
                    if existing_path.exists() and existing_path.read_bytes() == data:
                        return IconEntry(**existing.to_dict())
                except OSError:
                    pass
            if existing is not None and overwrite:
                # Reemplaza el contenido del mismo archivo y actualiza escala/alias
                target = self.icons_dir / existing.filename
                try:
                    same_content = target.exists() and target.read_bytes() == data
                except OSError:
                    same_content = False
                if not same_content:
                    # Si el contenido cambia, se guarda con nombre único
                    target.unlink(missing_ok=True)
                    new_name = self._unique_filename(filename, data)
                    target = self.icons_dir / new_name
                    target.write_bytes(data)
                entry = self._find_entry_ref(existing.alias)
                if entry is not None:
                    entry.filename = target.name
                    entry.alias = base_alias
                    entry.scale = scale_value
                    self._save()
                    return IconEntry(**entry.to_dict())

            unique_alias = self._unique_alias(base_alias)
            stored_name = self._unique_filename(filename, data)
            (self.icons_dir / stored_name).write_bytes(data)
            entry = IconEntry(alias=unique_alias, filename=stored_name, scale=scale_value, is_default=not self._icons)
            self._icons.append(entry)
            self._ensure_single_default()
            self._save()
            return IconEntry(**entry.to_dict())

    def import_icon(self, path: str | Path, alias: str | None = None, scale: float = 1.0) -> IconEntry:
        """Importa un archivo PNG desde disco."""
        source = Path(path)
        if not source.exists() or not source.is_file():
            raise FileNotFoundError(f"No existe el archivo: {source}")
        return self.import_bytes(source.name, source.read_bytes(), alias=alias, scale=scale)

    def import_many(self, paths: list[str | Path]) -> tuple[list[IconEntry], list[tuple[str, str]]]:
        """Importación en lote. Devuelve (importados, errores[(archivo, motivo)])."""
        added: list[IconEntry] = []
        errors: list[tuple[str, str]] = []
        for item in paths:
            try:
                added.append(self.import_icon(item))
            except Exception as exc:
                errors.append((str(item), str(exc)))
        return added, errors

    def _find_entry_ref(self, alias: str) -> IconEntry | None:
        key = normalize_key(alias)
        for entry in self._icons:
            if normalize_key(entry.alias) == key:
                return entry
        return None

    def update_icon(self, alias: str, new_alias: str | None = None, scale: float | None = None) -> IconEntry:
        """Edita el alias y/o la escala de un ícono existente."""
        with self._lock:
            entry = self._find_entry_ref(alias)
            if entry is None:
                raise KeyError(f"Ícono no encontrado: {alias}")

            if new_alias is not None:
                candidate = str(new_alias).strip()
                if not candidate:
                    raise ValueError("el alias no puede estar vacío")
                other_keys = {normalize_key(e.alias) for e in self._icons if e is not entry}
                if normalize_key(candidate) in other_keys:
                    raise ValueError(f"ya existe un ícono con el alias '{candidate}'")
                entry.alias = candidate

            if scale is not None:
                try:
                    scale_value = float(scale)
                except (TypeError, ValueError) as exc:
                    raise ValueError("la escala debe ser un número positivo") from exc
                if scale_value <= 0:
                    raise ValueError("la escala debe ser un número positivo")
                entry.scale = scale_value

            self._save()
            return IconEntry(**entry.to_dict())

    def set_default(self, alias: str) -> IconEntry:
        """Marca un ícono como predeterminado."""
        with self._lock:
            entry = self._find_entry_ref(alias)
            if entry is None:
                raise KeyError(f"Ícono no encontrado: {alias}")
            for item in self._icons:
                item.is_default = False
            entry.is_default = True
            self._save()
            return IconEntry(**entry.to_dict())

    def delete_icon(self, alias: str, delete_file: bool = True) -> None:
        """Elimina un ícono de la biblioteca (y su PNG si no lo usa otra entrada)."""
        with self._lock:
            entry = self._find_entry_ref(alias)
            if entry is None:
                raise KeyError(f"Ícono no encontrado: {alias}")
            self._icons.remove(entry)
            if delete_file:
                still_used = any(e.filename == entry.filename for e in self._icons)
                if not still_used:
                    (self.icons_dir / entry.filename).unlink(missing_ok=True)
            self._ensure_single_default()
            self._save()

    def copy_to(self, entry: IconEntry, destination: Path) -> Path:
        """Copia el PNG de un ícono a otra carpeta."""
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.icon_path(entry), destination)
        return destination

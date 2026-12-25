"""Punto de entrada de KMZForge — conversión bidireccional KMZ/KML ⇄ Excel."""
from __future__ import annotations

import os
import sys
from pathlib import Path

# Asegura que los paquetes locales (core, ui) se encuentren al ejecutar como script
if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))


def _set_windows_app_id() -> None:
    """Agrupa la ventana bajo su propio icono en la barra de tareas de Windows."""
    if os.name != "nt":
        return
    try:
        import ctypes

        from core.paths import APP_ID

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:
        pass


def main() -> int:
    _set_windows_app_id()
    from ui.app import run_app

    run_app()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

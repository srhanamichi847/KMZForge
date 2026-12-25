# -*- mode: python ; coding: utf-8 -*-
"""Especificación de PyInstaller para KMZForge (Windows .exe).

Modo ventana sin consola (--windowed), archivo único (--onefile) y nombre
de salida ``KMZForge.exe``.

Compilar con:
    pyinstaller --noconfirm --clean KMZForge.spec

Incluye:
- Recursos de CustomTkinter (temas JSON) mediante ``collect_all``.
- DLL y datos PROJ de ``pyproj`` (imprescindibles para las conversiones UTM).
- ``assets/`` con el icono de la app y los pines PNG precargados.

La biblioteca de íconos del usuario NO se empaqueta: se crea en
``<dir del exe>/data`` o en ``%APPDATA%/KMZForge/data`` (ver core/paths.py).
"""
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH).resolve()  # carpeta del .spec (raíz del proyecto)

datas = []
binaries = []
hiddenimports = []

# Recursos, binarios y módulos ocultos de las dependencias críticas
for package in ("customtkinter", "pyproj"):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

# Recursos propios: icono de la app y pines PNG precargados
for asset in ("assets/icon.ico", "assets/icon_512.png"):
    asset_path = ROOT / asset
    if asset_path.is_file():
        datas.append((str(asset_path), "assets"))

pins_dir = ROOT / "assets" / "pins"
if pins_dir.is_dir():
    datas.append((str(pins_dir), "assets/pins"))

hiddenimports += [
    "openpyxl",
    "openpyxl.cell._writer",
    "openpyxl.styles",
    "openpyxl.drawing.image",
    "openpyxl.worksheet.worksheet",
    "PIL._tkinter_finder",
    "pandas",
    "tkinter",
    "tkinter.filedialog",
    "tkinter.messagebox",
]

icon_file = ROOT / "assets" / "icon.ico"
ICON = str(icon_file) if icon_file.is_file() else None

a = Analysis(
    ["main.py"],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["matplotlib", "scipy", "IPython", "notebook", "pytest"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="KMZForge",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,  # --windowed: sin consola
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=ICON,  # assets/icon.ico como icono oficial del .exe
)

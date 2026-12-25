<p align="center">
  <img src="assets/icon.png" alt="Icono de KMZForge" width="220">
</p>

<h1 align="center">KMZForge</h1>

<p align="center">
  Aplicación de escritorio para convertir <strong>KMZ/KML ⇄ Excel</strong> con biblioteca de íconos PNG,
  coordenadas DD / DMS / UTM y validación por fila.
</p>

---

## Descripción

**KMZForge** convierte archivos de Google Earth (`.kmz` / `.kml`) a Excel (`.xlsx`) y de vuelta a KMZ,
manteniendo los íconos PNG de los pines. Está pensada para quien gestiona ubicaciones masivas
(torres, cámaras, postes, clientes, reservas) en Google Earth y necesita ida y vuelta con hojas de cálculo.

Interfaz moderna en modo oscuro (CustomTkinter) con tres pestañas, barra de progreso, cancelación
de tareas, consola de logs integrada y diálogos nativos para elegir dónde guardar.

## Funciones principales

### KMZ / KML → Excel
- Lee el KML directamente desde el ZIP en memoria (no crea archivos temporales).
- Exporta coordenadas en uno o varios formatos a la vez:
  - **DD**: `Latitud`, `Longitud`
  - **DMS**: `Latitud_DMS`, `Longitud_DMS` (ej. `6°14'42.3"N`)
  - **UTM**: `UTM_Zona`, `UTM_Hemisferio`, `UTM_Este`, `UTM_Norte`
- Resuelve `<styleUrl>` con `<Style>` y `<StyleMap>` (par `normal`) hasta `<Icon><href>`.
- **Extracción opcional** ("Extraer iconos del KMZ") a la carpeta que elijas.
- Opcional: miniatura del ícono incrustada en el Excel e importación automática a la biblioteca.

### Biblioteca de íconos PNG
- Importación en lote de PNG, con alias, escala (`<scale>` de Google Earth) y predeterminado.
- Buscador, miniaturas, editar, eliminar y recargar.
- Los alias se comparan sin distinguir mayúsculas, tildes, espacios ni `.png`.

### Excel → KMZ
- **Plantilla Excel** lista para llenar (`Nombre`, coordenadas e `Icono`).
- **Tres modos de íconos**:
  - Por columna `Icono` (un ícono distinto por fila).
  - Ícono único para todos los puntos (con vista previa).
  - Sin íconos (pin estándar de Google Earth).
- Validación por fila (rangos `-90..90` / `-180..180`, vacíos, no numéricos, íconos inexistentes):
  las filas inválidas se omiten sin abortar y se reportan con su número de fila.
- `doc.kml` construido con `xml.etree.ElementTree` (escape correcto de `&`, `<`, `>`).
- El KMZ final contiene solo `doc.kml` + los PNG realmente usados.
- Resumen final: **Total de filas**, **Incluidas**, **Omitidas**, detalle de errores y exportación a `.txt`.

## Instalación

### Windows (KMZForge.exe)

1. Descarga `KMZForge.exe` desde la página de [Releases](../../releases/latest).
2. Ejecútalo directamente: es un archivo único, no requiere instalación ni Python.
3. La biblioteca de íconos se guarda en `data/` junto al `.exe` (o en
   `%APPDATA%\KMZForge\data` si esa carpeta no es escribible).
4. En la primera ejecución se importan automáticamente los pines precargados (`camara`, `poste`).

> Si Windows SmartScreen muestra un aviso por ser un ejecutable sin firmar, elige
> "Más información → Ejecutar de todas formas".

### Linux (KMZForge.flatpak)

1. Descarga `KMZForge.flatpak` desde [Releases](../../releases/latest).
2. Instálalo e inícialo:

```bash
flatpak install --user --reinstall KMZForge.flatpak
flatpak run io.github.srhanamichi847.KMZForge
```

También aparece en el menú de aplicaciones como **KMZForge**.

Los datos se guardan en `~/.var/app/io.github.srhanamichi847.KMZForge/data/KMZForge`.

### Desde el código fuente (Linux / Windows)

```bash
python -m venv .venv
# Windows:  .venv\Scripts\activate
# Linux:    source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

> En Linux, Tkinter debe estar instalado en el sistema: `sudo apt install python3-tk`.
> En Windows viene incluido con Python 3.11+.

## Uso rápido

1. **KMZ / KML → Excel**: elige el `.kmz`/`.kml`, marca los formatos de coordenadas y pulsa
   *Convertir a Excel*. Si marcas *Extraer iconos del KMZ* te pedirá la carpeta de destino.
2. **Biblioteca de Íconos**: importa tus PNG y ajusta alias/escala si lo necesitas.
3. **Excel → KMZ**: elige el formato de coordenadas, carga tu Excel, decide cómo asignar los
   íconos y pulsa *Generar KMZ*. Revisa el panel de resultados.

## Compilación local

### Iconos (Windows y Linux)

```bash
python scripts/prepare_icons.py
# Opcional: si tu icon.png tiene fondo blanco sólido
python scripts/prepare_icons.py --remove-white-bg
```

Genera `assets/icon.ico` (16–256 px) y `assets/icon_512.png`.

### Ejecutable de Windows

```bat
build_windows.bat
```

o manualmente:

```bat
py -3.11 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt pyinstaller
python scripts\prepare_icons.py
pyinstaller --noconfirm --clean KMZForge.spec
```

Resultado: `dist\KMZForge.exe` (archivo único, sin consola, con `assets/icon.ico` como icono).

### Flatpak para Linux

Requisitos: `flatpak-builder` y el runtime/SDK de Flatpak (el script intenta instalarlos desde Flathub).

```bash
sudo apt install flatpak flatpak-builder
bash build_flatpak.sh
```

Resultado: `KMZForge.flatpak` en la raíz del proyecto.

## Estructura del proyecto

```
KMZForge/
├── assets/                      # Icono de la app (icon.png, icon.ico, icon_512.png) y pines precargados
├── core/                        # Lógica: coordenadas, biblioteca de íconos, KMZ↔Excel, rutas y recursos
├── ui/                          # Interfaz CustomTkinter (pestañas, widgets, ventana)
├── scripts/prepare_icons.py     # Genera icon.ico e icon_512.png desde assets/icon.png
├── flatpak/                     # .desktop, .metainfo.xml, launcher y deps Python (wheels)
├── main.py                      # Punto de entrada
├── KMZForge.spec                # PyInstaller (Windows)
├── build_windows.bat            # Compilación .exe en Windows
├── build_flatpak.sh             # Compilación .flatpak en Linux
├── io.github.srhanamichi847.KMZForge.yml   # Manifiesto Flatpak
└── .github/workflows/release.yml     # CI: compila .exe y .flatpak al publicar un tag v*
```

## Licencia

MIT — ver [LICENSE](LICENSE).

#!/bin/sh
# Lanzador de KMZForge dentro del sandbox de Flatpak
export PYTHONPATH="/app/share/KMZForge${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONDONTWRITEBYTECODE=1
exec python3 /app/share/KMZForge/main.py "$@"

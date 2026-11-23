"""Exporta el esquema OpenAPI de la API para generar los tipos del frontend.

Uso: `uv run python scripts/export_openapi.py > ../frontend/openapi.json`
"""

import json
import os
import sys

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://openapi@localhost/openapi")

# Requiere DATABASE_URL antes de importar la app.
from app.main import create_app

json.dump(create_app().openapi(), sys.stdout, ensure_ascii=False, indent=2)
sys.stdout.write("\n")

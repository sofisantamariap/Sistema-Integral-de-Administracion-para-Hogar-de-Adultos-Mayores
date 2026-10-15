
import os
from pathlib import Path

import oracledb
from dotenv import dotenv_values

# Ruta absoluta al archivo .env que está junto a conexion.py
RUTA_ENV = Path(__file__).resolve().parent / ".env"

# Leer directamente la configuración del archivo
CONFIG = dotenv_values(RUTA_ENV, encoding="utf-8-sig")

print("Archivo de configuración:", RUTA_ENV)
print("¿Existe?", RUTA_ENV.is_file())
print("¿DB_USER tiene valor?", bool((CONFIG.get("DB_USER") or "").strip()))
print("¿DB_PASSWORD tiene valor?", bool((CONFIG.get("DB_PASSWORD") or "").strip()))


def obtener_conexion():
    usuario = (
        CONFIG.get("DB_USER")
        or os.getenv("DB_USER")
        or ""
    ).strip()

    contrasena = (
        CONFIG.get("DB_PASSWORD")
        or os.getenv("DB_PASSWORD")
        or ""
    ).strip()

    host = (
        CONFIG.get("DB_HOST")
        or os.getenv("DB_HOST")
        or "localhost"
    ).strip()

    puerto = int(
        CONFIG.get("DB_PORT")
        or os.getenv("DB_PORT")
        or "1521"
    )

    servicio = (
        CONFIG.get("DB_SERVICE")
        or os.getenv("DB_SERVICE")
        or "xepdb1"
    ).strip()

    if not usuario or not contrasena:
        raise ValueError(
            f"Faltan DB_USER o DB_PASSWORD. "
            f"Revisa el archivo: {RUTA_ENV}"
        )

    return oracledb.connect(
        user=usuario,
        password=contrasena,
        host=host,
        port=puerto,
        service_name=servicio,
    )

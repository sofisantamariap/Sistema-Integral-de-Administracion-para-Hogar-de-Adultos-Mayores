import os
from pathlib import Path

import oracledb
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")


def obtener_conexion():
    usuario = os.getenv("DB_USER")
    contrasena = os.getenv("DB_PASSWORD")
    host = os.getenv("DB_HOST", "localhost")
    puerto = int(os.getenv("DB_PORT", "1521"))
    servicio = os.getenv("DB_SERVICE", "xepdb1")

    if not usuario or not contrasena:
        raise ValueError("Completa DB_USER y DB_PASSWORD en Backend/.env")

    return oracledb.connect(
        user=usuario,
        password=contrasena,
        host=host,
        port=puerto,
        service_name=servicio,
    )
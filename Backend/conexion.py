import os
from pathlib import Path

import oracledb
from dotenv import dotenv_values

RUTA_ENV = Path(__file__).resolve().parent / '.env'


def obtener_conexion():
    config = dotenv_values(RUTA_ENV, encoding='utf-8-sig')

    def dato(nombre, defecto=''):
        return os.environ[nombre] if nombre in os.environ else config.get(nombre) or defecto

    usuario = dato('DB_USER').strip()
    contrasena = dato('DB_PASSWORD')
    host = dato('DB_HOST', '127.0.0.1').strip()
    servicio = dato('DB_SERVICE', 'xepdb1').strip()
    try:
        puerto = int(dato('DB_PORT', '1521'))
        if not 1 <= puerto <= 65535:
            raise ValueError()
    except ValueError:
        raise ValueError('DB_PORT debe ser un puerto válido.') from None
    if not usuario or not contrasena:
        raise ValueError('Faltan DB_USER o DB_PASSWORD. Inicie con iniciar_roles.py o configure Backend/.env.')
    return oracledb.connect(user=usuario, password=contrasena, host=host,
                            port=puerto, service_name=servicio)

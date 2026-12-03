"""Crea las tablas de Donaciones si todavía no existen."""
from pathlib import Path

import oracledb

from conexion import obtener_conexion


def preparar_donaciones(factory=obtener_conexion):
    ruta_sql = Path(__file__).parent / 'sql' / 'crear_donaciones.sql'
    with factory() as conexion, conexion.cursor() as cursor:
        for sentencia in ruta_sql.read_text(encoding='utf-8').split(';'):
            if not sentencia.strip():
                continue
            try:
                cursor.execute(sentencia)
            except oracledb.DatabaseError as error:
                if getattr(error.args[0], 'code', None) != 955:
                    raise
        conexion.commit()
    print('Tablas de Donaciones preparadas. Se conservaron los datos existentes.')


if __name__ == '__main__':
    preparar_donaciones()

"""Aplica en Oracle las visitas y donaciones de visitantes antes de iniciar el servidor."""
from pathlib import Path

from conexion import obtener_conexion

SCRIPT = Path(__file__).resolve().parent / 'sql' / 'crear_visitantes.sql'


def preparar_visitantes(factory=obtener_conexion):
    bloque = SCRIPT.read_text(encoding='utf-8').strip().removesuffix('/').rstrip()
    with factory() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(bloque)
    print('Visitas y donaciones de visitantes preparadas. No se borraron tablas ni registros.')


if __name__ == '__main__':
    preparar_visitantes()

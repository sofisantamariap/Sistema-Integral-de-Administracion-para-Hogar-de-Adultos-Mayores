"""Aplica la estructura de horas extra en Oracle antes de iniciar el servidor."""
from pathlib import Path

from conexion import obtener_conexion

SCRIPT = Path(__file__).resolve().parent / 'sql' / 'actualizar_horas_extra.sql'


def preparar_horas_extra(factory=obtener_conexion):
    bloque = SCRIPT.read_text(encoding='utf-8').strip().removesuffix('/').rstrip()
    with factory() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(bloque)
    print('Horas extra preparadas. No se borraron tablas ni registros.')


if __name__ == '__main__':
    preparar_horas_extra()

"""Aplica en Oracle el catálogo de feriados y la política salarial antes de iniciar el servidor."""
from pathlib import Path

from conexion import obtener_conexion

SCRIPT = Path(__file__).resolve().parent / 'sql' / 'actualizar_calculo_salarial.sql'


def preparar_calculo_salarial(factory=obtener_conexion):
    bloque = SCRIPT.read_text(encoding='utf-8').strip().removesuffix('/').rstrip()
    with factory() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(bloque)
    print('Cálculo salarial preparado. No se borraron tablas ni registros.')


if __name__ == '__main__':
    preparar_calculo_salarial()

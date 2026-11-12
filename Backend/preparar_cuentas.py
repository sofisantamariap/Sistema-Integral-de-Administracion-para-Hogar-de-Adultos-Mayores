"""Aplica en Oracle la tabla de solicitudes de cuenta antes de iniciar el servidor."""
from pathlib import Path

from conexion import obtener_conexion

SCRIPT = Path(__file__).resolve().parent / 'sql' / 'crear_solicitudes_cuenta.sql'


def preparar_cuentas(factory=obtener_conexion):
    bloque = SCRIPT.read_text(encoding='utf-8').strip().removesuffix('/').rstrip()
    with factory() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(bloque)
    print('Solicitudes de cuenta y rol Visitante preparados. No se borraron tablas ni registros.')


if __name__ == '__main__':
    preparar_cuentas()

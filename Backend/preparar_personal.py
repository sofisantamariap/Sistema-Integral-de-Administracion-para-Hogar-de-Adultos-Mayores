"""Aplica el mismo script de Oracle que se comparte con el equipo."""
from pathlib import Path

from conexion import obtener_conexion

SCRIPT = Path(__file__).resolve().parent / 'sql' / 'actualizar_asistencia_permisos.sql'


def preparar_personal(factory=obtener_conexion):
    bloque = SCRIPT.read_text(encoding='utf-8').strip().removesuffix('/').rstrip()
    with factory() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(bloque)
    print('Personal preparado. No se borraron tablas ni registros.')


def main():
    preparar_personal()


if __name__ == '__main__':
    main()

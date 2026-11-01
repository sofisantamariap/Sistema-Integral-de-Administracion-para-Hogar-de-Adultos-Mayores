"""Aplica el mismo script de Oracle que se comparte con el equipo."""
from pathlib import Path

from conexion import obtener_conexion

SCRIPT = Path(__file__).resolve().parent / 'sql' / 'actualizar_asistencia_permisos.sql'
POLITICA = SCRIPT.with_name('actualizar_politica_vacaciones.sql')


def preparar_personal(factory=obtener_conexion):
    with factory() as conexion:
        with conexion.cursor() as cursor:
            for script in (SCRIPT, POLITICA):
                bloque = script.read_text(encoding='utf-8').strip().removesuffix('/').rstrip()
                cursor.execute(bloque)
    print('Personal preparado. No se borraron tablas ni registros.')


def main():
    preparar_personal()


if __name__ == '__main__':
    main()

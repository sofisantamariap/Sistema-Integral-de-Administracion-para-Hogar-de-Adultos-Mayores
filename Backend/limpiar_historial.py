"""Deja vacío el Historial de cambios (tabla HISTORIAL_CAMBIOS).

Uso:
    .\\.venv\\Scripts\\python.exe Backend\\limpiar_historial.py

Borra todos los registros del historial. No toca usuarios, roles, permisos ni ningún otro dato.
No se puede deshacer: el script pide escribir BORRAR para confirmar.
"""
import getpass
import os
import sys
from pathlib import Path


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    os.environ.setdefault('DB_USER', 'FUNDACION_MARIA')
    os.environ.setdefault('DB_HOST', '127.0.0.1')
    os.environ.setdefault('DB_PORT', '1521')
    os.environ.setdefault('DB_SERVICE', 'xepdb1')
    if not os.environ.get('DB_PASSWORD'):
        os.environ['DB_PASSWORD'] = getpass.getpass('Contraseña de Oracle FUNDACION_MARIA: ')
    from conexion import obtener_conexion

    with obtener_conexion() as conexion:
        with conexion.cursor() as cur:
            cur.execute('SELECT COUNT(*) FROM historial_cambios')
            total = cur.fetchone()[0]
            if not total:
                print('El historial de cambios ya está vacío.')
                return
            print(f'El historial tiene {total} registros.')
            if input('Escriba BORRAR para dejarlo vacío (no se puede deshacer): ').strip() != 'BORRAR':
                print('No se borró nada.')
                return
            cur.execute('DELETE FROM historial_cambios')
            conexion.commit()
            print(f'Listo: se borraron {total} registros. El historial quedó vacío.')


if __name__ == '__main__':
    main()

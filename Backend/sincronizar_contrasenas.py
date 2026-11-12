"""Hace que todas las cuentas del Excel entren con la contraseña que dice el Excel.

Uso:
    .\\.venv\\Scripts\\python.exe Backend\\sincronizar_contrasenas.py

Lee "Usuarios_y_contrasenas.xlsx" (en la carpeta del proyecto) y, para cada cuenta:
- le pone en Oracle la contraseña que aparece en el Excel;
- la deja ACTIVA, para que pueda iniciar sesión.
No cambia nombres, roles ni ningún otro dato.
"""
import getpass
import os
import sys
from pathlib import Path

from werkzeug.security import generate_password_hash


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import cargar_datos_demo as carga

    filas = carga.filas_anteriores(carga.ARCHIVO_EXCEL)
    if not filas:
        print(f'No se encontró el Excel {carga.ARCHIVO_EXCEL}. Corra primero cargar_datos_demo.py.')
        return

    os.environ.setdefault('DB_USER', 'FUNDACION_MARIA')
    os.environ.setdefault('DB_HOST', '127.0.0.1')
    os.environ.setdefault('DB_PORT', '1521')
    os.environ.setdefault('DB_SERVICE', 'xepdb1')
    if not os.environ.get('DB_PASSWORD'):
        os.environ['DB_PASSWORD'] = getpass.getpass('Contraseña de Oracle FUNDACION_MARIA: ')
    from conexion import obtener_conexion

    listas, sin_clave, no_existen = [], [], []
    with obtener_conexion() as conexion:
        with conexion.cursor() as cur:
            for usuario, fila in filas.items():
                clave = (fila[3] or '').replace(carga.SUFIJO_ANTERIOR, '').strip()
                if not clave or clave == carga.CLAVE_SIN_CAMBIO:
                    sin_clave.append(fila[2])
                    continue
                cur.execute("""UPDATE usuarios SET contrasena = :clave, estado = 'ACTIVO'
                    WHERE LOWER(nombre_usuario) = :usuario""",
                            clave=generate_password_hash(clave), usuario=usuario)
                (listas if cur.rowcount else no_existen).append(fila[2])
        conexion.commit()

    print(f'\nListo: {len(listas)} cuentas ya entran con la contraseña del Excel.')
    if sin_clave:
        print('Sin contraseña en el Excel (entran con la que ya usan): ' + ', '.join(sin_clave))
    if no_existen:
        print('Estas cuentas del Excel ya no existen en el sistema: ' + ', '.join(no_existen))


if __name__ == '__main__':
    main()

"""Muestra las tablas de residentes que existen en Oracle (solo lectura, no cambia nada).

Uso:  .\\.venv\\Scripts\\python.exe Backend\\revisar_tablas.py
"""
import getpass
import os

os.environ.setdefault('DB_USER', 'FUNDACION_MARIA')
os.environ.setdefault('DB_HOST', '127.0.0.1')
os.environ.setdefault('DB_PORT', '1521')
os.environ.setdefault('DB_SERVICE', 'xepdb1')
if not os.environ.get('DB_PASSWORD'):
    os.environ['DB_PASSWORD'] = getpass.getpass('Contraseña de Oracle FUNDACION_MARIA: ')

from conexion import obtener_conexion  # noqa: E402

CONSULTA = """
    SELECT c.table_name, c.column_name, c.data_type,
           (SELECT t.num_rows FROM user_tables t WHERE t.table_name = c.table_name) AS filas
    FROM user_tab_columns c
    WHERE c.table_name LIKE '%RESID%' OR c.table_name LIKE '%ADULT%' OR c.table_name LIKE '%PACIENT%'
    ORDER BY c.table_name, c.column_id
"""

with obtener_conexion() as conexion, conexion.cursor() as cursor:
    cursor.execute(CONSULTA)
    filas = cursor.fetchall()
    if not filas:
        print('\nNo existe ninguna tabla de residentes en Oracle todavía.')
    else:
        tabla_actual = None
        for tabla, columna, tipo, _ in filas:
            if tabla != tabla_actual:
                cursor_conteo = conexion.cursor()
                cursor_conteo.execute(f'SELECT COUNT(*) FROM "{tabla}"')
                print(f'\nTabla {tabla} ({cursor_conteo.fetchone()[0]} registros):')
                tabla_actual = tabla
            print(f'   - {columna} ({tipo})')

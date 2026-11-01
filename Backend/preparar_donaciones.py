"""Ejecutar una vez desde Backend: python preparar_donaciones.py."""
from pathlib import Path
import oracledb
from conexion import obtener_conexion

def preparar_donaciones():
    con=obtener_conexion()
    try:
        with con.cursor() as cur:
            for statement in (Path(__file__).parent/'sql/crear_donaciones.sql').read_text().split(';'):
                if not statement.strip(): continue
                try: cur.execute(statement)
                except oracledb.DatabaseError as exc:
                    if exc.args[0].code != 955: raise
        con.commit()
        print('Tablas de Donaciones preparadas. Se conservaron los datos existentes.')
    finally: con.close()

if __name__=='__main__': preparar_donaciones()

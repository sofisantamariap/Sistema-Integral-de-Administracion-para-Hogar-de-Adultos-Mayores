"""Agrega a ADULTOS_MAYORES la columna HABITACION (si la tabla existe y aún no la tiene).

No borra tablas ni registros: solo agrega la columna una vez. Si algún residente
tiene una habitación que ya no existe (antes había 20, ahora son 10), se le pasa
a una habitación libre o queda sin habitación para que la asigne la administración.
"""
from conexion import obtener_conexion

BLOQUE = """
DECLARE
    v_tabla  NUMBER;
    v_existe NUMBER;
BEGIN
    SELECT COUNT(*) INTO v_tabla FROM user_tables WHERE table_name = 'ADULTOS_MAYORES';
    IF v_tabla = 1 THEN
        SELECT COUNT(*) INTO v_existe FROM user_tab_columns
         WHERE table_name = 'ADULTOS_MAYORES' AND column_name = 'HABITACION';
        IF v_existe = 0 THEN
            EXECUTE IMMEDIATE 'ALTER TABLE adultos_mayores ADD (habitacion VARCHAR2(10 CHAR))';
        END IF;
    END IF;
END;"""


def reacomodar_habitaciones(cursor):
    from Residentes.api import HABITACIONES
    cursor.execute("""SELECT COUNT(*) FROM user_tab_columns
        WHERE table_name = 'ADULTOS_MAYORES' AND column_name = 'HABITACION'""")
    if not cursor.fetchone()[0]:
        return
    cursor.execute("""SELECT codigo_paciente, habitacion, UPPER(NVL(estado, 'ACTIVO'))
        FROM adultos_mayores WHERE habitacion IS NOT NULL ORDER BY codigo_paciente""")
    filas = cursor.fetchall()
    ocupadas = {h for _, h, estado in filas if h in HABITACIONES and estado != 'EGRESADO'}
    libres = [h for h in HABITACIONES if h not in ocupadas]
    for codigo, habitacion, estado in filas:
        if habitacion in HABITACIONES and estado != 'EGRESADO':
            continue
        nueva = libres.pop(0) if libres and estado != 'EGRESADO' else None
        cursor.execute('UPDATE adultos_mayores SET habitacion = :h WHERE codigo_paciente = :c', h=nueva, c=codigo)


def preparar_residentes(factory=obtener_conexion):
    with factory() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(BLOQUE)
            reacomodar_habitaciones(cursor)
        conexion.commit()
    print('Residentes preparados: habitaciones disponibles. No se borraron tablas ni registros.')


if __name__ == '__main__':
    preparar_residentes()

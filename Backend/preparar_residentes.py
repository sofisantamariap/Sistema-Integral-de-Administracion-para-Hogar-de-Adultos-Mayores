"""Agrega a ADULTOS_MAYORES la columna HABITACION (si la tabla existe y aún no la tiene).

No borra tablas ni registros: solo agrega la columna una vez.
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


def preparar_residentes(factory=obtener_conexion):
    with factory() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(BLOQUE)
    print('Residentes preparados: habitaciones disponibles. No se borraron tablas ni registros.')


if __name__ == '__main__':
    preparar_residentes()

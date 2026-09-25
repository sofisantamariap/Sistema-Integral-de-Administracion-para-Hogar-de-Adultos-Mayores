from conexion import obtener_conexion

with obtener_conexion() as conexion:
    with conexion.cursor() as cursor:
        cursor.execute("SELECT USER FROM DUAL")
        print(cursor.fetchone())
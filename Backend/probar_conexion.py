from conexion import obtener_conexion

try:
    with obtener_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(
                "SELECT SYS_CONTEXT('USERENV', 'CURRENT_USER'), "
                "SYS_CONTEXT('USERENV', 'CON_NAME') FROM DUAL"
            )
            usuario, contenedor = cursor.fetchone()

    print(f"Conexión correcta. Usuario: {usuario}; contenedor: {contenedor}")

except Exception as error:
    print(f"No se pudo conectar: {error}")
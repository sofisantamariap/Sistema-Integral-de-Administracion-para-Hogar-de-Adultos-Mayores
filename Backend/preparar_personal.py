"""Prepara la base de datos para el módulo de personal."""

from conexion import obtener_conexion


def main():
    with obtener_conexion() as conexion:
        with conexion.cursor() as cursor:
            columnas = [
                ("COLABORADORES", "DIAS_LABORALES", "VARCHAR2(20)"),
                ("COLABORADORES", "HORARIO_DESDE", "DATE"),
                ("PERMISOS_VACACIONES", "CLASE_SOLICITUD", "VARCHAR2(20)"),
            ]

            for tabla, nombre, definicion in columnas:
                cursor.execute(
                    """
                    SELECT COUNT(*)
                    FROM user_tab_columns
                    WHERE table_name = :tabla
                      AND column_name = :nombre
                    """,
                    tabla=tabla,
                    nombre=nombre,
                )

                if cursor.fetchone()[0] == 0:
                    cursor.execute(
                        f"ALTER TABLE {tabla} ADD {nombre} {definicion}"
                    )

            cursor.execute(
                """
                UPDATE permisos_vacaciones
                SET clase_solicitud = 'VACACIONES'
                WHERE clase_solicitud IS NULL
                  AND UPPER(tipo_permiso) = 'VACACIONES'
                """
            )

            cursor.execute(
                """
                UPDATE permisos_vacaciones
                SET clase_solicitud = 'PERMISO'
                WHERE clase_solicitud IS NULL
                  AND UPPER(tipo_permiso) IN (
                      'MEDICO', 'MÉDICO', 'PERSONAL', 'OTRO'
                  )
                """
            )

            conexion.commit()

            cursor.execute(
                """
                SELECT id_colaborador, TRUNC(fecha), COUNT(*)
                FROM asistencia
                GROUP BY id_colaborador, TRUNC(fecha)
                HAVING COUNT(*) > 1
                """
            )

            if cursor.fetchone():
                raise RuntimeError(
                    "Hay asistencias duplicadas. Hay que revisarlas "
                    "antes de continuar. No se eliminó información."
                )

            cursor.execute(
                """
                SELECT COUNT(*)
                FROM user_indexes
                WHERE index_name = 'UQ_ASISTENCIA_DIA'
                """
            )

            if cursor.fetchone()[0] == 0:
                cursor.execute(
                    """
                    CREATE UNIQUE INDEX uq_asistencia_dia
                    ON asistencia (id_colaborador, TRUNC(fecha))
                    """
                )

            print("Personal preparado. No se borraron tablas ni datos.")


if __name__ == "__main__":
    main()
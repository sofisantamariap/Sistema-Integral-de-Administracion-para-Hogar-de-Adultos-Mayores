-- Ejecutar en el esquema de la aplicación desde SQL Developer con F5.
-- Requiere las tablas del sistema. No crea usuarios ni modifica roles.
DECLARE
    cantidad NUMBER;
    indice_asistencia BOOLEAN := FALSE;
    expresion VARCHAR2(32767);

    PROCEDURE exigir_tabla(nombre VARCHAR2) IS
    BEGIN
        SELECT COUNT(*) INTO cantidad FROM user_tables WHERE table_name = nombre;
        IF cantidad = 0 THEN
            raise_application_error(-20001, 'Falta la tabla ' || nombre || '. Ejecute primero el esquema base del proyecto.');
        END IF;
    END;

    PROCEDURE agregar_columna(tabla VARCHAR2, nombre VARCHAR2, definicion VARCHAR2) IS
    BEGIN
        SELECT COUNT(*) INTO cantidad FROM user_tab_columns
        WHERE table_name = tabla AND column_name = nombre;
        IF cantidad = 0 THEN
            EXECUTE IMMEDIATE 'ALTER TABLE ' || tabla || ' ADD ' || nombre || ' ' || definicion;
        END IF;
    END;
BEGIN
    exigir_tabla('USUARIOS');
    exigir_tabla('COLABORADORES');
    exigir_tabla('ASISTENCIA');
    exigir_tabla('PERMISOS_VACACIONES');

    EXECUTE IMMEDIATE 'SELECT COUNT(*) FROM (
        SELECT id_colaborador, TRUNC(fecha) FROM asistencia
        GROUP BY id_colaborador, TRUNC(fecha) HAVING COUNT(*) > 1
    )' INTO cantidad;
    IF cantidad > 0 THEN
        raise_application_error(-20002, 'Hay asistencias duplicadas. Revise los registros. No se eliminaron datos.');
    END IF;

    SELECT COUNT(*) INTO cantidad FROM user_tab_columns
    WHERE table_name = 'USUARIOS' AND column_name = 'ID_COLABORADOR';
    IF cantidad > 0 THEN
        EXECUTE IMMEDIATE 'SELECT COUNT(*) FROM (SELECT id_colaborador FROM usuarios WHERE id_colaborador IS NOT NULL GROUP BY id_colaborador HAVING COUNT(*) > 1)' INTO cantidad;
        IF cantidad > 0 THEN
            raise_application_error(-20003, 'Hay colaboradores vinculados a varias cuentas. Revise los vínculos. No se eliminaron datos.');
        END IF;
    END IF;

    agregar_columna('USUARIOS', 'ID_COLABORADOR', 'NUMBER');
    agregar_columna('COLABORADORES', 'DIAS_LABORALES', 'VARCHAR2(20)');
    agregar_columna('COLABORADORES', 'HORARIO_DESDE', 'DATE');
    agregar_columna('ASISTENCIA', 'OBSERVACIONES', 'VARCHAR2(500 CHAR)');
    agregar_columna('PERMISOS_VACACIONES', 'CLASE_SOLICITUD', 'VARCHAR2(20)');
    agregar_columna('PERMISOS_VACACIONES', 'FECHA_RESOLUCION', 'TIMESTAMP');
    agregar_columna('PERMISOS_VACACIONES', 'RESUELTO_POR', 'NUMBER');
    agregar_columna('PERMISOS_VACACIONES', 'NOTIFICACION_LEIDA',
        'NUMBER(1) DEFAULT 1 NOT NULL CHECK (notificacion_leida IN (0,1))');

    SELECT COUNT(*) INTO cantidad FROM user_tab_columns
    WHERE table_name = 'PERMISOS_VACACIONES' AND column_name = 'TIPO_PERMISO' AND nullable = 'N';
    IF cantidad > 0 THEN
        EXECUTE IMMEDIATE 'ALTER TABLE permisos_vacaciones MODIFY tipo_permiso NULL';
    END IF;

    FOR indice IN (
        SELECT i.index_name FROM user_indexes i
        WHERE i.table_name = 'ASISTENCIA' AND i.uniqueness = 'UNIQUE'
          AND i.status = 'VALID'
          AND (SELECT COUNT(*) FROM user_ind_columns c WHERE c.index_name = i.index_name) = 2
          AND EXISTS (SELECT 1 FROM user_ind_columns c
              WHERE c.index_name = i.index_name AND c.column_name = 'ID_COLABORADOR')
    ) LOOP
        FOR columna IN (
            SELECT column_expression FROM user_ind_expressions
            WHERE index_name = indice.index_name
        ) LOOP
            expresion := columna.column_expression;
            expresion := UPPER(REGEXP_REPLACE(REPLACE(expresion, '"', ''), '[[:space:]]', ''));
            IF expresion IN ('TRUNC(FECHA)', q'[TRUNC(FECHA,'DD')]') THEN
                indice_asistencia := TRUE;
            END IF;
        END LOOP;
    END LOOP;
    IF NOT indice_asistencia THEN
        EXECUTE IMMEDIATE 'CREATE UNIQUE INDEX uq_asistencia_dia ON asistencia (id_colaborador, TRUNC(fecha))';
    END IF;

    SELECT COUNT(*) INTO cantidad FROM user_indexes i
    WHERE i.table_name = 'USUARIOS' AND i.status = 'VALID'
      AND (i.uniqueness = 'UNIQUE' OR EXISTS (
          SELECT 1 FROM user_constraints r WHERE r.index_name = i.index_name
            AND r.constraint_type IN ('P', 'U') AND r.status = 'ENABLED'
      ))
      AND (SELECT COUNT(*) FROM user_ind_columns c WHERE c.index_name = i.index_name) = 1
      AND EXISTS (SELECT 1 FROM user_ind_columns c
          WHERE c.index_name = i.index_name AND c.column_name = 'ID_COLABORADOR');
    IF cantidad = 0 THEN
        SELECT COUNT(*) INTO cantidad FROM user_indexes i
        WHERE i.table_name = 'USUARIOS' AND i.status = 'VALID'
          AND (SELECT COUNT(*) FROM user_ind_columns c WHERE c.index_name = i.index_name) = 1
          AND EXISTS (SELECT 1 FROM user_ind_columns c
              WHERE c.index_name = i.index_name AND c.column_name = 'ID_COLABORADOR');
        IF cantidad > 0 THEN
            EXECUTE IMMEDIATE 'ALTER TABLE usuarios ADD CONSTRAINT uq_usuario_colaborador_reg UNIQUE (id_colaborador)';
        ELSE
            EXECUTE IMMEDIATE 'CREATE UNIQUE INDEX uq_usuario_colaborador ON usuarios (id_colaborador)';
        END IF;
    END IF;

    EXECUTE IMMEDIATE q'[UPDATE permisos_vacaciones SET clase_solicitud = 'VACACIONES'
        WHERE clase_solicitud IS NULL AND UPPER(tipo_permiso) = 'VACACIONES']';
    EXECUTE IMMEDIATE q'[UPDATE permisos_vacaciones SET clase_solicitud = 'PERMISO'
        WHERE clase_solicitud IS NULL AND UPPER(tipo_permiso) IN ('MEDICO', 'MÉDICO', 'PERSONAL', 'OTRO')]';
    COMMIT;
    DBMS_OUTPUT.PUT_LINE('Estructura de asistencia y permisos actualizada.');
EXCEPTION
    WHEN OTHERS THEN
        ROLLBACK;
        RAISE;
END;
/

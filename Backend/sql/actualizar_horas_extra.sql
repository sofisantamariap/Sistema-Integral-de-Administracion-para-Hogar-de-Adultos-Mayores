-- Estructura del módulo de horas extra (Sprint 2).
-- Ejecutar en el esquema de la aplicación desde SQL Developer con F5.
-- Se puede ejecutar varias veces: solo agrega lo que falta y no elimina registros.
DECLARE
    cantidad NUMBER;
    siguiente NUMBER;
    tiene_identidad NUMBER;
    valor_defecto VARCHAR2(4000);

    PROCEDURE exigir_tabla(nombre VARCHAR2) IS
    BEGIN
        SELECT COUNT(*) INTO cantidad FROM user_tables WHERE table_name = nombre;
        IF cantidad = 0 THEN
            raise_application_error(-20011, 'Falta la tabla ' || nombre || '. Ejecute primero el esquema base del proyecto.');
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

    PROCEDURE ampliar_texto(tabla VARCHAR2, nombre VARCHAR2, longitud NUMBER) IS
    BEGIN
        SELECT COUNT(*) INTO cantidad FROM user_tab_columns
        WHERE table_name = tabla AND column_name = nombre
          AND data_type = 'VARCHAR2' AND char_length < longitud;
        IF cantidad > 0 THEN
            EXECUTE IMMEDIATE 'ALTER TABLE ' || tabla || ' MODIFY ' || nombre
                || ' VARCHAR2(' || longitud || ' CHAR)';
        END IF;
    END;

    PROCEDURE reemplazar_check(nombre VARCHAR2, columna VARCHAR2, condicion VARCHAR2) IS
    BEGIN
        -- Retira validaciones anteriores de la columna para usar los valores del módulo.
        FOR anterior IN (
            SELECT c.constraint_name, c.search_condition_vc
            FROM user_constraints c
            WHERE c.table_name = 'HORAS_EXTRA' AND c.constraint_type = 'C'
              AND c.constraint_name <> nombre
              AND EXISTS (SELECT 1 FROM user_cons_columns cc
                  WHERE cc.constraint_name = c.constraint_name AND cc.column_name = columna)
        ) LOOP
            IF UPPER(anterior.search_condition_vc) NOT LIKE '%IS NOT NULL%' THEN
                EXECUTE IMMEDIATE 'ALTER TABLE horas_extra DROP CONSTRAINT ' || anterior.constraint_name;
            END IF;
        END LOOP;
        SELECT COUNT(*) INTO cantidad FROM user_constraints
        WHERE table_name = 'HORAS_EXTRA' AND constraint_name = nombre;
        IF cantidad = 0 THEN
            -- NOVALIDATE conserva cualquier registro anterior; los nuevos sí se validan.
            EXECUTE IMMEDIATE 'ALTER TABLE horas_extra ADD CONSTRAINT ' || nombre
                || ' CHECK (' || condicion || ') ENABLE NOVALIDATE';
        END IF;
    END;
BEGIN
    exigir_tabla('COLABORADORES');
    exigir_tabla('HORAS_EXTRA');
    exigir_tabla('USUARIOS');

    -- Identificador automático para HORAS_EXTRA cuando la tabla no lo genera.
    SELECT COUNT(*) INTO tiene_identidad FROM user_tab_identity_cols
    WHERE table_name = 'HORAS_EXTRA' AND column_name = 'ID_HORA_EXTRA';
    SELECT data_default INTO valor_defecto FROM user_tab_columns
    WHERE table_name = 'HORAS_EXTRA' AND column_name = 'ID_HORA_EXTRA';
    IF tiene_identidad = 0 AND valor_defecto IS NULL THEN
        SELECT COUNT(*) INTO cantidad FROM user_sequences WHERE sequence_name = 'SEQ_HORAS_EXTRA';
        IF cantidad = 0 THEN
            EXECUTE IMMEDIATE 'SELECT NVL(MAX(id_hora_extra), 0) + 1 FROM horas_extra' INTO siguiente;
            EXECUTE IMMEDIATE 'CREATE SEQUENCE seq_horas_extra START WITH ' || siguiente || ' NOCACHE';
        END IF;
        EXECUTE IMMEDIATE 'ALTER TABLE horas_extra MODIFY id_hora_extra DEFAULT seq_horas_extra.NEXTVAL';
    END IF;

    -- Datos necesarios para el cálculo salarial.
    agregar_columna('COLABORADORES', 'SALARIO_MENSUAL', 'NUMBER(12,2)');

    -- Datos del registro, la revisión y la notificación.
    agregar_columna('HORAS_EXTRA', 'CATEGORIA_MOTIVO', 'VARCHAR2(40 CHAR)');
    agregar_columna('HORAS_EXTRA', 'OBSERVACIONES', 'VARCHAR2(500 CHAR)');
    agregar_columna('HORAS_EXTRA', 'ES_FERIADO', 'NUMBER(1) DEFAULT 0 NOT NULL CHECK (es_feriado IN (0,1))');
    agregar_columna('HORAS_EXTRA', 'VALOR_HORA', 'NUMBER(12,2)');
    agregar_columna('HORAS_EXTRA', 'FACTOR_PAGO', 'NUMBER(4,2)');
    agregar_columna('HORAS_EXTRA', 'REGISTRADO_POR', 'NUMBER');
    agregar_columna('HORAS_EXTRA', 'FECHA_REGISTRO', 'TIMESTAMP DEFAULT SYSTIMESTAMP');
    agregar_columna('HORAS_EXTRA', 'FECHA_RESOLUCION', 'TIMESTAMP');
    agregar_columna('HORAS_EXTRA', 'RESUELTO_POR', 'NUMBER');
    agregar_columna('HORAS_EXTRA', 'FECHA_DESACTIVACION', 'TIMESTAMP');
    agregar_columna('HORAS_EXTRA', 'DESACTIVADO_POR', 'NUMBER');
    agregar_columna('HORAS_EXTRA', 'OBSERVACION_RESOLUCION', 'VARCHAR2(500 CHAR)');
    agregar_columna('HORAS_EXTRA', 'NOTIFICACION_LEIDA', 'NUMBER(1) DEFAULT 1 NOT NULL CHECK (notificacion_leida IN (0,1))');

    ampliar_texto('HORAS_EXTRA', 'MOTIVO', 500);
    ampliar_texto('HORAS_EXTRA', 'TIPO_HORARIO', 20);
    ampliar_texto('HORAS_EXTRA', 'ESTADO_PERMISO', 20);

    EXECUTE IMMEDIATE q'[UPDATE horas_extra SET estado_permiso = 'PENDIENTE' WHERE estado_permiso IS NULL]';
    reemplazar_check('CK_HORAS_EXTRA_ESTADO_V2', 'ESTADO_PERMISO',
        q'[estado_permiso IN ('PENDIENTE','APROBADO','RECHAZADO','INACTIVO')]');
    reemplazar_check('CK_HORAS_EXTRA_TIPO', 'TIPO_HORARIO',
        q'[tipo_horario IS NULL OR tipo_horario IN ('DIURNA','MIXTA','NOCTURNA')]');

    SELECT COUNT(*) INTO cantidad FROM user_indexes WHERE index_name = 'IX_HORAS_EXTRA_COLABORADOR';
    IF cantidad = 0 THEN
        BEGIN
            EXECUTE IMMEDIATE 'CREATE INDEX ix_horas_extra_colaborador ON horas_extra (id_colaborador, fecha)';
        EXCEPTION
            WHEN OTHERS THEN
                -- ORA-01408: ya existe un índice equivalente con otro nombre.
                IF SQLCODE <> -1408 THEN
                    RAISE;
                END IF;
        END;
    END IF;

    COMMIT;
    DBMS_OUTPUT.PUT_LINE('Estructura de horas extra actualizada.');
EXCEPTION
    WHEN OTHERS THEN
        ROLLBACK;
        RAISE;
END;
/

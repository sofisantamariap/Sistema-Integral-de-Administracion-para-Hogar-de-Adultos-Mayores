"""Inicia el sistema sin guardar las contraseñas ingresadas."""
import argparse
import getpass
import os
import sys
from pathlib import Path
import oracledb
from werkzeug.security import generate_password_hash
from roles.policy import CATALOG, DEFAULTS, DESCRIPTIONS, CORE
from roles.service import RolesService, rows, DomainError


def initialize(connection_factory):
    """Crea los permisos iniciales si todavía no hay roles ni permisos."""
    with connection_factory() as connection, connection.cursor() as cursor:
        required = {'USUARIOS', 'ROLES', 'PERMISOS', 'USUARIOS_ROLES', 'ROLES_PERMISOS', 'HISTORIAL_CAMBIOS'}
        found = {r['table_name'] for r in rows(cursor, 'SELECT table_name FROM user_tables')}
        if not required <= found:
            raise RuntimeError('Faltan tablas: ' + ', '.join(sorted(required - found)))
        role_count = rows(cursor, 'SELECT COUNT(*) AS cantidad FROM roles')[0]['cantidad']
        permission_count = rows(cursor, 'SELECT COUNT(*) AS cantidad FROM permisos')[0]['cantidad']
        if role_count or permission_count:
            codes = {r['nombre_permiso'] for r in rows(cursor, 'SELECT nombre_permiso FROM permisos')}
            if not {'roles.consultar','roles.modificar','roles.permisos','usuarios.roles'} <= codes:
                raise RuntimeError('Hay una política existente diferente. Revísela antes de inicializar; no se modificó.')
            return
        print('\nSe creará el catálogo y estos roles: ' + ', '.join(DEFAULTS))
        print('Se asignan los permisos definidos en AN01, con los cinco roles: Administrador, Colaborador, Empleado, Secretario y Funcionario.')
        if input('Escriba INICIALIZAR para crear esta configuración en su Oracle local: ').strip() != 'INICIALIZAR':
            raise RuntimeError('Inicialización cancelada. No se guardaron cambios.')
        try:
            cursor.execute('LOCK TABLE roles, permisos, usuarios_roles, roles_permisos IN EXCLUSIVE MODE WAIT 5')
            if rows(cursor, 'SELECT COUNT(*) AS cantidad FROM roles')[0]['cantidad'] or rows(cursor, 'SELECT COUNT(*) AS cantidad FROM permisos')[0]['cantidad']:
                raise RuntimeError('Otro proceso inicializó la política. Ejecute de nuevo.')
            for item in CATALOG:
                cursor.execute('INSERT INTO permisos(nombre_permiso,descripcion,modulo) VALUES (:nombre,:descripcion,:modulo)',
                               nombre=item['code'], descripcion=item['label'], modulo=item['module'])
            catalog = {r['nombre_permiso']: r['id_permiso'] for r in rows(cursor, 'SELECT id_permiso,nombre_permiso FROM permisos')}
            for name, permissions in DEFAULTS.items():
                output = cursor.var(oracledb.NUMBER)
                cursor.execute('INSERT INTO roles(nombre_rol,descripcion) VALUES (:nombre,:descripcion) RETURNING id_rol INTO :salida',
                               nombre=name, descripcion=DESCRIPTIONS[name], salida=output)
                rid = int(output.getvalue()[0])
                for code in sorted(permissions):
                    cursor.execute('INSERT INTO roles_permisos VALUES (:rol,:permiso)', rol=rid, permiso=catalog[code])
                RolesService(connection_factory).audit(cursor, None, 'ROLES', rid, 'INICIALIZAR', None,
                    {'nombre': name, 'permisos': sorted(permissions)}, 'Política inicial propuesta, instalada desde la consola local')
            connection.commit()
        except Exception:
            connection.rollback()
            raise


def bootstrap_admin(connection_factory):
    service = RolesService(connection_factory)
    with connection_factory() as connection, connection.cursor() as cursor:
        try:
            service.preserve_admin(cursor)
            print('Ya existe un administrador activo. Use su cuenta del sistema para entrar.')
            return
        except DomainError:
            pass
        print('\nCrearemos su primer administrador DEL SISTEMA (distinto del usuario de Oracle).')
        name = input('Nombre completo: ').strip()
        identifier = input('Identificación de la cuenta: ').strip()
        username = input('Nombre de usuario para iniciar sesión: ').strip()
        if not 2 <= len(name) <= 150 or not 1 <= len(identifier) <= 30 or not 3 <= len(username) <= 50:
            raise RuntimeError('Nombre, identificación o usuario inválidos.')
        password = getpass.getpass('Nueva contraseña del sistema (mínimo 12 caracteres): ')
        if len(password) < 12 or len(password) > 128 or password != getpass.getpass('Repita la contraseña del sistema: '):
            raise RuntimeError('La contraseña debe tener entre 12 y 128 caracteres y coincidir.')
        hashed = generate_password_hash(password, method='scrypt')
        del password
        try:
            cursor.execute('LOCK TABLE roles, usuarios_roles, roles_permisos, usuarios IN EXCLUSIVE MODE WAIT 5')
            try:
                service.preserve_admin(cursor)
            except DomainError:
                pass
            else:
                raise RuntimeError('Otro proceso ya creó un administrador. No se creará otra cuenta privilegiada.')
            output = cursor.var(oracledb.NUMBER)
            cursor.execute('''INSERT INTO usuarios(nombre_completo,identificacion,nombre_usuario,contrasena,estado)
                VALUES (:nombre,:identificacion,:usuario,:clave,'ACTIVO') RETURNING id_usuario INTO :salida''',
                nombre=name, identificacion=identifier, usuario=username, clave=hashed, salida=output)
            uid = int(output.getvalue()[0])
            candidates = rows(cursor, 'SELECT id_rol FROM roles ORDER BY id_rol')
            suitable = []
            for candidate in candidates:
                codes = {r['nombre_permiso'] for r in rows(cursor, '''SELECT p.nombre_permiso FROM permisos p
                    JOIN roles_permisos rp ON rp.id_permiso=p.id_permiso WHERE rp.id_rol=:id''', id=candidate['id_rol'])}
                if CORE <= codes:
                    suitable.append(candidate['id_rol'])
            if len(suitable) != 1:
                raise RuntimeError('Se necesita un único rol inicial de administración. Revise la política existente.')
            cursor.execute('INSERT INTO usuarios_roles VALUES (:usuario,:rol)', usuario=uid, rol=suitable[0])
            service.preserve_admin(cursor)
            service.audit(cursor, uid, 'USUARIOS_ROLES', uid, 'INICIALIZAR_ADMIN', None,
                          {'roles': suitable}, 'Primer administrador creado desde consola local autenticada en Oracle')
            connection.commit()
            print('Administrador creado. Su contraseña está almacenada como hash scrypt.')
        except Exception:
            connection.rollback()
            raise


def puerto_ocupado(puerto=5000):
    """True si ya hay otro programa (por ejemplo, el sistema abierto antes) usando el puerto."""
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as prueba:
        prueba.settimeout(0.5)
        return prueba.connect_ex(('127.0.0.1', puerto)) == 0


def main():
    parser = argparse.ArgumentParser(description='Prepara Oracle e inicia el sistema.')
    parser.add_argument('--demo', action='store_true',
                        help='Carga registros de práctica en una base de demostración.')
    args = parser.parse_args()
    if puerto_ocupado():
        # Si quedó abierta una ventana vieja, seguiría mostrando la versión anterior del sistema.
        raise RuntimeError('El sistema ya está abierto en otra ventana (puerto 5000 en uso). '
                           'Cierre esa ventana (o presione Ctrl + C en ella) y vuelva a abrir Iniciar-Sistema.bat '
                           'para que se carguen los cambios nuevos.')
    print('Fundación María — preparación y ejecución local de roles')
    print('Las credenciales se solicitan ocultas y permanecen solo en memoria.')
    os.environ.update(DB_USER='FUNDACION_MARIA', DB_HOST='127.0.0.1', DB_PORT='1521', DB_SERVICE='xepdb1')
    os.environ['DB_PASSWORD'] = getpass.getpass('Contraseña de Oracle FUNDACION_MARIA: ')
    # Usa los datos ingresados antes de cargar la conexión.
    from conexion import obtener_conexion
    with obtener_conexion() as connection, connection.cursor() as cursor:
        result = rows(cursor, "SELECT USER AS usuario, SYS_CONTEXT('USERENV','CON_NAME') AS contenedor FROM dual")[0]
        if result['usuario'] != 'FUNDACION_MARIA' or result['contenedor'] != 'XEPDB1':
            raise RuntimeError('Conexión diferente de la base local esperada. Operación cancelada.')
        print('Conexión correcta: FUNDACION_MARIA / XEPDB1')
    from roles.migrations import ensure_schema, migrate_policy
    ensure_schema(obtener_conexion)
    initialize(obtener_conexion)
    changed = migrate_policy(obtener_conexion)
    print('Política AN01 actualizada: ' + ', '.join(changed) if changed else 'Política AN01 ya instalada. Se conservan los cambios posteriores.')
    bootstrap_admin(obtener_conexion)
    from preparar_personal import preparar_personal
    preparar_personal(obtener_conexion)
    from preparar_horas_extra import preparar_horas_extra
    preparar_horas_extra(obtener_conexion)
    from preparar_calculo_salarial import preparar_calculo_salarial
    preparar_calculo_salarial(obtener_conexion)
    from preparar_cuentas import preparar_cuentas
    preparar_cuentas(obtener_conexion)
    from preparar_visitantes import preparar_visitantes
    preparar_visitantes(obtener_conexion)
    # Tablas de Donaciones/donantes y de la página institucional (sin ellas esas pantallas dan error).
    from preparar_donaciones import preparar_donaciones
    preparar_donaciones(obtener_conexion)
    from preparar_sitio import preparar_sitio
    preparar_sitio(obtener_conexion)
    from preparar_residentes import preparar_residentes
    preparar_residentes(obtener_conexion)
    if args.demo:
        from datos_practica_auto import asegurar_datos_practica
        asegurar_datos_practica(obtener_conexion)
    from app import app
    from Personal.cierre import iniciar_cierre
    iniciar_cierre(app)
    print('\nAbra http://127.0.0.1:5000 e ingrese con su usuario DEL SISTEMA.')
    print('Para detener el servidor presione Ctrl+C. No cierre esta terminal mientras lo usa.')
    app.run(host='127.0.0.1', port=5000, debug=False)


if __name__ == '__main__':
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print('\nOperación cancelada.')
    except oracledb.Error as error:
        detail = error.args[0]
        print('Oracle no pudo completar la operación. Código:', getattr(detail, 'full_code', 'desconocido'))
        if getattr(detail, 'code', 0) in (20001, 20002, 20003):
            print(detail.message)
        sys.exit(1)
    except (RuntimeError, ValueError) as error:
        print(str(error))
        sys.exit(1)

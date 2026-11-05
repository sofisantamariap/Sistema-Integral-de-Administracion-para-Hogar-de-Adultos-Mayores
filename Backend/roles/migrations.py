"""Actualización transaccional: conserva cuentas, asignaciones y roles adicionales."""
import oracledb
from .policy import CATALOG, DEFAULTS, DESCRIPTIONS, CLINICAL
from .service import RolesService, rows
VERSION = 'AN01_V5_CINCO_ROLES_HORAS'

def ensure_schema(factory):
    with factory() as connection, connection.cursor() as cursor:
        columns = rows(cursor, "SELECT column_name FROM user_tab_columns WHERE table_name='ROLES' AND column_name='ESTADO'")
        if not columns:
            cursor.execute("ALTER TABLE roles ADD (estado VARCHAR2(8) DEFAULT 'ACTIVO' NOT NULL CONSTRAINT ck_roles_estado CHECK (estado IN ('ACTIVO','INACTIVO')))")
        if not rows(cursor, "SELECT table_name FROM user_tables WHERE table_name='ROLES_MIGRACIONES'"):
            cursor.execute('CREATE TABLE roles_migraciones (version VARCHAR2(50) PRIMARY KEY, fecha TIMESTAMP DEFAULT CURRENT_TIMESTAMP NOT NULL)')


def migrate_policy(factory):
    service = RolesService(factory)
    with factory() as connection, connection.cursor() as cursor:
        try:
            cursor.execute('LOCK TABLE roles_migraciones, roles, permisos, usuarios_roles, roles_permisos, usuarios IN EXCLUSIVE MODE WAIT 5')
            if rows(cursor, 'SELECT version FROM roles_migraciones WHERE version=:version', version=VERSION):
                return []
            existing = rows(cursor, 'SELECT id_rol,nombre_rol,descripcion,estado FROM roles')
            normalized = {}
            for role in existing:
                key = role['nombre_rol'].casefold()
                if key in normalized:
                    raise RuntimeError('Hay roles duplicados por mayúsculas. No se modificó la base.')
                normalized[key] = role
            # Si solo existe el nombre antiguo, renombrar conserva su ID y sus usuarios.
            for old, new in [('secretaria', 'Secretario'), ('enfermeria', 'Empleado')]:
                if old in normalized and new.casefold() not in normalized:
                    role = normalized.pop(old)
                    cursor.execute('UPDATE roles SET nombre_rol=:nombre WHERE id_rol=:id', nombre=new, id=role['id_rol'])
                    role['nombre_rol'] = new
                    normalized[new.casefold()] = role
            catalog = {p['nombre_permiso']: p['id_permiso'] for p in rows(cursor, 'SELECT id_permiso,nombre_permiso FROM permisos')}
            for permission in CATALOG:
                if permission['code'] not in catalog:
                    out = cursor.var(oracledb.NUMBER)
                    cursor.execute('INSERT INTO permisos(nombre_permiso,descripcion,modulo) VALUES (:nombre,:descripcion,:modulo) RETURNING id_permiso INTO :salida', nombre=permission['code'], descripcion=permission['label'], modulo=permission['module'], salida=out)
                    catalog[permission['code']] = int(out.getvalue()[0])
            hours = {p['code'] for p in CATALOG if p['code'].startswith('horas.')}
            changed = []
            for name, desired in DEFAULTS.items():
                role = normalized.get(name.casefold())
                before = service.role(cursor, role['id_rol']) if role else None
                if role:
                    rid = role['id_rol']
                    current = {p['nombre_permiso'] for p in rows(cursor, 'SELECT p.nombre_permiso FROM permisos p JOIN roles_permisos rp ON rp.id_permiso=p.id_permiso WHERE rp.id_rol=:id', id=rid)}
                    # Se corrigen horas extra y se agregan los accesos requeridos,
                    # conservando personalizaciones de los demás módulos.
                    target = (current - hours) | desired
                    if name == 'Administrador':
                        target -= CLINICAL
                    cursor.execute('UPDATE roles SET descripcion=:descripcion WHERE id_rol=:id', descripcion=DESCRIPTIONS[name], id=rid)
                else:
                    out = cursor.var(oracledb.NUMBER)
                    cursor.execute('INSERT INTO roles(nombre_rol,descripcion) VALUES (:nombre,:descripcion) RETURNING id_rol INTO :salida', nombre=name, descripcion=DESCRIPTIONS[name], salida=out)
                    rid = int(out.getvalue()[0])
                    target = desired
                cursor.execute('DELETE FROM roles_permisos WHERE id_rol=:id', id=rid)
                for code in sorted(target):
                    cursor.execute('INSERT INTO roles_permisos VALUES (:rol,:permiso)', rol=rid, permiso=catalog[code])
                service.audit(cursor, None, 'ROLES', rid, 'MIGRACION_AN01_V5', before, service.role(cursor, rid), 'Cinco roles: corrección de horas extra; conserva usuarios y registros')
                changed.append(name)
            if rows(cursor, 'SELECT id_usuario FROM usuarios_roles'):
                service.preserve_admin(cursor)
            cursor.execute('INSERT INTO roles_migraciones(version) VALUES (:version)', version=VERSION)
            connection.commit()
            return changed
        except Exception:
            connection.rollback()
            raise

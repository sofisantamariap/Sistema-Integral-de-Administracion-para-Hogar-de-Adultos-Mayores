"""AN01 v2. DDL aditivo separado de la transacción de permisos (Oracle hace commit en DDL)."""
import oracledb
from .policy import CATALOG, DEFAULTS, DESCRIPTIONS
from .legacy_policy import DEFAULTS as OLD_DEFAULTS
from .service import RolesService, rows

VERSION = 'AN01_ROLES_V2'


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
                    raise RuntimeError('Hay roles duplicados por mayúsculas. No se actualizaron permisos.')
                normalized[key] = role
            # No sobrescribir una política que alguien haya personalizado desde la instalación.
            for name, desired in DEFAULTS.items():
                role = normalized.get(name.casefold())
                if not role:
                    continue
                codes = {r['nombre_permiso'] for r in rows(cursor,
                    'SELECT p.nombre_permiso FROM permisos p JOIN roles_permisos rp ON rp.id_permiso=p.id_permiso WHERE rp.id_rol=:id', id=role['id_rol'])}
                if codes != desired and codes != OLD_DEFAULTS.get(name):
                    raise RuntimeError(f'El rol {name} tiene permisos personalizados. Se conserva sin cambios; requiere revisar la migración.')
            catalog = {p['nombre_permiso']:p['id_permiso'] for p in rows(cursor,'SELECT id_permiso,nombre_permiso FROM permisos')}
            for permission in CATALOG:
                if permission['code'] not in catalog:
                    out = cursor.var(oracledb.NUMBER)
                    cursor.execute('INSERT INTO permisos(nombre_permiso,descripcion,modulo) VALUES (:nombre,:descripcion,:modulo) RETURNING id_permiso INTO :salida',
                        nombre=permission['code'],descripcion=permission['label'],modulo=permission['module'],salida=out)
                    catalog[permission['code']] = int(out.getvalue()[0])
            changed = []
            for name, desired in DEFAULTS.items():
                role = normalized.get(name.casefold())
                before = service.role(cursor, role['id_rol']) if role else None
                if role:
                    rid = role['id_rol']
                    cursor.execute('UPDATE roles SET descripcion=:descripcion WHERE id_rol=:id', descripcion=DESCRIPTIONS[name],id=rid)
                else:
                    out = cursor.var(oracledb.NUMBER)
                    cursor.execute('INSERT INTO roles(nombre_rol,descripcion) VALUES (:nombre,:descripcion) RETURNING id_rol INTO :salida',nombre=name,descripcion=DESCRIPTIONS[name],salida=out)
                    rid = int(out.getvalue()[0])
                cursor.execute('DELETE FROM roles_permisos WHERE id_rol=:id',id=rid)
                for code in sorted(desired):
                    cursor.execute('INSERT INTO roles_permisos VALUES (:rol,:permiso)',rol=rid,permiso=catalog[code])
                service.audit(cursor,None,'ROLES',rid,'MIGRACION_AN01',before,service.role(cursor,rid),
                    'AN01 v2 aplicada desde consola Oracle autenticada; preserva usuarios, asignaciones y estados')
                changed.append(name)
            # No exige administrador cuando se prepara una base vacía antes del alta inicial.
            if rows(cursor,'SELECT id_usuario FROM usuarios_roles'):
                service.preserve_admin(cursor)
            cursor.execute('INSERT INTO roles_migraciones(version) VALUES (:version)',version=VERSION)
            connection.commit()
            return changed
        except Exception:
            connection.rollback()
            raise

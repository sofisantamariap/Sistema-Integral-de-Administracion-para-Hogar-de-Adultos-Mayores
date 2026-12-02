import hashlib
import json
from contextlib import contextmanager
from .policy import CORE, DEFAULTS

# Rol con el que entra toda cuenta nueva: no se puede desactivar ni eliminar.
PROTECTED = {"VISITANTE"}


class DomainError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def revision(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def ids(value):
    if not isinstance(value, list) or len(value) > 250 or any(type(x) is not int or x < 1 for x in value):
        raise DomainError("Seleccione una lista válida de identificadores.")
    if len(value) != len(set(value)):
        raise DomainError("La selección contiene elementos duplicados.")
    return sorted(value)


def role_fields(data):
    name, description = data.get("nombre"), data.get("descripcion", "")
    # Administración puede crear los roles que necesite; empiezan sin permisos.
    if not isinstance(name, str) or not 2 <= len(name.strip()) <= 100:
        raise DomainError("Escriba el nombre del rol (entre 2 y 100 caracteres).")
    if not isinstance(description, str) or len(description.strip()) > 500:
        raise DomainError("La descripción admite hasta 500 caracteres.")
    return name.strip(), description.strip()


def rows(cursor, sql, **params):
    cursor.execute(sql, params)
    names = [d[0].lower() for d in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def one(cursor, sql, **params):
    result = rows(cursor, sql, **params)
    if not result:
        raise DomainError("El registro ya no existe. Actualice la pantalla.", 404)
    return result[0]


class RolesService:
    def __init__(self, connection_factory):
        self.connect = connection_factory

    def actor(self, cursor, user_id):
        result = rows(cursor, "SELECT id_usuario, nombre_completo, estado FROM usuarios WHERE id_usuario=:id", id=user_id)
        if not result or result[0]["estado"] != "ACTIVO":
            raise DomainError("La sesión no corresponde a un usuario activo.", 401)
        actor = result[0]
        actor["permisos"] = {r["nombre_permiso"] for r in rows(cursor, """
            SELECT DISTINCT p.nombre_permiso FROM usuarios_roles ur
            JOIN roles r ON r.id_rol=ur.id_rol AND r.estado='ACTIVO'
            JOIN roles_permisos rp ON rp.id_rol=ur.id_rol
            JOIN permisos p ON p.id_permiso=rp.id_permiso WHERE ur.id_usuario=:id
        """, id=user_id)}
        return actor

    def require(self, cursor, user_id, permission):
        actor = self.actor(cursor, user_id)
        if permission not in actor["permisos"]:
            raise DomainError("No tiene permiso para realizar esta acción.", 403)
        return actor

    def identity(self, user_id):
        with self.connect() as connection, connection.cursor() as cursor:
            actor = self.actor(cursor, user_id)
            actor["permisos"] = sorted(actor["permisos"])
            return actor

    @contextmanager
    def write(self, user_id, permission):
        connection = self.connect()
        try:
            with connection.cursor() as cursor:
                # Bloquea cambios simultáneos para proteger al último administrador.
                cursor.execute("LOCK TABLE roles, usuarios_roles, roles_permisos, usuarios IN EXCLUSIVE MODE WAIT 5")
                actor = self.require(cursor, user_id, permission)
                yield cursor, actor
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def role(self, cursor, role_id):
        item = one(cursor, "SELECT id_rol, nombre_rol, descripcion, estado FROM roles WHERE id_rol=:id", id=role_id)
        item["descripcion"] = item["descripcion"] or ""
        item["permisos"] = [r["id_permiso"] for r in rows(cursor,
            "SELECT id_permiso FROM roles_permisos WHERE id_rol=:id ORDER BY id_permiso", id=role_id)]
        item["revision"] = revision(item)
        return item

    def user_roles(self, cursor, user_id):
        item = one(cursor, "SELECT id_usuario, nombre_completo, nombre_usuario, estado FROM usuarios WHERE id_usuario=:id", id=user_id)
        item["roles"] = [r["id_rol"] for r in rows(cursor,
            "SELECT id_rol FROM usuarios_roles WHERE id_usuario=:id ORDER BY id_rol", id=user_id)]
        item["revision"] = revision(item)
        return item

    def check_revision(self, before, data):
        if data.get("revision") != before["revision"]:
            raise DomainError("Otro cambio actualizó este registro. Recargue antes de guardar.", 409)

    def audit(self, cursor, actor_id, table, record_id, action, before, after, reason):
        if not isinstance(reason, str) or not 5 <= len(reason.strip()) <= 500:
            raise DomainError("Indique el motivo del cambio (entre 5 y 500 caracteres).")
        cursor.execute("""INSERT INTO historial_cambios
            (tabla_afectada,id_registro,campo_modificado,valor_anterior,valor_nuevo,usuario_modificacion)
            VALUES (:tabla,:registro,:accion,:antes,:despues,:actor)""",
            tabla=table, registro=record_id, accion=action,
            antes=json.dumps(before, ensure_ascii=False),
            despues=json.dumps({"datos": after, "motivo": reason.strip()}, ensure_ascii=False), actor=actor_id)

    def preserve_admin(self, cursor):
        result = rows(cursor, """SELECT DISTINCT u.id_usuario, p.nombre_permiso FROM usuarios u
            JOIN usuarios_roles ur ON ur.id_usuario=u.id_usuario
            JOIN roles r ON r.id_rol=ur.id_rol AND r.estado='ACTIVO'
            JOIN roles_permisos rp ON rp.id_rol=ur.id_rol
            JOIN permisos p ON p.id_permiso=rp.id_permiso WHERE u.estado='ACTIVO'""")
        effective = {}
        for item in result:
            effective.setdefault(item["id_usuario"], set()).add(item["nombre_permiso"])
        if not any(CORE <= permissions for permissions in effective.values()):
            raise DomainError("Debe conservar al menos un usuario activo con todos los permisos de administración de roles.", 409)

    def selected_permissions(self, cursor, selected, actor):
        catalog = {p["id_permiso"]: p["nombre_permiso"] for p in rows(cursor, "SELECT id_permiso,nombre_permiso FROM permisos")}
        if not set(selected) <= catalog.keys():
            raise DomainError("Uno de los permisos seleccionados no existe.")
        return catalog

    def delegation(self, codes, actor):
        # Asignar permisos no da acceso a los datos médicos.
        if 'roles.delegar' in actor['permisos']:
            return
        if not set(codes) <= actor["permisos"]:
            raise DomainError("No puede conceder permisos que usted no posee. Solicite la intervención de un administrador autorizado.", 403)

    def overview(self, user_id):
        with self.connect() as connection, connection.cursor() as cursor:
            actor = self.require(cursor, user_id, "roles.consultar")
            # Incluye los roles inactivos para poder volver a activarlos.
            roles = [self.role(cursor, r["id_rol"]) for r in rows(cursor,
                "SELECT id_rol FROM roles ORDER BY CASE WHEN estado='ACTIVO' THEN 0 ELSE 1 END, LOWER(nombre_rol)")]
            usuarios = {r["id_rol"]: r["total"] for r in rows(cursor,
                "SELECT id_rol, COUNT(*) AS total FROM usuarios_roles GROUP BY id_rol")}
            for role in roles:
                role["usuarios"] = usuarios.get(role["id_rol"], 0)
                role["protegido"] = role["nombre_rol"].upper() in PROTECTED
            permissions = rows(cursor, "SELECT id_permiso,nombre_permiso,descripcion,modulo FROM permisos ORDER BY modulo,nombre_permiso")
            return {"roles": roles, "permisos": permissions, "actor": {**actor, "permisos": sorted(actor["permisos"])}}

    USUARIOS_POR_PAGINA = 10

    def users(self, user_id, query="", page=1, role_id=None):
        tamano = self.USUARIOS_POR_PAGINA
        with self.connect() as connection, connection.cursor() as cursor:
            self.require(cursor, user_id, "usuarios.roles")
            query = query.strip().lower()[:100]
            # Busca el texto literal, incluidos los signos % y _. Opcionalmente, solo quienes tienen un rol.
            result = rows(cursor, """SELECT id_usuario, COUNT(*) OVER() AS total FROM usuarios
                WHERE (INSTR(LOWER(nombre_completo || ' ' || nombre_usuario), :q)>0 OR :q IS NULL)
                  AND (:rol IS NULL OR id_usuario IN (SELECT id_usuario FROM usuarios_roles WHERE id_rol = :rol))
                ORDER BY LOWER(nombre_completo), id_usuario OFFSET :offset ROWS FETCH NEXT :tamano ROWS ONLY""",
                q=query or None, rol=role_id, offset=(page - 1) * tamano, tamano=tamano)
            return {"items": [self.user_roles(cursor, r["id_usuario"]) for r in result],
                    "total": result[0]["total"] if result else 0, "page": page, "size": tamano}

    def create_role(self, user_id, data):
        name, description = role_fields(data)
        selected = ids(data.get("permisos", []))
        with self.write(user_id, "roles.crear") as (cursor, actor):
            if selected:
                self.require(cursor, user_id, "roles.permisos")
            catalog = self.selected_permissions(cursor, selected, actor)
            self.delegation([catalog[x] for x in selected], actor)
            self.unique_name(cursor, name)
            import oracledb
            out = cursor.var(oracledb.NUMBER)
            cursor.execute("INSERT INTO roles(nombre_rol,descripcion) VALUES (:nombre,:descripcion) RETURNING id_rol INTO :salida",
                           nombre=name, descripcion=description, salida=out)
            role_id = int(out.getvalue()[0])
            for permission in selected:
                cursor.execute("INSERT INTO roles_permisos VALUES (:rol,:permiso)", rol=role_id, permiso=permission)
            after = self.role(cursor, role_id)
            self.audit(cursor, user_id, "ROLES", role_id, "CREAR", None, after, data.get("motivo"))
            return after

    def unique_name(self, cursor, name, role_id=0):
        if rows(cursor, "SELECT id_rol FROM roles WHERE LOWER(nombre_rol)=LOWER(:nombre) AND id_rol<>:id", nombre=name, id=role_id):
            raise DomainError("Ya existe un rol con ese nombre.", 409)

    def update_role(self, user_id, role_id, data):
        name, description = role_fields(data)
        with self.write(user_id, "roles.modificar") as (cursor, actor):
            before = self.role(cursor, role_id)
            self.check_revision(before, data)
            self.unique_name(cursor, name, role_id)
            cursor.execute("UPDATE roles SET nombre_rol=:nombre,descripcion=:descripcion WHERE id_rol=:id",
                           nombre=name, descripcion=description, id=role_id)
            after = self.role(cursor, role_id)
            self.audit(cursor, user_id, "ROLES", role_id, "MODIFICAR", before, after, data.get("motivo"))
            return after

    def update_permissions(self, user_id, role_id, data):
        selected = ids(data.get("permisos"))
        with self.write(user_id, "roles.permisos") as (cursor, actor):
            before = self.role(cursor, role_id)
            self.check_revision(before, data)
            catalog = self.selected_permissions(cursor, selected, actor)
            self.delegation([catalog[x] for x in set(selected) - set(before["permisos"])], actor)
            cursor.execute("DELETE FROM roles_permisos WHERE id_rol=:id", id=role_id)
            for permission in selected:
                cursor.execute("INSERT INTO roles_permisos VALUES (:rol,:permiso)", rol=role_id, permiso=permission)
            self.preserve_admin(cursor)
            after = self.role(cursor, role_id)
            self.audit(cursor, user_id, "ROLES", role_id, "PERMISOS", before, after, data.get("motivo"))
            return after

    def assign(self, actor_id, target_id, data):
        selected = ids(data.get("roles"))
        with self.write(actor_id, "usuarios.roles") as (cursor, actor):
            before = self.user_roles(cursor, target_id)
            self.check_revision(before, data)
            if before["estado"] != "ACTIVO":
                raise DomainError("Solo se pueden modificar asignaciones de usuarios activos.", 409)
            for role_id in selected:
                role = self.role(cursor, role_id)
                if role_id not in before["roles"]:
                    if role['estado'] != 'ACTIVO':
                        raise DomainError('No puede asignar un rol inactivo.', 409)
                    codes = [r["nombre_permiso"] for r in rows(cursor, """SELECT p.nombre_permiso FROM permisos p
                        JOIN roles_permisos rp ON rp.id_permiso=p.id_permiso WHERE rp.id_rol=:id""", id=role_id)]
                    self.delegation(codes, actor)
            cursor.execute("DELETE FROM usuarios_roles WHERE id_usuario=:id", id=target_id)
            for role_id in selected:
                cursor.execute("INSERT INTO usuarios_roles VALUES (:usuario,:rol)", usuario=target_id, rol=role_id)
            self.preserve_admin(cursor)
            after = self.user_roles(cursor, target_id)
            self.audit(cursor, actor_id, "USUARIOS_ROLES", target_id, "ASIGNAR", before, after, data.get("motivo"))
            return after

    def change_state(self, user_id, role_id, data):
        desired = data.get('estado')
        if desired not in ('ACTIVO', 'INACTIVO'):
            raise DomainError('Seleccione ACTIVO o INACTIVO.')
        with self.write(user_id, 'roles.estado') as (cursor, actor):
            before = self.role(cursor, role_id)
            self.check_revision(before, data)
            if desired == 'INACTIVO' and before['nombre_rol'].upper() in PROTECTED:
                raise DomainError('El rol Visitante no se puede desactivar: es el rol con el que entran las cuentas nuevas.', 409)
            if desired == 'ACTIVO' and before['estado'] != desired:
                codes = [r['nombre_permiso'] for r in rows(cursor,
                    'SELECT p.nombre_permiso FROM permisos p JOIN roles_permisos rp ON rp.id_permiso=p.id_permiso WHERE rp.id_rol=:id', id=role_id)]
                self.delegation(codes, actor)
            cursor.execute('UPDATE roles SET estado=:estado WHERE id_rol=:id', estado=desired, id=role_id)
            self.preserve_admin(cursor)
            after = self.role(cursor, role_id)
            self.audit(cursor, user_id, 'ROLES', role_id, 'ESTADO', before, after, data.get('motivo'))
            return after

    def delete_role(self, user_id, role_id, data):
        with self.write(user_id, 'roles.estado') as (cursor, actor):
            before = self.role(cursor, role_id)
            self.check_revision(before, data)
            if before['nombre_rol'].upper() in PROTECTED:
                raise DomainError('El rol Visitante no se puede eliminar: es el rol con el que entran las cuentas nuevas.', 409)
            before['usuarios'] = [r['id_usuario'] for r in rows(cursor,
                'SELECT id_usuario FROM usuarios_roles WHERE id_rol=:id ORDER BY id_usuario', id=role_id)]
            cursor.execute('DELETE FROM usuarios_roles WHERE id_rol=:id', id=role_id)
            cursor.execute('DELETE FROM roles_permisos WHERE id_rol=:id', id=role_id)
            cursor.execute('DELETE FROM roles WHERE id_rol=:id', id=role_id)
            self.preserve_admin(cursor)
            self.audit(cursor, user_id, 'ROLES', role_id, 'ELIMINAR', before, {'nombre_rol': before['nombre_rol']}, data.get('motivo'))
            return {'ok': True, 'id_rol': role_id, 'nombre_rol': before['nombre_rol']}

    def history(self, user_id, page=1):
        with self.connect() as connection, connection.cursor() as cursor:
            self.require(cursor, user_id, "auditoria.consultar")
            result = rows(cursor, """SELECT h.id_historial,h.tabla_afectada,h.id_registro,h.campo_modificado,
                h.valor_anterior,h.valor_nuevo,h.fecha_modificacion,u.nombre_usuario,u.nombre_completo,
                p.nombre_completo AS persona,COUNT(*) OVER() AS total
                FROM historial_cambios h LEFT JOIN usuarios u ON u.id_usuario=h.usuario_modificacion
                LEFT JOIN usuarios p ON h.tabla_afectada='USUARIOS_ROLES' AND p.id_usuario=h.id_registro
                WHERE h.tabla_afectada IN ('ROLES','USUARIOS_ROLES')
                ORDER BY h.id_historial DESC OFFSET :offset ROWS FETCH NEXT 30 ROWS ONLY""", offset=(page - 1) * 30)
            for item in result:
                for field in ("valor_anterior", "valor_nuevo"):
                    value = item[field]
                    item[field] = value.read() if hasattr(value, "read") else value
                item["fecha_modificacion"] = item["fecha_modificacion"].isoformat()
            return {"items": result, "page": page, "total": result[0]["total"] if result else 0, "size": 30}

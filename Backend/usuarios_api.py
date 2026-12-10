"""API JSON para el modulo "Gestion de usuarios" (listar/crear/editar/estado).

Reutiliza la misma conexion Oracle (conexion.py) y el mismo hashing de
contrasenas que auth.py (werkzeug generate_password_hash). La asignación de rol se administra en el módulo de roles;
los roles disponibles son los activos de la tabla ROLES (no hay una lista fija en el código).
También atiende las solicitudes de cuenta que llegan desde la pantalla "Crear cuenta".
"""

import re
import secrets

import oracledb
from flask import Blueprint, current_app, jsonify, request, session
from flask_login import current_user, login_required
from werkzeug.security import generate_password_hash

import cuentas
from conexion import obtener_conexion
from roles.api import actor_id, service
from roles.navigation import page_labels
from roles.service import DomainError

def _autorizar_escritura(conexion, permiso):
    with conexion.cursor() as cursor:
        cursor.execute("LOCK TABLE roles, usuarios_roles, roles_permisos, usuarios IN EXCLUSIVE MODE WAIT 5")
        service().require(cursor, actor_id(), permiso)

def _conservar_administrador(conexion):
    with conexion.cursor() as cursor:
        service().preserve_admin(cursor)

_PATRON_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

usuarios_api_bp = Blueprint("usuarios_api", __name__, url_prefix="/api/usuarios")


def init_app(app):
    """Conecta esta API con la app Flask principal."""
    app.register_blueprint(usuarios_api_bp)


@usuarios_api_bp.before_request
def _exigir_csrf():
    """Toda escritura debe traer el token de la sesión (evita peticiones desde otros sitios)."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return None
    esperado = session.get("roles_csrf", "")
    recibido = request.headers.get("X-CSRF-Token", "")
    if not esperado or not secrets.compare_digest(esperado.encode(), recibido.encode()):
        return jsonify({"ok": False, "error": "La sesión de edición caducó. Recargue la página."}), 403
    return None


def _es_administrador(cursor, id_usuario):
    cursor.execute("""SELECT 1 FROM USUARIOS_ROLES ur JOIN ROLES r ON r.ID_ROL = ur.ID_ROL
        WHERE ur.ID_USUARIO = :u AND UPPER(r.NOMBRE_ROL) = :rol AND r.ESTADO = 'ACTIVO'""",
                   u=id_usuario, rol=cuentas.ROL_RESERVADO)
    return cursor.fetchone() is not None


def _proteger_administradores(cursor, id_objetivo):
    """Solo una administradora puede modificar o desactivar la cuenta de otra administradora."""
    if _es_administrador(cursor, id_objetivo) and not _es_administrador(cursor, actor_id()):
        raise DomainError("Solo Administración puede modificar una cuenta de administrador.", 403)


def _cuerpo():
    """Datos JSON de la petición; si no llega un objeto, se trata como un formulario vacío."""
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict):
        return {}
    return {k: v if v is None or isinstance(v, (str, bool)) else str(v) for k, v in datos.items()}


def _fila_a_usuario(fila):
    (
        id_usuario,
        nombre_completo,
        identificacion,
        correo,
        telefono,
        nombre_usuario,
        estado,
        fecha_creacion,
        nombre_rol,
    ) = fila
    return {
        "id": int(id_usuario),
        "nombre_completo": nombre_completo,
        "identificacion": identificacion,
        "correo": correo,
        "telefono": telefono,
        "nombre_usuario": nombre_usuario,
        "estado": "Activo" if (estado or "").upper() == "ACTIVO" else "Inactivo",
        "rol": nombre_rol or "",
        "fecha_creacion": fecha_creacion.isoformat() if fecha_creacion else None,
    }


def _validar_datos_usuario(datos, *, requerir_contrasena):
    nombre_completo = (datos.get("nombre_completo") or "").strip()
    identificacion = (datos.get("identificacion") or "").strip()
    correo = (datos.get("correo") or "").strip()
    telefono = (datos.get("telefono") or "").strip()
    nombre_usuario = (datos.get("nombre_usuario") or "").strip()
    contrasena = datos.get("contrasena") or ""
    estado_texto = (datos.get("estado") or "Activo").strip().lower()
    estado = "INACTIVO" if estado_texto == "inactivo" else "ACTIVO"
    rol = (datos.get("rol") or "").strip()
    # Al modificar, un rol vacío significa "dejar los roles como están".
    if (requerir_contrasena and not rol) or len(rol) > 60:
        return None, "Seleccione un rol."

    if not nombre_completo:
        return None, "El nombre completo es obligatorio."
    if not identificacion:
        return None, "La identificación es obligatoria."
    if not correo:
        return None, "El correo es obligatorio."
    if not _PATRON_CORREO.match(correo):
        return None, "El formato del correo no es válido."
    if not nombre_usuario:
        return None, "El nombre de usuario es obligatorio."
    if len(nombre_completo) > 120 or len(identificacion) > 30 or len(correo) > 150 \
            or len(telefono) > 30 or len(nombre_usuario) > 50:
        return None, "Alguno de los datos es demasiado largo."
    if cuentas.error_nombre(nombre_completo):
        return None, cuentas.error_nombre(nombre_completo)
    if not cuentas.PATRON_IDENTIFICACION.match(identificacion):
        return None, cuentas.REGLA_IDENTIFICACION
    if telefono and not cuentas.PATRON_TELEFONO.match(telefono):
        return None, "Escriba un teléfono válido o deje el campo vacío."
    if requerir_contrasena and not contrasena:
        return None, cuentas.REGLA_CONTRASENA
    if contrasena and cuentas.error_contrasena(contrasena):
        return None, cuentas.error_contrasena(contrasena)

    return {
        "nombre_completo": nombre_completo,
        "identificacion": identificacion,
        "correo": correo,
        "telefono": telefono or None,
        "nombre_usuario": nombre_usuario,
        "contrasena": contrasena,
        "estado": estado,
        "rol": rol,
    }, None


def _buscar_duplicado(cursor, columna, valor, id_usuario=None):
    if id_usuario is None:
        cursor.execute(
            f"SELECT 1 FROM USUARIOS WHERE UPPER({columna}) = UPPER(:v)",
            v=valor,
        )
    else:
        cursor.execute(
            f"SELECT 1 FROM USUARIOS WHERE UPPER({columna}) = UPPER(:v) AND ID_USUARIO != :id",
            v=valor,
            id=id_usuario,
        )
    return cursor.fetchone() is not None


@usuarios_api_bp.route("", methods=["GET"])
@login_required
def listar_usuarios():
    try:
        with obtener_conexion() as conexion:
            with conexion.cursor() as cursor:
                service().require(cursor, actor_id(), "usuarios.consultar")
                cursor.execute(
                    """
                    SELECT u.ID_USUARIO, u.NOMBRE_COMPLETO, u.IDENTIFICACION, u.CORREO,
                           u.TELEFONO, u.NOMBRE_USUARIO, u.ESTADO, u.FECHA_CREACION,
                           (SELECT r.NOMBRE_ROL
                              FROM USUARIOS_ROLES ur
                              JOIN ROLES r ON r.ID_ROL = ur.ID_ROL
                             WHERE ur.ID_USUARIO = u.ID_USUARIO
                             ORDER BY CASE WHEN r.ESTADO = 'ACTIVO' THEN 0 ELSE 1 END,
                                      CASE WHEN UPPER(r.NOMBRE_ROL) = 'ADMINISTRADOR' THEN 0 ELSE 1 END, r.NOMBRE_ROL
                             FETCH FIRST 1 ROW ONLY) AS NOMBRE_ROL
                    FROM USUARIOS u
                    ORDER BY u.ID_USUARIO
                    """
                )
                filas = cursor.fetchall()
                puede_eliminar = _es_administrador(cursor, actor_id())
    except oracledb.Error as error:
        current_app.logger.error("Error al listar usuarios: %s", error)
        return jsonify({"ok": False, "error": "No se pudieron cargar los usuarios."}), 500

    return jsonify({"ok": True, "usuarios": [_fila_a_usuario(f) for f in filas],
                    "puede_eliminar": puede_eliminar, "yo": int(actor_id())})


@usuarios_api_bp.route("", methods=["POST"])
@login_required
def crear_usuario():
    datos, error = _validar_datos_usuario(_cuerpo(), requerir_contrasena=True)
    if not error and not cuentas.PATRON_USUARIO.match(datos["nombre_usuario"]):
        error = cuentas.REGLA_USUARIO
    if error:
        return jsonify({"ok": False, "error": error}), 400

    try:
        with obtener_conexion() as conexion:
            _autorizar_escritura(conexion, 'usuarios.crear')
            with conexion.cursor() as cursor:
                if _buscar_duplicado(cursor, "NOMBRE_USUARIO", datos["nombre_usuario"]):
                    return jsonify({"ok": False, "error": "Ese nombre de usuario ya está en uso."}), 409
            with conexion.cursor() as cursor:
                if _buscar_duplicado(cursor, "CORREO", datos["correo"]):
                    return jsonify({"ok": False, "error": "Ese correo ya está registrado."}), 409
            with conexion.cursor() as cursor:
                if _buscar_duplicado(cursor, "IDENTIFICACION", datos["identificacion"]):
                    return jsonify({"ok": False, "error": "Esa identificación ya está registrada."}), 409

            with conexion.cursor() as cursor:
                cursor.execute(
                    "SELECT ID_ROL FROM ROLES WHERE UPPER(NOMBRE_ROL) = :rol AND ESTADO = 'ACTIVO'",
                    rol=datos["rol"].upper(),
                )
                fila_rol = cursor.fetchone()
            if not fila_rol:
                return jsonify({"ok": False, "error": "El rol seleccionado no existe o está inactivo."}), 400
            id_rol = fila_rol[0]
            with conexion.cursor() as cursor:
                # Dar un rol es un permiso aparte; crear otra cuenta de administrador, solo Administración.
                service().require(cursor, actor_id(), "usuarios.roles")
                if datos["rol"].upper() == cuentas.ROL_RESERVADO and not _es_administrador(cursor, actor_id()):
                    raise DomainError("Solo Administración puede crear cuentas de administrador.", 403)

            with conexion.cursor() as cursor:
                nuevo_id = cursor.var(int)
                cursor.execute(
                    """
                    INSERT INTO USUARIOS (
                        NOMBRE_COMPLETO, IDENTIFICACION, CORREO, TELEFONO,
                        NOMBRE_USUARIO, CONTRASENA, ESTADO
                    ) VALUES (
                        :nombre_completo, :identificacion, :correo, :telefono,
                        :nombre_usuario, :contrasena, :estado
                    ) RETURNING ID_USUARIO INTO :nuevo_id
                    """,
                    nombre_completo=datos["nombre_completo"],
                    identificacion=datos["identificacion"],
                    correo=datos["correo"],
                    telefono=datos["telefono"],
                    nombre_usuario=datos["nombre_usuario"],
                    contrasena=generate_password_hash(datos["contrasena"]),
                    estado=datos["estado"],
                    nuevo_id=nuevo_id,
                )
                id_usuario = nuevo_id.getvalue()[0]

            with conexion.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO USUARIOS_ROLES (ID_USUARIO, ID_ROL) VALUES (:id_usuario, :id_rol)",
                    id_usuario=id_usuario,
                    id_rol=id_rol,
                )

            conexion.commit()
    except oracledb.IntegrityError:
        return jsonify({"ok": False, "error": "El usuario, correo o identificación ya está registrado."}), 409
    except oracledb.Error as error:
        current_app.logger.error("Error al crear usuario: %s", error)
        return jsonify({"ok": False, "error": "No se pudo crear el usuario."}), 500

    return jsonify({"ok": True, "id": int(id_usuario)}), 201


@usuarios_api_bp.route("/<int:id_usuario>", methods=["PUT"])
@login_required
def modificar_usuario(id_usuario):
    datos, error = _validar_datos_usuario(_cuerpo(), requerir_contrasena=False)
    if error:
        return jsonify({"ok": False, "error": error}), 400

    try:
        with obtener_conexion() as conexion:
            _autorizar_escritura(conexion, 'usuarios.modificar')
            with conexion.cursor() as cursor:
                cursor.execute("SELECT 1 FROM USUARIOS WHERE ID_USUARIO = :id", id=id_usuario)
                if not cursor.fetchone():
                    return jsonify({"ok": False, "error": "El usuario no existe."}), 404

            with conexion.cursor() as cursor:
                _proteger_administradores(cursor, id_usuario)
                if datos["rol"].upper() == cuentas.ROL_RESERVADO and not _es_administrador(cursor, actor_id()):
                    raise DomainError("Solo Administración puede asignar el rol de administrador.", 403)
                cursor.execute("SELECT ESTADO, NOMBRE_USUARIO FROM USUARIOS WHERE ID_USUARIO = :id", id=id_usuario)
                estado_actual, usuario_actual = cursor.fetchone()
                if datos["nombre_usuario"] != usuario_actual and not cuentas.PATRON_USUARIO.match(datos["nombre_usuario"]):
                    return jsonify({"ok": False, "error": cuentas.REGLA_USUARIO}), 400
                if estado_actual != datos['estado']:
                    service().require(cursor, actor_id(), 'usuarios.desactivar')

            for columna, mensaje in (
                ("NOMBRE_USUARIO", "Ese nombre de usuario ya está en uso."),
                ("CORREO", "Ese correo ya está registrado."),
                ("IDENTIFICACION", "Esa identificación ya está registrada."),
            ):
                with conexion.cursor() as cursor:
                    valor = datos[columna.lower()]
                    if _buscar_duplicado(cursor, columna, valor, id_usuario=id_usuario):
                        return jsonify({"ok": False, "error": mensaje}), 409

            with conexion.cursor() as cursor:
                if datos["contrasena"]:
                    cursor.execute(
                        """
                        UPDATE USUARIOS SET
                            NOMBRE_COMPLETO = :nombre_completo,
                            IDENTIFICACION = :identificacion,
                            CORREO = :correo,
                            TELEFONO = :telefono,
                            NOMBRE_USUARIO = :nombre_usuario,
                            ESTADO = :estado,
                            CONTRASENA = :contrasena
                        WHERE ID_USUARIO = :id
                        """,
                        nombre_completo=datos["nombre_completo"],
                        identificacion=datos["identificacion"],
                        correo=datos["correo"],
                        telefono=datos["telefono"],
                        nombre_usuario=datos["nombre_usuario"],
                        estado=datos["estado"],
                        contrasena=generate_password_hash(datos["contrasena"]),
                        id=id_usuario,
                    )
                else:
                    cursor.execute(
                        """
                        UPDATE USUARIOS SET
                            NOMBRE_COMPLETO = :nombre_completo,
                            IDENTIFICACION = :identificacion,
                            CORREO = :correo,
                            TELEFONO = :telefono,
                            NOMBRE_USUARIO = :nombre_usuario,
                            ESTADO = :estado
                        WHERE ID_USUARIO = :id
                        """,
                        nombre_completo=datos["nombre_completo"],
                        identificacion=datos["identificacion"],
                        correo=datos["correo"],
                        telefono=datos["telefono"],
                        nombre_usuario=datos["nombre_usuario"],
                        estado=datos["estado"],
                        id=id_usuario,
                    )

            with conexion.cursor() as cursor:
                cursor.execute("""SELECT r.NOMBRE_ROL FROM USUARIOS_ROLES ur
                    JOIN ROLES r ON r.ID_ROL=ur.ID_ROL
                    WHERE ur.ID_USUARIO=:id""", id=id_usuario)
                # Solo se reemplazan los roles cuando de verdad se eligió otro.
                roles_actuales = {fila[0].upper() for fila in cursor.fetchall()}
                if datos["rol"] and datos["rol"].upper() not in roles_actuales:
                    service().require(cursor, actor_id(), 'usuarios.roles')
                    cursor.execute("SELECT ID_ROL FROM ROLES WHERE UPPER(NOMBRE_ROL)=:rol AND ESTADO='ACTIVO'", rol=datos["rol"].upper())
                    nuevo_rol = cursor.fetchone()
                    if not nuevo_rol:
                        return jsonify({"ok": False, "error": "El rol seleccionado no existe o está inactivo."}), 400
                    cursor.execute("DELETE FROM USUARIOS_ROLES WHERE ID_USUARIO=:id", id=id_usuario)
                    cursor.execute("INSERT INTO USUARIOS_ROLES(ID_USUARIO,ID_ROL) VALUES(:usuario,:rol)", usuario=id_usuario, rol=nuevo_rol[0])
            _conservar_administrador(conexion)
            conexion.commit()
    except oracledb.IntegrityError:
        return jsonify({"ok": False, "error": "El usuario, correo o identificación ya está registrado."}), 409
    except oracledb.Error as error:
        current_app.logger.error("Error al modificar usuario %s: %s", id_usuario, error)
        return jsonify({"ok": False, "error": "No se pudo modificar el usuario."}), 500

    return jsonify({"ok": True})


@usuarios_api_bp.route("/<int:id_usuario>/estado", methods=["PATCH"])
@login_required
def cambiar_estado(id_usuario):
    datos = _cuerpo()
    if not isinstance(datos.get("activo"), bool):
        return jsonify({"ok": False, "error": "Indique si la cuenta queda activa o inactiva."}), 400
    nuevo_estado = "ACTIVO" if datos.get("activo") else "INACTIVO"

    try:
        with obtener_conexion() as conexion:
            _autorizar_escritura(conexion, 'usuarios.desactivar')
            with conexion.cursor() as cursor:
                cursor.execute("SELECT 1 FROM USUARIOS WHERE ID_USUARIO = :id", id=id_usuario)
                if not cursor.fetchone():
                    return jsonify({"ok": False, "error": "El usuario no existe."}), 404
            with conexion.cursor() as cursor:
                _proteger_administradores(cursor, id_usuario)
                cursor.execute(
                    "UPDATE USUARIOS SET ESTADO = :estado WHERE ID_USUARIO = :id",
                    estado=nuevo_estado,
                    id=id_usuario,
                )
            _conservar_administrador(conexion)
            conexion.commit()
    except oracledb.Error as error:
        current_app.logger.error("Error al cambiar estado de usuario %s: %s", id_usuario, error)
        return jsonify({"ok": False, "error": "No se pudo actualizar el estado."}), 500

    return jsonify({"ok": True, "estado": "Activo" if nuevo_estado == "ACTIVO" else "Inactivo"})


@usuarios_api_bp.route("/<int:id_usuario>", methods=["DELETE"])
@login_required
def eliminar_usuario(id_usuario):
    """Elimina una cuenta sin actividad. Si ya tiene registros a su nombre, se debe desactivar."""
    if id_usuario == int(actor_id()):
        raise DomainError("No puede eliminar su propia cuenta.", 409)
    try:
        with obtener_conexion() as conexion:
            _autorizar_escritura(conexion, 'usuarios.desactivar')
            with conexion.cursor() as cursor:
                if not _es_administrador(cursor, actor_id()):
                    raise DomainError("Solo Administración puede eliminar usuarios.", 403)
                cursor.execute("SELECT NOMBRE_COMPLETO, NOMBRE_USUARIO FROM USUARIOS WHERE ID_USUARIO = :id", id=id_usuario)
                cuenta = cursor.fetchone()
                if not cuenta:
                    raise DomainError("El usuario no existe.", 404)
                cursor.execute("DELETE FROM SOLICITUDES_CUENTA WHERE ID_USUARIO_CREADO = :id", id=id_usuario)
                cursor.execute("DELETE FROM USUARIOS_ROLES WHERE ID_USUARIO = :id", id=id_usuario)
                try:
                    cursor.execute("DELETE FROM USUARIOS WHERE ID_USUARIO = :id", id=id_usuario)
                except oracledb.IntegrityError:
                    conexion.rollback()
                    raise DomainError("No se puede eliminar: tiene visitas, donaciones u otros registros a su nombre. "
                                      "Use Desactivar; así no podrá entrar y el historial se conserva.", 409) from None
                service().audit(cursor, actor_id(), 'USUARIOS', id_usuario, 'ELIMINAR_USUARIO',
                                {'nombre': cuenta[0], 'usuario': cuenta[1]}, None, 'Cuenta eliminada por Administración')
            _conservar_administrador(conexion)
            conexion.commit()
    except oracledb.Error as error:
        current_app.logger.error("Error al eliminar usuario %s: %s", id_usuario, error)
        return jsonify({"ok": False, "error": "No se pudo eliminar el usuario."}), 500
    return jsonify({"ok": True})


# ----------------------------------------------------------------- roles disponibles

@usuarios_api_bp.route("/roles", methods=["GET"])
@login_required
def listar_roles():
    """Roles activos para los formularios (sin lista fija en el código)."""
    try:
        with obtener_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute("SELECT NOMBRE_ROL, DESCRIPCION FROM ROLES WHERE ESTADO = 'ACTIVO' ORDER BY NOMBRE_ROL")
                roles = [{"nombre": f[0], "descripcion": f[1] or ""} for f in cursor.fetchall()]
    except oracledb.Error as error:
        current_app.logger.error("Error al listar roles: %s", error)
        return jsonify({"ok": False, "error": "No se pudieron cargar los roles."}), 500
    return jsonify({"ok": True, "roles": roles})


# -------------------------------------------------------------- solicitudes de cuenta

def _solicitud_a_dict(fila):
    id_solicitud, nombre, identificacion, correo, telefono, usuario, rol, fecha = fila
    return {
        "id": int(id_solicitud),
        "nombre_completo": nombre,
        "identificacion": identificacion,
        "correo": correo,
        "telefono": telefono,
        "nombre_usuario": usuario,
        "rol_solicitado": rol,
        "fecha_solicitud": fecha.isoformat() if hasattr(fecha, "isoformat") else fecha,
    }


def _error_tabla_solicitudes(error):
    codigo = getattr(error.args[0], "code", 0) if error.args else 0
    if codigo in (904, 942):
        return jsonify({"ok": False, "error": "Falta preparar las solicitudes de cuenta en Oracle. Reinicie el sistema."}), 503
    return None


# Cuántas solicitudes ya atendidas se muestran como historial.
MAX_ATENDIDAS = 30


def _fecha_iso(valor):
    return valor.isoformat() if hasattr(valor, "isoformat") else valor


def _acceso_de_usuario(cursor, id_usuario):
    """Roles actuales de la cuenta y las secciones que puede abrir con ellos."""
    cursor.execute("""SELECT r.NOMBRE_ROL FROM USUARIOS_ROLES ur JOIN ROLES r ON r.ID_ROL = ur.ID_ROL
        WHERE ur.ID_USUARIO = :u AND r.ESTADO = 'ACTIVO' ORDER BY r.NOMBRE_ROL""", u=id_usuario)
    roles = [f[0] for f in cursor.fetchall()]
    cursor.execute("""SELECT DISTINCT p.NOMBRE_PERMISO FROM USUARIOS_ROLES ur
        JOIN ROLES r ON r.ID_ROL = ur.ID_ROL AND r.ESTADO = 'ACTIVO'
        JOIN ROLES_PERMISOS rp ON rp.ID_ROL = ur.ID_ROL
        JOIN PERMISOS p ON p.ID_PERMISO = rp.ID_PERMISO
        WHERE ur.ID_USUARIO = :u""", u=id_usuario)
    return roles, page_labels({f[0] for f in cursor.fetchall()})


def _solicitudes_atendidas(cursor):
    cursor.execute(f"""SELECT s.ID_SOLICITUD, s.NOMBRE_COMPLETO, s.IDENTIFICACION, s.CORREO, s.NOMBRE_USUARIO,
            s.ROL_SOLICITADO, s.ESTADO, s.FECHA_SOLICITUD, s.FECHA_RESOLUCION, s.OBSERVACION,
            s.ID_USUARIO_CREADO, u.NOMBRE_COMPLETO, c.ESTADO
        FROM SOLICITUDES_CUENTA s
        LEFT JOIN USUARIOS u ON u.ID_USUARIO = s.RESUELTO_POR
        LEFT JOIN USUARIOS c ON c.ID_USUARIO = s.ID_USUARIO_CREADO
        WHERE s.ESTADO IN ('APROBADA', 'RECHAZADA')
        ORDER BY s.FECHA_RESOLUCION DESC, s.ID_SOLICITUD DESC
        FETCH FIRST {MAX_ATENDIDAS} ROWS ONLY""")
    atendidas = []
    for (id_sol, nombre, identificacion, correo, usuario, rol, estado, fecha_sol, fecha_res, obs,
         id_cuenta, resuelto_por, estado_cuenta) in cursor.fetchall():
        atendidas.append({
            "id": int(id_sol), "nombre_completo": nombre, "identificacion": identificacion,
            "correo": correo, "nombre_usuario": usuario, "rol_solicitado": rol, "estado": estado,
            "fecha_solicitud": _fecha_iso(fecha_sol), "fecha_resolucion": _fecha_iso(fecha_res),
            "observacion": obs, "resuelto_por": resuelto_por, "estado_cuenta": estado_cuenta,
            "id_usuario": int(id_cuenta) if id_cuenta else None,
        })
    for solicitud in atendidas:
        roles, secciones = _acceso_de_usuario(cursor, solicitud["id_usuario"]) if solicitud["id_usuario"] else ([], [])
        solicitud["roles_actuales"] = roles
        solicitud["secciones"] = secciones
    return atendidas


@usuarios_api_bp.route("/solicitudes", methods=["GET"])
@login_required
def listar_solicitudes():
    try:
        with obtener_conexion() as conexion:
            with conexion.cursor() as cursor:
                service().require(cursor, actor_id(), "usuarios.crear")
                cursor.execute("""SELECT ID_SOLICITUD, NOMBRE_COMPLETO, IDENTIFICACION, CORREO, TELEFONO,
                        NOMBRE_USUARIO, ROL_SOLICITADO, FECHA_SOLICITUD
                    FROM SOLICITUDES_CUENTA WHERE ESTADO = 'PENDIENTE' ORDER BY FECHA_SOLICITUD""")
                solicitudes = [_solicitud_a_dict(f) for f in cursor.fetchall()]
                cursor.execute("SELECT NOMBRE_ROL FROM ROLES WHERE ESTADO = 'ACTIVO' ORDER BY NOMBRE_ROL")
                roles = [f[0] for f in cursor.fetchall()]
                atendidas = _solicitudes_atendidas(cursor)
    except oracledb.Error as error:
        respuesta = _error_tabla_solicitudes(error)
        if respuesta:
            return respuesta
        current_app.logger.error("Error al listar solicitudes de cuenta: %s", error)
        return jsonify({"ok": False, "error": "No se pudieron cargar las solicitudes."}), 500
    return jsonify({"ok": True, "solicitudes": solicitudes, "roles": roles, "atendidas": atendidas})


def _solicitud_pendiente(cursor, id_solicitud):
    cursor.execute("""SELECT ID_SOLICITUD, NOMBRE_COMPLETO, IDENTIFICACION, CORREO, TELEFONO,
            NOMBRE_USUARIO, CONTRASENA, ROL_SOLICITADO, ESTADO, ID_USUARIO_CREADO
        FROM SOLICITUDES_CUENTA WHERE ID_SOLICITUD = :id FOR UPDATE""", id=id_solicitud)
    fila = cursor.fetchone()
    if not fila:
        raise DomainError("La solicitud no existe.", 404)
    if fila[8] != "PENDIENTE":
        raise DomainError("Esta solicitud ya fue atendida.", 409)
    return fila


@usuarios_api_bp.route("/solicitudes/<int:id_solicitud>/aprobar", methods=["POST"])
@login_required
def aprobar_solicitud(id_solicitud):
    """Asigna el rol confirmado por el administrador (la cuenta ya existe con rol Visitante)."""
    datos = _cuerpo()
    rol = (datos.get("rol") or "").strip()
    try:
        with obtener_conexion() as conexion:
            _autorizar_escritura(conexion, "usuarios.crear")
            with conexion.cursor() as cursor:
                actor = service().require(cursor, actor_id(), "usuarios.roles")
                fila = _solicitud_pendiente(cursor, id_solicitud)
                rol = rol or fila[7]
                if rol.upper() == cuentas.PUESTO_POR_ASIGNAR.upper():
                    return jsonify({"ok": False, "error": "Elija el rol que tendrá esta persona."}), 400
                cursor.execute("SELECT ID_ROL, NOMBRE_ROL FROM ROLES WHERE UPPER(NOMBRE_ROL) = UPPER(:rol) AND ESTADO = 'ACTIVO'", rol=rol)
                fila_rol = cursor.fetchone()
                if not fila_rol:
                    return jsonify({"ok": False, "error": "El rol seleccionado no existe o está inactivo."}), 400
                if fila_rol[1].upper() == cuentas.ROL_RESERVADO and not _es_administrador(cursor, actor_id()):
                    raise DomainError("Solo Administración puede aprobar el rol de administrador.", 403)
                id_usuario = fila[9]
                if id_usuario:
                    cursor.execute("SELECT ESTADO FROM USUARIOS WHERE ID_USUARIO = :u", u=id_usuario)
                    cuenta = cursor.fetchone()
                    if not cuenta:
                        return jsonify({"ok": False, "error": "La cuenta de esta solicitud ya no existe. Rechácela."}), 409
                    # Reemplaza el rol básico por el puesto aprobado.
                    cursor.execute("DELETE FROM USUARIOS_ROLES WHERE ID_USUARIO = :u", u=id_usuario)
                else:
                    # Solicitudes antiguas, hechas antes de que la cuenta se creara al registrarse.
                    for columna, valor, etiqueta in (("NOMBRE_USUARIO", fila[5], "El nombre de usuario"),
                                                     ("CORREO", fila[3], "El correo"),
                                                     ("IDENTIFICACION", fila[2], "La identificación")):
                        if _buscar_duplicado(cursor, columna, valor):
                            return jsonify({"ok": False, "error": f"{etiqueta} de esta solicitud ya pertenece a otro usuario. Rechácela."}), 409
                    nuevo_id = cursor.var(int)
                    cursor.execute("""INSERT INTO USUARIOS (NOMBRE_COMPLETO, IDENTIFICACION, CORREO, TELEFONO,
                            NOMBRE_USUARIO, CONTRASENA, ESTADO)
                        VALUES (:nombre, :identificacion, :correo, :telefono, :usuario, :contrasena, 'ACTIVO')
                        RETURNING ID_USUARIO INTO :nuevo_id""",
                                   nombre=fila[1], identificacion=fila[2], correo=fila[3], telefono=fila[4],
                                   usuario=fila[5], contrasena=fila[6], nuevo_id=nuevo_id)
                    id_usuario = nuevo_id.getvalue()[0]
                cursor.execute("INSERT INTO USUARIOS_ROLES (ID_USUARIO, ID_ROL) VALUES (:u, :r)", u=id_usuario, r=fila_rol[0])
                # Guarda el puesto que asignó Administración (la persona ya no lo elige).
                cursor.execute("""UPDATE SOLICITUDES_CUENTA SET ESTADO = 'APROBADA', RESUELTO_POR = :actor,
                        FECHA_RESOLUCION = SYSTIMESTAMP, ID_USUARIO_CREADO = :u, ROL_SOLICITADO = :rol
                        WHERE ID_SOLICITUD = :id""",
                               actor=actor["id_usuario"], u=id_usuario, rol=fila_rol[1], id=id_solicitud)
                _, secciones = _acceso_de_usuario(cursor, id_usuario)
                service().audit(cursor, actor["id_usuario"], "USUARIOS", id_usuario, "APROBAR_SOLICITUD_CUENTA",
                                None, {"usuario": fila[5], "rol": fila_rol[1]},
                                f"Solicitud de puesto aprobada con el rol {fila_rol[1]}")
            conexion.commit()
    except oracledb.IntegrityError:
        return jsonify({"ok": False, "error": "El usuario, correo o identificación ya está registrado."}), 409
    except oracledb.Error as error:
        respuesta = _error_tabla_solicitudes(error)
        if respuesta:
            return respuesta
        current_app.logger.error("Error al aprobar solicitud %s: %s", id_solicitud, error)
        return jsonify({"ok": False, "error": "No se pudo aprobar la solicitud."}), 500
    return jsonify({"ok": True, "id_usuario": int(id_usuario), "rol": fila_rol[1], "secciones": secciones})


@usuarios_api_bp.route("/solicitudes/<int:id_solicitud>/rechazar", methods=["POST"])
@login_required
def rechazar_solicitud(id_solicitud):
    datos = _cuerpo()
    observacion = (datos.get("observacion") or "").strip()
    if len(observacion) > 300:
        return jsonify({"ok": False, "error": "El motivo puede tener máximo 300 caracteres."}), 400
    try:
        with obtener_conexion() as conexion:
            _autorizar_escritura(conexion, "usuarios.crear")
            with conexion.cursor() as cursor:
                actor = service().require(cursor, actor_id(), "usuarios.crear")
                _solicitud_pendiente(cursor, id_solicitud)
                cursor.execute("""UPDATE SOLICITUDES_CUENTA SET ESTADO = 'RECHAZADA', RESUELTO_POR = :actor,
                        FECHA_RESOLUCION = SYSTIMESTAMP, OBSERVACION = :obs WHERE ID_SOLICITUD = :id""",
                               actor=actor["id_usuario"], obs=observacion or None, id=id_solicitud)
            conexion.commit()
    except oracledb.Error as error:
        respuesta = _error_tabla_solicitudes(error)
        if respuesta:
            return respuesta
        current_app.logger.error("Error al rechazar solicitud %s: %s", id_solicitud, error)
        return jsonify({"ok": False, "error": "No se pudo rechazar la solicitud."}), 500
    return jsonify({"ok": True})


@usuarios_api_bp.route("/mi-solicitud", methods=["GET"])
@login_required
def mi_solicitud():
    """Estado de la solicitud de puesto del usuario que inició sesión (para el panel principal)."""
    try:
        with obtener_conexion() as conexion:
            with conexion.cursor() as cursor:
                # Las administradoras no reciben avisos de su propia solicitud de puesto.
                if _es_administrador(cursor, int(current_user.get_id())):
                    solicitud = None
                else:
                    solicitud = cuentas.solicitud_de_usuario(cursor, int(current_user.get_id()))
    except oracledb.Error as error:
        respuesta = _error_tabla_solicitudes(error)
        if respuesta:
            return respuesta
        current_app.logger.error("Error al consultar la solicitud propia: %s", error)
        return jsonify({"ok": False, "error": "No se pudo consultar su solicitud."}), 500
    return jsonify({"ok": True, "solicitud": solicitud})

"""API JSON para el modulo "Gestion de usuarios" (listar/crear/editar/estado).

Reutiliza la misma conexion Oracle (conexion.py) y el mismo hashing de
contrasenas que auth.py (werkzeug generate_password_hash). La asignación de rol se administra en el módulo de roles. Los cuatro roles
permitidos son Administrador, Secretaria, Enfermeria y Funcionario.
"""

import re

import oracledb
from flask import Blueprint, current_app, jsonify, request
from flask_login import login_required
from werkzeug.security import generate_password_hash

from conexion import obtener_conexion
from roles.api import actor_id, service
from roles.service import DomainError

def _autorizar_escritura(conexion, permiso):
    with conexion.cursor() as cursor:
        cursor.execute("LOCK TABLE roles, usuarios_roles, roles_permisos, usuarios IN EXCLUSIVE MODE WAIT 5")
        service().require(cursor, actor_id(), permiso)

def _conservar_administrador(conexion):
    with conexion.cursor() as cursor:
        service().preserve_admin(cursor)

# Unico rol disponible hoy; se asigna a los usuarios creados desde este panel.
ROL_PREDETERMINADO = "FUNCIONARIO"

_PATRON_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

usuarios_api_bp = Blueprint("usuarios_api", __name__, url_prefix="/api/usuarios")


def init_app(app):
    """Conecta esta API con la app Flask principal."""
    app.register_blueprint(usuarios_api_bp)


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
        "rol": (nombre_rol or ROL_PREDETERMINADO).capitalize(),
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
    rol = (datos.get("rol") or ROL_PREDETERMINADO).strip()
    roles_permitidos = {"Administrador", "Secretaria", "Enfermeria", "Funcionario"}
    if rol not in roles_permitidos:
        return None, "El rol debe ser Administrador, Secretaria, Enfermeria o Funcionario."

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
    if requerir_contrasena and len(contrasena) < 6:
        return None, "La contraseña debe tener al menos 6 caracteres."
    if contrasena and len(contrasena) < 6:
        return None, "La contraseña debe tener al menos 6 caracteres."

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
                cursor.execute(
                    """
                    SELECT u.ID_USUARIO, u.NOMBRE_COMPLETO, u.IDENTIFICACION, u.CORREO,
                           u.TELEFONO, u.NOMBRE_USUARIO, u.ESTADO, u.FECHA_CREACION,
                           (SELECT r.NOMBRE_ROL
                              FROM USUARIOS_ROLES ur
                              JOIN ROLES r ON r.ID_ROL = ur.ID_ROL
                             WHERE ur.ID_USUARIO = u.ID_USUARIO
                             FETCH FIRST 1 ROW ONLY) AS NOMBRE_ROL
                    FROM USUARIOS u
                    ORDER BY u.ID_USUARIO
                    """
                )
                filas = cursor.fetchall()
    except oracledb.Error as error:
        current_app.logger.error("Error al listar usuarios: %s", error)
        return jsonify({"ok": False, "error": "No se pudieron cargar los usuarios."}), 500

    return jsonify({"ok": True, "usuarios": [_fila_a_usuario(f) for f in filas]})


@usuarios_api_bp.route("", methods=["POST"])
@login_required
def crear_usuario():
    datos, error = _validar_datos_usuario(request.get_json(silent=True) or {}, requerir_contrasena=True)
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
                current_app.logger.error("No existe el rol predeterminado %s", ROL_PREDETERMINADO)
                return jsonify({"ok": False, "error": "No se pudo asignar un rol al nuevo usuario."}), 500
            id_rol = fila_rol[0]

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
    datos, error = _validar_datos_usuario(request.get_json(silent=True) or {}, requerir_contrasena=False)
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
                cursor.execute("SELECT ESTADO FROM USUARIOS WHERE ID_USUARIO = :id", id=id_usuario)
                if cursor.fetchone()[0] != datos['estado']:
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
                    WHERE ur.ID_USUARIO=:id AND r.ESTADO='ACTIVO'""", id=id_usuario)
                roles_actuales = {fila[0] for fila in cursor.fetchall()}
                if datos["rol"] not in roles_actuales:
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
    datos = request.get_json(silent=True) or {}
    nuevo_estado = "ACTIVO" if datos.get("activo") else "INACTIVO"

    try:
        with obtener_conexion() as conexion:
            _autorizar_escritura(conexion, 'usuarios.desactivar')
            with conexion.cursor() as cursor:
                cursor.execute("SELECT 1 FROM USUARIOS WHERE ID_USUARIO = :id", id=id_usuario)
                if not cursor.fetchone():
                    return jsonify({"ok": False, "error": "El usuario no existe."}), 404
            with conexion.cursor() as cursor:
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

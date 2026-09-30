"""Modulo de autenticacion: login, registro y logout.

Encapsula todo lo relacionado con sesiones de usuario (Flask-Login), hashing
de contrasenas y las rutas /login, /registro y /logout. No conoce nada sobre
roles/permisos mas alla de asignar el rol por defecto a las cuentas nuevas
usando las tablas ROLES/USUARIOS_ROLES ya existentes.
"""

import re
import secrets
from urllib.parse import urljoin, urlparse

import oracledb
from flask import (
    Blueprint,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import (
    LoginManager,
    UserMixin,
    current_user,
    login_required,
    login_user,
    logout_user,
)
from werkzeug.security import check_password_hash, generate_password_hash

from conexion import obtener_conexion

# Unico rol disponible hoy en la tabla ROLES; se asigna a las cuentas nuevas.
ROL_PREDETERMINADO = "COLABORADOR"

# Validacion basica de formato de correo (usuario@dominio.algo, sin espacios).
_PATRON_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# Endpoint (fuera de este modulo) al que se redirige tras iniciar sesion.
DESTINO_TRAS_LOGIN = "paginas_estaticas"
DESTINO_TRAS_LOGIN_PARAMS = {"filename": "dashboard.html"}

login_manager = LoginManager()
login_manager.login_view = "auth.login"
login_manager.login_message = "Debes iniciar sesión para acceder a esta página."
login_manager.login_message_category = "error"

auth_bp = Blueprint("auth", __name__)


class Usuario(UserMixin):
    """Representa al usuario autenticado (respaldado por USUARIOS/USUARIOS_ROLES)."""

    def __init__(self, id_usuario, nombre_completo, nombre_usuario, correo, roles):
        self.id = str(id_usuario)
        self.nombre_completo = nombre_completo
        self.nombre_usuario = nombre_usuario
        self.correo = correo
        self.roles = roles

    @property
    def rol_principal(self):
        return self.roles[0] if self.roles else "Sin rol"


def _obtener_roles(conexion, id_usuario):
    with conexion.cursor() as cursor:
        cursor.execute(
            """
            SELECT r.NOMBRE_ROL
            FROM USUARIOS_ROLES ur
            JOIN ROLES r ON r.ID_ROL = ur.ID_ROL
            WHERE ur.ID_USUARIO = :id_usuario AND r.ESTADO = 'ACTIVO'
            """,
            id_usuario=id_usuario,
        )
        return [fila[0] for fila in cursor.fetchall()]


def _cargar_usuario_por_id(id_usuario):
    with obtener_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(
                """
                SELECT ID_USUARIO, NOMBRE_COMPLETO, NOMBRE_USUARIO, CORREO, ESTADO
                FROM USUARIOS
                WHERE ID_USUARIO = :id_usuario
                """,
                id_usuario=id_usuario,
            )
            fila = cursor.fetchone()
            if not fila or (fila[4] or "").upper() != "ACTIVO":
                return None
        roles = _obtener_roles(conexion, fila[0])
    return Usuario(fila[0], fila[1], fila[2], fila[3], roles)


@login_manager.user_loader
def cargar_usuario(user_id):
    try:
        return _cargar_usuario_por_id(int(user_id))
    except (ValueError, oracledb.Error) as error:
        current_app.logger.error("No se pudo recargar el usuario de la sesión: %s", error)
        return None


def _url_es_segura(destino):
    if not destino:
        return False
    url_absoluta = urljoin(request.host_url, destino)
    return urlparse(url_absoluta).netloc == urlparse(request.host_url).netloc


def _generar_csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(16)
    return session["csrf_token"]


def _csrf_valido(token_recibido):
    return bool(token_recibido) and secrets.compare_digest(
        token_recibido, session.get("csrf_token", "")
    )


def _redirigir_al_destino_tras_login():
    return redirect(url_for(DESTINO_TRAS_LOGIN, **DESTINO_TRAS_LOGIN_PARAMS))


def init_app(app):
    """Conecta el modulo de autenticacion con la app Flask principal."""
    login_manager.init_app(app)
    app.jinja_env.globals["csrf_token"] = _generar_csrf_token
    app.register_blueprint(auth_bp)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        if current_user.is_authenticated:
            return _redirigir_al_destino_tras_login()
        return render_template("login.html", next_url=request.args.get("next", ""))

    siguiente = request.form.get("next", "")

    if not _csrf_valido(request.form.get("csrf_token")):
        flash("Tu sesión de formulario expiró, intenta nuevamente.", "error")
        return render_template("login.html", next_url=siguiente), 400

    identificador = (request.form.get("usuario") or "").strip()
    contrasena = request.form.get("password") or ""

    if not identificador or not contrasena:
        flash("Completa usuario y contraseña para continuar.", "error")
        return render_template("login.html", next_url=siguiente), 400

    try:
        with obtener_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT ID_USUARIO, NOMBRE_COMPLETO, NOMBRE_USUARIO, CORREO, CONTRASENA, ESTADO
                    FROM USUARIOS
                    WHERE UPPER(NOMBRE_USUARIO) = UPPER(:identificador)
                       OR UPPER(CORREO) = UPPER(:identificador)
                    """,
                    identificador=identificador,
                )
                fila = cursor.fetchone()
            roles = _obtener_roles(conexion, fila[0]) if fila else []
    except oracledb.Error as error:
        current_app.logger.error("Error de conexión en /login: %s", error)
        flash("No se pudo validar tus credenciales. Intenta más tarde.", "error")
        return render_template("login.html", next_url=siguiente), 500

    contrasena_valida = fila is not None and check_password_hash(fila[4], contrasena)
    cuenta_activa = fila is not None and (fila[5] or "").upper() == "ACTIVO"

    if not contrasena_valida or not cuenta_activa:
        flash("Usuario o contraseña incorrectos.", "error")
        return render_template("login.html", next_url=siguiente), 401

    session.clear()
    login_user(Usuario(fila[0], fila[1], fila[2], fila[3], roles))
    session.pop("csrf_token", None)

    if siguiente and _url_es_segura(siguiente):
        return redirect(siguiente)
    return _redirigir_al_destino_tras_login()


@auth_bp.route("/recuperar", methods=["GET", "POST"])
def recuperar():
    """Permite restablecer la contraseña de una cuenta activa usando su correo."""
    if request.method == "GET":
        if current_user.is_authenticated:
            return _redirigir_al_destino_tras_login()
        return render_template("recuperar.html")

    if not _csrf_valido(request.form.get("csrf_token")):
        flash("Tu sesión de formulario expiró, intenta nuevamente.", "error")
        return render_template("recuperar.html"), 400

    correo = (request.form.get("correo") or "").strip()
    contrasena = request.form.get("contrasena") or ""
    confirmar_contrasena = request.form.get("confirmar_contrasena") or ""

    errores = []
    if not correo:
        errores.append("El correo electrónico es obligatorio.")
    elif not _PATRON_CORREO.match(correo):
        errores.append("El formato del correo electrónico no es válido.")
    if len(contrasena) < 6:
        errores.append("La contraseña debe tener al menos 6 caracteres.")
    if contrasena != confirmar_contrasena:
        errores.append("Las contraseñas no coinciden.")

    if errores:
        for error in errores:
            flash(error, "error")
        return render_template("recuperar.html", correo=correo), 400

    try:
        with obtener_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT ID_USUARIO, ESTADO
                    FROM USUARIOS
                    WHERE UPPER(CORREO) = UPPER(:correo)
                    """,
                    correo=correo,
                )
                fila = cursor.fetchone()

                if not fila:
                    flash("No encontramos una cuenta registrada con ese correo.", "error")
                    return render_template("recuperar.html", correo=correo), 404

                if (fila[1] or "").upper() != "ACTIVO":
                    flash("La cuenta no está activa. Contacta al administrador.", "error")
                    return render_template("recuperar.html", correo=correo), 403

                cursor.execute(
                    """
                    UPDATE USUARIOS
                    SET CONTRASENA = :contrasena
                    WHERE ID_USUARIO = :id_usuario
                    """,
                    contrasena=generate_password_hash(contrasena),
                    id_usuario=fila[0],
                )
            conexion.commit()
    except oracledb.Error as error:
        current_app.logger.error("Error al recuperar contraseña: %s", error)
        flash("No se pudo actualizar la contraseña. Intenta más tarde.", "error")
        return render_template("recuperar.html", correo=correo), 500

    flash("Contraseña actualizada correctamente. Ya puedes iniciar sesión.", "exito")
    return redirect(url_for("auth.login"))


@auth_bp.route("/registro", methods=["GET", "POST"])
def registro():
    if request.method == "GET":
        if current_user.is_authenticated:
            return _redirigir_al_destino_tras_login()
        return render_template("registro.html")

    if not _csrf_valido(request.form.get("csrf_token")):
        flash("Tu sesión de formulario expiró, intenta nuevamente.", "error")
        return render_template("registro.html"), 400

    nombre_completo = (request.form.get("nombre_completo") or "").strip()
    identificacion = (request.form.get("identificacion") or "").strip()
    correo = (request.form.get("correo") or "").strip()
    telefono = (request.form.get("telefono") or "").strip()
    nombre_usuario = (request.form.get("nombre_usuario") or "").strip()
    contrasena = request.form.get("contrasena") or ""
    confirmar_contrasena = request.form.get("confirmar_contrasena") or ""

    errores = []
    if not nombre_completo:
        errores.append("El nombre completo es obligatorio.")
    if not identificacion:
        errores.append("La identificación es obligatoria.")
    if not correo:
        errores.append("El correo es obligatorio.")
    elif not _PATRON_CORREO.match(correo):
        errores.append("El formato del correo no es válido.")
    if not nombre_usuario:
        errores.append("El nombre de usuario es obligatorio.")
    if len(contrasena) < 6:
        errores.append("La contraseña debe tener al menos 6 caracteres.")
    if contrasena != confirmar_contrasena:
        errores.append("Las contraseñas no coinciden.")

    if errores:
        for error in errores:
            flash(error, "error")
        return render_template("registro.html"), 400

    try:
        with obtener_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(
                    "SELECT 1 FROM USUARIOS WHERE UPPER(NOMBRE_USUARIO) = UPPER(:v)",
                    v=nombre_usuario,
                )
                if cursor.fetchone():
                    errores.append("Ese nombre de usuario ya está en uso.")

            with conexion.cursor() as cursor:
                cursor.execute(
                    "SELECT 1 FROM USUARIOS WHERE UPPER(CORREO) = UPPER(:v)",
                    v=correo,
                )
                if cursor.fetchone():
                    errores.append("Ese correo ya está registrado.")

            with conexion.cursor() as cursor:
                cursor.execute(
                    "SELECT 1 FROM USUARIOS WHERE UPPER(IDENTIFICACION) = UPPER(:v)",
                    v=identificacion,
                )
                if cursor.fetchone():
                    errores.append("Esa identificación ya está registrada.")

            if errores:
                for error in errores:
                    flash(error, "error")
                return render_template("registro.html"), 409

            with conexion.cursor() as cursor:
                cursor.execute(
                    "SELECT ID_ROL FROM ROLES WHERE UPPER(NOMBRE_ROL) = :rol AND ESTADO = 'ACTIVO'",
                    rol=ROL_PREDETERMINADO,
                )
                fila_rol = cursor.fetchone()

            if not fila_rol:
                current_app.logger.error("No existe el rol predeterminado %s", ROL_PREDETERMINADO)
                flash("No se pudo asignar un rol al nuevo usuario.", "error")
                return render_template("registro.html"), 500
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
                        :nombre_usuario, :contrasena, 'ACTIVO'
                    ) RETURNING ID_USUARIO INTO :nuevo_id
                    """,
                    nombre_completo=nombre_completo,
                    identificacion=identificacion,
                    correo=correo,
                    telefono=telefono or None,
                    nombre_usuario=nombre_usuario,
                    contrasena=generate_password_hash(contrasena),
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
        flash("El usuario, correo o identificación ya está registrado.", "error")
        return render_template("registro.html"), 409
    except oracledb.Error as error:
        current_app.logger.error("Error al registrar usuario: %s", error)
        flash("No se pudo completar el registro. Intenta más tarde.", "error")
        return render_template("registro.html"), 500

    flash("Cuenta creada correctamente. Ya puedes iniciar sesión.", "exito")
    return redirect(url_for("auth.login"))


@auth_bp.route("/logout")
@login_required
def logout():
    logout_user()
    session.clear()
    flash("Sesión cerrada correctamente.", "exito")
    return redirect(url_for("auth.login"))

"""Modulo de autenticacion: login, registro y logout.

Encapsula todo lo relacionado con sesiones de usuario (Flask-Login), hashing
de contrasenas y las rutas /login, /registro y /logout. No conoce nada sobre
roles/permisos mas alla de asignar el rol por defecto a las cuentas nuevas
usando las tablas ROLES/USUARIOS_ROLES ya existentes.
"""

import os
import re
import secrets
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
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


def _enviar_codigo_recuperacion(correo, codigo):
    """Envía el código temporal usando la configuración SMTP del archivo .env."""
    mail_user = os.getenv("MAIL_USER")
    mail_password = os.getenv("MAIL_PASSWORD")
    mail_host = os.getenv("MAIL_HOST", "smtp.gmail.com")
    mail_port = int(os.getenv("MAIL_PORT", "587"))

    if not mail_user or not mail_password:
        raise RuntimeError("Faltan MAIL_USER y MAIL_PASSWORD en Backend/.env")

    mensaje = EmailMessage()
    mensaje["Subject"] = "Código para recuperar tu contraseña - Fundación María"
    mensaje["From"] = mail_user
    mensaje["To"] = correo
    mensaje.set_content(
        "Hola,\n\n"
        "Recibimos una solicitud para recuperar la contraseña de tu cuenta en el "
        "sistema de Fundación María.\n\n"
        f"Tu código de recuperación es: {codigo}\n\n"
        "El código es válido durante 10 minutos. Si no solicitaste este cambio, "
        "puedes ignorar este correo.\n\n"
        "Fundación María"
    )

    with smtplib.SMTP(mail_host, mail_port, timeout=20) as servidor:
        servidor.ehlo()
        servidor.starttls()
        servidor.ehlo()
        servidor.login(mail_user, mail_password)
        servidor.send_message(mensaje)


@auth_bp.route("/recuperar", methods=["GET", "POST"])
def recuperar():
    """Envía un código temporal al correo y permite cambiar la contraseña."""
    if request.method == "GET":
        if current_user.is_authenticated:
            return _redirigir_al_destino_tras_login()
        recuperacion = session.get("recuperacion_contrasena") or {}
        paso = "codigo" if recuperacion.get("correo") else "correo"
        return render_template("recuperar.html", paso=paso, correo=recuperacion.get("correo", ""))

    if not _csrf_valido(request.form.get("csrf_token")):
        flash("Tu sesión de formulario expiró, intenta nuevamente.", "error")
        return render_template("recuperar.html", paso="correo"), 400

    accion = request.form.get("accion", "correo")

    if accion == "enviar_codigo":
        correo = (request.form.get("correo") or "").strip()
        if not correo:
            flash("El correo electrónico es obligatorio.", "error")
            return render_template("recuperar.html", paso="correo", correo=correo), 400
        if not _PATRON_CORREO.match(correo):
            flash("El formato del correo electrónico no es válido.", "error")
            return render_template("recuperar.html", paso="correo", correo=correo), 400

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

            if not fila or (fila[1] or "").upper() != "ACTIVO":
                flash("No encontramos una cuenta activa con ese correo.", "error")
                return render_template("recuperar.html", paso="correo", correo=correo), 404

            codigo = f"{secrets.randbelow(1_000_000):06d}"
            session["recuperacion_contrasena"] = {
                "id_usuario": int(fila[0]),
                "correo": correo,
                "codigo": codigo,
                "expira": (datetime.now(timezone.utc) + timedelta(minutes=10)).timestamp(),
            }

            _enviar_codigo_recuperacion(correo, codigo)
            flash("Te enviamos un código de recuperación a tu correo.", "exito")
            return render_template("recuperar.html", paso="codigo", correo=correo), 200

        except oracledb.Error as error:
            current_app.logger.error("Error al solicitar recuperación: %s", error)
            session.pop("recuperacion_contrasena", None)
            flash("No se pudo procesar la solicitud. Intenta más tarde.", "error")
            return render_template("recuperar.html", paso="correo", correo=correo), 500
        except (smtplib.SMTPException, OSError, RuntimeError) as error:
            current_app.logger.error("Error al enviar código de recuperación: %s", error)
            session.pop("recuperacion_contrasena", None)
            flash("No se pudo enviar el correo. Verifica la configuración del correo del sistema.", "error")
            return render_template("recuperar.html", paso="correo", correo=correo), 500

    if accion == "cambiar_contrasena":
        recuperacion = session.get("recuperacion_contrasena") or {}
        correo = recuperacion.get("correo", "")
        codigo_ingresado = (request.form.get("codigo") or "").strip()
        contrasena = request.form.get("contrasena") or ""
        confirmar_contrasena = request.form.get("confirmar_contrasena") or ""

        if not recuperacion or not correo:
            flash("Solicita primero un código de recuperación.", "error")
            return render_template("recuperar.html", paso="correo"), 400

        if datetime.now(timezone.utc).timestamp() > float(recuperacion.get("expira", 0)):
            session.pop("recuperacion_contrasena", None)
            flash("El código de recuperación expiró. Solicita uno nuevo.", "error")
            return render_template("recuperar.html", paso="correo"), 400

        if not secrets.compare_digest(codigo_ingresado, str(recuperacion.get("codigo", ""))):
            flash("El código de recuperación no es válido.", "error")
            return render_template("recuperar.html", paso="codigo", correo=correo), 400

        if len(contrasena) < 6:
            flash("La contraseña debe tener al menos 6 caracteres.", "error")
            return render_template("recuperar.html", paso="codigo", correo=correo), 400
        if contrasena != confirmar_contrasena:
            flash("Las contraseñas no coinciden.", "error")
            return render_template("recuperar.html", paso="codigo", correo=correo), 400

        try:
            with obtener_conexion() as conexion:
                with conexion.cursor() as cursor:
                    cursor.execute(
                        """
                        UPDATE USUARIOS
                        SET CONTRASENA = :contrasena
                        WHERE ID_USUARIO = :id_usuario AND ESTADO = 'ACTIVO'
                        """,
                        contrasena=generate_password_hash(contrasena),
                        id_usuario=int(recuperacion["id_usuario"]),
                    )
                    if cursor.rowcount != 1:
                        flash("No se pudo actualizar la contraseña. Intenta nuevamente.", "error")
                        return render_template("recuperar.html", paso="correo"), 400
                conexion.commit()
        except oracledb.Error as error:
            current_app.logger.error("Error al actualizar contraseña recuperada: %s", error)
            flash("No se pudo actualizar la contraseña. Intenta más tarde.", "error")
            return render_template("recuperar.html", paso="codigo", correo=correo), 500

        session.pop("recuperacion_contrasena", None)
        flash("Contraseña actualizada correctamente. Ya puedes iniciar sesión.", "exito")
        return redirect(url_for("auth.login"))

    flash("Solicitud de recuperación no válida.", "error")
    return render_template("recuperar.html", paso="correo"), 400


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

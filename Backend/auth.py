"""Modulo de autenticacion: login, registro y logout.

Encapsula todo lo relacionado con sesiones de usuario (Flask-Login), hashing
de contrasenas y las rutas /login, /registro, /recuperar y /logout.
"""

import hashlib
import os
import re
import secrets
import threading
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import urljoin, urlparse

import oracledb
from dotenv import dotenv_values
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

import cuentas
from conexion import obtener_conexion
from seguridad import LimiteIntentos, ip_cliente

# Unico rol disponible hoy en la tabla ROLES; se asigna a las cuentas nuevas.
ROL_PREDETERMINADO = "FUNCIONARIO"

# Validacion basica de formato de correo (usuario@dominio.algo, sin espacios).
_PATRON_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# Recuperación de contraseña: vigencia y largo del código enviado por correo.
MINUTOS_CODIGO = 10
DIGITOS_CODIGO = 6

MENSAJE_CUENTA_INACTIVA = "Su cuenta ha sido inactivada. Por favor, contacte al administrador."

# Fuerza bruta: 5 contraseñas equivocadas para la misma cuenta (o 20 desde el mismo
# equipo) bloquean 10 minutos. Recuperación: 3 correos por cuenta o 6 por equipo cada 15
# minutos, y 5 intentos por código.
MINUTOS_BLOQUEO = 10
LIMITE_LOGIN_CUENTA = LimiteIntentos(5, MINUTOS_BLOQUEO * 60)
LIMITE_LOGIN_EQUIPO = LimiteIntentos(20, MINUTOS_BLOQUEO * 60)
LIMITE_CODIGOS_CUENTA = LimiteIntentos(3, 15 * 60)
LIMITE_CODIGOS_EQUIPO = LimiteIntentos(6, 15 * 60)
INTENTOS_POR_CODIGO = 5
MENSAJE_BLOQUEO = f"Demasiados intentos fallidos. Espere {MINUTOS_BLOQUEO} minutos e inténtelo de nuevo."
MENSAJE_CODIGO_ENVIADO = "Si el correo está registrado, le enviamos un código de recuperación."

# Los códigos de recuperación se guardan en el servidor (nunca en la cookie, que el
# navegador puede leer) y solo como hash.
_CODIGOS = {}
_CANDADO_CODIGOS = threading.Lock()


def _hash_codigo(codigo):
    return hashlib.sha256(str(codigo).encode()).hexdigest()


def _guardar_codigo(id_usuario, codigo, expira):
    with _CANDADO_CODIGOS:
        _CODIGOS[int(id_usuario)] = {"hash": _hash_codigo(codigo), "expira": expira, "intentos": 0}


def _validar_codigo(id_usuario, codigo):
    """Devuelve 'ok', 'invalido' o 'vencido' (vencido = hay que pedir otro)."""
    with _CANDADO_CODIGOS:
        datos = _CODIGOS.get(int(id_usuario)) if id_usuario else None
        if not datos or datetime.now(timezone.utc).timestamp() > datos["expira"]:
            _CODIGOS.pop(int(id_usuario or 0), None)
            return "vencido"
        datos["intentos"] += 1
        if secrets.compare_digest(datos["hash"], _hash_codigo(codigo)):
            return "ok"
        if datos["intentos"] >= INTENTOS_POR_CODIGO:
            _CODIGOS.pop(int(id_usuario), None)
            return "vencido"
        return "invalido"


def _borrar_codigo(id_usuario):
    with _CANDADO_CODIGOS:
        _CODIGOS.pop(int(id_usuario or 0), None)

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
    # Solo rutas internas ("/paginas/..."): nada de "//otro-sitio" ni "/\\otro-sitio",
    # que el navegador interpreta como otra página web.
    if not destino or not destino.startswith("/") or destino.startswith("//") or "\\" in destino:
        return False
    url_absoluta = urljoin(request.host_url, destino)
    return urlparse(url_absoluta).netloc == urlparse(request.host_url).netloc


def _generar_csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(16)
    return session["csrf_token"]


def _crear_token_de_api():
    """Token de las pantallas internas. Se crea al entrar: si cada consulta de la primera pantalla
    creara el suyo, llegarían varios a la vez y el sistema rechazaría el primer guardado."""
    session["roles_csrf"] = secrets.token_urlsafe(32)


def _csrf_valido(token_recibido):
    return bool(token_recibido) and secrets.compare_digest(
        token_recibido.encode(), session.get("csrf_token", "").encode()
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
        flash("Su sesión de formulario expiró, intente nuevamente.", "error")
        return render_template("login.html", next_url=siguiente,
                               usuario=(request.form.get("usuario") or "").strip()), 400

    identificador = (request.form.get("usuario") or "").strip()
    contrasena = request.form.get("password") or ""

    if not identificador or not contrasena:
        flash("Complete usuario y contraseña para continuar.", "error")
        return render_template("login.html", next_url=siguiente, usuario=identificador), 400

    clave_cuenta = identificador.lower()[:150]
    clave_equipo = ip_cliente()
    if LIMITE_LOGIN_CUENTA.bloqueado(clave_cuenta) or LIMITE_LOGIN_EQUIPO.bloqueado(clave_equipo):
        flash(MENSAJE_BLOQUEO, "error")
        return render_template("login.html", next_url=siguiente, usuario=identificador), 429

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
        flash("No se pudieron validar sus credenciales. Intente más tarde.", "error")
        return render_template("login.html", next_url=siguiente, usuario=identificador), 500

    contrasena_valida = fila is not None and check_password_hash(fila[4], contrasena)
    cuenta_activa = fila is not None and (fila[5] or "").upper() == "ACTIVO"

    if fila is None:
        cuenta, aviso = _cuenta_desde_solicitud_antigua(identificador, contrasena)
        if aviso:
            flash(aviso, "error")
            return render_template("login.html", next_url=siguiente, usuario=identificador), 401
        if cuenta:
            fila, roles = cuenta, ["Visitante"]
            contrasena_valida = cuenta_activa = True

    # Solo se avisa que la cuenta está inactiva a quien escribió bien su contraseña.
    if contrasena_valida and not cuenta_activa:
        flash(MENSAJE_CUENTA_INACTIVA, "error")
        return render_template("login.html", next_url=siguiente, usuario=identificador), 403

    if not contrasena_valida:
        LIMITE_LOGIN_CUENTA.fallo(clave_cuenta)
        LIMITE_LOGIN_EQUIPO.fallo(clave_equipo)
        flash("Usuario o contraseña incorrectos.", "error")
        return render_template("login.html", next_url=siguiente, usuario=identificador), 401

    LIMITE_LOGIN_CUENTA.reiniciar(clave_cuenta)
    session.clear()
    login_user(Usuario(fila[0], fila[1], fila[2], fila[3], roles))
    session.permanent = True
    session.pop("csrf_token", None)
    _crear_token_de_api()

    if siguiente and _url_es_segura(siguiente):
        return redirect(siguiente)
    return _redirigir_al_destino_tras_login()


def _config_correo(nombre, defecto=""):
    """Lee la configuración del correo de las variables de entorno o de Backend/.env."""
    if os.environ.get(nombre):
        return os.environ[nombre].strip()
    valores = dotenv_values(Path(__file__).resolve().parent / ".env", encoding="utf-8-sig")
    return (valores.get(nombre) or defecto).strip()


def _enviar_codigo_recuperacion(correo, codigo):
    """Envía el código temporal usando la configuración SMTP del archivo .env."""
    mail_user = _config_correo("MAIL_USER")
    mail_password = _config_correo("MAIL_PASSWORD").replace(" ", "")
    mail_host = _config_correo("MAIL_HOST", "smtp.gmail.com")
    mail_port = int(_config_correo("MAIL_PORT", "587") or "587")

    if not mail_user or not mail_password:
        raise RuntimeError("Faltan MAIL_USER y MAIL_PASSWORD en Backend/.env")

    mensaje = EmailMessage()
    mensaje["Subject"] = "Código para recuperar su contraseña - Fundación María"
    mensaje["From"] = mail_user
    mensaje["To"] = correo
    mensaje.set_content(
        "Hola,\n\n"
        "Recibimos una solicitud para recuperar la contraseña de su cuenta en el "
        "sistema de Fundación María.\n\n"
        f"Su código de recuperación es: {codigo}\n\n"
        f"El código es válido durante {MINUTOS_CODIGO} minutos. Si no solicitó este cambio, "
        "puede ignorar este correo.\n\n"
        "Fundación María"
    )

    with smtplib.SMTP(mail_host, mail_port, timeout=20) as servidor:
        servidor.ehlo()
        servidor.starttls()
        servidor.ehlo()
        servidor.login(mail_user, mail_password)
        servidor.send_message(mensaje)


def _pantalla_recuperar(paso="correo", correo="", codigo_http=200):
    """Muestra la pantalla de recuperación con los datos reales de la regla y del código."""
    return render_template(
        "recuperar.html",
        paso=paso,
        correo=correo,
        minutos_codigo=MINUTOS_CODIGO,
        digitos_codigo=DIGITOS_CODIGO,
        regla_contrasena=cuentas.REGLA_CONTRASENA,
    ), codigo_http


@auth_bp.route("/recuperar", methods=["GET", "POST"])
def recuperar():
    """Envía un código temporal al correo y permite cambiar la contraseña."""
    if request.method == "GET":
        if current_user.is_authenticated:
            return _redirigir_al_destino_tras_login()
        recuperacion = session.get("recuperacion_contrasena") or {}
        if request.args.get("nuevo"):
            # "Pedir otro código": vuelve al primer paso con el mismo correo.
            session.pop("recuperacion_contrasena", None)
            return _pantalla_recuperar(paso="correo", correo=recuperacion.get("correo", ""))
        paso = "codigo" if recuperacion.get("correo") else "correo"
        return _pantalla_recuperar(paso=paso, correo=recuperacion.get("correo", ""))

    if not _csrf_valido(request.form.get("csrf_token")):
        flash("Su sesión de formulario expiró, intente nuevamente.", "error")
        return _pantalla_recuperar(paso="correo", codigo_http=400)

    accion = request.form.get("accion", "correo")

    if accion == "enviar_codigo":
        correo = (request.form.get("correo") or "").strip()
        if not correo:
            flash("El correo electrónico es obligatorio.", "error")
            return _pantalla_recuperar(paso="correo", correo=correo, codigo_http=400)
        if not _PATRON_CORREO.match(correo):
            flash("El formato del correo electrónico no es válido.", "error")
            return _pantalla_recuperar(paso="correo", correo=correo, codigo_http=400)

        if LIMITE_CODIGOS_CUENTA.bloqueado(correo.lower()) or LIMITE_CODIGOS_EQUIPO.bloqueado(ip_cliente()):
            flash("Ya se enviaron varios códigos. Espere 15 minutos antes de pedir otro.", "error")
            return _pantalla_recuperar(paso="correo", correo=correo, codigo_http=429)
        LIMITE_CODIGOS_CUENTA.fallo(correo.lower())
        LIMITE_CODIGOS_EQUIPO.fallo(ip_cliente())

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

            if fila and (fila[1] or "").upper() != "ACTIVO":
                flash(MENSAJE_CUENTA_INACTIVA, "error")
                return _pantalla_recuperar(paso="correo", correo=correo, codigo_http=403)
            expira = (datetime.now(timezone.utc) + timedelta(minutes=MINUTOS_CODIGO)).timestamp()
            # No se revela si el correo existe: la respuesta es la misma en ambos casos.
            session["recuperacion_contrasena"] = {
                "id_usuario": int(fila[0]) if fila else None,
                "correo": correo,
                "expira": expira,
            }
            if fila:
                codigo = f"{secrets.randbelow(10 ** DIGITOS_CODIGO):0{DIGITOS_CODIGO}d}"
                _guardar_codigo(fila[0], codigo, expira)
                _enviar_codigo_recuperacion(correo, codigo)
            flash(MENSAJE_CODIGO_ENVIADO, "exito")
            return _pantalla_recuperar(paso="codigo", correo=correo)

        except oracledb.Error as error:
            current_app.logger.error("Error al solicitar recuperación: %s", error)
            session.pop("recuperacion_contrasena", None)
            flash("No se pudo procesar la solicitud. Intente más tarde.", "error")
            return _pantalla_recuperar(paso="correo", correo=correo, codigo_http=500)
        except (smtplib.SMTPException, OSError, RuntimeError) as error:
            current_app.logger.error("Error al enviar código de recuperación: %s", error)
            session.pop("recuperacion_contrasena", None)
            flash("No se pudo enviar el correo. Verifique la configuración del correo del sistema.", "error")
            return _pantalla_recuperar(paso="correo", correo=correo, codigo_http=500)

    if accion == "cambiar_contrasena":
        recuperacion = session.get("recuperacion_contrasena") or {}
        correo = recuperacion.get("correo", "")
        codigo_ingresado = (request.form.get("codigo") or "").strip()
        contrasena = request.form.get("contrasena") or ""
        confirmar_contrasena = request.form.get("confirmar_contrasena") or ""

        if not recuperacion or not correo:
            flash("Solicite primero un código de recuperación.", "error")
            return _pantalla_recuperar(paso="correo", codigo_http=400)

        resultado = _validar_codigo(recuperacion.get("id_usuario"), codigo_ingresado)
        if resultado == "vencido" and recuperacion.get("id_usuario"):
            session.pop("recuperacion_contrasena", None)
            flash("El código venció o se usaron todos los intentos. Solicite uno nuevo.", "error")
            return _pantalla_recuperar(paso="correo", correo=correo, codigo_http=400)
        if resultado != "ok":
            flash("El código de recuperación no es válido.", "error")
            return _pantalla_recuperar(paso="codigo", correo=correo, codigo_http=400)

        if cuentas.error_contrasena(contrasena):
            flash(cuentas.error_contrasena(contrasena), "error")
            return _pantalla_recuperar(paso="codigo", correo=correo, codigo_http=400)
        if contrasena != confirmar_contrasena:
            flash("Las contraseñas no coinciden.", "error")
            return _pantalla_recuperar(paso="codigo", correo=correo, codigo_http=400)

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
                        flash("No se pudo actualizar la contraseña. Intente nuevamente.", "error")
                        return _pantalla_recuperar(paso="correo", codigo_http=400)
                conexion.commit()
        except oracledb.Error as error:
            current_app.logger.error("Error al actualizar contraseña recuperada: %s", error)
            flash("No se pudo actualizar la contraseña. Intente más tarde.", "error")
            return _pantalla_recuperar(paso="codigo", correo=correo, codigo_http=500)

        _borrar_codigo(recuperacion["id_usuario"])
        session.pop("recuperacion_contrasena", None)
        flash("Contraseña actualizada correctamente. Ya puede iniciar sesión.", "exito")
        return redirect(url_for("auth.login"))

    flash("Solicitud de recuperación no válida.", "error")
    return _pantalla_recuperar(paso="correo", codigo_http=400)


def _cuenta_desde_solicitud_antigua(identificador, contrasena):
    """Solicitudes hechas antes de que la cuenta se creara al registrarse.

    Si la persona tiene una solicitud pendiente sin cuenta y escribe bien su contraseña,
    se le crea la cuenta con el rol básico "Visitante" (igual que a las cuentas nuevas) y
    la solicitud queda enlazada para que Administración apruebe el puesto.
    Devuelve (fila de usuario, None), (None, aviso) o (None, None).
    """
    try:
        with obtener_conexion() as conexion:
            with conexion.cursor() as cursor:
                solicitud = cuentas.solicitud_de(cursor, identificador)
                # Solo se informa o se actúa si conoce la contraseña de la solicitud.
                if not solicitud or not check_password_hash(solicitud["contrasena"], contrasena):
                    return None, None
                if solicitud["estado"] == "RECHAZADA":
                    motivo = f" Motivo: {solicitud['observacion']}" if solicitud["observacion"] else ""
                    return None, f"Su solicitud de cuenta no fue aprobada.{motivo} Comuníquese con Administración."
                cursor.execute("LOCK TABLE usuarios, solicitudes_cuenta IN EXCLUSIVE MODE WAIT 5")
                id_basico = cuentas.rol_basico(cursor)
                ocupado = any(cuentas.dato_en_uso_por_usuario(cursor, columna, solicitud[columna.lower()])
                              for columna in ("NOMBRE_USUARIO", "CORREO", "IDENTIFICACION"))
                if id_basico is None or ocupado:
                    conexion.rollback()
                    return None, "Su solicitud de cuenta está pendiente. Comuníquese con Administración."
                nuevo_id = cursor.var(int)
                cursor.execute(
                    """
                    INSERT INTO USUARIOS (
                        NOMBRE_COMPLETO, IDENTIFICACION, CORREO, TELEFONO,
                        NOMBRE_USUARIO, CONTRASENA, ESTADO
                    ) VALUES (
                        :nombre, :identificacion, :correo, :telefono, :usuario, :contrasena, 'ACTIVO'
                    ) RETURNING ID_USUARIO INTO :nuevo_id
                    """,
                    nombre=solicitud["nombre_completo"], identificacion=solicitud["identificacion"],
                    correo=solicitud["correo"], telefono=solicitud["telefono"],
                    usuario=solicitud["nombre_usuario"], contrasena=solicitud["contrasena"], nuevo_id=nuevo_id,
                )
                id_usuario = nuevo_id.getvalue()[0]
                cursor.execute("INSERT INTO USUARIOS_ROLES (ID_USUARIO, ID_ROL) VALUES (:u, :r)", u=id_usuario, r=id_basico)
                cursor.execute("UPDATE SOLICITUDES_CUENTA SET ID_USUARIO_CREADO = :u WHERE ID_SOLICITUD = :id",
                               u=id_usuario, id=solicitud["id"])
            conexion.commit()
    except oracledb.Error as error:
        current_app.logger.warning("No se pudo activar la solicitud de cuenta: %s", error)
        return None, None
    return (id_usuario, solicitud["nombre_completo"], solicitud["nombre_usuario"], solicitud["correo"],
            solicitud["contrasena"], "ACTIVO"), None


@auth_bp.route("/registro", methods=["GET", "POST"])
def registro():
    """Pantalla "Crear cuenta".

    La cuenta se crea activa con el rol básico "Visitante" (sin información interna), así la
    persona entra de una vez. La persona NO elige su puesto: queda una solicitud "Por asignar"
    y Administración decide el rol al aprobarla.
    """
    if current_user.is_authenticated:
        return _redirigir_al_destino_tras_login()

    if request.method == "GET":
        return render_template("registro.html", datos={})

    datos_form = request.form.to_dict()
    datos_form.pop("contrasena", None)
    datos_form.pop("confirmacion", None)

    def error(mensaje, codigo=400):
        flash(mensaje, "error")
        return render_template("registro.html", datos=datos_form), codigo

    if not _csrf_valido(request.form.get("csrf_token")):
        return error("Su sesión de formulario expiró, intente nuevamente.")

    # Se ignora cualquier "rol" enviado: el puesto solo lo asigna Administración.
    formulario = {k: v for k, v in request.form.items() if k != "rol"}
    datos, mensaje = cuentas.validar_solicitud(formulario)
    if mensaje:
        return error(mensaje)

    contrasena_hash = generate_password_hash(datos["contrasena"])
    try:
        with obtener_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute("LOCK TABLE usuarios, solicitudes_cuenta IN EXCLUSIVE MODE WAIT 5")
                for columna, etiqueta in (("NOMBRE_USUARIO", "Ese nombre de usuario ya está registrado."),
                                          ("CORREO", "Ese correo ya está registrado."),
                                          ("IDENTIFICACION", "Esa identificación ya está registrada.")):
                    if cuentas.dato_en_uso(cursor, columna, datos[columna.lower()]):
                        conexion.rollback()
                        return error(etiqueta, 409)
                id_basico = cuentas.rol_basico(cursor)
                if id_basico is None:
                    conexion.rollback()
                    return error("El registro no está disponible: falta el rol Visitante. Avise a Administración.", 503)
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
                    nombre_completo=datos["nombre_completo"],
                    identificacion=datos["identificacion"],
                    correo=datos["correo"],
                    telefono=datos["telefono"],
                    nombre_usuario=datos["nombre_usuario"],
                    contrasena=contrasena_hash,
                    nuevo_id=nuevo_id,
                )
                id_usuario = nuevo_id.getvalue()[0]
                cursor.execute(
                    "INSERT INTO USUARIOS_ROLES (ID_USUARIO, ID_ROL) VALUES (:u, :r)",
                    u=id_usuario, r=id_basico,
                )
                if datos["rol"].upper() != cuentas.ROL_BASICO:
                    cursor.execute(
                        """
                        INSERT INTO SOLICITUDES_CUENTA (
                            NOMBRE_COMPLETO, IDENTIFICACION, CORREO, TELEFONO, NOMBRE_USUARIO,
                            CONTRASENA, ROL_SOLICITADO, ESTADO, ID_USUARIO_CREADO
                        ) VALUES (
                            :nombre_completo, :identificacion, :correo, :telefono, :nombre_usuario,
                            :contrasena, :rol, 'PENDIENTE', :id_usuario
                        )
                        """,
                        nombre_completo=datos["nombre_completo"],
                        identificacion=datos["identificacion"],
                        correo=datos["correo"],
                        telefono=datos["telefono"],
                        nombre_usuario=datos["nombre_usuario"],
                        contrasena=contrasena_hash,
                        rol=datos["rol"],
                        id_usuario=id_usuario,
                    )
            conexion.commit()
    except oracledb.IntegrityError:
        return error("El usuario, correo o identificación ya está registrado.", 409)
    except oracledb.Error as error_oracle:
        current_app.logger.error("Error al crear cuenta: %s", error_oracle)
        return error("No se pudo crear la cuenta. Intente más tarde.", 500)

    # Entra de una vez con acceso básico.
    session.clear()
    login_user(Usuario(id_usuario, datos["nombre_completo"], datos["nombre_usuario"], datos["correo"], ["Visitante"]))
    session.permanent = True
    _crear_token_de_api()
    return _redirigir_al_destino_tras_login()


@auth_bp.route("/logout")
@login_required
def logout():
    logout_user()
    session.clear()
    flash("Sesión cerrada correctamente.", "exito")
    return redirect(url_for("auth.login"))

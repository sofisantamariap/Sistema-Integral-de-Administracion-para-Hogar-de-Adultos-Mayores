import os
from datetime import timedelta
from pathlib import Path

from flask import Flask, redirect, send_from_directory, url_for
from flask_login import current_user, login_required

import auth
import seguridad
import usuarios_api
from Personal import api as personal_api
from HorasExtra import api as horas_extra_api
from Donaciones import api as donaciones_api
from Planilla import api as calculo_salarial_api
from Visitantes import api as visitantes_api
from Residentes import api as residentes_api
from Reportes import api as reportes_api
from Sitio import api as sitio_api
from roles.integration import integrate_roles
from roles.api import service, actor_id
from roles.navigation import allowed_pages

BASE_DIR = Path(__file__).resolve().parent.parent
PAGINAS_DIR = BASE_DIR / "paginas"
ASSETS_DIR = BASE_DIR / "assets"

app = Flask(
    __name__,
    static_folder=str(ASSETS_DIR),
    static_url_path="/assets",
)

app.secret_key = os.getenv("FLASK_SECRET_KEY") or os.urandom(32)
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = (
    os.getenv("FLASK_ENV") == "production"
)
# La sesión se cierra sola después de 2 horas sin usar el sistema.
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=2)
app.config["SESSION_REFRESH_EACH_REQUEST"] = True
# Nadie puede enviar más de 1 MB en una sola petición.
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024

seguridad.init_app(app)

auth.init_app(app)
usuarios_api.init_app(app)
integrate_roles(app)
personal_api.init_app(app)
horas_extra_api.init_app(app)
donaciones_api.init_app(app)
calculo_salarial_api.init_app(app)
visitantes_api.init_app(app)
residentes_api.init_app(app)
reportes_api.init_app(app)
sitio_api.init_app(app)


@app.after_request
def sin_cache_vieja(respuesta):
    """Páginas, estilos y scripts: el navegador siempre pregunta si hay una versión nueva,
    para que nadie siga viendo una pantalla vieja después de una actualización."""
    from flask import request
    if request.path.startswith(("/paginas/", "/assets/")):
        respuesta.headers["Cache-Control"] = "no-cache"
    return respuesta


@app.route("/")
def inicio():
    if current_user.is_authenticated:
        return redirect(
            url_for(
                "paginas_estaticas",
                filename="dashboard.html",
            )
        )

    return redirect(url_for("auth.login"))


@app.route("/favicon.ico")
def icono_del_sitio():
    """Icono de la pestaña: los navegadores lo piden solos en cada página."""
    return send_from_directory(ASSETS_DIR / "img", "logo-fundacion.png", max_age=86400)


@app.route("/fundacion")
def sitio_publico():
    """Página web pública de la Fundación (no necesita iniciar sesión)."""
    return send_from_directory(BASE_DIR / "publico", "fundacion.html")


@app.route("/paginas/<path:filename>")
@login_required
def paginas_estaticas(filename):
    return send_from_directory(PAGINAS_DIR, filename)


@app.route("/api/sesion")
@login_required
def sesion_actual():
    """Devuelve los datos del usuario que inició sesión."""

    permisos = service().identity(actor_id())["permisos"]
    return {
        "ok": True,
        "permisos": permisos,
        "paginas": allowed_pages(permisos),
        "nombre_completo": current_user.nombre_completo,
        "nombre_usuario": current_user.nombre_usuario,
        "rol": current_user.rol_principal.capitalize(),
    }


if __name__ == "__main__":
    from preparar_personal import preparar_personal
    from preparar_horas_extra import preparar_horas_extra
    from preparar_calculo_salarial import preparar_calculo_salarial
    from preparar_cuentas import preparar_cuentas
    from preparar_donaciones import preparar_donaciones
    from preparar_visitantes import preparar_visitantes
    from preparar_sitio import preparar_sitio
    from preparar_residentes import preparar_residentes
    from Personal.cierre import iniciar_cierre
    preparar_personal()
    preparar_horas_extra()
    preparar_calculo_salarial()
    preparar_cuentas()
    preparar_donaciones()
    preparar_visitantes()
    preparar_sitio()
    preparar_residentes()
    iniciar_cierre(app)
    puerto = int(os.getenv("FLASK_PORT", "5000"))
    # El modo de depuración permite ejecutar código desde el navegador si hay un error:
    # solo se activa a propósito con FLASK_DEBUG=1, nunca por defecto.
    depurar = os.getenv("FLASK_DEBUG") == "1"

    app.run(
        host="127.0.0.1",
        port=puerto,
        debug=depurar,
        use_reloader=False,
    )

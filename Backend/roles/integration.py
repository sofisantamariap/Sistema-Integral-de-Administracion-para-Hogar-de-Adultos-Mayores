"""Conecta la sesión del usuario con sus permisos."""
import secrets

from flask import abort, redirect, request, session, url_for, render_template
from flask_login import current_user

from .api import register_roles, service, actor_id
from .service import DomainError
from .navigation import PAGES, can_open, page_name


def integrate_roles(app, connection_factory=None):
    if connection_factory is None:
        from conexion import obtener_conexion
        connection_factory = obtener_conexion

    def authenticated_id():
        return int(current_user.get_id()) if current_user.is_authenticated else None

    app.config['ROLES_USER_RESOLVER'] = authenticated_id
    register_roles(app, connection_factory)

    @app.before_request
    def authorize_integrated_routes():
        endpoint = request.endpoint
        permissions = {
            'usuarios_api.listar_usuarios': 'usuarios.consultar',
            'usuarios_api.crear_usuario': 'usuarios.crear',
            'usuarios_api.modificar_usuario': 'usuarios.modificar',
            'usuarios_api.cambiar_estado': 'usuarios.desactivar',
            'usuarios_api.listar_roles': 'usuarios.consultar',
            'usuarios_api.listar_solicitudes': 'usuarios.crear',
            'usuarios_api.aprobar_solicitud': 'usuarios.crear',
            'usuarios_api.rechazar_solicitud': 'usuarios.crear',
            'roles.screen': 'roles.consultar',
        }
        permission = permissions.get(endpoint)
        screen = endpoint == 'paginas_estaticas'
        if screen and page_name(request.view_args.get('filename', '')) not in PAGES:
            # Una página que no existe muestra la página 404 normal (no un JSON de la API).
            abort(404)
        if permission is None and not screen:
            return None
        if not current_user.is_authenticated:
            if request.method == 'GET' and endpoint in ('roles.screen', 'paginas_estaticas'):
                return redirect(url_for('auth.login', next=request.full_path.rstrip('?')))
            raise DomainError('Inicie sesión para continuar.', 401)
        identity = service().identity(actor_id())
        allowed = can_open(request.view_args['filename'], identity['permisos']) if screen else permission in identity['permisos']
        if not allowed:
            if request.method == 'GET' and (screen or endpoint == 'roles.screen'):
                return render_template('acceso_denegado.html'), 403
            raise DomainError('No tiene permiso para realizar esta acción.', 403)
        if request.method == 'GET':
            # Un solo token por sesión, listo antes de que la pantalla haga sus consultas en paralelo.
            session.setdefault('roles_csrf', secrets.token_urlsafe(32))
        if request.method not in ('GET', 'HEAD', 'OPTIONS'):
            expected = session.get('roles_csrf')
            given = request.headers.get('X-CSRF-Token', '')
            if not expected or not secrets.compare_digest(expected.encode(), given.encode()):
                raise DomainError('La sesión de edición caducó. Recargue la página.', 403)

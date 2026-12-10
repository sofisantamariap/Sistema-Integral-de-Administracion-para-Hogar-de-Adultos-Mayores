import secrets
from functools import wraps
from flask import Blueprint, current_app, jsonify, request, session, render_template
import oracledb
from .service import DomainError

blueprint = Blueprint('roles', __name__, template_folder='templates', static_folder='static', url_prefix='/roles')


def service():
    return current_app.extensions['roles_service']


def actor_id():
    # Obtiene el usuario desde la sesión iniciada.
    resolver = current_app.config.get('ROLES_USER_RESOLVER')
    value = resolver() if resolver else session.get('id_usuario')
    if type(value) is not int or value < 1:
        raise DomainError('Inicie sesión para continuar.', 401)
    return value


def protected(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        uid = actor_id()
        if request.method not in ('GET', 'HEAD', 'OPTIONS'):
            expected = session.get('roles_csrf')
            given = request.headers.get('X-CSRF-Token', '')
            if not expected or not secrets.compare_digest(expected.encode(), given.encode()):
                raise DomainError('La sesión de edición caducó. Recargue la página.', 403)
        return fn(uid, *args, **kwargs)
    return wrapped


def body():
    value = request.get_json(silent=True)
    if not isinstance(value, dict):
        raise DomainError('Envíe un objeto JSON válido.')
    return value


def page():
    try:
        value = int(request.args.get('page', 1))
        if not 1 <= value <= 100000:
            raise ValueError()
        return value
    except ValueError:
        raise DomainError('Número de página inválido.')


@blueprint.errorhandler(DomainError)
def domain_error(error):
    return jsonify(error=str(error)), error.status


@blueprint.errorhandler(oracledb.Error)
def database_error(error):
    current_app.logger.error('Operación de roles fallida: %s', type(error).__name__)
    code = getattr(error.args[0], 'code', 0) if error.args else 0
    if code in (54, 30006, 60):
        return jsonify(error='Otro proceso está editando los accesos. Intente nuevamente.'), 409
    if code == 1:
        return jsonify(error='El registro ya existe. Recargue los datos.'), 409
    return jsonify(error='No se pudo completar la operación en Oracle. No se guardaron cambios.'), 503


@blueprint.after_request
def no_cache(response):
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; img-src 'self' data:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    return response


@blueprint.get('/')
def screen():
    return render_template('roles.html')


@blueprint.get('/api/catalogo')
@protected
def overview(uid):
    result = service().overview(uid)
    session.setdefault('roles_csrf', secrets.token_urlsafe(32))
    result['csrf'] = session['roles_csrf']
    from .policy import CATALOG
    result['sensibles'] = [p['code'] for p in CATALOG if p['sensitive']]
    return jsonify(result)


@blueprint.get('/api/sesion')
@protected
def identity(uid):
    actor = service().identity(uid)
    session.setdefault('roles_csrf', secrets.token_urlsafe(32))
    return jsonify(actor=actor, csrf=session['roles_csrf'])


@blueprint.post('/api/logout')
@protected
def logout(uid):
    if hasattr(current_app, 'login_manager'):
        from flask_login import logout_user
        logout_user()
    session.clear()
    return jsonify(ok=True)


@blueprint.post('/api/roles')
@protected
def create(uid):
    return jsonify(service().create_role(uid, body())), 201


@blueprint.put('/api/roles/<int:rid>')
@protected
def update(uid, rid):
    return jsonify(service().update_role(uid, rid, body()))


@blueprint.put('/api/roles/<int:rid>/permisos')
@protected
def permissions(uid, rid):
    return jsonify(service().update_permissions(uid, rid, body()))


@blueprint.get('/api/usuarios')
@protected
def users(uid):
    rol = request.args.get('rol', '')
    return jsonify(service().users(uid, request.args.get('q', ''), page(), int(rol) if rol.isdigit() else None))


@blueprint.put('/api/roles/<int:rid>/estado')
@protected
def change_state(uid, rid):
    return jsonify(service().change_state(uid, rid, body()))


@blueprint.delete('/api/roles/<int:rid>')
@protected
def delete(uid, rid):
    return jsonify(service().delete_role(uid, rid, body()))


@blueprint.put('/api/usuarios/<int:target>/roles')
@protected
def assign(uid, target):
    return jsonify(service().assign(uid, target, body()))


@blueprint.get('/api/historial')
@protected
def history(uid):
    return jsonify(service().history(uid, page()))


def require_permission(permission):
    """Comprueba el permiso; cada módulo valida de quién es el registro."""
    def decorate(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            identity = service().identity(actor_id())
            if permission not in identity['permisos']:
                raise DomainError('No tiene permiso para realizar esta acción.', 403)
            return fn(*args, **kwargs)
        return wrapper
    return decorate


def register_roles(app, connection_factory):
    from .service import RolesService
    app.extensions['roles_service'] = RolesService(connection_factory)
    app.register_blueprint(blueprint)
    # Devuelve el mismo error de acceso en los demás módulos.
    app.register_error_handler(DomainError, domain_error)

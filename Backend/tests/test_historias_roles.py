"""Aceptación de las tres historias asignadas; base desechable, sin tocar Oracle local."""
from flask import Flask
from roles.api import register_roles, require_permission
from test_roles import setup


def test_rf_fd02_modificar_datos_y_conservar_permisos(setup):
    service, _ = setup
    before = next(r for r in service.overview(1)['roles'] if r['id_rol'] == 2)
    service.update_role(1, 2, {
        'nombre': 'Colaborador operativo', 'descripcion': 'Responsabilidades actualizadas',
        'revision': before['revision'], 'motivo': 'Cambio de responsabilidades'})
    saved = next(r for r in service.overview(1)['roles'] if r['id_rol'] == 2)
    assert saved['nombre_rol'] == 'Colaborador operativo'
    assert saved['descripcion'] == 'Responsabilidades actualizadas'
    assert saved['permisos'] == before['permisos']


def test_rf_fd03_reemplazar_permisos_persistidos(setup):
    service, _ = setup
    catalog = service.overview(1)
    role = next(r for r in catalog['roles'] if r['id_rol'] == 2)
    permission = next(p['id_permiso'] for p in catalog['permisos']
                      if p['nombre_permiso'] == 'horas.propias.consultar')
    service.update_permissions(1, 2, {'permisos': [permission],
        'revision': role['revision'], 'motivo': 'Ajuste del nivel de acceso'})
    saved = next(r for r in service.overview(1)['roles'] if r['id_rol'] == 2)
    assert saved['permisos'] == [permission]
    assert service.identity(2)['permisos'] == ['horas.propias.consultar']


def test_rf_fd06_asignacion_controla_endpoint_integrado(setup):
    service, factory = setup
    app = Flask(__name__)
    app.config.update(TESTING=True, SECRET_KEY='acceptance-only')
    register_roles(app, factory)

    @app.get('/modulo-protegido')
    @require_permission('usuarios.consultar')
    def protected_module():
        return {'autorizado': True}

    client = app.test_client()
    with client.session_transaction() as session:
        session['id_usuario'] = 2
    assert client.get('/modulo-protegido').status_code == 403
    target = next(u for u in service.users(1)['items'] if u['id_usuario'] == 2)
    updated = service.assign(1, 2, {'roles': [1, 2], 'revision': target['revision'],
                                  'motivo': 'Asignación de responsabilidad'})
    assert client.get('/modulo-protegido').status_code == 200
    service.assign(1, 2, {'roles': [2], 'revision': updated['revision'],
                         'motivo': 'Retiro de responsabilidad'})
    assert client.get('/modulo-protegido').status_code == 403

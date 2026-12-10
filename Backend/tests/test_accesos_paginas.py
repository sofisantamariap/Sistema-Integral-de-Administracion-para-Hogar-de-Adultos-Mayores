from pathlib import Path
from types import SimpleNamespace

import pytest
from flask import Flask
from flask_login import LoginManager, UserMixin

from roles.integration import integrate_roles
from roles.navigation import allowed_pages
from roles.policy import DEFAULTS


@pytest.fixture
def screens():
    app = Flask(__name__, template_folder=str(Path(__file__).resolve().parents[1] / 'templates'))
    app.config.update(SECRET_KEY='prueba-aislada', TESTING=True)
    manager = LoginManager(app)

    class User(UserMixin):
        id = '1'

    @manager.user_loader
    def load(uid):
        return User() if uid == '1' else None

    permissions = set()
    integrate_roles(app, lambda: None)
    app.extensions['roles_service'] = SimpleNamespace(identity=lambda uid: {'permisos': permissions})
    app.add_url_rule('/login', 'auth.login', lambda: 'login')
    app.add_url_rule('/paginas/<path:filename>', 'paginas_estaticas', lambda filename: 'contenido autorizado')
    client = app.test_client()
    return client, permissions


PAGES = [
    'dashboard.html', 'gestion-usuarios.html', 'gestion-personal.html',
    'adultos-mayores/listado.html', 'adultos-mayores/index.html',
    'horas-extra.html', 'horas-extra-registro.html', 'control-donaciones.html',
    'reportes-estadisticas.html', 'contenido-institucional.html',
]
# Páginas que abre cada uno de los cinco roles con sus permisos iniciales.
ACCESS = {
    'Administrador': set(PAGES),
    'Colaborador': {'dashboard.html', 'gestion-personal.html', 'horas-extra.html', 'horas-extra-registro.html', 'reportes-estadisticas.html'},
    'Empleado': {'dashboard.html', 'gestion-personal.html', 'adultos-mayores/listado.html', 'horas-extra-registro.html'},
    'Secretario': {'dashboard.html', 'gestion-personal.html', 'adultos-mayores/listado.html', 'horas-extra-registro.html'},
    'Funcionario': {'dashboard.html', 'gestion-personal.html', 'horas-extra-registro.html'},
}


@pytest.mark.parametrize('role', ACCESS)
@pytest.mark.parametrize('page', PAGES)
def test_acceso_por_rol_y_url_directa(screens, role, page):
    client, permissions = screens
    permissions.update(DEFAULTS[role])
    with client.session_transaction() as state:
        state['_user_id'] = '1'
        state['_fresh'] = True
    result = client.get('/paginas/' + page)
    assert result.status_code == (200 if page in ACCESS[role] else 403)
    assert ('/paginas/' + page in allowed_pages(permissions)) == (page in ACCESS[role])
    if result.status_code == 403:
        assert 'Volver al inicio' in result.get_data(as_text=True)
        assert 'contenido autorizado' not in result.get_data(as_text=True)


def test_sin_sesion_redirige_al_login(screens):
    assert screens[0].get('/paginas/gestion-personal.html').status_code == 302


def test_revocacion_tiene_efecto_sin_cerrar_sesion(screens):
    client, permissions = screens
    with client.session_transaction() as state:
        state['_user_id'] = '1'
    permissions.add('usuarios.consultar')
    assert client.get('/paginas/gestion-usuarios.html').status_code == 200
    permissions.clear()
    assert client.get('/paginas/gestion-usuarios.html').status_code == 403
    assert client.get('/paginas/dashboard.html').status_code == 200


def test_ruta_no_catalogada_no_se_sirve(screens):
    assert screens[0].get('/paginas/desconocida.html').status_code == 404


def test_la_pagina_deja_un_solo_token_listo(screens):
    """Las consultas en paralelo de una pantalla deben compartir el token; si no, el primer guardado falla."""
    client, permissions = screens
    permissions.update(DEFAULTS['Administrador'])
    with client.session_transaction() as state:
        state['_user_id'] = '1'
    client.get('/paginas/dashboard.html')
    with client.session_transaction() as state:
        token = state['roles_csrf']
    client.get('/paginas/gestion-usuarios.html')
    with client.session_transaction() as state:
        assert token and state['roles_csrf'] == token


def test_el_login_recuerda_la_pagina_con_sus_datos(screens):
    destino = screens[0].get('/paginas/horas-extra-comprobante.html?id=5').headers['Location']
    assert 'horas-extra-comprobante.html' in destino and 'id%3D5' in destino

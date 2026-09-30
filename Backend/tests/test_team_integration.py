"""Ejecuta el login real de Alice contra una base aislada, sin tocar Oracle local."""
import pytest
from werkzeug.security import generate_password_hash
from test_roles import setup


@pytest.fixture
def team(setup, monkeypatch):
    import app as team_app
    import auth
    import usuarios_api
    service, factory = setup
    with factory() as c:
        for column in ('correo', 'contrasena', 'identificacion', 'telefono', 'fecha_creacion'):
            c.raw.execute('ALTER TABLE usuarios ADD COLUMN ' + column + ' TEXT')
        c.raw.execute('UPDATE usuarios SET contrasena=?', (generate_password_hash('integration-secret'),))
        c.commit()
    monkeypatch.setattr(auth, 'obtener_conexion', factory)
    monkeypatch.setattr(usuarios_api, 'obtener_conexion', factory)
    monkeypatch.setitem(team_app.app.extensions, 'roles_service', service)
    team_app.app.config.update(TESTING=True)
    return team_app.app.test_client(), factory, service


def login(client, user='admin'):
    assert client.get('/login').status_code == 200
    with client.session_transaction() as s:
        token = s['csrf_token']
        s['old'] = 'discard'
    response = client.post('/login', data={'usuario': user, 'password': 'integration-secret', 'csrf_token': token})
    assert response.status_code == 302
    with client.session_transaction() as s:
        assert 'old' not in s
        assert '_user_id' in s
        assert 'id_usuario' not in s  # No segunda sesión del módulo de roles.
    return client.get('/roles/api/sesion').json['csrf']


def test_team_login_opens_roles_and_logout_clears_both(team):
    client, _, _ = team
    assert client.get('/roles/').status_code == 302
    token = login(client)
    assert client.get('/roles/').status_code == 200
    assert client.get('/roles/api/catalogo').status_code == 200
    assert 'roles.consultar' in client.get('/api/sesion').json['permisos']
    assert client.post('/roles/api/logout', headers={'X-CSRF-Token': token}).status_code == 200
    assert client.get('/roles/api/catalogo').status_code == 401
    assert client.get('/api/sesion').status_code == 302


def test_colaborador_cannot_manage_users_or_roles(team):
    client, _, _ = team
    token = login(client, 'colab')
    assert client.get('/roles/').status_code == 403
    assert client.get('/api/usuarios').status_code == 403
    assert client.get('/paginas/gestion-usuarios.html').status_code == 403
    assert client.patch('/api/usuarios/1/estado', json={'activo': False}, headers={'X-CSRF-Token': token}).status_code == 403


def test_user_status_requires_csrf_and_preserves_last_admin(team):
    client, factory, _ = team
    token = login(client)
    assert client.patch('/api/usuarios/1/estado', json={'activo': False}).status_code == 403
    result = client.patch('/api/usuarios/1/estado', json={'activo': False}, headers={'X-CSRF-Token': token})
    assert result.status_code == 409
    with factory() as c:
        assert c.raw.execute('SELECT estado FROM usuarios WHERE id_usuario=1').fetchone()[0] == 'ACTIVO'


def test_permissions_revoked_during_team_session(team):
    client, factory, _ = team
    login(client)
    assert client.get('/api/usuarios').status_code == 200
    with factory() as c:
        c.raw.execute("DELETE FROM roles_permisos WHERE id_permiso IN (SELECT id_permiso FROM permisos WHERE nombre_permiso='usuarios.consultar')")
        c.commit()
    assert client.get('/api/usuarios').status_code == 403


def test_alice_logout_also_revokes_roles(team):
    client, _, _ = team
    login(client)
    assert client.get('/logout').status_code == 302
    assert client.get('/roles/api/sesion').status_code == 401

from werkzeug.security import generate_password_hash
from app_roles import create_app
from test_roles import setup
import pytest


@pytest.fixture
def client(setup):
    _,factory=setup
    with factory() as c:
        c.raw.execute('ALTER TABLE usuarios ADD COLUMN contrasena TEXT')
        c.raw.execute('UPDATE usuarios SET contrasena=?',(generate_password_hash('local-test-secret'),))
        c.commit()
    app=create_app(factory)
    app.config['TESTING']=True
    return app.test_client()


def token(client):
    client.get('/login')
    with client.session_transaction() as session:return session['login_csrf']


def test_login_validates_hash_and_rotates_session(client):
    csrf=token(client)
    with client.session_transaction() as session:session['old']='must vanish'
    response=client.post('/login',data={'csrf':csrf,'usuario':'admin','contrasena':'local-test-secret'})
    assert response.status_code==302
    with client.session_transaction() as session:
        assert session['id_usuario']==1
        assert 'old' not in session


def test_wrong_password_never_authenticates(client):
    response=client.post('/login',data={'csrf':token(client),'usuario':'admin','contrasena':'wrong'})
    assert response.status_code==200
    with client.session_transaction() as session:assert 'id_usuario' not in session


def test_login_throttle(client):
    csrf=token(client)
    for _ in range(5): client.post('/login',data={'csrf':csrf,'usuario':'admin','contrasena':'wrong'})
    assert client.post('/login',data={'csrf':csrf,'usuario':'admin','contrasena':'wrong'}).status_code==429


def test_inactive_login_denied(client):
    client.post('/login',data={'csrf':token(client),'usuario':'inactivo','contrasena':'local-test-secret'})
    with client.session_transaction() as session:assert 'id_usuario' not in session


def test_logout_and_no_session(client):
    client.post('/login',data={'csrf':token(client),'usuario':'admin','contrasena':'local-test-secret'})
    identity=client.get('/roles/api/sesion').json
    assert client.post('/roles/api/logout',json={},headers={'X-CSRF-Token':identity['csrf']}).status_code==200
    assert client.get('/roles/api/catalogo').status_code==401

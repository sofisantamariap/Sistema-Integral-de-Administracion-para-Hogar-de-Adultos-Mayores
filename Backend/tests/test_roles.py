"""Integración de negocio sobre SQLite adaptado; las particularidades Oracle se prueban aparte."""
import re
import sqlite3
from datetime import datetime
from contextlib import contextmanager
import pytest
from flask import Flask
from roles.api import register_roles
from roles.service import RolesService, DomainError, ids, role_fields
from roles.policy import CORE, CATALOG, DEFAULTS


class Out:
    def getvalue(self): return [self.value]


class Cursor:
    def __init__(self, connection): self.raw = connection.raw.cursor()
    def __enter__(self): return self
    def __exit__(self, *args): self.raw.close()
    @property
    def description(self): return self.raw.description
    def fetchall(self):
        values = self.raw.fetchall()
        names = [column[0].lower() for column in self.raw.description]
        if 'fecha_modificacion' in names:
            index = names.index('fecha_modificacion')
            values = [tuple(datetime.fromisoformat(value) if i == index else value
                            for i, value in enumerate(row)) for row in values]
        return values
    def fetchone(self): return self.raw.fetchone()
    def var(self, kind): return Out()
    def execute(self, sql, params=None, **kwargs):
        params = dict(params or kwargs)
        if sql.startswith('LOCK TABLE'): return
        output = params.pop('salida', None)
        sql = re.sub(r' RETURNING \w+ INTO :salida', '', sql)
        sql = re.sub(r'OFFSET :offset ROWS FETCH NEXT (30|:tamano) ROWS ONLY', lambda m: 'LIMIT ' + ('30' if m.group(1) == '30' else ':tamano') + ' OFFSET :offset', sql)
        sql = re.sub(r'FETCH FIRST 1 ROW ONLY', 'LIMIT 1', sql)
        self.raw.execute(sql, params)
        if output is not None: output.value = self.raw.lastrowid


class Connection:
    def __init__(self, path):
        self.raw = sqlite3.connect(path)
        self.raw.execute('PRAGMA foreign_keys=ON')
    def __enter__(self): return self
    def __exit__(self, *args): self.close()
    def cursor(self): return Cursor(self)
    def commit(self): self.raw.commit()
    def rollback(self): self.raw.rollback()
    def close(self): self.raw.close()


@pytest.fixture
def setup(tmp_path):
    path = tmp_path / 'db.sqlite'
    raw = sqlite3.connect(path)
    raw.executescript('''
      CREATE TABLE usuarios(id_usuario INTEGER PRIMARY KEY,nombre_completo TEXT,nombre_usuario TEXT,estado TEXT);
      CREATE TABLE roles(id_rol INTEGER PRIMARY KEY,nombre_rol TEXT UNIQUE,descripcion TEXT,estado TEXT DEFAULT 'ACTIVO');
      CREATE TABLE permisos(id_permiso INTEGER PRIMARY KEY,nombre_permiso TEXT UNIQUE,descripcion TEXT,modulo TEXT);
      CREATE TABLE usuarios_roles(id_usuario INTEGER REFERENCES usuarios,id_rol INTEGER REFERENCES roles,PRIMARY KEY(id_usuario,id_rol));
      CREATE TABLE roles_permisos(id_rol INTEGER REFERENCES roles,id_permiso INTEGER REFERENCES permisos,PRIMARY KEY(id_rol,id_permiso));
      CREATE TABLE historial_cambios(id_historial INTEGER PRIMARY KEY,tabla_afectada TEXT,id_registro INTEGER,campo_modificado TEXT,valor_anterior TEXT,valor_nuevo TEXT,usuario_modificacion INTEGER REFERENCES usuarios,fecha_modificacion TEXT DEFAULT CURRENT_TIMESTAMP);
      INSERT INTO usuarios VALUES(1,'Admin','admin','ACTIVO'),(2,'Colaborador','colab','ACTIVO'),(3,'Inactivo','inactivo','INACTIVO');
      INSERT INTO roles(id_rol,nombre_rol,descripcion) VALUES(1,'Administrador','Control'),(2,'Colaborador','Trabajo');
      INSERT INTO usuarios_roles VALUES(1,1),(2,2);
    ''')
    for number, p in enumerate(CATALOG, 1):
        raw.execute('INSERT INTO permisos VALUES(?,?,?,?)', (number,p['code'],p['label'],p['module']))
        if p['code'] in DEFAULTS['Administrador']: raw.execute('INSERT INTO roles_permisos VALUES(1,?)',(number,))
        if p['code'] in DEFAULTS['Colaborador']: raw.execute('INSERT INTO roles_permisos VALUES(2,?)',(number,))
    raw.commit();raw.close()
    factory = lambda: Connection(path)
    service = RolesService(factory)
    return service, factory


def snapshot(service, role=1):
    return next(r for r in service.overview(1)['roles'] if r['id_rol']==role)


def test_initial_policy_excludes_sensitive():
    assert 'residentes.medico.modificar' in DEFAULTS['Empleado']
    assert 'residentes.medico.modificar' not in DEFAULTS['Administrador']
    assert 'reportes.exportar' in DEFAULTS['Administrador']
    assert CORE <= DEFAULTS['Administrador']


@pytest.mark.parametrize('value', [None, '1', [True], [0], [1,1], ['1'], list(range(1,252))])
def test_invalid_id_lists(value):
    with pytest.raises(DomainError): ids(value)


def test_create_and_audit(setup):
    service, factory = setup
    created = service.create_role(1, {'nombre':'Recepción','descripcion':'Atención','motivo':'Nueva responsabilidad'})
    assert created['permisos']==[]
    with factory() as c:
        assert c.raw.execute('SELECT COUNT(*) FROM historial_cambios').fetchone()[0]==1


def test_history_serializes_audit_and_denies_unauthorized(setup):
    service, factory = setup
    service.create_role(1, {'nombre':'Historial','motivo':'Prueba de auditoría'})
    result = service.history(1)
    assert result['total'] == 1
    assert 'T' in result['items'][0]['fecha_modificacion']
    assert 'Prueba de auditoría' in result['items'][0]['valor_nuevo']
    with pytest.raises(DomainError) as error:
        service.history(2)
    assert error.value.status == 403


def test_duplicate_case_name(setup):
    with pytest.raises(DomainError, match='Ya existe'):
        setup[0].create_role(1, {'nombre':'administrador','motivo':'Duplicado de prueba'})


def test_bad_reason_rolls_back(setup):
    service, factory = setup
    with pytest.raises(DomainError, match='motivo'):
        service.create_role(1, {'nombre':'No persistir','motivo':'x'})
    with factory() as c:
        assert c.raw.execute("SELECT COUNT(*) FROM roles WHERE nombre_rol='No persistir'").fetchone()[0]==0


def test_stale_revision_blocks_overwrite(setup):
    service,_=setup; before=snapshot(service,2)
    data={'nombre':'Personal','descripcion':'Actualizado','revision':before['revision'],'motivo':'Cambio de nombre'}
    service.update_role(1,2,data)
    with pytest.raises(DomainError,match='Otro cambio'): service.update_role(1,2,data)


def test_last_admin_permissions_rollback(setup):
    service,_=setup; before=snapshot(service)
    with pytest.raises(DomainError,match='al menos un usuario'):
        service.update_permissions(1,1,{'permisos':[],'revision':before['revision'],'motivo':'Prueba de protección'})
    assert snapshot(service)['permisos']==before['permisos']


def test_last_admin_assignment_rollback(setup):
    service,_=setup; before=service.users(1)['items'][0]
    with pytest.raises(DomainError,match='al menos un usuario'):
        service.assign(1,1,{'roles':[],'revision':before['revision'],'motivo':'Retirar administración'})
    assert service.identity(1)['permisos']


def test_sensitive_permission_cannot_be_self_granted(setup):
    service,factory=setup
    with factory() as connection:
        connection.raw.execute("DELETE FROM roles_permisos WHERE id_permiso IN (SELECT id_permiso FROM permisos WHERE nombre_permiso='roles.delegar')")
        connection.commit()
    overview=service.overview(1); before=snapshot(service)
    medical=next(p['id_permiso'] for p in overview['permisos'] if p['nombre_permiso']=='residentes.medico.consultar')
    with pytest.raises(DomainError,match='no posee'):
        service.update_permissions(1,1,{'permisos':before['permisos']+[medical],'revision':before['revision'],'motivo':'Intento de elevación'})


def test_assignment_then_revoke_immediate(setup):
    service,_=setup
    user=next(u for u in service.users(1)['items'] if u['id_usuario']==2)
    assigned=service.assign(1,2,{'roles':[1,2],'revision':user['revision'],'motivo':'Apoyo administrativo'})
    assert CORE <= set(service.identity(2)['permisos'])
    service.assign(1,2,{'roles':[2],'revision':assigned['revision'],'motivo':'Fin del apoyo temporal'})
    assert not CORE <= set(service.identity(2)['permisos'])


def test_inactive_user_cannot_receive_roles(setup):
    service,_=setup; target=next(u for u in service.users(1)['items'] if u['id_usuario']==3)
    with pytest.raises(DomainError,match='activos'):
        service.assign(1,3,{'roles':[1],'revision':target['revision'],'motivo':'Prueba usuario inactivo'})


def test_unprivileged_cannot_modify(setup):
    with pytest.raises(DomainError) as error:
        setup[0].create_role(2,{'nombre':'No autorizado','motivo':'Prueba de acceso'})
    assert error.value.status==403


def test_query_treats_wildcards_as_text(setup):
    assert setup[0].users(1, '%')['items']==[]
    assert setup[0].users(1, "' OR 1=1 --")['items']==[]


@pytest.fixture
def client(setup):
    app=Flask(__name__);app.config.update(TESTING=True,SECRET_KEY='test-only')
    register_roles(app,setup[1])
    return app.test_client()


def login(client, uid=1):
    with client.session_transaction() as session: session['id_usuario']=uid
    return client.get('/roles/api/catalogo').json


def test_unauthenticated_denied(client):
    assert client.get('/roles/api/catalogo').status_code==401


def test_csrf_required(client):
    login(client)
    assert client.post('/roles/api/roles',json={'nombre':'Recepción','motivo':'Prueba CSRF'}).status_code==403


def test_api_create_requires_session_and_token(client):
    data=login(client)
    result=client.post('/roles/api/roles',json={'nombre':'Recepción','motivo':'Nueva responsabilidad'},headers={'X-CSRF-Token':data['csrf']})
    assert result.status_code==201
    assert result.headers['Cache-Control']=='no-store'


def test_client_cannot_choose_actor(client):
    login(client,2)
    assert client.get('/roles/api/catalogo?id_usuario=1').status_code==403


def test_inactive_session_denied(client):
    with client.session_transaction() as session:session['id_usuario']=3
    assert client.get('/roles/api/catalogo').status_code==401


def test_invalid_json_and_page(client):
    data=login(client)
    assert client.post('/roles/api/roles',json=[],headers={'X-CSRF-Token':data['csrf']}).status_code==400
    assert client.get('/roles/api/usuarios?page=-1').status_code==400


def test_html_and_static_available(client):
    response=client.get('/roles/')
    assert response.status_code==200
    assert 'frame-ancestors' in response.headers['Content-Security-Policy']
    assert client.get('/roles/static/roles.js').status_code==200

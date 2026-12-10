"""Consulta de residentes (/api/residentes) con permisos simulados."""
from contextlib import contextmanager
from datetime import date, datetime

import pytest
from flask import Flask

from Residentes import api
from roles.service import DomainError


class Auditoria:
    """Misma firma que RolesService.audit: falla si se llama con argumentos de menos."""

    def audit(self, cursor, actor_id, table, record_id, action, before, after, reason):
        assert len(reason.strip()) >= 5

FILAS = [
    {'codigo_paciente': 1, 'nombre_completo': 'María Eugenia Solano Rojas', 'identificacion': '103120458',
     'fecha_nacimiento': datetime(1941, 5, 12), 'edad': None, 'genero': 'Femenino', 'nacionalidad': 'Costarricense',
     'telefono': '2253-4170', 'estado_civil': 'Viuda', 'tipo_sangre': 'O+', 'estado': 'ACTIVO'},
    {'codigo_paciente': 2, 'nombre_completo': 'Rafael Ángel Quesada Brenes', 'identificacion': '301940582',
     'fecha_nacimiento': None, 'edad': 89, 'genero': 'Masculino', 'nacionalidad': 'Costarricense',
     'telefono': None, 'estado_civil': 'Casado', 'tipo_sangre': 'O-', 'estado': 'en observación'},
]


@pytest.fixture
def cliente(monkeypatch):
    permisos = {'residentes.consultar'}

    @contextmanager
    def db():
        yield None, {'id_usuario': 1, 'permisos': permisos}

    monkeypatch.setattr(api, 'db', db)
    monkeypatch.setattr(api, 'actor_id', lambda: 1)
    monkeypatch.setattr(api, 'rows', lambda cur, sql: FILAS)
    app = Flask(__name__)
    app.secret_key = 'prueba'
    app.register_blueprint(api.bp)
    app.register_error_handler(DomainError, lambda e: ({'error': str(e)}, e.status))
    return app.test_client(), permisos


def test_lista_con_edad_y_resumen(cliente):
    client, _ = cliente
    datos = client.get('/api/residentes').json
    maria, rafael = datos['items']
    assert maria['edad'] == api.edad(date(1941, 5, 12), None, datetime.now(api.TZ).date())
    assert maria['fecha_nacimiento'] == '1941-05-12' and rafael['edad'] == 89
    assert rafael['estado'] == 'EN OBSERVACIÓN'
    assert datos['resumen']['total'] == 2 and datos['resumen']['activos'] == 1 and datos['resumen']['observacion'] == 1


def test_sin_permiso_no_ve_residentes(cliente):
    client, permisos = cliente
    permisos.clear()
    assert client.get('/api/residentes').status_code == 403


def test_edad_cumple_anios():
    assert api.edad(date(1941, 5, 12), None, date(2026, 5, 11)) == 84
    assert api.edad(date(1941, 5, 12), None, date(2026, 5, 12)) == 85


def test_editar_residente_valida_y_guarda(cliente, monkeypatch):
    client, permisos = cliente
    permisos.add('residentes.modificar')
    guardado = {}

    class Cur:
        connection = type('C', (), {'commit': lambda self: guardado.setdefault('commit', True)})()

        def execute(self, sql, **params):
            guardado.update(params)

    @contextmanager
    def db():
        yield Cur(), {'id_usuario': 1, 'permisos': permisos}

    consultas = iter([[{'codigo_paciente': 1}], []])
    monkeypatch.setattr(api, 'db', db)
    monkeypatch.setattr(api, 'rows', lambda cur, sql, **p: next(consultas))
    monkeypatch.setattr(api, 'service', lambda: Auditoria())
    with client.session_transaction() as sesion:
        sesion['roles_csrf'] = 'token'
    datos = {'nombre_completo': 'María Eugenia Solano Rojas', 'identificacion': '103120458',
             'fecha_nacimiento': '1941-05-12', 'estado': 'EN OBSERVACIÓN', 'tipo_sangre': 'O+'}
    r = client.put('/api/residentes/1', json=datos, headers={'X-CSRF-Token': 'token'})
    assert r.status_code == 200 and guardado['estado'] == 'EN OBSERVACIÓN' and guardado['commit']
    assert client.put('/api/residentes/1', json=datos).status_code == 403  # sin token CSRF
    r = client.put('/api/residentes/1', json=dict(datos, estado='OTRO'), headers={'X-CSRF-Token': 'token'})
    assert r.status_code == 400


def test_resumen_de_habitaciones(cliente, monkeypatch):
    client, _ = cliente
    filas = [dict(FILAS[0], habitacion='101'), dict(FILAS[1], habitacion='102'),
             dict(FILAS[0], codigo_paciente=3, nombre_completo='Egresado', habitacion='103', estado='EGRESADO')]
    monkeypatch.setattr(api, 'rows', lambda cur, sql: filas)
    datos = client.get('/api/residentes').json
    assert datos['resumen']['habitaciones_total'] == 10
    assert datos['resumen']['habitaciones_libres'] == 8  # quien egresó deja libre la 103
    ocupadas = {h['numero']: h['ocupada_por'] for h in datos['habitaciones']}
    assert ocupadas['101'] == 'María Eugenia Solano Rojas' and ocupadas['103'] is None


def test_validar_habitacion():
    hoy = date(2026, 11, 16)
    base = {'nombre_completo': 'Ana Lucía Mora Solís', 'identificacion': '105550333', 'estado': 'ACTIVO'}
    assert api.validar(dict(base, habitacion='105'), hoy)['habitacion'] == '105'
    with pytest.raises(DomainError):
        api.validar(dict(base, habitacion='999'), hoy)
    assert api.validar(dict(base, habitacion='105', estado='EGRESADO'), hoy)['habitacion'] is None


def _cliente_registro(cliente, monkeypatch, respuestas):
    client, permisos = cliente
    guardado = {'sql': []}

    class Cur:
        connection = type('C', (), {'commit': lambda self: guardado.setdefault('commit', True)})()

        def execute(self, sql, **params):
            guardado['sql'].append(sql)
            guardado.update(params)

    @contextmanager
    def db():
        yield Cur(), {'id_usuario': 1, 'permisos': permisos}

    consultas = iter(respuestas)
    monkeypatch.setattr(api, 'db', db)
    monkeypatch.setattr(api, 'rows', lambda cur, sql, **p: next(consultas))
    monkeypatch.setattr(api, 'service', lambda: Auditoria())
    with client.session_transaction() as sesion:
        sesion['roles_csrf'] = 'token'
    return client, permisos, guardado


NUEVO = {'nombre_completo': 'Ana Lucía Mora Solís', 'identificacion': '105550333', 'fecha_nacimiento': '1945-03-02',
         'genero': 'Femenino', 'estado': 'ACTIVO', 'habitacion': '105'}


def test_registrar_residente_con_habitacion(cliente, monkeypatch):
    client, permisos, guardado = _cliente_registro(cliente, monkeypatch, [[], [], [], [{'siguiente': 17}]])
    assert client.post('/api/residentes', json=NUEVO, headers={'X-CSRF-Token': 'token'}).status_code == 403
    permisos.add('residentes.crear')
    r = client.post('/api/residentes', json=NUEVO, headers={'X-CSRF-Token': 'token'})
    assert r.status_code == 201 and r.json['codigo'] == 17
    assert guardado['habitacion'] == '105' and guardado['codigo_paciente'] == 17 and guardado['commit']


def test_no_registra_en_habitacion_ocupada(cliente, monkeypatch):
    client, permisos, _ = _cliente_registro(cliente, monkeypatch, [[], [{'nombre_completo': 'Otra persona'}]])
    permisos.add('residentes.crear')
    r = client.post('/api/residentes', json=NUEVO, headers={'X-CSRF-Token': 'token'})
    assert r.status_code == 409 and 'ocupada' in r.json['error']


def test_no_registra_residente_menor_de_65(cliente, monkeypatch):
    client, permisos, guardado = _cliente_registro(cliente, monkeypatch, [[], [], [], [{'siguiente': 18}]])
    permisos.add('residentes.crear')
    r = client.post('/api/residentes', json={**NUEVO, 'fecha_nacimiento': '2010-01-01'}, headers={'X-CSRF-Token': 'token'})
    assert r.status_code == 400 and 'al menos 65' in r.json['error']
    assert not guardado.get('commit')


def test_eliminar_residente_solo_administracion_y_sin_expediente(cliente, monkeypatch):
    import oracledb
    client, permisos = cliente
    permisos.add('residentes.modificar')
    estado = {'admin': False, 'ligado': False, 'borrados': 0}

    class Cur:
        connection = type('C', (), {'commit': lambda self: estado.update(borrados=estado['borrados'] + 1)})()

        def execute(self, sql, **params):
            if estado['ligado']:
                raise oracledb.IntegrityError('ORA-02292')

    @contextmanager
    def db():
        yield Cur(), {'id_usuario': 1, 'permisos': permisos}

    def filas(cur, sql, **p):
        if 'usuarios_roles' in sql:
            return [{'x': 1}] if estado['admin'] else []
        return [{'nombre_completo': 'María Solano', 'identificacion': '1'}] if p['c'] == 1 else []

    monkeypatch.setattr(api, 'db', db)
    monkeypatch.setattr(api, 'rows', filas)
    monkeypatch.setattr(api, 'service', lambda: Auditoria())
    with client.session_transaction() as sesion:
        sesion['roles_csrf'] = 'token'
    borrar = lambda c=1, t='token': client.delete(f'/api/residentes/{c}', headers={'X-CSRF-Token': t}).status_code
    assert borrar() == 403                     # modifica, pero no es Administración
    estado['admin'] = True
    assert borrar(t='otro') == 403 and borrar(9) == 404
    estado['ligado'] = True
    assert borrar() == 409 and not estado['borrados']
    estado['ligado'] = False
    assert borrar() == 200 and estado['borrados'] == 1

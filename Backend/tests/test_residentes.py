"""Consulta de residentes (/api/residentes) con permisos simulados."""
from contextlib import contextmanager
from datetime import date, datetime

import pytest
from flask import Flask

from Residentes import api
from roles.service import DomainError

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
    monkeypatch.setattr(api, 'service', lambda: type('S', (), {'audit': lambda *a: None})())
    with client.session_transaction() as sesion:
        sesion['roles_csrf'] = 'token'
    datos = {'nombre_completo': 'María Eugenia Solano Rojas', 'identificacion': '103120458',
             'fecha_nacimiento': '1941-05-12', 'estado': 'EN OBSERVACIÓN', 'tipo_sangre': 'O+'}
    r = client.put('/api/residentes/1', json=datos, headers={'X-CSRF-Token': 'token'})
    assert r.status_code == 200 and guardado['estado'] == 'EN OBSERVACIÓN' and guardado['commit']
    assert client.put('/api/residentes/1', json=datos).status_code == 403  # sin token CSRF
    r = client.put('/api/residentes/1', json=dict(datos, estado='OTRO'), headers={'X-CSRF-Token': 'token'})
    assert r.status_code == 400

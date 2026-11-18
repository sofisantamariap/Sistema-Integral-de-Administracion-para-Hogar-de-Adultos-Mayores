"""Cálculo salarial, feriados y recargos sobre una base aislada (SQLite en archivo)."""
from contextlib import contextmanager
from datetime import date, datetime
import sqlite3

import pytest
from flask import Flask, session

from Planilla import api, calculo
from roles.service import DomainError

FECHAS = {'fecha', 'hora_entrada', 'hora_salida', 'fecha_ingreso', 'horario_desde', 'vigente_desde'}
ADMIN, COLABORADOR, SIN_VINCULO, CONSULTA = 1, 2, 3, 4
PERMISOS = {
    ADMIN: {'horas.aprobar', 'personal.sensible', 'horas.propias.consultar'},
    COLABORADOR: {'horas.propias.consultar'},
    SIN_VINCULO: {'horas.propias.consultar'},
    CONSULTA: {'horas.consultar', 'horas.aprobar'},
}


class Cursor:
    def __init__(self, con):
        self.raw = con.cursor()

    @property
    def description(self):
        return self.raw.description

    @property
    def rowcount(self):
        return self.raw.rowcount

    def execute(self, sql, params=None, **kwargs):
        if sql.lstrip().upper().startswith('LOCK TABLE'):
            return
        params = params or kwargs
        values = {k: v.isoformat() if isinstance(v, (date, datetime)) else v for k, v in params.items()}
        self.raw.execute(sql.replace(' FOR UPDATE', ''), values)

    def fetchall(self):
        names = [column[0].lower() for column in self.description]
        return [tuple(datetime.fromisoformat(v) if v and n in FECHAS else v for n, v in zip(names, row))
                for row in self.raw.fetchall()]


@pytest.fixture
def planilla(tmp_path, monkeypatch):
    path = tmp_path / 'planilla.sqlite'
    con = sqlite3.connect(path)
    con.executescript('''
        CREATE TABLE usuarios (id_usuario INTEGER PRIMARY KEY, id_colaborador INTEGER);
        CREATE TABLE colaboradores (id_colaborador INTEGER PRIMARY KEY, nombre_completo TEXT, puesto TEXT,
            estado TEXT, fecha_ingreso TEXT, horario TEXT, dias_laborales TEXT, horario_desde TEXT,
            salario_mensual REAL);
        CREATE TABLE asistencia (id_asistencia INTEGER PRIMARY KEY, id_colaborador INTEGER, fecha TEXT,
            hora_entrada TEXT, hora_salida TEXT, estado_asistencia TEXT);
        CREATE TABLE horas_extra (id_hora_extra INTEGER PRIMARY KEY, id_colaborador INTEGER, fecha TEXT,
            cantidad_horas REAL, tipo_horario TEXT, es_feriado INTEGER, pago_extra REAL, estado_permiso TEXT);
        CREATE TABLE feriados (id_feriado INTEGER PRIMARY KEY, fecha TEXT UNIQUE, descripcion TEXT,
            pago_obligatorio INTEGER, estado TEXT, registrado_por INTEGER, fecha_registro TEXT);
        CREATE TABLE politica_salarial (id_politica INTEGER PRIMARY KEY, recargo_nocturno REAL,
            vigente_desde TEXT UNIQUE, creado_por INTEGER, motivo TEXT);
        INSERT INTO politica_salarial VALUES (1, 0, '0001-01-01T00:00:00', NULL, 'Política inicial de prueba');
        INSERT INTO usuarios VALUES (1, 1), (2, 2), (3, NULL), (4, NULL);
        INSERT INTO colaboradores VALUES
            (1, 'Persona de prueba A', 'Administración', 'ACTIVO', '2026-01-05', '08:00 - 16:00', '0,1,2,3,4', '2026-01-05', 600000),
            (2, 'Persona de prueba B', 'Cuido', 'ACTIVO', '2026-01-05', '22:00 - 04:00', '0,1,2,3,4', '2026-01-05', 600000),
            (3, 'Persona de prueba C', 'Cocina', 'ACTIVO', '2026-10-16', '08:00 - 16:00', '0,1,2,3,4', '2026-10-16', NULL),
            (4, 'Persona de prueba D', 'Cocina', 'INACTIVO', '2026-01-05', '08:00 - 16:00', '0,1,2,3,4', '2026-01-05', 500000);
        INSERT INTO feriados VALUES (1, '2026-10-12', 'Feriado de prueba', 1, 'ACTIVO', 1, '2026-01-01T00:00:00'),
            (2, '2026-10-05', 'Feriado no obligatorio', 0, 'ACTIVO', 1, '2026-01-01T00:00:00');
        INSERT INTO asistencia (id_colaborador, fecha, hora_entrada, hora_salida, estado_asistencia) VALUES
            (1, '2026-10-01', '2026-10-01T08:00:00', '2026-10-01T16:00:00', 'PUNTUAL'),
            (1, '2026-10-02', '2026-10-02T08:20:00', '2026-10-02T16:00:00', 'TARDANZA'),
            (1, '2026-10-06', NULL, NULL, 'AUSENCIA'),
            (1, '2026-10-07', NULL, NULL, 'JUSTIFICADA'),
            (1, '2026-10-12', '2026-10-12T08:00:00', '2026-10-12T16:00:00', 'PUNTUAL'),
            (2, '2026-10-01', '2026-10-01T22:00:00', '2026-10-02T04:00:00', 'PUNTUAL'),
            (2, '2026-10-12', NULL, NULL, 'AUSENCIA');
        INSERT INTO horas_extra (id_colaborador, fecha, cantidad_horas, tipo_horario, es_feriado, pago_extra, estado_permiso) VALUES
            (1, '2026-10-01', 2, 'DIURNA', 0, 7500, 'APROBADO'),
            (1, '2026-10-12', 1, 'DIURNA', 1, 7500, 'APROBADO'),
            (1, '2026-10-02', 3, 'DIURNA', 0, NULL, 'PENDIENTE'),
            (1, '2026-09-30', 2, 'DIURNA', 0, 7500, 'APROBADO');
    ''')
    con.commit()
    con.close()

    @contextmanager
    def db(write=False):
        connection = sqlite3.connect(path)
        try:
            uid = session['id_usuario']
            yield Cursor(connection), {'id_usuario': uid, 'nombre_completo': f'Cuenta {uid}', 'permisos': PERMISOS[uid]}
            if write:
                connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    monkeypatch.setattr(api, 'db', db)
    monkeypatch.setattr(api, 'now', lambda: datetime(2026, 11, 4, 20, 0, 0))
    app = Flask(__name__)
    app.config.update(SECRET_KEY='prueba-aislada', TESTING=True)
    app.register_blueprint(api.bp)
    app.register_error_handler(DomainError, lambda error: ({'error': str(error)}, error.status))
    client = app.test_client()
    como(client, ADMIN)
    return client, path


def como(client, uid):
    with client.session_transaction() as state:
        state.update(id_usuario=uid, roles_csrf='token-prueba')


def enviar(client, ruta, data=None, metodo='post', token='token-prueba'):
    return getattr(client, metodo)('/api/calculo-salarial' + ruta, json=data, headers={'X-CSRF-Token': token})


# ------------------------------------------------------------ reglas puras

def test_minutos_nocturnos_por_intervalos():
    dia = date(2026, 10, 1)
    assert calculo.minutos_nocturnos(datetime(2026, 10, 1, 8), datetime(2026, 10, 1, 16)) == 0
    assert calculo.minutos_nocturnos(datetime(2026, 10, 1, 17), datetime(2026, 10, 1, 21)) == 120
    assert calculo.minutos_nocturnos(datetime(2026, 10, 1, 22), datetime(2026, 10, 2, 6)) == 420
    assert calculo.minutos_nocturnos(datetime(2026, 10, 1, 3), datetime(2026, 10, 1, 6)) == 120
    assert calculo.minutos_nocturnos(datetime.combine(dia, datetime.min.time()), datetime(2026, 10, 3)) == 20 * 60


def test_dias_pagados_segun_ingreso():
    octubre = date(2026, 10, 1)
    assert calculo.dias_pagados(octubre, date(2026, 1, 5)) == 30
    assert calculo.dias_pagados(octubre, date(2026, 10, 1)) == 30
    assert calculo.dias_pagados(octubre, date(2026, 10, 16)) == 15
    assert calculo.dias_pagados(octubre, date(2026, 10, 31)) == 1
    assert calculo.dias_pagados(octubre, date(2026, 11, 2)) == 0


# ------------------------------------------------------------ cálculo API

def test_calculo_completo_de_un_colaborador(planilla):
    client, _ = planilla
    data = client.get('/api/calculo-salarial/colaboradores/1?mes=2026-10').json
    assert data['salario_diario'] == 20000.0 and data['valor_hora'] == 2500.0
    assert data['asistencia'] == {
        'puntuales': 2, 'tardanzas': 1, 'minutos_tardanza': 20, 'ausencias': 1,
        'fechas_ausencia': ['2026-10-06'], 'ausencias_en_feriado': 0, 'justificadas': 1,
    }
    assert data['feriados']['laborados'] == ['2026-10-12']
    assert data['horas_extra']['registros'] == 2 and data['horas_extra']['horas'] == 3.0
    assert data['montos'] == {
        'salario_base': 600000.0,
        'deduccion_ausencias': 20000.0,   # 1 ausencia injustificada x salario diario
        'recargo_feriado': 20000.0,       # feriado obligatorio laborado: un día adicional (pago doble)
        'recargo_nocturno': 0.0,
        'pago_horas_extra': 15000.0,      # solo las aprobadas del mes
        'total_bruto': 615000.0,
        'rebajo_ccss': 66604.5,           # 10,83 % del bruto (CCSS 2026)
        'rebajo_renta': 0.0,              # bruto menor a ₡918 000: exento
        'total_neto': 548395.5,
    }
    assert data['ccss']['porcentaje'] == 10.83
    assert [(c['clave'], c['porcentaje'], c['monto']) for c in data['ccss']['detalle']] == [
        ('sem', 5.5, 33825.0), ('ivm', 4.33, 26629.5), ('banco_popular', 1.0, 6150.0)]


def test_recargo_nocturno_segun_politica_y_ausencia_en_feriado(planilla):
    client, path = planilla
    data = client.get('/api/calculo-salarial/colaboradores/2?mes=2026-10').json
    assert data['jornada'] == 'NOCTURNA' and data['nocturno']['horas'] == 6.0
    # La ausencia del 12 cae en feriado obligatorio: no se descuenta.
    assert data['asistencia']['ausencias'] == 0 and data['asistencia']['ausencias_en_feriado'] == 1
    assert data['montos']['recargo_nocturno'] == 0.0
    assert enviar(client, '/politica', {'recargo_nocturno': 10, 'motivo': 'Acuerdo de junta directiva'}).status_code == 201
    data = client.get('/api/calculo-salarial/colaboradores/2?mes=2026-10').json
    # El mes de octubre ya cerró: se mantiene la política vigente en ese momento.
    assert data['montos']['recargo_nocturno'] == 0.0
    with sqlite3.connect(path) as con:
        con.execute("UPDATE politica_salarial SET vigente_desde='2026-10-01T00:00:00' WHERE id_politica=2")
    data = client.get('/api/calculo-salarial/colaboradores/2?mes=2026-10').json
    assert data['nocturno']['porcentaje'] == 10.0
    assert data['montos']['recargo_nocturno'] == 2000.0  # 6 h x 3 333,33 x 10 %


def test_equipo_suma_y_advierte_sin_salario(planilla):
    client, _ = planilla
    data = client.get('/api/calculo-salarial/equipo?mes=2026-10').json
    nombres = [i['colaborador']['nombre'] for i in data['items']]
    assert nombres == ['Persona de prueba A', 'Persona de prueba B', 'Persona de prueba C']  # sin inactivos
    sin_salario = data['items'][2]
    assert sin_salario['montos'] is None and sin_salario['dias_pagados'] == 15
    assert any('salario mensual' in a for a in sin_salario['advertencias'])
    assert data['resumen']['sin_salario'] == 1
    assert data['resumen']['total_bruto'] == 615000.0 + 600000.0
    assert data['resumen']['total_neto'] == round(data['resumen']['total_bruto'] - data['resumen']['rebajo_ccss'], 2)


def test_permisos_y_calculo_propio(planilla):
    client, _ = planilla
    como(client, COLABORADOR)
    assert client.get('/api/calculo-salarial/equipo').status_code == 403
    assert client.get('/api/calculo-salarial/colaboradores/1?mes=2026-10').status_code == 403
    assert client.get('/api/calculo-salarial/colaboradores/2?mes=2026-10').status_code == 200
    assert client.get('/api/calculo-salarial/propio?mes=2026-10').json['colaborador']['id'] == 2
    como(client, SIN_VINCULO)
    assert client.get('/api/calculo-salarial/propio').status_code == 409
    como(client, CONSULTA)  # aprobar horas sin acceso a datos sensibles no basta
    assert client.get('/api/calculo-salarial/equipo').status_code == 403


def test_meses_invalidos(planilla):
    client, _ = planilla
    assert client.get('/api/calculo-salarial/equipo?mes=2026-12').status_code == 400
    assert client.get('/api/calculo-salarial/equipo?mes=2026-13').status_code == 400
    assert client.get('/api/calculo-salarial/equipo?mes=octubre').status_code == 400
    actual = client.get('/api/calculo-salarial/equipo').json
    assert actual['mes'] == '2026-11'
    assert any('Mes en curso' in a for a in actual['items'][0]['advertencias'])


# ------------------------------------------------------------- feriados

def test_feriados_registrar_duplicar_y_desactivar(planilla):
    client, _ = planilla
    assert len(client.get('/api/calculo-salarial/feriados?anio=2026').json['items']) == 2
    nuevo = {'fecha': '2026-12-25', 'descripcion': 'Navidad', 'pago_obligatorio': True}
    assert enviar(client, '/feriados', nuevo).status_code == 201
    assert enviar(client, '/feriados', nuevo).status_code == 409
    items = client.get('/api/calculo-salarial/feriados?anio=2026').json['items']
    fid = next(i['id'] for i in items if i['fecha'] == '2026-12-25')
    assert enviar(client, f'/feriados/{fid}', metodo='delete').status_code == 200
    assert enviar(client, f'/feriados/{fid}', metodo='delete').status_code == 409
    # Registrarlo otra vez reactiva el mismo registro.
    assert enviar(client, '/feriados', nuevo | {'descripcion': 'Navidad (reactivado)'}).status_code == 201
    items = client.get('/api/calculo-salarial/feriados?anio=2026').json['items']
    assert [i['descripcion'] for i in items if i['fecha'] == '2026-12-25'] == ['Navidad (reactivado)']


@pytest.mark.parametrize('data', [
    {'fecha': '25/12/2026', 'descripcion': 'Navidad'},
    {'fecha': '2026-02-30', 'descripcion': 'Navidad'},
    {'fecha': '2026-12-25', 'descripcion': 'N'},
    {'fecha': '2026-12-25', 'descripcion': 'Navidad', 'pago_obligatorio': 'sí'},
])
def test_feriados_validan_datos(planilla, data):
    assert enviar(planilla[0], '/feriados', data).status_code == 400


def test_feriados_solo_los_configura_gestion_y_exigen_token(planilla):
    client, _ = planilla
    nuevo = {'fecha': '2026-12-25', 'descripcion': 'Navidad'}
    assert enviar(client, '/feriados', nuevo, token='otro').status_code == 403
    como(client, COLABORADOR)
    assert client.get('/api/calculo-salarial/feriados').status_code == 200
    assert enviar(client, '/feriados', nuevo).status_code == 403
    assert enviar(client, '/feriados/1', metodo='delete').status_code == 403
    assert enviar(client, '/politica', {'recargo_nocturno': 5, 'motivo': 'Intento sin permiso'}).status_code == 403


@pytest.mark.parametrize('data', [
    {'recargo_nocturno': -1, 'motivo': 'Motivo válido de prueba'},
    {'recargo_nocturno': 101, 'motivo': 'Motivo válido de prueba'},
    {'recargo_nocturno': '10', 'motivo': 'Motivo válido de prueba'},
    {'recargo_nocturno': 10, 'motivo': 'corto'},
    {'recargo_nocturno': 0, 'motivo': 'Mismo porcentaje vigente'},
])
def test_politica_valida_datos(planilla, data):
    assert enviar(planilla[0], '/politica', data).status_code in (400, 409)


def test_politica_guarda_historial(planilla):
    client, _ = planilla
    assert enviar(client, '/politica', {'recargo_nocturno': 12.5, 'motivo': 'Acuerdo de junta directiva'}).status_code == 201
    data = client.get('/api/calculo-salarial/politica').json
    assert data['vigente']['recargo_nocturno'] == 12.5
    assert [p['recargo_nocturno'] for p in data['historial']] == [12.5, 0.0]
    como(client, COLABORADOR)
    assert client.get('/api/calculo-salarial/politica').json['historial'] == []


def test_impuesto_sobre_la_renta_2026():
    from Planilla.calculo import impuesto_renta
    assert impuesto_renta(918000) == 0
    assert impuesto_renta(1000000) == 8200            # 10 % de 82 000
    assert impuesto_renta(1500000) == 42900 + 22950   # 10 % del primer tramo + 15 % del exceso

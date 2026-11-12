"""Flujos del módulo de horas extra sobre una base aislada (SQLite en memoria de archivo)."""
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
import sqlite3

import pytest
from flask import Flask, session

from HorasExtra import api, calculo
from roles.service import DomainError

FECHAS = {'fecha', 'hora_inicio', 'hora_fin', 'fecha_registro', 'fecha_resolucion',
          'fecha_ingreso', 'horario_desde', 'fecha_desactivacion'}

ADMIN, COLABORADOR, SIN_ACCESO, CONSULTA = 1, 2, 3, 4
PROPIOS = {'horas.propias.consultar', 'horas.propias.solicitar', 'horas.propias.modificar',
           'horas.propias.eliminar', 'horas.propias.exportar'}
PERMISOS = {
    ADMIN: PROPIOS | {'horas.consultar', 'horas.modificar', 'horas.aprobar', 'horas.desactivar',
                      'horas.reportar', 'personal.sensible'},
    COLABORADOR: PROPIOS,
    SIN_ACCESO: set(),
    CONSULTA: {'horas.consultar'},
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
        params = params or kwargs
        values = {k: v.isoformat() if isinstance(v, (date, datetime)) else v for k, v in params.items()}
        self.raw.execute(sql.replace(' FOR UPDATE', ''), values)

    def fetchall(self):
        names = [column[0].lower() for column in self.description]
        return [tuple(datetime.fromisoformat(v) if v and n in FECHAS else v for n, v in zip(names, row))
                for row in self.raw.fetchall()]


@pytest.fixture
def horas(tmp_path, monkeypatch):
    path = tmp_path / 'horas.sqlite'
    con = sqlite3.connect(path)
    con.executescript('''
        CREATE TABLE usuarios (id_usuario INTEGER PRIMARY KEY, id_colaborador INTEGER, nombre_completo TEXT);
        CREATE TABLE colaboradores (id_colaborador INTEGER PRIMARY KEY, nombre_completo TEXT, identificacion TEXT,
            puesto TEXT, estado TEXT, fecha_ingreso TEXT, horario TEXT, dias_laborales TEXT,
            horario_desde TEXT, salario_mensual REAL);
        CREATE TABLE horas_extra (id_hora_extra INTEGER PRIMARY KEY, id_colaborador INTEGER, fecha TEXT,
            hora_inicio TEXT, hora_fin TEXT, tipo_horario TEXT, cantidad_horas REAL, motivo TEXT,
            estado_permiso TEXT, pago_extra REAL, categoria_motivo TEXT, observaciones TEXT,
            es_feriado INTEGER DEFAULT 0, valor_hora REAL, factor_pago REAL, registrado_por INTEGER,
            fecha_registro TEXT, fecha_resolucion TEXT, resuelto_por INTEGER,
            observacion_resolucion TEXT, notificacion_leida INTEGER DEFAULT 1,
            fecha_desactivacion TEXT, desactivado_por INTEGER);
        CREATE TABLE feriados (id_feriado INTEGER PRIMARY KEY, fecha TEXT UNIQUE, descripcion TEXT,
            pago_obligatorio INTEGER, estado TEXT);
        INSERT INTO feriados VALUES (1, '2026-10-14', 'Feriado de prueba', 1, 'INACTIVO'),
            (2, '2026-10-10', 'Feriado de prueba B', 1, 'ACTIVO');
        INSERT INTO usuarios VALUES (1, 1, 'Cuenta A'), (2, 2, 'Cuenta B'), (3, NULL, 'Cuenta C'), (4, NULL, 'Cuenta D');
        INSERT INTO colaboradores VALUES
            (1, 'Persona de prueba A', '100000001', 'Administración', 'ACTIVO', '2026-01-05',
             '08:00 - 16:00', '0,1,2,3,4', '2026-01-05', 600000),
            (2, 'Persona de prueba B', '100000002', 'Cuido', 'ACTIVO', '2026-01-05',
             '08:00 - 16:00', '0,1,2,3,4', '2026-01-05', NULL);
    ''')
    con.commit()
    con.close()

    @contextmanager
    def db(write=False):
        connection = sqlite3.connect(path)
        try:
            uid = session['id_usuario']
            yield Cursor(connection), {'id_usuario': uid, 'nombre_completo': f'Cuenta {uid}',
                                       'permisos': PERMISOS[uid]}
            if write:
                connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    monkeypatch.setattr(api, 'db', db)
    monkeypatch.setattr(api, 'now', lambda: datetime(2026, 10, 15, 22, 0, 0))
    app = Flask(__name__)
    app.config.update(SECRET_KEY='prueba-aislada', TESTING=True)
    app.register_blueprint(api.bp)
    app.register_error_handler(DomainError, lambda error: ({'error': str(error)}, error.status))
    client = app.test_client()
    como(client, COLABORADOR)
    return client, path


def como(client, uid):
    with client.session_transaction() as state:
        state.update(id_usuario=uid, roles_csrf='token-prueba')


def enviar(client, ruta, data=None, metodo='post'):
    return getattr(client, metodo)('/api/horas-extra' + ruta, json=data,
                                   headers={'X-CSRF-Token': 'token-prueba'})


def registro(**cambios):
    data = {'fecha': '2026-10-14', 'hora_inicio': '16:00', 'hora_fin': '18:00',
            'categoria': 'Cobertura de turno', 'motivo': 'Cobertura por ausencia del turno de la tarde'}
    return data | cambios


def listar(client, **filtros):
    params = {'desde': '2026-10-01', 'hasta': '2026-10-31'} | filtros
    query = '&'.join(f'{k}={v}' for k, v in params.items())
    return client.get('/api/horas-extra/registros?' + query)


# ------------------------------------------------------------------ cálculo

def test_clasificacion_de_jornada():
    dia = date(2026, 10, 14)
    assert calculo.tipo_jornada(*calculo.periodo(dia, *map(_h, ('16:00', '18:00')))) == 'DIURNA'
    assert calculo.tipo_jornada(*calculo.periodo(dia, *map(_h, ('17:00', '21:00')))) == 'MIXTA'
    assert calculo.tipo_jornada(*calculo.periodo(dia, *map(_h, ('22:00', '02:00')))) == 'NOCTURNA'
    assert calculo.tipo_jornada(*calculo.periodo(dia, *map(_h, ('16:00', '23:00')))) == 'NOCTURNA'


def test_valor_hora_y_recargos():
    assert calculo.valor_hora(600000, 'DIURNA') == Decimal('2500.00')
    assert calculo.valor_hora(600000, 'NOCTURNA') == Decimal('3333.33')
    assert calculo.monto(2, Decimal('2500'), False) == Decimal('7500.00')
    assert calculo.monto(2, Decimal('2500'), True) == Decimal('15000.00')
    assert calculo.desglose(Decimal('1'), None, '08:00 - 16:00', False)['monto'] is None


def _h(texto):
    return datetime.strptime(texto, '%H:%M').time()


# --------------------------------------------------------------- registro

def test_registro_propio_calcula_horas_y_tipo(horas):
    client, _ = horas
    response = enviar(client, '/registros', registro(hora_fin='19:30'))
    assert response.status_code == 201
    assert response.json == {'ok': True, 'horas': 3.5, 'tipo': 'MIXTA'}
    items = listar(client, propios=1).json['items']
    assert len(items) == 1 and items[0]['estado'] == 'PENDIENTE'


@pytest.mark.parametrize('cambios,mensaje', [
    ({'fecha': '2026-10-16'}, 'fecha futura'),
    ({'hora_inicio': '15:00'}, 'jornada ordinaria'),
    ({'hora_fin': '16:10'}, 'mínimo'),
    ({'categoria': 'Paseo'}, 'motivo'),
    ({'motivo': 'corto'}, 'Detalle del motivo'),
    ({'fecha': '2026-10-15', 'hora_inicio': '21:00', 'hora_fin': '23:00'}, 'todavía no'),
])
def test_validaciones_de_registro(horas, cambios, mensaje):
    client, _ = horas
    response = enviar(client, '/registros', registro(**cambios))
    assert response.status_code == 400
    assert mensaje in response.json['error']


def test_no_permite_registros_duplicados(horas):
    client, _ = horas
    assert enviar(client, '/registros', registro()).status_code == 201
    response = enviar(client, '/registros', registro(hora_inicio='17:00', hora_fin='19:00'))
    assert response.status_code == 409
    assert 'coincide' in response.json['error']


def test_limite_diario_de_doce_horas(horas):
    client, _ = horas
    assert enviar(client, '/registros', registro(hora_inicio='16:00', hora_fin='19:00')).status_code == 201
    assert enviar(client, '/registros', registro(hora_inicio='19:00', hora_fin='20:00')).status_code == 201
    response = enviar(client, '/registros', registro(hora_inicio='20:00', hora_fin='20:30'))
    assert response.status_code == 400
    assert '12 horas' in response.json['error']


def test_fin_de_semana_no_tiene_jornada_ordinaria(horas):
    client, _ = horas
    response = enviar(client, '/registros', registro(fecha='2026-10-10', hora_inicio='08:00', hora_fin='12:00'))
    assert response.status_code == 201


def test_editar_y_desactivar_pendiente(horas):
    client, _ = horas
    enviar(client, '/registros', registro())
    rid = listar(client, propios=1).json['items'][0]['id']
    assert enviar(client, f'/registros/{rid}', registro(hora_fin='19:00'), 'put').status_code == 200
    assert listar(client, propios=1).json['items'][0]['horas'] == 3.0
    assert enviar(client, f'/registros/{rid}', metodo='delete').status_code == 200
    item = listar(client, propios=1).json['items'][0]
    assert item['estado'] == 'INACTIVO'
    assert item['desactivado_por'] == COLABORADOR
    assert item['fecha_desactivacion'] == '2026-10-15T22:00:00'
    assert listar(client, propios=1, estado='PENDIENTE').json['items'] == []
    assert item['monto'] is None
    assert enviar(client, f'/registros/{rid}', registro(), 'put').status_code == 409
    assert enviar(client, f'/registros/{rid}', metodo='delete').status_code == 409


def test_colaborador_no_modifica_registros_ajenos(horas):
    client, _ = horas
    como(client, ADMIN)
    assert enviar(client, '/registros', registro()).status_code == 201
    rid = listar(client, propios=1).json['items'][0]['id']
    como(client, COLABORADOR)
    assert enviar(client, f'/registros/{rid}', registro(), 'put').status_code == 403
    assert enviar(client, f'/registros/{rid}', metodo='delete').status_code == 403
    assert listar(client, propios=1).json['items'] == []


def test_administracion_desactiva_y_conserva_historial(horas):
    client, path = horas
    rid = _pendiente_del_colaborador(client)
    assert enviar(client, f'/registros/{rid}', metodo='delete').status_code == 200
    con = sqlite3.connect(path)
    try:
        row = con.execute('SELECT estado_permiso, motivo, desactivado_por FROM horas_extra WHERE id_hora_extra=?', (rid,)).fetchone()
        assert row == ('INACTIVO', registro()['motivo'], ADMIN)
    finally:
        con.close()
    inactivos = listar(client, estado='INACTIVO').json
    assert len(inactivos['items']) == 1
    assert inactivos['totales']['pendiente']['horas'] == 0
    assert enviar(client, f'/registros/{rid}/resolver', {'estado': 'APROBADO'}, 'put').status_code == 409
    como(client, COLABORADOR)
    assert listar(client, propios=1).json['items'][0]['estado'] == 'INACTIVO'
    assert client.get(f'/api/horas-extra/registros/{rid}/comprobante').status_code == 409
    assert enviar(client, '/registros', registro()).status_code == 201


def test_restriccion_segun_rol(horas):
    client, _ = horas
    como(client, SIN_ACCESO)
    assert listar(client).status_code == 403
    assert enviar(client, '/registros', registro(id_colaborador=2)).status_code == 403
    como(client, COLABORADOR)
    assert listar(client).status_code == 403


def test_administracion_registra_para_un_colaborador(horas):
    client, _ = horas
    como(client, ADMIN)
    assert enviar(client, '/registros', registro(id_colaborador=2)).status_code == 201
    item = listar(client).json['items'][0]
    assert item['colaborador'] == 'Persona de prueba B'


# ------------------------------------------------------- aprobación y pago

def _pendiente_del_colaborador(client, **cambios):
    como(client, COLABORADOR)
    enviar(client, '/registros', registro(**cambios))
    rid = listar(client, propios=1).json['items'][0]['id']
    como(client, ADMIN)
    return rid


def test_aprobar_requiere_salario_y_calcula_pago(horas):
    client, path = horas
    rid = _pendiente_del_colaborador(client)
    # El feriado se registra en el catálogo después de la solicitud: al aprobar se paga triple.
    with sqlite3.connect(path) as con:
        con.execute("UPDATE feriados SET estado='ACTIVO' WHERE id_feriado=1")
    response = enviar(client, f'/registros/{rid}/resolver', {'estado': 'APROBADO'}, 'put')
    assert response.status_code == 409
    assert enviar(client, '/colaboradores/2/salario', {'salario_mensual': 600000}, 'put').status_code == 200
    response = enviar(client, f'/registros/{rid}/resolver', {'estado': 'APROBADO'}, 'put')
    assert response.status_code == 200
    assert response.json['monto'] == 15000.0  # 2 h x 2 500 x 3 (feriado)
    assert enviar(client, f'/registros/{rid}', metodo='delete').status_code == 409
    assert enviar(client, f'/registros/{rid}', registro(), 'put').status_code == 409
    assert enviar(client, f'/registros/{rid}/resolver', {'estado': 'RECHAZADO', 'observacion': 'Otra vez'}, 'put').status_code == 409
    assert listar(client, tipo='FERIADO').json['items'][0]['id'] == rid


def test_feriado_lo_define_el_catalogo_y_no_el_formulario(horas):
    client, _ = horas
    como(client, COLABORADOR)
    # Marcar "feriado" en el formulario no cambia nada si la fecha no está en el catálogo.
    assert enviar(client, '/registros', registro(es_feriado=True)).status_code == 201
    assert listar(client, propios=1).json['items'][0]['es_feriado'] is False
    assert enviar(client, '/registros', registro(fecha='2026-10-10', hora_inicio='20:00', hora_fin='23:00',
                                                 es_feriado=False)).status_code == 201
    assert listar(client, propios=1, tipo='FERIADO').json['items'][0]['fecha'] == '2026-10-10'


def test_rechazo_exige_observacion_y_notifica(horas):
    client, _ = horas
    rid = _pendiente_del_colaborador(client)
    assert enviar(client, f'/registros/{rid}/resolver', {'estado': 'RECHAZADO'}, 'put').status_code == 400
    assert enviar(client, f'/registros/{rid}/resolver',
                  {'estado': 'RECHAZADO', 'observacion': 'No fue autorizado'}, 'put').status_code == 200
    como(client, COLABORADOR)
    avisos = client.get('/api/horas-extra/notificaciones').json['items']
    assert [a['estado'] for a in avisos] == ['RECHAZADO']
    assert avisos[0]['observacion'] == 'No fue autorizado'
    assert enviar(client, '/notificaciones/leidas', {'ids': [rid]}).status_code == 200
    assert client.get('/api/horas-extra/notificaciones').json['items'] == []


def test_no_resuelve_sus_propias_horas(horas):
    client, _ = horas
    como(client, ADMIN)
    enviar(client, '/registros', registro())
    rid = listar(client, propios=1).json['items'][0]['id']
    response = enviar(client, f'/registros/{rid}/resolver', {'estado': 'APROBADO'}, 'put')
    assert response.status_code == 403


def test_montos_ocultos_sin_permiso(horas):
    client, _ = horas
    _pendiente_del_colaborador(client)
    enviar(client, '/colaboradores/2/salario', {'salario_mensual': 600000}, 'put')
    assert listar(client).json['items'][0]['monto'] == 7500.0  # estimado: 2 h x 2 500 x 1,5
    como(client, CONSULTA)
    data = listar(client).json
    assert data['ve_montos'] is False and data['items'][0]['monto'] is None


def test_comprobante_y_resumen_mensual(horas):
    client, _ = horas
    rid = _pendiente_del_colaborador(client)
    enviar(client, '/colaboradores/2/salario', {'salario_mensual': 600000}, 'put')
    como(client, COLABORADOR)
    assert client.get(f'/api/horas-extra/registros/{rid}/comprobante').status_code == 409
    como(client, ADMIN)
    enviar(client, f'/registros/{rid}/resolver', {'estado': 'APROBADO'}, 'put')
    como(client, COLABORADOR)
    comprobante = client.get(f'/api/horas-extra/registros/{rid}/comprobante').json
    assert comprobante['numero'] == f'HE-{rid:06d}' and comprobante['monto'] == 7500.0
    resumen = client.get('/api/horas-extra/colaboradores/2/resumen?mes=2026-10').json
    assert resumen['totales']['aprobado'] == {'cantidad': 1, 'horas': 2.0, 'monto': 7500.0}
    assert resumen['meses'][-1] == {'mes': '2026-10', 'horas': 2.0, 'monto': 7500.0, 'registros': 1}
    assert client.get('/api/horas-extra/colaboradores/1/resumen').status_code == 403


def test_filtros_del_historial(horas):
    client, _ = horas
    como(client, ADMIN)
    enviar(client, '/registros', registro(id_colaborador=2))
    enviar(client, '/registros', registro(id_colaborador=2, fecha='2026-10-10', hora_inicio='20:00',
                                          hora_fin='23:00'))
    assert len(listar(client, tipo='FERIADO').json['items']) == 1
    assert len(listar(client, tipo='NOCTURNA').json['items']) == 1
    assert len(listar(client, q='prueba%20b').json['items']) == 2
    assert listar(client, q='otra%20persona').json['items'] == []
    assert listar(client, puesto='Cuido').json['totales']['pendiente']['horas'] == 5.0
    assert listar(client, estado='APROBADO').json['items'] == []


def test_disponibilidad_muestra_horario_y_horas_que_quedan(horas):
    client, _ = horas
    como(client, ADMIN)
    assert enviar(client, '/registros', registro(id_colaborador=2, hora_inicio='16:00', hora_fin='18:00')).status_code == 201
    d = client.get('/api/horas-extra/colaboradores/2/disponibilidad?fecha=2026-10-14').json
    assert d['horario'] == '08:00 - 16:00' and d['dias'] == ['Lun', 'Mar', 'Mié', 'Jue', 'Vie']
    assert d['trabaja_ese_dia'] and d['horas_ordinarias'] == 8 and d['horas_extra_registradas'] == 2
    assert d['horas_disponibles'] == 2  # 12 h máximo - 8 de jornada - 2 ya registradas
    sabado = client.get('/api/horas-extra/colaboradores/2/disponibilidad?fecha=2026-10-10').json
    assert not sabado['trabaja_ese_dia'] and sabado['horas_disponibles'] == 12
    assert client.get('/api/horas-extra/colaboradores/2/disponibilidad?fecha=mal').status_code == 400

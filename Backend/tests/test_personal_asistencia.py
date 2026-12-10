"""Flujos de asistencia y permisos sobre una base aislada."""
from contextlib import contextmanager
from datetime import date, datetime
import sqlite3
from types import SimpleNamespace

import pytest
from flask import Flask, session

from Personal import api
from roles.service import DomainError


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
        values = {key: value.isoformat() if isinstance(value, (date, datetime)) else value
                  for key, value in params.items()}
        self.raw.execute(sql.replace(' FOR UPDATE', ''), values)

    def fetchall(self):
        names = [column[0].lower() for column in self.description]
        dates = {'fecha', 'hora_entrada', 'hora_salida', 'horario_desde',
                 'fecha_ingreso', 'fecha_inicio', 'fecha_fin', 'fecha_resolucion', 'vigente_desde'}
        return [tuple(datetime.fromisoformat(value) if value and name in dates else value
                      for name, value in zip(names, row)) for row in self.raw.fetchall()]


@pytest.fixture
def personal(tmp_path, monkeypatch):
    path = tmp_path / 'personal.sqlite'
    con = sqlite3.connect(path)
    con.executescript('''
        CREATE TABLE usuarios (id_usuario INTEGER PRIMARY KEY, id_colaborador INTEGER);
        CREATE TABLE roles (id_rol INTEGER PRIMARY KEY, nombre_rol TEXT, estado TEXT);
        CREATE TABLE usuarios_roles (id_usuario INTEGER, id_rol INTEGER);
        CREATE TABLE vacaciones_politicas (id_politica INTEGER PRIMARY KEY, dias_por_periodo INTEGER,
            vigente_desde TEXT UNIQUE, creado_por INTEGER, motivo TEXT);
        INSERT INTO vacaciones_politicas VALUES (1, 12, '0001-01-01T00:00:00', NULL, 'Política de prueba');
        INSERT INTO roles VALUES (1, 'Administrador', 'ACTIVO'), (2, 'Funcionario', 'ACTIVO');
        INSERT INTO usuarios_roles VALUES (1, 1), (2, 2);
        CREATE TABLE colaboradores (id_colaborador INTEGER PRIMARY KEY, nombre_completo TEXT,
            estado TEXT, fecha_ingreso TEXT, horario TEXT, dias_laborales TEXT, horario_desde TEXT);
        CREATE TABLE asistencia (id_asistencia INTEGER PRIMARY KEY, id_colaborador INTEGER,
            fecha TEXT, hora_entrada TEXT, hora_salida TEXT, estado_asistencia TEXT, observaciones TEXT);
        CREATE UNIQUE INDEX uq_asistencia_dia ON asistencia (id_colaborador, fecha);
        CREATE TABLE permisos_vacaciones (id_permiso INTEGER PRIMARY KEY, id_colaborador INTEGER,
            clase_solicitud TEXT, tipo_permiso TEXT, fecha_inicio TEXT, fecha_fin TEXT,
            motivo TEXT, estado_aprobacion TEXT, dias_solicitados INTEGER,
            fecha_resolucion TEXT, resuelto_por INTEGER, notificacion_leida INTEGER DEFAULT 1);
        CREATE TABLE feriados (id_feriado INTEGER PRIMARY KEY, fecha TEXT UNIQUE, descripcion TEXT,
            pago_obligatorio INTEGER, estado TEXT);
        CREATE TABLE dual (dummy INTEGER);
        INSERT INTO dual VALUES (1);
        INSERT INTO usuarios VALUES (1, 1), (2, 2);
        INSERT INTO colaboradores VALUES
            (1, 'Persona de prueba A', 'ACTIVO', '2026-10-01', '08:00 - 17:00', '0,1,2,3,4', '2026-10-12'),
            (2, 'Persona de prueba B', 'ACTIVO', '2026-10-01', '08:00 - 17:00', '0,1,2,3,4', '2026-10-12');
    ''')
    con.commit()
    con.close()
    permissions = {
        1: {'asistencia.gestionar', 'reportes.asistencia', 'permisos.gestionar', 'usuarios.consultar',
            'asistencia.propia.marcar', 'ausencias.propias.consultar', 'personal.sensible'},
        2: {'asistencia.propia.marcar', 'permisos.propios.solicitar', 'ausencias.propias.consultar'},
    }

    @contextmanager
    def db(write=False):
        connection = sqlite3.connect(path)
        connection.create_function('TRUNC', 1, lambda value: value[:10] if value else None)
        try:
            uid = session['id_usuario']
            yield Cursor(connection), {'id_usuario': uid, 'nombre_completo': f'Persona de prueba {uid}', 'permisos': permissions[uid]}
            if write:
                connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    monkeypatch.setattr(api, 'db', db)
    monkeypatch.setattr(api, 'now', lambda: datetime(2026, 10, 15, 8, 0, 0))
    app = Flask(__name__)
    app.config.update(SECRET_KEY='isolated-test', TESTING=True)
    app.register_blueprint(api.bp)
    app.register_error_handler(DomainError, lambda error: ({'error': str(error)}, error.status))
    client = app.test_client()
    with client.session_transaction() as state:
        state.update(id_usuario=2, roles_csrf='test-token')
    return client, path, permissions


def send(client, path, data, method='post'):
    return getattr(client, method)('/api/personal' + path, json=data,
                                  headers={'X-CSRF-Token': 'test-token'})


def admin(client):
    with client.session_transaction() as state:
        state['id_usuario'] = 1


def leave(client, **changes):
    data = dict(clase_solicitud='PERMISO', tipo_permiso='PERSONAL', fecha_inicio='2026-10-16',
                fecha_fin='2026-10-16', motivo='Cita personal')
    return send(client, '/solicitudes', data | changes)


def test_entry_exit_and_duplicates(personal, monkeypatch):
    client, path, _ = personal
    assert send(client, '/asistencia/marcar', {'accion': 'salida'}).status_code == 409
    assert send(client, '/asistencia/marcar', {'accion': 'entrada'}).status_code == 200
    assert send(client, '/asistencia/marcar', {'accion': 'entrada'}).status_code == 409
    monkeypatch.setattr(api, 'now', lambda: datetime(2026, 10, 15, 17))
    assert send(client, '/asistencia/marcar', {'accion': 'salida'}).status_code == 200
    assert send(client, '/asistencia/marcar', {'accion': 'salida'}).status_code == 409
    with sqlite3.connect(path) as con:
        row = con.execute('SELECT hora_entrada,hora_salida,estado_asistencia FROM asistencia').fetchone()
        assert row == ('2026-10-15T08:00:00', '2026-10-15T17:00:00', 'PUNTUAL')


def test_tardiness_uses_server_clock(personal, monkeypatch):
    client, path, _ = personal
    monkeypatch.setattr(api, 'now', lambda: datetime(2026, 10, 15, 8, 0, 1))
    assert send(client, '/asistencia/marcar', {'accion': 'entrada', 'hora': '07:00'}).status_code == 200
    with sqlite3.connect(path) as con:
        assert con.execute('SELECT estado_asistencia FROM asistencia').fetchone()[0] == 'TARDANZA'


def test_mark_requires_authentication_and_csrf(personal):
    client, _, _ = personal
    assert client.post('/api/personal/asistencia/marcar', json={'accion': 'entrada'}).status_code == 403
    with client.session_transaction() as state:
        state.clear()
    assert send(client, '/asistencia/marcar', {'accion': 'entrada'}).status_code == 401


@pytest.mark.parametrize('changes', [dict(fecha='2026-10-16'), dict(entrada='09:00'),
    dict(salida='07:00'), dict(fecha='2026-10-01'), dict(fecha='2026-10-11')])
def test_manual_attendance_sin_restricciones_de_horario(personal, changes):
    """Administración registra aunque sea otro turno, otro día o una hora posterior."""
    client, path, _ = personal
    admin(client)
    data = dict(id_colaborador=2, fecha='2026-10-15', entrada='08:00') | changes
    assert send(client, '/asistencia', data).status_code == 201
    with sqlite3.connect(path) as con:
        assert con.execute('SELECT COUNT(*) FROM asistencia').fetchone()[0] == 1


def test_manual_attendance_salida_despues_de_medianoche(personal):
    client, path, _ = personal
    admin(client)
    data = dict(id_colaborador=2, fecha='2026-10-14', entrada='14:00', salida='00:00')
    assert send(client, '/asistencia', data).status_code == 201
    with sqlite3.connect(path) as con:
        salida = con.execute('SELECT hora_salida FROM asistencia').fetchone()[0]
    assert str(salida).startswith('2026-10-15')


def test_manual_attendance_requiere_datos_validos(personal):
    client, _, _ = personal
    admin(client)
    assert send(client, '/asistencia', dict(id_colaborador=2, fecha='', entrada='08:00')).status_code == 400
    assert send(client, '/asistencia', dict(id_colaborador=2, fecha='2026-10-14')).status_code == 400


def test_manual_attendance_and_report(personal):
    client, _, _ = personal
    admin(client)
    data = dict(id_colaborador=2, fecha='2026-10-14', entrada='08:15', salida='17:00')
    assert send(client, '/asistencia', data).status_code == 201
    assert send(client, '/asistencia', data).status_code == 409
    report = client.get('/api/personal/asistencia?desde=2026-10-01&hasta=2026-10-15&estado=TARDANZA')
    assert report.status_code == 200
    assert len(report.json['items']) == 1
    assert report.json['resumen']['TARDANZA'] == 1
    empty = client.get('/api/personal/asistencia?desde=2026-10-01&hasta=2026-10-15&estado=PUNTUAL')
    assert empty.json['items'] == []


def test_team_access_denied_and_own_report_is_private(personal):
    client, _, _ = personal
    assert client.get('/api/personal/asistencia/colaboradores').status_code == 403
    assert client.get('/api/personal/solicitudes').status_code == 403
    assert send(client, '/asistencia/cerrar', {}).status_code == 403
    assert send(client, '/asistencia/marcar', {'accion': 'entrada', 'id_colaborador': 1}).status_code == 200
    admin(client)
    assert client.get('/api/personal/asistencia/colaboradores').status_code == 200
    own = client.get('/api/personal/asistencia?propia=1&id_colaborador=2&desde=2026-10-01&hasta=2026-10-15')
    assert own.json['items'] == []


@pytest.mark.parametrize('changes', [dict(fecha_fin='2026-10-14'), dict(motivo=' '),
    dict(fecha_inicio='2026-02-30'), dict(fecha_inicio='2026-09-30')])
def test_invalid_leave(personal, changes):
    assert leave(personal[0], **changes).status_code == 400


def test_overlapping_requests_are_not_duplicated(personal):
    client, path, _ = personal
    assert leave(client).status_code == 201
    assert leave(client).status_code == 409
    with sqlite3.connect(path) as con:
        assert con.execute('SELECT COUNT(*) FROM permisos_vacaciones').fetchone()[0] == 1


def test_permiso_exige_tipo_al_solicitar(personal):
    client, path, _ = personal
    assert leave(client, tipo_permiso=None).status_code == 400
    assert leave(client, tipo_permiso='VACACIONES').status_code == 400
    assert leave(client, tipo_permiso='MEDICO').status_code == 201
    with sqlite3.connect(path) as con:
        assert con.execute('SELECT tipo_permiso FROM permisos_vacaciones').fetchone()[0] == 'MEDICO'


def test_approval_type_notification_and_resolved_lock(personal):
    client, path, _ = personal
    assert leave(client).status_code == 201
    assert send(client, '/solicitudes/1/resolver', {'estado': 'APROBADO', 'tipo_permiso': 'PERSONAL'}, 'put').status_code == 403
    admin(client)
    assert send(client, '/solicitudes/1/resolver', {'estado': 'APROBADO'}, 'put').status_code == 400
    assert send(client, '/solicitudes/1/resolver', {'estado': 'APROBADO', 'tipo_permiso': 'PERSONAL'}, 'put').status_code == 200
    assert send(client, '/solicitudes/1/resolver', {'estado': 'RECHAZADO'}, 'put').status_code == 409
    assert client.get('/api/personal/notificaciones').json['items'] == []
    assert send(client, '/notificaciones/leidas', {'ids': [1]}).status_code == 200
    with client.session_transaction() as state:
        state['id_usuario'] = 2
    assert len(client.get('/api/personal/notificaciones').json['items']) == 1
    assert send(client, '/notificaciones/leidas', {'ids': [1]}).status_code == 200
    assert client.get('/api/personal/notificaciones').json['items'] == []
    with sqlite3.connect(path) as con:
        assert con.execute('SELECT resuelto_por,estado_aprobacion FROM permisos_vacaciones').fetchone() == (1, 'APROBADO')


def test_closure_is_idempotent_and_justifies_approved_leave(personal):
    client, path, _ = personal
    admin(client)
    first = send(client, '/asistencia/cerrar', {})
    assert first.status_code == 200
    assert first.json['registros_nuevos'] == 6
    assert send(client, '/asistencia/cerrar', {}).json['registros_nuevos'] == 0
    with client.session_transaction() as state:
        state['id_usuario'] = 2
    assert leave(client, fecha_inicio='2026-10-14', fecha_fin='2026-10-14').status_code == 201
    admin(client)
    assert send(client, '/solicitudes/1/resolver', {'estado': 'APROBADO', 'tipo_permiso': 'MEDICO'}, 'put').status_code == 200
    with sqlite3.connect(path) as con:
        assert con.execute("SELECT estado_asistencia FROM asistencia WHERE id_colaborador=2 AND fecha='2026-10-14'").fetchone()[0] == 'JUSTIFICADA'
    assert send(client, '/asistencia/cerrar', {}).json['registros_nuevos'] == 0


def test_rejection_needs_no_type_and_keeps_absence(personal):
    client, path, _ = personal
    assert leave(client, fecha_inicio='2026-10-14', fecha_fin='2026-10-14').status_code == 201
    admin(client)
    assert send(client, '/solicitudes/1/resolver', {'estado': 'RECHAZADO'}, 'put').status_code == 200
    assert send(client, '/asistencia/cerrar', {}).status_code == 200
    with sqlite3.connect(path) as con:
        assert con.execute("SELECT estado_asistencia FROM asistencia WHERE id_colaborador=2 AND fecha='2026-10-14'").fetchone()[0] == 'AUSENCIA'


def test_closure_skips_mandatory_holidays(personal):
    client, path, _ = personal
    with sqlite3.connect(path) as con:
        con.execute("INSERT INTO feriados VALUES (1, '2026-10-13', 'Feriado de prueba', 1, 'ACTIVO')")
        con.execute("INSERT INTO feriados VALUES (2, '2026-10-14', 'Feriado no obligatorio', 0, 'ACTIVO')")
    admin(client)
    # Del 12 al 14 de octubre son 3 días laborales por persona; el 13 es feriado de pago obligatorio.
    assert send(client, '/asistencia/cerrar', {}).json['registros_nuevos'] == 4
    with sqlite3.connect(path) as con:
        assert con.execute("SELECT COUNT(*) FROM asistencia WHERE fecha='2026-10-13'").fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM asistencia WHERE fecha='2026-10-14'").fetchone()[0] == 2


def test_my_day_and_team_today(personal, monkeypatch):
    client, path, _ = personal
    day = client.get('/api/personal/asistencia/mi-dia').json
    assert day['estado'] == 'SIN_MARCAR' and day['horario'] == '08:00 - 17:00' and day['labora_hoy']
    assert send(client, '/asistencia/marcar', {'accion': 'entrada'}).status_code == 200
    day = client.get('/api/personal/asistencia/mi-dia').json
    assert day['estado'] == 'PUNTUAL' and day['entrada'] == '2026-10-15T08:00:00' and day['salida'] is None
    assert client.get('/api/personal/asistencia/hoy').status_code == 403
    admin(client)
    team = client.get('/api/personal/asistencia/hoy').json
    assert {i['nombre']: i['estado'] for i in team['items']} == {
        'Persona de prueba A': 'SIN_MARCAR', 'Persona de prueba B': 'PUNTUAL'}
    assert team['resumen']['PUNTUAL'] == 1 and team['resumen']['SIN_MARCAR'] == 1
    with sqlite3.connect(path) as con:
        con.execute("INSERT INTO feriados VALUES (1, '2026-10-15', 'Feriado de prueba', 1, 'ACTIVO')")
    team = client.get('/api/personal/asistencia/hoy').json
    assert team['items'][0]['estado'] == 'FERIADO' and team['items'][0]['feriado'] == 'Feriado de prueba'
    with sqlite3.connect(path) as con:
        con.execute("UPDATE feriados SET estado='INACTIVO'")
    monkeypatch.setattr(api, 'now', lambda: datetime(2026, 10, 15, 7, 30))
    assert client.get('/api/personal/asistencia/hoy').json['items'][0]['estado'] == 'POR_LLEGAR'
    monkeypatch.setattr(api, 'now', lambda: datetime(2026, 10, 17, 9))  # sábado
    assert client.get('/api/personal/asistencia/hoy').json['items'][0]['estado'] == 'LIBRE'


def test_corregir_o_justificar_asistencia(personal, monkeypatch):
    client, path, _ = personal
    with sqlite3.connect(path) as con:
        con.execute("INSERT INTO asistencia VALUES (7, 1, '2026-10-14T00:00:00', NULL, NULL, 'AUSENCIA', NULL)")
    monkeypatch.setattr(api, 'service', lambda: type('S', (), {'audit': lambda *a: None})())
    admin(client)
    # Sin motivo no se corrige.
    assert send(client, '/asistencia/7', {'entrada': '08:20'}, 'put').status_code == 400
    r = send(client, '/asistencia/7', {'entrada': '08:20', 'salida': '17:00',
                                      'observacion': 'Olvidó marcar; lo confirmó la jefatura.'}, 'put')
    assert r.status_code == 200 and r.json['estado'] == 'TARDANZA'
    r = send(client, '/asistencia/7', {'justificar': True, 'observacion': 'Cita médica con comprobante.'}, 'put')
    assert r.status_code == 200 and r.json['estado'] == 'JUSTIFICADA'
    with sqlite3.connect(path) as con:
        assert con.execute('SELECT estado_asistencia, observaciones FROM asistencia WHERE id_asistencia=7').fetchone() \
            == ('JUSTIFICADA', 'Cita médica con comprobante.')
        # Justificar conserva las horas marcadas.
        entrada, salida = con.execute('SELECT hora_entrada, hora_salida FROM asistencia WHERE id_asistencia=7').fetchone()
        assert entrada and salida
    # Marcó pero no vino: Administración lo pasa a Ausencia (las horas quedan como evidencia).
    r = send(client, '/asistencia/7', {'estado': 'AUSENCIA', 'observacion': 'Marcó pero no se presentó.'}, 'put')
    assert r.status_code == 200 and r.json['estado'] == 'AUSENCIA'
    assert send(client, '/asistencia/7', {'estado': 'INVENTADO', 'observacion': 'Estado que no existe'}, 'put').status_code == 400
    r = send(client, '/asistencia/7', {'estado': 'PUNTUAL', 'observacion': 'Llegó a tiempo, el reloj falló.'}, 'put')
    assert r.status_code == 200
    with sqlite3.connect(path) as con:
        assert con.execute('SELECT estado_asistencia FROM asistencia WHERE id_asistencia=7').fetchone()[0] == 'PUNTUAL'
    # El motivo se puede eliminar sin cambiar el estado del día.
    assert send(client, '/asistencia/7/motivo', {}, 'delete').status_code == 200
    assert send(client, '/asistencia/7/motivo', {}, 'delete').status_code == 409  # ya no tiene
    with sqlite3.connect(path) as con:
        assert con.execute('SELECT estado_asistencia, observaciones FROM asistencia WHERE id_asistencia=7').fetchone() == ('PUNTUAL', None)
    with client.session_transaction() as state:
        state['id_usuario'] = 2  # sin permiso de gestionar asistencia
    assert send(client, '/asistencia/7/motivo', {}, 'delete').status_code == 403
    assert send(client, '/asistencia/7', {'justificar': True, 'observacion': 'Intento sin permiso'}, 'put').status_code == 403


def test_registrar_dia_justificado_sin_hora(personal):
    client, path, _ = personal
    admin(client)
    sin_motivo = dict(id_colaborador=2, fecha='2026-10-15', justificar=True)
    assert send(client, '/asistencia', sin_motivo).status_code == 400
    r = send(client, '/asistencia', dict(sin_motivo, observacion='Incapacidad de la CCSS por dos días.'))
    assert r.status_code == 201 and r.json['estado'] == 'JUSTIFICADA'
    with sqlite3.connect(path) as con:
        assert con.execute('SELECT hora_entrada, estado_asistencia, observaciones FROM asistencia').fetchone() == \
            (None, 'JUSTIFICADA', 'Incapacidad de la CCSS por dos días.')


def test_reactivar_no_genera_ausencias_del_tiempo_inactivo(personal, monkeypatch):
    client, path, permissions = personal
    permissions[1].add('personal.desactivar')
    admin(client)
    assert send(client, '/colaboradores/2/estado', {'estado': 'INACTIVO'}, 'put').status_code == 200
    monkeypatch.setattr(api, 'now', lambda: datetime(2026, 10, 29, 8))
    assert send(client, '/colaboradores/2/estado', {'estado': 'ACTIVO'}, 'put').status_code == 200
    monkeypatch.setattr(api, 'now', lambda: datetime(2026, 10, 30, 8))
    assert send(client, '/asistencia/cerrar', {}).status_code == 200
    with sqlite3.connect(path) as con:
        dias = [f[0][:10] for f in con.execute('SELECT fecha FROM asistencia WHERE id_colaborador=2 ORDER BY fecha')]
    assert dias == ['2026-10-12', '2026-10-13', '2026-10-14', '2026-10-29']


def test_cierre_sigue_aunque_una_ficha_no_tenga_fecha_de_ingreso(personal):
    client, path, _ = personal
    admin(client)
    with sqlite3.connect(path) as con:
        con.execute('UPDATE colaboradores SET fecha_ingreso=NULL WHERE id_colaborador=1')
    assert send(client, '/asistencia/cerrar', {}).json['registros_nuevos'] == 3


def test_corregir_horas_de_un_dia_fuera_de_horario(personal, monkeypatch):
    client, path, _ = personal
    monkeypatch.setattr(api, 'service', lambda: SimpleNamespace(audit=lambda *a, **k: None))
    admin(client)
    domingo = dict(id_colaborador=2, fecha='2026-10-11', entrada='20:00', salida='02:00')
    assert send(client, '/asistencia', domingo).status_code == 201
    cambio = dict(entrada='20:00', salida='03:00', observacion='Hora corregida')
    assert send(client, '/asistencia/1', cambio, 'put').status_code == 200
    with sqlite3.connect(path) as con:
        assert con.execute('SELECT hora_salida FROM asistencia').fetchone()[0].startswith('2026-10-12T03:00')


def test_solicitud_de_inactivo_se_puede_rechazar_pero_no_aprobar(personal):
    client, path, _ = personal
    assert leave(client).status_code == 201
    with sqlite3.connect(path) as con:
        con.execute("UPDATE colaboradores SET estado='INACTIVO' WHERE id_colaborador=2")
    admin(client)
    datos = {'tipo_permiso': 'PERSONAL'}
    assert send(client, '/solicitudes/1/resolver', datos | {'estado': 'APROBADO'}, 'put').status_code == 409
    assert send(client, '/solicitudes/1/resolver', datos | {'estado': 'RECHAZADO'}, 'put').status_code == 200


def test_cuenta_sin_ficha_no_tiene_notificaciones_ni_error(personal):
    client, path, _ = personal
    with sqlite3.connect(path) as con:
        con.execute('UPDATE usuarios SET id_colaborador=NULL WHERE id_usuario=2')
    r = client.get('/api/personal/notificaciones')
    assert r.status_code == 200 and r.json['items'] == []


def test_token_con_tildes_se_rechaza_sin_error_interno(personal):
    client, _, _ = personal
    r = client.post('/api/personal/asistencia/marcar', json={}, headers={'X-CSRF-Token': 'áé'})
    assert r.status_code == 403


def test_turno_de_noche_marca_entrada_y_salida_en_el_mismo_dia(personal, monkeypatch):
    client, path, permisos = personal
    permisos[1].add('personal.horarios')
    admin(client)
    dias = [0, 1, 2, 3, 4, 5, 6]
    assert send(client, '/colaboradores/2/horario', dict(entrada='22:00', salida='22:00', dias=dias), 'put').status_code == 400
    monkeypatch.setattr(api, 'now', lambda: datetime(2026, 10, 12, 12))
    assert send(client, '/colaboradores/2/horario', dict(entrada='22:00', salida='06:00', dias=dias), 'put').status_code == 200
    with sqlite3.connect(path) as con:
        con.execute('DELETE FROM asistencia')
    with client.session_transaction() as s:
        s['id_usuario'] = 2
    monkeypatch.setattr(api, 'now', lambda: datetime(2026, 10, 12, 21, 55))
    assert send(client, '/asistencia/marcar', {'accion': 'entrada'}).status_code == 200
    monkeypatch.setattr(api, 'now', lambda: datetime(2026, 10, 13, 6, 5))
    assert client.get('/api/personal/asistencia/mi-dia').json['entrada'].startswith('2026-10-12T21:55')
    assert send(client, '/asistencia/marcar', {'accion': 'salida'}).status_code == 200
    with sqlite3.connect(path) as con:
        filas = con.execute('SELECT fecha, hora_salida, estado_asistencia FROM asistencia').fetchall()
    assert len(filas) == 1 and filas[0][0].startswith('2026-10-12')
    assert filas[0][1].startswith('2026-10-13T06:05') and filas[0][2] == 'PUNTUAL'
    # La noche siguiente llega a las 00:30: pertenece al turno del 13 y es tardanza.
    monkeypatch.setattr(api, 'now', lambda: datetime(2026, 10, 14, 0, 30))
    assert send(client, '/asistencia/marcar', {'accion': 'entrada'}).status_code == 200
    with sqlite3.connect(path) as con:
        ultima = con.execute('SELECT fecha, estado_asistencia FROM asistencia ORDER BY id_asistencia DESC').fetchone()
    assert ultima[0].startswith('2026-10-13') and ultima[1] == 'TARDANZA'

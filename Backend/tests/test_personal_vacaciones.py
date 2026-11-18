"""Permisos y vacaciones con datos exclusivos de prueba."""
import sqlite3
from datetime import datetime, timedelta
from types import SimpleNamespace

import oracledb
import pytest

from Personal import api
from test_personal_asistencia import personal, admin, leave, send


@pytest.fixture
def vacaciones(personal):
    client, path, permissions = personal
    permissions[1].add('vacaciones.gestionar')
    permissions[2].add('vacaciones.propias.solicitar')
    with sqlite3.connect(path) as con:
        con.execute("UPDATE colaboradores SET fecha_ingreso='2025-10-15' WHERE id_colaborador=2")
        con.execute('UPDATE vacaciones_politicas SET dias_por_periodo=15')
    return client, path, permissions


def solicitud(**changes):
    return dict(clase_solicitud='VACACIONES', fecha_inicio='2026-10-19',
                fecha_fin='2026-10-23', motivo='Descanso solicitado') | changes


def saldo(client):
    return client.get('/api/personal/vacaciones/saldo')


def preview(client, **changes):
    return send(client, '/solicitudes/previsualizar', solicitud(**changes))


def test_previsualizacion_no_guarda_ni_reserva(vacaciones):
    client, path, _ = vacaciones
    response = preview(client)
    assert response.status_code == 200
    assert response.json == dict(clase_solicitud='VACACIONES', dias_solicitados=5,
                                 disponibles=12, disponibles_despues=7)
    with sqlite3.connect(path) as con:
        assert con.execute('SELECT COUNT(*) FROM permisos_vacaciones').fetchone()[0] == 0
    assert saldo(client).json == dict(acumulados=12, utilizados=0, reservados=0, disponibles=12, meses_trabajados=12)


def test_solicitar_reserva_aprobar_no_descuenta_dos_veces(vacaciones):
    client, _, _ = vacaciones
    assert send(client, '/solicitudes', solicitud()).status_code == 201
    assert saldo(client).json == dict(acumulados=12, utilizados=0, reservados=5, disponibles=7, meses_trabajados=12)
    admin(client)
    assert send(client, '/solicitudes/1/resolver', {'estado': 'APROBADO'}, 'put').status_code == 200
    response = client.get('/api/personal/vacaciones/saldo?id_colaborador=2')
    assert response.json == dict(acumulados=12, utilizados=5, reservados=0, disponibles=7, meses_trabajados=12)
    assert send(client, '/solicitudes/1/resolver', {'estado': 'RECHAZADO'}, 'put').status_code == 409


def test_rechazar_libera_reserva_y_notifica(vacaciones):
    client, _, _ = vacaciones
    send(client, '/solicitudes', solicitud())
    admin(client)
    assert send(client, '/solicitudes/1/resolver', {'estado': 'RECHAZADO'}, 'put').status_code == 200
    with client.session_transaction() as state:
        state['id_usuario'] = 2
    assert saldo(client).json['disponibles'] == 12
    assert saldo(client).json['reservados'] == 0
    notices = client.get('/api/personal/notificaciones').json['items']
    assert notices[0]['estado_aprobacion'] == 'RECHAZADO'
    assert notices[0]['clase_solicitud'] == 'VACACIONES'
    assert len(client.get('/api/personal/solicitudes?propias=1').json['items']) == 1
    assert send(client, '/solicitudes', solicitud()).status_code == 201


@pytest.mark.parametrize('start,end,days', [
    ('2026-10-16', '2026-10-19', 2),
    ('2026-10-19', '2026-10-19', 1),
    ('2026-10-19', '2026-10-30', 10),
])
def test_cuenta_dias_segun_horario(vacaciones, start, end, days):
    response = preview(vacaciones[0], fecha_inicio=start, fecha_fin=end)
    assert response.status_code == 200
    assert response.json['dias_solicitados'] == days


def test_horario_distinto_de_lunes_a_viernes(vacaciones):
    client, path, _ = vacaciones
    with sqlite3.connect(path) as con:
        con.execute("UPDATE colaboradores SET dias_laborales='1,3,5' WHERE id_colaborador=2")
    assert preview(client, fecha_inicio='2026-10-19', fecha_fin='2026-10-25').json['dias_solicitados'] == 3


@pytest.mark.parametrize('days', ['', '7', 'a,b'])
def test_horario_invalido_no_genera_solicitudes(vacaciones, days):
    client, path, _ = vacaciones
    with sqlite3.connect(path) as con:
        con.execute('UPDATE colaboradores SET dias_laborales=? WHERE id_colaborador=2', (days,))
    assert preview(client).status_code == 409
    assert send(client, '/solicitudes', solicitud()).status_code == 409


def test_no_acepta_vacaciones_sin_dias_laborales(vacaciones):
    assert preview(vacaciones[0], fecha_inicio='2026-10-17', fecha_fin='2026-10-18').status_code == 400


def test_saldo_insuficiente_y_solapamiento_entre_clases(vacaciones):
    client, path, _ = vacaciones
    assert preview(client, fecha_fin='2026-11-20').status_code == 400
    assert leave(client, fecha_inicio='2026-10-20', fecha_fin='2026-10-20').status_code == 201
    assert preview(client).status_code == 409
    assert send(client, '/solicitudes', solicitud()).status_code == 409
    with sqlite3.connect(path) as con:
        assert con.execute('SELECT COUNT(*) FROM permisos_vacaciones').fetchone()[0] == 1


def test_aprobacion_revalida_saldo(vacaciones):
    client, path, _ = vacaciones
    assert send(client, '/solicitudes', solicitud()).status_code == 201
    with sqlite3.connect(path) as con:
        con.execute("INSERT INTO permisos_vacaciones (id_colaborador,clase_solicitud,dias_solicitados,estado_aprobacion) VALUES (2,'VACACIONES',14,'APROBADO')")
    admin(client)
    assert send(client, '/solicitudes/1/resolver', {'estado': 'APROBADO'}, 'put').status_code == 409
    items = client.get('/api/personal/solicitudes').json['items']
    assert next(item for item in items if item['id_permiso'] == 1)['estado_aprobacion'] == 'PENDIENTE'


@pytest.mark.parametrize('days', [None, '', '12', 0, -1, 11, 12.5, True, 366])
def test_politica_invalida_no_cambia_configuracion(vacaciones, days):
    client, path, _ = vacaciones
    admin(client)
    response = send(client, '/vacaciones/politica', dict(dias_por_periodo=days, motivo='Cambio de prueba', version=1), 'put')
    assert response.status_code == 400
    with sqlite3.connect(path) as con:
        assert con.execute('SELECT COUNT(*) FROM vacaciones_politicas').fetchone()[0] == 1


def test_variables_anteriores_no_sustituyen_politica_oracle(vacaciones, monkeypatch):
    client, path, _ = vacaciones
    monkeypatch.setenv('VACACIONES_DIAS_POR_MES', '999')
    assert saldo(client).json['acumulados'] == 12


def test_privacidad_y_permisos_por_operacion(vacaciones):
    client, _, permissions = vacaciones
    assert client.get('/api/personal/vacaciones/saldo?id_colaborador=1').status_code == 403
    assert send(client, '/solicitudes', solicitud(id_colaborador=1)).status_code == 201
    assert client.get('/api/personal/solicitudes?propias=1&id_colaborador=1').json['items'][0]['id_colaborador'] == 2
    admin(client)
    permissions[1].remove('vacaciones.gestionar')
    assert client.get('/api/personal/solicitudes').json['items'] == []
    assert send(client, '/solicitudes/1/resolver', {'estado': 'APROBADO'}, 'put').status_code == 403
    with client.session_transaction() as state:
        state['id_usuario'] = 2
    permissions[2].remove('vacaciones.propias.solicitar')
    assert preview(client).status_code == 403


def test_previsualizacion_exige_sesion_csrf_y_fechas(vacaciones):
    client, _, _ = vacaciones
    assert preview(client, fecha_fin='2026-10-18').status_code == 400
    assert preview(client, fecha_inicio='2025-10-14').status_code == 400
    assert client.post('/api/personal/solicitudes/previsualizar', json=solicitud()).status_code == 403
    with client.session_transaction() as state:
        state.clear()
    assert preview(client).status_code == 401


def test_previsualizar_permiso_no_requiere_politica_de_vacaciones(personal, monkeypatch):
    client, _, _ = personal
    monkeypatch.setenv('VACACIONES_DIAS_POR_MES', '')
    response = preview(client, clase_solicitud='PERMISO')
    assert response.status_code == 200
    assert response.json['dias_solicitados'] == 5
    assert response.json['disponibles'] is None


def test_politica_solo_administrador_incluso_con_permiso_de_gestion(vacaciones):
    client, path, permissions = vacaciones
    permissions[2].add('vacaciones.gestionar')
    assert client.get('/api/personal/vacaciones/politica').status_code == 403
    assert send(client, '/vacaciones/politica', dict(dias_por_periodo=20, motivo='Intento sin rol', version=1), 'put').status_code == 403
    admin(client)
    assert client.get('/api/personal/vacaciones/politica').status_code == 200
    with sqlite3.connect(path) as con:
        con.execute("UPDATE roles SET estado='INACTIVO' WHERE id_rol=1")
    assert client.get('/api/personal/vacaciones/politica').status_code == 403


def test_guardar_politica_con_auditoria_y_control_de_version(vacaciones):
    client, path, _ = vacaciones
    admin(client)
    data = dict(dias_por_periodo=20, motivo='Mejora institucional de prueba', version=1)
    assert send(client, '/vacaciones/politica', data | {'motivo': ' '}, 'put').status_code == 400
    assert client.put('/api/personal/vacaciones/politica', json=data).status_code == 403
    assert send(client, '/vacaciones/politica', data, 'put').status_code == 200
    policy = client.get('/api/personal/vacaciones/politica').json
    assert policy['politica']['dias_por_periodo'] == 20
    assert policy['politica']['creado_por'] == 1
    assert policy['politica']['motivo'] == data['motivo']
    assert len(policy['historial']) == 2
    assert send(client, '/vacaciones/politica', data, 'put').status_code == 409
    assert send(client, '/vacaciones/politica', data | {'version': 2}, 'put').json['sin_cambios'] is True
    with sqlite3.connect(path) as con:
        assert con.execute('SELECT COUNT(*) FROM vacaciones_politicas').fetchone()[0] == 2


def test_politica_nueva_no_recalcula_periodos_acumulados(vacaciones, monkeypatch):
    client, path, _ = vacaciones
    # Código de Trabajo: 1 día por mes trabajado y no se acumulan más de 12 (art. 153 y 159).
    assert saldo(client).json['acumulados'] == 12
    monkeypatch.setattr(api, 'now', lambda: datetime(2025, 10, 15) + timedelta(weeks=100))
    assert saldo(client).json['acumulados'] == 12


@pytest.mark.parametrize('weeks,expected', [(3, 0), (5, 1), (49, 11), (100, 12)])
def test_minimo_inicial_y_limite_de_cincuenta_semanas(personal, monkeypatch, weeks, expected):
    client, path, _ = personal
    with sqlite3.connect(path) as con:
        con.execute("UPDATE colaboradores SET fecha_ingreso='2025-01-01' WHERE id_colaborador=2")
    monkeypatch.setattr(api, 'now', lambda: datetime(2025, 1, 1) + timedelta(weeks=weeks))
    assert saldo(client).json['acumulados'] == expected


def test_mantiene_dos_semanas_para_horario_de_siete_dias(personal, monkeypatch):
    client, path, _ = personal
    with sqlite3.connect(path) as con:
        con.execute("UPDATE colaboradores SET fecha_ingreso='2025-01-01',dias_laborales='0,1,2,3,4,5,6' WHERE id_colaborador=2")
    monkeypatch.setattr(api, 'now', lambda: datetime(2025, 1, 1) + timedelta(weeks=50))
    assert saldo(client).json['acumulados'] == 11


def test_politica_ausente_no_inventa_saldo(personal):
    client, path, _ = personal
    with sqlite3.connect(path) as con:
        con.execute('DELETE FROM vacaciones_politicas')
    assert saldo(client).status_code == 200  # el saldo sale de la ley, no de una política editable


@pytest.mark.parametrize('code', [904, 942])
def test_politica_sin_preparar_indica_como_corregir(personal, monkeypatch, code):
    client, _, _ = personal

    def falta_estructura(*args, **kwargs):
        raise oracledb.DatabaseError(SimpleNamespace(code=code))

    monkeypatch.setattr(api.vacaciones, 'rows', falta_estructura)
    response = saldo(client)
    assert response.status_code == 503
    assert 'Oracle' in response.json['error']


def test_saldo_distingue_cero_dias_de_horario_faltante(personal):
    client, path, _ = personal
    response = saldo(client)
    assert response.status_code == 200
    assert response.json['disponibles'] == 0
    with sqlite3.connect(path) as con:
        con.execute("UPDATE colaboradores SET dias_laborales=NULL, horario=NULL WHERE id_colaborador=2")
    response = saldo(client)
    assert response.status_code == 409
    assert 'horario laboral válido' in response.json['error']


def test_administracion_registra_permiso_aprobado_o_pendiente(vacaciones):
    client, path, permissions = vacaciones
    permissions[1].add('permisos.gestionar')
    admin(client)
    datos = dict(id_colaborador=2, clase_solicitud='PERMISO', tipo_permiso='MEDICO',
                 fecha_inicio='2026-10-20', fecha_fin='2026-10-20', motivo='Cita médica en la CCSS')
    r = send(client, '/solicitudes/equipo', datos)
    assert r.status_code == 201 and r.json['estado'] == 'APROBADO'
    r = send(client, '/solicitudes/equipo', datos | dict(clase_solicitud='VACACIONES', fecha_inicio='2026-10-26',
                                                          fecha_fin='2026-10-27', estado='PENDIENTE'))
    assert r.status_code == 201 and r.json['dias_solicitados'] == 2
    with sqlite3.connect(path) as con:
        estados = con.execute('SELECT clase_solicitud, estado_aprobacion, resuelto_por FROM permisos_vacaciones ORDER BY id_permiso').fetchall()
    assert estados == [('PERMISO', 'APROBADO', 1), ('VACACIONES', 'PENDIENTE', None)]
    # Choca con el permiso ya aprobado
    assert send(client, '/solicitudes/equipo', datos).status_code == 409
    # Sin permiso de gestión no se puede
    with client.session_transaction() as state:
        state['id_usuario'] = 2
    assert send(client, '/solicitudes/equipo', datos | dict(fecha_inicio='2026-10-28', fecha_fin='2026-10-28')).status_code == 403

"""Reporte de asistencia y descargas en Excel de Reportes y estadísticas."""
from contextlib import contextmanager
from datetime import date
from io import BytesIO
import sqlite3
import zipfile

import pytest
from flask import Flask

from Reportes import api
from roles.service import DomainError


class Cursor:
    def __init__(self, con):
        self.raw = con.cursor()

    def execute(self, sql, **params):
        params = {k: v.isoformat() if isinstance(v, date) else v for k, v in params.items()}
        self.raw.execute(sql, params)

    @property
    def description(self):
        return self.raw.description

    def fetchall(self):
        return self.raw.fetchall()


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    ruta = tmp_path / 'reportes.sqlite'
    con = sqlite3.connect(ruta)
    con.executescript('''
        CREATE TABLE colaboradores (id_colaborador INTEGER PRIMARY KEY, nombre_completo TEXT, puesto TEXT);
        INSERT INTO colaboradores VALUES (1, 'Berta Solís', 'Cuidadora'), (2, 'Álvaro Mora', 'Cocinero');
        CREATE TABLE asistencia (id_colaborador INTEGER, fecha TEXT, hora_entrada TEXT, hora_salida TEXT,
            estado_asistencia TEXT, observaciones TEXT);
        INSERT INTO asistencia VALUES
            (1, '2026-11-02', '2026-11-02 06:58:00', '2026-11-02 15:01:00', 'PUNTUAL', NULL),
            (1, '2026-11-03', '2026-11-03 07:20:00', '2026-11-03 15:00:00', 'TARDANZA', NULL),
            (2, '2026-11-02', NULL, NULL, 'AUSENCIA', NULL),
            (2, '2026-11-03', NULL, NULL, 'JUSTIFICADA', 'Cita médica'),
            (2, '2026-10-30', '2026-10-30 07:00:00', NULL, 'PUNTUAL', NULL);
        CREATE TABLE horas_extra (id_colaborador INTEGER, fecha TEXT, hora_inicio TEXT, hora_fin TEXT, cantidad_horas REAL,
            tipo_horario TEXT, es_feriado INTEGER, categoria_motivo TEXT, pago_extra REAL, estado_permiso TEXT);
        INSERT INTO horas_extra VALUES (1, '2026-11-05', '15:00', '17:00', 2, 'DIURNA', 0, 'Cobertura de turno', 5000, 'APROBADO'),
            (2, '2026-11-06', '15:00', '16:00', 1, 'DIURNA', 0, 'Emergencia', 2500, 'PENDIENTE');
        CREATE TABLE fm_donaciones (id_donacion INTEGER PRIMARY KEY, fecha TEXT, donante TEXT, tipo TEXT, monto REAL,
            metodo TEXT, descripcion TEXT, estado TEXT);
        INSERT INTO fm_donaciones (fecha, donante, tipo, monto, metodo, descripcion, estado) VALUES
            ('2026-11-02', 'Ana', 'MONETARIA', 25000, 'SINPE Móvil', NULL, 'ACTIVA');
        CREATE TABLE adultos_mayores (nombre_completo TEXT, identificacion TEXT, fecha_nacimiento TEXT, edad INTEGER,
            genero TEXT, estado_civil TEXT, tipo_sangre TEXT, telefono TEXT, estado TEXT, habitacion TEXT);
        INSERT INTO adultos_mayores VALUES ('Rosa Vargas', '1-0101-0101', '1940-05-01', 86, 'F', 'Viuda', 'O+', NULL, 'ACTIVO', 'A1');
    ''')
    con.commit()
    con.close()
    permisos = set()

    @contextmanager
    def db():
        conexion = sqlite3.connect(ruta)
        try:
            yield Cursor(conexion), {'id_usuario': 1, 'permisos': permisos}
        finally:
            conexion.close()

    def filas(cur, sql, **params):
        cur.execute(sql, **params)
        nombres = [d[0].lower() for d in cur.description]
        return [dict(zip(nombres, f)) for f in cur.fetchall()]

    monkeypatch.setattr(api, 'db', db)
    monkeypatch.setattr(api, 'actor_id', lambda: 1)
    monkeypatch.setattr(api, 'rows', filas)
    monkeypatch.setattr(api, 'hoy', lambda: date(2026, 11, 11))
    app = Flask(__name__)
    app.register_blueprint(api.bp)
    app.register_error_handler(DomainError, lambda e: ({'error': str(e)}, e.status))
    return app.test_client(), permisos


def hoja(respuesta, numero=1):
    with zipfile.ZipFile(BytesIO(respuesta.data)) as libro:
        return libro.read(f'xl/worksheets/sheet{numero}.xml').decode('utf-8')


def test_reporte_de_asistencia_por_colaborador(cliente):
    client, permisos = cliente
    assert client.get('/api/reportes/asistencia?mes=2026-11').status_code == 403
    permisos |= {'reportes.asistencia', 'personal.sensible'}
    d = client.get('/api/reportes/asistencia?mes=2026-11').json
    assert d['totales'] == {'puntual': 1, 'tardanza': 1, 'ausencia': 1, 'justificada': 1}
    alvaro, berta = d['items']
    assert (alvaro['colaborador'], alvaro['dias'], alvaro['ausencia'], alvaro['justificada']) == ('Álvaro Mora', 2, 1, 1)
    assert (berta['puntual'], berta['tardanza']) == (1, 1)
    assert [x['entrada'] for x in d['detalle'] if x['estado'] == 'Tardanza'] == ['07:20']
    assert [x['observaciones'] for x in d['detalle'] if x['estado'] == 'Justificada'] == ['Cita médica']


def test_motivos_de_asistencia_solo_con_permiso_de_datos_sensibles(cliente):
    client, permisos = cliente
    permisos.add('reportes.asistencia')
    d = client.get('/api/reportes/asistencia?mes=2026-11').json
    assert d['totales']['justificada'] == 1 and all('observaciones' not in x for x in d['detalle'])
    detalle = hoja(client.get('/api/reportes/exportar/asistencia?mes=2026-11'), 2)
    assert 'Berta Solís' in detalle and 'Cita médica' not in detalle and 'Observaciones' not in detalle


def test_descargas_en_excel(cliente):
    client, permisos = cliente
    assert client.get('/api/reportes/exportar/asistencia?mes=2026-11').status_code == 403
    permisos |= {'reportes.asistencia', 'personal.sensible', 'horas.consultar',
                 'donaciones.consultar', 'residentes.consultar'}
    r = client.get('/api/reportes/exportar/asistencia?mes=2026-11')
    assert r.status_code == 200 and 'asistencia-2026-11.xlsx' in r.headers['Content-Disposition']
    assert 'Berta Solís' in hoja(r) and 'Cita médica' in hoja(r, 2)
    permisos.remove('personal.sensible')
    horas = hoja(client.get('/api/reportes/exportar/horas?mes=2026-11'))
    assert 'Cobertura de turno' in horas and 'Emergencia' not in horas and 'Monto' not in horas  # sin permiso de montos
    permisos.add('horas.aprobar')
    assert 'Monto' in hoja(client.get('/api/reportes/exportar/horas?mes=2026-11'))
    assert 'Ana' in hoja(client.get('/api/reportes/exportar/donaciones?mes=2026-11'))
    assert 'Rosa Vargas' in hoja(client.get('/api/reportes/exportar/residentes'))
    assert client.get('/api/reportes/exportar/otro').status_code == 404

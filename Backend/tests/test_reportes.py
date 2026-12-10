"""Indicadores de Reportes y estadísticas según los permisos de la cuenta."""
import sqlite3
from contextlib import contextmanager
from datetime import date

import pytest
from flask import Flask

from Reportes import api
from roles.service import DomainError


class Cursor:
    def __init__(self, con):
        self.raw = con.cursor()

    def execute(self, sql, **params):
        sql = sql.replace('TRUNC(fecha)', 'date(fecha)')
        params = {k: v.isoformat() if isinstance(v, date) else v for k, v in params.items()}
        self.raw.execute(sql, params)

    @property
    def description(self):
        return self.raw.description

    def fetchone(self):
        return self.raw.fetchone()

    def fetchall(self):
        return self.raw.fetchall()


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    ruta = tmp_path / 'reportes.sqlite'
    con = sqlite3.connect(ruta)
    con.executescript('''
        CREATE TABLE adultos_mayores (estado TEXT);
        INSERT INTO adultos_mayores VALUES ('ACTIVO'), ('ACTIVO'), ('EN OBSERVACIÓN'), ('EGRESADO');
        CREATE TABLE colaboradores (estado TEXT, horario TEXT);
        INSERT INTO colaboradores VALUES ('ACTIVO', '07:00 - 15:00'), ('ACTIVO', NULL), ('INACTIVO', NULL);
        CREATE TABLE asistencia (fecha TEXT, estado_asistencia TEXT);
        INSERT INTO asistencia VALUES ('2026-11-11', 'PUNTUAL'), ('2026-11-11', 'TARDANZA'), ('2026-11-10', 'AUSENCIA');
        CREATE TABLE horas_extra (fecha TEXT, cantidad_horas REAL, estado_permiso TEXT);
        INSERT INTO horas_extra VALUES ('2026-11-03', 2.5, 'APROBADO'), ('2026-11-05', 1, 'PENDIENTE'), ('2026-10-30', 4, 'APROBADO');
        CREATE TABLE fm_donaciones (id_donacion INTEGER PRIMARY KEY, fecha TEXT, donante TEXT, tipo TEXT, monto REAL,
            metodo TEXT, descripcion TEXT, estado TEXT);
        INSERT INTO fm_donaciones (fecha, donante, tipo, monto, metodo, descripcion, estado) VALUES
            ('2026-11-02', 'Ana', 'MONETARIA', 25000, 'SINPE Móvil', NULL, 'ACTIVA'),
            ('2026-11-04', 'Luis', 'MATERIAL', NULL, 'Entrega', 'Pañales', 'ACTIVA'),
            ('2026-11-06', 'Anulada', 'MONETARIA', 9999, 'Efectivo', NULL, 'ANULADA');
        CREATE TABLE fm_ofrecimientos (estado TEXT);
        INSERT INTO fm_ofrecimientos VALUES ('PENDIENTE'), ('RECIBIDA');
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
    monkeypatch.setattr(api, 'one', lambda cur, sql, **p: filas(cur, sql, **p)[0])
    monkeypatch.setattr(api, 'hoy', lambda: date(2026, 11, 11))
    app = Flask(__name__)
    app.register_blueprint(api.bp)
    app.register_error_handler(DomainError, lambda e: ({'error': str(e)}, e.status))
    return app.test_client(), permisos


def test_resumen_completo_para_administracion(cliente):
    client, permisos = cliente
    permisos |= {'residentes.consultar', 'personal.consultar', 'horas.consultar', 'donaciones.consultar'}
    d = client.get('/api/reportes/resumen?mes=2026-11').json
    assert d['residentes'] == {'total': 4, 'activos': 2, 'observacion': 1}
    assert d['colaboradores'] == {'activos': 2, 'total': 3, 'sin_horario': 1, 'presentes_hoy': 2, 'tardanzas_hoy': 1}
    assert d['horas'] == {'horas_aprobadas': 2.5, 'aprobadas': 1, 'pendientes': 1}
    assert d['donaciones'] == {'monto': 25000.0, 'monetarias': 1, 'materiales': 1, 'por_recibir': 1}
    assert 'visitas' not in d  # sin permiso de visitas, no se calcula
    filas = client.get('/api/reportes/donaciones?mes=2026-11').json['items']
    assert [f['donante'] for f in filas] == ['Ana', 'Luis']  # sin las anuladas


def test_cada_rol_ve_solo_lo_suyo(cliente):
    client, permisos = cliente
    assert client.get('/api/reportes/resumen').status_code == 403
    permisos.add('horas.consultar')
    d = client.get('/api/reportes/resumen?mes=2026-10').json
    assert set(d) == {'mes', 'horas'} and d['horas']['horas_aprobadas'] == 4
    assert client.get('/api/reportes/donaciones').status_code == 403


class _Lob:
    """Imita el objeto LOB que devuelve oracledb para columnas CLOB."""
    def __init__(self, texto):
        self.texto = texto

    def read(self):
        return self.texto


class _CursorFijo:
    def __init__(self, columnas, filas):
        self.description = [(c,) for c in columnas]
        self.filas = filas

    def execute(self, sql, params=None, **otros):
        pass

    def fetchall(self):
        return self.filas


def test_asistencia_del_mes_lee_observaciones_clob():
    columnas = ['FECHA', 'HORA_ENTRADA', 'HORA_SALIDA', 'ESTADO_ASISTENCIA', 'OBSERVACIONES',
                'ID_COLABORADOR', 'NOMBRE_COMPLETO', 'PUESTO']
    filas = [(date(2026, 12, 1), '2026-12-01 08:00:00', None, 'TARDANZA', _Lob('Llegó tarde por presa'), 1, 'Ana', 'Cuidadora'),
             (date(2026, 12, 2), None, None, 'AUSENCIA', None, 1, 'Ana', None)]
    datos = api.asistencia_del_mes(_CursorFijo(columnas, filas), date(2026, 12, 1), date(2027, 1, 1))
    assert datos['detalle'][0]['observaciones'] == 'Llegó tarde por presa'
    assert datos['detalle'][1]['observaciones'] == ''
    assert datos['items'][0]['tardanza'] == 1 and datos['items'][0]['ausencia'] == 1

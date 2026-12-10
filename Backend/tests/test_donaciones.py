"""Donaciones y donantes sobre una base aislada (SQLite en archivo)."""
from contextlib import contextmanager
from datetime import date, datetime
from io import BytesIO
import re
import sqlite3
import zipfile

import pytest
from flask import Flask, session

from Donaciones import api
from roles.service import DomainError

ADMIN, CONSULTA, REGISTRO = 1, 2, 3
PERMISOS = {
    ADMIN: {'donaciones.consultar', 'donaciones.crear', 'donaciones.modificar', 'donaciones.desactivar',
            'donaciones.comprobantes', 'donantes.gestionar', 'donantes.sensible', 'reportes.exportar'},
    CONSULTA: {'donaciones.consultar'},
    REGISTRO: {'donaciones.consultar', 'donaciones.crear'},
}


class Var:
    valor = None

    def getvalue(self):
        return [self.valor]


class Cursor:
    def __init__(self, con):
        self.raw = con.cursor()

    @property
    def description(self):
        return self.raw.description

    @property
    def rowcount(self):
        return self.raw.rowcount

    def var(self, _tipo):
        return Var()

    def execute(self, sql, params=None, **kw):
        params = dict(params or {}, **kw)
        destino = None
        m = re.search(r'RETURNING\s+\w+\s+INTO\s+:(\w+)', sql)
        if m:
            destino = params.pop(m.group(1))
            sql = sql[:m.start()]
        valores = {k: (v.isoformat() if isinstance(v, (date, datetime)) else float(v) if v.__class__.__name__ == 'Decimal' else v)
                   for k, v in params.items()}
        self.raw.execute(sql.replace(' FOR UPDATE', ''), valores)
        if destino is not None:
            destino.valor = self.raw.lastrowid

    def fetchall(self):
        return self.raw.fetchall()


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    ruta = tmp_path / 'donaciones.sqlite'
    con = sqlite3.connect(ruta)
    con.executescript('''
        CREATE TABLE usuarios (id_usuario INTEGER PRIMARY KEY, nombre_completo TEXT);
        INSERT INTO usuarios VALUES (1, 'Ana Administradora'), (2, 'Carlos Consulta'), (3, 'Rita Registro');
        CREATE TABLE fm_donantes (id_donante INTEGER PRIMARY KEY, nombre TEXT, tipo_donante TEXT DEFAULT 'PERSONA',
            identificacion TEXT, telefono TEXT, correo TEXT, direccion TEXT, notas TEXT, estado TEXT DEFAULT 'ACTIVO',
            creado_por INTEGER, fecha_registro TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE fm_donaciones (id_donacion INTEGER PRIMARY KEY, donante TEXT, tipo TEXT, monto REAL, descripcion TEXT,
            fecha TEXT, metodo TEXT, estado TEXT DEFAULT 'ACTIVA', creado_por INTEGER, categoria TEXT, destino TEXT,
            id_donante INTEGER, fecha_registro TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE fm_donaciones_hist (id_historial INTEGER PRIMARY KEY, id_donacion INTEGER, accion TEXT,
            id_usuario INTEGER, fecha TEXT DEFAULT CURRENT_TIMESTAMP, detalle TEXT);
    ''')
    con.commit()
    con.close()

    @contextmanager
    def db(write=False):
        conexion = sqlite3.connect(ruta)
        conexion.create_function('TRANSLATE', 3, lambda v, de, a: v.translate(str.maketrans(de, a)) if v else v)
        try:
            uid = session['id_usuario']
            yield Cursor(conexion), {'id_usuario': uid, 'nombre_completo': f'Cuenta {uid}', 'permisos': PERMISOS[uid]}
            if write:
                conexion.commit()
        except Exception:
            conexion.rollback()
            raise
        finally:
            conexion.close()

    monkeypatch.setattr(api, 'db', db)
    monkeypatch.setattr(api, 'hoy', lambda: date(2026, 11, 20))
    app = Flask(__name__)
    app.config.update(SECRET_KEY='prueba', TESTING=True)
    app.register_blueprint(api.bp)
    app.register_error_handler(DomainError, lambda e: ({'error': str(e)}, e.status))
    client = app.test_client()
    como(client, ADMIN)
    return client, ruta


def como(client, uid):
    with client.session_transaction() as s:
        s.update(id_usuario=uid, roles_csrf='token')


def enviar(client, ruta, data, metodo='post'):
    return getattr(client, metodo)('/api/donaciones' + ruta, json=data, headers={'X-CSRF-Token': 'token'})


def dinero(**c):
    d = {'tipo': 'MONETARIA', 'donante': 'Ana Pérez', 'monto': 25000, 'fecha': '2026-11-10', 'metodo': 'SINPE Móvil',
         'destino': 'Alimentación'}
    d.update(c)
    return d


def especie(**c):
    d = {'tipo': 'MATERIAL', 'donante': 'Supermercado La Esquina', 'descripcion': '20 kg de arroz', 'fecha': '2026-11-12',
         'metodo': 'Entrega física', 'categoria': 'Alimentos', 'destino': 'Alimentación'}
    d.update(c)
    return d


def test_filtros_sin_tildes_y_sin_clasificar(cliente):
    client, ruta = cliente
    enviar(client, '', dinero(donante='Patricia Quirós'))
    enviar(client, '', especie())
    with sqlite3.connect(ruta) as con:
        con.execute("UPDATE fm_donaciones SET categoria = NULL WHERE tipo = 'MATERIAL'")
    nombres = lambda q: [i['donante'] for i in client.get('/api/donaciones?' + q).json['items']]
    assert nombres('q=quiros') == nombres('q=Quirós') == ['Patricia Quirós']
    assert nombres('categoria=SIN') == ['Supermercado La Esquina']


def test_registrar_dinero_crea_donante_y_guarda_clasificacion(cliente):
    client, ruta = cliente
    r = enviar(client, '', dinero())
    assert r.status_code == 201
    with sqlite3.connect(ruta) as con:
        fila = con.execute('SELECT donante, categoria, destino, id_donante, creado_por FROM fm_donaciones').fetchone()
        assert fila == ('Ana Pérez', 'Dinero', 'Alimentación', 1, ADMIN)
        assert con.execute('SELECT nombre FROM fm_donantes').fetchall() == [('Ana Pérez',)]
    # Una segunda donación del mismo nombre (sin importar mayúsculas) usa el mismo donante.
    assert enviar(client, '', dinero(donante='ana pérez', monto=1000)).status_code == 201
    with sqlite3.connect(ruta) as con:
        assert con.execute('SELECT COUNT(*) FROM fm_donantes').fetchone()[0] == 1
        assert con.execute('SELECT DISTINCT donante FROM fm_donaciones').fetchall() == [('Ana Pérez',)]


@pytest.mark.parametrize('cambios, mensaje', [
    ({'tipo': 'MATERIAL', 'metodo': 'Entrega física', 'descripcion': 'Arroz', 'categoria': ''}, 'clasificación'),
    ({'destino': 'Viajes'}, 'destino'),
    ({'monto': 0}, 'monto'),
    ({'fecha': '2026-12-01'}, 'futura'),
    ({'donante': ''}, 'donante'),
])
def test_validaciones(cliente, cambios, mensaje):
    client, _ = cliente
    r = enviar(client, '', dinero(**cambios))
    assert r.status_code == 400 and mensaje in r.json['error']


def test_listado_muestra_responsable_y_filtra(cliente):
    client, _ = cliente
    enviar(client, '', dinero())
    enviar(client, '', especie())
    items = client.get('/api/donaciones').json['items']
    assert {i['responsable'] for i in items} == {'Ana Administradora'}
    assert [i['donante'] for i in client.get('/api/donaciones?categoria=Alimentos').json['items']] == ['Supermercado La Esquina']
    assert len(client.get('/api/donaciones?q=arroz').json['items']) == 1
    assert len(client.get('/api/donaciones?desde=2026-11-11&hasta=2026-11-30').json['items']) == 1
    assert client.get('/api/donaciones?destino=Viajes').status_code == 400


def test_resumen_por_periodo(cliente):
    client, _ = cliente
    enviar(client, '', dinero(monto=10000))
    enviar(client, '', dinero(monto=30000, donante='Luis'))
    enviar(client, '', especie())
    enviar(client, '', dinero(monto=5000, fecha='2026-10-05'))
    r = client.get('/api/donaciones/resumen').json  # por defecto: mes actual
    assert r['total_monetario'] == 40000 and r['cantidad'] == 3 and r['materiales'] == 1 and r['donantes'] == 3
    assert r['promedio'] == 20000
    assert {c['nombre']: c['cantidad'] for c in r['por_categoria']} == {'Dinero': 2, 'Alimentos': 1}
    octubre = client.get('/api/donaciones/resumen?desde=2026-10-01&hasta=2026-10-31').json
    assert octubre['total_monetario'] == 5000


def test_editar_anular_e_historial_legible(cliente):
    client, ruta = cliente
    id = enviar(client, '', dinero()).json['id']
    assert enviar(client, f'/{id}', dinero(monto=30000), 'put').status_code == 200
    assert enviar(client, f'/{id}/anular', {'motivo': 'Registro duplicado'}).status_code == 200
    assert enviar(client, f'/{id}', dinero(), 'put').status_code == 409
    historial = client.get(f'/api/donaciones/{id}/historial').json['items']
    assert [h['accion'] for h in historial] == ['REGISTRO', 'EDICION', 'ANULACION']
    assert 'Monto: 25000.0 → 30000.0' in historial[1]['resumen']
    assert historial[2]['resumen'] == 'Anuló la donación. Motivo: Registro duplicado'
    assert historial[0]['usuario'] == 'Ana Administradora'


def test_comprobante_y_datos_privados(cliente):
    client, _ = cliente
    id_donante = enviar(client, '/donantes', {'nombre': 'Empresa Solidaria', 'tipo_donante': 'EMPRESA',
                                              'telefono': '2222-3333', 'correo': 'info@solidaria.cr'}).json['id']
    id = enviar(client, '', dinero(id_donante=id_donante, donante='')).json['id']
    d = client.get(f'/api/donaciones/{id}').json
    assert d['numero'] == f'DON-{id:05d}' and d['donante'] == 'Empresa Solidaria'
    assert d['donante_datos']['telefono'] == '2222-3333'
    como(client, CONSULTA)
    sin_privados = client.get('/api/donaciones/donantes').json
    assert sin_privados['ve_privados'] is False and 'telefono' not in sin_privados['items'][0]
    assert sin_privados['items'][0]['donaciones'] == 1 and sin_privados['items'][0]['total_monetario'] == 25000


def test_permisos(cliente):
    client, _ = cliente
    como(client, CONSULTA)
    assert enviar(client, '', dinero()).status_code == 403
    assert client.get('/api/donaciones/exportar').status_code == 403
    como(client, REGISTRO)
    assert enviar(client, '', dinero()).status_code == 201
    assert enviar(client, '/donantes/1', {'nombre': 'Otro'}, 'put').status_code == 403
    assert enviar(client, '/1/anular', {'motivo': 'No corresponde'}).status_code == 403


def test_donantes_duplicados_y_edicion(cliente):
    client, ruta = cliente
    id = enviar(client, '/donantes', {'nombre': 'María Rojas'}).json['id']
    assert enviar(client, '/donantes', {'nombre': 'maría rojas'}).status_code == 409
    assert enviar(client, '/donantes', {'nombre': 'Correo Malo', 'correo': 'sin-arroba'}).status_code == 400
    enviar(client, '', dinero(donante='María Rojas'))
    assert enviar(client, f'/donantes/{id}', {'nombre': 'María Rojas Solís', 'estado': 'ACTIVO'}, 'put').status_code == 200
    with sqlite3.connect(ruta) as con:
        assert con.execute('SELECT donante FROM fm_donaciones').fetchone()[0] == 'María Rojas Solís'


def test_exportar_excel(cliente):
    client, _ = cliente
    enviar(client, '', dinero())
    enviar(client, '', especie())
    r = client.get('/api/donaciones/exportar?desde=2026-11-01&hasta=2026-11-30')
    assert r.status_code == 200
    assert r.headers['Content-Disposition'] == 'attachment; filename="donaciones-2026-11-01-2026-11-30.xlsx"'
    with zipfile.ZipFile(BytesIO(r.data)) as libro:
        hoja = libro.read('xl/worksheets/sheet1.xml').decode('utf-8')
        assert 'Supermercado La Esquina' in hoja and 'Ana Administradora' in hoja and 'Alimentos' in hoja
        assert 'Total en dinero' in libro.read('xl/worksheets/sheet2.xml').decode('utf-8')


def test_donante_inactivo_no_se_duplica(cliente):
    client, ruta = cliente
    assert enviar(client, '', dinero()).status_code == 201
    with sqlite3.connect(ruta) as con:
        con.execute("UPDATE fm_donantes SET estado = 'INACTIVO'")
    assert enviar(client, '', dinero(donante='ana pérez')).status_code == 201
    with sqlite3.connect(ruta) as con:
        assert con.execute('SELECT COUNT(*) FROM fm_donantes').fetchone()[0] == 1
        assert con.execute('SELECT COUNT(DISTINCT id_donante) FROM fm_donaciones').fetchone()[0] == 1

"""Visitas y donaciones de visitantes sobre una base aislada (SQLite en archivo)."""
from contextlib import contextmanager
from datetime import date, datetime
import re
import sqlite3

import pytest
from flask import Flask, session

from Visitantes import api
from roles.service import DomainError

FECHAS = {'fecha', 'fecha_entrega', 'fecha_solicitud', 'fecha_resolucion'}
VISITANTE, OTRO, SECRETARIA, ADMIN = 1, 2, 3, 4
PERMISOS = {
    VISITANTE: {'visitas.propias.solicitar', 'donaciones.propias.ofrecer'},
    OTRO: {'visitas.propias.solicitar', 'donaciones.propias.ofrecer'},
    SECRETARIA: {'residentes.visitas.gestionar'},
    ADMIN: {'residentes.visitas.gestionar', 'donaciones.crear'},
}


class Var:
    def __init__(self):
        self.valor = None

    def getvalue(self):
        return [self.valor]


class Cursor:
    def __init__(self, con):
        self.raw = con.cursor()

    @property
    def description(self):
        return self.raw.description

    def var(self, _tipo):
        return Var()

    def execute(self, sql, params=None, **kw):
        if sql.lstrip().upper().startswith('LOCK TABLE'):
            return
        params = dict(params or {}, **kw)
        destino = None
        m = re.search(r'RETURNING\s+\w+\s+INTO\s+:(\w+)', sql)
        if m:
            destino = params.pop(m.group(1))
            sql = sql[:m.start()]
        valores = {k: (v.isoformat() if isinstance(v, (date, datetime)) else float(v) if v.__class__.__name__ == 'Decimal' else v)
                   for k, v in params.items()}
        sql = sql.replace(' FOR UPDATE', '').replace('NVL(', 'IFNULL(')
        sql = re.sub(r'FETCH FIRST (\d+) ROWS ONLY', r'LIMIT \1', sql)
        self.raw.execute(sql, valores)
        if destino is not None:
            destino.valor = self.raw.lastrowid

    def fetchall(self):
        names = [c[0].lower() for c in self.description]
        salida = []
        for fila in self.raw.fetchall():
            convertida = []
            for n, v in zip(names, fila):
                if v and n in FECHAS and isinstance(v, str):
                    v = datetime.fromisoformat(v) if 'T' in v or ' ' in v else datetime.fromisoformat(v + 'T00:00:00')
                convertida.append(v)
            salida.append(tuple(convertida))
        return salida


@pytest.fixture
def portal(tmp_path, monkeypatch):
    ruta = tmp_path / 'visitantes.sqlite'
    con = sqlite3.connect(ruta)
    con.executescript('''
        CREATE TABLE usuarios (id_usuario INTEGER PRIMARY KEY, nombre_completo TEXT, correo TEXT, telefono TEXT);
        INSERT INTO usuarios VALUES (1, 'Visitante de Prueba', 'visitante@prueba.cr', '8888-0000'),
            (2, 'Otra Persona', 'otra@prueba.cr', NULL), (3, 'Secretaría', 's@prueba.cr', NULL), (4, 'Admin', 'a@prueba.cr', NULL);
        CREATE TABLE fm_visitas (id_visita INTEGER PRIMARY KEY, id_usuario INTEGER, residente TEXT, relacion TEXT,
            fecha TEXT, hora TEXT, personas INTEGER, nota TEXT, estado TEXT, fecha_solicitud TEXT, resuelto_por INTEGER,
            fecha_resolucion TEXT, respuesta TEXT);
        CREATE TABLE fm_ofrecimientos (id_ofrecimiento INTEGER PRIMARY KEY, id_usuario INTEGER, tipo TEXT, monto REAL,
            descripcion TEXT, metodo TEXT, fecha_entrega TEXT, estado TEXT, fecha_solicitud TEXT, resuelto_por INTEGER,
            fecha_resolucion TEXT, respuesta TEXT, id_donacion INTEGER);
        CREATE TABLE fm_visitas_horario (id_horario INTEGER PRIMARY KEY, hora_inicio TEXT, hora_fin TEXT, max_personas INTEGER,
            dias TEXT, indicaciones TEXT, actualizado_por INTEGER, fecha_actualizacion TEXT);
        INSERT INTO fm_visitas_horario VALUES (1, '09:00', '17:00', 4, '0,1,2,3,4,5', NULL, NULL, NULL);
        CREATE TABLE fm_donaciones (id_donacion INTEGER PRIMARY KEY, donante TEXT, tipo TEXT, monto REAL, descripcion TEXT,
            fecha TEXT, metodo TEXT, estado TEXT DEFAULT 'ACTIVA', creado_por INTEGER, categoria TEXT, destino TEXT, id_donante INTEGER);
        CREATE TABLE fm_donantes (id_donante INTEGER PRIMARY KEY, nombre TEXT, tipo_donante TEXT, estado TEXT DEFAULT 'ACTIVO',
            creado_por INTEGER);
        CREATE TABLE fm_donaciones_hist (id_historial INTEGER PRIMARY KEY, id_donacion INTEGER, accion TEXT, id_usuario INTEGER, detalle TEXT);
        CREATE TABLE fm_avisos (id_aviso INTEGER PRIMARY KEY, titulo TEXT, mensaje TEXT, fecha_inicio TEXT, fecha_fin TEXT,
            estado TEXT DEFAULT 'PUBLICADO', creado_por INTEGER, fecha_creacion TEXT DEFAULT CURRENT_TIMESTAMP, imagen TEXT);
        CREATE TABLE adultos_mayores (codigo_paciente INTEGER PRIMARY KEY, nombre_completo TEXT, estado TEXT);
        INSERT INTO adultos_mayores VALUES (1, 'María Solano Rojas', 'Activo'), (2, 'Mario Solís Vega', NULL),
            (3, 'Marta Solano Pérez', 'Egresado'), (4, 'José Mora', 'Activo'), (5, 'Marisol Sánchez', 'Activo'),
            (6, 'Mariana Soto', 'Activo'), (7, 'Maribel Salas', 'Activo'), (8, 'Mario Sol_ano', 'Activo');
    ''')
    con.commit()
    con.close()

    @contextmanager
    def db(write=False):
        conexion = sqlite3.connect(ruta)
        conexion.create_function('TRANSLATE', 3, lambda v, de, a: v.translate(str.maketrans(de, a)) if v else v)
        conexion.create_function('UPPER', 1, lambda v: v.upper() if isinstance(v, str) else v)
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
    # Miércoles 11 de noviembre de 2026, 8:00 p. m.
    monkeypatch.setattr(api, 'now', lambda: datetime(2026, 11, 11, 20, 0))
    app = Flask(__name__)
    app.config.update(SECRET_KEY='prueba', TESTING=True)
    app.register_blueprint(api.bp)
    app.register_error_handler(DomainError, lambda e: ({'error': str(e)}, e.status))
    client = app.test_client()
    como(client, VISITANTE)
    return client, ruta


def como(client, uid):
    with client.session_transaction() as s:
        s.update(id_usuario=uid, roles_csrf='token')


def post(client, ruta, data=None, metodo='post', token='token'):
    return getattr(client, metodo)('/api/visitantes' + ruta, json=data if data is not None else {}, headers={'X-CSRF-Token': token})


def visita(**c):
    d = {'residente': 'Residente de Prueba', 'relacion': 'Hijo', 'fecha': '2026-11-13', 'hora': '10:30',
         'personas': 2, 'nota': 'Llevamos un pastel'}
    d.update(c)
    return d


def donacion(**c):
    d = {'tipo': 'MONETARIA', 'monto': 15000, 'metodo': 'SINPE Móvil', 'descripcion': '', 'fecha_entrega': '2026-11-12'}
    d.update(c)
    return d


def test_sesion_y_horario(portal):
    client, _ = portal
    s = client.get('/api/visitantes/sesion').json
    assert s['solicita_visitas'] and s['ofrece_donaciones'] and not s['gestiona_visitas']
    assert s['horario'] == {'hora_inicio': '09:00', 'hora_fin': '17:00', 'max_personas': 4, 'dias': [0, 1, 2, 3, 4, 5], 'indicaciones': ''}
    assert s['hoy'] == '2026-11-11' and 'Hijo' in s['relaciones']


def test_visita_completa_solicitar_confirmar(portal):
    client, _ = portal
    assert post(client, '/visitas', visita()).status_code == 201
    mis = client.get('/api/visitantes/visitas').json['items']
    assert mis[0]['estado'] == 'PENDIENTE' and mis[0]['fecha'] == '2026-11-13' and mis[0]['hora'] == '10:30'
    como(client, SECRETARIA)
    pend = client.get('/api/visitantes/gestion/visitas').json['items']
    assert pend[0]['visitante'] == 'Visitante de Prueba' and pend[0]['correo'] == 'visitante@prueba.cr'
    vid = pend[0]['id_visita']
    assert post(client, f'/gestion/visitas/{vid}', {'estado': 'RECHAZADA'}).status_code == 400  # motivo obligatorio
    assert post(client, f'/gestion/visitas/{vid}', {'estado': 'CONFIRMADA', 'respuesta': 'La esperamos'}).status_code == 200
    assert post(client, f'/gestion/visitas/{vid}', {'estado': 'CONFIRMADA'}).status_code == 409
    assert client.get('/api/visitantes/gestion/visitas?estado=PROXIMAS').json['items'][0]['id_visita'] == vid
    como(client, VISITANTE)
    v = client.get('/api/visitantes/visitas').json['items'][0]
    assert v['estado'] == 'CONFIRMADA' and v['respuesta'] == 'La esperamos'
    assert post(client, f'/visitas/{vid}/cancelar').status_code == 200
    assert client.get('/api/visitantes/visitas').json['items'][0]['estado'] == 'CANCELADA'


@pytest.mark.parametrize('cambios, texto', [
    ({'fecha': '2026-11-10'}, 'pasado'),
    ({'fecha': '2027-02-01'}, 'anticipación'),
    ({'fecha': '2026-11-15'}, 'no hay horario'),        # domingo, no está en los días
    ({'hora': '08:30'}, 'horario de visitas'),
    ({'hora': '17:00'}, 'horario de visitas'),
    ({'fecha': '2026-11-11', 'hora': '16:30'}, 'ya pasó'),  # hoy, pero ya son las 8 p. m.
    ({'personas': 5}, 'de 1 a 4'),
    ({'personas': '2'}, 'de 1 a 4'),
    ({'relacion': 'Jefe'}, 'relación'),
    ({'residente': 'A'}, 'residente'),
    ({'fecha': '13/11/2026'}, 'fecha válida'),
])
def test_visita_validaciones(portal, cambios, texto):
    client, ruta = portal
    r = post(client, '/visitas', visita(**cambios))
    assert r.status_code == 400 and texto in r.json['error']
    with sqlite3.connect(ruta) as con:
        assert con.execute('SELECT COUNT(*) FROM fm_visitas').fetchone()[0] == 0


def test_visita_repetida_limite_y_propiedad(portal):
    client, _ = portal
    assert post(client, '/visitas', visita()).status_code == 201
    assert post(client, '/visitas', visita(hora='11:00')).status_code == 409  # mismo residente y fecha
    for i, dia in enumerate(['2026-11-16', '2026-11-17', '2026-11-18', '2026-11-19']):
        assert post(client, '/visitas', visita(fecha=dia)).status_code == 201, i
    assert post(client, '/visitas', visita(fecha='2026-11-20')).status_code == 409  # 5 pendientes
    vid = client.get('/api/visitantes/visitas').json['items'][0]['id_visita']
    como(client, OTRO)
    assert post(client, f'/visitas/{vid}/cancelar').status_code == 403
    assert client.get('/api/visitantes/visitas').json['items'] == []  # no ve visitas ajenas


def test_donacion_dinero_recibida_pasa_a_control_de_donaciones(portal):
    client, ruta = portal
    assert post(client, '/donaciones', donacion()).status_code == 201
    como(client, ADMIN)
    pend = client.get('/api/visitantes/gestion/donaciones').json['items']
    assert pend[0]['donante'] == 'Visitante de Prueba' and pend[0]['monto'] == 15000
    oid = pend[0]['id_ofrecimiento']
    r = post(client, f'/gestion/donaciones/{oid}', {'estado': 'RECIBIDA', 'respuesta': '¡Muchas gracias!'})
    assert r.status_code == 200 and r.json['id_donacion']
    with sqlite3.connect(ruta) as con:
        don = con.execute('SELECT donante, tipo, monto, fecha, metodo, creado_por FROM fm_donaciones').fetchone()
        clasificada = con.execute('''SELECT d.categoria, d.destino, n.nombre FROM fm_donaciones d
            JOIN fm_donantes n ON n.id_donante = d.id_donante''').fetchone()
        hist = con.execute('SELECT accion, detalle FROM fm_donaciones_hist').fetchone()
    assert clasificada == ('Dinero', 'Uso general', 'Visitante de Prueba')
    assert don == ('Visitante de Prueba', 'MONETARIA', 15000.0, '2026-11-11', 'SINPE Móvil', ADMIN)
    assert hist[0] == 'REGISTRO' and 'visitante' in hist[1]
    como(client, VISITANTE)
    o = client.get('/api/visitantes/donaciones').json['items'][0]
    assert o['estado'] == 'RECIBIDA' and o['respuesta'] == '¡Muchas gracias!'
    assert post(client, f'/donaciones/{oid}/cancelar').status_code == 409
    total = client.get('/api/visitantes/donaciones/recibido').json
    assert total == {'anio': 2026, 'total': 15000.0, 'cantidad': 1}  # lo recibido se ve en el portal


def test_donacion_articulos_y_rechazo(portal):
    client, ruta = portal
    assert post(client, '/donaciones', donacion(tipo='MATERIAL', monto=None, metodo=None, descripcion='')).status_code == 400
    assert post(client, '/donaciones', donacion(tipo='MATERIAL', descripcion='Pañales para adulto', fecha_entrega='2026-11-14')).status_code == 201
    o = client.get('/api/visitantes/donaciones').json['items'][0]
    assert o['metodo'] == 'Entrega física' and o['monto'] is None
    como(client, ADMIN)
    assert post(client, f"/gestion/donaciones/{o['id_ofrecimiento']}", {'estado': 'RECHAZADA'}).status_code == 400
    assert post(client, f"/gestion/donaciones/{o['id_ofrecimiento']}", {'estado': 'RECHAZADA', 'respuesta': 'Ya tenemos suficientes'}).status_code == 200
    with sqlite3.connect(ruta) as con:
        assert con.execute('SELECT COUNT(*) FROM fm_donaciones').fetchone()[0] == 0


@pytest.mark.parametrize('cambios, texto', [
    ({'monto': 0}, 'monto'),
    ({'monto': 10.555}, 'monto'),
    ({'monto': 'mucho'}, 'monto'),
    ({'metodo': 'Bitcoin'}, 'cómo hará'),
    ({'tipo': 'OTRO'}, 'dinero o artículos'),
    ({'fecha_entrega': '2026-11-10'}, 'entre hoy'),
    ({'fecha_entrega': '2027-03-01'}, 'entre hoy'),
])
def test_donacion_validaciones(portal, cambios, texto):
    client, _ = portal
    r = post(client, '/donaciones', donacion(**cambios))
    assert r.status_code == 400 and texto in r.json['error']


def test_permisos_y_token(portal):
    client, _ = portal
    assert post(client, '/visitas', visita(), token='otro').status_code == 403
    assert client.get('/api/visitantes/gestion/visitas').status_code == 403
    assert client.get('/api/visitantes/gestion/donaciones').status_code == 403
    assert post(client, '/horario', {'hora_inicio': '08:00'}, metodo='put').status_code in (400, 403)
    como(client, SECRETARIA)
    assert client.get('/api/visitantes/gestion/donaciones').status_code == 403
    assert client.get('/api/visitantes/visitas').status_code == 403


def test_horario_editable_por_secretaria(portal):
    client, _ = portal
    como(client, SECRETARIA)
    nuevo = {'hora_inicio': '10:00', 'hora_fin': '16:00', 'max_personas': 3, 'dias': [5, 6, 5], 'indicaciones': 'Presentar cédula'}
    assert post(client, '/horario', nuevo, metodo='put').status_code == 200
    h = client.get('/api/visitantes/horario').json
    assert h == {'hora_inicio': '10:00', 'hora_fin': '16:00', 'max_personas': 3, 'dias': [5, 6], 'indicaciones': 'Presentar cédula'}
    for malo in ({**nuevo, 'hora_fin': '09:00'}, {**nuevo, 'dias': []}, {**nuevo, 'max_personas': 30}, {**nuevo, 'hora_inicio': '25:00'}):
        assert post(client, '/horario', malo, metodo='put').status_code == 400
    como(client, VISITANTE)
    assert post(client, '/visitas', visita(fecha='2026-11-13')).status_code == 400  # viernes ya no es día de visita
    assert post(client, '/visitas', visita(fecha='2026-11-14', hora='10:00', personas=3)).status_code == 201


def test_sugerencias_de_residentes_seguras(portal):
    client, _ = portal
    buscar = lambda q: client.get('/api/visitantes/residentes', query_string={'q': q}).json['items']
    todos = buscar('')                                       # sin escribir: la lista para elegir
    assert len(todos) == 7 and todos == sorted(todos) and all(isinstance(n, str) for n in todos)  # solo nombres
    assert buscar('solano') == ['María Solano Rojas']       # sin egresados
    assert buscar('MARIO') == ['Mario Sol_ano', 'Mario Solís Vega']
    assert 'María Solano Rojas' in buscar('mar') and 'José Mora' not in buscar('mar')
    assert buscar('sol_') == ['Mario Sol_ano']              # comodines escapados
    assert buscar('%%%') == []
    como(client, ADMIN)
    assert buscar('josé') == ['José Mora']
    assert buscar('jose') == ['José Mora'] and buscar('maria s') == ['María Solano Rojas']  # sin tildes
    como(client, OTRO)
    with client.session_transaction() as s:
        s['id_usuario'] = OTRO
    assert client.get('/api/visitantes/residentes?q=jos').status_code == 200


def test_avisos_para_visitantes(portal):
    client, _ = portal
    aviso = {'titulo': 'Celebración del Día de la Madre', 'mensaje': 'El sábado a las 10 a. m. Pueden traer un postre.',
             'desde': '2026-11-11', 'hasta': '2026-11-14'}
    assert post(client, '/gestion/avisos', aviso).status_code == 403  # el visitante no publica
    como(client, SECRETARIA)
    for malo in ({**aviso, 'titulo': ''}, {**aviso, 'desde': '2026-11-10'}, {**aviso, 'hasta': '2026-11-10'},
                 {**aviso, 'hasta': '2027-03-01'}):
        assert post(client, '/gestion/avisos', malo).status_code == 400
    assert post(client, '/gestion/avisos', aviso).status_code == 201
    assert post(client, '/gestion/avisos', {**aviso, 'titulo': 'Feria de salud', 'desde': '2026-11-20', 'hasta': '2026-11-20'}).status_code == 201
    como(client, VISITANTE)
    assert post(client, '/gestion/avisos/1', metodo='delete').status_code == 403  # el visitante no elimina
    vigentes = client.get('/api/visitantes/avisos').json['items']
    assert [a['titulo'] for a in vigentes] == ['Celebración del Día de la Madre']  # el del 20 todavía no se muestra
    como(client, SECRETARIA)
    gestion = client.get('/api/visitantes/gestion/avisos').json['items']
    madre = next(a for a in gestion if a['titulo'].startswith('Celebración'))
    assert post(client, f"/gestion/avisos/{madre['id']}", metodo='delete').status_code == 409  # primero se retira
    assert post(client, f"/gestion/avisos/{madre['id']}/retirar").status_code == 200
    assert post(client, f"/gestion/avisos/{madre['id']}/retirar").status_code == 409
    assert post(client, f"/gestion/avisos/{madre['id']}", metodo='delete').status_code == 200
    assert post(client, '/gestion/avisos/anteriores', metodo='delete').json['eliminados'] == 0
    assert [a['titulo'] for a in client.get('/api/visitantes/gestion/avisos').json['items']] == ['Feria de salud']
    como(client, VISITANTE)
    assert client.get('/api/visitantes/avisos').json['items'] == []


def test_aviso_con_foto(portal, tmp_path, monkeypatch):
    import base64
    from Visitantes import api as vapi
    monkeypatch.setattr(vapi, 'CARPETA_IMAGENES', tmp_path / 'fotos')
    client, _ = portal
    como(client, SECRETARIA)
    png = base64.b64encode(b'\x89PNG\r\n\x1a\n' + b'0' * 50).decode()
    aviso = {'titulo': 'Entrega de regalos de Navidad', 'mensaje': 'Tienen hasta el 13 de diciembre.',
             'desde': '2026-11-11', 'hasta': '2026-11-14'}
    # Un archivo que no es imagen no se acepta aunque diga que lo es
    falso = 'data:image/png;base64,' + base64.b64encode(b'<script>alert(1)</script>').decode()
    assert post(client, '/gestion/avisos', {**aviso, 'imagen': falso}).status_code == 400
    assert post(client, '/gestion/avisos', {**aviso, 'imagen': 'data:image/png;base64,' + png}).status_code == 201
    como(client, VISITANTE)
    item = client.get('/api/visitantes/avisos').json['items'][0]
    assert item['imagen']
    r = client.get(item['imagen'])
    assert r.status_code == 200 and r.data.startswith(b'\x89PNG')
    assert len(list((tmp_path / 'fotos').iterdir())) == 1
    # Cambiar la foto: la anterior se borra
    como(client, SECRETARIA)
    assert post(client, f"/gestion/avisos/{item['id']}/imagen", {'imagen': 'data:image/png;base64,' + png}).status_code == 200
    assert len(list((tmp_path / 'fotos').iterdir())) == 1

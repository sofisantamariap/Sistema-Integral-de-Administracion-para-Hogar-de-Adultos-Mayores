"""Página web pública y su administración sobre una base aislada (SQLite en archivo)."""
import base64
from contextlib import contextmanager
from datetime import date, datetime
import re
import sqlite3

import pytest
from flask import Flask, session

from Sitio import api
from roles.service import DomainError

EDITOR, NOTICIAS, SIN_PERMISO = 1, 2, 3
PERMISOS = {
    EDITOR: {'contenido.institucional', 'contenido.donaciones', 'consultas.consultar',
             'noticias.crear', 'noticias.modificar', 'noticias.desactivar',
             'servicios.crear', 'servicios.modificar', 'servicios.desactivar',
             'galeria.crear', 'galeria.modificar', 'galeria.desactivar'},
    NOTICIAS: {'noticias.crear', 'noticias.modificar'},
    SIN_PERMISO: {'donaciones.consultar'},
}
# PNG de 1x1 píxel.
PNG = 'data:image/png;base64,' + base64.b64encode(bytes.fromhex(
    '89504e470d0a1a0a0000000d4948445200000001000000010806000000'
    '1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082')).decode()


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
        valores = {k: v.isoformat() if isinstance(v, (date, datetime)) else v for k, v in params.items()}
        self.raw.execute(sql, valores)
        if destino is not None:
            destino.valor = self.raw.lastrowid

    def fetchall(self):
        return self.raw.fetchall()


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    ruta = tmp_path / 'sitio.sqlite'
    con = sqlite3.connect(ruta)
    con.executescript('''
        CREATE TABLE usuarios (id_usuario INTEGER PRIMARY KEY, nombre_completo TEXT);
        INSERT INTO usuarios VALUES (1, 'Editora'), (2, 'Comunicación'), (3, 'Otra');
        CREATE TABLE fm_sitio_config (clave TEXT PRIMARY KEY, valor TEXT, actualizado_por INTEGER, fecha_actualizacion TEXT);
        CREATE TABLE fm_sitio_items (id_item INTEGER PRIMARY KEY, tipo TEXT, titulo TEXT, texto TEXT, imagen TEXT,
            fecha_publicacion TEXT, orden INTEGER DEFAULT 0, estado TEXT DEFAULT 'ACTIVO', creado_por INTEGER,
            fecha_registro TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE fm_sitio_consultas (id_consulta INTEGER PRIMARY KEY, nombre TEXT, correo TEXT, telefono TEXT,
            asunto TEXT, mensaje TEXT, fecha TEXT, estado TEXT DEFAULT 'NUEVA', atendida_por INTEGER, fecha_atencion TEXT);
    ''')
    con.commit()
    con.close()

    @contextmanager
    def conectar():
        conexion = sqlite3.connect(ruta)
        try:
            yield conexion
            conexion.commit()
        except Exception:
            conexion.rollback()
            raise
        finally:
            conexion.close()

    @contextmanager
    def db(write=False):
        with conectar() as conexion:
            uid = session['id_usuario']
            yield Cursor(conexion), {'id_usuario': uid, 'nombre_completo': f'Cuenta {uid}', 'permisos': PERMISOS[uid]}

    @contextmanager
    def db_publico():
        with conectar() as conexion:
            yield Cursor(conexion)

    monkeypatch.setattr(api, 'db', db)
    monkeypatch.setattr(api, 'db_publico', db_publico)
    monkeypatch.setattr(api, 'now', lambda: datetime(2026, 11, 20, 10, 0))
    monkeypatch.setattr(api, 'CARPETA_IMAGENES', tmp_path / 'imagenes')
    api.LIMITE_CONTACTO.vaciar()
    app = Flask(__name__)
    app.config.update(SECRET_KEY='prueba', TESTING=True)
    app.register_blueprint(api.bp)
    app.register_error_handler(DomainError, lambda e: ({'error': str(e)}, e.status))
    return app.test_client(), ruta, tmp_path


def como(client, uid):
    with client.session_transaction() as s:
        s.update(id_usuario=uid, roles_csrf='token')


def enviar(client, ruta, data, metodo='post'):
    return getattr(client, metodo)('/api/sitio' + ruta, json=data, headers={'X-CSRF-Token': 'token'})


def test_publico_sin_sesion_muestra_valores_predeterminados(cliente):
    client, _, _ = cliente
    r = client.get('/api/sitio/publico')
    assert r.status_code == 200
    assert r.json['institucional']['lema'] == 'Cuidado, dignidad y hogar'
    assert r.json['contacto']['direccion'] == 'Santo Domingo de Heredia, Costa Rica'
    assert r.json['noticias'] == [] and r.json['csrf']


def test_editar_secciones_y_ver_en_publico(cliente):
    client, _, _ = cliente
    como(client, EDITOR)
    assert enviar(client, '/seccion/institucional', {'mision': 'Cuidar con amor.', 'lema': 'Un hogar'}, 'put').status_code == 200
    assert enviar(client, '/seccion/contacto', {'telefono': '2244-0000', 'mapa': 'javascript:alert(1)'}, 'put').status_code == 400
    assert enviar(client, '/seccion/contacto', {'telefono': '2244-0000', 'correo': 'info@fm.cr'}, 'put').status_code == 200
    assert enviar(client, '/seccion/donar', {'sinpe': '8888-8888'}, 'put').status_code == 200
    assert enviar(client, '/seccion/otra', {}, 'put').status_code == 404
    d = client.get('/api/sitio/publico').json
    assert d['institucional']['mision'] == 'Cuidar con amor.' and d['institucional']['lema'] == 'Un hogar'
    assert d['contacto']['telefono'] == '2244-0000' and d['donar']['sinpe'] == '8888-8888'


def test_publicaciones_con_foto_ocultar_y_fecha_futura(cliente):
    client, _, tmp = cliente
    como(client, EDITOR)
    r = enviar(client, '/items', {'tipo': 'NOTICIA', 'titulo': 'Celebramos el Día del Adulto Mayor',
                                  'texto': 'Hubo música y almuerzo.', 'imagen': PNG})
    assert r.status_code == 201
    noticia = r.json['id']
    enviar(client, '/items', {'tipo': 'NOTICIA', 'titulo': 'Próxima feria', 'texto': 'Pronto',
                              'fecha_publicacion': '2026-12-15'})
    enviar(client, '/items', {'tipo': 'SERVICIO', 'titulo': 'Terapia física', 'texto': 'Sesiones semanales.'})
    assert enviar(client, '/items', {'tipo': 'GALERIA', 'titulo': 'Sin foto'}).status_code == 400
    assert enviar(client, '/items', {'tipo': 'GALERIA', 'imagen': PNG}).status_code == 201
    assert len(list((tmp / 'imagenes').iterdir())) == 2
    d = client.get('/api/sitio/publico').json
    assert [n['titulo'] for n in d['noticias']] == ['Celebramos el Día del Adulto Mayor']  # la futura todavía no
    assert d['noticias'][0]['imagen'].startswith('/api/sitio/imagen/')
    assert client.get(d['noticias'][0]['imagen']).status_code == 200
    assert [s['titulo'] for s in d['servicios']] == ['Terapia física'] and len(d['galeria']) == 1
    assert enviar(client, f'/items/{noticia}/estado', {'estado': 'INACTIVO'}).status_code == 200
    assert client.get('/api/sitio/publico').json['noticias'] == []
    # Al cambiar la foto se borra la anterior.
    assert enviar(client, f'/items/{noticia}', {'titulo': 'Celebración', 'texto': 'Música', 'quitar_imagen': True}, 'put').status_code == 200
    assert len(list((tmp / 'imagenes').iterdir())) == 1


def test_permisos_por_tipo(cliente):
    client, _, _ = cliente
    como(client, NOTICIAS)
    assert enviar(client, '/items', {'tipo': 'NOTICIA', 'titulo': 'Aviso', 'texto': 'Texto'}).status_code == 201
    assert enviar(client, '/items', {'tipo': 'SERVICIO', 'titulo': 'Servicio'}).status_code == 403
    assert enviar(client, '/items/1/estado', {'estado': 'INACTIVO'}).status_code == 403
    assert enviar(client, '/seccion/institucional', {}, 'put').status_code == 403
    gestion = client.get('/api/sitio/gestion').json
    assert gestion['consultas'] == [] and 'consultas.consultar' not in gestion['permisos']
    como(client, SIN_PERMISO)
    assert client.get('/api/sitio/gestion').status_code == 403


def test_formulario_de_contacto(cliente):
    client, ruta, _ = cliente
    token = client.get('/api/sitio/publico').json['csrf']
    datos = {'nombre': 'Laura Méndez', 'correo': 'laura@correo.cr', 'mensaje': 'Quisiera ser voluntaria los sábados.'}
    assert client.post('/api/sitio/contacto', json=datos, headers={'X-CSRF-Token': 'otro'}).status_code == 403
    assert client.post('/api/sitio/contacto', json=dict(datos, correo=''), headers={'X-CSRF-Token': token}).status_code == 400
    assert client.post('/api/sitio/contacto', json=datos, headers={'X-CSRF-Token': token}).status_code == 201
    # El campo trampa descarta el mensaje sin avisar al robot.
    assert client.post('/api/sitio/contacto', json=dict(datos, sitio_web='spam'), headers={'X-CSRF-Token': token}).status_code == 200
    with sqlite3.connect(ruta) as con:
        assert con.execute('SELECT COUNT(*) FROM fm_sitio_consultas').fetchone()[0] == 1
    for _ in range(4):
        client.post('/api/sitio/contacto', json=datos, headers={'X-CSRF-Token': token})
    assert client.post('/api/sitio/contacto', json=datos, headers={'X-CSRF-Token': token}).status_code == 429

    como(client, EDITOR)
    consultas = client.get('/api/sitio/gestion').json['consultas']
    assert consultas[0]['nombre'] == 'Laura Méndez' and consultas[0]['estado'] == 'NUEVA'
    cid = consultas[0]['id_consulta']
    assert enviar(client, f'/consultas/{cid}/atendida', {}).status_code == 200
    assert enviar(client, f'/consultas/{cid}/atendida', {}).status_code == 409


def test_imagen_con_nombre_invalido(cliente):
    client, _, _ = cliente
    assert client.get('/api/sitio/imagen/..%2Fsecreto.png').status_code == 404
    assert client.get('/api/sitio/imagen/' + 'a' * 32 + '.png').status_code == 404


@pytest.mark.parametrize('escrito, red, esperado', [
    ('facebook.com/fundacion', 'facebook', 'https://facebook.com/fundacion'),
    ('@fundacion', 'instagram', 'https://instagram.com/fundacion'),
    ('fundacion', 'facebook', 'https://facebook.com/fundacion'),
    ('http://www.instagram.com/fundacion', 'instagram', 'https://www.instagram.com/fundacion'),
    ('', 'facebook', ''),
])
def test_redes_sociales_aceptan_lo_que_se_suele_escribir(escrito, red, esperado):
    assert api._enlace(escrito, red) == esperado


def test_guardar_contacto_completa_los_enlaces(cliente):
    client, _, _ = cliente
    como(client, EDITOR)
    datos = {'direccion': 'Heredia', 'mapa': '', 'telefono': '', 'whatsapp': '', 'correo': '', 'horario': '',
             'facebook': 'facebook.com/fundacion', 'instagram': '@fundacion'}
    assert enviar(client, '/seccion/contacto', datos, 'put').status_code == 200
    contacto = client.get('/api/sitio/publico').json['contacto']
    assert contacto['facebook'] == 'https://facebook.com/fundacion'
    assert contacto['instagram'] == 'https://instagram.com/fundacion'
    with pytest.raises(DomainError):
        api._enlace('no es un enlace', 'mapa')

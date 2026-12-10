"""Crear cuenta (entra como Visitante), solicitud de puesto, aprobación y rechazo, sobre SQLite aislado."""
import re
import sqlite3
from pathlib import Path

import pytest
from flask import Flask
from werkzeug.security import generate_password_hash

import auth
import cuentas
import usuarios_api
from roles.service import DomainError

BACKEND = Path(__file__).resolve().parent.parent


class Var:
    def __init__(self):
        self.valor = None

    def getvalue(self):
        return [self.valor]


class Cursor:
    """Cursor con la forma de oracledb que traduce lo justo para SQLite."""

    def __init__(self, con):
        self.raw = con.cursor()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def var(self, _tipo):
        return Var()

    def execute(self, sql, params=None, **kw):
        params = dict(params or {}, **kw)
        if sql.lstrip().upper().startswith('LOCK TABLE'):
            return
        sql = sql.replace(' FOR UPDATE', '').replace('SYSTIMESTAMP', 'CURRENT_TIMESTAMP')
        sql = re.sub(r'FETCH FIRST (\d+) ROWS ONLY', r'LIMIT \1', sql)
        destino = None
        coincide = re.search(r'RETURNING\s+\w+\s+INTO\s+:(\w+)', sql)
        if coincide:
            destino = params.pop(coincide.group(1))
            sql = sql[:coincide.start()]
        self.raw.execute(sql, params)
        if destino is not None:
            destino.valor = self.raw.lastrowid

    @property
    def rowcount(self):
        return self.raw.rowcount

    def fetchone(self):
        return self.raw.fetchone()

    def fetchall(self):
        return self.raw.fetchall()


class Conexion:
    def __init__(self, ruta):
        self.raw = sqlite3.connect(ruta)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.raw.close()
        return False

    def cursor(self):
        return Cursor(self.raw)

    def commit(self):
        self.raw.commit()

    def rollback(self):
        self.raw.rollback()


class Servicio:
    """Permisos simulados del administrador que aprueba."""

    def __init__(self, permisos):
        self.permisos = permisos

    def require(self, _cursor, _uid, permiso):
        if permiso not in self.permisos:
            raise DomainError('No tiene permiso para realizar esta acción.', 403)
        return {'id_usuario': 1, 'permisos': self.permisos}

    def audit(self, *args, **kwargs):
        self.auditado = args


@pytest.fixture
def sistema(tmp_path, monkeypatch):
    ruta = tmp_path / 'cuentas.sqlite'
    con = sqlite3.connect(ruta)
    con.executescript('''
        CREATE TABLE usuarios (id_usuario INTEGER PRIMARY KEY, nombre_completo TEXT, identificacion TEXT,
            correo TEXT, telefono TEXT, nombre_usuario TEXT, contrasena TEXT, estado TEXT);
        CREATE TABLE roles (id_rol INTEGER PRIMARY KEY, nombre_rol TEXT, descripcion TEXT, estado TEXT);
        CREATE TABLE usuarios_roles (id_usuario INTEGER, id_rol INTEGER);
        CREATE TABLE permisos (id_permiso INTEGER PRIMARY KEY, nombre_permiso TEXT);
        CREATE TABLE roles_permisos (id_rol INTEGER, id_permiso INTEGER);
        INSERT INTO permisos VALUES (1, 'horas.propias.consultar'), (2, 'residentes.consultar'),
            (3, 'visitas.propias.solicitar');
        INSERT INTO roles_permisos VALUES (2, 1), (3, 1), (3, 2), (5, 3);
        CREATE TABLE solicitudes_cuenta (id_solicitud INTEGER PRIMARY KEY, nombre_completo TEXT, identificacion TEXT,
            correo TEXT, telefono TEXT, nombre_usuario TEXT, contrasena TEXT, rol_solicitado TEXT,
            estado TEXT DEFAULT 'PENDIENTE', fecha_solicitud TEXT DEFAULT CURRENT_TIMESTAMP, resuelto_por INTEGER,
            fecha_resolucion TEXT, observacion TEXT, id_usuario_creado INTEGER);
        INSERT INTO roles VALUES (1, 'Administrador', 'Todo el sistema', 'ACTIVO'),
            (2, 'Funcionario', 'Horas extra y operaciones propias.', 'ACTIVO'),
            (3, 'Secretario', 'Fechas de ingreso y visitas.', 'ACTIVO'),
            (4, 'Antiguo', 'Rol desactivado', 'INACTIVO'),
            (5, 'Visitante', 'Acceso básico', 'ACTIVO');
    ''')
    con.execute("INSERT INTO usuarios VALUES (1, 'Admin', '100000000', 'admin@prueba.cr', NULL, 'admin', ?, 'ACTIVO')",
                (generate_password_hash('Clave1234'),))
    con.execute('INSERT INTO usuarios_roles VALUES (1, 1)')
    con.commit()
    con.close()
    fabrica = lambda: Conexion(ruta)
    monkeypatch.setattr(auth, 'obtener_conexion', fabrica)
    monkeypatch.setattr(usuarios_api, 'obtener_conexion', fabrica)
    monkeypatch.setattr(auth, '_obtener_roles', lambda conexion, uid: ['Administrador'])
    servicio = Servicio({'usuarios.crear', 'usuarios.roles'})
    monkeypatch.setattr(usuarios_api, 'service', lambda: servicio)
    monkeypatch.setattr(usuarios_api, '_autorizar_escritura', lambda conexion, permiso: servicio.require(None, 1, permiso))
    monkeypatch.setattr(usuarios_api, 'actor_id', lambda: 1)

    app = Flask(__name__, template_folder=str(BACKEND / 'templates'), static_folder=str(BACKEND.parent / 'assets'),
                static_url_path='/assets')
    app.config.update(SECRET_KEY='prueba', TESTING=True)
    auth.init_app(app)
    app.add_url_rule('/paginas/<path:filename>', 'paginas_estaticas', lambda filename: filename)
    app.register_blueprint(usuarios_api.usuarios_api_bp)
    app.register_error_handler(DomainError, lambda e: ({'ok': False, 'error': str(e)}, e.status))
    return app.test_client(), ruta, servicio


def csrf(client, ruta='/registro'):
    client.get(ruta)
    with client.session_transaction() as s:
        return s['csrf_token']


def como_admin(client):
    r = client.post('/login', data={'csrf_token': csrf(client, '/login'), 'usuario': 'admin', 'password': 'Clave1234'})
    assert r.status_code == 302


def salir(client):
    client.get('/logout')


def solicitud(**cambios):
    datos = {'nombre_completo': 'Persona de Prueba', 'identificacion': '1-2345-6789', 'correo': 'Persona@Prueba.cr',
             'telefono': '8888-8888', 'nombre_usuario': 'persona.prueba', 'contrasena': 'Segura123',
             'confirmacion': 'Segura123'}
    datos.update(cambios)
    return datos



def api_post(client, url, json):
    """Escrituras de la API de usuarios: llevan el token CSRF de la sesión."""
    with client.session_transaction() as estado:
        token = estado.setdefault('roles_csrf', 'token-de-prueba')
    return client.post(url, json=json, headers={'X-CSRF-Token': token})

def test_formulario_no_permite_elegir_puesto(sistema):
    client, _, _ = sistema
    html = client.get('/registro').get_data(as_text=True)
    assert 'Crear cuenta' in html and 'name="rol"' not in html
    assert 'value="Funcionario"' not in html and 'value="Administrador"' not in html
    assert 'href="/registro"' in client.get('/login').get_data(as_text=True)


def cuenta(ruta, usuario='persona.prueba'):
    with sqlite3.connect(ruta) as con:
        fila = con.execute('SELECT id_usuario, estado FROM usuarios WHERE nombre_usuario=?', (usuario,)).fetchone()
        roles = [r[0] for r in con.execute(
            'SELECT r.nombre_rol FROM usuarios_roles ur JOIN roles r ON r.id_rol=ur.id_rol WHERE ur.id_usuario=?', (fila[0],))]
    return fila, roles


def test_crear_cuenta_entra_de_una_vez_como_visitante(sistema):
    client, ruta, _ = sistema
    r = client.post('/registro', data=solicitud(csrf_token=csrf(client)))
    assert r.status_code == 302 and r.headers['Location'].endswith('/paginas/dashboard.html')
    with client.session_transaction() as s:
        assert s.get('_user_id')  # sesión iniciada
    (uid, estado), roles = cuenta(ruta)
    assert estado == 'ACTIVO' and roles == ['Visitante']
    with sqlite3.connect(ruta) as con:
        sol = con.execute('SELECT correo, rol_solicitado, estado, id_usuario_creado, contrasena FROM solicitudes_cuenta').fetchone()
    assert sol[:4] == ('persona@prueba.cr', 'Por asignar', 'PENDIENTE', uid)
    assert sol[4] != 'Segura123'  # se guarda con hash
    assert client.get('/api/usuarios/mi-solicitud').json['solicitud'] == {'rol': 'Por asignar', 'estado': 'PENDIENTE', 'observacion': None,
                                                                         'fecha_resolucion': None}
    salir(client)
    r = client.post('/login', data={'csrf_token': csrf(client, '/login'), 'usuario': 'persona.prueba', 'password': 'Segura123'})
    assert r.status_code == 302


@pytest.mark.parametrize('rol', ['Administrador', 'Funcionario', 'Visitante'])
def test_rol_enviado_en_el_registro_se_ignora(sistema, rol):
    client, ruta, _ = sistema
    assert client.post('/registro', data=solicitud(csrf_token=csrf(client), rol=rol)).status_code == 302
    assert cuenta(ruta)[1] == ['Visitante']
    with sqlite3.connect(ruta) as con:
        assert con.execute('SELECT rol_solicitado FROM solicitudes_cuenta').fetchall() == [('Por asignar',)]


def test_sin_rol_visitante_no_se_crea_nada(sistema):
    client, ruta, _ = sistema
    with sqlite3.connect(ruta) as con:
        con.execute("UPDATE roles SET estado='INACTIVO' WHERE nombre_rol='Visitante'")
    r = client.post('/registro', data=solicitud(csrf_token=csrf(client)))
    assert r.status_code == 503
    with sqlite3.connect(ruta) as con:
        assert con.execute('SELECT COUNT(*) FROM usuarios').fetchone()[0] == 1


@pytest.mark.parametrize('cambios, mensaje', [
    ({'confirmacion': 'Distinta123'}, 'no coinciden'),
    ({'contrasena': 'corta', 'confirmacion': 'corta'}, 'al menos 8'),
    ({'contrasena': 'soloLetras', 'confirmacion': 'soloLetras'}, 'letras y números'),
    ({'correo': 'sin-arroba'}, 'correo'),
    ({'nombre_usuario': 'con espacio'}, 'usuario'),
    ({'nombre_completo': ''}, 'nombre completo'),
    ({'nombre_completo': '<script>alert(1)</script>'}, 'solo puede tener letras'),
    ({'nombre_completo': 'Juan 123'}, 'solo puede tener letras'),
])
def test_validaciones(sistema, cambios, mensaje):
    client, ruta, _ = sistema
    r = client.post('/registro', data=solicitud(csrf_token=csrf(client), **cambios))
    assert r.status_code == 400 and mensaje in r.get_data(as_text=True)
    with sqlite3.connect(ruta) as con:
        assert con.execute('SELECT COUNT(*) FROM usuarios').fetchone()[0] == 1
        assert con.execute('SELECT COUNT(*) FROM solicitudes_cuenta').fetchone()[0] == 0


def test_duplicados_y_token(sistema):
    client, _, _ = sistema
    assert client.post('/registro', data=solicitud(csrf_token='malo')).status_code == 400
    assert client.post('/registro', data=solicitud(csrf_token=csrf(client), correo='admin@prueba.cr')).status_code == 409
    assert client.post('/registro', data=solicitud(csrf_token=csrf(client))).status_code == 302
    salir(client)
    r = client.post('/registro', data=solicitud(csrf_token=csrf(client), correo='otro@prueba.cr', identificacion='999999999'))
    assert r.status_code == 409 and 'nombre de usuario' in r.get_data(as_text=True)


def test_aprobar_cambia_el_rol_de_la_cuenta(sistema):
    client, ruta, servicio = sistema
    client.post('/registro', data=solicitud(csrf_token=csrf(client)))
    salir(client)
    como_admin(client)
    lista = client.get('/api/usuarios/solicitudes').json
    assert len(lista['solicitudes']) == 1 and 'Administrador' in lista['roles']
    sid = lista['solicitudes'][0]['id']
    r = api_post(client, f'/api/usuarios/solicitudes/{sid}/aprobar', json={'rol': 'Secretario'})
    assert r.status_code == 200 and r.json['rol'] == 'Secretario'
    assert 'Listado de residentes' in r.json['secciones'] and 'Mis horas extra' in r.json['secciones']
    (uid, _), roles = cuenta(ruta)
    assert roles == ['Secretario']  # reemplaza a Visitante
    with sqlite3.connect(ruta) as con:
        assert con.execute('SELECT estado, id_usuario_creado, rol_solicitado FROM solicitudes_cuenta').fetchone() == (
            'APROBADA', uid, 'Secretario')
        assert con.execute('SELECT COUNT(*) FROM usuarios').fetchone()[0] == 2  # no duplica la cuenta
    assert servicio.auditado
    assert api_post(client, f'/api/usuarios/solicitudes/{sid}/aprobar', json={}).status_code == 409
    lista = client.get('/api/usuarios/solicitudes').json
    assert lista['solicitudes'] == []
    (atendida,) = lista['atendidas']  # queda en el historial como aprobada, con lo que puede ver
    assert atendida['estado'] == 'APROBADA' and atendida['roles_actuales'] == ['Secretario']
    assert 'Listado de residentes' in atendida['secciones'] and atendida['resuelto_por'] == 'Admin'


def test_aprobar_exige_elegir_rol(sistema):
    client, ruta, _ = sistema
    client.post('/registro', data=solicitud(csrf_token=csrf(client)))
    salir(client)
    como_admin(client)
    sid = client.get('/api/usuarios/solicitudes').json['solicitudes'][0]['id']
    r = api_post(client, f'/api/usuarios/solicitudes/{sid}/aprobar', json={})
    assert r.status_code == 400 and 'Elija el rol' in r.json['error']
    assert cuenta(ruta)[1] == ['Visitante']


def test_rechazar_deja_visitante_y_avisa(sistema):
    client, ruta, servicio = sistema
    client.post('/registro', data=solicitud(csrf_token=csrf(client)))
    salir(client)
    como_admin(client)
    sid = client.get('/api/usuarios/solicitudes').json['solicitudes'][0]['id']
    servicio.permisos = {'usuarios.crear'}
    assert api_post(client, f'/api/usuarios/solicitudes/{sid}/aprobar', json={}).status_code == 403
    assert api_post(client, f'/api/usuarios/solicitudes/{sid}/rechazar', json={'observacion': 'No labora en la Fundación'}).status_code == 200
    assert cuenta(ruta)[1] == ['Visitante']
    lista = client.get('/api/usuarios/solicitudes').json
    assert lista['solicitudes'] == []  # ya no aparece como pendiente
    (atendida,) = lista['atendidas']
    assert atendida['estado'] == 'RECHAZADA' and atendida['observacion'] == 'No labora en la Fundación'
    assert atendida['roles_actuales'] == ['Visitante'] and atendida['secciones'] == ['Visitas y donaciones']
    salir(client)
    r = client.post('/login', data={'csrf_token': csrf(client, '/login'), 'usuario': 'persona.prueba', 'password': 'Segura123'})
    assert r.status_code == 302
    monkey = client.get('/api/usuarios/mi-solicitud').json['solicitud']
    assert monkey['estado'] == 'RECHAZADA' and monkey['observacion'] == 'No labora en la Fundación'
    salir(client)
    como_admin(client)
    servicio.permisos = set()
    assert client.get('/api/usuarios/solicitudes').status_code == 403


def test_solicitud_antigua_entra_como_visitante_y_luego_se_aprueba(sistema):
    client, ruta, _ = sistema
    with sqlite3.connect(ruta) as con:
        con.execute("""INSERT INTO solicitudes_cuenta (nombre_completo, identificacion, correo, nombre_usuario, contrasena,
            rol_solicitado) VALUES ('Antigua', '777777', 'antigua@prueba.cr', 'antigua', ?, 'Funcionario')""",
                    (generate_password_hash('Segura123'),))
    # Con otra contraseña no pasa nada.
    r = client.post('/login', data={'csrf_token': csrf(client, '/login'), 'usuario': 'antigua', 'password': 'Otra12345'})
    assert r.status_code == 401 and cuenta_existe(ruta, 'antigua') is False
    # Con su contraseña entra de una vez como Visitante y la solicitud queda enlazada.
    r = client.post('/login', data={'csrf_token': csrf(client, '/login'), 'usuario': 'antigua', 'password': 'Segura123'})
    assert r.status_code == 302 and cuenta(ruta, 'antigua')[1] == ['Visitante']
    assert client.get('/api/usuarios/mi-solicitud').json['solicitud']['estado'] == 'PENDIENTE'
    salir(client)
    como_admin(client)
    sid = client.get('/api/usuarios/solicitudes').json['solicitudes'][0]['id']
    assert api_post(client, f'/api/usuarios/solicitudes/{sid}/aprobar', json={}).status_code == 200
    assert cuenta(ruta, 'antigua')[1] == ['Funcionario']
    with sqlite3.connect(ruta) as con:
        assert con.execute("SELECT COUNT(*) FROM usuarios WHERE nombre_usuario='antigua'").fetchone()[0] == 1


def cuenta_existe(ruta, usuario):
    with sqlite3.connect(ruta) as con:
        return con.execute('SELECT COUNT(*) FROM usuarios WHERE nombre_usuario=?', (usuario,)).fetchone()[0] > 0


def test_roles_dinamicos_en_crear_usuario(sistema):
    client, _, _ = sistema
    como_admin(client)
    assert [r['nombre'] for r in client.get('/api/usuarios/roles').json['roles']] == ['Administrador', 'Funcionario', 'Secretario', 'Visitante']
    assert cuentas.validar_solicitud(solicitud(rol='SECRETARIO'))[0]['rol'] == cuentas.PUESTO_POR_ASIGNAR


def test_cuenta_inactiva_avisa_solo_con_la_contrasena_correcta(sistema):
    client, ruta, _ = sistema
    with sqlite3.connect(ruta) as con:
        con.execute("UPDATE usuarios SET estado = 'INACTIVO' WHERE nombre_usuario = 'admin'")
    r = client.post('/login', data={'csrf_token': csrf(client, '/login'), 'usuario': 'admin', 'password': 'Clave1234'})
    texto = r.get_data(as_text=True)
    assert r.status_code == 403 and 'Su cuenta ha sido inactivada. Por favor, contacte al administrador.' in texto
    r = client.post('/login', data={'csrf_token': csrf(client, '/login'), 'usuario': 'admin', 'password': 'Otra1234'})
    texto = r.get_data(as_text=True)
    assert r.status_code == 401 and 'Usuario o contraseña incorrectos.' in texto and 'inactivada' not in texto


def test_recuperar_usa_el_estilo_del_login_y_la_regla_real(sistema, monkeypatch):
    client, ruta, _ = sistema
    pagina = client.get('/recuperar').get_data(as_text=True)
    assert 'logo-fundacion' in pagina and 'fondo-login' in pagina  # mismo fondo y logo que el login
    enviados = []
    monkeypatch.setattr(auth, '_enviar_codigo_recuperacion', lambda correo, codigo: enviados.append(codigo))
    token = csrf(client, '/recuperar')
    r = client.post('/recuperar', data={'csrf_token': token, 'accion': 'enviar_codigo', 'correo': 'admin@prueba.cr'})
    texto = r.get_data(as_text=True)
    assert r.status_code == 200 and 'admin@prueba.cr' in texto
    assert f'Vence en {auth.MINUTOS_CODIGO} minutos' in texto and cuentas.REGLA_CONTRASENA in texto
    codigo = enviados[0]
    assert len(codigo) == auth.DIGITOS_CODIGO
    r = client.post('/recuperar', data={'csrf_token': token, 'accion': 'cambiar_contrasena', 'codigo': codigo,
                                        'contrasena': 'corta', 'confirmar_contrasena': 'corta'})
    assert r.status_code == 400 and 'al menos 8 caracteres' in r.get_data(as_text=True)
    # "Pedir otro código" vuelve al primer paso con el correo escrito.
    pagina = client.get('/recuperar?nuevo=1').get_data(as_text=True)
    assert 'Enviar código' in pagina and 'value="admin@prueba.cr"' in pagina
    r = client.post('/recuperar', data={'csrf_token': token, 'accion': 'enviar_codigo', 'correo': 'admin@prueba.cr'})
    r = client.post('/recuperar', data={'csrf_token': token, 'accion': 'cambiar_contrasena', 'codigo': enviados[-1],
                                        'contrasena': 'Nueva2026', 'confirmar_contrasena': 'Nueva2026'})
    assert r.status_code == 302
    r = client.post('/login', data={'csrf_token': csrf(client, '/login'), 'usuario': 'admin', 'password': 'Nueva2026'})
    assert r.status_code == 302


def test_recuperar_cuenta_inactiva_avisa(sistema):
    client, ruta, _ = sistema
    with sqlite3.connect(ruta) as con:
        con.execute("UPDATE usuarios SET estado = 'INACTIVO' WHERE nombre_usuario = 'admin'")
    token = csrf(client, '/recuperar')
    r = client.post('/recuperar', data={'csrf_token': token, 'accion': 'enviar_codigo', 'correo': 'admin@prueba.cr'})
    assert r.status_code == 403 and 'Su cuenta ha sido inactivada' in r.get_data(as_text=True)


# ------------------------------------------------------------------ seguridad

def test_el_codigo_de_recuperacion_no_viaja_en_la_cookie(sistema, monkeypatch):
    client, _, _ = sistema
    enviados = []
    monkeypatch.setattr(auth, '_enviar_codigo_recuperacion', lambda correo, codigo: enviados.append(codigo))
    token = csrf(client, '/recuperar')
    client.post('/recuperar', data={'csrf_token': token, 'accion': 'enviar_codigo', 'correo': 'admin@prueba.cr'})
    with client.session_transaction() as estado:
        assert enviados[0] not in str(dict(estado))


def test_el_codigo_se_bloquea_tras_cinco_intentos(sistema, monkeypatch):
    client, _, _ = sistema
    enviados = []
    monkeypatch.setattr(auth, '_enviar_codigo_recuperacion', lambda correo, codigo: enviados.append(codigo))
    token = csrf(client, '/recuperar')
    client.post('/recuperar', data={'csrf_token': token, 'accion': 'enviar_codigo', 'correo': 'admin@prueba.cr'})
    malo = '000000' if enviados[0] != '000000' else '111111'
    datos = {'csrf_token': token, 'accion': 'cambiar_contrasena', 'contrasena': 'Nueva2026', 'confirmar_contrasena': 'Nueva2026'}
    for _ in range(auth.INTENTOS_POR_CODIGO - 1):
        assert 'no es válido' in client.post('/recuperar', data=dict(datos, codigo=malo)).get_data(as_text=True)
    assert 'venció' in client.post('/recuperar', data=dict(datos, codigo=malo)).get_data(as_text=True)
    # Ni el código correcto sirve después del bloqueo.
    assert client.post('/recuperar', data=dict(datos, codigo=enviados[0])).status_code == 400


def test_recuperar_no_revela_si_el_correo_existe(sistema, monkeypatch):
    client, _, _ = sistema
    monkeypatch.setattr(auth, '_enviar_codigo_recuperacion', lambda correo, codigo: None)
    token = csrf(client, '/recuperar')
    existe = client.post('/recuperar', data={'csrf_token': token, 'accion': 'enviar_codigo', 'correo': 'admin@prueba.cr'})
    no_existe = client.post('/recuperar', data={'csrf_token': token, 'accion': 'enviar_codigo', 'correo': 'nadie@prueba.cr'})
    assert existe.status_code == no_existe.status_code == 200
    assert auth.MENSAJE_CODIGO_ENVIADO in no_existe.get_data(as_text=True)


def test_login_se_bloquea_tras_cinco_contrasenas_malas(sistema):
    client, _, _ = sistema
    for _ in range(5):
        r = client.post('/login', data={'csrf_token': csrf(client, '/login'), 'usuario': 'admin', 'password': 'Mala1234'})
        assert r.status_code == 401
    r = client.post('/login', data={'csrf_token': csrf(client, '/login'), 'usuario': 'admin', 'password': 'Mala1234'})
    assert r.status_code == 429 and 'Demasiados intentos' in r.get_data(as_text=True)


def test_escrituras_de_usuarios_exigen_token(sistema):
    client, _, _ = sistema
    como_admin(client)
    r = client.patch('/api/usuarios/1/estado', json={'activo': False})
    assert r.status_code == 403


@pytest.mark.parametrize('destino', ['//evil.com', '/\\evil.com', 'https://evil.com'])
def test_login_no_redirige_a_otros_sitios(sistema, destino):
    client, _, _ = sistema
    r = client.post('/login', data={'csrf_token': csrf(client, '/login'), 'usuario': 'admin',
                                    'password': 'Clave1234', 'next': destino})
    assert 'evil.com' not in r.headers.get('Location', '')


def modificar(client, uid, **cambios):
    with client.session_transaction() as estado:
        token = estado.setdefault('roles_csrf', 'token-de-prueba')
    datos = {'nombre_completo': 'Admin', 'identificacion': '100000000', 'correo': 'admin@prueba.cr',
             'nombre_usuario': 'admin', 'estado': 'Activo', 'rol': 'Administrador'} | cambios
    return client.put(f'/api/usuarios/{uid}', json=datos, headers={'X-CSRF-Token': token})


def test_editar_datos_conserva_todos_los_roles(sistema, monkeypatch):
    client, ruta, servicio = sistema
    servicio.permisos.add('usuarios.modificar')
    monkeypatch.setattr(usuarios_api, '_conservar_administrador', lambda conexion: None)
    como_admin(client)

    def roles(uid):
        with sqlite3.connect(ruta) as con:
            return sorted(f[0] for f in con.execute('SELECT id_rol FROM usuarios_roles WHERE id_usuario=?', (uid,)))

    with sqlite3.connect(ruta) as con:
        con.execute("INSERT INTO usuarios VALUES (9, 'Dos Roles', '900000000', 'dos@prueba.cr', NULL, 'dos.roles', 'x', 'ACTIVO')")
        con.executemany('INSERT INTO usuarios_roles VALUES (9, ?)', [(2,), (4,)])
    datos = dict(nombre_completo='Dos Roles', identificacion='900000000', correo='dos@prueba.cr', nombre_usuario='dos.roles')
    for rol in ('FUNCIONARIO', 'Antiguo', ''):  # mismas letras en mayúscula, rol inactivo que ya tenía, sin rol
        assert modificar(client, 9, **datos, rol=rol).status_code == 200
        assert roles(9) == [2, 4]
    assert modificar(client, 9, **datos, rol='Secretario').status_code == 200
    assert roles(9) == [3]


def test_usuarios_rechaza_datos_que_no_son_un_formulario(sistema):
    client, _, _ = sistema
    como_admin(client)
    assert api_post(client, '/api/usuarios', [1]).status_code == 400
    with client.session_transaction() as estado:
        token = estado['roles_csrf']
    assert client.patch('/api/usuarios/1/estado', json={}, headers={'X-CSRF-Token': token}).status_code == 400


def test_el_token_de_la_api_queda_listo_al_entrar(sistema):
    """Sin esto, las consultas en paralelo de la primera pantalla creaban tokens distintos."""
    client, _, _ = sistema
    como_admin(client)
    with client.session_transaction() as estado:
        primero = estado['roles_csrf']
    client.get('/api/usuarios/roles')
    with client.session_transaction() as estado:
        assert estado['roles_csrf'] == primero


def test_identificacion_y_nombre_validos():
    import cuentas
    for valida in ('118320284', '1-1832-0284', '155812430716'):
        assert cuentas.PATRON_IDENTIFICACION.match(valida)
    for mala in ('abc', '<b>1</b>', '12345678', '1234567890123'):
        assert not cuentas.PATRON_IDENTIFICACION.match(mala)
    assert cuentas.error_nombre('<script>alert(1)</script>') and not cuentas.error_nombre('José Núñez-Mora')


def test_eliminar_usuario_con_permiso_y_sin_borrarse_a_si_mismo(sistema, monkeypatch):
    client, ruta, servicio = sistema
    monkeypatch.setattr(usuarios_api, '_conservar_administrador', lambda conexion: None)
    como_admin(client)
    with client.session_transaction() as estado:
        estado['roles_csrf'] = 'token'
    with sqlite3.connect(ruta) as con:
        con.execute("INSERT INTO usuarios VALUES (9, 'Sin Uso', '900000000', 'x@prueba.cr', NULL, 'sin.uso', 'x', 'ACTIVO')")
        con.execute('INSERT INTO usuarios_roles VALUES (9, 5)')
    borrar = lambda uid: client.delete(f'/api/usuarios/{uid}', headers={'X-CSRF-Token': 'token'}).status_code
    assert borrar(9) == 403  # sin permiso
    servicio.permisos.add('usuarios.desactivar')
    assert borrar(1) == 409 and borrar(99) == 404
    assert borrar(9) == 200
    with sqlite3.connect(ruta) as con:
        assert con.execute('SELECT COUNT(*) FROM usuarios WHERE id_usuario = 9').fetchone()[0] == 0
        assert con.execute('SELECT COUNT(*) FROM usuarios_roles WHERE id_usuario = 9').fetchone()[0] == 0
    assert 'ELIMINAR_USUARIO' in servicio.auditado

"""Página web pública de la Fundación y su administración.

Público (sin iniciar sesión): información institucional, noticias, servicios, galería,
contacto (con formulario de consultas) y cómo donar.
Administración (con permisos): editar cada sección y leer los mensajes recibidos.
"""
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import json
import re
import secrets

import oracledb
from flask import Blueprint, current_app, jsonify, request, send_from_directory, session

from conexion import obtener_conexion
from HorasExtra.api import db, protected, permit
from roles.api import body
from roles.service import DomainError, rows
from seguridad import LimiteIntentos, ip_cliente
from Visitantes.api import guardar_imagen, borrar_imagen

bp = Blueprint('sitio', __name__, url_prefix='/api/sitio')
TZ = ZoneInfo('America/Costa_Rica')
CARPETA_IMAGENES = Path(__file__).resolve().parent.parent / 'uploads' / 'sitio'
PATRON_IMAGEN = re.compile(r'[0-9a-f]{32}\.(jpg|png)')
PATRON_CORREO = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
LIMITE_CONTACTO = LimiteIntentos(maximo=5, segundos=3600)

# Tipos de publicación y el prefijo de sus permisos.
TIPOS = {'NOTICIA': 'noticias', 'SERVICIO': 'servicios', 'GALERIA': 'galeria'}
MAX_ITEMS_PUBLICOS = {'NOTICIA': 12, 'SERVICIO': 30, 'GALERIA': 48}

# Secciones de texto: campos permitidos (largo máximo) y permiso que las edita.
SECCIONES = {
    'institucional': ('contenido.institucional', {
        'lema': 150, 'quienes_somos': 2000, 'mision': 1000, 'vision': 1000, 'historia': 3000, 'valores': 1000}),
    'contacto': ('contenido.institucional', {
        'direccion': 250, 'mapa': 500, 'telefono': 40, 'whatsapp': 40, 'correo': 150, 'horario': 200,
        'facebook': 300, 'instagram': 300}),
    'donar': ('contenido.donaciones', {
        'texto': 1500, 'sinpe': 40, 'sinpe_nombre': 120, 'banco': 80, 'cuenta_iban': 40, 'titular': 120,
        'cedula_juridica': 30, 'especie': 1500}),
}
PREDETERMINADO = {
    'institucional': {
        'lema': 'Cuidado, dignidad y hogar',
        'quienes_somos': 'La Fundación María es un hogar para personas adultas mayores en Santo Domingo de Heredia. '
                         'Brindamos cuidado, compañía y atención integral para que cada residente viva con dignidad.',
        'mision': '', 'vision': '', 'historia': '', 'valores': ''},
    'contacto': {'direccion': 'Santo Domingo de Heredia, Costa Rica', 'mapa': '', 'telefono': '', 'whatsapp': '',
                 'correo': '', 'horario': '', 'facebook': '', 'instagram': ''},
    'donar': {'texto': 'Su aporte nos ayuda a brindar alimentación, medicamentos y cuidado diario a nuestros residentes.',
              'sinpe': '', 'sinpe_nombre': '', 'banco': '', 'cuenta_iban': '', 'titular': '', 'cedula_juridica': '',
              'especie': ''},
}


def now():
    return datetime.now(TZ).replace(tzinfo=None)


@contextmanager
def db_publico():
    """Conexión de solo lectura/escritura mínima para visitantes sin cuenta."""
    con = obtener_conexion()
    try:
        with con.cursor() as cur:
            yield cur
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


# ------------------------------------------------------------------ utilidades

def _leer(v):
    if hasattr(v, 'read'):
        return v.read()
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


def serial(fila):
    return {k: _leer(v) for k, v in fila.items()}


def _texto(data, clave, maximo, etiqueta, requerido=False, minimo=0):
    valor = data.get(clave, '')
    if valor is None:
        valor = ''
    if not isinstance(valor, str):
        raise DomainError(f'Revise el campo {etiqueta}.')
    valor = valor.strip()
    if requerido and not valor:
        raise DomainError(f'Complete el campo {etiqueta}.')
    if valor and len(valor) < minimo:
        raise DomainError(f'El campo {etiqueta} es muy corto.')
    if len(valor) > maximo:
        raise DomainError(f'El campo {etiqueta} admite máximo {maximo} caracteres.')
    return valor


REDES = {'facebook': 'facebook.com', 'instagram': 'instagram.com'}


def _enlace(valor, etiqueta):
    """Acepta lo que la gente suele escribir y lo convierte en un enlace https://.

    Ejemplos: "facebook.com/fundacion" -> "https://facebook.com/fundacion";
    "@fundacion" o "fundacion" en Instagram -> "https://instagram.com/fundacion".
    """
    valor = (valor or '').strip()
    if not valor:
        return ''
    if re.match(r'^http://', valor, re.I):
        valor = 'https://' + valor[7:]
    if not re.match(r'^https://', valor, re.I):
        if re.match(r'^(www\.)?[\w-]+(\.[\w-]+)+(/|$)', valor):
            valor = 'https://' + valor
        elif etiqueta in REDES and re.fullmatch(r'@?[\w.\-]{1,100}', valor):
            valor = f'https://{REDES[etiqueta]}/{valor.lstrip("@")}'
        else:
            raise DomainError(f'Revise el enlace de {etiqueta}: copie la dirección completa de la página '
                              f'(por ejemplo https://{REDES.get(etiqueta, "maps.app.goo.gl")}/...).')
    if re.search(r'\s', valor):
        raise DomainError(f'El enlace de {etiqueta} no puede tener espacios.')
    return valor


def leer_secciones(cur):
    datos = {clave: dict(valores) for clave, valores in PREDETERMINADO.items()}
    for fila in rows(cur, 'SELECT clave, valor FROM fm_sitio_config'):
        if fila['clave'] in datos:
            try:
                guardado = json.loads(_leer(fila['valor']) or '{}')
            except ValueError:
                guardado = {}
            datos[fila['clave']].update({k: v for k, v in guardado.items() if k in datos[fila['clave']]})
    return datos


def serial_item(fila):
    datos = serial(fila)
    nombre = datos.pop('imagen', None)
    datos['imagen'] = f"/api/sitio/imagen/{nombre}" if nombre else None
    if datos.get('fecha_publicacion'):
        datos['fecha_publicacion'] = str(datos['fecha_publicacion'])[:10]
    return datos


def validar_item(data, tipo):
    titulo = _texto(data, 'titulo', 150, 'título', requerido=tipo != 'GALERIA', minimo=3)
    texto = _texto(data, 'texto', 4000, 'texto', requerido=tipo == 'NOTICIA')
    fecha = data.get('fecha_publicacion') or now().date().isoformat()
    try:
        fecha = date.fromisoformat(str(fecha)[:10])
    except ValueError:
        raise DomainError('Ingrese una fecha de publicación válida.') from None
    try:
        orden = int(data.get('orden') or 0)
    except (TypeError, ValueError):
        raise DomainError('El orden debe ser un número.') from None
    return dict(titulo=titulo or None, texto=texto or None, fecha_publicacion=fecha, orden=max(0, min(orden, 9999)))


def _permiso_item(actor, tipo, accion):
    permit(actor, f'{TIPOS[tipo]}.{accion}')


# ------------------------------------------------------------------ público

@bp.errorhandler(oracledb.Error)
def fallo(error):
    current_app.logger.exception('Error Oracle en la página web')
    return jsonify(error='La información no está disponible en este momento. Intente más tarde.'), 503


@bp.get('/publico')
def publico():
    session.setdefault('sitio_csrf', secrets.token_urlsafe(24))
    with db_publico() as cur:
        secciones = leer_secciones(cur)
        items = rows(cur, """SELECT id_item, tipo, titulo, texto, imagen, fecha_publicacion, orden FROM fm_sitio_items
            WHERE estado = 'ACTIVO' AND fecha_publicacion <= :hoy
            ORDER BY tipo, orden, fecha_publicacion DESC, id_item DESC""", hoy=now().date())
    por_tipo = {t: [] for t in TIPOS}
    for fila in items:
        if len(por_tipo[fila['tipo']]) < MAX_ITEMS_PUBLICOS[fila['tipo']]:
            por_tipo[fila['tipo']].append(serial_item(fila))
    por_tipo['NOTICIA'].sort(key=lambda i: (i['fecha_publicacion'] or '', i['id_item']), reverse=True)
    return jsonify(csrf=session['sitio_csrf'], **secciones, noticias=por_tipo['NOTICIA'],
                   servicios=por_tipo['SERVICIO'], galeria=por_tipo['GALERIA'])


@bp.get('/imagen/<nombre>')
def imagen(nombre):
    if not PATRON_IMAGEN.fullmatch(nombre) or not (CARPETA_IMAGENES / nombre).exists():
        return jsonify(error='Imagen no encontrada.'), 404
    respuesta = send_from_directory(CARPETA_IMAGENES, nombre, max_age=86400)
    respuesta.headers['X-Content-Type-Options'] = 'nosniff'
    respuesta.headers['Cache-Control'] = 'public, max-age=86400'
    return respuesta


@bp.post('/contacto')
def contacto():
    """Formulario de contacto del sitio público. Protegido con token, campo trampa y límite por IP."""
    esperado = session.get('sitio_csrf', '')
    if not esperado or not secrets.compare_digest(esperado.encode(), request.headers.get('X-CSRF-Token', '').encode()):
        raise DomainError('Recargue la página e intente de nuevo.', 403)
    data = body()
    if data.get('sitio_web'):  # campo trampa invisible: solo lo llenan los robots
        return jsonify(ok=True)
    clave = 'contacto:' + ip_cliente()
    if LIMITE_CONTACTO.bloqueado(clave):
        raise DomainError('Ya recibimos varios mensajes desde esta conexión. Intente más tarde.', 429)
    nombre = _texto(data, 'nombre', 120, 'nombre', requerido=True, minimo=3)
    correo = _texto(data, 'correo', 150, 'correo').lower()
    telefono = _texto(data, 'telefono', 20, 'teléfono')
    if not correo and not telefono:
        raise DomainError('Deje un correo o un teléfono para poder responderle.')
    if correo and not PATRON_CORREO.match(correo):
        raise DomainError('Escriba un correo válido.')
    if telefono and not re.fullmatch(r'[0-9+\s-]{8,20}', telefono):
        raise DomainError('Escriba un teléfono válido.')
    asunto = _texto(data, 'asunto', 120, 'asunto') or 'Consulta general'
    mensaje = _texto(data, 'mensaje', 2000, 'mensaje', requerido=True, minimo=10)
    with db_publico() as cur:
        cur.execute("""INSERT INTO fm_sitio_consultas (nombre, correo, telefono, asunto, mensaje, fecha)
            VALUES (:nombre, :correo, :telefono, :asunto, :mensaje, :fecha)""",
                    nombre=nombre, correo=correo or None, telefono=telefono or None, asunto=asunto,
                    mensaje=mensaje, fecha=now())
    LIMITE_CONTACTO.fallo(clave)  # cuenta los mensajes enviados
    return jsonify(ok=True), 201


# ------------------------------------------------------------------ administración

def _permisos_sitio(actor):
    return {c for c in actor['permisos'] if c.split('.')[0] in ('contenido', 'noticias', 'servicios', 'galeria', 'consultas')}


@bp.get('/gestion')
@protected
def gestion():
    with db() as (cur, actor):
        propios = _permisos_sitio(actor)
        if not propios:
            raise DomainError('No tiene permiso para administrar la página web.', 403)
        session.setdefault('roles_csrf', secrets.token_urlsafe(32))
        items = rows(cur, """SELECT i.*, u.nombre_completo AS autor FROM fm_sitio_items i
            LEFT JOIN usuarios u ON u.id_usuario = i.creado_por
            ORDER BY i.tipo, i.estado, i.orden, i.fecha_publicacion DESC, i.id_item DESC""")
        consultas = []
        if 'consultas.consultar' in propios:
            consultas = [serial(c) for c in rows(cur, """SELECT c.*, u.nombre_completo AS atendida_por_nombre
                FROM fm_sitio_consultas c LEFT JOIN usuarios u ON u.id_usuario = c.atendida_por
                ORDER BY CASE WHEN c.estado = 'NUEVA' THEN 0 ELSE 1 END, c.fecha DESC""")]
        return jsonify(csrf=session['roles_csrf'], permisos=sorted(propios), **leer_secciones(cur),
                       items=[serial_item(i) for i in items], consultas=consultas)


@bp.put('/seccion/<clave>')
@protected
def guardar_seccion(clave):
    if clave not in SECCIONES:
        raise DomainError('Sección no válida.', 404)
    permiso, campos = SECCIONES[clave]
    data = body()
    valores = {campo: _texto(data, campo, maximo, campo.replace('_', ' ')) for campo, maximo in campos.items()}
    if clave == 'contacto':
        for campo in ('mapa', 'facebook', 'instagram'):
            valores[campo] = _enlace(valores[campo], campo)
        if valores['correo'] and not PATRON_CORREO.match(valores['correo']):
            raise DomainError('Escriba un correo de contacto válido.')
    with db(write=True) as (cur, actor):
        permit(actor, permiso)
        texto = json.dumps(valores, ensure_ascii=False)
        cur.execute('UPDATE fm_sitio_config SET valor = :valor, actualizado_por = :actor, fecha_actualizacion = :ahora '
                    'WHERE clave = :clave', valor=texto, actor=actor['id_usuario'], ahora=now(), clave=clave)
        if not cur.rowcount:
            cur.execute('INSERT INTO fm_sitio_config (clave, valor, actualizado_por, fecha_actualizacion) '
                        'VALUES (:clave, :valor, :actor, :ahora)', clave=clave, valor=texto, actor=actor['id_usuario'], ahora=now())
    return jsonify(ok=True)


@bp.post('/items')
@protected
def crear_item():
    data = body()
    tipo = data.get('tipo')
    if tipo not in TIPOS:
        raise DomainError('Tipo de publicación no válido.')
    valores = validar_item(data, tipo)
    if tipo == 'GALERIA' and not data.get('imagen'):
        raise DomainError('Seleccione la foto para la galería.')
    with db(write=True) as (cur, actor):
        _permiso_item(actor, tipo, 'crear')
        nombre = guardar_imagen(data.get('imagen'), CARPETA_IMAGENES)
        try:
            out = cur.var(oracledb.NUMBER)
            cur.execute("""INSERT INTO fm_sitio_items (tipo, titulo, texto, imagen, fecha_publicacion, orden, creado_por)
                VALUES (:tipo, :titulo, :texto, :imagen, :fecha_publicacion, :orden, :actor) RETURNING id_item INTO :out""",
                        tipo=tipo, imagen=nombre, actor=actor['id_usuario'], out=out, **valores)
        except Exception:
            borrar_imagen(nombre, CARPETA_IMAGENES)
            raise
        return jsonify(ok=True, id=int(out.getvalue()[0])), 201


def _item(cur, iid):
    filas = rows(cur, 'SELECT * FROM fm_sitio_items WHERE id_item = :id', id=iid)
    if not filas:
        raise DomainError('La publicación ya no existe.', 404)
    return filas[0]


@bp.put('/items/<int:iid>')
@protected
def editar_item(iid):
    data = body()
    anterior = None
    with db(write=True) as (cur, actor):
        item = _item(cur, iid)
        _permiso_item(actor, item['tipo'], 'modificar')
        valores = validar_item(data, item['tipo'])
        imagen = item['imagen']
        nueva = None
        if data.get('imagen'):
            nueva = guardar_imagen(data['imagen'], CARPETA_IMAGENES)
            anterior, imagen = item['imagen'], nueva
        elif data.get('quitar_imagen') and item['tipo'] != 'GALERIA':
            anterior, imagen = item['imagen'], None
        try:
            cur.execute("""UPDATE fm_sitio_items SET titulo = :titulo, texto = :texto, fecha_publicacion = :fecha_publicacion,
                    orden = :orden, imagen = :imagen WHERE id_item = :id""", imagen=imagen, id=iid, **valores)
        except Exception:
            borrar_imagen(nueva, CARPETA_IMAGENES)
            raise
    borrar_imagen(anterior, CARPETA_IMAGENES)
    return jsonify(ok=True)


@bp.post('/items/<int:iid>/estado')
@protected
def cambiar_estado_item(iid):
    estado = body().get('estado')
    if estado not in ('ACTIVO', 'INACTIVO'):
        raise DomainError('Estado no válido.')
    with db(write=True) as (cur, actor):
        item = _item(cur, iid)
        _permiso_item(actor, item['tipo'], 'desactivar' if estado == 'INACTIVO' else 'modificar')
        cur.execute('UPDATE fm_sitio_items SET estado = :estado WHERE id_item = :id', estado=estado, id=iid)
    return jsonify(ok=True)


@bp.post('/consultas/<int:cid>/atendida')
@protected
def atender_consulta(cid):
    with db(write=True) as (cur, actor):
        permit(actor, 'consultas.consultar')
        cur.execute("""UPDATE fm_sitio_consultas SET estado = 'ATENDIDA', atendida_por = :actor, fecha_atencion = :ahora
            WHERE id_consulta = :id AND estado = 'NUEVA'""", actor=actor['id_usuario'], ahora=now(), id=cid)
        if not cur.rowcount:
            raise DomainError('El mensaje no existe o ya fue atendido.', 409)
    return jsonify(ok=True)


def init_app(app):
    app.register_blueprint(bp)

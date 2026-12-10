"""API de visitas y donaciones de visitantes (/api/visitantes).

- El visitante (rol Visitante) solicita visitas a un residente y ofrece donaciones.
  Solo ve lo suyo; nunca ve datos de los residentes.
- Secretaría (residentes.visitas.gestionar) confirma o rechaza visitas y define el
  horario de visitas.
- Administración (donaciones.crear) marca una donación ofrecida como recibida; en ese
  momento se registra en Control de donaciones con su historial.
Igual que los demás módulos, cada operación valida el permiso en Oracle al ejecutarse
y las escrituras exigen el token CSRF.
"""
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from functools import wraps
import base64
import re
import secrets
import uuid
from pathlib import Path
import unicodedata
from zoneinfo import ZoneInfo

import oracledb
from flask import Blueprint, current_app, jsonify, request, session

from conexion import obtener_conexion
from roles.api import actor_id, body, service
from roles.service import DomainError, one, rows

bp = Blueprint('visitantes', __name__, url_prefix='/api/visitantes')
TZ = ZoneInfo('America/Costa_Rica')

SOLICITAR_VISITA = 'visitas.propias.solicitar'
OFRECER_DONACION = 'donaciones.propias.ofrecer'
GESTIONAR_VISITAS = 'residentes.visitas.gestionar'
GESTIONAR_DONACIONES = 'donaciones.crear'

RELACIONES = ('Hijo', 'Nieto', 'Familiar', 'Amigo', 'Voluntario', 'Otro')
METODOS_DINERO = ('SINPE Móvil', 'Transferencia', 'Efectivo')
DIAS_ANTICIPACION_VISITA = 60
DIAS_ANTICIPACION_DONACION = 90
MAX_PENDIENTES = 5
MAX_SUGERENCIAS = 100
ESTADOS_RESIDENTE_FUERA = ('INACTIVO', 'INACTIVA', 'EGRESADO', 'EGRESADA', 'FALLECIDO', 'FALLECIDA', 'DADO DE ALTA')


def now():
    return datetime.now(TZ).replace(tzinfo=None)


@contextmanager
def db(write=False):
    con = obtener_conexion()
    try:
        with con.cursor() as cur:
            if write:
                cur.execute('LOCK TABLE roles, usuarios_roles, roles_permisos, usuarios IN EXCLUSIVE MODE WAIT 5')
            actor = service().actor(cur, actor_id())
            yield cur, actor
        if write:
            con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def protected(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        actor_id()
        if request.method not in ('GET', 'HEAD', 'OPTIONS'):
            expected = session.get('roles_csrf', '')
            given = request.headers.get('X-CSRF-Token', '')
            if not expected or not secrets.compare_digest(expected.encode(), given.encode()):
                raise DomainError('Recargue la página para renovar su sesión.', 403)
        return fn(*args, **kwargs)
    return wrapped


def permit(actor, *codes):
    if not set(codes) & actor['permisos']:
        raise DomainError('No tiene permiso para realizar esta acción.', 403)


# ------------------------------------------------------------------ validación

def texto(data, clave, etiqueta, minimo, maximo, requerido=True):
    valor = data.get(clave, '')
    if valor is None:
        valor = ''
    if not isinstance(valor, str):
        raise DomainError(f'{etiqueta}: valor inválido.')
    valor = valor.strip()
    if not valor and not requerido:
        return None
    if not minimo <= len(valor) <= maximo:
        raise DomainError(f'{etiqueta}: escriba entre {minimo} y {maximo} caracteres.')
    return valor


def leer_fecha(valor, etiqueta):
    if not isinstance(valor, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', valor):
        raise DomainError(f'{etiqueta}: seleccione una fecha válida.')
    try:
        return date.fromisoformat(valor)
    except ValueError:
        raise DomainError(f'{etiqueta}: seleccione una fecha válida.') from None


def leer_hora(valor, etiqueta):
    if not isinstance(valor, str) or not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', valor):
        raise DomainError(f'{etiqueta}: seleccione una hora válida.')
    return valor


def horario(cur):
    try:
        h = one(cur, '''SELECT hora_inicio, hora_fin, max_personas, dias, indicaciones, fecha_actualizacion
            FROM fm_visitas_horario WHERE id_horario = 1''')
    except DomainError:
        raise DomainError('Falta preparar el horario de visitas. Reinicie el sistema.', 503) from None
    return {
        'hora_inicio': h['hora_inicio'],
        'hora_fin': h['hora_fin'],
        'max_personas': int(h['max_personas']),
        'dias': [int(d) for d in h['dias'].split(',') if d != ''],
        'indicaciones': h['indicaciones'] or '',
    }


def validar_visita(data, cur):
    h = horario(cur)
    hoy = now()
    residente = texto(data, 'residente', 'Nombre del residente', 3, 120)
    relacion = data.get('relacion')
    if relacion not in RELACIONES:
        raise DomainError('Seleccione su relación con el residente.')
    fecha = leer_fecha(data.get('fecha'), 'Fecha de la visita')
    if fecha < hoy.date():
        raise DomainError('La fecha de la visita no puede ser en el pasado.')
    if fecha > hoy.date() + timedelta(days=DIAS_ANTICIPACION_VISITA):
        raise DomainError(f'Puede programar visitas hasta con {DIAS_ANTICIPACION_VISITA} días de anticipación.')
    if fecha.weekday() not in h['dias']:
        raise DomainError('Ese día no hay horario de visitas. Escoja otro día.')
    hora = leer_hora(data.get('hora'), 'Hora de la visita')
    if not h['hora_inicio'] <= hora < h['hora_fin']:
        raise DomainError(f"El horario de visitas es de {h['hora_inicio']} a {h['hora_fin']}.")
    if fecha == hoy.date() and hora <= hoy.strftime('%H:%M'):
        raise DomainError('Esa hora ya pasó. Escoja una hora más tarde.')
    personas = data.get('personas')
    if type(personas) is not int or not 1 <= personas <= h['max_personas']:
        raise DomainError(f"Indique cuántas personas visitarán (de 1 a {h['max_personas']}).")
    nota = texto(data, 'nota', 'Nota', 0, 300, requerido=False)
    return dict(residente=residente, relacion=relacion, fecha=fecha, hora=hora, personas=personas, nota=nota)


def validar_donacion(data):
    hoy = now().date()
    tipo = data.get('tipo')
    if tipo not in ('MONETARIA', 'MATERIAL'):
        raise DomainError('Seleccione si donará dinero o artículos.')
    monto = None
    if tipo == 'MONETARIA':
        try:
            monto = Decimal(str(data.get('monto', '')))
            if not monto.is_finite() or monto <= 0 or monto >= Decimal('1000000000') \
                    or monto != monto.quantize(Decimal('.01')):
                raise ValueError()
        except (ValueError, InvalidOperation):
            raise DomainError('Escriba un monto mayor a cero, con máximo dos decimales.') from None
        metodo = data.get('metodo')
        if metodo not in METODOS_DINERO:
            raise DomainError('Seleccione cómo hará la donación.')
        descripcion = texto(data, 'descripcion', 'Comentario', 0, 1000, requerido=False)
    else:
        metodo = 'Entrega física'
        descripcion = texto(data, 'descripcion', 'Artículos que donará', 3, 1000)
    fecha = leer_fecha(data.get('fecha_entrega'), 'Fecha de entrega')
    if fecha < hoy or fecha > hoy + timedelta(days=DIAS_ANTICIPACION_DONACION):
        raise DomainError(f'La fecha de entrega debe estar entre hoy y los próximos {DIAS_ANTICIPACION_DONACION} días.')
    return dict(tipo=tipo, monto=monto, descripcion=descripcion, metodo=metodo, fecha_entrega=fecha)


def serial(fila):
    salida = {}
    for clave, valor in fila.items():
        if hasattr(valor, 'read'):
            valor = valor.read()
        if isinstance(valor, datetime):
            valor = valor.isoformat(timespec='minutes')
        elif isinstance(valor, date):
            valor = valor.isoformat()
        elif isinstance(valor, Decimal):
            valor = float(valor)
        salida[clave] = valor
    if isinstance(salida.get('fecha'), str):
        salida['fecha'] = salida['fecha'][:10]
    if isinstance(salida.get('fecha_entrega'), str):
        salida['fecha_entrega'] = salida['fecha_entrega'][:10]
    return salida


@bp.errorhandler(oracledb.Error)
def oracle_error(error):
    code = getattr(error.args[0], 'code', 0) if error.args else 0
    current_app.logger.error('Visitantes: código %s; detalle: %s', code, str(error))
    if code in (54, 60, 30006):
        return jsonify(error='Hay otra operación en curso. Intente nuevamente.'), 409
    if code in (904, 942):
        return jsonify(error='Falta preparar visitas y donaciones en Oracle. Reinicie el sistema.'), 503
    return jsonify(error='No se pudo completar la operación. Revise la conexión.'), 503


@bp.after_request
def no_cache(response):
    response.headers['Cache-Control'] = 'no-store'
    return response


# ----------------------------------------------------------------------- sesión

@bp.get('/sesion')
@protected
def identidad():
    with db() as (cur, actor):
        session.setdefault('roles_csrf', secrets.token_urlsafe(32))
        p = actor['permisos']
        return jsonify(
            csrf=session['roles_csrf'],
            nombre=actor['nombre_completo'],
            solicita_visitas=SOLICITAR_VISITA in p,
            ofrece_donaciones=OFRECER_DONACION in p,
            gestiona_visitas=GESTIONAR_VISITAS in p,
            gestiona_donaciones=GESTIONAR_DONACIONES in p,
            horario=horario(cur),
            relaciones=list(RELACIONES),
            metodos=list(METODOS_DINERO),
            hoy=now().date().isoformat(),
            max_visita=(now().date() + timedelta(days=DIAS_ANTICIPACION_VISITA)).isoformat(),
            max_donacion=(now().date() + timedelta(days=DIAS_ANTICIPACION_DONACION)).isoformat(),
        )


# ------------------------------------------------------ sugerencias de residentes

@bp.get('/residentes')
@protected
def buscar_residentes():
    """Nombres de los residentes activos, para elegir a quién se visita.

    Por privacidad devuelve solo el nombre (ningún otro dato del residente).
    """
    texto_buscado = ' '.join((request.args.get('q') or '').split())[:60]
    with db() as (cur, actor):
        permit(actor, SOLICITAR_VISITA, GESTIONAR_VISITAS)
        # Sin tildes y en mayúsculas en ambos lados: "maria" encuentra "María".
        texto_buscado = ''.join(c for c in unicodedata.normalize('NFD', texto_buscado.upper())
                                if unicodedata.category(c) != 'Mn' or c == '\u0303')
        texto_buscado = unicodedata.normalize('NFC', texto_buscado)
        try:
            encontrados = rows(cur, f'''SELECT nombre_completo FROM adultos_mayores
                WHERE TRANSLATE(UPPER(nombre_completo), 'ÁÉÍÓÚÜ', 'AEIOUU') LIKE :patron ESCAPE '\\'
                  AND UPPER(NVL(estado, 'ACTIVO')) NOT IN ({', '.join(f"'{e}'" for e in ESTADOS_RESIDENTE_FUERA)})
                ORDER BY nombre_completo FETCH FIRST {MAX_SUGERENCIAS} ROWS ONLY''',
                               patron='%' + texto_buscado.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%')
        except oracledb.Error as error:
            code = getattr(error.args[0], 'code', 0) if error.args else 0
            if code in (904, 942):  # El módulo de residentes todavía no tiene su tabla.
                return jsonify(items=[])
            raise
        return jsonify(items=[r['nombre_completo'] for r in encontrados])


# ------------------------------------------------------------ visitas propias

@bp.get('/visitas')
@protected
def mis_visitas():
    with db() as (cur, actor):
        permit(actor, SOLICITAR_VISITA)
        items = rows(cur, '''SELECT id_visita, residente, relacion, fecha, hora, personas, nota, estado,
                fecha_solicitud, respuesta FROM fm_visitas WHERE id_usuario = :u
            ORDER BY fecha DESC, hora DESC, id_visita DESC''', u=actor['id_usuario'])
        return jsonify(items=[serial(i) for i in items])


@bp.post('/visitas')
@protected
def solicitar_visita():
    data = body()
    with db(True) as (cur, actor):
        permit(actor, SOLICITAR_VISITA)
        datos = validar_visita(data, cur)
        pendientes = one(cur, """SELECT COUNT(*) AS n FROM fm_visitas
            WHERE id_usuario = :u AND estado = 'PENDIENTE'""", u=actor['id_usuario'])['n']
        if int(pendientes) >= MAX_PENDIENTES:
            raise DomainError(f'Tiene {MAX_PENDIENTES} visitas esperando confirmación. Espere la respuesta de Secretaría.', 409)
        repetida = rows(cur, """SELECT 1 FROM fm_visitas WHERE id_usuario = :u AND fecha = :f
            AND estado IN ('PENDIENTE', 'CONFIRMADA') AND UPPER(residente) = UPPER(:r)""",
                        u=actor['id_usuario'], f=datos['fecha'], r=datos['residente'])
        if repetida:
            raise DomainError('Ya tiene una visita para ese residente en esa fecha.', 409)
        cur.execute('''INSERT INTO fm_visitas (id_usuario, residente, relacion, fecha, hora, personas, nota, estado, fecha_solicitud)
            VALUES (:u, :residente, :relacion, :fecha, :hora, :personas, :nota, 'PENDIENTE', :ahora)''',
                    u=actor['id_usuario'], ahora=now(), **datos)
        return jsonify(ok=True), 201


@bp.post('/visitas/<int:vid>/cancelar')
@protected
def cancelar_visita(vid):
    with db(True) as (cur, actor):
        permit(actor, SOLICITAR_VISITA)
        v = one(cur, 'SELECT id_usuario, estado, fecha FROM fm_visitas WHERE id_visita = :id FOR UPDATE', id=vid)
        if int(v['id_usuario']) != int(actor['id_usuario']):
            raise DomainError('Solo puede cancelar sus propias visitas.', 403)
        fecha = v['fecha'].date() if isinstance(v['fecha'], datetime) else v['fecha']
        if v['estado'] not in ('PENDIENTE', 'CONFIRMADA') or fecha < now().date():
            raise DomainError('Esta visita ya no se puede cancelar.', 409)
        cur.execute("UPDATE fm_visitas SET estado = 'CANCELADA', fecha_resolucion = :ahora WHERE id_visita = :id",
                    ahora=now(), id=vid)
        return jsonify(ok=True)


# --------------------------------------------------------- donaciones propias

@bp.get('/donaciones')
@protected
def mis_donaciones():
    with db() as (cur, actor):
        permit(actor, OFRECER_DONACION)
        items = rows(cur, '''SELECT id_ofrecimiento, tipo, monto, descripcion, metodo, fecha_entrega, estado,
                fecha_solicitud, respuesta FROM fm_ofrecimientos WHERE id_usuario = :u
            ORDER BY fecha_solicitud DESC, id_ofrecimiento DESC''', u=actor['id_usuario'])
        return jsonify(items=[serial(i) for i in items])


@bp.post('/donaciones')
@protected
def ofrecer_donacion():
    datos = validar_donacion(body())
    with db(True) as (cur, actor):
        permit(actor, OFRECER_DONACION)
        pendientes = one(cur, """SELECT COUNT(*) AS n FROM fm_ofrecimientos
            WHERE id_usuario = :u AND estado = 'PENDIENTE'""", u=actor['id_usuario'])['n']
        if int(pendientes) >= MAX_PENDIENTES:
            raise DomainError(f'Tiene {MAX_PENDIENTES} donaciones esperando confirmación. Espere la respuesta de Administración.', 409)
        cur.execute('''INSERT INTO fm_ofrecimientos (id_usuario, tipo, monto, descripcion, metodo, fecha_entrega, estado, fecha_solicitud)
            VALUES (:u, :tipo, :monto, :descripcion, :metodo, :fecha_entrega, 'PENDIENTE', :ahora)''',
                    u=actor['id_usuario'], ahora=now(), **datos)
        return jsonify(ok=True), 201


@bp.post('/donaciones/<int:oid>/cancelar')
@protected
def cancelar_donacion(oid):
    with db(True) as (cur, actor):
        permit(actor, OFRECER_DONACION)
        o = one(cur, 'SELECT id_usuario, estado FROM fm_ofrecimientos WHERE id_ofrecimiento = :id FOR UPDATE', id=oid)
        if int(o['id_usuario']) != int(actor['id_usuario']):
            raise DomainError('Solo puede cancelar sus propias donaciones.', 403)
        if o['estado'] != 'PENDIENTE':
            raise DomainError('Esta donación ya no se puede cancelar.', 409)
        cur.execute("UPDATE fm_ofrecimientos SET estado = 'CANCELADA', fecha_resolucion = :ahora WHERE id_ofrecimiento = :id",
                    ahora=now(), id=oid)
        return jsonify(ok=True)


# ------------------------------------------------------ gestión de visitas

@bp.get('/gestion/visitas')
@protected
def visitas_equipo():
    estado = request.args.get('estado', 'PENDIENTE')
    if estado not in ('PENDIENTE', 'PROXIMAS'):
        raise DomainError('Filtro inválido.')
    with db() as (cur, actor):
        permit(actor, GESTIONAR_VISITAS)
        if estado == 'PENDIENTE':
            condicion, orden = "v.estado = 'PENDIENTE'", 'v.fecha, v.hora'
        else:
            condicion, orden = "v.estado = 'CONFIRMADA' AND v.fecha >= :hoy", 'v.fecha, v.hora'
        params = {'hoy': now().date()} if estado == 'PROXIMAS' else {}
        items = rows(cur, f'''SELECT v.id_visita, v.residente, v.relacion, v.fecha, v.hora, v.personas, v.nota,
                v.estado, v.fecha_solicitud, v.respuesta, u.nombre_completo AS visitante, u.correo, u.telefono
            FROM fm_visitas v JOIN usuarios u ON u.id_usuario = v.id_usuario
            WHERE {condicion} ORDER BY {orden}''', **params)
        return jsonify(items=[serial(i) for i in items])


@bp.post('/gestion/visitas/<int:vid>')
@protected
def responder_visita(vid):
    data = body()
    estado = data.get('estado')
    if estado not in ('CONFIRMADA', 'RECHAZADA'):
        raise DomainError('Indique si confirma o rechaza la visita.')
    respuesta = texto(data, 'respuesta', 'Mensaje para el visitante', 0, 300, requerido=False)
    if estado == 'RECHAZADA' and not respuesta:
        raise DomainError('Escriba el motivo para que el visitante lo sepa.')
    with db(True) as (cur, actor):
        permit(actor, GESTIONAR_VISITAS)
        v = one(cur, 'SELECT estado, fecha FROM fm_visitas WHERE id_visita = :id FOR UPDATE', id=vid)
        if v['estado'] != 'PENDIENTE':
            raise DomainError('Esta visita ya fue atendida.', 409)
        fecha = v['fecha'].date() if isinstance(v['fecha'], datetime) else v['fecha']
        if estado == 'CONFIRMADA' and fecha < now().date():
            raise DomainError('La fecha de esta visita ya pasó; recházela con un mensaje.', 409)
        cur.execute('''UPDATE fm_visitas SET estado = :estado, respuesta = :respuesta, resuelto_por = :actor,
                fecha_resolucion = :ahora WHERE id_visita = :id''',
                    estado=estado, respuesta=respuesta, actor=actor['id_usuario'], ahora=now(), id=vid)
        return jsonify(ok=True)


@bp.get('/horario')
@protected
def ver_horario():
    with db() as (cur, actor):
        return jsonify(horario(cur))


@bp.put('/horario')
@protected
def guardar_horario():
    data = body()
    inicio = leer_hora(data.get('hora_inicio'), 'Hora de inicio')
    fin = leer_hora(data.get('hora_fin'), 'Hora de cierre')
    if fin <= inicio:
        raise DomainError('La hora de cierre debe ser después de la hora de inicio.')
    personas = data.get('max_personas')
    if type(personas) is not int or not 1 <= personas <= 20:
        raise DomainError('Las personas por visita deben estar entre 1 y 20.')
    dias = data.get('dias')
    if not isinstance(dias, list) or not dias or any(type(d) is not int or not 0 <= d <= 6 for d in dias):
        raise DomainError('Seleccione al menos un día de visita.')
    indicaciones = texto(data, 'indicaciones', 'Indicaciones', 0, 500, requerido=False)
    with db(True) as (cur, actor):
        permit(actor, GESTIONAR_VISITAS)
        cur.execute('''UPDATE fm_visitas_horario SET hora_inicio = :inicio, hora_fin = :fin, max_personas = :personas,
                dias = :dias, indicaciones = :indicaciones, actualizado_por = :actor, fecha_actualizacion = :ahora
            WHERE id_horario = 1''', inicio=inicio, fin=fin, personas=personas,
                    dias=','.join(str(d) for d in sorted(set(dias))), indicaciones=indicaciones,
                    actor=actor['id_usuario'], ahora=now())
        return jsonify(ok=True)


# --------------------------------------------------- gestión de donaciones

@bp.get('/gestion/donaciones')
@protected
def donaciones_equipo():
    with db() as (cur, actor):
        permit(actor, GESTIONAR_DONACIONES)
        items = rows(cur, '''SELECT o.id_ofrecimiento, o.tipo, o.monto, o.descripcion, o.metodo, o.fecha_entrega,
                o.estado, o.fecha_solicitud, u.nombre_completo AS donante, u.correo, u.telefono
            FROM fm_ofrecimientos o JOIN usuarios u ON u.id_usuario = o.id_usuario
            WHERE o.estado = 'PENDIENTE' ORDER BY o.fecha_entrega, o.id_ofrecimiento''')
        return jsonify(items=[serial(i) for i in items])


@bp.post('/gestion/donaciones/<int:oid>')
@protected
def responder_donacion(oid):
    data = body()
    estado = data.get('estado')
    if estado not in ('RECIBIDA', 'RECHAZADA'):
        raise DomainError('Indique si la donación fue recibida o si la rechaza.')
    respuesta = texto(data, 'respuesta', 'Mensaje para el donante', 0, 300, requerido=False)
    if estado == 'RECHAZADA' and not respuesta:
        raise DomainError('Escriba el motivo para que el donante lo sepa.')
    from Donaciones.api import CATEGORIA_DINERO, DESTINOS, _resolver_donante, historial
    with db(True) as (cur, actor):
        permit(actor, GESTIONAR_DONACIONES)
        o = one(cur, '''SELECT o.estado, o.tipo, o.monto, o.descripcion, o.metodo, u.nombre_completo
            FROM fm_ofrecimientos o JOIN usuarios u ON u.id_usuario = o.id_usuario
            WHERE o.id_ofrecimiento = :id FOR UPDATE''', id=oid)
        if o['estado'] != 'PENDIENTE':
            raise DomainError('Esta donación ya fue atendida.', 409)
        id_donacion = None
        if estado == 'RECIBIDA':
            # Se registra en Control de donaciones con la fecha en que se recibió.
            datos = dict(donante=o['nombre_completo'][:150], tipo=o['tipo'],
                         monto=o['monto'] if o['tipo'] == 'MONETARIA' else None,
                         descripcion=o['descripcion'], fecha=now().date(), metodo=o['metodo'],
                         categoria=CATEGORIA_DINERO if o['tipo'] == 'MONETARIA' else None,
                         destino=DESTINOS[0], id_donante=None)
            datos = _resolver_donante(cur, actor, datos)
            salida = cur.var(oracledb.NUMBER)
            cur.execute('''INSERT INTO fm_donaciones (donante, tipo, monto, descripcion, fecha, metodo, categoria, destino,
                    id_donante, creado_por)
                VALUES (:donante, :tipo, :monto, :descripcion, :fecha, :metodo, :categoria, :destino,
                    :id_donante, :actor) RETURNING id_donacion INTO :salida''',
                        actor=actor['id_usuario'], salida=salida, **datos)
            id_donacion = int(salida.getvalue()[0])
            historial(cur, id_donacion, 'REGISTRO', actor, dict(datos, origen=f'Ofrecida por visitante (#{oid})'))
        cur.execute('''UPDATE fm_ofrecimientos SET estado = :estado, respuesta = :respuesta, resuelto_por = :actor,
                fecha_resolucion = :ahora, id_donacion = :donacion WHERE id_ofrecimiento = :id''',
                    estado=estado, respuesta=respuesta, actor=actor['id_usuario'], ahora=now(),
                    donacion=id_donacion, id=oid)
        return jsonify(ok=True, id_donacion=id_donacion)


# ------------------------------------------------------------------ avisos

MAX_DIAS_AVISO = 60
CARPETA_IMAGENES = Path(__file__).resolve().parent.parent / 'uploads' / 'avisos'
MAX_BYTES_IMAGEN = 700 * 1024
FIRMAS_IMAGEN = {b'\xff\xd8\xff': 'jpg', b'\x89PNG\r\n\x1a\n': 'png'}


def guardar_imagen(dato, carpeta=None):
    """Recibe la foto como data URL (JPG o PNG, ya reducida en el navegador) y la guarda en disco.
    Revisa el contenido real del archivo, no solo lo que dice el nombre."""
    if not dato:
        return None
    if not isinstance(dato, str) or not re.fullmatch(r'data:image/(jpeg|png);base64,[A-Za-z0-9+/=\s]+', dato[:30] + dato[30:]):
        raise DomainError('La foto debe ser una imagen JPG o PNG.')
    try:
        contenido = base64.b64decode(dato.split(',', 1)[1], validate=False)
    except (ValueError, TypeError):
        raise DomainError('No se pudo leer la foto.')
    if len(contenido) > MAX_BYTES_IMAGEN:
        raise DomainError('La foto es muy pesada. Use una de menos de 700 KB.')
    extension = next((ext for firma, ext in FIRMAS_IMAGEN.items() if contenido.startswith(firma)), None)
    if not extension:
        raise DomainError('La foto debe ser una imagen JPG o PNG.')
    carpeta = carpeta or CARPETA_IMAGENES
    carpeta.mkdir(parents=True, exist_ok=True)
    nombre = f'{uuid.uuid4().hex}.{extension}'
    (carpeta / nombre).write_bytes(contenido)
    return nombre


def borrar_imagen(nombre, carpeta=None):
    if nombre and re.fullmatch(r'[0-9a-f]{32}\.(jpg|png)', nombre):
        try:
            ((carpeta or CARPETA_IMAGENES) / nombre).unlink()
        except OSError:
            pass


def serial_aviso(fila):
    return {
        'id': int(fila['id_aviso']),
        'titulo': fila['titulo'],
        'mensaje': fila['mensaje'],
        'desde': solo_dia(fila['fecha_inicio']),
        'hasta': solo_dia(fila['fecha_fin']),
        'estado': fila['estado'],
        'autor': fila.get('autor'),
        'imagen': f"/api/visitantes/avisos/{int(fila['id_aviso'])}/imagen" if fila.get('imagen') else None,
    }


def solo_dia(valor):
    if isinstance(valor, datetime):
        valor = valor.date()
    return valor.isoformat() if hasattr(valor, 'isoformat') else (valor or '')[:10]


@bp.get('/avisos')
@protected
def avisos_vigentes():
    """Avisos publicados que están vigentes hoy (los ve cualquiera con acceso al portal)."""
    hoy = now().date()
    with db() as (cur, actor):
        permit(actor, SOLICITAR_VISITA, OFRECER_DONACION, GESTIONAR_VISITAS, GESTIONAR_DONACIONES)
        filas = rows(cur, """SELECT id_aviso, titulo, mensaje, fecha_inicio, fecha_fin, estado, imagen FROM fm_avisos
            WHERE estado = 'PUBLICADO' AND fecha_inicio <= :hoy AND fecha_fin >= :hoy
            ORDER BY fecha_inicio DESC, id_aviso DESC""", hoy=hoy)
        return jsonify(items=[serial_aviso(f) for f in filas])


@bp.get('/gestion/avisos')
@protected
def avisos_gestion():
    with db() as (cur, actor):
        permit(actor, GESTIONAR_VISITAS)
        filas = rows(cur, """SELECT a.id_aviso, a.titulo, a.mensaje, a.fecha_inicio, a.fecha_fin, a.estado, a.imagen,
                u.nombre_completo AS autor
            FROM fm_avisos a JOIN usuarios u ON u.id_usuario = a.creado_por
            ORDER BY a.fecha_inicio DESC, a.id_aviso DESC FETCH FIRST 50 ROWS ONLY""")
        return jsonify(items=[serial_aviso(f) for f in filas])


@bp.post('/gestion/avisos')
@protected
def publicar_aviso():
    data = body()
    titulo = texto(data, 'titulo', 'Título', 3, 80)
    mensaje = texto(data, 'mensaje', 'Mensaje', 5, 600)
    desde = leer_fecha(data.get('desde'), 'Desde')
    hasta = leer_fecha(data.get('hasta'), 'Hasta')
    hoy = now().date()
    if desde < hoy:
        raise DomainError('El aviso no puede empezar en una fecha pasada.')
    if hasta < desde:
        raise DomainError('La fecha final debe ser igual o posterior a la inicial.')
    if (hasta - desde).days > MAX_DIAS_AVISO:
        raise DomainError(f'Un aviso puede estar publicado como máximo {MAX_DIAS_AVISO} días.')
    with db(True) as (cur, actor):
        permit(actor, GESTIONAR_VISITAS)
        imagen = guardar_imagen(data.get('imagen'))
        try:
            cur.execute("""INSERT INTO fm_avisos (titulo, mensaje, fecha_inicio, fecha_fin, estado, creado_por, imagen)
                VALUES (:titulo, :mensaje, :desde, :hasta, 'PUBLICADO', :actor, :imagen)""",
                        titulo=titulo, mensaje=mensaje, desde=desde, hasta=hasta, actor=actor['id_usuario'], imagen=imagen)
        except Exception:
            borrar_imagen(imagen)
            raise
        return jsonify(ok=True), 201


@bp.post('/gestion/avisos/<int:aid>/imagen')
@protected
def cambiar_imagen_aviso(aid):
    """Poner, cambiar o quitar la foto de un aviso ya publicado."""
    data = body()
    with db(True) as (cur, actor):
        permit(actor, GESTIONAR_VISITAS)
        aviso = one(cur, 'SELECT imagen FROM fm_avisos WHERE id_aviso = :id FOR UPDATE', id=aid)
        nueva = guardar_imagen(data.get('imagen'))
        cur.execute('UPDATE fm_avisos SET imagen = :imagen WHERE id_aviso = :id', imagen=nueva, id=aid)
    borrar_imagen(aviso.get('imagen'))  # la foto anterior se borra cuando ya se guardó el cambio
    return jsonify(ok=True)


@bp.get('/avisos/<int:aid>/imagen')
@protected
def imagen_aviso(aid):
    with db() as (cur, actor):
        permit(actor, SOLICITAR_VISITA, OFRECER_DONACION, GESTIONAR_VISITAS, GESTIONAR_DONACIONES)
        aviso = one(cur, 'SELECT imagen FROM fm_avisos WHERE id_aviso = :id', id=aid)
    nombre = aviso.get('imagen')
    if not nombre or not re.fullmatch(r'[0-9a-f]{32}\.(jpg|png)', nombre) or not (CARPETA_IMAGENES / nombre).exists():
        raise DomainError('El aviso no tiene foto.', 404)
    # Se envía desde memoria (máx. 700 KB) para no dejar el archivo abierto: en Windows
    # un archivo abierto no se puede borrar y la foto anterior quedaría en el disco.
    respuesta = current_app.response_class((CARPETA_IMAGENES / nombre).read_bytes(),
                                           mimetype='image/png' if nombre.endswith('.png') else 'image/jpeg')
    respuesta.headers['Cache-Control'] = 'private, max-age=3600'
    respuesta.headers['X-Content-Type-Options'] = 'nosniff'
    return respuesta


@bp.post('/gestion/avisos/<int:aid>/retirar')
@protected
def retirar_aviso(aid):
    with db(True) as (cur, actor):
        permit(actor, GESTIONAR_VISITAS)
        aviso = one(cur, 'SELECT estado FROM fm_avisos WHERE id_aviso = :id FOR UPDATE', id=aid)
        if aviso['estado'] != 'PUBLICADO':
            raise DomainError('Ese aviso ya fue retirado.', 409)
        cur.execute("UPDATE fm_avisos SET estado = 'RETIRADO' WHERE id_aviso = :id", id=aid)
        return jsonify(ok=True)


def _eliminar_avisos(cur, aid=None):
    """Borra avisos retirados o finalizados (nunca los que los visitantes están viendo)."""
    viejos = rows(cur, """SELECT id_aviso, imagen FROM fm_avisos
        WHERE (estado = 'RETIRADO' OR fecha_fin < :hoy) AND (:aid IS NULL OR id_aviso = :aid)""",
                  hoy=now().date(), aid=aid)
    for aviso in viejos:
        cur.execute('DELETE FROM fm_avisos WHERE id_aviso = :id', id=aviso['id_aviso'])
    return viejos


@bp.delete('/gestion/avisos/anteriores')
@protected
def eliminar_avisos_anteriores():
    with db(True) as (cur, actor):
        permit(actor, GESTIONAR_VISITAS)
        viejos = _eliminar_avisos(cur)
    for aviso in viejos:
        borrar_imagen(aviso.get('imagen'))
    return jsonify(ok=True, eliminados=len(viejos))


@bp.delete('/gestion/avisos/<int:aid>')
@protected
def eliminar_aviso(aid):
    with db(True) as (cur, actor):
        permit(actor, GESTIONAR_VISITAS)
        one(cur, 'SELECT id_aviso FROM fm_avisos WHERE id_aviso = :id FOR UPDATE', id=aid)
        viejos = _eliminar_avisos(cur, aid)
        if not viejos:
            raise DomainError('Retire el aviso antes de eliminarlo.', 409)
    borrar_imagen(viejos[0].get('imagen'))
    return jsonify(ok=True)


@bp.get('/donaciones/recibido')
@protected
def total_recibido():
    """Cuánto dinero ha recibido la Fundación este año (donaciones monetarias activas)."""
    hoy = now().date()
    inicio = date(hoy.year, 1, 1)
    with db() as (cur, actor):
        permit(actor, OFRECER_DONACION, GESTIONAR_DONACIONES)
        fila = one(cur, """SELECT NVL(SUM(monto), 0) AS total, COUNT(*) AS cantidad FROM fm_donaciones
            WHERE tipo = 'MONETARIA' AND estado = 'ACTIVA' AND fecha >= :inicio""", inicio=inicio)
        return jsonify(anio=hoy.year, total=float(fila['total'] or 0), cantidad=int(fila['cantidad'] or 0))


def init_app(app):
    app.register_blueprint(bp)

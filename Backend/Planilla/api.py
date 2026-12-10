"""API del cálculo salarial, feriados y política de recargos (Sprint 2).

Rutas bajo /api/calculo-salarial. Igual que Personal y Horas extra, cada operación
valida el permiso en Oracle al ejecutarse y las escrituras exigen el token CSRF.

- Equipo y configuración (feriados, recargo nocturno): requieren `horas.aprobar` y
  `personal.sensible`, los mismos permisos que se piden para registrar salarios.
- Cálculo propio: el colaborador vinculado a la cuenta consulta el suyo con
  `horas.propias.consultar`.
- La lista de feriados la puede consultar cualquier sesión iniciada, porque las
  pantallas de horas extra la usan para avisar si una fecha es feriado.
"""
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from functools import wraps
import re
import secrets
from zoneinfo import ZoneInfo

import oracledb
from flask import Blueprint, current_app, jsonify, request, session

from conexion import obtener_conexion
from roles.api import actor_id, body, service
from roles.service import DomainError, one, rows
from . import calculo
from .feriados import feriados_entre

bp = Blueprint('calculo_salarial', __name__, url_prefix='/api/calculo-salarial')
TZ = ZoneInfo('America/Costa_Rica')
EQUIPO = frozenset({'horas.aprobar', 'personal.sensible'})
PROPIO = 'horas.propias.consultar'


def now():
    return datetime.now(TZ).replace(tzinfo=None)


@contextmanager
def db(write=False):
    con = obtener_conexion()
    try:
        with con.cursor() as cur:
            if write:
                # Misma barrera que Personal y Horas extra: evita revocaciones durante una escritura.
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


def gestiona(actor):
    return EQUIPO <= actor['permisos']


def exigir_gestion(actor):
    if not gestiona(actor):
        raise DomainError('No tiene permiso para consultar o configurar el cálculo salarial del equipo.', 403)


def leer_fecha(value, etiqueta):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        raise DomainError(f'{etiqueta}: ingrese una fecha válida.')
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise DomainError(f'{etiqueta}: ingrese una fecha válida.') from None


def leer_mes(value):
    hoy = now().date()
    if not value:
        return hoy.replace(day=1)
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', value):
        raise DomainError('Seleccione un mes válido.')
    inicio = date(int(value[:4]), int(value[5:]), 1)
    if inicio > hoy.replace(day=1):
        raise DomainError('No se puede calcular un mes que todavía no ha empezado.')
    if inicio.year < 2000:
        raise DomainError('Seleccione un mes válido.')
    return inicio


def leer_texto(data, clave, etiqueta, minimo, maximo):
    value = data.get(clave)
    if not isinstance(value, str) or not minimo <= len(value.strip()) <= maximo:
        raise DomainError(f'{etiqueta}: entre {minimo} y {maximo} caracteres.')
    return value.strip()


def colaborador_propio(cur, actor):
    u = one(cur, 'SELECT id_colaborador FROM usuarios WHERE id_usuario=:id', id=actor['id_usuario'])
    if u['id_colaborador']:
        return int(u['id_colaborador'])
    try:  # administradora sin ficha: se le crea y vincula
        from ficha_administracion import ficha_de_administradora
        return ficha_de_administradora(cur, actor['id_usuario'])
    except Exception:
        return None


def politica_vigente(cur, corte):
    try:
        result = rows(cur, '''SELECT id_politica, recargo_nocturno, vigente_desde, motivo
            FROM politica_salarial WHERE vigente_desde <= :corte
            ORDER BY vigente_desde DESC, id_politica DESC''', corte=corte)
    except oracledb.Error as error:
        code = getattr(error.args[0], 'code', 0) if error.args else 0
        if code in (904, 942):
            raise DomainError('Falta preparar la política salarial en Oracle. Reinicie el sistema con Iniciar-Sistema.bat.', 503) from None
        raise
    if not result:
        raise DomainError('Falta preparar la política salarial. Reinicie el sistema.', 503)
    return result[0]


def serializar_politica(p):
    return {
        'id': int(p['id_politica']),
        'recargo_nocturno': float(p['recargo_nocturno']),
        'vigente_desde': None if p['vigente_desde'].year < 1900 else p['vigente_desde'].isoformat(timespec='minutes'),
        'motivo': p['motivo'],
    }


def datos_del_mes(cur, inicio, cid=None):
    """Carga en pocas consultas todo lo necesario para calcular el mes (sin N+1)."""
    fin = calculo.fin_de_mes(inicio)
    asistencias = rows(cur, '''SELECT id_colaborador, fecha, hora_entrada, hora_salida, estado_asistencia
        FROM asistencia WHERE fecha >= :desde AND fecha < :hasta
          AND (:cid IS NULL OR id_colaborador=:cid)''', desde=inicio, hasta=fin + timedelta(days=1), cid=cid)
    extras = rows(cur, '''SELECT id_colaborador, fecha, cantidad_horas, tipo_horario, es_feriado, pago_extra
        FROM horas_extra WHERE estado_permiso='APROBADO' AND fecha >= :desde AND fecha < :hasta
          AND (:cid IS NULL OR id_colaborador=:cid)''', desde=inicio, hasta=fin + timedelta(days=1), cid=cid)
    feriados = feriados_entre(cur, inicio, fin)
    # La política que rige es la vigente al cierre del mes (o hoy, si el mes está en curso).
    corte = min(datetime.combine(fin + timedelta(days=1), datetime.min.time()), now())
    politica = politica_vigente(cur, corte)
    return asistencias, extras, feriados, politica


def calcular_para(c, inicio, asistencias, extras, feriados, politica):
    cid = c['id_colaborador']
    detalle = calculo.calcular(
        c, inicio,
        [a for a in asistencias if a['id_colaborador'] == cid],
        [h for h in extras if h['id_colaborador'] == cid],
        feriados, politica['recargo_nocturno'], now().date())
    detalle['colaborador'] = {
        'id': int(cid),
        'nombre': c['nombre_completo'],
        'puesto': c.get('puesto'),
        'estado': c.get('estado'),
        'horario': c.get('horario'),
        'fecha_ingreso': calculo.solo_fecha(c['fecha_ingreso']).isoformat() if c.get('fecha_ingreso') else None,
    }
    detalle['politica'] = serializar_politica(politica)
    return detalle


@bp.errorhandler(oracledb.Error)
def oracle_error(error):
    code = getattr(error.args[0], 'code', 0) if error.args else 0
    current_app.logger.error('Cálculo salarial: código %s; detalle: %s', code, str(error))
    if code in (54, 60, 30006):
        return jsonify(error='Hay otra operación en curso. Intente nuevamente.'), 409
    if code == 1:
        return jsonify(error='Ya existe un feriado registrado para esa fecha.'), 409
    if code in (904, 942):
        return jsonify(error='Falta actualizar la base de datos. Ejecute Backend/sql/actualizar_calculo_salarial.sql.'), 503
    return jsonify(error='Oracle no pudo completar la operación. Revise la conexión.'), 503


@bp.after_request
def no_cache(response):
    response.headers['Cache-Control'] = 'no-store'
    return response


# ------------------------------------------------------------------- sesión

@bp.get('/sesion')
@protected
def identidad():
    with db() as (cur, actor):
        session.setdefault('roles_csrf', secrets.token_urlsafe(32))
        return jsonify(
            nombre=actor['nombre_completo'],
            csrf=session['roles_csrf'],
            gestiona=gestiona(actor),
            propio=PROPIO in actor['permisos'] and colaborador_propio(cur, actor) is not None,
            mes_actual=now().date().strftime('%Y-%m'),
        )


# ------------------------------------------------------------------ cálculo

@bp.get('/equipo')
@protected
def equipo():
    inicio = leer_mes(request.args.get('mes'))
    with db() as (cur, actor):
        exigir_gestion(actor)
        fin = calculo.fin_de_mes(inicio)
        personas = rows(cur, '''SELECT * FROM colaboradores
            WHERE estado='ACTIVO' AND (fecha_ingreso IS NULL OR fecha_ingreso < :hasta)
            ORDER BY nombre_completo''', hasta=fin + timedelta(days=1))
        asistencias, extras, feriados, politica = datos_del_mes(cur, inicio)
        items = [calcular_para(c, inicio, asistencias, extras, feriados, politica) for c in personas]
        resumen = {'colaboradores': len(items), 'sin_salario': sum(1 for i in items if i['montos'] is None)}
        for clave in ('salario_base', 'deduccion_ausencias', 'recargo_feriado', 'recargo_nocturno',
                      'pago_horas_extra', 'total_bruto', 'rebajo_ccss', 'rebajo_renta', 'total_neto'):
            resumen[clave] = float(calculo.centimos(sum(
                calculo.centimos(str(i['montos'][clave])) for i in items if i['montos'])))
        return jsonify(mes=inicio.strftime('%Y-%m'), items=items, resumen=resumen,
                       politica=serializar_politica(politica),
                       feriados=[{'fecha': d.isoformat(), **f} for d, f in sorted(feriados.items())])


@bp.get('/colaboradores/<int:cid>')
@protected
def detalle(cid):
    inicio = leer_mes(request.args.get('mes'))
    with db() as (cur, actor):
        if not gestiona(actor):
            if PROPIO not in actor['permisos'] or colaborador_propio(cur, actor) != cid:
                raise DomainError('Solo puede consultar su propio cálculo salarial.', 403)
        c = one(cur, 'SELECT * FROM colaboradores WHERE id_colaborador=:id', id=cid)
        asistencias, extras, feriados, politica = datos_del_mes(cur, inicio, cid)
        return jsonify(calcular_para(c, inicio, asistencias, extras, feriados, politica))


@bp.get('/propio')
@protected
def propio():
    inicio = leer_mes(request.args.get('mes'))
    with db() as (cur, actor):
        if PROPIO not in actor['permisos']:
            raise DomainError('No tiene permiso para consultar su cálculo salarial.', 403)
        cid = colaborador_propio(cur, actor)
        if not cid:
            raise DomainError('Su cuenta no está vinculada a un colaborador. Solicite la vinculación en Gestión del personal.', 409)
        c = one(cur, 'SELECT * FROM colaboradores WHERE id_colaborador=:id', id=cid)
        asistencias, extras, feriados, politica = datos_del_mes(cur, inicio, cid)
        return jsonify(calcular_para(c, inicio, asistencias, extras, feriados, politica))


# ----------------------------------------------------------------- feriados

@bp.get('/feriados')
@protected
def listar_feriados():
    texto_anio = request.args.get('anio') or str(now().year)
    if not re.fullmatch(r'\d{4}', texto_anio) or not 2000 <= int(texto_anio) <= 2100:
        raise DomainError('Seleccione un año válido.')
    anio = int(texto_anio)
    with db() as (cur, actor):
        result = rows(cur, '''SELECT id_feriado, fecha, descripcion, pago_obligatorio FROM feriados
            WHERE estado='ACTIVO' AND fecha BETWEEN :desde AND :hasta ORDER BY fecha''',
                      desde=date(anio, 1, 1), hasta=date(anio, 12, 31))
        return jsonify(anio=anio, puede_configurar=gestiona(actor), items=[{
            'id': int(r['id_feriado']),
            'fecha': calculo.solo_fecha(r['fecha']).isoformat(),
            'descripcion': r['descripcion'],
            'pago_obligatorio': bool(int(r['pago_obligatorio'] or 0)),
        } for r in result])


@bp.post('/feriados')
@protected
def crear_feriado():
    data = body()
    dia = leer_fecha(data.get('fecha'), 'Fecha')
    if not 2000 <= dia.year <= 2100:
        raise DomainError('Fecha: seleccione un año entre 2000 y 2100.')
    descripcion = leer_texto(data, 'descripcion', 'Descripción', 3, 150)
    obligatorio = data.get('pago_obligatorio', True)
    if not isinstance(obligatorio, bool):
        raise DomainError('Indique si el feriado es de pago obligatorio.')
    with db(True) as (cur, actor):
        exigir_gestion(actor)
        existente = rows(cur, 'SELECT id_feriado, estado FROM feriados WHERE fecha=:fecha FOR UPDATE', fecha=dia)
        if existente and existente[0]['estado'] == 'ACTIVO':
            raise DomainError('Ya existe un feriado registrado para esa fecha.', 409)
        if existente:
            cur.execute('''UPDATE feriados SET descripcion=:descripcion, pago_obligatorio=:pago, estado='ACTIVO',
                    registrado_por=:usuario, fecha_registro=:registro WHERE id_feriado=:id''',
                        descripcion=descripcion, pago=int(obligatorio), usuario=actor['id_usuario'],
                        registro=now(), id=existente[0]['id_feriado'])
        else:
            cur.execute('''INSERT INTO feriados (fecha, descripcion, pago_obligatorio, estado, registrado_por, fecha_registro)
                VALUES (:fecha, :descripcion, :pago, 'ACTIVO', :usuario, :registro)''',
                        fecha=dia, descripcion=descripcion, pago=int(obligatorio),
                        usuario=actor['id_usuario'], registro=now())
        return jsonify(ok=True), 201


@bp.delete('/feriados/<int:fid>')
@protected
def desactivar_feriado(fid):
    with db(True) as (cur, actor):
        exigir_gestion(actor)
        actual = one(cur, 'SELECT id_feriado, estado FROM feriados WHERE id_feriado=:id FOR UPDATE', id=fid)
        if actual['estado'] != 'ACTIVO':
            raise DomainError('El feriado ya estaba desactivado.', 409)
        cur.execute("UPDATE feriados SET estado='INACTIVO' WHERE id_feriado=:id", id=fid)
        return jsonify(ok=True)


# ----------------------------------------------------------------- política

@bp.get('/politica')
@protected
def ver_politica():
    with db() as (cur, actor):
        vigente = politica_vigente(cur, now())
        historial = []
        if gestiona(actor):
            historial = [serializar_politica(p) for p in rows(cur, '''SELECT id_politica, recargo_nocturno,
                vigente_desde, motivo FROM politica_salarial ORDER BY vigente_desde DESC, id_politica DESC''')]
        return jsonify(vigente=serializar_politica(vigente), historial=historial)


@bp.post('/politica')
@protected
def guardar_politica():
    data = body()
    recargo = data.get('recargo_nocturno')
    if type(recargo) not in (int, float) or not 0 <= recargo <= 100:
        raise DomainError('El recargo nocturno debe ser un porcentaje entre 0 y 100.')
    motivo = leer_texto(data, 'motivo', 'Motivo del cambio', 10, 500)
    with db(True) as (cur, actor):
        exigir_gestion(actor)
        cur.execute('LOCK TABLE politica_salarial IN EXCLUSIVE MODE WAIT 5')
        vigente = politica_vigente(cur, now())
        if float(vigente['recargo_nocturno']) == round(float(recargo), 2):
            raise DomainError('Ese porcentaje ya es el vigente.', 409)
        momento = max(now(), vigente['vigente_desde'] + timedelta(seconds=1))
        cur.execute('''INSERT INTO politica_salarial (recargo_nocturno, vigente_desde, creado_por, motivo)
            VALUES (:recargo, :desde, :usuario, :motivo)''', recargo=round(float(recargo), 2),
                    desde=momento, usuario=actor['id_usuario'], motivo=motivo)
        return jsonify(ok=True), 201


def init_app(app):
    app.register_blueprint(bp)

"""Indicadores para Reportes y estadísticas (/api/reportes).

Cada indicador se calcula solo si la cuenta tiene el permiso del área correspondiente;
si no lo tiene, ese bloque no se envía y la tarjeta no se muestra.
"""
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from functools import wraps
from zoneinfo import ZoneInfo

import oracledb
from flask import Blueprint, current_app, jsonify, request

from conexion import obtener_conexion
from roles.api import actor_id, service
from roles.service import DomainError, one, rows

bp = Blueprint('reportes', __name__, url_prefix='/api/reportes')
TZ = ZoneInfo('America/Costa_Rica')

AREAS = {
    'residentes': {'residentes.consultar', 'reportes.residentes'},
    'colaboradores': {'personal.consultar', 'reportes.asistencia'},
    'horas': {'horas.consultar'},
    'donaciones': {'donaciones.consultar', 'reportes.donaciones'},
    'visitas': {'residentes.visitas.gestionar'},
}
ESTADOS_RESIDENTE_FUERA = ('INACTIVO', 'INACTIVA', 'EGRESADO', 'EGRESADA', 'FALLECIDO', 'FALLECIDA', 'DADO DE ALTA')


def hoy():
    return datetime.now(TZ).date()


def inicio_mes(dia):
    return dia.replace(day=1)


def leer_mes(valor):
    if not valor:
        return inicio_mes(hoy())
    try:
        return datetime.strptime(valor, '%Y-%m').date()
    except ValueError:
        raise DomainError('Mes inválido.') from None


@contextmanager
def db():
    con = obtener_conexion()
    try:
        with con.cursor() as cur:
            yield cur, service().actor(cur, actor_id())
    finally:
        con.close()


def protected(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        actor_id()
        return fn(*args, **kwargs)
    return wrapped


def tabla_disponible(funcion):
    """Si la tabla de un área no existe todavía, ese indicador queda vacío en vez de fallar."""
    try:
        return funcion()
    except oracledb.Error as error:
        codigo = getattr(error.args[0], 'code', 0) if error.args else 0
        if codigo in (904, 942):
            current_app.logger.warning('Reportes: falta una tabla (%s)', error)
            return None
        raise


def numero(valor):
    return float(valor or 0)


def resumen_residentes(cur):
    filas = rows(cur, 'SELECT estado FROM adultos_mayores')
    estados = [(f['estado'] or 'ACTIVO').strip().upper() for f in filas]
    return {'total': len(estados),
            'activos': sum(e not in ESTADOS_RESIDENTE_FUERA and 'OBSERV' not in e for e in estados),
            'observacion': sum('OBSERV' in e for e in estados)}


def resumen_colaboradores(cur, dia):
    fila = one(cur, """SELECT COUNT(*) AS total, SUM(CASE WHEN estado = 'ACTIVO' THEN 1 ELSE 0 END) AS activos,
            SUM(CASE WHEN estado = 'ACTIVO' AND horario IS NULL THEN 1 ELSE 0 END) AS sin_horario
        FROM colaboradores""")
    asistencia = one(cur, """SELECT SUM(CASE WHEN estado_asistencia IN ('PUNTUAL', 'TARDANZA') THEN 1 ELSE 0 END) AS presentes,
            SUM(CASE WHEN estado_asistencia = 'TARDANZA' THEN 1 ELSE 0 END) AS tardanzas
        FROM asistencia WHERE TRUNC(fecha) = :dia""", dia=dia)
    return {'activos': int(fila['activos'] or 0), 'total': int(fila['total'] or 0),
            'sin_horario': int(fila['sin_horario'] or 0),
            'presentes_hoy': int(asistencia['presentes'] or 0), 'tardanzas_hoy': int(asistencia['tardanzas'] or 0)}


def resumen_horas(cur, desde, hasta):
    fila = one(cur, """SELECT SUM(CASE WHEN estado_permiso = 'APROBADO' THEN cantidad_horas ELSE 0 END) AS aprobadas,
            SUM(CASE WHEN estado_permiso = 'APROBADO' THEN 1 ELSE 0 END) AS registros,
            SUM(CASE WHEN estado_permiso = 'PENDIENTE' THEN 1 ELSE 0 END) AS pendientes
        FROM horas_extra WHERE fecha >= :desde AND fecha < :hasta""", desde=desde, hasta=hasta)
    return {'horas_aprobadas': numero(fila['aprobadas']), 'aprobadas': int(fila['registros'] or 0),
            'pendientes': int(fila['pendientes'] or 0)}


def resumen_donaciones(cur, desde, hasta):
    fila = one(cur, """SELECT SUM(CASE WHEN tipo = 'MONETARIA' THEN monto ELSE 0 END) AS dinero,
            SUM(CASE WHEN tipo = 'MONETARIA' THEN 1 ELSE 0 END) AS monetarias,
            SUM(CASE WHEN tipo = 'MATERIAL' THEN 1 ELSE 0 END) AS materiales
        FROM fm_donaciones WHERE estado = 'ACTIVA' AND fecha >= :desde AND fecha < :hasta""", desde=desde, hasta=hasta)
    por_recibir = tabla_disponible(lambda: one(cur, """SELECT COUNT(*) AS n FROM fm_ofrecimientos
        WHERE estado = 'PENDIENTE'""")['n'])
    return {'monto': numero(fila['dinero']), 'monetarias': int(fila['monetarias'] or 0),
            'materiales': int(fila['materiales'] or 0), 'por_recibir': int(por_recibir or 0)}


def resumen_visitas(cur, desde, hasta, dia):
    fila = one(cur, """SELECT SUM(CASE WHEN estado = 'PENDIENTE' THEN 1 ELSE 0 END) AS pendientes,
            SUM(CASE WHEN estado = 'CONFIRMADA' AND fecha >= :dia AND fecha < :semana THEN 1 ELSE 0 END) AS proximas,
            SUM(CASE WHEN estado = 'CONFIRMADA' AND fecha >= :desde AND fecha < :hasta THEN 1 ELSE 0 END) AS del_mes
        FROM fm_visitas""", dia=dia, semana=dia + timedelta(days=7), desde=desde, hasta=hasta)
    return {'pendientes': int(fila['pendientes'] or 0), 'proximas': int(fila['proximas'] or 0),
            'del_mes': int(fila['del_mes'] or 0)}


@bp.get('/resumen')
@protected
def resumen():
    desde = leer_mes(request.args.get('mes'))
    hasta = (desde + timedelta(days=32)).replace(day=1)
    dia = hoy()
    with db() as (cur, actor):
        permisos = actor['permisos']
        puede = {area: bool(codigos & permisos) for area, codigos in AREAS.items()}
        if not any(puede.values()):
            raise DomainError('No tiene permiso para ver reportes.', 403)
        datos = {'mes': desde.strftime('%Y-%m')}
        if puede['residentes']:
            datos['residentes'] = tabla_disponible(lambda: resumen_residentes(cur))
        if puede['colaboradores']:
            datos['colaboradores'] = tabla_disponible(lambda: resumen_colaboradores(cur, dia))
        if puede['horas']:
            datos['horas'] = tabla_disponible(lambda: resumen_horas(cur, desde, hasta))
        if puede['donaciones']:
            datos['donaciones'] = tabla_disponible(lambda: resumen_donaciones(cur, desde, hasta))
        if puede['visitas']:
            datos['visitas'] = tabla_disponible(lambda: resumen_visitas(cur, desde, hasta, dia))
        return jsonify(datos)


@bp.get('/donaciones')
@protected
def detalle_donaciones():
    """Donaciones recibidas en un mes, para exportar el reporte financiero."""
    desde = leer_mes(request.args.get('mes'))
    hasta = (desde + timedelta(days=32)).replace(day=1)
    with db() as (cur, actor):
        if not AREAS['donaciones'] & actor['permisos']:
            raise DomainError('No tiene permiso para ver donaciones.', 403)
        filas = rows(cur, """SELECT fecha, donante, tipo, monto, metodo, descripcion FROM fm_donaciones
            WHERE estado = 'ACTIVA' AND fecha >= :desde AND fecha < :hasta ORDER BY fecha, id_donacion""",
                     desde=desde, hasta=hasta)
    items = [{'fecha': (f['fecha'].date() if isinstance(f['fecha'], datetime) else f['fecha']).isoformat()
              if hasattr(f['fecha'], 'isoformat') else str(f['fecha'])[:10],
              'donante': f['donante'], 'tipo': f['tipo'], 'monto': numero(f['monto']) if f['monto'] is not None else None,
              'metodo': f['metodo'], 'descripcion': f['descripcion'] or ''} for f in filas]
    return jsonify(items=items)


@bp.errorhandler(oracledb.Error)
def oracle_error(error):
    current_app.logger.error('Reportes: %s', error)
    return jsonify(error='No se pudieron calcular los reportes. Revise la conexión.'), 503


def init_app(app):
    app.register_blueprint(bp)

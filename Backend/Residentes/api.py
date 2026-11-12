"""API de consulta de residentes (/api/residentes).

Lee la tabla ADULTOS_MAYORES del esquema de la Fundación. Solo quien tiene el permiso
residentes.consultar puede ver la lista; el permiso se valida en Oracle en cada consulta.
La edad se calcula con la fecha de nacimiento (si falta, se usa la columna EDAD).
"""
from contextlib import contextmanager
from datetime import date, datetime
from functools import wraps
from zoneinfo import ZoneInfo

import oracledb
from flask import Blueprint, current_app, jsonify, request

from conexion import obtener_conexion
from roles.api import actor_id, service
from roles.service import DomainError, rows

bp = Blueprint('residentes', __name__, url_prefix='/api/residentes')
TZ = ZoneInfo('America/Costa_Rica')
CONSULTAR = 'residentes.consultar'
MAX_RESULTADOS = 500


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


def _fecha(valor):
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    if isinstance(valor, str) and len(valor) >= 10:
        try:
            return date.fromisoformat(valor[:10])
        except ValueError:
            return None
    return None


def edad(nacimiento, edad_guardada, hoy):
    if nacimiento:
        return hoy.year - nacimiento.year - ((hoy.month, hoy.day) < (nacimiento.month, nacimiento.day))
    return int(edad_guardada) if edad_guardada is not None else None


def estado_legible(estado):
    return (estado or 'ACTIVO').strip().upper()


@bp.get('')
@protected
def listar():
    hoy = datetime.now(TZ).date()
    with db() as (cur, actor):
        if CONSULTAR not in actor['permisos']:
            raise DomainError('No tiene permiso para ver los residentes.', 403)
        filas = rows(cur, f'''SELECT codigo_paciente, nombre_completo, identificacion, fecha_nacimiento, edad,
                genero, nacionalidad, telefono, estado_civil, tipo_sangre, estado
            FROM adultos_mayores ORDER BY nombre_completo FETCH FIRST {MAX_RESULTADOS} ROWS ONLY''')
    items = []
    for f in filas:
        nacimiento = _fecha(f['fecha_nacimiento'])
        items.append({
            'codigo': int(f['codigo_paciente']) if f['codigo_paciente'] is not None else None,
            'nombre_completo': f['nombre_completo'],
            'identificacion': f['identificacion'],
            'fecha_nacimiento': nacimiento.isoformat() if nacimiento else None,
            'edad': edad(nacimiento, f['edad'], hoy),
            'genero': f['genero'],
            'nacionalidad': f['nacionalidad'],
            'telefono': f['telefono'],
            'estado_civil': f['estado_civil'],
            'tipo_sangre': f['tipo_sangre'],
            'estado': estado_legible(f['estado']),
        })
    edades = [i['edad'] for i in items if i['edad'] is not None]
    resumen = {
        'total': len(items),
        'activos': sum(1 for i in items if i['estado'] in ('ACTIVO', 'ACTIVA')),
        'observacion': sum(1 for i in items if 'OBSERV' in i['estado']),
        'edad_promedio': round(sum(edades) / len(edades)) if edades else None,
    }
    return jsonify(items=items, resumen=resumen)


@bp.errorhandler(oracledb.Error)
def oracle_error(error):
    code = getattr(error.args[0], 'code', 0) if error.args else 0
    current_app.logger.error('Residentes: código %s; detalle: %s', code, str(error))
    if code in (904, 942):
        return jsonify(error='La tabla de residentes no está disponible en Oracle.'), 503
    return jsonify(error='No se pudieron cargar los residentes. Revise la conexión.'), 503


def init_app(app):
    app.register_blueprint(bp)

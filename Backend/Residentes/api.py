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
import secrets

from flask import Blueprint, current_app, jsonify, request, session

from conexion import obtener_conexion
from roles.api import actor_id, service
from roles.service import DomainError, rows

bp = Blueprint('residentes', __name__, url_prefix='/api/residentes')
TZ = ZoneInfo('America/Costa_Rica')
CONSULTAR = 'residentes.consultar'
MODIFICAR = 'residentes.modificar'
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
        if request.method not in ('GET', 'HEAD', 'OPTIONS'):
            esperado = session.get('roles_csrf', '')
            recibido = request.headers.get('X-CSRF-Token', '')
            if not esperado or not secrets.compare_digest(esperado, recibido):
                raise DomainError('Recargue la página para renovar su sesión.', 403)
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
                genero, nacionalidad, direccion, telefono, correo, estado_civil, tipo_sangre, estado
            FROM adultos_mayores ORDER BY nombre_completo FETCH FIRST {MAX_RESULTADOS} ROWS ONLY''')
    puede_editar = MODIFICAR in actor['permisos']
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
            'direccion': f.get('direccion'),
            'telefono': f['telefono'],
            'correo': f.get('correo'),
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
    session.setdefault('roles_csrf', secrets.token_urlsafe(32))
    return jsonify(items=items, resumen=resumen, puede_editar=puede_editar, csrf=session['roles_csrf'])


# Datos que se pueden corregir desde el listado: (campo, etiqueta, largo máximo, obligatorio).
CAMPOS = [('nombre_completo', 'Nombre completo', 150, True), ('identificacion', 'Cédula', 30, True),
          ('genero', 'Género', 20, False), ('nacionalidad', 'Nacionalidad', 60, False),
          ('direccion', 'Dirección', 250, False), ('telefono', 'Teléfono', 20, False),
          ('correo', 'Correo', 120, False), ('estado_civil', 'Estado civil', 30, False),
          ('tipo_sangre', 'Tipo de sangre', 5, False), ('estado', 'Estado', 30, True)]
ESTADOS = ('ACTIVO', 'EN OBSERVACIÓN', 'EGRESADO')
TIPOS_SANGRE = ('O+', 'O-', 'A+', 'A-', 'B+', 'B-', 'AB+', 'AB-')


def validar(datos, hoy):
    limpio = {}
    for campo, etiqueta, largo, obligatorio in CAMPOS:
        valor = ' '.join(str(datos.get(campo) or '').split())
        if obligatorio and not valor:
            raise DomainError(f'{etiqueta} es obligatorio.')
        if len(valor) > largo:
            raise DomainError(f'{etiqueta} admite como máximo {largo} caracteres.')
        limpio[campo] = valor or None
    if len(limpio['nombre_completo']) < 5:
        raise DomainError('Escriba el nombre completo.')
    limpio['estado'] = limpio['estado'].upper()
    if limpio['estado'] not in ESTADOS:
        raise DomainError('Seleccione un estado válido.')
    if limpio['tipo_sangre'] and limpio['tipo_sangre'].upper() not in TIPOS_SANGRE:
        raise DomainError('Seleccione un tipo de sangre válido.')
    if limpio['correo'] and ('@' not in limpio['correo'] or ' ' in limpio['correo']):
        raise DomainError('Escriba un correo válido.')
    nacimiento = _fecha(datos.get('fecha_nacimiento'))
    if datos.get('fecha_nacimiento') and not nacimiento:
        raise DomainError('Fecha de nacimiento inválida.')
    if nacimiento and (nacimiento > hoy or hoy.year - nacimiento.year > 120):
        raise DomainError('Revise la fecha de nacimiento.')
    limpio['fecha_nacimiento'] = nacimiento
    limpio['edad'] = edad(nacimiento, None, hoy) if nacimiento else None
    return limpio


@bp.put('/<int:codigo>')
@protected
def editar(codigo):
    hoy = datetime.now(TZ).date()
    datos = validar(request.get_json(silent=True) or {}, hoy)
    with db() as (cur, actor):
        if MODIFICAR not in actor['permisos']:
            raise DomainError('No tiene permiso para editar residentes.', 403)
        if not rows(cur, 'SELECT codigo_paciente FROM adultos_mayores WHERE codigo_paciente = :c', c=codigo):
            raise DomainError('El residente no existe.', 404)
        otro = rows(cur, '''SELECT codigo_paciente FROM adultos_mayores
            WHERE identificacion = :ced AND codigo_paciente <> :c''', ced=datos['identificacion'], c=codigo)
        if otro:
            raise DomainError('Esa cédula ya pertenece a otro residente.', 409)
        if datos['edad'] is None:
            datos.pop('edad')
        asignaciones = ', '.join(f'{k} = :{k}' for k in datos)
        cur.execute(f'UPDATE adultos_mayores SET {asignaciones} WHERE codigo_paciente = :codigo', **datos, codigo=codigo)
        service().audit(cur, actor['id_usuario'], 'ADULTOS_MAYORES', codigo, 'MODIFICAR_RESIDENTE',
                        {'nombre': datos['nombre_completo']})
        cur.connection.commit()
    return jsonify(ok=True)


@bp.errorhandler(oracledb.Error)
def oracle_error(error):
    code = getattr(error.args[0], 'code', 0) if error.args else 0
    current_app.logger.error('Residentes: código %s; detalle: %s', code, str(error))
    if code in (904, 942):
        return jsonify(error='La tabla de residentes no está disponible en Oracle.'), 503
    return jsonify(error='No se pudieron cargar los residentes. Revise la conexión.'), 503


def init_app(app):
    app.register_blueprint(bp)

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
from cuentas import PATRON_CORREO, PATRON_TELEFONO
from roles.api import actor_id, service
from roles.service import DomainError, rows

bp = Blueprint('residentes', __name__, url_prefix='/api/residentes')
TZ = ZoneInfo('America/Costa_Rica')
CONSULTAR = 'residentes.consultar'
MODIFICAR = 'residentes.modificar'
CREAR = 'residentes.crear'

# Habitaciones de la Fundación: 10 (de la 101 a la 110), una persona por habitación.
# Quien egresa deja libre su habitación.
HABITACIONES = tuple(f'1{numero:02d}' for numero in range(1, 11))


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
            if not esperado or not secrets.compare_digest(esperado.encode(), recibido.encode()):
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
        filas = rows(cur, '''SELECT codigo_paciente, nombre_completo, identificacion, fecha_nacimiento, edad,
                genero, nacionalidad, direccion, telefono, correo, estado_civil, tipo_sangre, estado, habitacion
            FROM adultos_mayores ORDER BY nombre_completo, codigo_paciente''')
        puede_editar = MODIFICAR in actor['permisos']
        administra = puede_editar and es_administrador(cur, actor)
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
            'habitacion': f.get('habitacion'),
        })
    edades = [i['edad'] for i in items if i['edad'] is not None]
    resumen = {
        'total': len(items),
        'activos': sum(1 for i in items if i['estado'] in ('ACTIVO', 'ACTIVA')),
        'observacion': sum(1 for i in items if 'OBSERV' in i['estado']),
        'edad_promedio': round(sum(edades) / len(edades)) if edades else None,
    }
    habitaciones = ocupacion(items)
    resumen['habitaciones_total'] = len(HABITACIONES)
    resumen['habitaciones_libres'] = sum(1 for h in habitaciones if not h['ocupada_por'])
    session.setdefault('roles_csrf', secrets.token_urlsafe(32))
    return jsonify(items=items, resumen=resumen, habitaciones=habitaciones, puede_editar=puede_editar,
                   puede_eliminar=administra,
                   puede_registrar=CREAR in actor['permisos'], csrf=session['roles_csrf'])


def ocupacion(items):
    """Cada habitación con el nombre de quien la ocupa (None si está libre)."""
    ocupadas = {i['habitacion']: i['nombre_completo'] for i in items
                if i.get('habitacion') and i['estado'] != 'EGRESADO'}
    return [{'numero': h, 'ocupada_por': ocupadas.get(h)} for h in HABITACIONES]


@bp.get('/habitaciones')
@protected
def habitaciones_libres():
    """Habitaciones para el formulario "Registrar residente"."""
    with db() as (cur, actor):
        if CREAR not in actor['permisos'] and MODIFICAR not in actor['permisos']:
            raise DomainError('No tiene permiso para asignar habitaciones.', 403)
        filas = rows(cur, """SELECT nombre_completo, habitacion, estado FROM adultos_mayores
            WHERE habitacion IS NOT NULL""")
    items = [{'nombre_completo': f['nombre_completo'], 'habitacion': f['habitacion'],
              'estado': estado_legible(f['estado'])} for f in filas]
    session.setdefault('roles_csrf', secrets.token_urlsafe(32))
    return jsonify(habitaciones=ocupacion(items), csrf=session['roles_csrf'])


# Datos que se pueden corregir desde el listado: (campo, etiqueta, largo máximo, obligatorio).
CAMPOS = [('nombre_completo', 'Nombre completo', 150, True), ('identificacion', 'Cédula', 30, True),
          ('genero', 'Género', 20, False), ('nacionalidad', 'Nacionalidad', 60, False),
          ('direccion', 'Dirección', 250, False), ('telefono', 'Teléfono', 20, False),
          ('correo', 'Correo', 120, False), ('estado_civil', 'Estado civil', 30, False),
          ('tipo_sangre', 'Tipo de sangre', 5, False), ('estado', 'Estado', 30, True),
          ('habitacion', 'Habitación', 10, False)]
ESTADOS = ('ACTIVO', 'EN OBSERVACIÓN', 'EGRESADO')
# Edad mínima de una persona adulta mayor (Ley Integral para la Persona Adulta Mayor, n.° 7935).
EDAD_MINIMA = 65
MENSAJE_EDAD = f'La persona residente debe tener al menos {EDAD_MINIMA} años. Revise la fecha de nacimiento.'
TIPOS_SANGRE = ('O+', 'O-', 'A+', 'A-', 'B+', 'B-', 'AB+', 'AB-')


def validar(datos, hoy):
    if not isinstance(datos, dict):
        raise DomainError('Envíe un objeto JSON válido.')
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
    if limpio['correo'] and not PATRON_CORREO.match(limpio['correo']):
        raise DomainError('Escriba un correo válido.')
    if limpio['telefono'] and not PATRON_TELEFONO.match(limpio['telefono']):
        raise DomainError('Escriba un teléfono válido (al menos 8 números) o deje el campo vacío.')
    nacimiento = _fecha(datos.get('fecha_nacimiento'))
    if datos.get('fecha_nacimiento') and not nacimiento:
        raise DomainError('Fecha de nacimiento inválida.')
    if nacimiento and (nacimiento > hoy or hoy.year - nacimiento.year > 120):
        raise DomainError('Revise la fecha de nacimiento.')
    limpio['fecha_nacimiento'] = nacimiento
    limpio['edad'] = edad(nacimiento, None, hoy) if nacimiento else None
    if limpio['estado'] == 'EGRESADO':
        limpio['habitacion'] = None  # al egresar, la habitación queda libre
    elif limpio['habitacion'] and limpio['habitacion'] not in HABITACIONES:
        raise DomainError('Seleccione una habitación de la lista.')
    return limpio


def revisar_habitacion(cur, datos, codigo=0):
    if not datos.get('habitacion'):
        return
    ocupada = rows(cur, """SELECT nombre_completo FROM adultos_mayores
        WHERE habitacion = :h AND codigo_paciente <> :c AND UPPER(NVL(estado, 'ACTIVO')) <> 'EGRESADO'""",
                   h=datos['habitacion'], c=codigo)
    if ocupada:
        raise DomainError(f"La habitación {datos['habitacion']} ya está ocupada por {ocupada[0]['nombre_completo']}.", 409)


@bp.put('/<int:codigo>')
@protected
def editar(codigo):
    hoy = datetime.now(TZ).date()
    datos = validar(request.get_json(silent=True) or {}, hoy)
    with db() as (cur, actor):
        if MODIFICAR not in actor['permisos']:
            raise DomainError('No tiene permiso para editar residentes.', 403)
        cur.execute('LOCK TABLE adultos_mayores IN EXCLUSIVE MODE WAIT 5')
        actual = rows(cur, 'SELECT codigo_paciente, fecha_nacimiento FROM adultos_mayores WHERE codigo_paciente = :c', c=codigo)
        if not actual:
            raise DomainError('El residente no existe.', 404)
        # La edad mínima se exige cuando se cambia la fecha de nacimiento (los registros viejos se pueden seguir editando).
        if datos['fecha_nacimiento'] and datos['fecha_nacimiento'] != _fecha(actual[0].get('fecha_nacimiento')) \
                and datos['edad'] < EDAD_MINIMA:
            raise DomainError(MENSAJE_EDAD)
        otro = rows(cur, '''SELECT codigo_paciente FROM adultos_mayores
            WHERE identificacion = :ced AND codigo_paciente <> :c''', ced=datos['identificacion'], c=codigo)
        if otro:
            raise DomainError('Esa cédula ya pertenece a otro residente.', 409)
        revisar_habitacion(cur, datos, codigo)
        if datos['edad'] is None:
            datos.pop('edad')
        asignaciones = ', '.join(f'{k} = :{k}' for k in datos)
        cur.execute(f'UPDATE adultos_mayores SET {asignaciones} WHERE codigo_paciente = :codigo', **datos, codigo=codigo)
        service().audit(cur, actor['id_usuario'], 'ADULTOS_MAYORES', codigo, 'MODIFICAR_RESIDENTE', None,
                        {'nombre': datos['nombre_completo'], 'habitacion': datos.get('habitacion')},
                        'Actualización de datos del residente')
        cur.connection.commit()
    return jsonify(ok=True)


def es_administrador(cur, actor):
    return bool(rows(cur, """SELECT 1 AS x FROM usuarios_roles ur JOIN roles r ON r.id_rol = ur.id_rol
        WHERE ur.id_usuario = :u AND UPPER(r.nombre_rol) = 'ADMINISTRADOR' AND UPPER(r.estado) = 'ACTIVO'""",
                     u=actor['id_usuario']))


@bp.delete('/<int:codigo>')
@protected
def eliminar(codigo):
    """Elimina un residente. Solo Administración, y solo si no tiene expediente ni registros asociados."""
    with db() as (cur, actor):
        if MODIFICAR not in actor['permisos'] or not es_administrador(cur, actor):
            raise DomainError('Solo Administración puede eliminar residentes.', 403)
        actual = rows(cur, 'SELECT nombre_completo, identificacion FROM adultos_mayores WHERE codigo_paciente = :c FOR UPDATE', c=codigo)
        if not actual:
            raise DomainError('El residente no existe.', 404)
        try:
            cur.execute('DELETE FROM adultos_mayores WHERE codigo_paciente = :c', c=codigo)
        except oracledb.IntegrityError:
            raise DomainError('No se puede eliminar: tiene expediente, habitación o familiares registrados. '
                              'Cambie su estado a Egresado para conservar ese historial.', 409) from None
        service().audit(cur, actor['id_usuario'], 'ADULTOS_MAYORES', codigo, 'ELIMINAR_RESIDENTE',
                        {'nombre': actual[0]['nombre_completo'], 'cedula': actual[0]['identificacion']}, None,
                        'Residente eliminado por Administración')
        cur.connection.commit()
    return jsonify(ok=True)


@bp.post('')
@protected
def registrar():
    """Registrar residente: guarda los datos en ADULTOS_MAYORES y le asigna habitación."""
    hoy = datetime.now(TZ).date()
    datos = validar(request.get_json(silent=True) or {}, hoy)
    if not datos['fecha_nacimiento']:
        raise DomainError('La fecha de nacimiento es obligatoria.')
    if datos['edad'] < EDAD_MINIMA:
        raise DomainError(MENSAJE_EDAD)
    with db() as (cur, actor):
        if CREAR not in actor['permisos']:
            raise DomainError('No tiene permiso para registrar residentes.', 403)
        cur.execute('LOCK TABLE adultos_mayores IN EXCLUSIVE MODE WAIT 5')
        if rows(cur, 'SELECT codigo_paciente FROM adultos_mayores WHERE identificacion = :ced', ced=datos['identificacion']):
            raise DomainError('Ya hay un residente registrado con esa cédula.', 409)
        revisar_habitacion(cur, datos)
        # Si el código es automático (identidad) lo pone Oracle; si no, se calcula el siguiente.
        automatico = rows(cur, """SELECT column_name FROM user_tab_identity_cols
            WHERE table_name = 'ADULTOS_MAYORES' AND column_name = 'CODIGO_PACIENTE'""")
        if not automatico:
            siguiente = rows(cur, 'SELECT NVL(MAX(codigo_paciente), 0) + 1 AS siguiente FROM adultos_mayores')
            datos = {'codigo_paciente': int(siguiente[0]['siguiente']), **datos}
        nombres = ', '.join(datos)
        valores = ', '.join(f':{k}' for k in datos)
        cur.execute(f'INSERT INTO adultos_mayores ({nombres}) VALUES ({valores})', **datos)
        codigo = datos.get('codigo_paciente') or int(rows(
            cur, 'SELECT MAX(codigo_paciente) AS codigo FROM adultos_mayores WHERE identificacion = :ced',
            ced=datos['identificacion'])[0]['codigo'])
        service().audit(cur, actor['id_usuario'], 'ADULTOS_MAYORES', codigo, 'REGISTRAR_RESIDENTE', None,
                        {'nombre': datos['nombre_completo'], 'habitacion': datos['habitacion']},
                        'Registro de un residente nuevo')
        cur.connection.commit()
    return jsonify(ok=True, codigo=codigo), 201


@bp.errorhandler(oracledb.Error)
def oracle_error(error):
    code = getattr(error.args[0], 'code', 0) if error.args else 0
    current_app.logger.error('Residentes: código %s; detalle: %s', code, str(error))
    if code in (904, 942):
        return jsonify(error='La tabla de residentes no está disponible en Oracle.'), 503
    if request.method != 'GET':
        if code == 1:
            return jsonify(error='Ya hay un residente registrado con esos datos.'), 409
        if code in (54, 30006):
            return jsonify(error='Otra persona está registrando un residente. Intente de nuevo en unos segundos.'), 409
        return jsonify(error='No se pudieron guardar los datos del residente. Intente de nuevo.'), 503
    return jsonify(error='No se pudieron cargar los residentes. Revise la conexión.'), 503


def init_app(app):
    app.register_blueprint(bp)

from contextlib import contextmanager
from datetime import date, datetime, timedelta
from functools import wraps
import re
import secrets
import unicodedata
from zoneinfo import ZoneInfo

import oracledb
from flask import Blueprint, current_app, jsonify, request, session
from conexion import obtener_conexion
from cuentas import PATRON_TELEFONO
from roles.api import actor_id, service, body
from roles.service import DomainError, rows, one
from roles.navigation import allowed_pages
from . import vacaciones
from Planilla.feriados import feriados_entre

bp = Blueprint('personal', __name__, url_prefix='/api/personal')
TZ = ZoneInfo('America/Costa_Rica')
SENSITIVE = ('identificacion', 'fecha_nacimiento', 'direccion', 'telefono', 'correo', 'salario_mensual')
FIELDS = ('nombre_completo', 'identificacion', 'fecha_nacimiento', 'direccion', 'telefono', 'correo', 'puesto', 'fecha_ingreso')


def now():
    return datetime.now(TZ).replace(tzinfo=None)


def parse_date(value, label):
    try:
        if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
            raise ValueError()
        return date.fromisoformat(value)
    except ValueError:
        raise DomainError(f'{label}: ingrese una fecha válida.')


def text(data, key, limit):
    value = data.get(key)
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise DomainError(f'{key}: dato obligatorio, máximo {limit} caracteres.')
    return value.strip()


def positive(value, label):
    if type(value) is not int or value < 1:
        raise DomainError(f'{label}: seleccione un registro válido.')
    return value


def time_value(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{2}:\d{2}', value):
        raise DomainError('Ingrese las horas en formato HH:MM.')
    try:
        return datetime.strptime(value, '%H:%M').time()
    except ValueError:
        raise DomainError('Hora inválida.')


def serialize(value):
    if hasattr(value, 'read'):
        return value.read()
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def clean(item):
    return {k: serialize(v) for k, v in item.items()}


@contextmanager
def db(write=False):
    con = obtener_conexion()
    try:
        with con.cursor() as cur:
            if write:
                # Misma barrera de permisos que usuarios/roles. Evita revocaciones durante una escritura.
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


def permit(actor, code):
    if code not in actor['permisos']:
        raise DomainError('No tiene permiso para realizar esta acción.', 403)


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


def colleague(cur, cid, active=False, lock=False):
    c = one(cur, 'SELECT * FROM colaboradores WHERE id_colaborador=:id' + (' FOR UPDATE' if lock else ''), id=cid)
    if active and c['estado'] != 'ACTIVO':
        raise DomainError('El colaborador está inactivo.', 409)
    return c


def _ficha_admin(cur, actor):
    """Si es administradora sin ficha, se le crea y vincula (no necesita pedirle permiso a nadie)."""
    try:
        from ficha_administracion import ficha_de_administradora
        return ficha_de_administradora(cur, actor['id_usuario'])
    except Exception:  # base de datos sin las tablas esperadas: se usa el mensaje normal
        return None


def own_id(cur, actor):
    u = one(cur, 'SELECT id_colaborador FROM usuarios WHERE id_usuario=:id', id=actor['id_usuario'])
    cid = u['id_colaborador'] or _ficha_admin(cur, actor)
    if not cid:
        raise DomainError('Su cuenta no está vinculada a un colaborador. Solicite la vinculación al administrador.', 409)
    cid = int(cid)
    colleague(cur, cid, active=True)
    return cid


def filtered(c, actor):
    if 'personal.sensible' not in actor['permisos']:
        c = {k: v for k, v in c.items() if k not in SENSITIVE}
    return clean(c)


def validate_person(data):
    limits = {'nombre_completo':150, 'identificacion':30, 'direccion':300, 'telefono':30, 'correo':150, 'puesto':100}
    result = {k: text(data, k, n) for k, n in limits.items()}
    if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', result['correo']):
        raise DomainError('Correo electrónico inválido.')
    if result['telefono'] != 'Sin indicar' and not PATRON_TELEFONO.match(result['telefono']):
        raise DomainError('Escriba un teléfono válido (al menos 8 números) o deje el campo vacío.')
    result['fecha_nacimiento'] = parse_date(data.get('fecha_nacimiento'), 'Fecha de nacimiento')
    result['fecha_ingreso'] = parse_date(data.get('fecha_ingreso'), 'Fecha de ingreso')
    today = now().date()
    if result['fecha_nacimiento'] >= today or result['fecha_ingreso'] > today:
        raise DomainError('Revise las fechas: nacimiento anterior a hoy e ingreso no futuro.')
    if result['fecha_ingreso'] <= result['fecha_nacimiento']:
        raise DomainError('La fecha de ingreso debe ser posterior al nacimiento.')
    return result


def completar_desde_cuenta(cur, data):
    """Llena lo que falte con los datos de la cuenta elegida y el nombre del rol como puesto."""
    data = dict(data)
    uid, rid = data.get('id_usuario'), data.get('id_rol')
    if type(uid) is int and uid > 0:
        cuenta = rows(cur, """SELECT nombre_completo, identificacion, correo, telefono, fecha_creacion
            FROM usuarios WHERE id_usuario=:u""", u=uid)
        if cuenta:
            c = cuenta[0]
            for campo in ('nombre_completo', 'identificacion', 'correo', 'telefono'):
                if not str(data.get(campo) or '').strip() and c.get(campo):
                    data[campo] = str(c[campo])
            if not data.get('fecha_ingreso') and c.get('fecha_creacion'):
                creada = c['fecha_creacion']
                data['fecha_ingreso'] = (creada.date() if hasattr(creada, 'date') else creada).isoformat()[:10]
    if not str(data.get('puesto') or '').strip() and type(rid) is int:
        rol = rows(cur, 'SELECT nombre_rol FROM roles WHERE id_rol=:r', r=rid)
        if rol:
            data['puesto'] = rol[0]['nombre_rol']
    if not str(data.get('direccion') or '').strip():
        data['direccion'] = 'Sin indicar'
    if not str(data.get('telefono') or '').strip():
        data['telefono'] = 'Sin indicar'
    return data


def _clave_puesto(texto):
    sin_tildes = ''.join(c for c in unicodedata.normalize('NFD', texto) if unicodedata.category(c) != 'Mn')
    return ' '.join(sin_tildes.lower().split())


def puesto_registrado(cur, puesto):
    """Si el puesto ya existe escrito de otra forma ("enfermera", "Enfermera "), usa el mismo nombre."""
    puesto = ' '.join(puesto.split())
    clave = _clave_puesto(puesto)
    for fila in rows(cur, 'SELECT DISTINCT puesto FROM colaboradores WHERE puesto IS NOT NULL'):
        if _clave_puesto(fila['puesto']) == clave:
            return fila['puesto']
    return puesto[:1].upper() + puesto[1:]


def link_role(cur, actor, cid, data):
    permit(actor, 'usuarios.roles')
    uid = positive(data.get('id_usuario'), 'Cuenta de usuario')
    rid = positive(data.get('id_rol'), 'Rol')

    u = one(
        cur,
        'SELECT id_usuario, id_colaborador, estado '
        'FROM usuarios WHERE id_usuario=:usuario_id',
        usuario_id=uid
    )

    if u['estado'] != 'ACTIVO' or u['id_colaborador'] not in (None, cid):
        raise DomainError(
            'Seleccione una cuenta activa que no esté vinculada '
            'a otro colaborador.',
            409
        )

    others = rows(
        cur,
        'SELECT id_usuario FROM usuarios '
        'WHERE id_colaborador=:colaborador_id '
        'AND id_usuario<>:usuario_id',
        colaborador_id=cid,
        usuario_id=uid
    )

    if others:
        raise DomainError(
            'El colaborador ya tiene otra cuenta vinculada.',
            409
        )

    r = service().role(cur, rid)
    if r['estado'] != 'ACTIVO':
        raise DomainError('Seleccione un rol activo.')

    before = service().user_roles(cur, uid)

    if rid not in before['roles']:
        codes = [
            p['nombre_permiso']
            for p in rows(
                cur,
                'SELECT p.nombre_permiso FROM permisos p '
                'JOIN roles_permisos rp '
                'ON rp.id_permiso=p.id_permiso '
                'WHERE rp.id_rol=:rol_id',
                rol_id=rid
            )
        ]

        service().delegation(codes, actor)

        cur.execute(
            'INSERT INTO usuarios_roles (id_usuario,id_rol) '
            'VALUES (:usuario_id,:rol_id)',
            usuario_id=uid,
            rol_id=rid
        )

    cur.execute(
        'UPDATE usuarios SET id_colaborador=:colaborador_id '
        'WHERE id_usuario=:usuario_id',
        colaborador_id=cid,
        usuario_id=uid
    )

    service().preserve_admin(cur)
    service().audit(
        cur,
        actor['id_usuario'],
        'USUARIOS_ROLES',
        uid,
        'ASIGNAR',
        before,
        service().user_roles(cur, uid),
        'Vinculación desde gestión del personal'
    )
@bp.errorhandler(oracledb.Error)
def oracle_error(error):
    code = getattr(error.args[0], 'code', 0) if error.args else 0
    current_app.logger.error(
        "Personal: código %s; detalle: %s", code, str(error)
    )
    if code == 1:
        return jsonify(error='Ya existe la cédula, cuenta vinculada o asistencia para esa fecha.'), 409
    if code in (54, 60, 30006):
        return jsonify(error='Hay otra operación en curso. Intente nuevamente.'), 409
    return jsonify(error='Oracle no pudo completar la operación. Revise la conexión y ejecute preparar_personal.py.'), 503


@bp.after_request
def no_cache(response):
    response.headers['Cache-Control'] = 'no-store'
    return response


@bp.get('/sesion')
@protected
def identity():
    with db() as (cur, actor):
        u = one(cur, 'SELECT id_colaborador FROM usuarios WHERE id_usuario=:id', id=actor['id_usuario'])
        cid = u['id_colaborador'] or _ficha_admin(cur, actor)
        session.setdefault('roles_csrf', secrets.token_urlsafe(32))
        return jsonify(nombre=actor['nombre_completo'], permisos=sorted(actor['permisos']), paginas=allowed_pages(actor['permisos']), id_colaborador=cid, csrf=session['roles_csrf'], es_administrador=vacaciones.es_administrador(cur, actor['id_usuario']))


@bp.get('/catalogo')
@protected
def catalog():
    with db() as (cur, actor):
        permit(actor, 'usuarios.roles')
        usuarios = rows(cur, """SELECT id_usuario, nombre_usuario, id_colaborador, nombre_completo, identificacion,
            correo, telefono, fecha_creacion FROM usuarios WHERE estado='ACTIVO' ORDER BY nombre_completo""")
        return jsonify(usuarios=usuarios, roles=rows(cur, "SELECT id_rol,nombre_rol FROM roles WHERE estado='ACTIVO' ORDER BY nombre_rol"))


@bp.get('/colaboradores')
@protected
def list_people():
    with db() as (cur, actor):
        permit(actor, 'personal.consultar')
        q = request.args.get('q', '').strip()[:150]
        status = request.args.get('estado', '')
        if status not in ('', 'ACTIVO', 'INACTIVO'):
            raise DomainError('Estado inválido.')
        sensitive = 'personal.sensible' in actor['permisos']
        result = rows(cur, '''SELECT c.* FROM colaboradores c WHERE
            (:q IS NULL OR INSTR(LOWER(nombre_completo),LOWER(:q))>0 OR (:s=1 AND INSTR(identificacion,:q)>0))
            AND (:estado IS NULL OR estado=:estado) ORDER BY nombre_completo''', q=q, s=int(sensitive), estado=status)
        return jsonify(items=[filtered(c, actor) for c in result])


@bp.get('/puestos')
@protected
def list_positions():
    """Puestos ya registrados, para sugerirlos al escribir y que se escriban igual."""
    with db() as (cur, actor):
        permit(actor, 'personal.consultar')
        filas = rows(cur, "SELECT DISTINCT puesto FROM colaboradores WHERE puesto IS NOT NULL ORDER BY puesto")
        return jsonify(items=[f['puesto'] for f in filas])


@bp.get('/colaboradores/<int:cid>')
@protected
def get_person(cid):
    with db() as (cur, actor):
        permit(actor, 'personal.consultar')
        c = filtered(colleague(cur, cid), actor)
        c['cuenta'] = rows(cur, 'SELECT id_usuario,nombre_usuario FROM usuarios WHERE id_colaborador=:id', id=cid)
        for cuenta in c['cuenta']:
            cuenta['roles'] = [r['id_rol'] for r in rows(
                cur, 'SELECT id_rol FROM usuarios_roles WHERE id_usuario=:id ORDER BY id_rol', id=cuenta['id_usuario'])]
        return jsonify(c)


@bp.post('/colaboradores')
@protected
def create_person():
    """Registrar colaborador a partir de una cuenta de usuario que todavía no tiene ficha.

    Nombre, cédula, correo y teléfono salen de la cuenta; solo se piden rol, fecha de nacimiento
    y fecha de ingreso (por defecto, la fecha en que se creó la cuenta).
    """
    data = body()
    with db(True) as (cur, actor):
        permit(actor, 'personal.crear')
        permit(actor, 'personal.sensible')
        permit(actor, 'usuarios.roles')
        data = completar_desde_cuenta(cur, data)
        values = validate_person(data)
        values['puesto'] = puesto_registrado(cur, values['puesto'])
        out = cur.var(oracledb.NUMBER)
        cols = ','.join(FIELDS)
        cur.execute(f'INSERT INTO colaboradores ({cols},estado) VALUES ({",".join(":"+k for k in FIELDS)},\'ACTIVO\') RETURNING id_colaborador INTO :new_id', **values, new_id=out)
        cid = int(out.getvalue()[0])
        link_role(cur, actor, cid, data)
        return jsonify(ok=True, id_colaborador=cid), 201


@bp.put('/colaboradores/<int:cid>')
@protected
def edit_person(cid):
    values = validate_person(body())
    with db(True) as (cur, actor):
        permit(actor, 'personal.modificar')
        permit(actor, 'personal.sensible')
        colleague(cur, cid, lock=True)
        values['puesto'] = puesto_registrado(cur, values['puesto'])
        cur.execute('UPDATE colaboradores SET '+','.join(k+'=:'+k for k in FIELDS)+' WHERE id_colaborador=:cid', **values, cid=cid)
        return jsonify(ok=True)


@bp.put('/colaboradores/<int:cid>/rol')
@protected
def assign_role(cid):
    data = body()
    with db(True) as (cur, actor):
        permit(actor, 'personal.modificar')
        colleague(cur, cid, active=True, lock=True)
        link_role(cur, actor, cid, data)
        return jsonify(ok=True)


@bp.put('/colaboradores/<int:cid>/estado')
@protected
def set_state(cid):
    desired = body().get('estado')
    if desired not in ('ACTIVO', 'INACTIVO'):
        raise DomainError('Estado inválido.')
    with db(True) as (cur, actor):
        permit(actor, 'personal.desactivar')
        anterior = colleague(cur, cid, lock=True)
        if desired == 'INACTIVO':
            close_days(cur, now().date()-timedelta(days=1), cid)
        elif anterior['estado'] != 'ACTIVO' and anterior.get('horario_desde'):
            # Los días que estuvo inactivo no son ausencias: su horario vuelve a contar desde hoy.
            cur.execute('UPDATE colaboradores SET horario_desde=:desde WHERE id_colaborador=:cid', desde=now().date(), cid=cid)
        cur.execute('UPDATE colaboradores SET estado=:estado WHERE id_colaborador=:cid', estado=desired, cid=cid)
        return jsonify(ok=True)


@bp.put('/colaboradores/<int:cid>/horario')
@protected
def set_schedule(cid):
    data = body()
    start, end = time_value(data.get('entrada')), time_value(data.get('salida'))
    days = data.get('dias')
    if end == start:
        raise DomainError('La entrada y la salida no pueden ser iguales.')
    # Si la salida es menor que la entrada es un turno de noche: termina al día siguiente.
    if not isinstance(days, list) or not days or any(type(x) is not int or x not in range(7) for x in days) or len(set(days)) != len(days):
        raise DomainError('Seleccione los días laborales.')
    with db(True) as (cur, actor):
        permit(actor, 'personal.horarios')
        colleague(cur, cid, active=True, lock=True)
        close_days(cur, now().date()-timedelta(days=1), cid)
        cur.execute('UPDATE colaboradores SET horario=:horario,dias_laborales=:dias,horario_desde=:desde WHERE id_colaborador=:cid', horario=start.strftime('%H:%M')+' - '+end.strftime('%H:%M'), dias=','.join(map(str, sorted(days))), desde=now().date(), cid=cid)
        return jsonify(ok=True)


def attendance_state(c, stamp):
    for key in ('fecha_ingreso', 'horario_desde'):
        value = c.get(key)
        if value and stamp.date() < (value.date() if isinstance(value, datetime) else value):
            raise DomainError('La fecha es anterior al ingreso o al horario vigente.')
    if not c['horario'] or not c.get('dias_laborales') or stamp.weekday() not in [int(x) for x in c['dias_laborales'].split(',')]:
        raise DomainError('No existe horario asignado para ese día.')
    start = time_value(c['horario'].split(' - ')[0])
    return 'TARDANZA' if stamp.time() > start else 'PUNTUAL'


MARGEN_SALIDA = timedelta(hours=4)


def shift_day(cur, c, stamp):
    """Día al que corresponde una marca. En un turno de noche (22:00 - 06:00) la madrugada es del día anterior."""
    today, yesterday = stamp.date(), stamp.date() - timedelta(days=1)
    if not c.get('horario') or ' - ' not in c['horario']:
        return today
    start, end = (time_value(x.strip()) for x in c['horario'].split(' - '))
    finish = datetime.combine(today, end)
    if end >= start or stamp >= finish + MARGEN_SALIDA:
        return today
    record = rows(cur, 'SELECT * FROM asistencia WHERE id_colaborador=:cid AND TRUNC(fecha)=:fecha',
                  cid=c['id_colaborador'], fecha=yesterday)
    if record and record[0]['hora_entrada'] and not record[0]['hora_salida']:
        return yesterday  # falta marcar la salida del turno que empezó anoche
    return yesterday if stamp < finish and schedule_today(c, yesterday) else today


@bp.post('/asistencia/marcar')
@protected
def mark():
    action = body().get('accion')
    if action not in ('entrada', 'salida'):
        raise DomainError('Seleccione entrada o salida.')
    with db(True) as (cur, actor):
        permit(actor, 'asistencia.propia.marcar')
        cid = own_id(cur, actor)
        c = colleague(cur, cid, active=True, lock=True)
        stamp = now()
        day = shift_day(cur, c, stamp)
        previous = rows(cur, 'SELECT * FROM asistencia WHERE id_colaborador=:cid AND TRUNC(fecha)=:fecha FOR UPDATE', cid=cid, fecha=day)
        if action == 'entrada':
            if previous:
                raise DomainError('Ya registró asistencia para hoy.', 409)
            # Quien entra de madrugada a un turno que empezó anoche llega tarde.
            state = attendance_state(c, stamp) if day == stamp.date() else 'TARDANZA'
            cur.execute('INSERT INTO asistencia (id_colaborador,fecha,hora_entrada,estado_asistencia) VALUES (:cid,:fecha,:hora,:estado)', cid=cid, fecha=day, hora=stamp, estado=state)
        else:
            if not previous or not previous[0]['hora_entrada']:
                raise DomainError('Debe marcar primero su entrada.', 409)
            if previous[0]['hora_salida']:
                raise DomainError('Ya registró su salida.', 409)
            if stamp <= previous[0]['hora_entrada']:
                raise DomainError('La salida debe ser posterior a la entrada.')
            cur.execute('UPDATE asistencia SET hora_salida=:hora WHERE id_asistencia=:id', hora=stamp, id=previous[0]['id_asistencia'])
        return jsonify(ok=True, hora=stamp.isoformat())


def schedule_today(c, day):
    """Horario del colaborador para una fecha: ('08:00', '16:00') o None si ese día no labora."""
    if not c.get('horario') or not c.get('dias_laborales'):
        return None
    for key in ('fecha_ingreso', 'horario_desde'):
        value = c.get(key)
        if value and day < (value.date() if isinstance(value, datetime) else value):
            return None
    if day.weekday() not in [int(x) for x in c['dias_laborales'].split(',') if x != '']:
        return None
    start, end = c['horario'].split(' - ')
    return start.strip(), end.strip()


def day_summary(cur, c, day, record):
    """Estado del día de un colaborador, en palabras simples para las pantallas."""
    turno = schedule_today(c, day)
    holiday = feriados_entre(cur, day, day, solo_obligatorios=True).get(day)
    leave = rows(cur, """SELECT clase_solicitud FROM permisos_vacaciones WHERE id_colaborador=:cid
        AND estado_aprobacion='APROBADO' AND fecha_inicio<=:dia AND fecha_fin>=:dia""", cid=c['id_colaborador'], dia=day)
    if record:
        state = record['estado_asistencia']
    elif leave:
        state = 'JUSTIFICADA'
    elif holiday:
        state = 'FERIADO'
    elif not turno:
        state = 'LIBRE'
    else:
        state = 'SIN_MARCAR'
    return {
        'id_colaborador': int(c['id_colaborador']),
        'nombre': c['nombre_completo'],
        'puesto': c.get('puesto'),
        'horario': ' - '.join(turno) if turno else None,
        'labora_hoy': bool(turno),
        'feriado': holiday['descripcion'] if holiday else None,
        'permiso': (leave[0]['clase_solicitud'] or 'PERMISO') if leave else None,
        'estado': state,
        'entrada': serialize(record.get('hora_entrada')) if record else None,
        'salida': serialize(record.get('hora_salida')) if record else None,
    }


@bp.get('/asistencia/mi-dia')
@protected
def my_day():
    with db() as (cur, actor):
        permit(actor, 'asistencia.propia.marcar')
        cid = own_id(cur, actor)
        c = colleague(cur, cid)
        stamp = now()
        day = shift_day(cur, c, stamp)
        record = rows(cur, 'SELECT * FROM asistencia WHERE id_colaborador=:cid AND TRUNC(fecha)=:fecha', cid=cid, fecha=day)
        result = day_summary(cur, c, day, record[0] if record else None)
        result['ahora'] = stamp.isoformat(timespec='seconds')
        return jsonify(result)


@bp.get('/asistencia/hoy')
@protected
def team_today():
    with db() as (cur, actor):
        if not {'reportes.asistencia', 'asistencia.gestionar'} & actor['permisos']:
            raise DomainError('No tiene permiso para consultar asistencias.', 403)
        day = now().date()
        people = rows(cur, "SELECT * FROM colaboradores WHERE estado='ACTIVO' ORDER BY nombre_completo")
        records = {int(r['id_colaborador']): r for r in rows(cur,
            'SELECT * FROM asistencia WHERE TRUNC(fecha)=:fecha', fecha=day)}
        items = [day_summary(cur, c, day, records.get(int(c['id_colaborador']))) for c in people]
        hour = now().strftime('%H:%M')
        for item in items:
            # Quien todavía no empieza su turno no cuenta como "sin marcar".
            if item['estado'] == 'SIN_MARCAR' and item['horario'] and item['horario'][:5] > hour:
                item['estado'] = 'POR_LLEGAR'
        summary = {k: sum(1 for i in items if i['estado'] == k)
                   for k in ('PUNTUAL', 'TARDANZA', 'SIN_MARCAR', 'POR_LLEGAR', 'AUSENCIA', 'JUSTIFICADA', 'FERIADO', 'LIBRE')}
        return jsonify(fecha=day.isoformat(), items=items, resumen=summary)


@bp.post('/asistencia')
@protected
def manual_attendance():
    """Registro manual de Administración: sin restricción de horario ni de hora.

    Sirve para casos como un turno distinto al asignado (trabajó de día aunque le
    tocaba de noche). Si la salida es menor que la entrada, se toma como del día siguiente.
    """
    data = body()
    cid = positive(data.get('id_colaborador'), 'Colaborador')
    day = parse_date(data.get('fecha'), 'Fecha')
    justify = bool(data.get('justificar'))
    reason = str(data.get('observacion') or '').strip()
    if justify and not 5 <= len(reason) <= 500:
        raise DomainError('Escriba el motivo de la justificación (entre 5 y 500 caracteres).')
    if not justify and not data.get('entrada'):
        raise DomainError('Indique la hora de entrada.')
    entry = datetime.combine(day, time_value(data.get('entrada'))) if data.get('entrada') else None
    exit_ = datetime.combine(day, time_value(data['salida'])) if data.get('salida') else None
    if exit_ and not entry:
        raise DomainError('Indique la hora de entrada si registra la salida.')
    if exit_ and exit_ <= entry:
        exit_ += timedelta(days=1)  # sale después de medianoche
    with db(True) as (cur, actor):
        permit(actor, 'asistencia.gestionar')
        c = colleague(cur, cid, active=True, lock=True)
        if justify:
            state = 'JUSTIFICADA'
        else:
            try:
                state = attendance_state(c, entry)
            except DomainError:
                state = 'PUNTUAL'  # día o turno fuera del horario asignado: se registra igual
        if rows(cur, 'SELECT id_asistencia FROM asistencia WHERE id_colaborador=:cid AND TRUNC(fecha)=:fecha', cid=cid, fecha=day):
            raise DomainError('Ya existe asistencia para ese día. Use el botón Justificar de la tabla.', 409)
        cur.execute('INSERT INTO asistencia (id_colaborador,fecha,hora_entrada,hora_salida,estado_asistencia,observaciones) VALUES (:cid,:fecha,:entrada,:salida,:estado,:obs)', cid=cid, fecha=day, entrada=entry, salida=exit_, estado=state, obs=reason or None)
        return jsonify(ok=True, estado=state), 201


@bp.put('/asistencia/<int:aid>')
@protected
def edit_attendance(aid):
    """Corrige la entrada/salida de un día o lo marca como justificado, con su motivo."""
    data = body()
    reason = ' '.join(str(data.get('observacion') or '').split())
    if not 5 <= len(reason) <= 500:
        raise DomainError('Escriba el motivo o la justificación (mínimo 5 caracteres).')
    justify = bool(data.get('justificar'))
    with db(True) as (cur, actor):
        permit(actor, 'asistencia.gestionar')
        found = rows(cur, 'SELECT * FROM asistencia WHERE id_asistencia=:aid FOR UPDATE', aid=aid)
        if not found:
            raise DomainError('El registro de asistencia no existe.', 404)
        before = found[0]
        day = before['fecha'].date() if isinstance(before['fecha'], datetime) else parse_date(str(before['fecha'])[:10], 'Fecha')
        c = colleague(cur, before['id_colaborador'])
        justify = bool(data.get('justificar'))
        nuevo_estado = data.get('estado')
        if nuevo_estado and not data.get('entrada') and not data.get('salida'):
            # Administración cambia el estado del día (por ejemplo, marcó pero no vino: Ausencia).
            # Las horas registradas se conservan; el cambio y el motivo quedan en el historial.
            if nuevo_estado not in ('PUNTUAL', 'TARDANZA', 'AUSENCIA', 'JUSTIFICADA'):
                raise DomainError('Seleccione un estado válido.')
            cur.execute('''UPDATE asistencia SET estado_asistencia=:estado, observaciones=:obs
                WHERE id_asistencia=:aid''', estado=nuevo_estado, obs=reason, aid=aid)
            service().audit(cur, actor['id_usuario'], 'ASISTENCIA', aid, 'CAMBIAR_ESTADO_ASISTENCIA',
                            {'estado': before.get('estado_asistencia')}, {'estado': nuevo_estado}, reason)
            return jsonify(ok=True, estado=nuevo_estado)
        if justify and not data.get('entrada') and not data.get('salida'):
            # Justificar no cambia las marcas: se conservan la entrada y la salida registradas.
            cur.execute('''UPDATE asistencia SET estado_asistencia='JUSTIFICADA', observaciones=:obs
                WHERE id_asistencia=:aid''', obs=reason, aid=aid)
            service().audit(cur, actor['id_usuario'], 'ASISTENCIA', aid, 'JUSTIFICAR_ASISTENCIA',
                            {'estado': before.get('estado_asistencia')}, {'estado': 'JUSTIFICADA'}, reason)
            return jsonify(ok=True, estado='JUSTIFICADA')
        entry = datetime.combine(day, time_value(data['entrada'])) if data.get('entrada') else None
        exit_ = datetime.combine(day, time_value(data['salida'])) if data.get('salida') else None
        if exit_ and not entry:
            raise DomainError('Indique la hora de entrada.')
        if entry and exit_ and exit_ <= entry:
            exit_ += timedelta(days=1)  # sale después de medianoche, igual que en el registro manual
        if (entry and entry > now()) or (exit_ and exit_ > now()):
            raise DomainError('No puede registrar marcaciones futuras.')
        if justify:
            state = 'JUSTIFICADA'
        elif entry:
            try:
                state = attendance_state(c, entry)
            except DomainError:  # día fuera de su horario: se corrige igual que se registra
                state = before['estado_asistencia'] if before['estado_asistencia'] in ('PUNTUAL', 'TARDANZA') else 'PUNTUAL'
        else:
            raise DomainError('Indique la hora de entrada o marque el día como justificado.')
        cur.execute('''UPDATE asistencia SET hora_entrada=:entrada, hora_salida=:salida,
            estado_asistencia=:estado, observaciones=:obs WHERE id_asistencia=:aid''',
                    entrada=entry, salida=exit_, estado=state, obs=reason, aid=aid)
        service().audit(cur, actor['id_usuario'], 'ASISTENCIA', aid, 'CORREGIR_ASISTENCIA',
                        {'estado': before['estado_asistencia']}, {'estado': state}, reason)
        return jsonify(ok=True, estado=state)


@bp.delete('/asistencia/<int:aid>/motivo')
@protected
def delete_reason(aid):
    """Quita el motivo escrito en un día de asistencia. El estado y las horas no cambian."""
    with db(True) as (cur, actor):
        permit(actor, 'asistencia.gestionar')
        found = rows(cur, 'SELECT observaciones FROM asistencia WHERE id_asistencia=:aid FOR UPDATE', aid=aid)
        if not found:
            raise DomainError('El registro de asistencia no existe.', 404)
        previous = serialize(found[0]['observaciones'])
        if not previous:
            raise DomainError('Ese día no tiene un motivo registrado.', 409)
        cur.execute('UPDATE asistencia SET observaciones=NULL WHERE id_asistencia=:aid', aid=aid)
        service().audit(cur, actor['id_usuario'], 'ASISTENCIA', aid, 'ELIMINAR_MOTIVO_ASISTENCIA',
                        {'motivo': previous}, {'motivo': None}, 'Motivo eliminado por Administración')
        return jsonify(ok=True)


def close_days(cur, until, cid=None):
    """Cierre idempotente; se ejecuta con el comando Flask, nunca en GET."""
    people = rows(cur, "SELECT * FROM colaboradores WHERE estado='ACTIVO' AND horario_desde IS NOT NULL AND (:cid IS NULL OR id_colaborador=:cid)", cid=cid)
    total = 0
    for c in people:
        cur.execute('SELECT id_colaborador FROM colaboradores WHERE id_colaborador=:id FOR UPDATE', id=c['id_colaborador'])
        c = colleague(cur, c['id_colaborador'])
        if c['estado'] != 'ACTIVO':
            continue
        if not c.get('fecha_ingreso'):
            continue  # una ficha incompleta no detiene el cierre de los demás
        day = max(c['horario_desde'].date(), c['fecha_ingreso'].date())
        if not c.get('dias_laborales'):
            continue
        days = set(map(int, c['dias_laborales'].split(',')))
        # El turno de noche de ayer todavía no termina: no se cierra como ausencia.
        stamp = now()
        last = until
        if until == stamp.date() - timedelta(days=1) and c.get('horario'):
            start, end = (time_value(x.strip()) for x in c['horario'].split(' - '))
            if stamp.time() < end < start:
                last = until - timedelta(days=1)
        # En un feriado de pago obligatorio nadie está obligado a trabajar: no es ausencia.
        holidays = feriados_entre(cur, day, last, solo_obligatorios=True) if day <= last else {}
        while day <= last:
            if day.weekday() in days and day not in holidays:
                leave = rows(cur, "SELECT id_permiso FROM permisos_vacaciones WHERE id_colaborador=:cid AND estado_aprobacion='APROBADO' AND fecha_inicio<=:dia AND fecha_fin>=:dia", cid=c['id_colaborador'], dia=day)
                state = 'JUSTIFICADA' if leave else 'AUSENCIA'
                cur.execute('''INSERT INTO asistencia (id_colaborador,fecha,estado_asistencia)
                    SELECT :cid,:dia,:estado FROM dual WHERE NOT EXISTS
                    (SELECT 1 FROM asistencia WHERE id_colaborador=:cid AND TRUNC(fecha)=:dia)''', cid=c['id_colaborador'], dia=day, estado=state)
                total += cur.rowcount
            day += timedelta(days=1)
    return total


@bp.post('/asistencia/cerrar')
@protected
def close_attendance_days():
    with db(True) as (cur, actor):
        permit(actor, 'asistencia.gestionar')
        total = close_days(cur, now().date() - timedelta(days=1))
        return jsonify(ok=True, registros_nuevos=total)


@bp.get('/asistencia/colaboradores')
@protected
def attendance_people():
    with db() as (cur, actor):
        if not {'reportes.asistencia', 'asistencia.gestionar'} & actor['permisos']:
            raise DomainError('No tiene permiso para consultar asistencias.', 403)
        return jsonify(items=rows(cur, '''SELECT id_colaborador,nombre_completo,estado
            FROM colaboradores ORDER BY nombre_completo'''))


@bp.get('/asistencia')
@protected
def report_attendance():
    start = parse_date(request.args.get('desde'), 'Desde')
    end = parse_date(request.args.get('hasta'), 'Hasta')
    if end < start:
        raise DomainError('El periodo es inválido.')
    with db() as (cur, actor):
        mine = request.args.get('propia') == '1'
        if mine:
            permit(actor, 'asistencia.propia.marcar')
            cid = own_id(cur, actor)
        else:
            if not {'reportes.asistencia', 'asistencia.gestionar'} & actor['permisos']:
                raise DomainError('No tiene permiso para consultar asistencias.', 403)
            raw = request.args.get('id_colaborador', '')
            if raw and (not raw.isdigit() or int(raw) < 1):
                raise DomainError('Colaborador inválido.')
            cid = int(raw) if raw else None
        state = request.args.get('estado', '')
        if state not in ('', 'PUNTUAL', 'TARDANZA', 'AUSENCIA', 'JUSTIFICADA'):
            raise DomainError('Estado de asistencia inválido.')
        result = rows(cur, '''SELECT a.*,c.nombre_completo FROM asistencia a JOIN colaboradores c ON c.id_colaborador=a.id_colaborador
            WHERE TRUNC(a.fecha) BETWEEN :desde AND :hasta AND (:cid IS NULL OR a.id_colaborador=:cid)
            AND (:estado IS NULL OR a.estado_asistencia=:estado)
            ORDER BY a.fecha DESC,c.nombre_completo''', desde=start, hasta=end, cid=cid, estado=state or None)
        summary = {s: sum(c['estado_asistencia']==s for c in result) for s in ('PUNTUAL','TARDANZA','AUSENCIA','JUSTIFICADA')}
        if not mine and 'personal.sensible' not in actor['permisos']:
            for c in result:
                c.pop('observaciones', None)
        return jsonify(items=[clean(c) for c in result], resumen=summary)


def balance(cur, c, exclude=None):
    return vacaciones.saldo(cur, c, now().date(), exclude)


@bp.get('/vacaciones/politica')
@protected
def get_vacation_policy():
    with db() as (cur, actor):
        vacaciones.exigir_administrador(cur, actor['id_usuario'])
        historial = vacaciones.politicas(cur)
        return jsonify(politica=clean(historial[-1]), historial=[clean(item) for item in historial[-50:][::-1]],
                       semanas_periodo=vacaciones.SEMANAS_PERIODO, minimo_dias=vacaciones.MINIMO_DIAS)


@bp.put('/vacaciones/politica')
@protected
def save_vacation_policy():
    data = body()
    with db(True) as (cur, actor):
        vacaciones.exigir_administrador(cur, actor['id_usuario'])
        days = data.get('dias_por_periodo')
        if type(days) is not int or not vacaciones.MINIMO_DIAS <= days <= vacaciones.MAXIMO_DIAS:
            raise DomainError('Ingrese entre 12 y 365 días enteros por período de 50 semanas.')
        reason = text(data, 'motivo', 500)
        version = positive(data.get('version'), 'Versión de la política')
        anterior = vacaciones.politicas(cur)[-1]
        if version != int(anterior['id_politica']):
            raise DomainError('Otro administrador cambió la política. Actualice antes de guardar.', 409)
        if days == int(anterior['dias_por_periodo']):
            return jsonify(ok=True, sin_cambios=True)
        cur.execute('''INSERT INTO vacaciones_politicas
            (dias_por_periodo, vigente_desde, creado_por, motivo)
            VALUES (:dias, :fecha, :usuario, :motivo)''',
            dias=days, fecha=now(), usuario=actor['id_usuario'], motivo=reason)
        return jsonify(ok=True)


def request_details(cur, actor, data, lock=False):
    kind = data.get('clase_solicitud')
    if kind not in ('PERMISO', 'VACACIONES'):
        raise DomainError('Seleccione permiso o vacaciones.')
    permit(actor, 'vacaciones.propias.solicitar' if kind == 'VACACIONES' else 'permisos.propios.solicitar')
    start = parse_date(data.get('fecha_inicio'), 'Desde')
    end = parse_date(data.get('fecha_fin'), 'Hasta')
    if end < start:
        raise DomainError('La fecha final no puede ser anterior a la inicial.')
    cid = own_id(cur, actor)
    days, available = validar_fechas_solicitud(cur, cid, kind, start, end, lock)
    return cid, kind, start, end, days, available


def validar_fechas_solicitud(cur, cid, kind, start, end, lock=False):
    """Revisa ingreso, choques con otras solicitudes y saldo; devuelve (días, disponibles)."""
    c = colleague(cur, cid, active=True, lock=lock)
    if not c['fecha_ingreso']:
        raise DomainError('Falta la fecha de ingreso del colaborador.', 409)
    if start < c['fecha_ingreso'].date():
        raise DomainError('La solicitud no puede comenzar antes del ingreso.')
    overlap = rows(cur, "SELECT id_permiso FROM permisos_vacaciones WHERE id_colaborador=:cid AND estado_aprobacion IN ('PENDIENTE','APROBADO') AND fecha_inicio<=:fin AND fecha_fin>=:inicio", cid=cid, inicio=start, fin=end)
    if overlap:
        raise DomainError('Existe otra solicitud pendiente o aprobada que coincide con esas fechas.', 409)
    days = (end - start).days + 1
    available = None
    if kind == 'VACACIONES':
        weekdays = vacaciones.dias_laborales(c)
        weeks, remainder = divmod(days, 7)
        days = weeks * len(weekdays) + sum((start.weekday() + offset) % 7 in weekdays for offset in range(remainder))
        available = balance(cur, c)['disponibles']
        if days < 1 or days > available:
            raise DomainError(f'Días solicitados: {days}. Le quedan {available} días por disfrutar.')
    return days, available


@bp.post('/solicitudes/previsualizar')
@protected
def preview_request():
    with db() as (cur, actor):
        _, kind, _, _, days, available = request_details(cur, actor, body())
        return jsonify(clase_solicitud=kind, dias_solicitados=days, disponibles=available,
                       disponibles_despues=available - days if available is not None else None)


@bp.get('/vacaciones/saldo')
@protected
def get_balance():
    with db() as (cur, actor):
        raw = request.args.get('id_colaborador')
        if raw:
            permit(actor, 'vacaciones.gestionar')
            if not raw.isdigit() or int(raw) < 1:
                raise DomainError('Colaborador inválido.')
            cid = int(raw)
        else:
            permit(actor, 'ausencias.propias.consultar')
            cid = own_id(cur, actor)
        return jsonify(balance(cur, colleague(cur, cid)))


@bp.post('/solicitudes')
@protected
def request_leave():
    data = body()
    motive = text(data, 'motivo', 500)
    leave_type = data.get('tipo_permiso')
    with db(True) as (cur, actor):
        cid, kind, start, end, days, _ = request_details(cur, actor, data, lock=True)
        if kind == 'PERMISO' and leave_type not in ('MEDICO', 'PERSONAL', 'OTRO'):
            raise DomainError('Seleccione el tipo de permiso.')
        cur.execute('''INSERT INTO permisos_vacaciones (id_colaborador,clase_solicitud,tipo_permiso,fecha_inicio,fecha_fin,motivo,estado_aprobacion,dias_solicitados)
            VALUES (:cid,:clase,:tipo,:inicio,:fin,:motivo,'PENDIENTE',:dias)''', cid=cid, clase=kind, tipo='VACACIONES' if kind=='VACACIONES' else leave_type, inicio=start, fin=end, motivo=motive, dias=days)
        return jsonify(ok=True, dias_solicitados=days), 201


@bp.post('/solicitudes/equipo')
@protected
def team_leave():
    """Administración registra un permiso o vacaciones para un colaborador: aprobado de una vez
    o pendiente, para resolverlo después."""
    data = body()
    motive = text(data, 'motivo', 500)
    kind = data.get('clase_solicitud')
    if kind not in ('PERMISO', 'VACACIONES'):
        raise DomainError('Seleccione permiso o vacaciones.')
    state = data.get('estado') or 'APROBADO'
    if state not in ('APROBADO', 'PENDIENTE'):
        raise DomainError('Seleccione si queda aprobado o pendiente.')
    leave_type = 'VACACIONES' if kind == 'VACACIONES' else data.get('tipo_permiso')
    if kind == 'PERMISO' and leave_type not in ('MEDICO', 'PERSONAL', 'OTRO'):
        raise DomainError('Seleccione el tipo de permiso.')
    cid = positive(data.get('id_colaborador'), 'Colaborador')
    start = parse_date(data.get('fecha_inicio'), 'Desde')
    end = parse_date(data.get('fecha_fin'), 'Hasta')
    if end < start:
        raise DomainError('La fecha final no puede ser anterior a la inicial.')
    with db(True) as (cur, actor):
        permit(actor, 'vacaciones.gestionar' if kind == 'VACACIONES' else 'permisos.gestionar')
        days, _ = validar_fechas_solicitud(cur, cid, kind, start, end, lock=True)
        aprobado = state == 'APROBADO'
        cur.execute('''INSERT INTO permisos_vacaciones (id_colaborador,clase_solicitud,tipo_permiso,fecha_inicio,fecha_fin,
                motivo,estado_aprobacion,dias_solicitados,fecha_resolucion,resuelto_por,notificacion_leida)
            VALUES (:cid,:clase,:tipo,:inicio,:fin,:motivo,:estado,:dias,:fecha,:usuario,0)''',
            cid=cid, clase=kind, tipo=leave_type, inicio=start, fin=end, motivo=motive, estado=state, dias=days,
            fecha=now() if aprobado else None, usuario=actor['id_usuario'] if aprobado else None)
        if aprobado:
            cur.execute("UPDATE asistencia SET estado_asistencia='JUSTIFICADA' WHERE id_colaborador=:cid AND TRUNC(fecha) BETWEEN :inicio AND :fin AND estado_asistencia='AUSENCIA'", cid=cid, inicio=start, fin=end)
        return jsonify(ok=True, dias_solicitados=days, estado=state), 201


@bp.get('/solicitudes')
@protected
def list_requests():
    with db() as (cur, actor):
        mine = request.args.get('propias') == '1'
        if mine:
            permit(actor, 'ausencias.propias.consultar')
            cid = own_id(cur, actor)
            kinds = ('PERMISO','VACACIONES')
        else:
            cid = None
            kinds = tuple(k for k,p in [('PERMISO','permisos.gestionar'),('VACACIONES','vacaciones.gestionar')] if p in actor['permisos'])
            if not kinds:
                raise DomainError('No tiene permiso para consultar solicitudes.', 403)
        result = rows(cur, '''SELECT p.*,c.nombre_completo FROM permisos_vacaciones p JOIN colaboradores c ON c.id_colaborador=p.id_colaborador
            WHERE (:cid IS NULL OR p.id_colaborador=:cid) ORDER BY p.id_permiso DESC''', cid=cid)
        result = [r for r in result if r['clase_solicitud'] in kinds]
        if not mine and 'personal.sensible' not in actor['permisos']:
            for r in result:
                r.pop('motivo', None)
        return jsonify(items=[clean(r) for r in result])


@bp.put('/solicitudes/<int:sid>/resolver')
@protected
def resolve(sid):
    data = body()
    state = data.get('estado')
    if state not in ('APROBADO','RECHAZADO'):
        raise DomainError('Seleccione aprobar o rechazar.')
    with db(True) as (cur, actor):
        s = one(cur, 'SELECT * FROM permisos_vacaciones WHERE id_permiso=:id', id=sid)
        kind = s['clase_solicitud']
        if kind not in ('PERMISO','VACACIONES'):
            raise DomainError('La solicitud anterior no tiene clasificación. Revísela antes de resolver.', 409)
        permit(actor, 'vacaciones.gestionar' if kind=='VACACIONES' else 'permisos.gestionar')
        # La solicitud de alguien inactivo no se aprueba, pero sí se puede rechazar para cerrarla.
        c = colleague(cur, s['id_colaborador'], active=state == 'APROBADO', lock=True)
        s = one(cur, 'SELECT * FROM permisos_vacaciones WHERE id_permiso=:id FOR UPDATE', id=sid)
        if s['estado_aprobacion'] != 'PENDIENTE':
            raise DomainError('La solicitud ya fue resuelta.', 409)
        subtype = 'VACACIONES' if kind=='VACACIONES' else data.get('tipo_permiso')
        if state=='APROBADO':
            if kind=='PERMISO' and subtype not in ('MEDICO','PERSONAL','OTRO'):
                raise DomainError('Seleccione el tipo de permiso antes de aprobar.')
            if kind=='VACACIONES' and int(s['dias_solicitados']) > balance(cur, c, sid)['disponibles']:
                raise DomainError('La solicitud excede el saldo disponible.', 409)
        cur.execute('''UPDATE permisos_vacaciones SET estado_aprobacion=:estado,tipo_permiso=:tipo,
            fecha_resolucion=:fecha,resuelto_por=:usuario,notificacion_leida=0 WHERE id_permiso=:id''',
            estado=state, tipo=subtype if state=='APROBADO' else s['tipo_permiso'],
            fecha=now(), usuario=actor['id_usuario'], id=sid)
        if state=='APROBADO':
            cur.execute("UPDATE asistencia SET estado_asistencia='JUSTIFICADA' WHERE id_colaborador=:cid AND TRUNC(fecha) BETWEEN :inicio AND :fin AND estado_asistencia='AUSENCIA'", cid=c['id_colaborador'], inicio=s['fecha_inicio'].date(), fin=s['fecha_fin'].date())
        return jsonify(ok=True)


@bp.get('/notificaciones')
@protected
def notifications():
    with db() as (cur, actor):
        permit(actor, 'ausencias.propias.consultar')
        try:
            cid = own_id(cur, actor)
        except DomainError:  # cuenta sin ficha de colaborador: no tiene avisos, no es un error
            return jsonify(items=[])
        items = rows(cur, '''SELECT id_permiso,clase_solicitud,fecha_inicio,fecha_fin,
            estado_aprobacion,fecha_resolucion FROM permisos_vacaciones
            WHERE id_colaborador=:cid AND notificacion_leida=0
            AND fecha_resolucion IS NOT NULL ORDER BY fecha_resolucion DESC''', cid=cid)
        return jsonify(items=[clean(item) for item in items])


@bp.post('/notificaciones/leidas')
@protected
def read_notifications():
    identifiers = body().get('ids')
    if not isinstance(identifiers, list) or not identifiers or len(identifiers) > 100:
        raise DomainError('Seleccione hasta 100 notificaciones.')
    identifiers = [positive(value, 'Notificación') for value in identifiers]
    with db(True) as (cur, actor):
        permit(actor, 'ausencias.propias.consultar')
        cid = own_id(cur, actor)
        for sid in set(identifiers):
            cur.execute('''UPDATE permisos_vacaciones SET notificacion_leida=1
                WHERE id_permiso=:id AND id_colaborador=:cid AND fecha_resolucion IS NOT NULL''', id=sid, cid=cid)
        return jsonify(ok=True)


def init_app(app):
    app.register_blueprint(bp)

    @app.cli.command('cerrar-asistencia')
    def close_attendance():
        """Genera ausencias de días completos, con zona horaria Costa Rica."""
        con = obtener_conexion()
        try:
            with con.cursor() as cur:
                total = close_days(cur, now().date()-timedelta(days=1))
            con.commit()
            print(f'Cierre completo: {total} registros nuevos.')
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

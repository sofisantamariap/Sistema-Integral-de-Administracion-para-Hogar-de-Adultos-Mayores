"""API del módulo de horas extra (Sprint 2).

Rutas bajo /api/horas-extra. Cada operación valida el permiso en Oracle en el
momento de ejecutarse, igual que Personal y Roles, por lo que un permiso retirado
deja de funcionar sin cerrar la sesión.

- Registros propios: el colaborador vinculado a la cuenta registra, edita y elimina
  sus horas mientras estén pendientes (horas.propias.*).
- Registros del equipo: consulta, registro en nombre de otro colaborador, aprobación
  y reportes (horas.consultar, horas.modificar, horas.desactivar, horas.aprobar,
  horas.reportar).
- Los montos solo se muestran a quien aprueba o tiene acceso a datos sensibles; el
  colaborador siempre ve los suyos.
"""
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal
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
from Planilla.feriados import es_feriado_obligatorio

bp = Blueprint('horas_extra', __name__, url_prefix='/api/horas-extra')
TZ = ZoneInfo('America/Costa_Rica')

ESTADOS = ('PENDIENTE', 'APROBADO', 'RECHAZADO', 'INACTIVO')
TIPOS = tuple(calculo.HORAS_JORNADA)
CATEGORIAS = (
    'Cobertura de turno',
    'Atención de residentes',
    'Emergencia',
    'Actividad institucional',
    'Labores administrativas',
    'Otro',
)
MINIMO_MINUTOS = 15

CONSULTA_SQL = '''SELECT h.*, c.nombre_completo, c.puesto, c.horario, c.dias_laborales, c.salario_mensual,
        u.nombre_completo AS resuelto_por_nombre
    FROM horas_extra h
    JOIN colaboradores c ON c.id_colaborador = h.id_colaborador
    LEFT JOIN usuarios u ON u.id_usuario = h.resuelto_por'''


def now():
    return datetime.now(TZ).replace(tzinfo=None)


@contextmanager
def db(write=False):
    con = obtener_conexion()
    try:
        with con.cursor() as cur:
            if write:
                # Misma barrera que usuarios, roles y personal: evita revocaciones durante la escritura.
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


# ---------------------------------------------------------------- utilidades

def permit(actor, *codes):
    if not set(codes) & actor['permisos']:
        raise DomainError('No tiene permiso para realizar esta acción.', 403)


def ve_montos(actor):
    return bool({'horas.aprobar', 'personal.sensible'} & actor['permisos'])


def solo_fecha(value):
    return value.date() if isinstance(value, datetime) else value


def leer_fecha(value, etiqueta):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        raise DomainError(f'{etiqueta}: ingrese una fecha válida.')
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise DomainError(f'{etiqueta}: ingrese una fecha válida.') from None


def leer_hora(value, etiqueta):
    if not isinstance(value, str) or not re.fullmatch(r'\d{2}:\d{2}', value):
        raise DomainError(f'{etiqueta}: use el formato HH:MM.')
    try:
        return datetime.strptime(value, '%H:%M').time()
    except ValueError:
        raise DomainError(f'{etiqueta}: hora inválida.') from None


def leer_mes(value):
    if not value:
        hoy = now().date()
        return hoy.replace(day=1)
    if not re.fullmatch(r'[12]\d{3}-(0[1-9]|1[0-2])', value):
        raise DomainError('Seleccione un mes válido.')
    return date(int(value[:4]), int(value[5:]), 1)


def fin_de_mes(inicio):
    siguiente = (inicio.replace(day=28) + timedelta(days=4)).replace(day=1)
    return siguiente - timedelta(days=1)


def meses_atras(inicio, cantidad):
    year, month = inicio.year, inicio.month - cantidad
    while month < 1:
        month += 12
        year -= 1
    return date(year, month, 1)


def texto(data, clave, etiqueta, limite, obligatorio=True, minimo=0):
    value = data.get(clave)
    if value is None or (isinstance(value, str) and not value.strip()):
        if obligatorio:
            raise DomainError(f'{etiqueta}: dato obligatorio.')
        return None
    if not isinstance(value, str) or len(value.strip()) > limite or len(value.strip()) < minimo:
        raise DomainError(f'{etiqueta}: entre {minimo} y {limite} caracteres.')
    return value.strip()


def numero(value):
    return None if value is None else float(value)


def colaborador(cur, cid):
    c = one(cur, 'SELECT * FROM colaboradores WHERE id_colaborador=:id', id=cid)
    return c


def _ficha_admin(cur, actor):
    """Si es administradora sin ficha, se le crea y vincula (no necesita pedirle permiso a nadie)."""
    try:
        from ficha_administracion import ficha_de_administradora
        return ficha_de_administradora(cur, actor['id_usuario'])
    except Exception:  # base de datos sin las tablas esperadas: se usa el mensaje normal
        return None


def colaborador_propio(cur, actor, obligatorio=True):
    u = one(cur, 'SELECT id_colaborador FROM usuarios WHERE id_usuario=:id', id=actor['id_usuario'])
    if not u['id_colaborador']:
        cid = _ficha_admin(cur, actor)
        if cid:
            return int(cid)
        if obligatorio:
            raise DomainError('Su cuenta no está vinculada a un colaborador. Solicite la vinculación en Gestión del personal.', 409)
        return None
    return int(u['id_colaborador'])


def registro(cur, rid, lock=False):
    if lock:
        cur.execute('SELECT id_hora_extra FROM horas_extra WHERE id_hora_extra=:id FOR UPDATE', id=rid)
    return one(cur, CONSULTA_SQL + ' WHERE h.id_hora_extra=:id', id=rid)


def alcance(cur, actor, reg, propio, equipo):
    """Indica si el actor opera sobre un registro propio o del equipo, o lo rechaza."""
    propio_id = colaborador_propio(cur, actor, obligatorio=False)
    if propio_id == int(reg['id_colaborador']) and propio in actor['permisos']:
        return 'propio'
    if equipo in actor['permisos']:
        return 'equipo'
    raise DomainError('No tiene permiso para realizar esta acción sobre este registro.', 403)


def _minutos(texto):
    horas, minutos = texto.strip().split(':')[:2]
    return int(horas) * 60 + int(minutos)


def comparar_con_jornada(fecha, inicio, fin, horario, dias):
    """Cómo calzan las horas extra con el horario del colaborador.

    SIN_HORARIO: no tiene horario; DIA_LIBRE: ese día no trabaja; CHOCA: se cruza con su
    jornada ordinaria; FUERA: es antes o después de su jornada (lo esperado).
    """
    if not horario or ' - ' not in horario or not inicio or not fin:
        return 'SIN_HORARIO'
    try:
        j_inicio, j_fin = (_minutos(x) for x in horario.split(' - '))
    except ValueError:
        return 'SIN_HORARIO'
    dias_laborales = {int(d) for d in (dias or '').split(',') if d.strip().isdigit()}
    if dias_laborales and solo_fecha(fecha).weekday() not in dias_laborales:
        return 'DIA_LIBRE'
    e_inicio = inicio.hour * 60 + inicio.minute
    e_fin = fin.hour * 60 + fin.minute
    if e_fin <= e_inicio:
        e_fin += 1440
    if j_fin <= j_inicio:
        j_fin += 1440
    for desplazamiento in (-1440, 0, 1440):
        if e_inicio < j_fin + desplazamiento and j_inicio + desplazamiento < e_fin:
            return 'CHOCA'
    return 'FUERA'


def serializar(reg, mostrar_montos):
    desde, hasta = reg['hora_inicio'], reg['hora_fin']
    horas = Decimal(str(reg['cantidad_horas'] or 0))
    feriado = bool(reg.get('es_feriado'))
    estado = reg['estado_permiso']
    if estado == 'APROBADO':
        valor, factor, pago = reg.get('valor_hora'), reg.get('factor_pago'), reg.get('pago_extra')
    elif estado == 'PENDIENTE':
        detalle = calculo.desglose(horas, reg.get('salario_mensual'), reg.get('horario'), feriado)
        valor, factor, pago = detalle['valor_hora'], detalle['factor'], detalle['monto']
    else:
        valor = factor = pago = None
    item = {
        'id': int(reg['id_hora_extra']),
        'id_colaborador': int(reg['id_colaborador']),
        'colaborador': reg['nombre_completo'],
        'puesto': reg.get('puesto'),
        'fecha': solo_fecha(reg['fecha']).isoformat(),
        'hora_inicio': desde.strftime('%H:%M') if desde else None,
        'hora_fin': hasta.strftime('%H:%M') if hasta else None,
        'jornada': reg.get('horario'),
        'dias_jornada': reg.get('dias_laborales'),
        'calce_jornada': comparar_con_jornada(reg['fecha'], desde, hasta, reg.get('horario'), reg.get('dias_laborales')),
        'horas': float(horas),
        'tipo': reg.get('tipo_horario'),
        'es_feriado': feriado,
        'categoria': reg.get('categoria_motivo'),
        'motivo': reg.get('motivo'),
        'observaciones': reg.get('observaciones'),
        'estado': estado,
        'observacion_resolucion': reg.get('observacion_resolucion'),
        'resuelto_por': reg.get('resuelto_por_nombre'),
        'fecha_registro': reg['fecha_registro'].isoformat() if reg.get('fecha_registro') else None,
        'fecha_resolucion': reg['fecha_resolucion'].isoformat() if reg.get('fecha_resolucion') else None,
        'fecha_desactivacion': reg['fecha_desactivacion'].isoformat() if reg.get('fecha_desactivacion') else None,
        'desactivado_por': int(reg['desactivado_por']) if reg.get('desactivado_por') else None,
        'factor': numero(factor),
        'valor_hora': numero(valor) if mostrar_montos else None,
        'monto': numero(pago) if mostrar_montos else None,
        'monto_estimado': estado == 'PENDIENTE',
    }
    return item


def totales(items):
    resultado = {estado.lower(): {'cantidad': 0, 'horas': 0.0, 'monto': 0.0} for estado in ESTADOS}
    for item in items:
        grupo = resultado[item['estado'].lower()]
        grupo['cantidad'] += 1
        grupo['horas'] = round(grupo['horas'] + item['horas'], 2)
        if item['monto'] is not None:
            grupo['monto'] = round(grupo['monto'] + item['monto'], 2)
    return resultado


# ------------------------------------------------------------- validaciones

def validar(cur, data, cid, excluir=None):
    """Valida un registro antes de guardarlo y devuelve los valores listos para Oracle."""
    fecha = leer_fecha(data.get('fecha'), 'Fecha')
    inicio = leer_hora(data.get('hora_inicio'), 'Hora de inicio')
    fin = leer_hora(data.get('hora_fin'), 'Hora de finalización')
    desde, hasta = calculo.periodo(fecha, inicio, fin)
    total = calculo.minutos(desde, hasta)

    if fecha > now().date():
        raise DomainError('No puede registrar horas extra de una fecha futura.')
    if hasta > now():
        raise DomainError('La hora de finalización todavía no ha ocurrido.')
    if total < MINIMO_MINUTOS:
        raise DomainError(f'El registro mínimo es de {MINIMO_MINUTOS} minutos.')
    if total > calculo.MAXIMO_DIARIO * 60:
        raise DomainError(f'Un registro no puede superar {calculo.MAXIMO_DIARIO} horas.')

    categoria = data.get('categoria')
    if categoria not in CATEGORIAS:
        raise DomainError('Seleccione el motivo de las horas extra.')
    motivo = texto(data, 'motivo', 'Detalle del motivo', 500, minimo=10)
    observaciones = texto(data, 'observaciones', 'Observaciones', 500, obligatorio=False)

    c = colaborador(cur, cid)
    if c['estado'] != 'ACTIVO':
        raise DomainError('El colaborador está inactivo.', 409)
    ingreso = solo_fecha(c.get('fecha_ingreso'))
    if ingreso and fecha < ingreso:
        raise DomainError('La fecha es anterior al ingreso del colaborador.')

    ordinarias = 0
    horario = calculo.horario_ordinario(c.get('horario'))
    vigente = solo_fecha(c.get('horario_desde'))
    laborales = {int(x) for x in (c.get('dias_laborales') or '').split(',') if x != ''}
    if horario and fecha.weekday() in laborales and (not vigente or fecha >= vigente):
        turno = calculo.periodo(fecha, *horario)
        if desde < turno[1] and turno[0] < hasta:
            raise DomainError('El horario indicado coincide con la jornada ordinaria del colaborador.')
        ordinarias = calculo.minutos(*turno)

    # Un turno de noche del día anterior termina en la madrugada de esta fecha.
    ayer = fecha - timedelta(days=1)
    if horario and horario[1] < horario[0] and ayer.weekday() in laborales and (not vigente or ayer >= vigente) \
            and desde < calculo.periodo(ayer, *horario)[1]:
        raise DomainError('El horario indicado coincide con la jornada ordinaria del colaborador.')

    cercanos = rows(cur, '''SELECT id_hora_extra, hora_inicio, hora_fin, fecha, cantidad_horas
        FROM horas_extra WHERE id_colaborador=:cid AND estado_permiso IN ('PENDIENTE','APROBADO')
        AND fecha BETWEEN :desde AND :hasta''', cid=cid, desde=fecha - timedelta(days=1), hasta=fecha + timedelta(days=1))
    acumulado = 0
    for otro in cercanos:
        if excluir is not None and int(otro['id_hora_extra']) == excluir:
            continue
        if otro['hora_inicio'] and otro['hora_fin'] and desde < otro['hora_fin'] and otro['hora_inicio'] < hasta:
            raise DomainError('Ya existe un registro pendiente o aprobado que coincide con ese horario.', 409)
        if solo_fecha(otro['fecha']) == fecha:
            acumulado += int(round(float(otro['cantidad_horas'] or 0) * 60))
    if ordinarias + acumulado + total > calculo.MAXIMO_DIARIO * 60:
        disponible = max(0, calculo.MAXIMO_DIARIO * 60 - ordinarias - acumulado) / 60
        raise DomainError(
            f'La jornada ordinaria más las horas extra no puede superar {calculo.MAXIMO_DIARIO} horas por día. '
            f'Disponible para esa fecha: {disponible:.2f} h.')

    # El feriado lo define el catálogo que registra Administración, no el formulario.
    feriado = es_feriado_obligatorio(cur, fecha)

    return {
        'fecha': fecha,
        'hora_inicio': desde,
        'hora_fin': hasta,
        'tipo_horario': calculo.tipo_jornada(desde, hasta),
        'cantidad_horas': float(calculo.horas(total)),
        'categoria_motivo': categoria,
        'motivo': motivo,
        'observaciones': observaciones,
        'es_feriado': int(feriado),
    }


# ------------------------------------------------------------------ errores

@bp.errorhandler(oracledb.Error)
def oracle_error(error):
    code = getattr(error.args[0], 'code', 0) if error.args else 0
    current_app.logger.error('Horas extra: código %s; detalle: %s', code, str(error))
    if code in (54, 60, 30006):
        return jsonify(error='Hay otra operación en curso. Intente nuevamente.'), 409
    if code in (904, 942):
        return jsonify(error='Falta actualizar la base de datos. Ejecute Backend/sql/actualizar_horas_extra.sql.'), 503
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
        propio = None
        cid = colaborador_propio(cur, actor, obligatorio=False)
        if cid:
            c = colaborador(cur, cid)
            detalle = calculo.desglose(0, c.get('salario_mensual'), c.get('horario'), False)
            propio = {
                'id': cid,
                'nombre': c['nombre_completo'],
                'puesto': c.get('puesto'),
                'horario': c.get('horario'),
                'jornada': detalle['jornada_ordinaria'],
                'valor_hora': detalle['valor_hora'],
            }
        return jsonify(
            nombre=actor['nombre_completo'],
            permisos=sorted(actor['permisos']),
            csrf=session['roles_csrf'],
            ve_montos=ve_montos(actor),
            colaborador=propio,
            reglas={
                'horas_jornada': calculo.HORAS_JORNADA,
                'factor_extra': float(calculo.FACTOR_EXTRA),
                'factor_feriado': float(calculo.FACTOR_FERIADO),
                'maximo_diario': calculo.MAXIMO_DIARIO,
                'minimo_minutos': MINIMO_MINUTOS,
                'categorias': CATEGORIAS,
            },
        )


@bp.get('/colaboradores')
@protected
def listar_colaboradores():
    with db() as (cur, actor):
        permit(actor, 'horas.consultar', 'horas.modificar')
        result = rows(cur, '''SELECT id_colaborador, nombre_completo, puesto, horario
            FROM colaboradores WHERE estado='ACTIVO' ORDER BY nombre_completo''')
        return jsonify(items=[{
            'id': int(c['id_colaborador']),
            'nombre': c['nombre_completo'],
            'puesto': c.get('puesto'),
            'jornada': calculo.jornada_colaborador(c.get('horario')),
        } for c in result])


DIAS_SEMANA = ('Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom')


@bp.get('/colaboradores/<int:cid>/disponibilidad')
@protected
def disponibilidad(cid):
    """Horario de la persona y cuántas horas extra le quedan ese día (máximo legal diario)."""
    try:
        fecha = date.fromisoformat(request.args.get('fecha', ''))
    except ValueError:
        raise DomainError('Fecha inválida.')
    with db() as (cur, actor):
        permit(actor, 'horas.modificar')
        c = colaborador(cur, cid)
        horario = calculo.horario_ordinario(c.get('horario'))
        vigente = solo_fecha(c.get('horario_desde'))
        laborales = sorted(int(x) for x in (c.get('dias_laborales') or '').split(',') if x != '')
        trabaja = bool(horario) and fecha.weekday() in laborales and (not vigente or fecha >= vigente)
        ordinarias = calculo.minutos(*calculo.periodo(fecha, *horario)) if trabaja else 0
        excluir = request.args.get('excluir', '')
        ya = rows(cur, '''SELECT id_hora_extra, cantidad_horas FROM horas_extra WHERE id_colaborador=:cid
            AND estado_permiso IN ('PENDIENTE','APROBADO') AND fecha = :fecha''', cid=cid, fecha=fecha)
        extra = sum(int(round(float(r['cantidad_horas'] or 0) * 60)) for r in ya
                    if not (excluir.isdigit() and int(r['id_hora_extra']) == int(excluir)))
        disponible = max(0, calculo.MAXIMO_DIARIO * 60 - ordinarias - extra)
        return jsonify(
            horario=c.get('horario'),
            dias=[DIAS_SEMANA[d] for d in laborales],
            trabaja_ese_dia=trabaja,
            horas_ordinarias=float(calculo.horas(ordinarias)),
            horas_extra_registradas=float(calculo.horas(extra)),
            horas_disponibles=float(calculo.horas(disponible)),
            maximo_diario=calculo.MAXIMO_DIARIO,
        )


# ---------------------------------------------------------------- registros

@bp.get('/registros')
@protected
def listar():
    desde = leer_fecha(request.args.get('desde'), 'Desde')
    hasta = leer_fecha(request.args.get('hasta'), 'Hasta')
    if hasta < desde:
        raise DomainError('El rango de fechas es inválido.')
    if (hasta - desde).days > 366:
        raise DomainError('Consulte como máximo un año a la vez.')
    estado = request.args.get('estado', '')
    if estado not in ('',) + ESTADOS:
        raise DomainError('Estado inválido.')
    tipo = request.args.get('tipo', '')
    if tipo not in ('', 'FERIADO') + TIPOS:
        raise DomainError('Tipo de hora extra inválido.')
    buscar = request.args.get('q', '').strip().lower()[:100]
    puesto = request.args.get('puesto', '').strip()[:100]

    with db() as (cur, actor):
        propios = request.args.get('propios') == '1'
        if propios:
            permit(actor, 'horas.propias.consultar')
            cid = colaborador_propio(cur, actor)
            montos = True
        else:
            permit(actor, 'horas.consultar')
            raw = request.args.get('id_colaborador', '')
            if raw and (not raw.isdigit() or int(raw) < 1):
                raise DomainError('Colaborador inválido.')
            cid = int(raw) if raw else None
            montos = ve_montos(actor)
        result = rows(cur, CONSULTA_SQL + '''
            WHERE h.fecha BETWEEN :desde AND :hasta
              AND (:cid IS NULL OR h.id_colaborador = :cid)
              AND (:estado IS NULL OR h.estado_permiso = :estado)
            ORDER BY h.fecha DESC, h.hora_inicio DESC''', desde=desde, hasta=hasta, cid=cid, estado=estado or None)
        propio_id = colaborador_propio(cur, actor, obligatorio=False)
        aprueba = 'horas.aprobar' in actor['permisos']

    items = [serializar(r, montos) for r in result]
    for item in items:
        item['es_propio'] = item['id_colaborador'] == propio_id
        item['puede_resolver'] = aprueba and not item['es_propio'] and item['estado'] == 'PENDIENTE'
    if buscar:
        items = [i for i in items if buscar in (i['colaborador'] or '').lower()]
    if puesto:
        items = [i for i in items if (i['puesto'] or '') == puesto]
    if tipo == 'FERIADO':
        items = [i for i in items if i['es_feriado']]
    elif tipo:
        items = [i for i in items if i['tipo'] == tipo]
    return jsonify(
        items=items, totales=totales(items), ve_montos=montos,
        pendientes_por_aprobar=totales(i for i in items if i['puede_resolver'])['pendiente'],
    )


@bp.get('/registros/<int:rid>')
@protected
def detalle(rid):
    with db() as (cur, actor):
        reg = registro(cur, rid)
        modo = alcance(cur, actor, reg, 'horas.propias.consultar', 'horas.consultar')
        montos = modo == 'propio' or ve_montos(actor)
        item = serializar(reg, montos)
        calculo_actual = calculo.desglose(Decimal(str(reg['cantidad_horas'] or 0)), reg.get('salario_mensual'),
                                          reg.get('horario'), bool(reg.get('es_feriado')))
        if not montos:
            for clave in ('salario_mensual', 'salario_diario', 'valor_hora', 'monto'):
                calculo_actual[clave] = None
        item['calculo'] = calculo_actual
        return jsonify(item)


@bp.post('/registros')
@protected
def crear():
    data = body()
    with db(True) as (cur, actor):
        propio = colaborador_propio(cur, actor, obligatorio=False)
        destino = data.get('id_colaborador')
        if destino in (None, '', propio):
            permit(actor, 'horas.propias.solicitar')
            cid = colaborador_propio(cur, actor)
        else:
            permit(actor, 'horas.modificar')
            if type(destino) is not int or destino < 1:
                raise DomainError('Seleccione un colaborador válido.')
            cid = destino
        valores = validar(cur, data, cid)
        cur.execute('''INSERT INTO horas_extra (id_colaborador, fecha, hora_inicio, hora_fin, tipo_horario,
                cantidad_horas, categoria_motivo, motivo, observaciones, es_feriado, estado_permiso,
                registrado_por, fecha_registro, notificacion_leida)
            VALUES (:cid, :fecha, :hora_inicio, :hora_fin, :tipo_horario, :cantidad_horas, :categoria_motivo,
                :motivo, :observaciones, :es_feriado, 'PENDIENTE', :usuario, :registro, 1)''',
            cid=cid, usuario=actor['id_usuario'], registro=now(), **valores)
        return jsonify(ok=True, horas=valores['cantidad_horas'], tipo=valores['tipo_horario']), 201


@bp.put('/registros/<int:rid>')
@protected
def editar(rid):
    data = body()
    with db(True) as (cur, actor):
        reg = registro(cur, rid, lock=True)
        alcance(cur, actor, reg, 'horas.propias.modificar', 'horas.modificar')
        if reg['estado_permiso'] != 'PENDIENTE':
            raise DomainError('Solo se pueden editar registros pendientes.', 409)
        valores = validar(cur, data, int(reg['id_colaborador']), excluir=rid)
        cur.execute('''UPDATE horas_extra SET fecha=:fecha, hora_inicio=:hora_inicio, hora_fin=:hora_fin,
                tipo_horario=:tipo_horario, cantidad_horas=:cantidad_horas, categoria_motivo=:categoria_motivo,
                motivo=:motivo, observaciones=:observaciones, es_feriado=:es_feriado
            WHERE id_hora_extra=:id AND estado_permiso='PENDIENTE' ''', id=rid, **valores)
        return jsonify(ok=True, horas=valores['cantidad_horas'], tipo=valores['tipo_horario'])


@bp.delete('/registros/<int:rid>')
@protected
def desactivar(rid):
    with db(True) as (cur, actor):
        reg = registro(cur, rid, lock=True)
        alcance(cur, actor, reg, 'horas.propias.eliminar', 'horas.desactivar')
        if reg['estado_permiso'] != 'PENDIENTE':
            raise DomainError('Solo se pueden desactivar registros pendientes.', 409)
        cur.execute('''UPDATE horas_extra SET estado_permiso='INACTIVO',
                fecha_desactivacion=:fecha, desactivado_por=:usuario
            WHERE id_hora_extra=:id AND estado_permiso='PENDIENTE' ''',
            id=rid, fecha=now(), usuario=actor['id_usuario'])
        return jsonify(ok=True)


@bp.put('/registros/<int:rid>/resolver')
@protected
def resolver(rid):
    data = body()
    estado = data.get('estado')
    if estado not in ('APROBADO', 'RECHAZADO'):
        raise DomainError('Seleccione aprobar o rechazar.')
    observacion = texto(data, 'observacion', 'Observación', 500,
                        obligatorio=estado == 'RECHAZADO', minimo=5 if estado == 'RECHAZADO' else 0)
    with db(True) as (cur, actor):
        permit(actor, 'horas.aprobar')
        reg = registro(cur, rid, lock=True)
        if colaborador_propio(cur, actor, obligatorio=False) == int(reg['id_colaborador']):
            raise DomainError('No puede resolver sus propias horas extra.', 403)
        if reg['estado_permiso'] != 'PENDIENTE':
            raise DomainError('El registro ya fue resuelto.', 409)
        valor = factor = pago = None
        feriado = bool(reg.get('es_feriado'))
        if estado == 'APROBADO':
            # Se confirma contra el catálogo vigente por si el feriado se registró después de la solicitud.
            feriado = es_feriado_obligatorio(cur, solo_fecha(reg['fecha']))
            detalle_pago = calculo.desglose(Decimal(str(reg['cantidad_horas'] or 0)), reg.get('salario_mensual'),
                                            reg.get('horario'), feriado)
            if detalle_pago['valor_hora'] is None:
                raise DomainError('Registre el salario mensual del colaborador antes de aprobar.', 409)
            valor, factor, pago = detalle_pago['valor_hora'], detalle_pago['factor'], detalle_pago['monto']
        cur.execute('''UPDATE horas_extra SET estado_permiso=:estado, observacion_resolucion=:observacion,
                valor_hora=:valor, factor_pago=:factor, pago_extra=:pago, fecha_resolucion=:fecha,
                resuelto_por=:usuario, notificacion_leida=0, es_feriado=:feriado
            WHERE id_hora_extra=:id''', estado=estado, observacion=observacion, valor=valor, factor=factor,
            pago=pago, fecha=now(), usuario=actor['id_usuario'], feriado=int(feriado), id=rid)
        return jsonify(ok=True, estado=estado, monto=pago)


@bp.get('/registros/<int:rid>/comprobante')
@protected
def comprobante(rid):
    with db() as (cur, actor):
        reg = registro(cur, rid)
        modo = alcance(cur, actor, reg, 'horas.propias.exportar', 'horas.reportar')
        if reg['estado_permiso'] != 'APROBADO':
            raise DomainError('El comprobante solo está disponible para horas aprobadas.', 409)
        c = colaborador(cur, int(reg['id_colaborador']))
        item = serializar(reg, True)
        item['numero'] = f"HE-{int(reg['id_hora_extra']):06d}"
        item['identificacion'] = c.get('identificacion') if modo == 'propio' or 'personal.sensible' in actor['permisos'] else None
        item['jornada_ordinaria'] = calculo.jornada_colaborador(c.get('horario'))
        item['horas_jornada'] = calculo.HORAS_JORNADA[item['jornada_ordinaria']]
        item['emitido'] = now().isoformat(timespec='minutes')
        return jsonify(item)


# ------------------------------------------------------ colaborador y meses

def resumen_por_meses(cur, cid, inicio, cantidad, montos):
    desde = meses_atras(inicio, cantidad - 1)
    hasta = fin_de_mes(inicio)
    result = rows(cur, '''SELECT fecha, cantidad_horas, pago_extra FROM horas_extra
        WHERE estado_permiso='APROBADO' AND fecha BETWEEN :desde AND :hasta
          AND (:cid IS NULL OR id_colaborador=:cid)''', desde=desde, hasta=hasta, cid=cid)
    meses = []
    for indice in range(cantidad):
        mes = meses_atras(inicio, cantidad - 1 - indice)
        del_mes = [r for r in result if solo_fecha(r['fecha']).replace(day=1) == mes]
        meses.append({
            'mes': mes.strftime('%Y-%m'),
            'horas': round(sum(float(r['cantidad_horas'] or 0) for r in del_mes), 2),
            'monto': round(sum(float(r['pago_extra'] or 0) for r in del_mes), 2) if montos else None,
            'registros': len(del_mes),
        })
    return meses


@bp.get('/colaboradores/<int:cid>/resumen')
@protected
def resumen_colaborador(cid):
    inicio = leer_mes(request.args.get('mes'))
    with db() as (cur, actor):
        propio = colaborador_propio(cur, actor, obligatorio=False) == cid
        if propio and 'horas.propias.consultar' in actor['permisos']:
            montos = True
        else:
            permit(actor, 'horas.consultar')
            montos = ve_montos(actor)
        c = colaborador(cur, cid)
        detalle_jornada = calculo.desglose(0, c.get('salario_mensual'), c.get('horario'), False)
        result = rows(cur, CONSULTA_SQL + '''
            WHERE h.id_colaborador=:cid AND h.fecha BETWEEN :desde AND :hasta
            ORDER BY h.fecha DESC, h.hora_inicio DESC''', cid=cid, desde=inicio, hasta=fin_de_mes(inicio))
        items = [serializar(r, montos) for r in result]
        return jsonify(
            colaborador={
                'id': cid,
                'nombre': c['nombre_completo'],
                'puesto': c.get('puesto'),
                'estado': c.get('estado'),
                'horario': c.get('horario'),
                'jornada': detalle_jornada['jornada_ordinaria'],
                'horas_jornada': detalle_jornada['horas_jornada'],
                'salario_mensual': detalle_jornada['salario_mensual'] if montos else None,
                'valor_hora': detalle_jornada['valor_hora'] if montos else None,
            },
            mes=inicio.strftime('%Y-%m'),
            items=items,
            totales=totales(items),
            meses=resumen_por_meses(cur, cid, inicio, 6, montos),
            ve_montos=montos,
            puede_editar_salario={'horas.aprobar', 'personal.sensible'} <= actor['permisos'],
        )


@bp.put('/colaboradores/<int:cid>/salario')
@protected
def actualizar_salario(cid):
    value = body().get('salario_mensual')
    if type(value) not in (int, float) or not 0 < value <= 100_000_000:
        raise DomainError('Ingrese un salario mensual válido.')
    with db(True) as (cur, actor):
        permit(actor, 'horas.aprobar')
        permit(actor, 'personal.sensible')
        cur.execute('SELECT id_colaborador FROM colaboradores WHERE id_colaborador=:id FOR UPDATE', id=cid)
        colaborador(cur, cid)
        cur.execute('UPDATE colaboradores SET salario_mensual=:salario WHERE id_colaborador=:id',
                    salario=round(float(value), 2), id=cid)
        return jsonify(ok=True)


@bp.get('/resumen-mensual')
@protected
def resumen_mensual():
    inicio = leer_mes(request.args.get('mes'))
    with db() as (cur, actor):
        permit(actor, 'horas.consultar', 'horas.reportar')
        montos = ve_montos(actor)
        pendientes = rows(cur, '''SELECT COUNT(*) AS cantidad, SUM(cantidad_horas) AS horas FROM horas_extra
            WHERE estado_permiso='PENDIENTE' ''')[0]
        # El reporte general conserva su total histórico. La tarea de aprobación
        # usa el mismo mes inicial de la pantalla y excluye las solicitudes propias.
        revision = {'cantidad': 0, 'horas': 0}
        todas = {'cantidad': 0, 'horas': 0}
        if 'horas.aprobar' in actor['permisos']:
            propio_id = colaborador_propio(cur, actor, obligatorio=False)
            # Para el panel principal: todas las pendientes que puede aprobar, de cualquier mes,
            # para que una solicitud del mes anterior no quede oculta.
            todas = rows(cur, '''SELECT COUNT(*) AS cantidad, SUM(h.cantidad_horas) AS horas
                FROM horas_extra h
                WHERE h.estado_permiso='PENDIENTE'
                  AND (:propio IS NULL OR h.id_colaborador <> :propio)''', propio=propio_id)[0]
            revision = rows(cur, '''SELECT COUNT(*) AS cantidad, SUM(h.cantidad_horas) AS horas
                FROM horas_extra h
                JOIN colaboradores c ON c.id_colaborador = h.id_colaborador
                WHERE h.estado_permiso='PENDIENTE'
                  AND h.fecha BETWEEN :desde AND :hasta
                  AND (:propio IS NULL OR h.id_colaborador <> :propio)''',
                desde=inicio, hasta=fin_de_mes(inicio), propio=propio_id)[0]
        return jsonify(
            meses=resumen_por_meses(cur, None, inicio, 6, montos),
            pendientes={'cantidad': int(pendientes['cantidad'] or 0), 'horas': float(pendientes['horas'] or 0)},
            pendientes_por_aprobar={'cantidad': int(revision['cantidad'] or 0), 'horas': float(revision['horas'] or 0)},
            pendientes_por_aprobar_total={'cantidad': int(todas['cantidad'] or 0), 'horas': float(todas['horas'] or 0)},
            periodo={'desde': inicio.isoformat(), 'hasta': fin_de_mes(inicio).isoformat()},
            ve_montos=montos,
        )


# ----------------------------------------------------------- notificaciones

@bp.get('/notificaciones')
@protected
def notificaciones():
    with db() as (cur, actor):
        permit(actor, 'horas.propias.consultar')
        cid = colaborador_propio(cur, actor, obligatorio=False)
        if not cid:
            return jsonify(items=[])
        result = rows(cur, '''SELECT id_hora_extra, fecha, cantidad_horas, estado_permiso, fecha_resolucion,
                observacion_resolucion FROM horas_extra
            WHERE id_colaborador=:cid AND notificacion_leida=0 AND fecha_resolucion IS NOT NULL
            ORDER BY fecha_resolucion DESC''', cid=cid)
        return jsonify(items=[{
            'id': int(r['id_hora_extra']),
            'fecha': solo_fecha(r['fecha']).isoformat(),
            'horas': float(r['cantidad_horas'] or 0),
            'estado': r['estado_permiso'],
            'observacion': r.get('observacion_resolucion'),
            'fecha_resolucion': r['fecha_resolucion'].isoformat(),
        } for r in result])


@bp.post('/notificaciones/leidas')
@protected
def marcar_leidas():
    ids = body().get('ids')
    if not isinstance(ids, list) or not ids or len(ids) > 100 or any(type(x) is not int or x < 1 for x in ids):
        raise DomainError('Seleccione hasta 100 notificaciones.')
    with db(True) as (cur, actor):
        permit(actor, 'horas.propias.consultar')
        cid = colaborador_propio(cur, actor)
        for rid in set(ids):
            cur.execute('''UPDATE horas_extra SET notificacion_leida=1
                WHERE id_hora_extra=:id AND id_colaborador=:cid AND fecha_resolucion IS NOT NULL''', id=rid, cid=cid)
        return jsonify(ok=True)


def init_app(app):
    app.register_blueprint(bp)

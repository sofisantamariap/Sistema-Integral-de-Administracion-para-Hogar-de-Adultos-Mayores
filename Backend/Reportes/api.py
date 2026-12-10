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
        # Se arma dentro del bloque para leer la descripción (CLOB) con la conexión abierta.
        items = [{'fecha': (f['fecha'].date() if isinstance(f['fecha'], datetime) else f['fecha']).isoformat()
                  if hasattr(f['fecha'], 'isoformat') else str(f['fecha'])[:10],
                  'donante': f['donante'], 'tipo': f['tipo'], 'monto': numero(f['monto']) if f['monto'] is not None else None,
                  'metodo': f['metodo'], 'descripcion': _texto(f['descripcion'])} for f in filas]
    return jsonify(items=items)


ESTADOS_ASISTENCIA = ('PUNTUAL', 'TARDANZA', 'AUSENCIA', 'JUSTIFICADA')
NOMBRE_ESTADO = {'PUNTUAL': 'Puntual', 'TARDANZA': 'Tardanza', 'AUSENCIA': 'Ausencia', 'JUSTIFICADA': 'Justificada'}


def _dia(valor):
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    return date.fromisoformat(str(valor)[:10]) if valor else None


def _hora(valor):
    if isinstance(valor, datetime):
        return valor.strftime('%H:%M')
    texto = str(valor or '')
    return texto[11:16] if len(texto) >= 16 else texto[:5]


def _texto(valor):
    """Texto de una columna; las columnas CLOB llegan como LOB y se leen aquí, con el cursor abierto."""
    if valor is None:
        return ''
    if hasattr(valor, 'read'):
        valor = valor.read()
    return str(valor)


def sin_tildes(texto):
    """Para ordenar alfabéticamente en español (Álvaro antes que Berta)."""
    import unicodedata
    return ''.join(c for c in unicodedata.normalize('NFD', (texto or '').lower()) if unicodedata.category(c) != 'Mn')


def asistencia_del_mes(cur, desde, hasta, ver_notas=True):
    """ver_notas: las observaciones pueden traer motivos médicos o personales; solo con personal.sensible."""
    filas = rows(cur, """SELECT a.fecha, a.hora_entrada, a.hora_salida, a.estado_asistencia, a.observaciones,
            c.id_colaborador, c.nombre_completo, c.puesto
        FROM asistencia a JOIN colaboradores c ON c.id_colaborador = a.id_colaborador
        WHERE a.fecha >= :desde AND a.fecha < :hasta ORDER BY a.fecha, c.nombre_completo""", desde=desde, hasta=hasta)
    personas = {}
    for f in filas:
        p = personas.setdefault(int(f['id_colaborador']), {
            'colaborador': _texto(f['nombre_completo']), 'puesto': _texto(f['puesto']), 'dias': 0,
            **{e.lower(): 0 for e in ESTADOS_ASISTENCIA}})
        estado = (f['estado_asistencia'] or '').upper()
        p['dias'] += 1
        if estado in ESTADOS_ASISTENCIA:
            p[estado.lower()] += 1
    detalle = [{'fecha': _dia(f['fecha']).isoformat(), 'colaborador': _texto(f['nombre_completo']), 'puesto': _texto(f['puesto']),
                'entrada': _hora(f['hora_entrada']), 'salida': _hora(f['hora_salida']),
                'estado': NOMBRE_ESTADO.get((f['estado_asistencia'] or '').upper(), f['estado_asistencia'] or ''),
                'observaciones': _texto(f['observaciones'])} for f in filas]
    if not ver_notas:
        for d in detalle:
            d.pop('observaciones')
    items = sorted(personas.values(), key=lambda p: sin_tildes(p['colaborador']))
    totales = {e.lower(): sum(p[e.lower()] for p in items) for e in ESTADOS_ASISTENCIA}
    return {'items': items, 'detalle': detalle, 'totales': totales}


def _edad_hoy(fila):
    """Edad cumplida hoy; la columna EDAD solo guarda la que tenía cuando se registró."""
    from Residentes.api import edad
    valor = edad(_dia(fila['fecha_nacimiento']) if fila['fecha_nacimiento'] else None, fila['edad'], hoy())
    return '' if valor is None else valor


def _permitir(actor, area):
    if not AREAS[area] & actor['permisos']:
        raise DomainError('No tiene permiso para este reporte.', 403)


@bp.get('/asistencia')
@protected
def reporte_asistencia():
    """Resumen mensual de asistencia por colaborador: puntualidad, tardanzas, ausencias y justificaciones."""
    desde = leer_mes(request.args.get('mes'))
    hasta = (desde + timedelta(days=32)).replace(day=1)
    with db() as (cur, actor):
        _permitir(actor, 'colaboradores')
        datos = asistencia_del_mes(cur, desde, hasta, 'personal.sensible' in actor['permisos'])
    datos['mes'] = desde.strftime('%Y-%m')
    return jsonify(datos)


@bp.get('/exportar/<tipo>')
@protected
def exportar(tipo):
    """Descarga el reporte del mes en Excel (.xlsx)."""
    from excel_simple import respuesta_xlsx
    desde = leer_mes(request.args.get('mes'))
    hasta = (desde + timedelta(days=32)).replace(day=1)
    mes = desde.strftime('%Y-%m')
    with db() as (cur, actor):
        if tipo == 'asistencia':
            _permitir(actor, 'colaboradores')
            notas = 'personal.sensible' in actor['permisos']
            datos = asistencia_del_mes(cur, desde, hasta, notas)
            hojas = [('Resumen', ['Colaborador', 'Puesto', 'Días registrados', 'Puntual', 'Tardanza', 'Ausencia', 'Justificada'],
                      [[p['colaborador'], p['puesto'], p['dias'], p['puntual'], p['tardanza'], p['ausencia'], p['justificada']]
                       for p in datos['items']]),
                     ('Detalle', ['Fecha', 'Colaborador', 'Puesto', 'Entrada', 'Salida', 'Estado'] + ['Observaciones'] * notas,
                      [[d['fecha'], d['colaborador'], d['puesto'], d['entrada'], d['salida'], d['estado']] + [d.get('observaciones')] * notas
                       for d in datos['detalle']])]
        elif tipo == 'horas':
            _permitir(actor, 'horas')
            montos = bool({'horas.aprobar', 'personal.sensible'} & actor['permisos'])
            filas = rows(cur, """SELECT h.fecha, h.hora_inicio, h.hora_fin, h.cantidad_horas, h.tipo_horario, h.es_feriado, h.categoria_motivo,
                    h.pago_extra, c.nombre_completo, c.puesto
                FROM horas_extra h JOIN colaboradores c ON c.id_colaborador = h.id_colaborador
                WHERE h.estado_permiso = 'APROBADO' AND h.fecha >= :desde AND h.fecha < :hasta
                ORDER BY c.nombre_completo, h.fecha""", desde=desde, hasta=hasta)
            encabezados = ['Colaborador', 'Puesto', 'Fecha', 'Inicio', 'Fin', 'Horas', 'Tipo', 'Motivo']
            if montos:
                encabezados.append('Monto (CRC)')
            datos_filas = []
            for f in filas:
                fila = [f['nombre_completo'], f['puesto'] or '', _dia(f['fecha']).isoformat(), _hora(f['hora_inicio']),
                        _hora(f['hora_fin']), numero(f['cantidad_horas']),
                        ('Feriado' if f['es_feriado'] in (1, '1', 'S', True) else (f['tipo_horario'] or '').capitalize()),
                        f['categoria_motivo'] or '']
                if montos:
                    fila.append(numero(f['pago_extra']))
                datos_filas.append(fila)
            hojas = [('Horas extra aprobadas', encabezados, datos_filas)]
        elif tipo == 'donaciones':
            _permitir(actor, 'donaciones')
            filas = rows(cur, """SELECT fecha, donante, tipo, monto, metodo, descripcion FROM fm_donaciones
                WHERE estado = 'ACTIVA' AND fecha >= :desde AND fecha < :hasta ORDER BY fecha, id_donacion""",
                         desde=desde, hasta=hasta)
            hojas = [('Donaciones', ['Fecha', 'Donante', 'Tipo', 'Monto (CRC)', 'Método', 'Descripción'],
                      [[_dia(f['fecha']).isoformat(), f['donante'], 'Dinero' if f['tipo'] == 'MONETARIA' else 'En especie',
                        numero(f['monto']) if f['monto'] is not None else '', f['metodo'],
                        (f['descripcion'].read() if hasattr(f['descripcion'], 'read') else f['descripcion']) or '']
                       for f in filas])]
        elif tipo == 'residentes':
            _permitir(actor, 'residentes')
            filas = rows(cur, """SELECT nombre_completo, identificacion, fecha_nacimiento, edad, genero, estado_civil,
                    tipo_sangre, telefono, estado, habitacion FROM adultos_mayores ORDER BY nombre_completo""")
            hojas = [('Residentes', ['Nombre', 'Cédula', 'Fecha de nacimiento', 'Edad', 'Género', 'Estado civil',
                                     'Tipo de sangre', 'Teléfono', 'Estado', 'Habitación'],
                      [[f['nombre_completo'], f['identificacion'] or '',
                        _dia(f['fecha_nacimiento']).isoformat() if f['fecha_nacimiento'] else '',
                        _edad_hoy(f), f['genero'] or '', f['estado_civil'] or '',
                        f['tipo_sangre'] or '', f['telefono'] or '', f['estado'] or '', f['habitacion'] or '']
                       for f in filas])]
            mes = hoy().isoformat()
        else:
            raise DomainError('Reporte no disponible.', 404)
    return respuesta_xlsx(f'{tipo}-{mes}.xlsx', hojas)


@bp.errorhandler(oracledb.Error)
def oracle_error(error):
    current_app.logger.error('Reportes: %s', error)
    return jsonify(error='No se pudieron calcular los reportes. Revise la conexión.'), 503


def init_app(app):
    app.register_blueprint(bp)

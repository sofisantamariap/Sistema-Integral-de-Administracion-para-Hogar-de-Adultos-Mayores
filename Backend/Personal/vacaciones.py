"""Política de vacaciones y saldo por períodos completos."""
from datetime import datetime, time, timedelta

import oracledb

from roles.service import DomainError, rows

SEMANAS_PERIODO = 50
MINIMO_DIAS = 12
DIAS_POR_ANIO = 12   # 1 día por mes trabajado (art. 153); no se acumulan más de un año (art. 159)
MAXIMO_DIAS = 365


def es_administrador(cur, usuario):
    return bool(rows(cur, '''SELECT r.id_rol FROM usuarios_roles ur
        JOIN roles r ON r.id_rol=ur.id_rol
        WHERE ur.id_usuario=:usuario AND r.estado='ACTIVO'
          AND LOWER(TRIM(r.nombre_rol))='administrador' ''', usuario=usuario))


def exigir_administrador(cur, usuario):
    if not es_administrador(cur, usuario):
        raise DomainError('Solo el administrador puede configurar la política de vacaciones.', 403)


def politicas(cur):
    try:
        result = rows(cur, '''SELECT id_politica, dias_por_periodo, vigente_desde, creado_por, motivo
            FROM vacaciones_politicas ORDER BY vigente_desde, id_politica''')
    except oracledb.Error as error:
        code = getattr(error.args[0], 'code', 0) if error.args else 0
        if code in (904, 942):
            raise DomainError('Falta actualizar la política de vacaciones en Oracle. Reinicie el sistema con iniciar_roles.py para prepararla.', 503) from None
        raise
    if not result:
        raise DomainError('Falta preparar la política de vacaciones. Reinicie el sistema.', 503)
    return result


def dias_laborales(colaborador):
    try:
        dias = {int(value) for value in (colaborador.get('dias_laborales') or '').split(',')}
        if not dias or not dias <= set(range(7)):
            raise ValueError()
        return dias
    except ValueError:
        raise DomainError('Solicite primero la asignación de un horario laboral válido.', 409)


def meses_completos(desde, hasta):
    meses = (hasta.year - desde.year) * 12 + hasta.month - desde.month
    return max(0, meses - (hasta.day < desde.day))


def saldo(cur, colaborador, hoy, excluir=None):
    """Vacaciones según el Código de Trabajo de Costa Rica.

    - Art. 153: dos semanas de vacaciones pagadas por cada 50 semanas de trabajo; mientras tanto se
      gana en forma proporcional: 1 día por cada mes completo trabajado.
    - Art. 159: las vacaciones no se acumulan; la persona debe disfrutarlas. Por eso solo cuentan los
      días ganados en los últimos 12 meses (como máximo 12 días).
    """
    if not colaborador['fecha_ingreso']:
        raise DomainError('Falta la fecha de ingreso del colaborador.', 409)
    ingreso = colaborador['fecha_ingreso'].date()
    dias_laborales(colaborador)
    meses = meses_completos(ingreso, hoy)
    ganados = min(meses, DIAS_POR_ANIO)
    inicio_ventana = max(ingreso, hoy - timedelta(days=365))
    items = rows(cur, '''SELECT id_permiso,dias_solicitados,estado_aprobacion,fecha_inicio FROM permisos_vacaciones
        WHERE id_colaborador=:cid AND clase_solicitud='VACACIONES'
          AND estado_aprobacion IN ('PENDIENTE','APROBADO')''', cid=colaborador['id_colaborador'])

    def fecha(valor):
        return valor.date() if isinstance(valor, datetime) else valor

    utilizados = sum(int(item['dias_solicitados'] or 0) for item in items if item['estado_aprobacion'] == 'APROBADO'
                     and (item.get('fecha_inicio') is None or fecha(item['fecha_inicio']) >= inicio_ventana))
    reservados = sum(int(item['dias_solicitados'] or 0) for item in items
                     if item['estado_aprobacion'] == 'PENDIENTE' and item['id_permiso'] != excluir)
    return dict(acumulados=ganados, utilizados=utilizados, reservados=reservados,
                disponibles=max(0, ganados - utilizados - reservados), meses_trabajados=meses)

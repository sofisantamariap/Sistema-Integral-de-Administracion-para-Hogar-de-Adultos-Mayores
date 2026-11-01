"""Política de vacaciones y saldo por períodos completos."""
from datetime import datetime, time, timedelta

import oracledb

from roles.service import DomainError, rows

SEMANAS_PERIODO = 50
MINIMO_DIAS = 12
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


def saldo(cur, colaborador, hoy, excluir=None):
    if not colaborador['fecha_ingreso']:
        raise DomainError('Falta la fecha de ingreso del colaborador.', 409)
    ingreso = colaborador['fecha_ingreso'].date()
    dias_semana = dias_laborales(colaborador)
    historial = politicas(cur)
    duracion = SEMANAS_PERIODO * 7
    periodos = max(0, (hoy - ingreso).days // duracion)
    acumulados = 0
    indice = 0
    for numero in range(1, periodos + 1):
        cierre = datetime.combine(ingreso + timedelta(days=numero * duracion), time.min)
        while indice + 1 < len(historial) and historial[indice + 1]['vigente_desde'] <= cierre:
            indice += 1
        acumulados += max(int(historial[indice]['dias_por_periodo']), 2 * len(dias_semana))
    items = rows(cur, '''SELECT id_permiso,dias_solicitados,estado_aprobacion FROM permisos_vacaciones
        WHERE id_colaborador=:cid AND clase_solicitud='VACACIONES'
          AND estado_aprobacion IN ('PENDIENTE','APROBADO')''', cid=colaborador['id_colaborador'])
    utilizados = sum(int(item['dias_solicitados'] or 0) for item in items if item['estado_aprobacion'] == 'APROBADO')
    reservados = sum(int(item['dias_solicitados'] or 0) for item in items
                     if item['estado_aprobacion'] == 'PENDIENTE' and item['id_permiso'] != excluir)
    return dict(acumulados=acumulados, utilizados=utilizados, reservados=reservados,
                disponibles=max(0, acumulados - utilizados - reservados))

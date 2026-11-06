"""Consulta del catálogo de feriados que registra Administración.

Lo usan el cálculo salarial, el registro de horas extra (para saber si una fecha
es feriado sin depender de lo que marque el colaborador) y el cierre de asistencia
(para no generar ausencias en días feriados de pago obligatorio).
"""
from datetime import date, datetime

import oracledb

from roles.service import DomainError, rows


def _fecha(value):
    return value.date() if isinstance(value, datetime) else value


def feriados_entre(cur, desde, hasta, solo_obligatorios=False):
    """Devuelve {fecha: {'descripcion', 'pago_obligatorio'}} de los feriados activos del rango."""
    try:
        result = rows(cur, '''SELECT fecha, descripcion, pago_obligatorio FROM feriados
            WHERE estado='ACTIVO' AND fecha BETWEEN :desde AND :hasta
            ORDER BY fecha''', desde=desde, hasta=hasta)
    except oracledb.Error as error:
        code = getattr(error.args[0], 'code', 0) if error.args else 0
        if code in (904, 942):
            raise DomainError('Falta preparar el catálogo de feriados en Oracle. Reinicie el sistema con '
                              'Iniciar-Sistema.bat o ejecute Backend/sql/actualizar_calculo_salarial.sql.', 503) from None
        raise
    catalogo = {}
    for item in result:
        obligatorio = bool(int(item['pago_obligatorio'] or 0))
        if solo_obligatorios and not obligatorio:
            continue
        catalogo[_fecha(item['fecha'])] = {'descripcion': item['descripcion'], 'pago_obligatorio': obligatorio}
    return catalogo


def es_feriado_obligatorio(cur, dia: date):
    return dia in feriados_entre(cur, dia, dia, solo_obligatorios=True)

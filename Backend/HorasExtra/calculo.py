"""Reglas de jornada y pago de horas extra según el Código de Trabajo de Costa Rica.

Referencias (Código de Trabajo, arts. 136 a 140 y 152; guía de jornadas del MTSS):
- Jornada diurna: entre 5:00 y 19:00, máximo 8 horas diarias.
- Jornada nocturna: entre 19:00 y 5:00, máximo 6 horas diarias.
- Jornada mixta: incluye horas nocturnas sin exceder 3 horas y media; máximo 7 horas.
- La jornada ordinaria más la extraordinaria no puede superar 12 horas por día.
- La hora extra se paga con un 50 % adicional (tiempo y medio).
- La hora extra laborada en día feriado se paga doble sobre el tiempo y medio (triple).

El valor de la hora ordinaria se obtiene del salario diario (salario mensual / 30)
dividido entre las horas de la jornada ordinaria del colaborador. Por eso, a igual
salario, la hora de una jornada nocturna vale más que la de una diurna.
"""
from datetime import datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP

HORAS_JORNADA = {'DIURNA': 8, 'MIXTA': 7, 'NOCTURNA': 6}
FACTOR_EXTRA = Decimal('1.5')
FACTOR_FERIADO = Decimal('3')
MAXIMO_DIARIO = 12
DIAS_MES = 30

INICIO_DIURNO = time(5, 0)
FIN_DIURNO = time(19, 0)
LIMITE_MIXTA_MINUTOS = 210  # 3 horas y media de tramo nocturno


def _centimos(valor):
    return Decimal(valor).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def periodo(fecha, inicio, fin):
    """Convierte una fecha y dos horas en un intervalo; si el fin es menor, termina al día siguiente."""
    desde = datetime.combine(fecha, inicio)
    hasta = datetime.combine(fecha, fin)
    if hasta <= desde:
        hasta += timedelta(days=1)
    return desde, hasta


def minutos(desde, hasta):
    return int((hasta - desde).total_seconds() // 60)


def minutos_nocturnos(desde, hasta):
    """Minutos del intervalo que caen entre las 19:00 y las 5:00."""
    total = 0
    actual = desde
    while actual < hasta:
        siguiente = min(hasta, actual + timedelta(minutes=1))
        if not INICIO_DIURNO <= actual.time() < FIN_DIURNO:
            total += 1
        actual = siguiente
    return total


def tipo_jornada(desde, hasta):
    nocturnos = minutos_nocturnos(desde, hasta)
    if nocturnos == 0:
        return 'DIURNA'
    if nocturnos == minutos(desde, hasta) or nocturnos > LIMITE_MIXTA_MINUTOS:
        return 'NOCTURNA'
    return 'MIXTA'


def horas(minutos_totales):
    return _centimos(Decimal(minutos_totales) / 60)


def horario_ordinario(texto):
    """Lee el horario guardado en COLABORADORES ('08:00 - 16:00')."""
    if not texto or ' - ' not in texto:
        return None
    inicio, fin = (datetime.strptime(parte.strip(), '%H:%M').time() for parte in texto.split(' - '))
    return inicio, fin


def jornada_colaborador(texto_horario):
    """Tipo de jornada ordinaria del colaborador; sin horario se asume diurna."""
    horario = horario_ordinario(texto_horario)
    if not horario:
        return 'DIURNA'
    base = datetime(2000, 1, 3).date()
    return tipo_jornada(*periodo(base, *horario))


def valor_hora(salario_mensual, jornada):
    if salario_mensual is None:
        return None
    diario = Decimal(str(salario_mensual)) / DIAS_MES
    return _centimos(diario / HORAS_JORNADA[jornada])


def factor_pago(es_feriado):
    return FACTOR_FERIADO if es_feriado else FACTOR_EXTRA


def monto(horas_extra, valor, es_feriado):
    if valor is None:
        return None
    return _centimos(Decimal(str(horas_extra)) * Decimal(str(valor)) * factor_pago(es_feriado))


def desglose(horas_extra, salario_mensual, texto_horario, es_feriado):
    """Detalle completo del cálculo, listo para mostrarse en pantalla o en el comprobante."""
    jornada = jornada_colaborador(texto_horario)
    valor = valor_hora(salario_mensual, jornada)
    return {
        'jornada_ordinaria': jornada,
        'horas_jornada': HORAS_JORNADA[jornada],
        'salario_mensual': None if salario_mensual is None else float(salario_mensual),
        'salario_diario': None if salario_mensual is None else float(_centimos(Decimal(str(salario_mensual)) / DIAS_MES)),
        'valor_hora': None if valor is None else float(valor),
        'factor': float(factor_pago(es_feriado)),
        'es_feriado': bool(es_feriado),
        'horas': float(horas_extra),
        'monto': None if valor is None else float(monto(horas_extra, valor, es_feriado)),
    }

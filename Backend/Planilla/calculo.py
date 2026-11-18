"""Cálculo salarial mensual de un colaborador (monto bruto).

Reglas (Código de Trabajo de Costa Rica y criterios del MTSS):
- Salario diario = salario mensual / 30. Valor de la hora = salario diario / horas de
  la jornada ordinaria (8 diurna, 7 mixta, 6 nocturna), igual que en horas extra.
- Si el colaborador ingresó durante el mes se pagan solo los días desde su ingreso
  (mes comercial de 30 días).
- Cada ausencia injustificada (estado AUSENCIA) descuenta un salario diario. Las
  ausencias justificadas por permiso o vacaciones aprobadas no se descuentan, y
  tampoco las que caen en un feriado de pago obligatorio.
- Feriado de pago obligatorio laborado: se paga doble (art. 152). Como el día ya está
  incluido en el salario mensual, se suma un salario diario adicional.
- Recargo nocturno: porcentaje definido por la Fundación en su política salarial,
  aplicado sobre las horas ordinarias laboradas entre las 19:00 y las 5:00. La ley no
  exige un recargo adicional porque la jornada nocturna ya es más corta.
- Horas extra: se suma el monto guardado al aprobarlas (tiempo y medio, o triple en
  feriado), así un cambio posterior de salario no altera pagos ya aprobados.

- Cargas sociales de la persona trabajadora (vigentes desde el 1 de enero de 2026):
  Seguro de Salud SEM 5,50 %, Pensión IVM 4,33 % y Banco Popular 1,00 % = 10,83 %
  del salario bruto. La CCSS las recauda y el patrono las rebaja del pago.

- Impuesto sobre la renta (impuesto al salario, Decreto 45333-H, 2026), sobre el bruto mensual:
  hasta ₡918 000 exento; 10 % del exceso hasta ₡1 347 000; 15 % hasta ₡2 364 000;
  20 % hasta ₡4 727 000 y 25 % del exceso. (No se aplican créditos por hijos o cónyuge.)

Se entregan el total bruto, los rebajos de ley (CCSS y renta) y el salario neto.
"""
from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP

from HorasExtra import calculo as reglas

DIAS_MES = reglas.DIAS_MES
INICIO_NOCHE = reglas.FIN_DIURNO      # 19:00
FIN_NOCHE = reglas.INICIO_DIURNO      # 05:00

# Cuotas obreras que se rebajan del salario bruto (CCSS, desde enero de 2026).
CARGAS_CCSS = (
    ('sem', 'Seguro de Salud (SEM)', Decimal('5.50')),
    ('ivm', 'Pensión (IVM)', Decimal('4.33')),
    ('banco_popular', 'Banco Popular (LPT)', Decimal('1.00')),
)
PORCENTAJE_CCSS = sum(pct for _, _, pct in CARGAS_CCSS)


# Tramos mensuales del impuesto al salario 2026 (Decreto Ejecutivo 45333-H): (desde, hasta, tarifa %).
TRAMOS_RENTA = (
    (Decimal('918000'), Decimal('1347000'), Decimal('10')),
    (Decimal('1347000'), Decimal('2364000'), Decimal('15')),
    (Decimal('2364000'), Decimal('4727000'), Decimal('20')),
    (Decimal('4727000'), None, Decimal('25')),
)


def impuesto_renta(bruto):
    """Impuesto al salario del mes según los tramos 2026."""
    bruto = Decimal(str(bruto))
    total = Decimal('0')
    for desde, hasta, tarifa in TRAMOS_RENTA:
        if bruto <= desde:
            break
        tope = bruto if hasta is None else min(bruto, hasta)
        total += (tope - desde) * tarifa / 100
    return centimos(total)


def rebajo_ccss(bruto):
    """Desglose del rebajo de la CCSS sobre el salario bruto."""
    detalle = [{'clave': clave, 'concepto': concepto, 'porcentaje': float(pct),
                'monto': float(centimos(bruto * pct / 100))} for clave, concepto, pct in CARGAS_CCSS]
    total = centimos(sum(Decimal(str(d['monto'])) for d in detalle))
    return detalle, total


def centimos(valor):
    return Decimal(valor).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def solo_fecha(value):
    return value.date() if isinstance(value, datetime) else value


def fin_de_mes(inicio):
    siguiente = (inicio.replace(day=28) + timedelta(days=4)).replace(day=1)
    return siguiente - timedelta(days=1)


def dias_pagados(inicio_mes, fecha_ingreso):
    """Días del mes comercial (30) que corresponden según la fecha de ingreso."""
    ingreso = solo_fecha(fecha_ingreso)
    if not ingreso or ingreso <= inicio_mes:
        return DIAS_MES
    if ingreso > fin_de_mes(inicio_mes):
        return 0
    return max(0, DIAS_MES - (min(ingreso.day, DIAS_MES) - 1))


def solapamiento(a_desde, a_hasta, b_desde, b_hasta):
    """Minutos en común entre dos intervalos."""
    inicio, fin = max(a_desde, b_desde), min(a_hasta, b_hasta)
    return max(0, int((fin - inicio).total_seconds() // 60))


def minutos_nocturnos(desde, hasta):
    """Minutos del intervalo que caen entre las 19:00 y las 5:00 (sin recorrer minuto a minuto)."""
    if hasta <= desde:
        return 0
    total = 0
    dia = desde.date() - timedelta(days=1)
    while dia <= hasta.date():
        noche_desde = datetime.combine(dia, INICIO_NOCHE)
        noche_hasta = datetime.combine(dia + timedelta(days=1), FIN_NOCHE)
        total += solapamiento(desde, hasta, noche_desde, noche_hasta)
        dia += timedelta(days=1)
    return total


def turno_del_dia(dia, horario):
    """Intervalo de la jornada ordinaria para una fecha, o None si no hay horario."""
    if not horario:
        return None
    return reglas.periodo(dia, *horario)


def calcular(colaborador, inicio_mes, asistencias, horas_extra, feriados, recargo_nocturno, hoy):
    """Devuelve el desglose completo del mes.

    - colaborador: fila de COLABORADORES.
    - asistencias: filas de ASISTENCIA del colaborador en el mes.
    - horas_extra: filas APROBADAS de HORAS_EXTRA del colaborador en el mes.
    - feriados: {fecha: {'descripcion', 'pago_obligatorio'}} del mes.
    - recargo_nocturno: porcentaje vigente (0 a 100).
    - hoy: fecha actual en Costa Rica.
    """
    fin_mes = fin_de_mes(inicio_mes)
    ingreso = solo_fecha(colaborador.get('fecha_ingreso'))
    salario = colaborador.get('salario_mensual')
    salario = None if salario is None else Decimal(str(salario))
    texto_horario = colaborador.get('horario')
    horario = reglas.horario_ordinario(texto_horario)
    jornada = reglas.jornada_colaborador(texto_horario)
    pct = Decimal(str(recargo_nocturno or 0))
    obligatorios = {dia for dia, f in feriados.items() if f['pago_obligatorio']}
    advertencias = []

    dias = dias_pagados(inicio_mes, ingreso)
    diario = None if salario is None else salario / DIAS_MES
    valor_hora = reglas.valor_hora(salario, jornada)

    ausencias, ausencias_feriado, justificadas, puntuales = [], [], 0, 0
    tardanzas, minutos_tarde = 0, 0
    feriados_laborados = []
    minutos_noche = 0
    sin_salida = 0
    for a in asistencias:
        dia = solo_fecha(a['fecha'])
        if not inicio_mes <= dia <= fin_mes or (ingreso and dia < ingreso):
            continue
        estado = a.get('estado_asistencia')
        entrada, salida = a.get('hora_entrada'), a.get('hora_salida')
        if estado == 'AUSENCIA':
            (ausencias_feriado if dia in obligatorios else ausencias).append(dia)
        elif estado == 'JUSTIFICADA':
            justificadas += 1
        elif estado == 'PUNTUAL':
            puntuales += 1
        elif estado == 'TARDANZA':
            tardanzas += 1
            if entrada and horario:
                inicio_turno = datetime.combine(dia, horario[0])
                minutos_tarde += max(0, int((entrada - inicio_turno).total_seconds() // 60))
        if entrada and dia in obligatorios:
            feriados_laborados.append(dia)
        if entrada and not salida and dia < hoy:
            sin_salida += 1
        turno = turno_del_dia(dia, horario)
        if entrada and salida and turno:
            # Solo cuenta lo laborado dentro de la jornada ordinaria; el tiempo fuera
            # de ella se paga como hora extra si fue aprobada.
            desde, hasta = max(entrada, turno[0]), min(salida, turno[1])
            if hasta > desde:
                minutos_noche += minutos_nocturnos(desde, hasta)

    extra_horas = Decimal('0')
    extra_monto = Decimal('0')
    extra_feriado_horas = Decimal('0')
    por_tipo = {tipo: 0.0 for tipo in reglas.HORAS_JORNADA}
    extra_sin_monto = 0
    for h in horas_extra:
        cantidad = Decimal(str(h.get('cantidad_horas') or 0))
        extra_horas += cantidad
        tipo = h.get('tipo_horario')
        if tipo in por_tipo:
            por_tipo[tipo] = round(por_tipo[tipo] + float(cantidad), 2)
        if h.get('es_feriado'):
            extra_feriado_horas += cantidad
        if h.get('pago_extra') is None:
            extra_sin_monto += 1
        else:
            extra_monto += Decimal(str(h['pago_extra']))

    horas_noche = reglas.horas(minutos_noche)

    if salario is None:
        advertencias.append('Falta registrar el salario mensual: Horas extra → Aprobar horas extra → clic en el nombre del colaborador.')
    if not horario:
        advertencias.append('El colaborador no tiene horario asignado: no se pueden calcular tardanzas ni recargo nocturno.')
    if dias == 0:
        advertencias.append('El colaborador ingresó después de este mes.')
    if inicio_mes <= hoy <= fin_mes:
        advertencias.append('Mes en curso: el cálculo es parcial y se actualiza con cada marcación.')
    if sin_salida:
        advertencias.append(f'Hay {sin_salida} día(s) con entrada sin salida registrada; no suman recargo nocturno.')
    if extra_sin_monto:
        advertencias.append(f'{extra_sin_monto} registro(s) de horas extra aprobados no tienen monto guardado.')

    montos = None
    if salario is not None:
        base = centimos(diario * dias)
        deduccion = min(base, centimos(diario * len(ausencias)))
        recargo_feriado = centimos(diario * len(feriados_laborados))
        recargo_noche = centimos(horas_noche * valor_hora * pct / 100)
        pago_extra = centimos(extra_monto)
        total = centimos(base - deduccion + recargo_feriado + recargo_noche + pago_extra)
        detalle_ccss, ccss = rebajo_ccss(total)
        renta = impuesto_renta(total)
        montos = {
            'salario_base': float(base),
            'deduccion_ausencias': float(deduccion),
            'recargo_feriado': float(recargo_feriado),
            'recargo_nocturno': float(recargo_noche),
            'pago_horas_extra': float(pago_extra),
            'total_bruto': float(total),
            'rebajo_ccss': float(ccss),
            'rebajo_renta': float(renta),
            'total_neto': float(total - ccss - renta),
        }

    return {
        'mes': inicio_mes.strftime('%Y-%m'),
        'salario_mensual': None if salario is None else float(salario),
        'salario_diario': None if diario is None else float(centimos(diario)),
        'jornada': jornada,
        'horas_jornada': reglas.HORAS_JORNADA[jornada],
        'valor_hora': None if valor_hora is None else float(valor_hora),
        'dias_pagados': dias,
        'asistencia': {
            'puntuales': puntuales,
            'tardanzas': tardanzas,
            'minutos_tardanza': minutos_tarde,
            'ausencias': len(ausencias),
            'fechas_ausencia': [d.isoformat() for d in sorted(ausencias)],
            'ausencias_en_feriado': len(ausencias_feriado),
            'justificadas': justificadas,
        },
        'feriados': {
            'del_mes': [{'fecha': d.isoformat(), **f} for d, f in sorted(feriados.items())],
            'laborados': [d.isoformat() for d in sorted(set(feriados_laborados))],
        },
        'nocturno': {
            'horas': float(horas_noche),
            'porcentaje': float(pct),
        },
        'horas_extra': {
            'registros': len(horas_extra),
            'horas': float(reglas.horas(int(round(extra_horas * 60)))),
            'horas_feriado': float(extra_feriado_horas),
            'por_tipo': por_tipo,
        },
        'montos': montos,
        'ccss': {
            'porcentaje': float(PORCENTAJE_CCSS),
            'detalle': None if montos is None else detalle_ccss,
        },
        'advertencias': advertencias,
    }

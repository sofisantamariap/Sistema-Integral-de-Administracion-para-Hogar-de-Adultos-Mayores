"""Horas extra comparadas con el horario del colaborador."""
from datetime import date, datetime

from HorasExtra.api import comparar_con_jornada


def hora(texto):
    return datetime.strptime(texto, '%H:%M')


def test_calce_con_la_jornada():
    lunes, sabado = date(2026, 11, 9), date(2026, 11, 14)
    assert comparar_con_jornada(lunes, hora('15:00'), hora('18:00'), '07:00 - 15:00', '0,1,2,3,4') == 'FUERA'
    assert comparar_con_jornada(lunes, hora('14:00'), hora('17:00'), '07:00 - 15:00', '0,1,2,3,4') == 'CHOCA'
    assert comparar_con_jornada(sabado, hora('08:00'), hora('12:00'), '07:00 - 15:00', '0,1,2,3,4') == 'DIA_LIBRE'
    assert comparar_con_jornada(lunes, hora('08:00'), hora('10:00'), None, None) == 'SIN_HORARIO'
    # Turno de noche (22:00 a 06:00): de 06:00 a 08:00 queda fuera; de 05:00 a 07:00 se cruza.
    assert comparar_con_jornada(lunes, hora('06:00'), hora('08:00'), '22:00 - 06:00', '0,1,2,3,4') == 'FUERA'
    assert comparar_con_jornada(lunes, hora('05:00'), hora('07:00'), '22:00 - 06:00', '0,1,2,3,4') == 'CHOCA'

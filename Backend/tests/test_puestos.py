"""El puesto se escribe igual en todos los colaboradores."""
from Personal import api


def test_puesto_usa_el_nombre_ya_registrado(monkeypatch):
    monkeypatch.setattr(api, 'rows', lambda cur, sql: [{'puesto': 'Enfermera'}, {'puesto': 'Auxiliar de enfermería'}])
    assert api.puesto_registrado(None, '  enfermera ') == 'Enfermera'
    assert api.puesto_registrado(None, 'AUXILIAR DE ENFERMERIA') == 'Auxiliar de enfermería'
    assert api.puesto_registrado(None, 'chofer   de  planta') == 'Chofer de planta'  # puesto nuevo, ordenado

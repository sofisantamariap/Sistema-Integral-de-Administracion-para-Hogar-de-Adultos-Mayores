from pathlib import Path
import re

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize('path', sorted((ROOT / 'paginas').rglob('*.html')))
def test_paginas_sin_registros_de_demostracion(path):
    source = path.read_text(encoding='utf-8')
    assert 'picsum.photos' not in source
    assert not re.search(r'\b\d{2}/\d{2}/202\d\b', source)
    assert not re.search(r'<input\b[^>]*value="(?:202\d-\d\d-\d\d|4\.0 h|18:00|22:00)"', source)
    for name in ('María Lucero', 'Ramón Sosa', 'Lucía Romero', 'Alicia Moreno', 'Sofía Rivera', 'María López'):
        assert name not in source
    for value in re.findall(r'<(?:div|p) class="(?:valor|numero)">([^<]*)<', source):
        assert value.strip() == '—'


def test_no_hay_almacenamiento_de_ejemplos_en_app():
    source = (ROOT / 'assets/js/app.js').read_text(encoding='utf-8')
    assert 'localStorage' not in source
    assert 'sessionStorage' not in source


@pytest.mark.parametrize('name,features', [
    ('dashboard.html', ['accesosRapidos', 'estadoSistema', 'Registrar residente', '/paginas/gestion-personal.html']),
    # El prototipo viejo del listado ahora lleva al listado real de residentes.
    ('dashboard/index.html', ['/paginas/adultos-mayores/listado.html']),
    ('horas-extra.html', ['form-horas-modal', 'calcularHoras', 'actualizarEstado']),
    ('horas-extra-registro.html', ['form-horas', 'horaInicio', 'horaFin', 'horasTotales']),
    ('contenido-institucional.html', ['Información institucional', 'Contacto y ubicación', 'Información para donar',
                                      'Mensajes recibidos', 'contenido-institucional.js']),
    ('control-donaciones.html', ['Registrar donación', 'Listado de donaciones']),
])
def test_se_conserva_la_estructura_de_los_modulos(name, features):
    source = (ROOT / 'paginas' / name).read_text(encoding='utf-8')
    for feature in features:
        assert feature in source

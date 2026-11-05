"""Accesos a páginas según los permisos vigentes del usuario."""
from posixpath import normpath

PERSONAL = frozenset({
    'personal.consultar', 'personal.crear', 'personal.modificar', 'personal.desactivar',
    'personal.horarios', 'asistencia.gestionar', 'asistencia.propia.marcar',
    'reportes.asistencia', 'permisos.propios.solicitar', 'permisos.gestionar',
    'vacaciones.propias.solicitar', 'vacaciones.gestionar', 'ausencias.propias.consultar',
})

PAGES = {
    'dashboard.html': frozenset(),
    'index.html': frozenset(),
    'gestion-usuarios.html': frozenset({'usuarios.consultar'}),
    'gestion-personal.html': PERSONAL,
    'mi-asistencia.html': frozenset({'asistencia.propia.marcar', 'reportes.asistencia', 'asistencia.gestionar'}),
    'dashboard/index.html': frozenset({'residentes.consultar'}),
    'adultos-mayores/listado.html': frozenset({'residentes.consultar'}),
    'adultos-mayores/index.html': frozenset({'residentes.crear'}),
    'horas-extra.html': frozenset({'horas.consultar', 'horas.modificar', 'horas.aprobar', 'horas.reportar'}),
    'horas-extra-registro.html': frozenset({'horas.propias.consultar', 'horas.propias.solicitar'}),
    'horas-extra-comprobante.html': frozenset({'horas.propias.exportar', 'horas.reportar'}),
    # Todos ven su propio cálculo; el del equipo se valida en la API (horas.aprobar + personal.sensible).
    'calculo-salarial.html': frozenset({'horas.propias.consultar', 'horas.aprobar', 'personal.sensible'}),
    'control-donaciones.html': frozenset({'donaciones.consultar', 'donantes.gestionar'}),
    'reportes-estadisticas.html': frozenset({'reportes.generales', 'reportes.residentes', 'reportes.asistencia', 'reportes.donaciones'}),
    'contenido-institucional.html': frozenset({
        'contenido.institucional', 'contenido.donaciones', 'consultas.consultar',
        'noticias.crear', 'noticias.modificar', 'noticias.desactivar',
        'servicios.crear', 'servicios.modificar', 'servicios.desactivar',
        'galeria.crear', 'galeria.modificar', 'galeria.desactivar',
    }),
}


def page_name(filename):
    return normpath(filename.replace('\\', '/'))


def can_open(filename, permissions):
    name = page_name(filename)
    required = PAGES.get(name)
    return required is not None and (not required or bool(required & set(permissions)))


def allowed_pages(permissions):
    result = ['/paginas/' + name for name in PAGES if can_open(name, permissions)]
    if 'roles.consultar' in permissions:
        result.append('/roles/')
    return result

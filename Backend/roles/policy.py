"""Permisos del sistema según AN01. Lo no asignado se deniega."""
CATALOG = []


def module(name, actions):
    for code, label, sensitive in actions:
        CATALOG.append({"code": code, "label": label, "module": name, "sensitive": sensitive})


module("Seguridad", [
    ("roles.consultar", "Consultar roles y permisos", False),
    ("roles.crear", "Crear roles", False),
    ("roles.modificar", "Modificar roles", False),
    ("roles.permisos", "Asignar y retirar permisos de roles", False),
    ("usuarios.roles", "Asignar y retirar roles de usuarios", False),
    ("usuarios.consultar", "Consultar usuarios", False),
    ("usuarios.crear", "Registrar usuarios", False),
    ("usuarios.modificar", "Modificar usuarios", False),
    ("usuarios.desactivar", "Activar y desactivar usuarios", False),
    ("auditoria.consultar", "Consultar historial de seguridad", False),
])
module("Horas extra", [
    ("horas.propias.consultar", "Consultar horas extra propias", False),
    ("horas.propias.solicitar", "Solicitar horas extra propias", False),
    ("horas.consultar", "Consultar horas extra del equipo", False),
    ("horas.modificar", "Registrar y corregir horas extra del equipo", False),
    ("horas.aprobar", "Aprobar y rechazar horas extra", False),
])
for prefix, title in [("personal", "Personal"), ("residentes", "Adultos mayores"),
                      ("donaciones", "Donaciones"), ("contenido", "Contenido institucional")]:
    module(title, [(prefix + ".consultar", "Consultar " + title.lower(), False),
                   (prefix + ".crear", "Registrar " + title.lower(), False),
                   (prefix + ".modificar", "Modificar " + title.lower(), False),
                   (prefix + ".desactivar", "Desactivar " + title.lower(), False)])
module("Información restringida", [
    ("personal.sensible", "Consultar datos personales restringidos", True),
    ("residentes.medico.consultar", "Consultar información médica", True),
    ("residentes.medico.modificar", "Modificar información médica", True),
    ("donantes.sensible", "Consultar datos privados de donantes", True),
])
module("Reportes", [
    ("reportes.generales", "Consultar reportes generales sin datos sensibles", False),
    ("reportes.exportar", "Exportar información autorizada", True),
])
CORE = frozenset({"roles.consultar", "roles.modificar", "roles.permisos", "usuarios.roles"})
DEFAULTS = {
    "Administrador": {p["code"] for p in CATALOG if not p["sensitive"]},
    "Colaborador": {"horas.propias.consultar", "horas.propias.solicitar"},
    "Consulta": {"reportes.generales"},
}
# Roles operativos independientes.
# Módulo 2: RF-FD34/35/36 (registro propio), RF-FD42/43 (consulta propia).
SEPARATE_ROLES = ('Empleado', 'Secretaria', 'Secretario', 'Funcionario')
for role_name in SEPARATE_ROLES:
    DEFAULTS[role_name] = {'horas.propias.consultar', 'horas.propias.solicitar'}
DESCRIPTIONS = {
    "Administrador": "Administración operativa y de accesos. Los permisos sensibles requieren asignación explícita.",
    "Colaborador": "Consulta y solicitudes propias. Accesos adicionales según responsabilidades.",
    "Consulta": "Lectura de reportes generales sin datos personales o médicos.",
}
for role_name in SEPARATE_ROLES:
    DESCRIPTIONS[role_name] = f'{role_name}: registro de horas extra propias y consulta de pendientes e historial propio.'

# Conserva los códigos anteriores para no romper las asignaciones.
module('Seguridad', [
    ('roles.estado', 'Activar y desactivar roles', False),
    ('roles.delegar', 'Administrar la delegación de permisos', True),
])
module('Horas extra', [
    ('horas.propias.modificar', 'Editar horas propias pendientes', False),
    ('horas.propias.eliminar', 'Eliminar horas propias pendientes', False),
    ('horas.propias.exportar', 'Imprimir/exportar comprobantes propios aprobados', True),
    ('horas.desactivar', 'Desactivar horas extra del equipo', False),
    ('horas.reportar', 'Generar reportes de horas extra', False),
])
module('Gestión de residentes', [
    ('residentes.expediente.consultar', 'Consultar expediente completo', True),
    ('residentes.expediente.imprimir', 'Imprimir expedientes de residentes', True),
    ('residentes.movimientos.fechas', 'Registrar fechas de ingreso y salida', False),
    ('residentes.movimientos.gestionar', 'Registrar ingresos y motivos de ingreso/salida', False),
    ('residentes.visitas.gestionar', 'Gestionar personas autorizadas para visitas', False),
    ('residentes.familiares.gestionar', 'Registrar y actualizar familiares responsables', False),
    ('residentes.habitaciones.gestionar', 'Asignar/cambiar habitaciones y consultar ocupación', False),
    ('residentes.auditoria.consultar', 'Consultar cambios de residentes y responsables', False),
])
module('Asistencia y ausencias', [
    ('personal.horarios', 'Registrar horarios laborales', False),
    ('asistencia.gestionar', 'Registrar y consultar asistencia del equipo', False),
    ('asistencia.propia.marcar', 'Marcar entrada y salida propias', False),
    ('permisos.propios.solicitar', 'Solicitar permisos laborales propios', False),
    ('permisos.gestionar', 'Aprobar/rechazar permisos y registrar su tipo', False),
    ('vacaciones.propias.solicitar', 'Solicitar vacaciones propias', False),
    ('vacaciones.gestionar', 'Aprobar y rechazar vacaciones', False),
    ('ausencias.propias.consultar', 'Consultar historial propio de permisos y vacaciones', False),
])
module('Reportes y donantes', [
    ('reportes.residentes', 'Consultar/generar reportes de residentes', False),
    ('reportes.asistencia', 'Consultar/generar reportes de asistencia', False),
    ('reportes.donaciones', 'Generar estadísticas y reportes de donaciones', False),
    ('donaciones.comprobantes', 'Imprimir comprobantes de donaciones', False),
    ('donantes.gestionar', 'Registrar y modificar donantes', False),
])
for prefix, title in [('noticias', 'noticias'), ('servicios', 'servicios'), ('galeria', 'imágenes de galería')]:
    module('Página web', [(prefix+'.'+action, label+' '+title, False)
        for action,label in [('crear','Registrar'),('modificar','Modificar'),('desactivar','Desactivar')]])
module('Página web', [
    ('contenido.institucional', 'Actualizar información institucional', False),
    ('contenido.donaciones', 'Actualizar información pública para donar', False),
    ('consultas.consultar', 'Consultar mensajes recibidos', False),
])
CORE = CORE | {'roles.estado', 'roles.delegar'}
OWN = {'horas.propias.consultar','horas.propias.solicitar','horas.propias.modificar',
       'horas.propias.eliminar','horas.propias.exportar','asistencia.propia.marcar',
       'permisos.propios.solicitar','vacaciones.propias.solicitar','ausencias.propias.consultar'}
LEGACY_CODES = {'contenido.consultar','contenido.crear','contenido.modificar','contenido.desactivar','reportes.generales'}

# Únicos cuatro roles operativos definidos para el sistema según lo solicitado.
DEFAULTS = {
    'Administrador': ({p['code'] for p in CATALOG} - LEGACY_CODES),
    'Secretaria': OWN | {
        'residentes.consultar', 'residentes.movimientos.fechas',
        'residentes.visitas.gestionar', 'residentes.familiares.gestionar',
        'horas.consultar', 'horas.modificar', 'personal.consultar',
    },
    'Enfermeria': OWN | {
        'residentes.consultar', 'residentes.medico.consultar',
        'residentes.medico.modificar', 'residentes.expediente.consultar',
        'residentes.expediente.imprimir', 'residentes.familiares.gestionar',
    },
    'Funcionario': OWN | {
        'horas.consultar', 'horas.modificar', 'personal.consultar',
    },
}
DESCRIPTIONS = {
    'Administrador': 'Administración integral del sistema, usuarios, roles y módulos.',
    'Secretaria': 'Gestión de ingresos y salidas, visitas autorizadas y tareas administrativas asignadas.',
    'Enfermeria': 'Consulta y actualización de expedientes e información médica de residentes.',
    'Funcionario': 'Funciones laborales propias, asistencia y registro de horas extra según permisos asignados.',
}

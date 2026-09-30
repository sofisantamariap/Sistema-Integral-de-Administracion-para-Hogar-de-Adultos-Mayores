"""Catálogo propuesto. Denegación por defecto; los permisos no son roles Oracle."""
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
# Roles independientes confirmados por la responsable del módulo.
# Módulo 2: RF-FD34/35/36 (registro propio), RF-FD42/43 (consulta propia).
SEPARATE_ROLES = ('Empleado', 'Secretario', 'Funcionario')
for role_name in SEPARATE_ROLES:
    DEFAULTS[role_name] = {'horas.propias.consultar', 'horas.propias.solicitar'}
DESCRIPTIONS = {
    "Administrador": "Administración operativa y de accesos. Los permisos sensibles requieren asignación explícita.",
    "Colaborador": "Consulta y solicitudes propias. Accesos adicionales según responsabilidades.",
    "Consulta": "Lectura de reportes generales sin datos personales o médicos.",
}
for role_name in SEPARATE_ROLES:
    DESCRIPTIONS[role_name] = f'{role_name}: registro de horas extra propias y consulta de pendientes e historial propio.'

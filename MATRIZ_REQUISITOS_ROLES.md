## Actualización de integración — 29 septiembre 2026

Se incorporó origin/main e5a9f7e. El inicio normal usa el login de Alice con Flask-Login y roles obtiene la identidad de esa misma sesión. Gestión de usuarios comprueba permisos/CSRF y conserva al último administrador. La interfaz de roles adopta el estilo del equipo. Las 47 pruebas automatizadas pasan en una base aislada. La instalación Oracle v2 anterior fue confirmada por la usuaria; el nuevo inicio integrado requiere su comprobación local. Las observaciones históricas sobre login pendiente quedan resueltas para login y usuarios, no para los demás módulos de negocio.

# Fundación María: roles y permisos según la especificación

## Estado de implementación AN01 v2

El código ahora incluye el catálogo ampliado, los cinco roles, activación/desactivación, delegación separada del acceso clínico y migración transaccional versionada. Pasaron 42 pruebas automáticas y se verificó la desactivación desde la interfaz con base desechable. La instalación v2 y su aceptación sobre Oracle siguen pendientes de ejecución local; la integración con las rutas del equipo también está pendiente. GUIA_ROLES.md describe el procedimiento vigente. Los apartados de diagnóstico que siguen conservan el hallazgo anterior a la corrección y no deben confundirse con pendientes de código actuales.

Revisión del 28 de septiembre de 2026. Fuentes: AN01_Documento_de_especificación_de_requerimientos.pdf (29 páginas) y Historia_de_usuario_corregida.xlsx. Empleado, Secretario y Funcionario son roles separados, confirmado por la responsable del módulo. Este documento define el ajuste requerido; no certifica que todas las rutas del sistema ya lo implementen.

## Definición de roles

| Rol | Acceso respaldado por las fuentes | Límite |
| --- | --- | --- |
| Administrador | Usuarios y roles; gestión administrativa de residentes, habitaciones y familiares; horas extra del equipo; personal; reportes y exportaciones; contenidos públicos y donaciones. | Administrar accesos no equivale a necesitar todas las operaciones clínicas. La impresión de expedientes sí aparece expresamente, pero no debe transformarse en un permiso de edición médica sin fundamento. |
| Empleado | Registrar información médica y consultar el expediente completo del paciente; registrar sus horas extra; consultar pendientes e historial propios. | No obtiene gestión de roles, aprobación de horas ajenas, donaciones o gestión de personal por ser Empleado. |
| Secretario | Registrar fechas de ingreso y salida de residentes y personas autorizadas para visitas; registrar sus horas extra y consultar su historial. | No obtiene expediente médico completo ni edición de toda la ficha del residente. El PDF alterna «Secretaria» y «Secretario»; se conserva Secretario como nombre del rol confirmado. |
| Funcionario | Registrar horas extra propias y consultar pendientes e historial propios. | El documento no le atribuye funciones clínicas ni administrativas adicionales. |
| Colaborador | Operaciones propias de horas extra, asistencia, permisos laborales y vacaciones. | En el PDF también es un término colectivo («independientemente de mi rol»). Esas operaciones propias deben estar disponibles a los roles de trabajadores cuando la cuenta esté vinculada a un colaborador. |
| Visitante | Información institucional, noticias, servicios, galería, información para donar y formulario público de contacto. | Acceso público, sin crear una cuenta ni un rol administrativo en Oracle. |

«Consulta» no está definido como rol en estas fuentes. Existe en la configuración inicial y no se ha eliminado ni reasignado a nadie. Su conservación definitiva requiere acuerdo; no debe presentarse como una exigencia del proyecto.

## Matriz de acciones y alcance

Las referencias RF-FD de esta tabla corresponden al PDF, salvo donde se indica Excel. «Trabajador» agrupa Administrador, Empleado, Secretario, Funcionario y Colaborador solo para operaciones propias cuando existe vínculo con un colaborador; no es un rol nuevo.

| Acción | Rol autorizado por el requisito | Alcance / condición | Fuente |
| --- | --- | --- | --- |
| Registrar, consultar y desactivar usuarios | Administrador | Cuenta objetivo; impedir acceso de cuentas inactivas | p. 6, RF-FD01/04/05 |
| Consultar y modificar roles y sus permisos | Administrador | Rol seleccionado; validar permisos en el servidor | p. 6, RF-FD02/03 |
| Activar y desactivar roles | Administrador | Mantener historial; no perder al último administrador | p. 19, tabla Roles y Permisos; protección del último administrador es control técnico |
| Asignar roles a usuarios | Administrador | Cuenta existente; controlar acceso efectivo a los módulos | p. 6, RF-FD06 |
| Recuperar contraseña, iniciar/cerrar sesión | Usuario | Su propia cuenta; recuperación por el flujo de autenticación | p. 6, RF-FD07/08/09; Excel Módulo 1 |
| Registrar y modificar ficha administrativa de residentes | Administrador | Datos del residente, ingreso, motivos, estado y observaciones | pp. 6–8, RF-FD10/11/14/17/18/23/25/28 |
| Registrar información médica | Empleado | Información médica del paciente | p. 7 RF-FD13; p. 20 incluye agregar, editar, visualizar y guardar |
| Consultar expediente completo | Empleado | Expediente del paciente | p. 8, RF-FD27 |
| Registrar fechas de ingreso y salida | Secretario | Fechas del movimiento; sin ampliar a edición médica | p. 7, RF-FD15/16 |
| Asignar/cambiar habitación y consultar ocupación | Administrador | Habitaciones y asignaciones | p. 7, RF-FD19/20/21 |
| Registrar y actualizar familiares responsables | Administrador | Familiares vinculados al residente | p. 7, RF-FD22/23; p. 20 |
| Registrar personas autorizadas para visitas | Secretario | Personas vinculadas al residente | p. 8, RF-FD24; p. 20 incluye consulta y modificación |
| Consultar historial de cambios de residentes y responsables de cambios médicos | Administrador | Auditoría de residentes, no permiso de escritura médica | p. 8, RF-FD26/32 |
| Desactivar y buscar residentes | Administrador | Estado, código o nombre | p. 8, RF-FD29/30 |
| Imprimir expedientes | Administrador | Expediente solicitado; registrar acceso/exportación según integración | p. 8, RF-FD31 |
| Registrar/corregir/desactivar horas del equipo | Administrador | Registros del equipo | p. 9, RF-FD33/37/38 |
| Aprobar/rechazar horas y registrar motivo | Administrador | Decisión y motivo sobre registro seleccionado | p. 9, RF-FD39/40/41 |
| Registrar horas propias | Empleado, Secretario, Funcionario, Colaborador | Fecha, horario, tipo, motivo y observación; propietario obtenido de sesión | pp. 9–10, RF-FD34/35/36/46–51 |
| Consultar pendientes, historial, filtros, total y cálculo propio | Trabajador | Únicamente registros propios | pp. 9–11, RF-FD42/43/54/56/57/58/61 |
| Editar horas propias | Trabajador | Solo registros pendientes | p. 10, RF-FD52; Excel Módulo 3, fila 21 |
| Eliminar horas propias | Trabajador | Solo registros pendientes y confirmación | p. 10, RF-FD53; Excel Módulo 3, fila 24 |
| Imprimir/exportar comprobante propio | Trabajador | Solo registros aprobados según criterio del Excel | p. 11 RF-FD62; Excel Módulo 3, fila 51 |
| Consultar/reportar horas por colaborador o periodo | Administrador | Registros del equipo | pp. 10–11 RF-FD44/45/63 |
| Registrar/editar personal, cargos e ingreso | Administrador | Datos personales y laborales necesarios | p. 11 RF-FD64/65/66/68 |
| Asignar rol al colaborador | Administrador | Resolver primero su cuenta vinculada; no confundir id_colaborador con id_usuario | p. 11 RF-FD67 |
| Activar/desactivar, buscar y listar personal | Administrador | Personal activo e inactivo | p. 11 RF-FD69/70/71 |
| Registrar horarios y asistencia; reportar asistencia | Administrador | Personal del equipo | p. 12 RF-FD72/73/76 |
| Marcar entrada/salida | Trabajador | Su propia asistencia | p. 12 RF-FD74 |
| Solicitar permiso laboral y vacaciones | Trabajador | Solicitudes propias con fechas y motivo | p. 12 RF-FD77/80 |
| Aprobar/rechazar permisos y vacaciones; clasificar permiso | Administrador | Solicitudes del personal | p. 12 RF-FD78/79/81 |
| Consultar historial de permisos y vacaciones | Trabajador | Su historial | p. 12 RF-FD83 |
| Consultar/generar reportes de residentes, asistencia, horas y donaciones | Administrador | Filtros, periodo, vista previa y datos necesarios del reporte | pp. 12–14 RF-FD85–104 |
| Exportar reportes administrativos a Excel | Administrador | Exportar el reporte visible autorizado; validar existencia de datos | pp. 14–15 RF-FD105/106 |
| Gestionar institución, noticias, servicios, imágenes e información pública para donar | Administrador | Acciones separadas por recurso; contenido publicado según estado | pp. 15–17 RF-FD109/111–113/116–118/125–127/129 |
| Consultar mensajes recibidos | Administrador | Bandeja de consultas web | p. 16 RF-FD123 |
| Gestionar donaciones y donantes | Administrador | Registro, consulta, modificación, desactivación y clasificación | pp. 17–18 RF-FD132–139; pp. 24–25 |
| Reportar/exportar donaciones e imprimir comprobantes | Administrador | Periodos y reportes autorizados | p. 18 RF-FD140–143 |
| Registrar responsable de operaciones | Sistema | Usuario autenticado real; no confiado al navegador | p. 18 RF-FD144; p. 27 RQNF-005 |

Los cálculos automáticos, la detección de duplicados, las notificaciones y los gráficos son comportamiento de los módulos, no roles humanos ni privilegios asignables por sí solos.

## Hallazgos de la revisión inicial (puntos 1–4 y 6 resueltos en el código v2; punto 5 pendiente de integración)

1. Completar el catálogo con movimientos, habitaciones, familiares, visitas, asistencia, permisos laborales, vacaciones y exportaciones específicas. Un permiso genérico de editar residentes no sustituye el permiso limitado de registrar fechas de ingreso/salida.
2. Sustituir la exclusión automática de todos los permisos sensibles por asignaciones expresas según las fuentes: Empleado necesita acceso médico; Administrador necesita exportaciones y las operaciones personales indicadas. La sensibilidad debe guiar alcance y auditoría, no negar funciones exigidas.
3. Implementar estado activo/inactivo de roles en Oracle, servicio y pantalla. Los roles inactivos no deben aportar permisos efectivos ni permitir nuevas asignaciones. Conservar relaciones para trazabilidad y proteger al último administrador al desactivar.
4. Resolver la regla de delegación: el control actual «no conceder permisos que el actor no posee» puede impedir al administrador asignar el rol Empleado con escritura médica. La autorización para administrar asignaciones debe distinguirse del derecho a usar información clínica; no otorgar edición médica al administrador solo para sortear ese control.
5. Aplicar la política desde las rutas reales de cada módulo. Los permisos propios requieren comprobar propietario; horas pendientes/aprobadas requieren comprobar estado. La interfaz por sí sola no garantiza RF-FD06 ni RQNF-003.
6. Sustituir la migración parcial de los tres roles (solo horas) por una migración completa, trazable y conservadora. La migración parcial preparada antes de recibir el PDF no representa esta matriz y no debe ejecutarse como entrega definitiva.

## Estado y diferencias entre fuentes

La conexión, el alta de administrador y la lectura de roles desde Oracle están confirmadas por las capturas. Las pruebas automáticas existentes validan el comportamiento del módulo anterior; no certifican el cumplimiento de todas las filas de esta matriz ni el rendimiento de 3 segundos exigido en RQNF-001.

El PDF añade Registro de Adultos Mayores, ausente de las hojas del Excel recibido. Sus referencias de Reportes, Web y Donaciones difieren de las del Excel. También tiene ids duplicados y alterna RF-FD/RD-FD. Se mantiene trazabilidad por documento, página/hoja y texto de la acción; no se renumeraron las fuentes.

La activación/desactivación aparece expresamente en la tabla de la página 19, aunque no se desarrolla en las dos historias resumidas de la página 6. Se incluye como función pendiente del módulo y se distingue de retirar permisos a un rol.

Esta revisión no modifica Oracle, contraseñas ni usuarios, y no hace commit ni push. La matriz sustituye la propuesta inicial como base de implementación; queda pendiente aplicar y verificar las correcciones descritas.

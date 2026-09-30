# Roles y permisos de Fundación María — AN01 v2

Entrega en la rama `feature/roles-permisos`. Sin commit ni push automático.

## Alcance

RF-FD02/03/06: consultar y editar roles, cambiar sus permisos y asignarlos a usuarios. Activación/desactivación de roles según AN01 página 19. Incluye historial, motivo obligatorio, protección del último administrador, revisión de concurrencia, autorización de servidor y CSRF.

Los cambios se guardan en Oracle. Las pruebas automatizadas usan SQLite desechable; no agregan datos ficticios al Oracle del proyecto. El inicio normal utiliza Backend/app.py y el login/logout de Alice (Flask-Login). Se conserva la cuenta y el hash existentes. Backend/app_roles.py queda como ejecutor aislado para pruebas de compatibilidad; no es el inicio normal.

## Iniciar o actualizar la base local

Desde la raíz del proyecto:

```powershell
.\.venv\Scripts\python.exe -m pip install -r Backend/requirements-roles.txt
.\.venv\Scripts\python.exe Backend/iniciar_roles.py
```

Si el servidor ya está abierto, detenerlo primero con Ctrl+C. Ingresar la contraseña Oracle de FUNDACION_MARIA. El iniciador verifica FUNDACION_MARIA/XEPDB1; no modifica el .env ni guarda esa contraseña en archivos. Después abrir http://127.0.0.1:5000 e ingresar con la cuenta de la aplicación existente. No volver a crear el esquema de 23 tablas.

La migración agrega ROLES.ESTADO y ROLES_MIGRACIONES. Oracle confirma DDL inmediatamente: si una actualización posterior falla, estas estructuras aditivas pueden permanecer y se reutilizan al reintentar. La política, el historial y la marca AN01_ROLES_V2 se actualizan juntos en una transacción. Se mantienen ids, usuarios, contraseñas y relaciones USUARIOS_ROLES. No se eliminan roles existentes como Consulta. Este último no proviene del documento y no se crea en instalaciones nuevas.

Antes de reemplazar permisos de los cinco roles definidos, comprueba que coincidan con la política inicial conocida o con la nueva. Si alguien personalizó un rol, cancela la transacción e informa su nombre; debe revisarse la diferencia, no borrar la validación. Tras instalar v2, los siguientes arranques no restablecen los cambios hechos desde la interfaz. El antiguo argumento --actualizar-roles ya no instala la política parcial: el flujo normal ejecuta v2.

## Política inicial de los cinco roles

| Rol | Accesos específicos |
| --- | --- |
| Administrador | Usuarios, roles, delegación, auditoría, residentes administrativos, habitaciones, familiares, personal, horas del equipo, asistencia, decisiones de permisos/vacaciones, reportes y exportaciones, web y donaciones. Puede imprimir expedientes; no recibe edición clínica. |
| Empleado | Registrar/modificar información médica y consultar el expediente completo. |
| Secretario | Fechas de entrada/salida y personas autorizadas para visitas. |
| Funcionario | Operaciones laborales propias. |
| Colaborador | Operaciones laborales propias. |

Los cinco tienen operaciones propias de horas extra, asistencia, permisos y vacaciones cuando su cuenta esté vinculada al colaborador correspondiente. Editar/eliminar horas propias exige estado pendiente; exportar comprobante propio exige aprobado. Estas condiciones se aplican en el módulo propietario del registro, además del permiso. Visitante utiliza rutas públicas, no una cuenta administrativa.

La fuente de negocio es AN01 (pp. 6–18 y 19–25) más los criterios del Excel. La matriz detallada acompaña la entrega como MATRIZ_REQUISITOS_ROLES.md. Los ids se repiten/cambian entre documentos; usar documento y página/hoja además del id.

`roles.delegar` permite conceder permisos que el administrador no usa personalmente: por ejemplo asignar Empleado sin concederse escritura médica. Por defecto solo lo tiene Administrador. Requiere además la acción de roles/permisos/asignación correspondiente. Sin delegación, se conserva la restricción de conceder solo accesos propios. Todas las modificaciones exigen motivo y se auditan. Es un privilegio elevado que no se debe asignar a roles operativos por comodidad.

Los roles inactivos no aportan permisos efectivos; no se permite asignarlos a nuevos usuarios. Se conservan sus vínculos previos y al reactivarlos vuelven a aportar sus accesos. No se permite desactivar o despojar al último administrador activo de los permisos críticos. Cada solicitud vuelve a consultar los accesos en Oracle.

## Integración con el equipo

La rama incorporó origin/main e5a9f7e por avance directo. Backend/app.py registra roles mediante roles.integration.integrate_roles. ROLES_USER_RESOLVER obtiene el id autenticado de Flask-Login; no requiere una segunda sesión ni una segunda contraseña. El login limpia la sesión anterior. Tanto /logout de Alice como el botón de roles cierran la sesión común.

Después del login se abre el dashboard del equipo. Su menú incorpora «Roles y permisos» para quien tenga roles.consultar; también se puede abrir /roles/. La pantalla de roles adopta el estilo de Gestión de usuarios del equipo, con Fraunces/Work Sans, menú azul y acentos durazno.

La API de usuarios comprueba usuarios.consultar/crear/modificar/desactivar, valida CSRF al escribir y protege al último administrador bajo el mismo bloqueo que roles. Cambiar el estado desde la edición completa también exige usuarios.desactivar. Las cuentas nuevas solo reciben Colaborador si está activo. La sesión vuelve a consultar roles activos en cada petición.

Para los módulos que el resto del equipo conecte después:

Proteger las rutas reales:

```python
@app.get('/api/donaciones')
@require_permission('donaciones.consultar')
def listar_donaciones():
    # Aplicar filtros de campos/alcance pertinentes.
    ...
```

El decorador no implementa filtrado por propietario, estado pendiente/aprobado, vínculo de colaborador ni campos. Las mutaciones externas necesitan CSRF y sus propias validaciones. Las desactivaciones de usuarios por otros módulos deben aplicar preserve_admin dentro del mismo bloqueo/transacción. No basta esconder opciones del menú. Login y gestión de usuarios están integrados. Los módulos de horas, información médica, donaciones y demás deben aplicar sus permisos y reglas de propiedad antes de declarar protección completa del sistema.

## API

Prefijo /roles/api. GET sesion, catalogo, usuarios?q=&page=1 e historial?page=1. POST roles. PUT roles/{id}, roles/{id}/permisos, roles/{id}/estado, usuarios/{id}/roles. POST logout.

Mutaciones con JSON, motivo y X-CSRF-Token; las ediciones incluyen revision devuelta en lectura. Estado admite ACTIVO/INACTIVO. Respuestas: 401 cuenta/sesión inválida, 403 autorización o CSRF, 409 conflicto/protección, 503 fallo Oracle. El historial muestra antes/después. Las migraciones de consola tienen actor nulo y motivo de migración; no se atribuyen a un usuario humano ficticio.

## Validación y límites

```powershell
.\.venv\Scripts\python.exe -m pip install pytest
.\.venv\Scripts\python.exe -m pytest Backend/tests -q
```

Se prueba autorización, CSRF, altas/ediciones, persistencia, auditoría, reversión, revocación inmediata, estados, último administrador, migración inicial/idempotente y rechazo de políticas personalizadas. SQLite adaptado no valida sintaxis/bloqueos Oracle. La usuaria confirmó el inicio de v2 y la lectura de seis roles en Oracle. La integración del login de Alice pasó pruebas automatizadas con SQLite adaptado; falta comprobar este nuevo arranque con las credenciales privadas de Oracle de la usuaria. La suite actual contiene 47 pruebas.

No se certifican aún 3 segundos de respuesta, disponibilidad del 99%, copias de seguridad ni despliegue de producción. El servidor local usa 127.0.0.1 y debug desactivado; producción requiere WSGI, HTTPS, secreto estable, FLASK_ENV=production y límites de login compartidos entre procesos.

## Preparación del push en la reunión

Revisar `git status --short` y la rama. Incluir los ajustes de Backend/app.py, Backend/auth.py, Backend/usuarios_api.py, assets/js/app.js, assets/js/usuarios.js, .gitignore, Backend/app_roles.py, Backend/iniciar_roles.py, Backend/requirements-roles.txt, Backend/roles/, Backend/tests/, Iniciar-Roles.ps1, GUIA_ROLES.md y MATRIZ_REQUISITOS_ROLES.md. Excluir .venv, cachés y credenciales. No usar `git add .` sin revisar.

Backend/.env ya estaba rastreado antes de esta entrega. .gitignore no lo retira del historial. No se modificó ni se incluye una contraseña nueva; el equipo debe acordar retirar su seguimiento y renovar las credenciales expuestas. No se reescribió el historial.

Hacer commit/push solo cuando el equipo lo acuerde y revisar el diff staged antes. La sesión de Alice ya está conectada en esta rama. En la reunión revisar los cambios y comprobar el arranque Oracle en cada equipo antes de integrar la rama compartida. No ejecutar de nuevo el script completo de creación de las 23 tablas sobre un esquema existente.

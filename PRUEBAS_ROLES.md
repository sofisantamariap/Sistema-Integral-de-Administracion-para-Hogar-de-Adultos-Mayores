# Validación del módulo de roles y permisos

## Alcance
Consultar y modificar roles; asignar, modificar y retirar permisos. Se incluyen controles de acceso, auditoría, concurrencia y protección del último administrador. No requiere recuperación de contraseña.

## Pruebas automatizadas
Desde la raíz del repositorio:

```powershell
.\.venv\Scripts\python.exe -m pytest Backend/tests -q
```

Las pruebas utilizan bases SQLite desechables. No modifican el Oracle del equipo. Verifican lógica de permisos y rutas Flask; no certifican bloqueos ni sintaxis de Oracle.

## Aceptación en Oracle local
Ejecutar con una cuenta autorizada y un rol nuevo destinado exclusivamente a validación. No utilizar los roles operativos ni cuentas de compañeras para estas pruebas. Los cambios y su motivo permanecen en el historial.

| Caso | Acción | Resultado esperado |
| --- | --- | --- |
| Consulta | Abrir /roles/ con sesión autorizada | Se muestran roles y permisos persistidos |
| Alta de apoyo | Crear un rol llamado Validación de accesos, sin permisos | Se registra sin conceder accesos |
| Modificar rol | Editar su descripción e indicar motivo | Guarda; al actualizar permanece el cambio |
| Asignar permisos | Marcar un permiso en ese rol e indicar motivo | Aparece asignado al volver a consultar |
| Modificar permisos | Retirar el anterior y seleccionar otro | Solo permanecen los permisos seleccionados |
| Auditoría | Abrir Historial de cambios | Consta responsable, motivo y cambio |
| Finalizar | Desactivar el rol de validación | Permanece para auditoría sin aportar permisos |

La denegación de accesos, revocación, sesión inválida, CSRF, ediciones simultáneas y último administrador se verifican automáticamente en bases aisladas. Para repetirlas en Oracle se necesita una cuenta de validación expresamente autorizada; no se deben desactivar cuentas reales ni retirar permisos a roles operativos.

## Compatibilidad antes de publicar
Confirmar con cada compañera las tablas y la política existentes. El iniciador actual está orientado a FUNDACION_MARIA en localhost:1521/XEPDB1. Puede detenerse si encuentra una política distinta de la reconocida; no se debe eliminar esa comprobación ni recrear las tablas para forzar la instalación. La instalación en las demás bases sigue pendiente de esa revisión.

Revisar los archivos compartidos modificados en la integración con el equipo. No incluir .env, contraseñas, entornos virtuales o cachés. No hacer push hasta completar la aceptación y acordar los cambios compartidos.

## Resultado de aceptación en Oracle local

Validación ejecutada desde la interfaz /roles/ con la sesión autorizada Admin.Daisy, sin modificar roles operativos ni asignaciones de usuarios.

- Creación de Validación de accesos, identificador 21: correcta.
- Modificación de descripción: guardada y visible después de consultar de nuevo.
- Asignación de contenido.consultar a ese rol sin usuarios: guardada; al reabrir el editor figura seleccionada.
- Retiro de contenido.consultar: guardado; contador final cero permisos.
- Desactivación: estado INACTIVO confirmado en la interfaz.
- Auditoría: aparecen CREAR, MODIFICAR, PERMISOS, PERMISOS y ESTADO para ROLES #21, con responsable Admin.Daisy.

El rol de validación permanece inactivo como evidencia, sin permisos ni usuarios asignados. No se borró historial. No se ejecutaron pruebas destructivas sobre cuentas ni roles operativos. La compatibilidad de instalación en las bases de las compañeras sigue pendiente de confirmar su esquema y política existentes. No se realizó commit ni push.

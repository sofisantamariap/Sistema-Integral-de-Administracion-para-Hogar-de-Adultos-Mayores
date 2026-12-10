# Informe de correcciones

Sistema Integral de Administración para Hogar de Adultos Mayores · 9 de diciembre de 2026

## Resumen

| | |
|---|---|
| Errores encontrados | 41 |
| Corregidos y verificados | 39 |
| Corregidos, sin prueba directa | 2 (n.º 17 y 28) |
| Pruebas automáticas antes | 355 pasan, 1 omitida |
| Pruebas automáticas después | 368 pasan, 1 omitida (13 nuevas) |
| Base de datos | Sin cambios: 23 tablas con la misma cantidad de registros y ningún dato de prueba |

No existía un informe de auditoría anterior, así que primero hice la auditoría y después corregí.

## Errores y correcciones

| N.º | Error identificado | Severidad | Corrección realizada | Archivo modificado | Estado |
|---|---|---|---|---|---|
| 1 | El primer guardado después de entrar se rechazaba ("Recargue la página para renovar su sesión"). Afectaba a todos los módulos; registrando un residente falló 5 de 5 veces | Crítica | Se crea un solo token de seguridad al entrar, antes de que la pantalla haga sus consultas | Backend/auth.py, Backend/roles/integration.py | Corregido y verificado |
| 2 | A veces el sistema devolvía al login justo después de entrar: la petición del icono de la pestaña (que no existía) restauraba la sesión anterior | Crítica | El icono ahora existe y no toca la sesión | Backend/app.py | Corregido y verificado |
| 3 | Editar un dato de un usuario podía quitarle o cambiarle sus roles (cuentas con varios roles, con un rol inactivo o sin rol) | Alta | Los roles solo cambian cuando se elige otro | Backend/usuarios_api.py, assets/js/usuarios.js | Corregido y verificado |
| 4 | Al reactivar a un colaborador se le marcaban ausencias por el tiempo que estuvo inactivo, con efecto en el salario | Alta | Su horario vuelve a contar desde el día en que se reactiva | Backend/Personal/api.py | Corregido y verificado |
| 5 | Una ficha sin fecha de ingreso detenía el cierre de asistencia de todo el personal | Alta | Se omite esa ficha y se procesan las demás | Backend/Personal/api.py | Corregido y verificado |
| 6 | Registrar una donación de un donante inactivo creaba un donante duplicado | Media | Se usa el donante que ya existe | Backend/Donaciones/api.py | Corregido y verificado |
| 7 | Las donaciones recibidas de visitantes quedaban sin donante, destino ni clasificación | Media | Se guardan con donante, "Uso general" y "Dinero" (en especie queda por clasificar) | Backend/Visitantes/api.py | Corregido y verificado |
| 8 | El reporte de asistencia mostraba motivos médicos o personales a quien no tiene permiso de datos sensibles | Media | Solo se incluyen con ese permiso, en pantalla y en Excel | Backend/Reportes/api.py | Corregido y verificado |
| 9 | La fecha de nacimiento de una persona quedaba puesta en el formulario de la siguiente | Media | El campo se limpia con el formulario | assets/js/fecha-facil.js | Corregido y verificado |
| 10 | El Excel de residentes mostraba la edad del día del registro y no la actual | Media | La edad se calcula con la fecha de nacimiento | Backend/Reportes/api.py | Corregido y verificado |
| 11 | Un mes inválido en horas extra causaba un error interno (500) | Media | Muestra "Seleccione un mes válido" | Backend/HorasExtra/api.py | Corregido y verificado |
| 12 | Datos con formato incorrecto causaban un error 500 en usuarios y residentes | Baja | Responde con un mensaje claro | Backend/usuarios_api.py, Backend/Residentes/api.py | Corregido y verificado |
| 13 | Un token con tildes causaba un error 500, también en el login | Baja | Se rechaza normalmente | auth.py, app_roles.py, usuarios_api.py y los módulos de Backend que validan el token | Corregido y verificado |
| 14 | Una petición incompleta para cambiar el estado desactivaba la cuenta | Baja | Se exige indicar activo o inactivo | Backend/usuarios_api.py | Corregido y verificado |
| 15 | Se aceptaban teléfonos como "abc" y correos incompletos | Media | Validación de teléfono y correo. Los datos reales actuales la cumplen | Backend/Residentes/api.py, Backend/Personal/api.py | Corregido y verificado |
| 16 | Se podían crear usuarios con espacios en el nombre de usuario | Baja | Misma regla que en "Crear cuenta" | Backend/usuarios_api.py, Backend/cuentas.py | Corregido y verificado |
| 17 | Al fallar un guardado de residentes el mensaje decía "No se pudieron cargar" | Baja | Mensajes propios para guardar, dato repetido y registro simultáneo | Backend/Residentes/api.py | Corregido, sin prueba directa |
| 18 | No se podía corregir la asistencia de un día fuera de horario o con salida después de medianoche | Media | Se corrige con las mismas reglas del registro manual | Backend/Personal/api.py | Corregido y verificado |
| 19 | No se podía rechazar la solicitud de un colaborador inactivo | Baja | Se puede rechazar, pero no aprobar | Backend/Personal/api.py | Corregido y verificado |
| 20 | Las cuentas sin ficha de colaborador generaban un error en cada página al pedir avisos | Baja | Devuelve una lista vacía | Backend/Personal/api.py | Corregido y verificado |
| 21 | Al entrar desde un enlace a un comprobante se perdía cuál comprobante era | Baja | El login conserva la dirección completa | Backend/roles/integration.py | Corregido y verificado |
| 22 | El panel mostraba accesos para los que la persona no tiene permiso | Media | Se revisan la página y el permiso | paginas/dashboard.html | Corregido y verificado |
| 23 | Con permiso o vacaciones aprobadas el panel decía "Libre" | Baja | Muestra "Con permiso" o "Vacaciones" | paginas/dashboard.html | Corregido y verificado |
| 24 | "Accesos rápidos" quedaba pegado a las tarjetas de arriba | Visual | Se agregó separación | paginas/dashboard.html | Corregido y verificado |
| 25 | En reportes, el aviso de error no desaparecía y borrar el mes daba error | Baja | El aviso se limpia y el mes vuelve al actual | paginas/reportes-estadisticas.html | Corregido y verificado |
| 26 | En horas extra, borrar el mes daba error | Baja | Vuelve al mes actual | paginas/horas-extra-registro.html, paginas/horas-extra.html | Corregido y verificado |
| 27 | El mensaje al guardar un salario aparecía detrás de la ventana | Media | Aparece dentro de la ventana | paginas/horas-extra.html | Corregido y verificado |
| 28 | El detalle de horas aprobadas podía decir que no hay monto aunque estuviera guardado | Baja | Usa el monto aprobado | paginas/horas-extra-registro.html | Corregido, sin prueba directa |
| 29 | Al editar un residente no se confirmaba el guardado y un doble clic lo enviaba dos veces | Baja | Mensaje de confirmación y bloqueo del botón mientras guarda | paginas/adultos-mayores/listado.html | Corregido y verificado |
| 30 | Advertencias en la consola en cada carga de Gestión del personal | Baja | Solo se enlazan los controles que existen | assets/js/personal.js | Corregido y verificado |
| 31 | La campanita mostraba un "0" rojo sin notificaciones | Visual | Se oculta cuando no hay | assets/css/menu-unificado.css | Corregido y verificado |
| 32 | "Cerrar sesión" quedaba fuera de la vista en pantallas bajas | Media | Queda siempre visible; se desplazan las opciones | assets/css/menu-unificado.css | Corregido y verificado |
| 33 | El menú cambiaba de posición entre páginas y la opción activa podía quedar oculta | Visual | Misma posición en todas; se desplaza hasta la opción activa | assets/css/menu-unificado.css, assets/js/menu-unificado.js | Corregido y verificado |
| 34 | La etiqueta del rol flotaba en medio de la barra superior | Visual | Queda junto a la campanita | assets/css/menu-unificado.css | Corregido y verificado |
| 35 | Botones "Rechazar" y "Desactivar" cortados en pantallas de portátil | Visual | Columnas un poco más juntas | assets/css/fm-sistema.css, paginas/horas-extra.html | Corregido y verificado |
| 36 | paginas/index.html mostraba un login que no iniciaba sesión | Media | Lleva al login real o al panel. El archivo se conserva | paginas/index.html | Corregido y verificado |
| 37 | El formulario de usuarios pedía 6 caracteres de contraseña y la regla es 8 | Baja | Se igualó a 8 | paginas/gestion-usuarios.html | Corregido y verificado |
| 38 | En celular se cortaban Página institucional, Reportes y la barra superior | Visual | El contenido se ajusta al ancho de la pantalla | assets/css/menu-unificado.css | Corregido y verificado |
| 39 | En celular el listado de residentes tenía un espacio vacío grande | Visual | Se quitó el espacio | assets/css/menu-unificado.css | Corregido y verificado |
| 40 | En celular el menú de Roles ocupaba toda la pantalla | Visual | Botón "Menú", como en las demás páginas | Backend/roles/static/roles.js, Backend/roles/static/roles.css | Corregido y verificado |
| 41 | La edad se partía en dos líneas en el listado | Visual | Se mantiene en una línea | paginas/adultos-mayores/listado.html | Corregido y verificado |

Las pruebas nuevas están en Backend/tests (cuentas, donaciones, personal_asistencia, accesos_paginas, reportes_excel y visitantes).
En reportes_excel cambié una prueba existente, porque daba por bueno mostrar los motivos sin el permiso de datos sensibles (n.º 8).

## Funcionalidad verificada de nuevo

- Login, contraseña incorrecta, cierre de sesión, crear cuenta y recuperar contraseña.
- 19 páginas con cada uno de los 6 roles: acceso correcto, sin errores de consola ni imágenes rotas.
- Residentes: registrar, cédula repetida, datos inválidos, editar y buscar.
- Personal: ficha, horario, salario, activar y desactivar, asistencia, permisos y vacaciones.
- Horas extra: solicitar, choque de horario, aprobar y notificación.
- Usuarios, roles, cálculo salarial y feriados.
- Donaciones y donantes, visitas, avisos, página institucional, mensaje público y descargas en Excel.
- Un visitante no puede consultar la información interna escribiendo la dirección directamente.
- Vista en celular de 15 páginas.

## Cómo se probó

Usé una copia del servidor en otro puerto, conectada a Oracle con una transacción que nunca se confirma.
Las cuentas y los registros de prueba se descartaron al cerrarla.

## Lo que no se pudo probar

- El envío real del correo de recuperación: no envié correos; comprobé el resto del proceso.
- El arranque con Iniciar-Sistema.bat y el acceso con las cuentas reales.
- Dos personas guardando exactamente al mismo tiempo.

## Sin cambiar, para que usted decida

- El registro manual de asistencia acepta fechas futuras o anteriores al ingreso. Las pruebas del proyecto indican que Administración registra sin restricciones de fecha ni horario.
- Recuperar contraseña avisa cuando la cuenta está inactiva. También está así a propósito en las pruebas.
- Roles y permisos no tiene campanita de notificaciones.
- Crear-Usuarios.bat contiene la contraseña de Oracle a la vista. No está en git; conviene no compartir ese archivo.

## Datos reales por revisar (no los modifiqué)

- Hay una solicitud de cuenta pendiente con el nombre `<script>alert(1)</script>`. Se muestra como texto y no causa daño.
- Cuatro residentes parecen de prueba, con edades de 16, 55 y 58 años.
- Un colaborador tiene un salario de ₡100 000, menor al mínimo.
- Tres visitas con fecha pasada siguen pendientes.
